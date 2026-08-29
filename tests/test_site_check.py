"""v8.0.3: the site checker, and the two log lines that made it necessary.

The hunt log could say a site returned nothing. It could not say WHY, and the
three reasons need opposite responses:

    the site refused us          -> nothing to fix, stop asking so often
    the site had no results      -> nothing to fix at all
    the site had results we      -> OUR bug, and the only one of the three
    could not read                  that stays broken until someone acts

Mercari JP sat in the third bucket across two entire hunts. It answered HTTP
200 on every single search and its parser read zero rows out of every one,
and the log recorded that as part of "nothing parsed: 30 site(s)" — which is
exactly what a site with genuinely no Maglok padlocks looks like.

So: probes.py now NAMES the zero-parse sites, the end-of-batch line says what
each dropped site actually did, and tools/site_check.py asks every site once
and classifies the answer with evidence off the page itself.

What is worth pinning here is the ORDER of that classification, because the
tempting order is wrong. "The page has no item links" is not evidence of a
broken parser — an empty result set looks identical. The page's own words win
over any structural guess, and a parser that read rows is fine no matter what
else is on the page.

Run: python tests/test_site_check.py
"""
import io
import os
import re
import sys
import platform
import datetime

import _bootstrap                      # noqa: F401
import _paths

import lockhunter.marketplaces.probes as P
from lockhunter.version import VERSION

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "tools"))
import site_check as SC                # noqa: E402

FAILS = []
CHECKS = [0]


def chk(name, cond, detail=""):
    CHECKS[0] += 1
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


# ---------------------------------------------------------------------------
print("== 1. each verdict fires on its own evidence ==")

# UNKNOWN's shape: a big page, no product JSON, no no-results wording, and
# ONE stray listing link — too few to blame the parser, too many to call the
# page empty of them. Zero links is a JS shell (see §10) and is not this.
BIG_BORING = ("<html>" + ("<p>filler</p>" * 4000)
              + '<a href="/item/1">one</a></html>')
# A node only counts as a listing if it carries a NAME and a URL — see §11.
JSONLD = ('<html><script type="application/ld+json">'
          '{"@type":"Product","name":"Abloy PL 350","url":"/p/x/123"}'
          '</script></html>')
LINKS = "".join('<a href="/item/m%d">x</a>' % i for i in range(1, 6))

cases = [
    ("blocked 403",   (403, 0, 0, "<html>go away</html>", ""), "BLOCKED"),
    ("no response",   (0,   0, 0, "", ""),                     "BLOCKED"),
    ("none at all",   (None, 0, 0, "", ""),                    "BLOCKED"),
    ("healthy",       (200, 50, 3, "<html>x</html>", ""),      "OK"),
    ("read, no match",(200, 50, 0, "<html>x</html>", ""),      "NO MATCH"),
    ("empty EN",      (200, 0, 0, "<html>No results found</html>", ""), "EMPTY"),
    ("empty SV",      (200, 0, 0, u"<html>Inga träffar</html>", ""), "EMPTY"),
    ("empty JP",      (200, 0, 0, u"<html>検索結果は"
                                  u"ありません</html>", ""), "EMPTY"),
    ("empty DE",      (200, 0, 0, "<html>Keine Ergebnisse</html>", ""), "EMPTY"),
    ("walled",        (200, 0, 0, "<html>Just a moment...</html>", ""), "WALLED"),
    ("consent wall",  (200, 0, 0, "<html>Accept all cookies to continue</html>", ""),
                                                               "WALLED"),
    ("stale/jsonld",  (200, 0, 0, JSONLD, ""),                 "STALE PARSER"),
    ("stale/links",   (200, 0, 0, LINKS, ""),                  "STALE PARSER"),
    ("js shell",      (200, 0, 0, '<html><div id="root"></div></html>', ""),
                                                               "JS SHELL"),
    ("unknown",       (200, 0, 0, BIG_BORING, ""),             "UNKNOWN"),
    ("transport err", (None, 0, 0, "", "SSLError: handshake"), "ERROR"),
]
for label, args, want in cases:
    got, why = SC.classify(*args)
    chk("%-14s -> %s" % (label, want), got == want, "got %s (%s)" % (got, why))

# ---------------------------------------------------------------------------
print("\n== 2. the classification ORDER, which is the part that goes wrong ==")

