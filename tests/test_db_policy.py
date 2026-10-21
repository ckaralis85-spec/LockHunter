"""v7.0.1 LPU-access policy proof for the desktop app.
(a) bulk helpers (runQuery / listCollectionIds / batchGet) are fused: no socket;
    the single-document read and the anonymous sign-in are fused too;
(b) YOUR OWN profile: import_lpu_profile(link) -> exactly ONE request, to LPU's
    v8.0.6 user endpoint (api.lpubelts.com/api/v1/users/<uid>, no /services),
    OPEN so no token, the id pulled from the link and put in the PATH; no
    per-member key anywhere;
    NEVER a Firestore read;
(c) ANOTHER member (Compare, other=True): the SAME endpoint call for the id in
    the pasted link; 10-min cache (errors / empty answers not cached);
    401/403 -> ProfileKeyRejected; 404 -> "no profile with that id";
(d) the phone compare proxy uses the same call;
(e) legacy readers are inert; static reachability of the fused helpers;
(f) the app forgets a saved per-member key at startup (config cleanup)."""
import _paths
import _source
import re, sys, importlib.util, os, tempfile, json, types

HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME
sys.argv = ["lock_hunter.py"]
spec = importlib.util.spec_from_file_location("lh", _paths.LOCK_HUNTER)
lh = importlib.util.module_from_spec(spec); sys.modules["lh"] = lh; spec.loader.exec_module(lh)
lh.APP_DIR = HOME; lh.CFG_PATH = os.path.join(HOME, "config.json")

P = F = 0
def chk(n, c, x=""):
    global P, F
    ok = bool(c); P += ok; F += (not ok)
    print(("  ok " if ok else "  FAIL ") + n + ("" if ok else f"  {x}"))

calls = []
class R:
    def __init__(self, code, body=None): self.status_code = code; self._b = body
    def json(self):
        if self._b is None: raise ValueError("no json")
        return self._b
MINE = "S131zvhcryUvHckhdkVboIDRQnF3"
OTHER = "UbhgAjZIuLauV1dw2G4QsocHIk83"
SCRIPT = {"mode": "ok"}
NOTICE = ["This is proprietary data…", "Token: cdfac03d", "Token Holder: LockHunter", "All requests are logged and monitored."]
def fake_get(url, params=None, headers=None, timeout=None):
    calls.append(("GET", url, dict(params or {}), dict(headers or {})))
    if "firestore.googleapis.com" in url or "identitytoolkit" in url:
        raise AssertionError("FIRESTORE/IDENTITY REQUEST: " + url)
    # v8.0.4/v8.0.6: TWO endpoints — the new-host user API (api.lpubelts.com,
    # uid in the PATH, no token) and, as a fallback when the new one is down,
    # the old token'd /API/profile/ (explore.lpubelts.com, ?token=&id=<uid>).
    # Both are plain public LPU HTTPS calls, NEVER Firestore. A healthy "ok"
    # answers on the new one, so the old is not hit.
    is_new = url.startswith(lh.LPU_USER_API)
    is_old = url.startswith(lh.LPU_PROFILE_API)
    if is_new or is_old:
        uid = url[len(lh.LPU_USER_API):] if is_new else url.split("&id=")[-1]
        m = SCRIPT["mode"]
        if m == "ok":
            cols = ({"own": ["3f73d2ce", "533c7408"], "wishlist": ["07034c0f"], "safelocksOwn": ["s9"]} if uid == OTHER
                    else {"own": ["a1"], "wishlist": ["w1"], "safelocksOwn": []})
            if is_new:
                return R(200, {"metadata": {"source": "firebase"}, "data": {"userId": uid, "collections": cols}})
            return R(200, {"info": ["proprietary"], "userId": uid, "collections": cols, "status": "200 OK"})
        if m == "empty":
            e = {"own": [], "wishlist": [], "safelocksOwn": []}
            if is_new:
                return R(200, {"metadata": {}, "data": {"userId": uid, "collections": e}})
            return R(200, {"userId": uid, "collections": e, "status": "200 OK"})
        if m == "401":    return R(401, {"error": "unauthorized"})   # same on both endpoints
        if m == "404":    return R(404, {"error": "no such user"})
        if m == "boom":   raise ConnectionError("Max retries exceeded")
        if m == "500":    return R(500, {})
    raise AssertionError("unexpected GET " + url)
