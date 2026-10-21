"""Reading a member's collection from LPU's profile service.

The app has its own application token; a member supplies only their profile
link, or the service address, or a bare member id, and any of the three is
accepted and stored as one tidy link. Failures are typed rather than generic -
a refused token is not the same as an empty collection, and only one of those
is the member's problem."""
import requests

import re
import threading
import time
import urllib.parse
from lockhunter.database import db
from lockhunter.errors import ProfileApiError, ProfileKeyRejected
from lockhunter.net.transport import browser_get
from lockhunter.prefs import _SHIPTO
from lockhunter.services.translation import _set_translate_target
from lockhunter.text.location import _COUNTRY_META
from lockhunter.version import VERSION



# The ONE whitespace set both sides strip. Python's str.strip() and
# JavaScript's String.trim() do NOT agree, and the gap is invisible on
# screen: Python strips \x1c-\x1f and \x85 but leaves a BOM; JavaScript
# strips a BOM but leaves those. A member copying an id out of a BOM'd
# document was accepted on the phone and refused on the desktop with
# nothing to see. Both sides now strip exactly this string - keep them
# character for character identical.
_PROFILE_TRIM = (" \t\n\x0b\f\r\x1c\x1d\x1e\x1f\x85\xa0\u1680"
                 "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
                 "\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")

# Case-insensitivity is spelled out per character instead of with a flag.
# re.IGNORECASE would also fold the CHARACTER CLASS - Python matches U+017F
# and U+212A inside [A-Za-z0-9_-] where JavaScript's /i refuses to - so the
# twins returned DIFFERENT ids for the same paste. Keep these literal.
_RE_PROFILE_PATH = re.compile(r"[Pp][Rr][Oo][Ff][Ii][Ll][Ee]/([A-Za-z0-9_-]{10,})")

_RE_ID_PARAM = re.compile(r"[?&][Ii][Dd]=([A-Za-z0-9_-]{10,})")

# A BARE id arrives with no context to prove it is one, so it has to LOOK
# like one: an LPU member id is 28 alphanumeric characters.
# Unbounded, this branch accepted any 10+ characters of [A-Za-z0-9_-] -
# which meant an API key, a password, or this app's own phone pairing token
# pasted into the wrong box was forwarded to a service whose published
# notice says every request is logged. Forms 1 and 2 keep the looser rule:
# arriving inside a profile URL is proof enough of what they are.
_RE_BARE_UID = re.compile(r"[A-Za-z0-9]{24,36}")

def extract_profile_uid(profile_url):
    """Pull the LPU member id out of whatever was pasted.

    v7.0.3 (Ferf, 2026-08-19): THREE forms are accepted, not one.
      1. the lpubelts.com profile link ... /#/profile/<id>[?name=...]
      2. the profile service URL itself ... /API/profile/?token=<t>&id=<id>
      3. the bare member id            ... <id>

    Form 2 used to be REJECTED. The old pattern wanted the id to follow
    "profile/" immediately, and in the service URL what follows "profile/"
    is "?token=" - so pasting the very URL this app builds came back "that
    doesn't look like an LPU profile link". Form 3 is here because an id
    copied out of a link is the obvious next thing to try.

    The path id wins when a string carries both: it is the canonical place.
    Form 2 is anchored to a [?&] parameter boundary so it can never read
    "userid=" as the id, and form 3 is anchored end to end so a URL that
    carries no id at all can never fall through and be mistaken for one.

    Returns None when there is no id to find - callers treat that as "not a
    profile link" and say so. Keep in step with LHC.extractUid on the phone
    page; /tmp/parity_uid.py fails the build if they drift."""
    s = str(profile_url or "").strip(_PROFILE_TRIM)
    if not s:
        return None
    m = _RE_PROFILE_PATH.search(s)
    if m:
        return m.group(1)
    m = _RE_ID_PARAM.search(s)
    if m:
        return m.group(1)
    if _RE_BARE_UID.fullmatch(s):
        return s
    return None