# An empty result set very often ships the same JS skeleton a broken page
# does. If structure outranked the page's own words, every no-results search
# would be reported as a broken adapter and the report would be noise.
v, _ = SC.classify(200, 0, 0,
                   '<html><div id="root"></div><p>No results found</p></html>')
chk("empty wording beats the JS-shell shape", v == "EMPTY", v)

# ...and beats item links too: sites render "you might also like" carousels
# under a no-results message, which are real item links to unrelated things.
v, _ = SC.classify(200, 0, 0, "<html><p>No results found</p>" + LINKS + "</html>")
chk("empty wording beats stray item links", v == "EMPTY", v)

# A site that answered with rows is healthy even if the word captcha appears
# somewhere in 100 KB of footer.
v, _ = SC.classify(200, 40, 2, "<html>captcha no results</html>")
chk("a parser that read rows is OK regardless of page wording", v == "OK", v)

# ...and rows-but-no-match is its own answer, not "broken" and not "fine".
# On one narrow query it is the single most common healthy outcome there is,
# so calling it a bug would bury the real ones.
v, _ = SC.classify(200, 40, 0, "<html>x</html>")
chk("rows read but none matched is NO MATCH, not a bug", v == "NO MATCH", v)
chk("...and is not in the fix list", "NO MATCH" not in SC._ACTIONABLE)

# A non-200 is never explained by page content.
v, _ = SC.classify(403, 0, 0, "<html>No results found</html>")
chk("non-200 outranks the body", v == "BLOCKED", v)

# A transport error outranks everything, including a 200 body left over.
v, _ = SC.classify(200, 5, 5, "<html>x</html>", "Timeout")
chk("a transport error outranks a stale body", v == "ERROR", v)

# ---------------------------------------------------------------------------
print("\n== 3. the evidence is countable, not vibes ==")

dup = '<a href="/item/1"><img></a><a href="/item/1">t</a><a href="/item/1">p</a>'
chk("one listing linked three times counts once", SC.item_link_count(dup) == 1,
    SC.item_link_count(dup))
chk("five distinct listings count five", SC.item_link_count(LINKS) == 5,
    SC.item_link_count(LINKS))
chk("non-item links are not counted",
    SC.item_link_count('<a href="/help">h</a><a href="/login">l</a>') == 0)
chk("product JSON is read with the app's own reader",
    SC.jsonld_product_count(JSONLD) == 1)

# The report has to carry enough to FIX a parser without the whole page.
shapes = SC.link_shapes('<a href="/item/m52283696831">a</a>'
                        '<a href="/item/m99887766">b</a>')
chk("link shapes collapse the ids", shapes == ["/item/mN"], shapes)

# Two ceilings that keep a run bounded: at least 3 links before we call a
# page populated (one stray related-item link is not a result set)...
v, _ = SC.classify(200, 0, 0, '<a href="/item/1">a</a><a href="/item/2">b</a>')
chk("two stray item links are not enough to blame the parser",
    v != "STALE PARSER", v)
v, _ = SC.classify(200, 0, 0, '<a href="/item/1">a</a><a href="/item/2">b</a>'
                              '<a href="/item/3">c</a>')
chk("...three are", v == "STALE PARSER", v)

# ...and one product JSON node is enough on its own, because a page does not
# publish schema.org Product data about a result set it does not have.
v, _ = SC.classify(200, 0, 0, JSONLD)
chk("a single product JSON node is enough on its own", v == "STALE PARSER", v)

# ---------------------------------------------------------------------------
print("\n== 4. the checker reads the app's site list, it does not keep one ==")

reg = dict(SC._registry(P))
import inspect
src = inspect.getsource(P.run_extra_marketplace_probes)
declared = re.findall(r'"([^"]+)":\s*search_\w+,', src)
chk("every site in run_extra_marketplace_probes is checked",
    all(d in reg for d in declared),
    [d for d in declared if d not in reg])
chk("...and nothing extra is invented",
    all(k in declared or k.startswith("OLX") for k in reg),
    [k for k in reg if k not in declared and not k.startswith("OLX")])
chk("OLX is checked even though it is not in that dict by name",
    any(k.startswith("OLX") for k in reg))
chk("the count matches the hunt's (46 sites in Ferf's log)",
    len(reg) == len(declared) + 1, "%d vs %d+1" % (len(reg), len(declared)))
