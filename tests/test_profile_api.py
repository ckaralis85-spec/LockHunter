"""v8.0.4: the shipped profile-API client, driven against a local server that
returns LPU's new user-API shape. The old token'd /API/profile/ endpoint is
gone (LPU is retiring it); fetch_profile_via_api now reads the OPEN user
endpoint (LPU_USER_API + uid), no token, and parses {data:{collections}}."""
import os
import io
import _paths
import _source
import re, json, threading, http.server, socketserver, sys, urllib.parse
import requests

SRC = open(_paths.LOCK_HUNTER, encoding="utf-8").read()
def grab(name):
    """The source of one top-level def/class/const, from whichever application
    file holds it (tests/_source.py), so a name can move between files without
    this suite being rewritten."""
    return _source.grab(name)
# v8.0.4: fetch_profile_via_api now fetches through browser_get (Chrome TLS +
# headers, via curl_cffi) instead of a plain requests.get with a 'LockHunter/<v>'
# UA, so a bot-wall in front of LPU can't single out the tool's request while
# waving browsers through. This suite tests the PARSING against a local server,
# not the transport, so inject a thin browser_get that uses the same requests
# the suite already drives (a requests-like response with .status_code/.json()).
def _browser_get(url, headers=None, timeout=30):
    h = {"Accept": "application/json, text/plain, */*"}
    if headers:
        h.update(headers)
    return requests.get(url, headers=h, timeout=timeout)
# v8.0.4: fetch_profile_via_api now retries transient 502/503/504 with a backed-
# off time.sleep. Inject a no-op-sleep `time` so the retry LOGIC is exercised
# without the suite actually waiting.
import types as _types
_faketime = _types.SimpleNamespace(sleep=lambda *_a, **_k: None)
ns = {"re": re, "requests": requests, "VERSION": "8.0.4", "urllib": urllib,
      "browser_get": _browser_get, "time": _faketime}
for n in ("LPU_USER_API", "LPU_PROFILE_API", "LPU_APP_TOKEN",
          "ProfileApiError", "ProfileKeyRejected",
          "_lpu_api_ids", "_profile_ids_new", "_read_profile_endpoint",
          "fetch_profile_via_api"):
    exec(compile(grab(n), n, "exec"), ns)
fetch = ns["fetch_profile_via_api"]; Err = ns["ProfileApiError"]; KeyErr = ns["ProfileKeyRejected"]
parse = ns["_profile_ids_new"]            # the shape parser, tested directly
SHIPPED_USER_API = ns["LPU_USER_API"]     # captured before we point it local
SHIPPED_PROFILE_API = ns["LPU_PROFILE_API"]

UID = "abcdef1234567890"
MODE = {"m": "ok"}
HITS = {"n": 0}      # request counter, for the transient-503-then-recover mode
CALLS = []      # (endpoint, puid) per request, to assert new-first / one-per-endpoint
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        is_new = u.path.startswith("/services/api/v1/users/")
        is_old = u.path.startswith("/API/profile/")
        if is_new:
            puid = urllib.parse.unquote(u.path.rsplit("/", 1)[-1])
        elif is_old:
            puid = (urllib.parse.parse_qs(u.query).get("id") or [""])[0]
        else:
            puid = ""
        CALLS.append(("new" if is_new else "old" if is_old else "?", puid))
        m = MODE["m"]
        def send(code, body, ctype="application/json"):
            b = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b))); self.end_headers()
            self.wfile.write(b)
        if not (is_new or is_old):
            return send(404, {"error": "wrong path"})
        # a good 200 in EACH endpoint's own shape (new nests under "data"; old is flat)
        new_body = {"metadata": {"source": "firebase", "fetchedDateTime": "t"},
                    "data": {"userId": puid, "displayName": "X",
                             "collections": {"own": ["a1", "b2", "a1"], "wishlist": ["w1", "w2"],
                                             "safelocksOwn": ["s1"], "scorecard": ["k1"], "picked": ["p1"]}}}
        old_body = {"info": ["proprietary data", "Token: cdfac03d", "requests are logged"],
                    "userId": puid,
                    "collections": {"own": ["a1", "b2", "a1"], "wishlist": ["w1", "w2"], "safelocksOwn": ["s1"]},
                    "status": "200 OK"}
        # --- dual-endpoint modes: exercise the new -> old fallback ---
        if m == "new503_old_ok":  return send(503, {"error": "unavailable"}) if is_new else send(200, old_body)
        if m == "new429_old_ok":  return send(429, {"error": "slow"}) if is_new else send(200, old_body)
        if m == "both_503":       return send(503, {"error": "unavailable"})
        if m == "both_404":       return send(404, {"error": "nope"})
        if m == "auth_both":      return send(401, {"error": "unauth"}) if is_new else send(403, {"error": "forbidden"})
        # --- single-endpoint modes drive the NEW endpoint; OLD 404s so a
        #     new-side soft failure ends in the combined error (old unused) ---
        if is_old:             return send(404, {"error": "old-not-used-here"})
        body = new_body
        if m == "ok":          return send(200, body)
        if m == "empty":       body["data"]["collections"] = {"own": [], "wishlist": []}; return send(200, body)
        if m == "ints":        body["data"]["collections"] = {"own": [111, 222], "wishlist": []}; return send(200, body)
        if m == "junk":        body["data"]["collections"] = {"own": ["ok1", None, {"x": 1}, [], "", "ok2"], "wishlist": ["w"]}; return send(200, body)
        if m == "no_cols":     body["data"].pop("collections"); return send(200, body)
        if m == "no_userid":   body["data"].pop("userId"); return send(200, body)
        if m == "wrong_user":  body["data"]["userId"] = "SOMEONE_ELSE"; return send(200, body)
        if m == "404":         return send(404, {"error": "not found"})
        if m == "429":         return send(429, {"error": "slow down"})
        if m == "500":         return send(500, {"error": "boom"})
        if m == "503":         return send(503, {"error": "unavailable"})
        if m == "html":        return send(200, "<html>nope</html>", "text/html")
        return send(200, body)