def canonical_profile_url(profile_url):
    """The link Lock Hunter SAVES for a member.

    v7.0.3 accepts three ways of writing a profile but only one shape is
    worth storing - and two of the three are not links at all. A link that
    already spells the path the canonical way is kept EXACTLY as pasted, so
    the member's own ?name= and collection view survive; anything else
    carrying an id (the service URL, a bare id, or a link spelling it
    "/Profile/") is rewritten. Returns "" when there is no id.

    This is not tidiness. _lpu_connect appends "?collection=Any" to whatever
    it is handed, and a BARE id with a query string glued onto it no longer
    parses as an id at all - the member would have connected successfully
    and then been told, by the very next screen, that no profile was saved.
    Rewriting an odd spelling matters for the same reason: callers that test
    for the literal "profile/" would reject what this had just accepted."""
    uid = extract_profile_uid(profile_url)
    if not uid:
        return ""
    s = str(profile_url or "").strip(_PROFILE_TRIM)
    # Keep the member's own link verbatim only when the WHOLE string is a
    # link spelling the path the canonical way. "my link https://.../profile/x
    # thanks" was stored whole, shown in Settings, and pushed to the phone,
    # where it then failed the ^https?:// test that gates "open profile".
    if (re.match(r"(?i)https?://", s) and " " not in s
            and "profile/" in s and _RE_PROFILE_PATH.search(s)):
        return s
    return "https://lpubelts.com/#/profile/" + uid

# ------------------------------------------------ LPU profile API (v6.2.7+)
# LPU serves a member's collection (own / safelocksOwn / wishlist) from
# their profile service; that service is the ONLY place Lock Hunter reads
# collections from (see the LPU DATA RULE further up).
#
# v7.0.1 (Ferf, 2026-08-17): the service token is LOCK HUNTER'S OWN — LPU
# issued it to the app ("Token Holder: LockHunter"). Members no longer fetch
# a personal key: you paste your lpubelts.com profile link, the app pulls
# the member id out of it and asks the service with the app token. The SAME
# call reads ANOTHER member's collection for Compare (from the link you
# paste). There is no fallback: if the service is down or not live yet,
# imports and Compare say so and your saved collection stays. (The token
# sits in this public source on purpose; if LPU ever rotates it, this one
# line changes.)
#
# Their response format (from the sample they published):
#   [ ["…proprietary notice…", "…privacy policy…", "Token: …",
#      "Token Holder: …", "All requests are logged and monitored."],
#     {"status": "200 OK",
#      "collections": {"own": [...], "safelocksOwn": [...], "wishlist": [...]},
#      "userId": "<uid>"} ]
#   Lock Hunter reads "own" and "wishlist". safelocksOwn is deliberately
#   ignored (v8.0.3) — see the note on the _lpu_api_ids call below.
#
# The payload is located BY SHAPE, never by array index, so if they add a
# third element (or reorder) this keeps working.
LPU_PROFILE_API = "https://explore.lpubelts.com/API/profile/"

LPU_APP_TOKEN = "cdfac03d"     # Lock Hunter's own service token (issued by LPU)

# v8.0.6: LPU moved its REST API to a NEW host. Same paths, new host, the
# "/services" segment dropped:
#     old (being retired)  https://explore.lpubelts.com/services/api/v1/...
#     new (primary)        https://api.lpubelts.com/api/v1/...
# The desktop reads these server-side (browser_get -> curl_cffi, not a real
# browser), so the new host's cross-origin rules don't apply here — the phone
# page, which reads from a browser, has to deal with them (see phonepage). The
# user endpoint is OPEN (no token) and returns the SAME own/wishlist
# collections as before — verified live for a member on 2026-10-21. The old
# token'd /API/profile/ (LPU_PROFILE_API / LPU_APP_TOKEN above) stays as the
# transition fallback in fetch_profile_via_api AND lets extract_profile_uid
# recognise a pasted /API/profile/?token=&id= link (form 2). Response shape:
#   {"metadata": {"source": "...", "fetchedDateTime": "..."},
#    "data": {"userId": "<uid>", "displayName": "...",
#             "collections": {"own":[...], "wishlist":[...],
#                             "safelocksOwn":[...], "scorecard":[...],
#                             "picked":[...]}}}
#   Only "own" and "wishlist" are read; safelocksOwn (safes — v8.0.3 note in
#   _profile_ids_new), scorecard and picked are deliberately ignored.
LPU_USER_API = "https://api.lpubelts.com/api/v1/users/"

