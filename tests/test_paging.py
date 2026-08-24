"""Deeper searches: page 2 and 3 on the sites where paging is verified.

Until v8.0.2 every adapter but Leboncoin asked for page 1 and stopped, so a
lock sitting on page 3 of a busy marketplace was not "missed" — it was never
requested. Marketplace search pages sort by relevance or recency, not by
usefulness to a collector.

Two properties matter and both are asserted here by running the thing:

  * an interactive single search is STILL one request per site — the user is
    waiting, and page 1 is where the good matches are;
  * a wishlist/priority hunt goes deeper, but stops the moment continuing
    cannot help: nothing new, a short page, or a page parameter the site
    turned out to ignore.

That last one is the safety net. A guessed page parameter is worse than none,
because most sites answer an unknown query argument by serving page 1 again —
you would pay three times the requests for three copies of the same rows and
never know. _paged_probe notices and drops the site from the table.

Run: python tests/test_paging.py
"""
import io
import os
import re
import sys
import tempfile

os.environ["HOME"] = tempfile.mkdtemp(prefix="lh-paging-")

import _bootstrap                      # noqa: F401  (stub tkinter + sys.path)
import _paths

sys.argv = ["lock_hunter.py"]
from lockhunter.marketplaces import probes as P      # noqa: E402
from lockhunter.net import transport as T            # noqa: E402

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


FX = io.open(os.path.join(_paths.FIXTURES,
                          "04a3c446-h_ngl_s___K_p__s_lj_p__Tradera.html"),
             encoding="utf-8", errors="replace").read()
CALLS = []


def _shift(html, n):
    """The same page with different listing ids — a genuine page 2."""
    return re.sub(r"/item/(\d+)",
                  lambda m: "/item/%d" % (int(m.group(1)) + n * 1000000), html)


def _server(pages):
    def get(url, *a, **k):
        CALLS.append(url)
        m = re.search(r"paging=(\d+)|[?&]page=(\d+)", url)
        n = int(m.group(1) or m.group(2)) if m else 1
        return (200, pages[min(n, len(pages)) - 1])
    return get


def run(pages, hunting, site="Tradera"):
    """`hunting` = is a BATCH hunt running (the real gate).

    deep=True is passed either way ON PURPOSE: it is True for every search in
    the app, so a test that gated on it would pass while proving nothing."""
    del CALLS[:]
    T._scrape_get = P._scrape_get = _server(pages)
    if hunting:
        P.batch_block_arm()
    try:
        rows = P.search_tradera_direct(u"h\u00e4ngl\u00e5s", lambda m: None,
                                       deep=True)
    finally:
        if hunting:
            P.batch_block_disarm()
    return list(CALLS), rows


_REAL_PARAMS = dict(P._PAGE_PARAM)


def restore():
    P._PAGE_PARAM.clear()
    P._PAGE_PARAM.update(_REAL_PARAMS)


print("== the page parameters are verified, not guessed ==")
chk("there is a page-parameter table", bool(P._PAGE_PARAM))
chk("every entry uses a {p} placeholder",
    all("{p}" in v for v in P._PAGE_PARAM.values()), str(P._PAGE_PARAM))
# each key must be a name an adapter really passes to the probe
src = io.open(os.path.join(_paths.REPO_ROOT, "lockhunter", "marketplaces",
                           "probes.py"), encoding="utf-8").read()
unmatched = [k for k in P._PAGE_PARAM if '"%s"' % k not in src]
chk("every key matches a real adapter's site name", not unmatched,
    str(unmatched))
chk("the depth cap is small", 2 <= P._DEEP_MAX_PAGES <= 5,
    str(P._DEEP_MAX_PAGES))
chk("there is a pause between pages on one host", P._PAGE_PAUSE >= 0.5,
    str(P._PAGE_PAUSE))

print("== `deep` is NOT the gate, because it is always True ==")
# self.deep_var is an inert leftover (created True, no checkbox), and the
# phone forces deep=True on single searches as well. Gating paging on it
# would page every search in the app. The gate is "a batch hunt is running".
chk("the app exposes a batch-hunt predicate", hasattr(P, "_batch_block_armed"))
chk("it is False outside a hunt", not P._batch_block_armed())
P.batch_block_arm()
chk("…and True inside one", P._batch_block_armed())
P.batch_block_disarm()

print("== an interactive single search is still ONE request ==")
calls, rows = run([FX, _shift(FX, 1), _shift(FX, 2)], hunting=False)
chk("one request", len(calls) == 1, str(len(calls)))
chk("no page parameter on it", "paging=" not in calls[0], calls[0][-40:])
one_page = len(rows)
chk("…and it still returns listings", one_page > 0, str(one_page))

print("== a hunt goes deeper, and gets more ==")
restore()
calls, rows = run([FX, _shift(FX, 1), _shift(FX, 2)], hunting=True)
chk("three pages requested", len(calls) == 3, str(len(calls)))
chk("pages 2 and 3 carry the parameter",
    all("paging=" in c for c in calls[1:]), str(calls[1:]))
chk("roughly three times the listings", len(rows) >= one_page * 2,
    "%d vs %d on one page" % (len(rows), one_page))

print("== it stops when there is nothing more to get ==")
restore()
calls, rows = run([FX, "<html><body>no results</body></html>"], hunting=True)
chk("an empty page 2 ends it", len(calls) == 2, str(len(calls)))
chk("…and page 1's listings are kept", len(rows) == one_page,
    "%d vs %d" % (len(rows), one_page))

print("== a page parameter the site IGNORES costs one request, once ==")
restore()
calls, rows = run([FX, FX, FX], hunting=True)      # page 2 repeats page 1
chk("it stops after the repeat", len(calls) == 2, str(len(calls)))
chk("no duplicate listings are kept", len(rows) == one_page,
    "%d vs %d" % (len(rows), one_page))
chk("…and the site is dropped from the table so it never pays again",
    "Tradera" not in P._PAGE_PARAM)
calls2, _rows2 = run([FX, FX, FX], hunting=True)
chk("…proved: the next hunt asks for one page only", len(calls2) == 1,
    str(len(calls2)))
restore()

print("== a site with no verified parameter is never paged ==")
restore()
P._PAGE_PARAM.pop("Tradera", None)
calls, rows = run([FX, _shift(FX, 1)], hunting=True)
chk("no second request", len(calls) == 1, str(len(calls)))
restore()

print("== paging respects the batch latch ==")
restore()
# arm ONCE and drive the adapter directly - batch_block_arm() clears the
# strike and dropped tables, so re-arming inside the helper would wipe the
# very state this is testing (it did, and the check went green on 3 requests).
P.batch_block_arm()
try:
    P._probe_stats_note("Tradera", http=403)
    P._probe_stats_note("Tradera", http=403)      # two strikes = dropped
    chk("(setup) Tradera really is latched off",
        "Tradera" in dict(P.batch_block_dropped()),
        str(dict(P.batch_block_dropped())))
    del CALLS[:]
    T._scrape_get = P._scrape_get = _server([FX, _shift(FX, 1), _shift(FX, 2)])
    P.search_tradera_direct(u"h\u00e4ngl\u00e5s", lambda m: None, deep=True)
    chk("a latched-off site is not paged", len(CALLS) <= 1, str(len(CALLS)))
finally:
    P.batch_block_disarm()
    restore()

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