chk("every entry is callable", all(callable(v) for v in reg.values()))

# ---------------------------------------------------------------------------
print("\n== 5. the recorder observes; it must not change a fetch ==")

SENT = []


def fake_get(url, status_cb=lambda s: None, label="", **kw):
    SENT.append((url, label, tuple(sorted(kw))))
    return 200, "<html>body for %s</html>" % label


rec = SC._Recorder(fake_get)
st, text = rec("https://example.com/s?q=x", lambda m: None, label="Demo",
               headers={"a": "b"}, timeout=9)
chk("status passes through untouched", st == 200)
chk("body passes through untouched", text == "<html>body for Demo</html>")
chk("the url is not rewritten", SENT[0][0] == "https://example.com/s?q=x")
chk("kwargs reach the real transport", SENT[0][2] == ("headers", "timeout"))
chk("what came back is kept for the post-mortem",
    rec.by_label["Demo"][1] == 200 and "body for Demo" in rec.by_label["Demo"][2])

# A paged probe fetches twice. The 200 must win over a later failure, and the
# fuller body must win over a thinner one — otherwise page 2's empty tail
# would be what got classified.
rec2 = SC._Recorder(lambda u, cb=None, label="", **k:
                    (200, "x" * 500) if "p=1" in u else (403, "no"))
rec2("https://s/?p=1", lambda m: None, label="S")
rec2("https://s/?p=2", lambda m: None, label="S")
chk("a 200 outranks a later refusal for the same site",
    rec2.by_label["S"][1] == 200, rec2.by_label["S"][1])

rec3 = SC._Recorder(lambda u, cb=None, label="", **k:
                    (200, "x" * (500 if "p=1" in u else 10)))
rec3("https://s/?p=1", lambda m: None, label="S")
rec3("https://s/?p=2", lambda m: None, label="S")
chk("the fuller of two 200s is the one classified",
    len(rec3.by_label["S"][2]) == 500, len(rec3.by_label["S"][2]))

# ---------------------------------------------------------------------------
print("\n== 6. end to end, through the real adapters ==")

MERCARI_ALIVE = ("<html><body>"
                 + "".join('<a href="/item/m%d" aria-label="Maglok padlock %d">'
                           'x</a>' % (i, i) for i in range(1, 6))
                 + "<span>¥3,500</span></body></html>")

_real_get = P._scrape_get
import lockhunter.net.transport as T
_real_T = T._scrape_get


def route(url, status_cb=lambda s: None, label="", **kw):
    if "mercari" in url:
        return 200, MERCARI_ALIVE
    if "tradera" in url:
        return 403, "<html>no</html>"
    if "catawiki" in url:
        return 200, "<html>No results found</html>"
    return 200, '<html><div id="root"></div></html>'


try:
    P._scrape_get = route
    T._scrape_get = route
    res, _sec = SC.run("Maglok", only="Mercari,Tradera,Catawiki,Delcampe",
                       quiet=True)
finally:
    P._scrape_get = _real_get
    T._scrape_get = _real_T

chk("four sites checked", len(res) == 4, sorted(res))
chk("a live Mercari page reads as OK",
    res["Mercari JP"]["verdict"] == "OK", res["Mercari JP"])
chk("...with the rows the real parser actually read",
    res["Mercari JP"]["parsed"] == 5, res["Mercari JP"]["parsed"])
chk("...and the real search url was used, not a copy",
    "jp.mercari.com/search?keyword=Maglok" in res["Mercari JP"]["url"],
    res["Mercari JP"]["url"])
chk("a refusal reads as BLOCKED", res["Tradera"]["verdict"] == "BLOCKED")
chk("a no-results page reads as EMPTY", res["Catawiki"]["verdict"] == "EMPTY")
chk("an app skeleton reads as JS SHELL", res["Delcampe"]["verdict"] == "JS SHELL")

# The failure this whole thing exists for: 200, and our parser reads nothing.
# A page that is fine and an adapter that is not. The listing links are all
# still there and still say /item/<id>; the TITLE simply moved out of the
# anchor into a sibling, so our parser -- which reads the title from inside
# the <a> and skips a row without one -- returns nothing from a page that
# plainly has eight listings on it. That is the whole failure this checker
# exists to name, and it is invisible from a row count alone.
MERCARI_SHELL = ("<html><body>"
                 + "".join('<div class="card"><a href="/item/m%d">'
                           '<img src="/t%d.jpg"></a>'
                           '<p class="title">Maglok padlock</p></div>' % (i, i)
                           for i in range(1, 9))
                 + "</body></html>")
