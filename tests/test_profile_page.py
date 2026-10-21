"""v1.8.4: the phone page reads a collection from LPU's profile service itself.
This proves the JS port answers EXACTLY like the desktop's fetch_profile_via_api
for every response shape, and that the page's wiring is what it claims to be.
python3.12; needs node."""
import _paths
import _source
import os, sys, types, json, tempfile, importlib.util, subprocess, threading
import http.server, socketserver

os.environ.setdefault("DISPLAY", ":99")
os.environ["HOME"] = tempfile.mkdtemp(); sys.argv = ["lock_hunter.py"]
sys.modules["pystray"] = types.SimpleNamespace(Icon=object, Menu=lambda *a: a,
                                               MenuItem=lambda *a, **k: None)
spec = importlib.util.spec_from_file_location("lh", _paths.LOCK_HUNTER)
lh = importlib.util.module_from_spec(spec); sys.modules["lh"] = lh; spec.loader.exec_module(lh)
PAGE = open(_paths.PHONE_SRC, encoding="utf-8").read()
# every application source — the phone server moved into
# lockhunter/phone/server.py in Phase 4 (see tests/_source.py)
SRC = "\n".join(open(_q, encoding="utf-8").read()
                for _q in _source.sources())

P = F = 0
def chk(name, cond, extra=""):
    global P, F
    ok = bool(cond); P += ok; F += (not ok)
    print(("  ok  " if ok else "  FAIL") + " " + name + ("" if ok else f"   {extra}"))

# ---------------------------------------------------------------- fixtures
# v8.0.4: the NEW user-API body shape — {"data": {"userId", "collections":{}}}.
# The parity that matters now is the phone's lpuProfileFromResponse vs the
# desktop's _profile_ids_new, both PURE parsers of the parsed JSON body. The
# HTTP-status layer (404/401/429) is a separate concern, covered for the
# desktop by tests/test_profile_api.py and grepped out of the phone's fetch
# wiring further down.
UID = "abcdef123456"
def _new(cols, uid=UID):
    return {"metadata": {"source": "firebase"},
            "data": {"userId": uid, "collections": cols}}
CASES = [
    ("own + wishlist", _new({"own": ["a1", "b2"], "wishlist": ["c3"]})),
    # v8.0.3 dropped safes; v8.0.4 the new shape also carries scorecard/picked.
    # Both copies must read own+wishlist only — this is the parity check that
    # the phone did not keep reading a key the desktop ignores.
    ("safes/scorecard/picked ignored by both copies",
     _new({"own": ["a1"], "safelocksOwn": ["s9"], "scorecard": ["k"],
           "picked": ["p"], "wishlist": []})),
    ("no userId echoed back (accepted)",
     {"data": {"collections": {"own": ["z"], "wishlist": ["y"]}}}),
    ("empty collection is a valid answer, not an error",
     _new({"own": [], "wishlist": []})),
    ("collections as an empty list [] -> empty (Python-truthiness parity)",
     _new([])),
    ("numeric ids become strings", _new({"own": [1, 2, "3"], "wishlist": [4]})),
    ("junk inside the lists is dropped, not fatal",
     _new({"own": ["ok1", None, {"x": 1}, [], "", "ok2"], "wishlist": ["w"]})),
    ("collections missing entirely", {"data": {"userId": UID}}),
    ("wishlist is not a list", _new({"own": ["a"], "wishlist": "nope"})),
]
ERR_CASES = [
    ("a different member came back",
     _new({"own": ["a"], "wishlist": []}, uid="someone_else"), "different member"),
    ("no data block at all -> shape error", {"metadata": {}},
     "unexpected response shape"),
    ("data is not an object -> shape error", {"data": ["x"]},
     "unexpected response shape"),
    ("a bare list -> shape error", ["just", "strings"],
     "unexpected response shape"),
    ("a bare string -> shape error", "hello", "unexpected response shape"),
    ("collections a NON-empty list -> shape error",
     {"data": {"userId": UID, "collections": ["x"]}}, "unexpected response shape"),
]

# ---------------------------------------------------- the desktop's answer
# The desktop's PURE new-shape parser — the exact twin the phone's
# lpuProfileFromResponse ports. (HTTP handling lives in fetch_profile_via_api and
# is tested in test_profile_api.py, not here.)
def desktop(payload, code=200):
    try:
        own, wish = lh._profile_ids_new(payload, UID)
        return {"ok": True, "own": sorted(own), "wish": sorted(wish)}
    except Exception as ex:
        return {"ok": False, "err": str(ex), "cls": type(ex).__name__}