srv = socketserver.TCPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
ns["LPU_USER_API"] = f"http://127.0.0.1:{port}/services/api/v1/users/"
ns["LPU_PROFILE_API"] = f"http://127.0.0.1:{port}/API/profile/"
# fetch + _read_profile_endpoint share ns as their __globals__, so setting the
# names in ns re-points both endpoints at the local server.
fetch.__globals__["LPU_USER_API"] = ns["LPU_USER_API"]
fetch.__globals__["LPU_PROFILE_API"] = ns["LPU_PROFILE_API"]

P = F = 0
def chk(n, c, x=""):
    global P, F
    ok = bool(c); P += ok; F += (not ok)
    print(("  ok " if ok else "  FAIL ") + n + ("" if ok else f"  {x}"))
def expect_err(mode, uid=UID, cls=Err):
    MODE["m"] = mode
    try:
        fetch(uid); return None
    except cls as ex:
        return str(ex)

chk("shipped endpoint is the v8.0.6 new-host user API (api.lpubelts.com, no /services), no token",
    SHIPPED_USER_API == "https://api.lpubelts.com/api/v1/users/",
    SHIPPED_USER_API)

CALLS.clear(); MODE["m"] = "ok"
own, wish = fetch(UID)
chk("new shape parses own + wishlist", own == {"a1", "b2"} and wish == {"w1", "w2"}, (own, wish))
chk("a healthy new endpoint is used ALONE — one call, no fallback to the old one",
    CALLS == [("new", UID)], CALLS)
# v8.0.3 (safes) + v8.0.4 (scorecard/picked): read own+wishlist ONLY.
chk("safelocksOwn / scorecard / picked are NOT folded in",
    "s1" not in own and "k1" not in own and "p1" not in own, str(own))
chk("duplicate ids collapsed", len(own) == 2)
# the phone reads LPU directly on the hosted copy — it must ignore the same
# key the desktop ignores, or the two would disagree about the same profile.
_ph = io.open(_paths.PHONE_SRC, encoding="utf-8").read()
chk("the phone page ignores safelocksOwn too",
    'lpuIds(cols, ["own"])' in _ph and 'lpuIds(cols, ["own", "safelocksOwn"])' not in _ph)
_srv = io.open(_paths.PHONE_SERVED, encoding="utf-8").read()
chk("…and both copies of the page agree", _srv == _ph)

MODE["m"] = "ints"
o, w = fetch(UID)
chk("numeric ids coerced to strings", o == {"111", "222"}, o)
MODE["m"] = "junk"
o, w = fetch(UID)
chk("junk inside the lists is dropped, not fatal", o == {"ok1", "ok2"} and w == {"w"}, (o, w))
MODE["m"] = "no_cols"
o, w = fetch(UID)
chk("missing collections key -> empty sets (valid)", o == set() and w == set(), (o, w))
MODE["m"] = "no_userid"
o, w = fetch(UID)
chk("missing userId is tolerated", o == {"a1", "b2"} and w == {"w1", "w2"})
MODE["m"] = "empty"
o, w = fetch(UID)
chk("B1: empty collection (200, matching userId) -> empty sets, NO error", o == set() and w == set(), (o, w))