def _lpu_api_payload(data):
    """Pick the payload object out of their response, whatever its position."""
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        for el in data:
            if isinstance(el, dict) and ("collections" in el or "status" in el):
                return el
    return None

def _lpu_api_ids(collections, *keys):
    out = set()
    for k in keys:
        v = (collections or {}).get(k)
        if isinstance(v, list):
            out.update(str(x) for x in v if isinstance(x, (str, int)) and str(x))
    return out


def _profile_ids_new(data, uid):
    """(own, wish) sets from the v8.0.4 user API body:
      {"metadata":{...},"data":{"userId","displayName","collections":{...}}}

    Raises ProfileApiError on the wrong shape, or on a userId that is not the
    one we asked for — the safety rule that stops one member's collection being
    saved under another's name.

    "own" and "wishlist" only. v8.0.3: safelocksOwn is deliberately ignored —
    folding it in used to make the header read 670 where lpubelts.com said 668
    (Ferf's two safe locks, counted twice). LPU keeps safes on their own track
    with their own dataset, which Lock Hunter does not sync, so a safe id would
    have no name, no belt and no page here — it could not be listed, hunted or
    compared, only inflate the count. Ferf: "Keep safes off of the import and
    lock hunter." scorecard and picked (both new in the v8.0.4 shape) are left
    out for the same reason. If safes ever become first-class, the work is to
    sync their dataset too, not to re-merge the ids."""
    payload = data.get("data") if isinstance(data, dict) else None
    # v8.0.4: the OLD token'd /API/profile/ fallback (still up when the new
    # service 503s) returns the SAME collections FLAT — {"userId","collections",
    # …,"status"} with no "data" wrapper. Accept that shape too so one parser
    # (and its wrong-member safety check) covers both endpoints.
    if not isinstance(payload, dict) and isinstance(data, dict) \
            and isinstance(data.get("collections"), dict):
        payload = data
    if not isinstance(payload, dict):
        raise ProfileApiError("unexpected response shape from the LPU user "
                              "service")
    got = str(payload.get("userId") or "")
    if got and got != uid:
        raise ProfileApiError(
            f"the user service returned a different member ({got}) than the "
            f"one requested ({uid}) — not using it")
    cols = payload.get("collections") or {}
    if not isinstance(cols, dict):
        raise ProfileApiError("unexpected response shape from the LPU user "
                              "service")
    return _lpu_api_ids(cols, "own"), _lpu_api_ids(cols, "wishlist")


def _read_profile_endpoint(url, uid, label, status_cb, timeout):
    """One GET to an LPU profile endpoint, sent as Chrome (browser_get) so a
    bot-wall can't single out the tool. Returns:
       ("ok",   (own, wish))   a 200 that parsed — empty sets are a valid answer
       ("auth", status)        401/403
       ("soft", "<why>")       couldn't use it — TRY THE NEXT endpoint (network
                               error, 404, 429, 5xx, non-JSON, or a malformed 200)
    Raises ProfileApiError ONLY for a wrong-member 200 — the safety stop that
    must never be papered over by falling through to the other endpoint."""
    try:
        r = browser_get(url, timeout=timeout)
    except Exception as ex:
        return ("soft", f"{label}: couldn't reach ({ex})")
    st = r.status_code
    if st in (401, 403):
        return ("auth", st)
    if st != 200:
        # 404 / 429 / 502 / 503 / 504 / anything else: this endpoint can't serve
        # it right now — let the caller try the other one.
        return ("soft", f"{label}: HTTP {st}")
    try:
        data = r.json()
    except Exception:
        return ("soft", f"{label}: didn't return JSON")
    try:
        own, wish = _profile_ids_new(data, uid)   # parses BOTH shapes
    except ProfileApiError as ex:
        if "different member" in str(ex):
            raise                                 # HARD stop — never substitute
        return ("soft", f"{label}: {ex}")         # malformed 200 -> try the other
    status_cb(f"Loaded profile from LPU ({label}): {len(own)} own, "
              f"{len(wish)} wish")
    return ("ok", (own, wish))