# ---------------------------------------------------------- the JS answer
JS_DRIVER = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[3], 'utf8');
const blocks = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const g = {};
new Function('globalThis', blocks[0] + '\n;globalThis.__LHC = LHC;')(g);
const LHC = g.__LHC;
const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const out = cases.map(c => {
  try {
    const r = LHC.lpuProfileFromResponse(c.uid, c.data);
    return {ok: true, own: [...r.own].sort(), wish: [...r.wish].sort()};
  } catch (e) {
    return {ok: false, err: String(e.message), kind: e.kind || ""};
  }
});
console.log(JSON.stringify(out));
"""
drv = _paths.scratch("_profjs.cjs")
open(drv, "w", encoding="utf-8").write(JS_DRIVER)

def js(cases):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump([{"uid": UID, "data": d} for d in cases], f); f.close()
    # the page path is passed IN rather than baked into the JS, so the driver
    # has no machine-specific literal in it
    r = subprocess.run(["node", drv, f.name, _paths.PHONE_SRC],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)

print("== the JS port answers exactly like the desktop _profile_ids_new")
js_ok = js([d for _n, d in CASES])
for (name, data), got in zip(CASES, js_ok):
    want = desktop(data)
    chk(name, got.get("ok") and want["ok"]
        and got["own"] == want["own"] and got["wish"] == want["wish"],
        f"js={got} py={want}")

print("== …and refuses the same responses, for the same reasons")
js_err = js([d for _n, d, _w in ERR_CASES])
for (name, data, needle), got in zip(ERR_CASES, js_err):
    want = desktop(data)
    same_verdict = (not got.get("ok")) and (not want["ok"])
    chk(name, same_verdict and needle in got.get("err", ""), f"js={got} py={want}")
# v8.0.4: HTTP 401/403 -> "rejected" now lives in the fetch (the new user API
# is open, so the body carries no status). The parser no longer sees it; the
# fetch wiring is grepped below. Proven directly in test_profile_api.py.

print("== the page is wired to LPU's own NEW user endpoint, no token")
chk("same NEW endpoint as the desktop (v8.0.6: api.lpubelts.com, no /services)",
    f'const LPU_USER_API = "{lh.LPU_USER_API}"' in PAGE
    and lh.LPU_USER_API == "https://api.lpubelts.com/api/v1/users/")
chk("one GET, uid in the PATH, no token",
    'return LPU_USER_API + encodeURIComponent(String(uid || ""))' in PAGE
    and 'token' not in PAGE.split("function lpuProfileUrl")[1].split("}")[0])
chk("the old token'd endpoint is gone from the page (no const, no app token)",
    "LPU_PROFILE_API" not in PAGE and "LPU_APP_TOKEN" not in PAGE)
chk("HTTP 401/403 from the new endpoint is still flagged 'rejected' in the fetch",
    'e.kind = "rejected"' in PAGE
    and "r.status === 401 || r.status === 403" in PAGE)
chk("a 404 from the new endpoint reads as 'no profile with that id'",
    'r.status === 404' in PAGE
    and "LPU has no profile with that id" in PAGE)
chk("the call is bounded like the desktop's timeout=30",
    "setTimeout(() => ac.abort(), 20000)" in PAGE)
# fetch() resolves on HEADERS: if the abort is cancelled there, a response that
# stops mid-body hangs for ever (and with it the hello the boot sync runs inside)
_body = PAGE.split("async function fetchProfileFromLPU(uid){")[1].split("\n}")[0]
chk("…and the guard is still armed while the BODY is read",
    _body.index("await r.json()") < _body.index("finally { if (timer) clearTimeout(timer); }")
    and _body.count("clearTimeout(timer)") == 1)
chk("a body that stalls until the abort fires is reported as 'never got through'",
    "if (ac && ac.signal.aborted) throw lpuBlocked();" in _body)
chk("a browser-blocked request is reported in words, not 'failed to fetch'",
    'e.kind = "blocked"' in PAGE and "your browser blocked the request" in PAGE)
chk("the page still never touches LPU's database",
    not any(k in PAGE for k in ("firestore", "identitytoolkit", "firebaseio", "AIzaSy")))
# v8.0.6 migration: LPU moved the API to api.lpubelts.com (no "/services") and
# the static leaderboard to assets.lpubelts.com. The page keeps the old explore
# URLs as transition fallbacks until LPU retires them. This guards the full host
# allow-list AND the exact data endpoints so a stray/typo'd host can't slip in.
_approved_hosts = {"api.lpubelts.com", "assets.lpubelts.com", "explore.lpubelts.com",
                   "images.lpubelts.com", "lpubelts.com"}
_page_hosts = set(__import__("re").findall(r"https://([a-z.]*lpubelts\.com)", PAGE))
chk("only approved LPU hosts are contacted from the page (api + assets primary, explore fallback)",
    _page_hosts <= _approved_hosts, sorted(_page_hosts - _approved_hosts))
_data_urls = set(__import__("re").findall(r"https://(?:api|assets|explore)\.lpubelts\.com[^\"' ]*", PAGE))
chk("the LPU data endpoints are exactly the v8.0.6 new primaries + their old explore fallbacks",
    _data_urls == {
        "https://api.lpubelts.com/api/v1/users/",
        "https://api.lpubelts.com/api/v1/stats/collections/locks/own",
        "https://explore.lpubelts.com/services/api/v1/users/",
        "https://explore.lpubelts.com/services/api/v1/stats/collections/locks/own",
        "https://assets.lpubelts.com/data/leaderboardData.json",
        "https://explore.lpubelts.com/data/leaderboardData.json",
    }, sorted(_data_urls))

print("== lock thumbnails load the self-hosted mirror first (v8.0.4b)")
# Flickr rate-limits a phone that loads a whole list of its images (429), so the
# catalogue thumbnails are mirrored into the phone repo and loaded from there
# first; Flickr is only touched as a fallback for a not-yet-mirrored lock.
chk("the list <img> loads thumbMirror(l), not l.img (Flickr) directly",
    'src="${esc(thumbMirror(l))}"' in PAGE and "function thumbMirror(" in PAGE)
chk("...with the lock's real source kept as the fallback and a step-through onerror",
    'data-fb="${esc(l.img)}"' in PAGE
    and 'onerror="thumbFallback(this)"' in PAGE
    and "function thumbFallback(" in PAGE)
chk("...the detail sheet image is mirrored the same way",
    'id="sheetImg" src="${esc(thumbMirror(l))}" data-fb="${esc(l.img)}"' in PAGE)
chk("...a lock with no mirror AND no source still lands on the placeholder box",
    'img.className = "thumb ph"' in PAGE)
chk("the mirror base points at the phone repo's GitHub Pages thumbs folder",
    'const THUMB_BASE = "https://ckaralis85-spec.github.io/Lockhunter-phone/thumbs/"' in PAGE)
chk("v8.0.4d: thumbFallback is exposed globally so the inline onerror can reach it (handlers run outside the IIFE)",
    "window.thumbFallback = thumbFallback" in PAGE)
chk("mapCatalog still stores the REAL source in l.img (golden fixture unchanged)",
    "img = media[0].thumbnailUrl || media[0].fullSizeUrl" in PAGE)

print("== the profile box can never disappear again (Ferf)")
# v1.9.0 changed WHEN the box is shown, not WHETHER it can be reached.
# Ferf's original bug was that the box vanished after the first sync with no
# way to get it back. The rule now: either the box is on screen, or a control
# that reveals it is - never neither. The UI suite proves the tap works; this
# proves the code can't quietly lose the escape hatch.
chk("the card still has exactly one link input",
    PAGE.count('<input type="text" id="profUrl"') == 1
    and "function renderProfileCard()" in PAGE
    and "#profSync" not in PAGE and 'id="profSync"' not in PAGE)
chk("…and it takes a NAME or a link (v8.0.4), not type=url",
    'placeholder="Your name (e.g. Ferf) or lpubelts.com profile link"' in PAGE
    and '<input type="url" id="profUrl"' not in PAGE)
chk("…prefilled with the link in use", 'value="${esc(prefill)}"' in PAGE
    # the box must show what a tap would ACTUALLY sync - resolving the two
    # independently let the card display one member and sync another
    and 'const prefill = profileLinkFor("");' in PAGE)
chk("…and tapping an unchanged prefill is a refresh, not a choice",
    "syncProfile(v === prefill ? \"\" : v, $(\"profMsg\"));" in PAGE)
chk("the box is hidden ONLY when the PC already answered",
    "const askBox = !pcHas || override || profEdit || mid;" in PAGE)
chk("…and a way back to it is rendered whenever it is hidden",
    'if (pcHas && !askBox)' in PAGE and 'id="profEdit"' in PAGE
    and "use a different profile" in PAGE)
chk("…which is sticky, so a background renderAll can't slam it shut",
    "let profEdit = false;" in PAGE
    and "profEdit = true; profTouched = false; renderProfileCard();" in PAGE)
chk("…and a silent background sync never clears it or wipes the box",
    "if (!opts.silent && !busy){" in PAGE
    and "document.activeElement === box);" in PAGE)
chk("…nor does an explicit one that lands while the box has focus",
    "const busy = !!(box && typeof document !== \"undefined\"" in PAGE)
chk("…and edit mode has a way out that is not 'sync something'",
    "(profEdit && pcHas)" in PAGE and "keep my PC's profile" in PAGE)
chk("…and half-typed text is never yanked away by a rebuild",
    "const mid = !!(typing && (profTouched || typing.focus ||" in PAGE
    and "let profTouched = false;" in PAGE
    and "boxNow.oninput = () => { profTouched = true; };" in PAGE)
chk("…including a box the user has just emptied to retype",
    "profTouched" in PAGE and "typing.focus ||" in PAGE)
chk("an override is a CHOICE, not merely a different id from the PC's",
    "S.profile && S.profile.mine);" in PAGE
    and "mine: !!opts.mine" in PAGE
    and "const mine = url ? (!opts.fromPc && (!!LHC.extractUid(String(url)) || chosenByName))" in PAGE)
chk("…and typing your NAME (not a link) still counts as choosing it (v8.0.4)",
    # a resolved name has no uid in the raw input, so `chosenByName` is what
    # keeps the phone on the member the user picked instead of snapping back to
    # the PC's profile on the next reconnect.
    "let chosenByName = false;" in PAGE
    and "chosenByName = true;" in PAGE)
chk("…and a profile stored before v1.9.0 keeps counting as this phone's own",
    "if (S.profile && S.profile.url && S.profile.mine === undefined) S.profile.mine = true;" in PAGE)
chk("…so upgrading never silently swaps the member the phone was using",
    "first background sync, overwriting the saved link with no undo" in PAGE)
chk("…so a phone that only inherited the PC's profile follows it when it changes",
    "if (!mine && pc) return pc;" in PAGE)
chk("the pairing code is refused before it can be sent to LPU",
    "That's your PC pairing code, not your profile" in PAGE)
chk("an override can always get back to the PC's profile",
    'id="profPc"' in PAGE and "use my PC's profile" in PAGE)
chk("one button, labelled for what it will do",
    'id="profGo">${btn}' in PAGE
    and 'const btn = (pcHas && !override && !askBox) ? "Refresh from PC"' in PAGE)
chk("the first-run card asks for the profile link in BOTH copies",
    '$("obUrl").style.display = "none"' not in PAGE
    and 'go.style.display = "none"' not in PAGE)
chk("the hosted copy no longer says it can't sync",
    "This web copy can't sync a collection" not in PAGE
    and "NO_PC_SYNC_MSG" not in PAGE)
chk("v8.0.4b: the web copy runs Compare itself (reads the other collector from LPU's open API); the PC copy keeps the PC path",
    "theirs = await fetchProfileFromLPU(uid)" in PAGE
    and 'pcStateMessage("Compare")' in PAGE)
chk("v8.0.4d: Compare accepts a collector NAME too — resolved to a uid via the leaderboard feed",
    "async function resolveCollector(" in PAGE
    and "async function loadLeaderboardIndex(" in PAGE
    and "https://assets.lpubelts.com/data/leaderboardData.json" in PAGE
    and 'no display name' in PAGE)   # the placeholder name is excluded from the index
print("== v8.0.4: your OWN profile box takes a name too, not just Compare ==")
chk("syncProfile resolves a typed name through the SAME resolver Compare uses",
    "if (!uid && url && String(url).trim()){" in PAGE
    and "res = await resolveCollector(String(url).trim());" in PAGE)
chk("…and what it SAVES is the canonical link, never the raw name",
    'link = LHC.canonicalProfileUrl(uid) || ("https://lpubelts.com/#/profile/" + uid);' in PAGE)
chk("…a name that resolved is only used when the box was actually typed into",
    # a blank refresh (url == "") must still fall through to the PC / saved link
    "if (!uid && url && String(url).trim()){" in PAGE)
chk("the first-run onboarding box takes a name or a link too",
    '<input type="text" id="obUrl" placeholder="Your name (e.g. Ferf) or lpubelts.com profile link">' in PAGE
    and '<input type="url" id="obUrl"' not in PAGE)
def _page_ver(src):
    """(major, minor, patch) of the phone page. v1.9.0 broke the old
    r'1\.8\.(\d+)' probes, which read only the patch digit and so could
    never see a minor bump - they reported None and failed."""
    import re as _r
    m = _r.search(r'const VERSION = "(\d+)\.(\d+)\.(\d+)";', src)
    return tuple(int(g) for g in m.groups()) if m else None

_pv = _page_ver(PAGE)
chk("page version 1.8.4 or later", _pv is not None and _pv >= (1, 8, 4), _pv)
chk("v1.8.5: the PC does the LPU read when it can (a browser cannot)",
    "async function readProfileViaPc(uid, fresh)" in PAGE
    and '"/api/compare?uid=" + encodeURIComponent(uid) + (fresh ? "&fresh=1" : "")' in PAGE
    and 'e.kind = "answered"' in PAGE)
chk("…and a PC that could not REACH LPU is a route failure, not a verdict",
    '|| (kind && kind !== "answered")' in PAGE
    and "/^couldn't reach the LPU profile service/.test(raw)" in PAGE
    and "raw.length <= 200" in PAGE)
chk("the desktop says which of the two it was",
    '"kind": "unreachable" if unreachable else "answered"' in SRC
    and 'str(ex).startswith(\n                                "couldn\'t reach the LPU profile service")' in SRC)
chk("…and never hands the phone its raw connection error",
    '"this PC couldn\'t reach LPU\'s profile "\n                                          "service — check the PC is online")' in SRC)
chk("an empty answer EVICTS a stale cache entry (a member who just emptied their lists)",
    "_OTHER_PROFILE_CACHE.pop(uid, None)" in SRC
    and "with _OTHER_PROFILE_CACHE_LOCK:\n        if own or wish:" in SRC)
chk("a PC that named the failure kind is trusted with its own wording",
    "const e = new Error((raw && (kind || raw.length <= 200)) ? raw" in PAGE)
chk("a 401/403 from the PC is about our pairing code, not an LPU verdict",
    "const routeFailed = (r.status === 401 || r.status === 403)" in PAGE)
chk("waking a sleeping PC says so", '"Waking your PC…"' in PAGE)
chk("an explicit sync skips the PC's ten-minute compare cache",
    "def fetch_other_profile(uid, status_cb=lambda s: None, fresh=False):" in SRC
    and "hit = None if fresh else _other_profile_cached(uid)" in SRC
    and 'fresh = str(params.get("fresh", [""])[0] or "") in ("1", "true", "yes")' in SRC
    and "readProfileViaPc(uid, !opts.silent)" in PAGE)
chk("a sleeping PC is woken before it is written off",
    "try { await ensurePc(); } catch(e){}" in PAGE)
chk("both the sync and Compare wait out a PC busy with a profile read",
    PAGE.count("if (r.status === 409) continue;") == 1
    and "if (r.status !== 409) break;" in PAGE
    and PAGE.count("await new Promise(res => setTimeout(res, 3000));") == 2)
chk("…and a refusal that came back THROUGH the PC is not retried from the browser",
    'profMsg(msgEl, "Sync failed: " + ex.message, "msg err"); return false;\n    }\n  }' in PAGE)
chk("every sync message survives the re-render that renderAll does",
    "function profMsg(msgEl, text, cls){" in PAGE
    and "msgEl.textContent = \"Sync failed" not in PAGE)
chk("the direct read stays for when there is no PC",
    "async function fetchProfileFromLPU(uid)" in PAGE and "if (own === null){" in PAGE)
chk("v8.0.4: the old CORS 'not allowed to read it' message + no-cors probe are gone",
    "not allowed to read it" not in PAGE
    and "lpuReachableButBlocked" not in PAGE
    and 'mode: "no-cors"' not in PAGE)
chk("...a failed direct read still reports a clean offline error, not a CORS excuse",
    'e.kind = "blocked"' in PAGE and "couldn't reach LPU" in PAGE)
chk("the copy the PC serves is the copy tested",
    open(_paths.PHONE_SERVED, encoding="utf-8").read() == PAGE)

print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