try:
    P._scrape_get = lambda u, cb=None, label="", **k: (200, MERCARI_SHELL)
    T._scrape_get = P._scrape_get
    res2, _ = SC.run("Maglok", only="Mercari", quiet=True)
finally:
    P._scrape_get = _real_get
    T._scrape_get = _real_T

m = res2["Mercari JP"]
chk("a 200 with unreadable listings is named a STALE PARSER",
    m["verdict"] == "STALE PARSER", m)
chk("...and the report carries the shape needed to fix it",
    m["shapes"] == ["/item/mN"], m["shapes"])

txt = SC.report(res2, "Maglok", 1.0)
chk("the report puts the fixable ones first and prints the evidence",
    "ADAPTERS TO FIX" in txt and "/item/mN" in txt)
chk("the report names the site and its url",
    "Mercari JP" in txt and "jp.mercari.com" in txt)

# A run must never latch sites off — a health check that stops asking after
# two refusals cannot report on the sites it stopped asking.
chk("the batch latch is disarmed for a health check",
    not P._batch_block_armed())

# ---------------------------------------------------------------------------
print("\n== 7. the log lines that pointed here ==")

P._probe_stats_reset()          # section 6 left live stats behind
P._probe_stats_note("Alpha", http=200, parsed=9, matched=1)
P._probe_stats_note("Mercari JP", http=200, parsed=0, matched=0)
P._probe_stats_note("Bravo", http=200, parsed=0, matched=0)
lines = P._probe_summary_lines(
    ["Alpha", "Mercari JP", "Bravo"],
    {"Alpha": [{"x": 1}], "Mercari JP": [], "Bravo": []})
joined = " | ".join(lines)
chk("zero-parse sites are named, not counted",
    "Mercari JP" in joined and "Bravo" in joined, joined)
chk("...under wording that says what it means",
    "nothing parsed" in joined, joined)
chk("...and the count is still there", "nothing parsed (2)" in joined, joined)

# The end-of-batch line used to claim every dropped site "refused twice".
# That stopped being true when ambiguous statuses got a 10-strike threshold.
chk("an unambiguous refusal reports two strikes",
    P.batch_block_drop_reason(403) == u"HTTP 403 ×2",
    P.batch_block_drop_reason(403))
chk("an ambiguous status reports ten",
    P.batch_block_drop_reason(404) == u"HTTP 404 ×10",
    P.batch_block_drop_reason(404))
chk("Gumtree UK's invented 247 reports ten",
    P.batch_block_drop_reason(247).endswith(u"×10"),
    P.batch_block_drop_reason(247))
chk("a dead connection reads as no response, not HTTP 0",
    P.batch_block_drop_reason(0) == u"no response ×2",
    P.batch_block_drop_reason(0))
chk("None is treated as no response too",
    P.batch_block_drop_reason(None) == u"no response ×2")

src_lh = open(os.path.join(_ROOT, "lock_hunter.py"), encoding="utf-8").read()

# Grep the file and this passes for the wrong reason -- or fails for one, on
# the comment that explains the fix. What matters is whether the phrase can
# still reach a LOG LINE, so ask the parse tree about string literals only.
# (The gallery bug got through a text grep the same way.)
import ast as _ast
_lits = [n.value for n in _ast.walk(_ast.parse(src_lh))
         if isinstance(n, _ast.Constant) and isinstance(n.value, str)]
chk("no log line can still say 'refusing twice'",
    not any("refusing twice" in s or "refused twice" in s for s in _lits),
    [s[:60] for s in _lits if "refus" in s and "twice" in s])
chk("...and the sentence it was replaced with is a literal in the file",
    any("dropped after repeated" in s for s in _lits))
chk("...and it imports the helper it calls",
    re.search(r"from lockhunter\.marketplaces\.probes import \(", src_lh)
    and "batch_block_drop_reason" in src_lh.split(
        "from lockhunter.marketplaces.probes import (")[1][:4000])

# ---------------------------------------------------------------------------
print("\n== 8. it ships with the app, so it cannot drift out of date ==")

