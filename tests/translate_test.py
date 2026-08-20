"""Tests for the FREE title-translation feature with a MOCKED network:
translate_titles_free batching + misalignment fallback, _needs_translation,
_display_title, and the _maybe_translate_async guards (no scan, no retry
loop after failure). No real network calls are made."""
import sys, os, queue, types, time
import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

FAILS = []
def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond: FAILS.append(name)

# ---- fake gtx endpoint --------------------------------------------------
TRANSLATIONS = {
    "Замок врезной Mottura": "Mortise lock Mottura",
    "Vorhängeschloss ABUS": "Padlock ABUS",
    "hangslot met sleutel": "padlock with key",
}
calls = {"n": 0, "mode": "ok"}

class FakeResp:
    def __init__(s, code, payload): s.status_code = code; s._p = payload
    def json(s): return s._p

def fake_get(url, params=None, headers=None, timeout=None):
    calls["n"] += 1
    assert "translate" in url
    q = params["q"]
    if calls["mode"] == "down":
        return FakeResp(503, None)
    lines = q.split("\n")
    if calls["mode"] == "misaligned" and len(lines) > 1:
        # simulate segment drift: one fewer line than sent
        seg = "\n".join(TRANSLATIONS.get(l, l) for l in lines[:-1])
        return FakeResp(200, [[[seg, q, None]]])
    seg = "\n".join(TRANSLATIONS.get(l, l) for l in lines)
    return FakeResp(200, [[[seg, q, None]]])

# Patch the module that actually calls requests. This used to be
# `lh.requests = ...` and worked because there was one namespace and one
# binding; translation moved into lockhunter/services/translation.py, and
# lock_hunter.py does not import requests at all any more, so that line
# patched a name nothing reads and this suite watched a stub that was
# never called.
import lockhunter.services.translation as _lhtrans
_lhtrans.requests = types.SimpleNamespace(get=fake_get)
# the fallback transport must NEVER hit the real network in tests: stub it to
# fail by default; individual tests re-stub it to probe the fallback path
lh._scrape_get = lambda *a, **k: (503, "")

print("=== translate_titles_free: batched happy path ===")
got = lh.translate_titles_free(list(TRANSLATIONS))
chk("all titles translated", got == TRANSLATIONS, f"got {got}")
chk("one batched request", calls["n"] == 1, f"{calls['n']} calls")

print("=== misaligned batch falls back to per-title ===")
calls["n"] = 0; calls["mode"] = "misaligned"
got = lh.translate_titles_free(list(TRANSLATIONS))
chk("fallback still translates everything", got == TRANSLATIONS, f"got {got}")
chk("fallback = 1 batch + 3 singles", calls["n"] == 4, f"{calls['n']} calls")

print("=== endpoint down: empty result, no per-title retry storm ===")
calls["n"] = 0; calls["mode"] = "down"
got = lh.translate_titles_free(["Замок врезной Mottura"])
chk("down endpoint -> {}", got == {})
chk("down endpoint: exactly 1 request (no fallback storm)", calls["n"] == 1,
    f"{calls['n']} calls")
# 40 titles = 3 batches, but two consecutive failures abort the run
calls["n"] = 0
got = lh.translate_titles_free([f"Замок номер {i}" for i in range(40)])
chk("down endpoint: aborts after 2 failed batches", got == {} and calls["n"] == 2,
    f"{calls['n']} calls")

print("=== browser-transport fallback when plain requests are blocked ===")
import json as _json, urllib.parse as _up
calls["n"] = 0; calls["mode"] = "down"      # plain requests fail...
def fake_scrape(url, status_cb=None, label="", timeout=None, attempts=1):
    q = _up.parse_qs(_up.urlparse(url).query)["q"][0]
    lines = q.split("\n")
    seg = "\n".join(TRANSLATIONS.get(l, l) for l in lines)
    return 200, _json.dumps([[[seg, q, None]]])
lh._scrape_get = fake_scrape                 # ...but the scrape transport works
got = lh.translate_titles_free(["Замок врезной Mottura"])
chk("fallback transport translates when requests blocked",
    got == {"Замок врезной Mottura": "Mortise lock Mottura"}, f"got {got}")