def fetch_profile_via_api(uid, token=None, status_cb=lambda s: None, timeout=30):
    """Read a member's Own + Wishlist from LPU. Returns (own, wish) as sets of
    lock ids; raises ProfileApiError / ProfileKeyRejected on anything unusable.

    v8.0.4: reads through browser_get (Chrome TLS + headers) so LPU's server
    sees a browser, not 'LockHunter/<ver>'.

    v8.0.4 (Sept 2026 outage): TWO endpoints are tried in order — first that
    answers 200 wins:
      1. the new open user API   LPU_USER_API + uid           (no token; v8.0.6:
                                                               now api.lpubelts.com)
      2. the old token'd service LPU_PROFILE_API?token=&id=   (Lock Hunter's own
         app token — the endpoint the migration moved AWAY from, but which stayed
         up when LPU 503'd the new service). Verified to return the SAME
         collections; `_profile_ids_new` parses both shapes.
    So when either endpoint is down, the other carries the read. NEITHER reads
    LPU's private database — both are the same kind of public HTTPS profile call,
    and the wrong-member safety check runs on whichever answers, so an import can
    never save one member's collection under another's name. An EMPTY collection
    is a valid answer, not an error (review B1). Only when BOTH endpoints fail is
    an error raised, worded by what went wrong (temporarily-down vs refused vs no
    such profile)."""
    quid = urllib.parse.quote(str(uid), safe="")
    endpoints = [
        ("new user API", LPU_USER_API + quid),
        ("profile service",
         LPU_PROFILE_API + "?token=" + urllib.parse.quote(str(LPU_APP_TOKEN))
         + "&id=" + quid),
    ]
    problems = []
    auth = None
    for label, ep in endpoints:
        kind, val = _read_profile_endpoint(ep, uid, label, status_cb, timeout)
        if kind == "ok":
            return val
        if kind == "auth":
            auth = val
            problems.append(f"{label}: HTTP {val}")
        else:
            problems.append(val)
    # Neither endpoint served the collection. Word the failure by what happened.
    joined = "; ".join(problems)
    if any(("HTTP 502" in p or "HTTP 503" in p or "HTTP 504" in p)
           for p in problems):
        raise ProfileApiError(
            "LPU's profile service is temporarily unavailable (HTTP 503) — "
            "that's on LPU's end, not your profile or Lock Hunter. It usually "
            "clears on its own; try again in a few minutes.")
    if auth is not None:
        raise ProfileKeyRejected(
            f"LPU's profile service refused this request (HTTP {auth}). If it "
            f"happens for every profile, Lock Hunter's access to the service "
            f"has changed — please check for a newer Lock Hunter (status bar → "
            f"Check for updates); if only for this one profile, that member's "
            f"collection isn't available through the service.")
    if any("HTTP 429" in p for p in problems):
        raise ProfileApiError("LPU's profile service is rate-limiting us "
                              "(HTTP 429). Try again shortly.")
    if problems and all("HTTP 404" in p for p in problems):
        raise ProfileApiError("LPU has no profile with that id — check the "
                              "profile link")
    if problems and all("couldn't reach" in p for p in problems):
        raise ProfileApiError(
            f"couldn't reach the LPU profile service ({joined})")
    raise ProfileApiError(f"LPU profile service could not be read ({joined})")


def import_lpu_profile(profile_url, status_cb, other=False):
    """Fetch an LPU profile's Own + Wishlist lists from the link. Returns
    (own_ids, wish_ids, uid).

    v7.0.1 (per Ferf): ONE path for everyone — the member id is pulled out
    of the pasted lpubelts.com link and LPU'S PROFILE SERVICE is asked with
    Lock Hunter's own token (LPU_APP_TOKEN). No per-member key, and no
    database read for anyone (all such code was removed in v7.0.1).
    `other=True` marks a read of ANOTHER member (the Compare tab, the
    phone's Compare): same call, but served from a ten-minute cache on
    repeats and never allowed to touch the member's own saved collection.

    Failures raise ProfileApiError (a RuntimeError) — ProfileKeyRejected
    when LPU refuses the app's token — with a message fit to show."""
    uid = extract_profile_uid(profile_url)
    if not uid:
        raise ValueError("Could not find a profile ID in that. Expected "
                         ".../#/profile/<id>, the profile service URL with "
                         "&id=<id>, or the bare id.")
    if other:
        own, wish = fetch_other_profile(uid, status_cb)
        return own, wish, uid
    own, wish = fetch_profile_via_api(uid, LPU_APP_TOKEN, status_cb)
    return own, wish, uid