def fake_post(url, json=None, headers=None, timeout=None):
    calls.append(("POST", url, dict(json or {}), dict(headers or {})))
    raise AssertionError("unexpected POST " + url)
lh.requests.get = fake_get; lh.requests.post = fake_post
# v8.0.4: the LPU user API + leaderboard now fetch through browser_get (Chrome
# TLS + headers, curl_cffi) instead of requests.get, so a bot-wall can't single
# out the tool. That is the seam to mock now — patch it where each fetch
# function looks it up. Same recorder, so the ONE-request policy checks hold.
import lockhunter.services.lpu_profile as _lp
import lockhunter.services.owners as _ow
def fake_browser_get(url, headers=None, timeout=None):
    return fake_get(url, params=None, headers=headers, timeout=timeout)
_lp.browser_get = fake_browser_get
_ow.browser_get = fake_browser_get

# ---- (a) v7.0.1: EVERYTHING Firestore is GONE from the file (not fused — deleted)
REMOVED = ["_anon_sign_in", "_fs_runquery", "_fs_list_collection_ids", "_fs_get_doc", "_fs_batch_get", "_fs_value", "_fs_headers",
           "_extract_lock_ids", "_entry_ids_from_doc", "_list_kind", "_collect_ids", "_own_ids_from_fields", "_profile_from_fields",
           "_discover_firebase_from_site", "_firebase_params", "fetch_other_profile_direct", "_import_lpu_profile_firestore_legacy",
           "LPU_PROJECT_ID", "LPU_WEB_API_KEY", "FIREBASE_CONFIG_URLS", "FIREBASE_FALLBACK_PROJECTS", "FIRESTORE_DOC_PATHS",
           "LPU_DB_BULK_READS", "LPU_DB_SINGLE_DOC_READS", "LPU_TOKEN_MISSING_MSG", "LPU_KEY_URL"]
missing = [n for n in REMOVED if hasattr(lh, n)]
chk("none of the Firestore / Firebase readers, decoders, flags or constants exist any more", not missing, missing)
src0 = "\n".join(open(_q, encoding="utf-8").read() for _q in _source.sources())
bad_lines = [ln.strip()[:100] for ln in src0.split("\n")
             if re.search(r"firestore|firebase|identitytoolkit|lockcollections|batchGet|runQuery|listCollectionIds|AIzaSy", ln, re.I)]
chk("no firestore / firebase / identitytoolkit / lockcollections / batchGet / runQuery / Firebase-key text anywhere in the source", not bad_lines, bad_lines[:5])
chk("the only googleapis.com host left is Google Translate",
    set(re.findall(r"https?://([a-z.]*googleapis\.com)", src0)) == {"translate.googleapis.com"}, set(re.findall(r"https?://([a-z.]*googleapis\.com)", src0)))
chk("v8.0.6 reads the new-host OPEN user endpoint (api.lpubelts.com, no token)",
    lh.LPU_USER_API == "https://api.lpubelts.com/api/v1/users/",
    lh.LPU_USER_API)
try:
    lh.load_top_owners(None, lambda s: None); chk("Owners loader retired", False)
except RuntimeError as ex:
    chk("load_top_owners (the Owners tab's data source) is a retired stub: raises 'retired', no request", "retired" in str(ex) and not calls, (str(ex), calls))

# ---- (b) own profile: link -> id -> service with the app token
for link in (f"https://lpubelts.com/#/profile/{MINE}?name=Ferf",
             f"https://lpubelts.com/#/profile/{MINE}?name=Ferf&collection=Any",
             f"https://lpubelts.com/#/profile/{MINE}"):
    calls.clear(); SCRIPT["mode"] = "ok"
    own, wish, uid = lh.import_lpu_profile(link, lambda s: None)
    chk(f"own profile from link …{link[len('https://lpubelts.com/#/profile/')+28:] or '(bare)'}: ONE request, new user URL, uid in the PATH, no token/params",
        len(calls) == 1 and calls[0][1] == lh.LPU_USER_API + MINE
        and not calls[0][2] and uid == MINE and own == {"a1"} and wish == {"w1"}, calls)
json.dump({"lpu_token": "some-old-personal-key"}, open(lh.CFG_PATH, "w", encoding="utf-8")); calls.clear()
lh.import_lpu_profile(f"https://lpubelts.com/#/profile/{MINE}", lambda s: None)
chk("a leftover per-member key on disk can't leak — the new endpoint sends no token at all",
    "token" not in calls[0][2] and "some-old-personal-key" not in calls[0][1])
