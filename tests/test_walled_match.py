"""v8.0.3: listings from the Chrome extension are matched against the lock
NAME, exactly as every direct probe is.

Ferf, 2026-08-26: "Why are these searching pulling so much that doesn't match.
With locks only its pulling abloy locks but not those models or even close."

_bridge_results stored whatever the extension handed back, against whichever
lock was being searched. No name check at all. Every direct probe does
parse -> _match_tokens(title, _lock_tokens(lock_name)) -> store; this path
skipped the middle step, which is why his results table had a Cliq Go cylinder
and a LOB combination lock filed under "abloy 260", and why Gumtree AU's
default page — the SAME 32 rows for eight different locks — went in wholesale.

"Locks only" did not help: that is the lock/not-lock classifier, which is why
the junk still carried a [lock] tag. The name was never looked at.

The log told the same story if you read the two shapes side by side:
    Tradera(50 parsed/0 matched)          <- direct probe: parsed, then matched
    Allegro -> 64 listing(s) (64 new)     <- walled: parsed == stored

Run: python tests/test_walled_match.py
"""
import io
import os
import sqlite3
import sys
import tempfile
import types

import _bootstrap                      # noqa: F401  (stub tkinter + sys.path)
import _paths
import lock_hunter as lh

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp
lh.DB_PATH = os.path.join(tmp, "t.db")
lh.LOG_PATH = os.path.join(tmp, "t.log")
lh.CFG_PATH = os.path.join(tmp, "c.json")
lh.IMG_DIR = os.path.join(tmp, "img")
lh.init_db()


def feed(lock, rows, site="Allegro"):
    """Run the REAL _bridge_results and report what survived."""
    msgs = []
    ui = types.SimpleNamespace(_search_gen=0,
                               q=types.SimpleNamespace(put=msgs.append))
    ui._bridge_results = types.MethodType(lh.LockHunter._bridge_results, ui)
    n = ui._bridge_results({"gen": 0, "site": site, "lock": lock,
                            "rows": rows})
    status = " ".join(v for k, v in msgs if k == "status")
    conn = sqlite3.connect(lh.DB_PATH)
    kept = [r[0] for r in conn.execute(
        "SELECT title FROM listings WHERE lock_name=?", (lock,))]
    conn.close()
    return n, kept, status


print("== the rows off Ferf's own screen, filed under 'abloy 260' ==")
SCREEN = [
    {"title": "ABLOY EL460 Zamek elektryczny klamkowy 30/24 mm",
     "url": "https://allegro.pl/a1", "price": "2589"},
    {"title": "Wkładka dwustronna Cliq Go N351 30/30",
     "url": "https://allegro.pl/a2", "price": "1940"},
    {"title": "Zamek szyfrowy LOB C003 prawy 3 szt.",
     "url": "https://allegro.pl/a3", "price": "1995"},
    {"title": "Wkładka Abloy Protec2 CY322T 30/30",
     "url": "https://allegro.pl/a4", "price": "1399"},
    {"title": "ABLOY 260 hänglås med nyckel",
     "url": "https://allegro.pl/a5", "price": "99"},
]
n, kept, status = feed("abloy 260", SCREEN)
chk("only the lock actually named in the title is stored",
    kept == ["ABLOY 260 hänglås med nyckel"], kept)
chk("...a different Abloy MODEL is refused (EL460 is not a 260)",
    not any("EL460" in k for k in kept), kept)
chk("...and so is a Protec2", not any("Protec" in k for k in kept), kept)
chk("...a different make entirely is refused (Cliq Go, LOB)",
    not any(("Cliq" in k or "LOB" in k) for k in kept), kept)
chk("the status line says how many were dropped",
    "4 didn't match" in status, status)
chk("...and still reports what the extension returned",
    "5 listing(s)" in status, status)

print()
print("== Gumtree AU's default page: the same 32 rows for every lock ==")
# The log: 32 listing(s) for abloy 260 / 3087 / 3091 / 3095 / 685 / Abloy Easy
# / alpha 1000-10 / Ankerslot Infinity — 32 every time, (0 new) after the
# first, i.e. one identical set served regardless of the query.
DEFAULT_PAGE = [{"title": "Padlock heavy duty brass %d" % i,
                 "url": "https://www.gumtree.com.au/s-ad/%d" % i,
                 "price": "20"} for i in range(32)]
n, kept, status = feed("Ankerslot Infinity", DEFAULT_PAGE, site="Gumtree (AU)")
chk("a default page is refused in full — none of it names the lock",
    n == 0 and kept == [], (n, kept[:3]))
chk("...and says so rather than storing 32 rows of noise",
    "32 didn't match" in status, status)

print()
print("== a genuine hit still gets through ==")
n, kept, status = feed("Ankerslot Infinity", [
    {"title": "Ankerslot Infinity cylinder, 2 keys",
     "url": "https://allegro.pl/ok1", "price": "300"},
    {"title": "Ankerslot 3600 profile cylinder",
     "url": "https://allegro.pl/ok2", "price": "120"},
])
chk("the matching row is stored", "Ankerslot Infinity cylinder, 2 keys" in kept,
    kept)
chk("...and the near-miss is not", len(kept) == 1, kept)

print()
print("== the walled path and the direct probes share ONE matcher ==")
SRC = io.open(_paths.LOCK_HUNTER, encoding="utf-8").read()
i = SRC.index("def _bridge_results")
j = SRC.index("\n    def ", i + 10)
body = SRC[i:j]
chk("_bridge_results builds tokens from the lock name",
    "_lock_tokens(lock)" in body, body[:200])
chk("...and matches the title with the same helper the probes use",
    "_match_tokens(title, tokens)" in body)
chk("...before it inserts anything",
    body.index("_match_tokens") < body.index("_insert_listing_row"))

_probe_src = None
for _p in ([_paths.LOCK_HUNTER]
           + [os.path.join(_paths.REPO_ROOT, "lockhunter", "marketplaces",
                           "probes.py")]):
    _t = io.open(_p, encoding="utf-8").read()
    if "def _generic_probe" in _t:
        _k = _t.index("def _generic_probe")
        _probe_src = _t[_k:_t.index("\ndef ", _k + 10)]
        break
chk("the direct probes still use that same helper",
    _probe_src is not None and "_match_tokens(title, tokens)" in _probe_src)

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
