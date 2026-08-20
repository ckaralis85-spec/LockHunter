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
        try:
            rows = f(html) or []
            head = [tuple(str(x)[:60] for x in r[:2]) for r in rows[:3]]
            r = "%d rows %r" % (len(rows), head)
        except Exception as e:
            r = "%s" % type(e).__name__
        out.append("%-28s %-46s %s" % (p, fx[:44], r))

SITES = [n for n in sorted(dir(lh)) if n.startswith("search_") and n.endswith("_direct")]
out.append("site adapters: %d" % len(SITES))
for fx in FIX:
    html = io.open(os.path.join(_paths.FIXTURES, fx), encoding="utf-8",
                   errors="replace").read()
    lh._scrape_get = lambda *a, **k: (200, html)
    for s in SITES:
        f = getattr(lh, s)
        try:
            rows = f("hänglås", lambda m: None) or []
            r = "%d listing(s) %r" % (len(rows), sorted(
                (str(x.get("title"))[:40] for x in rows))[:2])
        except Exception as e:
            r = "%s" % type(e).__name__
        out.append("%-30s %-46s %s" % (s, fx[:44], r))
print("\n".join(out))