# v8.0.4d: Compare accepts a collector NAME as well as a link — the twin of the
# phone page's resolveCollector (phonepage/index.html). A name is resolved to a
# member id from LPU's public leaderboard (displayName -> id), fetched once and
# cached for the session. Matching is case-insensitive; a name shared by more
# than one member resolves to the highest-ranked (most recorded locks). The
# "no display name" placeholder is never a match.
_LEADERBOARD_INDEX = None


def _leaderboard_index(status_cb=lambda s: None):
    """{lowercased displayName: [(score, uid, name), ...]} from the LPU
    leaderboard, highest score first, built once and cached. Raises on a
    leaderboard fetch failure (same as fetch_leaderboard)."""
    global _LEADERBOARD_INDEX
    if _LEADERBOARD_INDEX is not None:
        return _LEADERBOARD_INDEX
    # lazy import keeps this module free of an owners <-> profile cycle
    from lockhunter.services.owners import fetch_leaderboard, _is_no_display_name
    idx = {}
    for x in fetch_leaderboard(status_cb):
        if not isinstance(x, dict):
            continue
        name = str(x.get("displayName") or "").strip()
        uid = str(x.get("id") or "")
        if not name or not uid or _is_no_display_name(name):
            continue
        # Mirror the phone's `Number(...) || 0`: pick the first present rank
        # field, coerce defensively. A single leaderboard row whose count is a
        # list/None/odd string must NOT blow up the WHOLE index build (which
        # would make every name lookup — Compare AND own-profile — raise). The
        # phone never throws here; the desktop must not either.
        raw_score = (x.get("recordedLocks") or x.get("own")
                     or x.get("locksCollection") or 0)
        try:
            score = int(raw_score)
        except (TypeError, ValueError):
            score = 0
        idx.setdefault(name.lower(), []).append((score, uid, name))
    for hits in idx.values():
        hits.sort(reverse=True)                 # highest score first
    _LEADERBOARD_INDEX = idx
    return idx


def resolve_collector(text, status_cb=lambda s: None):
    """(uid, display_name) for a pasted value. A profile link or bare id is
    parsed directly (display_name None). Anything else is looked up as a
    collector NAME on the LPU leaderboard. Raises ValueError with a message fit
    to show when the value is empty or the name isn't on the leaderboard.

    Twin of the phone page's resolveCollector — keep them in step."""
    s = str(text or "").strip()
    uid = extract_profile_uid(s)
    if uid:
        return uid, None
    if not s:
        raise ValueError("Enter a collector's name (e.g. Ferf) or paste "
                         "their profile link.")
    # Resolving a NAME needs the LPU leaderboard. The desktop reads it with
    # requests (not a browser), so a bot-wall / rate-limit / maintenance page
    # comes back as HTML or a non-200 and json() raises deep in fetch — a
    # useless "Expecting value: line 1 column 1" to the user. Turn ANY
    # leaderboard-read failure into one clear, actionable line: paste the link,
    # which never touches the leaderboard. A pasted link already returned above.
    try:
        index = _leaderboard_index(status_cb)
    except Exception as ex:
        raise ValueError(
            "Couldn't read the LPU leaderboard to look up “" + s + "” "
            "(the server didn't return the expected data — it can rate-limit "
            "or block non-browser requests). Paste the collector's profile "
            "link instead — a link is read directly and always works."
        ) from ex
    hits = index.get(s.lower())
    if not hits:
        raise ValueError("No collector named “" + s + "” on the LPU "
                         "leaderboard — check the spelling, or paste their "
                         "profile link.")
    return hits[0][1], hits[0][2]


# v6.2.11 (review C8 / F4): a short per-member cache for the Compare read, so
# re-running a compare (a re-sort on the phone, a second tap, the desktop and
# the phone comparing the same member) doesn't cost LPU another profile-service
# request each time. In-memory only, other members' lists only, ten minutes.
_OTHER_PROFILE_CACHE = {}            # uid -> (monotonic time, own set, wish set)

_OTHER_PROFILE_CACHE_TTL = 600.0     # seconds

_OTHER_PROFILE_CACHE_LOCK = threading.Lock()

