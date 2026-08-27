"""Extracts the CURRENT shipped profile-API client from lock_hunter.py and
drives it against a local server that returns LPU's exact documented shape."""
import os
import io
import _paths
import _source
import re, json, threading, http.server, socketserver, sys, urllib.parse
import requests

SRC = open(_paths.LOCK_HUNTER, encoding="utf-8").read()
L = SRC.split("\n")
def grab(name):
    """The source of one top-level def/class/const, from whichever
    application file holds it. Delegated to tests/_source.py so a name
    can move between refactor phases without this suite being
    rewritten."""
    return _source.grab(name)
ns = {"re": re, "requests": requests, "VERSION": "7.0.1"}
for n in ("LPU_PROFILE_API", "LPU_APP_TOKEN", "ProfileApiError", "ProfileKeyRejected", "_lpu_api_payload",
          "_lpu_api_ids", "fetch_profile_via_api"):
    exec(compile(grab(n), n, "exec"), ns)
fetch = ns["fetch_profile_via_api"]; Err = ns["ProfileApiError"]; KeyErr = ns["ProfileKeyRejected"]
SHIPPED_API = ns["LPU_PROFILE_API"]      # captured before the test points it at the local server

NOTICE = ["This is proprietary data and may not be used without express written permission.",
          "We require any entities using using this data in any way to honor the LPUbelts.com Privacy Policy, found at https://lpubelts.com/#/privacy",
          "Token: cdfac03d", "Token Holder: LockHunter",
          "All requests are logged and monitored."]
MODE = {"m": "ok"}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        tok = (q.get("token") or [""])[0]; uid = (q.get("id") or [""])[0]
        m = MODE["m"]
        def send(code, body, ctype="application/json"):
            b = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b))); self.end_headers()
            self.wfile.write(b)
        if tok != "goodtoken": return send(403, {"status": "403 Forbidden"})
        payload = {"status": "200 OK", "userId": uid,
                   "collections": {"own": ["a1", "b2", "a1"],
                                   "safelocksOwn": ["s1"],
                                   "wishlist": ["w1", "w2"]}}
        if m == "ok":            return send(200, [NOTICE, payload])
        if m == "reordered":     return send(200, [payload, NOTICE])
        if m == "extra":         return send(200, [NOTICE, payload, {"x": 1}])
        if m == "bare":          return send(200, payload)
        if m == "wrong_user":    payload["userId"] = "SOMEONE_ELSE"; return send(200, [NOTICE, payload])
        if m == "empty":         payload["collections"] = {"own": [], "wishlist": []}; return send(200, [NOTICE, payload])
        if m == "json401":       payload["status"] = "401 Unauthorized"; payload.pop("collections"); return send(200, [NOTICE, payload])
        if m == "json418":       payload["status"] = "418 No Such User"; payload.pop("collections"); return send(200, [NOTICE, payload])
        if m == "status_err":    payload["status"] = "500 Internal Server Error"; return send(200, [NOTICE, payload])
        if m == "html":          return send(200, "<html>nope</html>", "text/html")
        if m == "429":           return send(429, {"status": "429"})
        if m == "500":           return send(500, {"status": "500"})
        if m == "missing_keys":  payload["collections"] = {"own": ["a1"]}; return send(200, [NOTICE, payload])
        if m == "ints":          payload["collections"] = {"own": [111, 222], "wishlist": []}; return send(200, [NOTICE, payload])
        if m == "no_userid":     payload.pop("userId"); return send(200, [NOTICE, payload])
        return send(200, [NOTICE, payload])

srv = socketserver.TCPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
ns["LPU_PROFILE_API"] = f"http://127.0.0.1:{port}/profile/"
fetch.__globals__["LPU_PROFILE_API"] = ns["LPU_PROFILE_API"]

P = F = 0
def chk(n, c, x=""):
    global P, F
    ok = bool(c); P += ok; F += (not ok)
    print(("  ok " if ok else "  FAIL ") + n + ("" if ok else f"  {x}"))
def expect_err(mode, uid="U1", token="goodtoken", contains=""):
    MODE["m"] = mode
    try:
        fetch(uid, token); return None
    except Err as ex:
        return str(ex)

