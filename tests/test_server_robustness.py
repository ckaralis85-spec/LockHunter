"""The two LAN servers must not fall over on a malformed request body.

Both `_WalledBridge` and `_PhoneServer` listen on the local network, so
anything on the same Wi-Fi can post to them. Both parsed the body like this:

    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except Exception:
        payload = {}
    ...
    lock_name = str(payload.get("lock") or "")      # <- outside the try

Valid JSON is not necessarily an OBJECT. A body of `null`, `[]`, `"x"` or
`123` parses without raising, so the except never fires and .get() dies with
AttributeError — the handler thread blows up, the connection is dropped with
no response, and a traceback is printed. Reproduced against a live server
before the fix; this suite is what keeps it fixed.

Run: python tests/test_server_robustness.py
"""
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

import _bootstrap                        # noqa: F401  (stub tkinter + sys.path)
import _paths                            # noqa: F401

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


sys.argv = ["lock_hunter.py"]
import lock_hunter as lh                 # noqa: E402

TMP = tempfile.mkdtemp(prefix="lh-robust-")
lh.APP_DIR = TMP
lh.DB_PATH = os.path.join(TMP, "d.db")
lh.LOG_PATH = os.path.join(TMP, "l.log")
lh.CFG_PATH = os.path.join(TMP, "c.json")
lh.IMG_DIR = os.path.join(TMP, "img")
lh.init_db()

# valid JSON that is not an object, plus genuinely broken input
BAD_BODIES = [b"null", b"[]", b'"a string"', b"123", b"4.5", b"true", b"false",
              b"[1,2,3]", b"not json at all", b"", b"{", b'{"a":']

TOKEN = "tok0123456789"


def post(port, path, body, token=TOKEN):
    req = urllib.request.Request(
        "http://127.0.0.1:%d%s?token=%s" % (port, path, token),
        data=body, method="POST",
        headers={"Content-Type": "application/json", "X-LH-Token": token})
    try:
        r = urllib.request.urlopen(req, timeout=10)
        return r.status, None
    except urllib.error.HTTPError as e:
        return e.code, None                      # an HTTP answer IS an answer
    except Exception as e:
        return None, type(e).__name__            # no answer at all = the bug


print("== _PhoneServer /api/search ==")
srv = lh._PhoneServer(
    TOKEN, page_bytes=b"<html></html>", version=lh.VERSION,
    profile={"url": "", "uid": ""}, run_search=lambda *a, **k: [],
    get_priority=lambda: [], get_wishlist=lambda: [], get_hidden=lambda: [],
    get_medians=lambda: {}, get_rarity=lambda: {}, get_baseline=lambda: set(),
    record_results=lambda *a, **k: None, hide_url=lambda u: None,
    get_collection=lambda: {"ok": True, "own": [], "wish": []},
    fetch_profile=lambda uid, fresh=False: (set(), set()))
srv.start()
time.sleep(0.4)
chk("the phone server started", srv.port is not None, str(srv.port))
if srv.port:
    for body in BAD_BODIES:
        code, err = post(srv.port, "/api/search", body)
        chk("body %-16r gets an HTTP answer, not a dropped connection"
            % body.decode("utf-8", "replace")[:16], code is not None, str(err))
    code, _ = post(srv.port, "/api/search", b'{"lock":"Abloy"}')
    chk("a well-formed search still works", code == 200, str(code))
    code, _ = post(srv.port, "/api/search", b"null", token="WRONG")
    chk("a bad token is still rejected before the body matters",
        code in (401, 403), str(code))
srv.stop()

# The bridge half is DEFENSIVE, not a regression test. _WalledBridge.do_POST
# never calls payload.get() itself — it hands the body to _on_results /
# _on_captcha, both already inside try/except — so a non-dict body returned
# 200 before the isinstance guard as well as after it. A reviewer proved that
# by reverting the guard and watching these same checks stay green. They are
# kept because the guard makes the two servers consistent and because the
# first .get() somebody adds to that handler would otherwise reopen the bug,
# but they are not evidence that anything was broken here.
print("== _WalledBridge /results (defensive: this half was never broken) ==")
_got = []
br = lh._WalledBridge(TOKEN, on_results=lambda gen, rows: _got.append((gen, rows)),
                      on_captcha=lambda p: None, version=lh.VERSION)
started = br.start()
chk("the walled bridge started", bool(started) and br.port is not None, str(br.port))
if br.port:
    for body in BAD_BODIES:
        code, err = post(br.port, "/results", body)
        chk("bridge: body %-16r still answers over HTTP"
            % body.decode("utf-8", "replace")[:16], code is not None, str(err))
    code, _ = post(br.port, "/results", json.dumps(
        {"gen": 1, "rows": []}).encode())
    chk("a well-formed post still works", code == 200, str(code))
br.stop()

print()
print("RESULT:", "ALL PASS" if not FAILS else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
