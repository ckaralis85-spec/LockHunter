"""Differential probe over the marketplace parsers, driven by the REAL
captured pages in tests/fixtures.

These are the biggest single thing the refactor moved. A parser that came out
of the move subtly changed would produce different rows from the same bytes,
which is exactly what this compares.
"""
import sys, io, os, inspect
sys.argv = ["lock_hunter.py"]
import _bootstrap, _paths                      # noqa: F401
import lock_hunter as lh

FIX = [f for f in sorted(os.listdir(_paths.FIXTURES)) if f.endswith(".html")]
PARSERS = sorted(n for n in dir(lh)
                 if n.startswith("_parse_") and callable(getattr(lh, n))
                 and n not in ("_parse_ebay_api_items", "_parse_listings_json",
                               "_parse_price", "_parse_price_bound"))
PRODUCED = {}
out = ["parsers: %d  fixtures: %d" % (len(PARSERS), len(FIX))]
for fx in FIX:
    html = io.open(os.path.join(_paths.FIXTURES, fx), encoding="utf-8",
                   errors="replace").read()
    for p in PARSERS:
        f = getattr(lh, p)
        try:
            if len(inspect.signature(f).parameters) != 1:
                continue
        except (TypeError, ValueError):
            continue
        _nrows = 0
        try:
            rows = f(html) or []
            _nrows = len(rows)
            head = [tuple(str(x)[:60] for x in r[:2]) for r in rows[:3]]
            r = "%d rows %r" % (len(rows), head)
        except Exception as e:
            r = "%s" % type(e).__name__
        PRODUCED.setdefault(p, 0)
        PRODUCED[p] += _nrows
        out.append("%-28s %-46s %s" % (p, fx[:44], r))

SITES = [n for n in sorted(dir(lh)) if n.startswith("search_") and n.endswith("_direct")]
out.append("site adapters: %d" % len(SITES))
for fx in FIX:
    html = io.open(os.path.join(_paths.FIXTURES, fx), encoding="utf-8",
                   errors="replace").read()
    lh._scrape_get = lambda *a, **k: (200, html)
    for s in SITES:
        f = getattr(lh, s)
        _nrows = 0
        try:
            rows = f("hänglås", lambda m: None) or []
            _nrows = len(rows)
            r = "%d listing(s) %r" % (len(rows), sorted(
                (str(x.get("title"))[:40] for x in rows))[:2])
        except Exception as e:
            r = "%s" % type(e).__name__
        PRODUCED.setdefault(s, 0)
        PRODUCED[s] += _nrows
        out.append("%-30s %-46s %s" % (s, fx[:44], r))
# How much of this is really being compared. 43 of the 84 parsers and adapters
# return 0 rows on EVERY fixture, so gutting one of them ("return []") changes
# nothing here and the differential stays green. Printing the split means the
# number is part of the compared output: if a parser that DID produce rows
# stops producing them, the tally moves and the differential goes red even if
# the rows themselves are re-ordered away.
_never = sorted(n for n, hits in sorted(PRODUCED.items()) if not hits)
out.append("")
out.append("parsers/adapters that produced rows on at least one fixture: %d"
           % (len(PRODUCED) - len(_never)))
out.append("parsers/adapters that produced nothing on every fixture   : %d"
           % len(_never))
for _n in _never:
    out.append("   silent: %s" % _n)
print("\n".join(out))