chk("own profile never touches firestore / identitytoolkit", not any(("firestore" in c[1] or "identitytoolkit" in c[1]) for c in calls))
calls.clear(); SCRIPT["mode"] = "empty"
own, wish, uid = lh.import_lpu_profile(f"https://lpubelts.com/#/profile/{MINE}", lambda s: None)
chk("B1: empty own profile -> (set(), set(), uid), no exception", own == set() and wish == set() and uid == MINE)
calls.clear(); SCRIPT["mode"] = "401"
try:
    lh.import_lpu_profile(f"https://lpubelts.com/#/profile/{MINE}", lambda s: None); chk("401 -> raises", False)
except lh.ProfileKeyRejected as ex:
    chk("HTTP 401 -> ProfileKeyRejected, message says it's Lock Hunter's access / check for updates",
        "refused this request" in str(ex) and "Check for updates" in str(ex), str(ex))
calls.clear(); SCRIPT["mode"] = "404"
try:
    lh.import_lpu_profile(f"https://lpubelts.com/#/profile/{MINE}", lambda s: None); chk("404 -> raises", False)
except lh.ProfileKeyRejected:
    chk("404 is not an access refusal", False)
except lh.ProfileApiError as ex:
    chk("HTTP 404 -> 'no profile with that id' (check the link)", "no profile" in str(ex), str(ex))
calls.clear(); SCRIPT["mode"] = "boom"
try:
    lh.import_lpu_profile(f"https://lpubelts.com/#/profile/{MINE}", lambda s: None); chk("network -> raises", False)
except lh.ProfileApiError as ex:
    # v8.0.6: unreachable now tries the two LPU endpoints — the new-host user API
    # (api.lpubelts.com) then the old token'd service (explore.lpubelts.com/API/
    # profile/). Both are plain public LPU HTTPS calls, NEVER a Firestore/db route.
    hosts = [re.match(r"https://[^/]+", c[1]).group(0) for c in calls]
    chk("service unreachable -> plain 'couldn't reach'; only the two LPU endpoints tried (new api host + old explore fallback), no Firestore",
        "couldn't reach" in str(ex) and len(calls) == 2
        and hosts == ["https://api.lpubelts.com", "https://explore.lpubelts.com"]
        and not any(("firestore" in c[1] or "identitytoolkit" in c[1] or "lockcollections" in c[1]) for c in calls),
        (str(ex), calls))
try:
    lh.import_lpu_profile("https://lpubelts.com/#/leaderboard", lambda s: None); chk("no id -> error", False)
except ValueError as ex:
    chk("a link without a profile id is refused before any request", "profile ID" in str(ex))

# ---- (c) another member (Compare) — same service, cached
lh._OTHER_PROFILE_CACHE.clear(); calls.clear(); SCRIPT["mode"] = "ok"
own, wish, uid = lh.import_lpu_profile(f"https://lpubelts.com/#/profile/{OTHER}?name=Georgia_Jim&collection=Any", lambda s: None, other=True)
chk("other member (Compare) -> ONE request to the SAME new endpoint with THEIR id in the path, no token — no Firestore",
    len(calls) == 1 and calls[0][1] == lh.LPU_USER_API + OTHER and not calls[0][2]
    and own == {"3f73d2ce", "533c7408"} and wish == {"07034c0f"} and uid == OTHER, calls)
calls.clear(); msgs = []
own2, wish2 = lh.fetch_other_profile(OTHER, msgs.append)
chk("C8: second compare of the same member within 10 min -> ZERO requests, same data, says so",
    not calls and own2 == own and wish2 == wish and any("min ago" in m for m in msgs), (calls, msgs))