chk("tools/site_check.py is in the tree",
    os.path.exists(os.path.join(_ROOT, "tools", "site_check.py")))
bat = os.path.join(_ROOT, "CHECK-SITES.bat")
chk("CHECK-SITES.bat is in the tree", os.path.exists(bat))
bt = open(bat, encoding="utf-8", errors="replace").read()
chk("the .bat prefers the installed venv (curl_cffi lives there, and without "
    "browser-TLS a dozen sites answer 403 that answer 200 in the app)",
    ".venv\\Scripts\\python.exe" in bt)
chk("the .bat runs the shipped checker", "tools\\site_check.py" in bt)
chk("the .bat writes a report file to send",
    "site-check-report.txt" in bt)
chk("the .bat explains every verdict it can print",
    all(v in bt for v in ("OK", "EMPTY", "BLOCKED", "WALLED", "JS SHELL",
                          "STALE PARSER")))
# It gets double-clicked, and a double-click cannot pass a query — so the
# first run checked "padlock" when the question was about a specific lock.
chk("the .bat asks for a lock name when none was passed in",
    "set /p" in bt and "if not defined QUERY" in bt, bt[:0])
chk("...and still falls back to a default on a bare Enter",
    'if not defined QUERY set "QUERY=padlock"' in bt)
chk("...and a query passed on the command line still wins",
    bt.index('set "QUERY=%~1"') < bt.index("set /p"))

# ---------------------------------------------------------------------------
print("\n== 9. one adapter hardened where it was brittle for no reason ==")

# Mercari's anchor pattern demanded (a) at least one attribute BEFORE href
# and (b) a double quote. A page can drop either without changing in any way
# a reader would notice, and the adapter would go to zero rows and stay
# there -- which, before section 7's log change, was invisible.
for label, markup in (
        ("attributes before href",
         '<a class="c" href="/item/m123">Maglok</a>'),
        ("href as the first attribute",
         '<a href="/item/m123" class="c">Maglok</a>'),
        ("single-quoted href",
         "<a class='c' href='/item/m123'>Maglok</a>"),
        ("plain numeric id",
         '<a href="/item/998877" class="c">Maglok</a>'),
):
    rows = P._parse_mercari_jp(markup)
    chk("Mercari reads %s" % label, len(rows) == 1, rows)

rows = P._parse_mercari_jp('<a href="/item/m123" '
                           'aria-label="Abloy PL 350 padlock">.</a>')
chk("...and still prefers a longer aria-label to empty link text",
    rows and rows[0][0] == "Abloy PL 350 padlock", rows)

# Loosening a pattern is only safe if it did not start matching other things.
chk("a non-item link is still not a listing",
    P._parse_mercari_jp('<a href="/help" class="c">Maglok</a>') == [])
chk("an item path on another host is not rewritten to Mercari",
    all("jp.mercari.com/item/" in r[2]
        for r in P._parse_mercari_jp('<a href="/item/m1">a</a>')))

# ---------------------------------------------------------------------------
print("\n== 10. what the first live run actually found ==")
# Ferf ran CHECK-SITES.bat against 46 sites. 21 OK, 3 EMPTY, 6 BLOCKED,
# 6 WALLED, 7 JS SHELL — and three the report told us to fix. Two were real
# adapter bugs and the report carried enough to fix both without the page.

# Mercari JP came back EMPTY, in Japanese: 該当する商品がありません. Not broken
# at all — an English query on a Japanese site. Two turns of assuming the
# parser was dead, settled by one line of the site's own text.
v, why = SC.classify(200, 0, 0,
                     u"<html><body>該当する商品がありません</body></html>")
chk("a Japanese no-results page is EMPTY, not a broken parser",
    v == "EMPTY", "%s / %s" % (v, why))

# Maltapark: 73 item links on the page, 0 read. The id moved out of the query
# string into the path.
MALTA = ('<a href="/listings/category/12">Cat</a>'
         '<a href="/item/details/994422">Brass padlock with keys</a>'
         '<a href="/listings/section/3">Sect</a>')
rows = P._parse_maltapark(MALTA)
chk("Maltapark reads the new /item/details/N links",
    len(rows) == 1 and rows[0][2].endswith("/item/details/994422"), rows)