chk("shipped endpoint is the /API/profile/ one Ferf gave (2026-08-17)", SHIPPED_API == "https://explore.lpubelts.com/API/profile/", SHIPPED_API)
chk("shipped app token is cdfac03d", ns["LPU_APP_TOKEN"] == "cdfac03d")
MODE["m"] = "ok"
own, wish = fetch("U1", "goodtoken")
chk("their exact format parses", own == {"a1","b2"} and wish == {"w1","w2"}, (own, wish))
# v8.0.3 REVERSES this. safelocksOwn used to be folded into owned, which made
# the app's header disagree with lpubelts.com by exactly the number of safes a
# member holds (Ferf: 670 vs 668). LPU keeps safes on a separate track with a
# separate dataset that Lock Hunter does not sync, so a folded-in safe id had
# no name, no belt and no page — it could not be listed, hunted or compared,
# only counted. "Keep safes off of the import and lock hunter."
chk("safelocksOwn is NOT folded into owned", "s1" not in own, str(own))
chk("…and the count now matches what lpubelts.com shows for that member",
    len(own) == 2, str(own))
# the phone reads LPU directly on the hosted copy — it must not keep the key
# the desktop dropped, or the two would disagree about the same profile.
_ph = io.open(_paths.PHONE_SRC, encoding="utf-8").read()
chk("the phone page ignores safelocksOwn too",
    'lpuIds(cols, ["own"])' in _ph and 'lpuIds(cols, ["own", "safelocksOwn"])' not in _ph)
_srv = io.open(_paths.PHONE_SERVED, encoding="utf-8").read()
chk("…and both copies of the page agree", _srv == _ph)
chk("duplicate ids collapsed", len(own) == 2)
for mode, label in (("reordered","payload first"), ("extra","third element added"),
                    ("bare","bare object, no wrapper")):
    MODE["m"] = mode
    o, w = fetch("U1", "goodtoken")
    chk(f"tolerates {label}", o == {"a1","b2"} and w == {"w1","w2"}, (mode, o, w))
MODE["m"] = "missing_keys"
o, w = fetch("U1", "goodtoken")
chk("missing wishlist key -> empty, not a crash", o == {"a1"} and w == set())
MODE["m"] = "ints"
o, w = fetch("U1", "goodtoken")
chk("numeric ids coerced to strings", o == {"111","222"})
MODE["m"] = "no_userid"
o, w = fetch("U1", "goodtoken")
chk("missing userId is tolerated", o and w)
e = expect_err("wrong_user")
chk("REFUSES a different member's profile", e and "different member" in e, e)
# v6.2.11 (B1): an empty collection is a valid answer, not an error
MODE["m"] = "empty"
o, w = fetch("U1", "goodtoken")
chk("B1: empty collection (200, matching userId) -> empty sets, NO error", o == set() and w == set(), (o, w))
# v6.2.11 (B5): a refused key has its own exception type
MODE["m"] = "ok"
try:
    fetch("U1", "badtoken"); chk("B5: HTTP 403 -> ProfileKeyRejected", False)
except KeyErr as ex:
    chk("B5: HTTP 403 -> ProfileKeyRejected (a ProfileApiError), says Lock Hunter's access / check for updates", isinstance(ex, Err) and "refused this request" in str(ex) and "Check for updates" in str(ex), str(ex))
MODE["m"] = "json401"
try:
    fetch("U1", "goodtoken"); chk("B5: in-JSON 401 -> ProfileKeyRejected", False)
except KeyErr as ex:
    chk("B5: in-JSON '401 Unauthorized' -> ProfileKeyRejected", "refused this request" in str(ex), str(ex))
MODE["m"] = "json418"
try:
    fetch("U1", "goodtoken"); chk("in-JSON 418 -> error", False)
except KeyErr:
    chk("in-JSON 418 is NOT a key rejection", False)
except Err as ex:
    chk("in-JSON '418 No Such User' -> plain 'no profile with that id' (not a key error)", "no profile" in str(ex), str(ex))
e = expect_err("status_err")
chk("non-200 status field -> error", e and "500" in e, e)
e = expect_err("html")
chk("HTML response -> error", e and "JSON" in e, e)
e = expect_err("429")
chk("429 -> rate-limit message", e and "rate-limit" in e, e)
e = expect_err("500")
chk("500 -> plain http error", e and "HTTP 500" in e, e)
e = expect_err("ok", token="badtoken")
chk("bad token -> 'refused Lock Hunter's access … check for updates' (no per-member key to fix)", e and "refused this request" in e and "Check for updates" in e and "lpulocks.com" not in e, e)
ns["LPU_PROFILE_API"] = "http://127.0.0.1:1/profile/"
fetch.__globals__["LPU_PROFILE_API"] = ns["LPU_PROFILE_API"]
try:
    fetch("U1", "goodtoken"); chk("unreachable host -> error", False)
except Err as ex:
    chk("unreachable host -> error, not a crash", "couldn't reach" in str(ex))
srv.shutdown()
print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