lh._OTHER_PROFILE_CACHE[OTHER] = (lh.time.monotonic() - 601, own, wish)
calls.clear(); own3, wish3 = lh.fetch_other_profile(OTHER)
chk("C8: after 10 min the member is read again (one request)", len(calls) == 1 and own3 == own, calls)
calls.clear(); lh.fetch_other_profile("AnotherMember0000000000001")
chk("C8: cache is per member (a different id is a real read)", len(calls) == 1)
lh._OTHER_PROFILE_CACHE.clear(); calls.clear(); SCRIPT["mode"] = "empty"
o1, w1 = lh.fetch_other_profile("EmptyMember00000000000001")
chk("C8: an empty answer is returned as empty sets but NOT cached", o1 == set() and w1 == set() and "EmptyMember00000000000001" not in lh._OTHER_PROFILE_CACHE)
lh._OTHER_PROFILE_CACHE.clear(); calls.clear(); SCRIPT["mode"] = "500"
try: lh.fetch_other_profile(OTHER); chk("500 -> error", False)
except lh.ProfileApiError as ex: chk("other member, service HTTP 500 -> plain error, not cached", "HTTP 500" in str(ex) and OTHER not in lh._OTHER_PROFILE_CACHE, str(ex))
calls.clear()
try: lh.fetch_other_profile("../x"); chk("bad uid -> error", False)
except lh.ProfileApiError as ex: chk("bad uid rejected before any request", not calls and "profile id" in str(ex))
chk("no per-member key needed for anything: config.json untouched by the reads", json.load(open(lh.CFG_PATH, encoding="utf-8")) == {"lpu_token": "some-old-personal-key"})

# ---- (d) phone compare proxy
lh._OTHER_PROFILE_CACHE.clear(); calls.clear(); SCRIPT["mode"] = "ok"
own, wish = lh._phone_fetch_profile(OTHER)
chk("phone compare proxy -> same new-endpoint call, THEIR id in the path, no token",
    own == {"3f73d2ce", "533c7408"} and len(calls) == 1
    and calls[0][1] == lh.LPU_USER_API + OTHER and not calls[0][2])

# ---- (d2) C18: the phone's collection read reports failures instead of "empty"
_orig_db = lh.db
def broken_db(): raise RuntimeError("disk on fire")
lh.db = broken_db
col = lh._phone_collection()
chk("C18: DB failure -> {ok:False, error}", col.get("ok") is False and "disk on fire" in col.get("error", ""), col)
lh.db = _orig_db
lh.DB_PATH = os.path.join(HOME, "t.db")
import sqlite3 as _sq
_c = _sq.connect(lh.DB_PATH); _c.execute("CREATE TABLE my_collection(lock_id TEXT, status TEXT)"); _c.execute("INSERT INTO my_collection VALUES('a','own')"); _c.commit(); _c.close()
lh.db = lambda: _sq.connect(lh.DB_PATH)
col = lh._phone_collection()
chk("C18: healthy read -> {ok:True, own, wish, url, synced}", col.get("ok") is True and col["own"] == ["a"] and col["wish"] == [] and "url" in col and "synced" in col, col)
lh.db = _orig_db

# ---- (e) static: what remains of the Owners feature is UI + local cache only
src = src0
chk("Compare worker passes other=True", "import_lpu_profile(link, cb, other=True)" in src
    and "cb = lambda s: self.q.put((\"status\", s))" in src)
chk("no per-member key strings left in the source (lpu_token only in the startup cleanup)",
    all(("lpu_token" not in ln) or ("pop(k" in ln) or ('("lpu_token", "lpu_key_prompted")' in ln) or ln.strip().startswith("#") for ln in src.split("\n")),
    [ln.strip()[:80] for ln in src.split("\n") if "lpu_token" in ln][:6])
chk("no LPU_KEY_URL / lpulocks.com → Import prompts left", "LPU_KEY_URL" not in src and "lpulocks.com/#/import" not in src)
chk("Owners UI code still present but its loader is the retired stub (Ferf: keep the Owners code)",
    "def _build_owners_tab" in src and "def _run_owner_search" in src and "def load_top_owners" in src and "load_top_owners(None, lambda s: self.q.put" in src)
chk("fetch_leaderboard (LPU static JSON, not Firestore) kept for a possible future Owners revival", "def fetch_leaderboard" in src and "assets.lpubelts.com/data/leaderboardData.json" in src)

# ---- (f) startup cleanup of the old per-member key: simulate what __init__ does on the cfg
cfg = {"profile_url": "x", "lpu_token": "old", "lpu_key_prompted": True, "other": 1}
if any(k in cfg for k in ("lpu_token", "lpu_key_prompted")):
    for k in ("lpu_token", "lpu_key_prompted"): cfg.pop(k, None)
chk("startup cleanup logic drops lpu_token + lpu_key_prompted, keeps the rest", cfg == {"profile_url": "x", "other": 1})
chk("...and the same lines are in LockHunter.__init__", 'for k in ("lpu_token", "lpu_key_prompted"):' in src and "Forgot the saved per-member LPU API key" in src)
print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
