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
ns = {"re": re, "requests": requests, "VERSION": "8.0.4", "urllib": urllib}
for n in ("LPU_USER_API", "ProfileApiError", "ProfileKeyRejected",
          "_lpu_api_ids", "_profile_ids_new", "fetch_profile_via_api"):
    exec(compile(grab(n), n, "exec"), ns)
fetch = ns["fetch_profile_via_api"]; Err = ns["ProfileApiError"]; KeyErr = ns["ProfileKeyRejected"]
SHIPPED_USER_API = ns["LPU_USER_API"]     # captured before we point it local

UID = "abcdef1234567890"
MODE = {"m": "ok"}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        puid = urllib.parse.unquote(path.rsplit("/", 1)[-1])
        m = MODE["m"]
        def send(code, body, ctype="application/json"):
            b = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b))); self.end_headers()
            self.wfile.write(b)
        if not path.startswith("/services/api/v1/users/"):
            return send(404, {"error": "wrong path"})
        body = {"metadata": {"source": "firebase", "fetchedDateTime": "t"},
                "data": {"userId": puid, "displayName": "X",
                         "collections": {"own": ["a1", "b2", "a1"],
                                         "wishlist": ["w1", "w2"],
                                         "safelocksOwn": ["s1"],
                                         "scorecard": ["k1"],
                                         "picked": ["p1"]}}}
        if m == "ok":          return send(200, body)
        if m == "empty":       body["data"]["collections"] = {"own": [], "wishlist": []}; return send(200, body)
        if m == "ints":        body["data"]["collections"] = {"own": [111, 222], "wishlist": []}; return send(200, body)
        if m == "junk":        body["data"]["collections"] = {"own": ["ok1", None, {"x": 1}, [], "", "ok2"], "wishlist": ["w"]}; return send(200, body)
        if m == "no_cols":     body["data"].pop("collections"); return send(200, body)
        if m == "no_userid":   body["data"].pop("userId"); return send(200, body)
        if m == "wrong_user":  body["data"]["userId"] = "SOMEONE_ELSE"; return send(200, body)
        if m == "no_data":     body.pop("data"); return send(200, body)
        if m == "list_cols":   body["data"]["collections"] = ["x"]; return send(200, body)
        if m == "404":         return send(404, {"error": "not found"})
        if m == "401":         return send(401, {"error": "unauthorized"})
        if m == "403":         return send(403, {"error": "forbidden"})
        if m == "429":         return send(429, {"error": "slow down"})
        if m == "500":         return send(500, {"error": "boom"})
        if m == "html":        return send(200, "<html>nope</html>", "text/html")
        return send(200, body)

srv = socketserver.TCPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
ns["LPU_USER_API"] = f"http://127.0.0.1:{port}/services/api/v1/users/"
fetch.__globals__["LPU_USER_API"] = ns["LPU_USER_API"]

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

chk("shipped endpoint is the new /services/api/v1/users/ one, no token",
    SHIPPED_USER_API == "https://explore.lpubelts.com/services/api/v1/users/",
    SHIPPED_USER_API)

MODE["m"] = "ok"
own, wish = fetch(UID)
chk("new shape parses own + wishlist", own == {"a1", "b2"} and wish == {"w1", "w2"}, (own, wish))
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
chk("REFUSES a different member's profile", e and "different member" in e, e)
e = expect_err("no_data")
chk("no data block -> shape error", e and "unexpected response shape" in e, e)
e = expect_err("list_cols")
chk("collections as a non-empty list -> shape error", e and "unexpected response shape" in e, e)
e = expect_err("404")
chk("404 -> plain 'no profile with that id' (not a key error)", e and "no profile" in e, e)
e = expect_err("429")
chk("429 -> rate-limit message", e and "rate-limit" in e, e)
e = expect_err("500")
chk("500 -> plain http error", e and "HTTP 500" in e, e)
e = expect_err("html")
chk("HTML response -> 'didn't return JSON'", e and "JSON" in e, e)
# 401/403 -> ProfileKeyRejected (the new endpoint is open, so this is the
# "Lock Hunter's access changed, check for updates" case, kept from the old).
e = expect_err("401", cls=KeyErr)
chk("HTTP 401 -> ProfileKeyRejected, says access changed / check for updates",
    e and "refused this request" in e and "Check for updates" in e, e)
e = expect_err("403", cls=KeyErr)
chk("HTTP 403 -> ProfileKeyRejected too", e and "refused this request" in e, e)

# unreachable host -> plain "couldn't reach", no fallback anywhere
ns["LPU_USER_API"] = "http://127.0.0.1:1/services/api/v1/users/"
fetch.__globals__["LPU_USER_API"] = ns["LPU_USER_API"]
try:
    fetch(UID); chk("unreachable host -> error", False)
except Err as ex:
    chk("unreachable host -> error, not a crash", "couldn't reach" in str(ex), str(ex))
srv.shutdown()
print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