e = expect_err("wrong_user")
chk("REFUSES a different member's profile (hard stop, never falls through)",
    e and "different member" in e, e)

print("\n== the shape parser handles BOTH endpoint shapes (tested directly) ==")
# new nested shape
no, nw = parse({"metadata": {}, "data": {"userId": UID,
        "collections": {"own": ["a1", "b2"], "wishlist": ["w1"], "safelocksOwn": ["s9"]}}}, UID)
chk("new nested {data:{collections}} shape parses (safes ignored)",
    no == {"a1", "b2"} and nw == {"w1"}, (no, nw))
# OLD flat shape (the /API/profile/ fallback) — no "data" wrapper
oo, ow = parse({"info": ["…"], "userId": UID,
        "collections": {"own": ["a1", "b2"], "wishlist": ["w1"], "safelocksOwn": ["s9"]},
        "status": "200 OK"}, UID)
chk("OLD flat {userId,collections,status} shape parses the SAME way",
    oo == {"a1", "b2"} and ow == {"w1"}, (oo, ow))
def parse_err(data):
    try:
        parse(data, UID); return None
    except Err as ex:
        return str(ex)
chk("wrong member refused in the flat shape too",
    "different member" in (parse_err({"userId": "SOMEONE_ELSE",
        "collections": {"own": ["x"]}, "status": "200 OK"}) or ""))
chk("no data / no collections -> shape error",
    "unexpected response shape" in (parse_err({"metadata": {}}) or ""))
chk("collections as a non-dict -> shape error",
    "unexpected response shape" in (parse_err({"data": {"userId": UID, "collections": ["x"]}}) or ""))

print("\n== the two-endpoint fallback (Sept 2026: LPU 503'd the NEW API) ==")
# THE FIX: new endpoint 503, old token'd endpoint still up -> collection loads.
CALLS.clear(); MODE["m"] = "new503_old_ok"
o, w = fetch(UID)
chk("new 503 -> FALLS BACK to the old token'd endpoint and loads the collection",
    o == {"a1", "b2"} and w == {"w1", "w2"}, (o, w))
chk("…and it tried new FIRST, then old (one call each)",
    CALLS == [("new", UID), ("old", UID)], CALLS)
CALLS.clear(); MODE["m"] = "new429_old_ok"
o, w = fetch(UID)
chk("a 429 on the new endpoint also falls back to the old one", o == {"a1", "b2"}, o)
# both endpoints down -> the clear LPU-side message
e = expect_err("both_503")
chk("BOTH down (503) -> 'temporarily unavailable, LPU's end, try again' message",
    e and "503" in e and "temporarily unavailable" in e and "LPU's end" in e
    and "try again" in e.lower(), e)
e = expect_err("both_404")
chk("BOTH 404 -> plain 'no profile with that id'", e and "no profile" in e, e)
e = expect_err("auth_both", cls=KeyErr)
chk("refused on both (401/403) -> ProfileKeyRejected, says check for updates",
    e and "refused this request" in e and "Check for updates" in e, e)
e = expect_err("500")     # new 500 (soft), old 404 (soft) -> combined read error
chk("a 500 that neither endpoint recovers from surfaces the http code", e and "500" in e, e)
e = expect_err("html")    # new 200-but-HTML, old 404 -> combined read error
chk("HTML from new + old down -> reported, not a crash", e and ("JSON" in e or "read" in e), e)

# BOTH endpoints unreachable -> plain "couldn't reach", never a Firestore route
ns["LPU_USER_API"] = "http://127.0.0.1:1/services/api/v1/users/"
ns["LPU_PROFILE_API"] = "http://127.0.0.1:1/API/profile/"
fetch.__globals__["LPU_USER_API"] = ns["LPU_USER_API"]
fetch.__globals__["LPU_PROFILE_API"] = ns["LPU_PROFILE_API"]
try:
    fetch(UID); chk("unreachable host -> error", False)
except Err as ex:
    chk("both endpoints unreachable -> 'couldn't reach', not a crash",
        "couldn't reach" in str(ex), str(ex))
srv.shutdown()
print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
