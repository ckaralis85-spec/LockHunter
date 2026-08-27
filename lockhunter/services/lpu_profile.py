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
from lockhunter.database import db
from lockhunter.errors import ProfileApiError, ProfileKeyRejected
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

def fetch_profile_via_api(uid, token, status_cb=lambda s: None, timeout=30):
    """Read a member's collection through LPU's profile service (v7.0.1: any
    member — yours for the import, another's for Compare — with Lock
    Hunter's own token). Returns (own, wish) as sets of lock ids. Raises
    ProfileApiError for anything unusable (no fallback — the caller shows
    the message).

    Safety rule: if the service answers with a DIFFERENT userId than we asked
    for, we refuse the result. Otherwise the import could silently save
    one member's collection under another member's name."""
    try:
        r = requests.get(LPU_PROFILE_API, params={"token": token, "id": uid},
                         headers={"User-Agent": f"LockHunter/{VERSION}"},
                         timeout=timeout)
    except Exception as ex:
        raise ProfileApiError(f"couldn't reach the LPU profile service ({ex})")
    if r.status_code in (401, 403):
        raise ProfileKeyRejected(
            f"LPU's profile service refused this request (HTTP "
            f"{r.status_code}). If it happens for every profile, Lock "
            f"Hunter's access to the service has changed — please check for "
            f"a newer Lock Hunter (status bar → Check for updates); if only "
            f"for this one profile, that member's collection isn't available "
            f"through the service.")
    if r.status_code == 429:
        raise ProfileApiError("LPU's profile service is rate-limiting us "
                              "(HTTP 429). Try again shortly.")
    if r.status_code != 200:
        raise ProfileApiError(f"LPU profile service returned HTTP "
                              f"{r.status_code}")
    try:
        data = r.json()
    except Exception:
        raise ProfileApiError("LPU profile service didn't return JSON")
    payload = _lpu_api_payload(data)
    if payload is None:
        raise ProfileApiError("unexpected response shape from the profile "
                              "service")
    st = str(payload.get("status") or "")
    if st and not st.startswith("200"):
        # LPU's service answers with HTTP-style status strings inside the
        # JSON ("418 No Such User", "401 Unauthorized" — seen in their own
        # lpulocks.com import page). Say it in plain words.
        if st.startswith("418"):
            raise ProfileApiError("LPU has no profile with that id — check "
                                  "the profile link")
        if st.startswith("401") or st.startswith("403"):
            raise ProfileKeyRejected(
                f"LPU's profile service refused this request ({st}). If it "
                f"happens for every profile, Lock Hunter's access to the "
                f"service has changed — please check for a newer Lock Hunter "
                f"(status bar → Check for updates); if only for this one "
                f"profile, that member's collection isn't available through "
                f"the service.")
        raise ProfileApiError(f"profile service said: {st}")
    got = str(payload.get("userId") or "")
    if got and got != uid:
        raise ProfileApiError(
            f"the profile service returned a different member ({got}) than "
            f"the one requested ({uid}) — not using it")
    cols = payload.get("collections") or {}
    # v8.0.3: "own" ONLY. safelocksOwn used to be folded in here, which made
    # the header read 670 where lpubelts.com said 668 — Ferf's two safe locks,
    # counted twice over. LPU keeps safes on their own track (the SAFES tab on
    # a profile) with their own dataset, and Lock Hunter does not sync that
    # dataset: neither of his two safe ids exists in the 957-entry belt
    # catalogue. So they had no name, no belt and no page — the Locks tab
    # could not list them, the belt maths skipped them, Compare dropped them
    # as not-in-catalogue, and a hunt cannot search for something with no
    # name. Two phantom entries whose only effect was an owned count that
    # disagreed with LPU. Ferf: "Keep safes off of the import and lock
    # hunter." If safes ever become first-class, the work is to sync their
    # dataset too, not to re-merge the ids.
    own = _lpu_api_ids(cols, "own")
    wish = _lpu_api_ids(cols, "wishlist")
    # v6.2.11 (review B1): an EMPTY collection is a valid answer, not an
    # error. Through v6.2.10 this raised "returned an empty collection" — a
    # guard left over from the days it triggered a database fallback. With
    # no fallback that meant a brand-new member could never connect, and a
    # member who emptied their LPU lists kept stale local data forever. Now
    # the empty sets are returned; each caller decides what to do (manual
    # import saves them and says so; the silent startup refresh keeps the
    # saved lists rather than wiping them on a maybe).
    status_cb(f"Loaded profile from LPU's API: {len(own)} own, "
              f"{len(wish)} wish")
    return own, wish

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
    conn = db()
    try:
        conn.execute("BEGIN")
        conn.execute("DELETE FROM my_collection")
        for i in own:
            conn.execute("INSERT OR REPLACE INTO my_collection(lock_id,status)"
                         " VALUES(?, 'own')", (i,))
        for i in wish:
            # wishlist wins the label if a lock is somehow in both
            conn.execute("INSERT OR REPLACE INTO my_collection(lock_id,status)"
                         " VALUES(?, 'wishlist')", (i,))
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