def _other_profile_cached(uid):
    """(age_seconds, own, wish) for a fresh cache entry, else None."""
    with _OTHER_PROFILE_CACHE_LOCK:
        hit = _OTHER_PROFILE_CACHE.get(uid)
    if not hit:
        return None
    age = time.monotonic() - hit[0]
    if age >= _OTHER_PROFILE_CACHE_TTL:
        return None
    return age, set(hit[1]), set(hit[2])

def fetch_other_profile(uid, status_cb=lambda s: None, fresh=False):
    """Read ANOTHER member's collection for Compare (v7.0.1): LPU's profile
    service with Lock Hunter's own token — the same call as your own import,
    just for the id in the link you pasted. A successful non-empty read is
    remembered for ten minutes per member (see _OTHER_PROFILE_CACHE) so a
    re-sort, a second tap, or the desktop and the phone comparing the same
    member don't cost LPU another request; errors and empty answers are
    never cached. Returns (own, wish) as sets of lock ids; raises
    ProfileApiError with a message fit to show.

    fresh=True skips the cache (it still refreshes it). The phone uses this
    for the member's OWN collection, where a ten-minute-old answer is wrong:
    someone who has just added a lock on lpubelts.com and tapped "Update
    profile" must not be told "Synced" and shown the old list."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}", str(uid or "")):
        raise ProfileApiError("that doesn't look like an LPU profile id")
    hit = None if fresh else _other_profile_cached(uid)
    if hit is not None:
        age, own, wish = hit
        mins = int(age // 60)
        status_cb(f"Using their collection read {mins} min ago "
                  f"({len(own)} own, {len(wish)} wish) — re-read from LPU "
                  f"after 10 min")
        return own, wish
    status_cb("Asking LPU's profile service for their collection…")
    own, wish = fetch_profile_via_api(uid, LPU_APP_TOKEN, status_cb)
    with _OTHER_PROFILE_CACHE_LOCK:
        if own or wish:
            _OTHER_PROFILE_CACHE[uid] = (time.monotonic(), set(own), set(wish))
        else:
            # An EMPTY answer is not remembered (it usually means a wrong link
            # or a member about to add locks — let the next try re-read), but
            # it MUST drop anything remembered: a member who has just emptied
            # their LPU lists would otherwise have the old ones handed back to
            # the next cached read for ten minutes. (phone page v1.8.5)
            _OTHER_PROFILE_CACHE.pop(uid, None)
    return own, wish

def save_profile(uid, own, wish):
    """Save a member's lists. A lock LPU has flagged BOTH owned and
    wishlisted is stored as 'both', not as one or the other.

    my_collection is keyed on lock_id, so this used to write every owned id
    and then every wishlisted id with INSERT OR REPLACE — and the second loop
    silently overwrote the first for anything in both lists. A profile the
    service reported as "708 own, 210 wish" landed as 706 own, because two
    locks were on both lists and the wishlist write took them. The import
    dialog said 708 and the header said 706 with nothing in between to
    explain it.

    LPU allows both flags at once. Keeping ONE row per lock (rather than one
    per lock+status) matters: the Locks tab JOINs this table, and a second
    row per lock would draw that lock twice. So the overlap gets its own
    status value, and every reader treats 'both' as belonging to each list —
    see the status predicates through the app, all of the form
    IN ('own','both') / IN ('wishlist','both')."""
    own, wish = set(own), set(wish)
    both = own & wish
    conn = db()
    try:
        conn.execute("BEGIN")
        conn.execute("DELETE FROM my_collection")
        for i in own - both:
            conn.execute("INSERT OR REPLACE INTO my_collection(lock_id,status)"
                         " VALUES(?, 'own')", (i,))
        for i in wish - both:
            conn.execute("INSERT OR REPLACE INTO my_collection(lock_id,status)"
                         " VALUES(?, 'wishlist')", (i,))
        for i in both:
            conn.execute("INSERT OR REPLACE INTO my_collection(lock_id,status)"
                         " VALUES(?, 'both')", (i,))
        conn.commit()
    finally:
        conn.close()

def _set_shipto_country(name):
    meta = _COUNTRY_META.get((name or "").strip())
    if meta:
        _SHIPTO.update(name=name.strip(), iso2=meta[0], aliases=meta[1])
    else:
        _SHIPTO.update(name="", iso2="", aliases=())
    # translation follows the same country → its primary language
    _set_translate_target(name)