lh._scrape_get = lambda *a, **k: (503, "")   # restore failing stub

print("=== embedded newline in a title cannot misalign the batch ===")
calls["n"] = 0; calls["mode"] = "ok"
nl_title = "Замок врезной Mottura\nс защёлкой"     # stored title with \n
TRANSLATIONS["Замок врезной Mottura с защёлкой"] = "Mortise lock Mottura with latch"
got = lh.translate_titles_free([nl_title, "Vorhängeschloss ABUS"])
chk("newline title: keyed by ORIGINAL, translated via cleaned text",
    got.get(nl_title) == "Mortise lock Mottura with latch"
    and got.get("Vorhängeschloss ABUS") == "Padlock ABUS", f"got {got}")
chk("newline title: still one batched request", calls["n"] == 1, f"{calls['n']}")

print("=== _display_title ===")
calls["mode"] = "ok"
lh._TRANSLATE_CACHE.clear()
lh._TRANSLATE_CACHE["Замок врезной Mottura"] = "Mortise lock Mottura"
class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v
s = types.SimpleNamespace(translate_var=Var(True))
D = lh.LockHunter._display_title
chk("cached translation shown when on",
    D(s, "Замок врезной Mottura") == "Mortise lock Mottura")
chk("uncached foreign falls back to gloss",
    "[lock" in D(s, "Замок сувальдный Abloy"))
chk("english passes through", D(s, "Abus padlock") == "Abus padlock")
s_off = types.SimpleNamespace(translate_var=Var(False))
chk("off: gloss even when cached",
    "[" in D(s_off, "Замок врезной Mottura") or
    D(s_off, "Замок врезной Mottura") != "Mortise lock Mottura")

print("=== _maybe_translate_async guards ===")
class MappedOverlay:
    def __init__(s, mapped): s.m = mapped
    def winfo_ismapped(s): return s.m
def mk(on=True, scanning=False, hunting=False, titles=()):
    w = types.SimpleNamespace()
    w.translate_var = Var(on)
    w._wishlist_hunt_running = hunting
    w.scan_overlay = MappedOverlay(scanning)
    w._visible_titles = list(titles)
    w.q = queue.Queue()
    return w
M = lh.LockHunter._maybe_translate_async
lh._TRANSLATE_CACHE.clear(); lh._TRANSLATE_FAILED.clear()

w = mk(on=False, titles=["Замок врезной Mottura"])
M(w)
chk("off: no thread", not getattr(w, "_translating", False))
w = mk(scanning=True, titles=["Замок врезной Mottura"])
M(w)
chk("mid-scan: deferred", not getattr(w, "_translating", False))
w = mk(hunting=True, titles=["Замок врезной Mottura"])
M(w)
chk("mid-hunt: deferred", not getattr(w, "_translating", False))
w = mk(titles=["Abus padlock"])
M(w)
chk("english-only: nothing to do", not getattr(w, "_translating", False))

# real run: thread fetches, caches, queues refresh
w = mk(titles=list(TRANSLATIONS))
M(w)
for _ in range(100):
    if not getattr(w, "_translating", True): break
    time.sleep(0.05)
chk("worker finished", w._translating is False)
chk("cache filled", lh._TRANSLATE_CACHE.get("Vorhängeschloss ABUS") == "Padlock ABUS")
msgs = [w.q.get() for _ in range(w.q.qsize())]
chk("refresh queued", ("refresh_table", None) in msgs)
chk("status logged", any(m[0] == "status" and "Translated" in str(m[1]) for m in msgs))

print("=== failure marks titles, no retry loop ===")
lh._TRANSLATE_CACHE.clear(); lh._TRANSLATE_FAILED.clear()
calls["mode"] = "down"
w = mk(titles=["Замок врезной Mottura"])
M(w)
for _ in range(100):
    if not getattr(w, "_translating", True): break
    time.sleep(0.05)
chk("failed title recorded", "Замок врезной Mottura" in lh._TRANSLATE_FAILED)
calls["n"] = 0
w2 = mk(titles=["Замок врезной Mottura"])
M(w2)
time.sleep(0.2)
chk("failed title NOT retried on next refresh", calls["n"] == 0
    and not getattr(w2, "_translating", False))

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