chk("...and still reads the legacy ?adid= form",
    len(P._parse_maltapark(
        '<a href="searchresult.asp?adid=771">Legacy padlock</a>')) == 1)
chk("...and does NOT mistake the nav links beside them for listings",
    P._parse_maltapark('<a href="/listings/category/12">Cat</a>'
                       '<a href="/listings/section/3">Sect</a>') == [])

# Bazoš: the adapter asked for a relative href and the page has none — the
# cross-category search links straight out to the category SUBDOMAINS.
BAZ = ('<a href="https://pc.bazos.cz/inzerat/183771234/visaci-zamek.php">'
       'Visaci zamek</a>'
       '<a href="https://sport.bazos.cz/inzerat/183771999/zamek-na-kolo.php">'
       'Zamek na kolo</a>'
       '<a href="/inzerat/12345/stary-zamek.php">Stary zamek</a>'
       '<a href="https://www.bazos.cz/kategorie.php">Kategorie</a>')
_real = P._scrape_get
P._scrape_get = lambda *a, **k: (200, BAZ)
try:
    rows = P.search_bazos_cz_direct("zamek", lambda s: None)
finally:
    P._scrape_get = _real
_urls = sorted(r["url"] for r in rows)
chk("Bazoš reads the absolute subdomain links it is actually given",
    len(_urls) == 3, _urls)
chk("...keeping each listing on its own subdomain",
    any("pc.bazos.cz" in u for u in _urls)
    and any("sport.bazos.cz" in u for u in _urls), _urls)
chk("...and a relative href still resolves against www",
    any(u.startswith("https://www.bazos.cz/inzerat/12345/") for u in _urls),
    _urls)
chk("...and a category page is not a listing",
    not any("kategorie" in u for u in _urls), _urls)

# Yad2: 118 KB and not one listing link. No parser fixes that.
chk("a big page with zero listing links is a JS SHELL, not UNKNOWN",
    SC.classify(200, 0, 0, "<html>" + "<p>x</p>" * 5000 + "</html>")[0]
    == "JS SHELL")
chk("...and the verdict admits the other explanation",
    "do not recognise" in SC.classify(
        200, 0, 0, "<html>" + "<p>x</p>" * 5000 + "</html>")[1])
chk("...while one or two stray links on a big page stay UNKNOWN",
    SC.classify(200, 0, 0, "<html>" + "<p>x</p>" * 5000
                + '<a href="/item/1">a</a></html>')[0] == "UNKNOWN")
chk("a Next.js skeleton is recognised by its own root id",
    SC.classify(200, 0, 0,
                '<html><div id="__next"></div>'
                + '<a href="/x">y</a>' * 200 + "</html>")[0] == "JS SHELL")

# Yahoo Auctions JP printed "0 bytes, 50 parsed" — a contradiction. It fetches
# through its own transport, so the recorder never sees a body.
_r = {"Yahoo": {"site": "Yahoo", "url": "u", "http": 200, "bytes": 0,
                "captured": False, "parsed": 50, "matched": 1, "returned": 1,
                "verdict": "OK", "detail": "50 parsed, 1 matched the query",
                "seconds": 1.0, "shapes": []}}
_txt = SC.report(_r, "padlock", 1.0)
chk("an uncaptured body reports n/a bytes, not 0",
    "n/a" in _txt and " 0 " not in _txt.split("Yahoo")[1][:30], _txt)
chk("...and says why the body is missing",
    "own transport" in _txt, _txt)

# ---------------------------------------------------------------------------
print("\n== 11. the checker's own false positive, from the second live run ==")
# It told me to fix Gumtree UK's parser. That parser reads JSON-LD FIRST and
# had returned 28 rows out of 28 on the same site one query earlier. What the
# page actually held was two bare Offer nodes — a price with nothing attached.
# _jsonld_products returns those deliberately (a parser meets them nested
# inside a Product), but on their own they are not a listing anybody could
# have read, and counting them as evidence sent me at working code.
_OFFER = ('<script type="application/ld+json">'
          '{"@type":"Offer","price":"12","priceCurrency":"GBP"}</script>')
_PROD = ('<script type="application/ld+json">'
         '{"@type":"Product","name":"Abloy PL 350","url":"/p/x/123"}</script>')
_NONAME = ('<script type="application/ld+json">'
           '{"@type":"Product","url":"/p/x/1"}</script>')
_BULK = "<p>filler</p>" * 4000

chk("a bare Offer node is not counted as a listing",
    SC.jsonld_product_count(_OFFER * 2) == 0)
chk("a Product with no name is not counted either",
    SC.jsonld_product_count(_NONAME) == 0)
chk("a Product with a name AND a url is",
    SC.jsonld_product_count(_PROD) == 1)
chk("...so an empty page carrying two Offers is not called a broken parser",
    SC.classify(200, 0, 0, "<html>" + _OFFER * 2 + _BULK + "</html>")[0]
    != "STALE PARSER",
    SC.classify(200, 0, 0, "<html>" + _OFFER * 2 + _BULK + "</html>"))
chk("...while one real listing node still is",
    SC.classify(200, 0, 0, "<html>" + _PROD + _BULK + "</html>")[0]
    == "STALE PARSER")
chk("...and the count reaches the report",
    "1 JSON-LD product node" in
    SC.classify(200, 0, 0, "<html>" + _PROD + _BULK + "</html>")[1])

# The one ambiguity the checker cannot resolve from a single query: a site
# with no results, that does not say so in words we know, is indistinguishable
# from a shell. Twelve sites answered "no results" for Maglok in their own
# languages; the ones that did not say it read as JS SHELL. The report has to
# admit that rather than let it be read as a fault list.
_r = {"S": {"site": "S", "url": "u", "http": 200, "bytes": 50000,
            "captured": True, "parsed": 0, "matched": 0, "returned": 0,
            "verdict": "JS SHELL", "detail": "d", "seconds": 1.0,
            "shapes": []}}
_txt = SC.report(_r, "Maglok", 1.0)
chk("the report warns that a no-results page looks like a shell",
    "NO RESULTS" in _txt and "padlock" in _txt, _txt)
_ok = {"S": dict(_r["S"], verdict="OK", parsed=9, matched=2)}
chk("...and does not say it when there is nothing to warn about",
    "NO RESULTS" not in SC.report(_ok, "Maglok", 1.0))

# ---------------------------------------------------------------------------
print("\n== 12. reports say what ran, without saying who ran it ==")

fixed = datetime.datetime(2026, 8, 29, 12, 18, 53,
                          tzinfo=datetime.timezone.utc)
meta = SC.diagnostic_metadata(now=fixed)
chk("timestamp is unambiguous UTC",
    meta["started_utc"] == "2026-08-29T12:18:53Z",
    meta["started_utc"])
chk("app version and source/packaged mode are reported",
    "Lock Hunter %s" % VERSION in meta["build"]
    and ("source" in meta["build"] or "packaged" in meta["build"]),
    meta["build"])
chk("git revision is reported without a branch or remote",
    "git " in meta["build"] and "github.com" not in meta["build"],
    meta["build"])
chk("OS, architecture and Python are reported",
    platform.python_implementation() in meta["runtime"]
    and platform.python_version() in meta["runtime"]
    and platform.machine() in meta["runtime"], meta["runtime"])
chk("the network libraries needed to compare transports are reported",
    all(name in meta["network_libraries"]
        for name in ("curl_cffi", "requests", "urllib3", "certifi")),
    meta["network_libraries"])
chk("the active transport order is explicit",
    ("curl_cffi" in meta["transport"] or "requests only" in meta["transport"])
    and "requests" in meta["transport"], meta["transport"])

meta_txt = SC.report(_ok, "Maglok", 1.0, meta)
chk("report prints the diagnostic header",
    all(label in meta_txt for label in
        ("started:", "build:", "runtime:", "network libraries:",
         "transport:", "curl build:", "Python TLS:", "privacy:")),
    meta_txt[:500])
chk("report says the browser extension was not tested",
    "Chrome extension/browser bridge not tested" in meta_txt, meta_txt[:500])
chk("report states the privacy boundary",
    all(word in meta_txt for word in
        ("no IP", "hostname", "username", "Wi-Fi", "local timezone")),
    meta_txt[:500])

# ---------------------------------------------------------------------------
print("\nRESULT: %d passed, %d failed" % (CHECKS[0] - len(FAILS), len(FAILS)))
if FAILS:
    print("FAILURES:")
    for f in FAILS:
        print("   - %s" % f)
sys.exit(1 if FAILS else 0)
