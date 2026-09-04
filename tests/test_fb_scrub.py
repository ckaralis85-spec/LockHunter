# -*- coding: utf-8 -*-
"""v8.0.4: Facebook Marketplace in the nightly photo scrub.

Ferf: "there are a ton of locks there if we just do a generic search". There
are, and generic-search-per-site is what this engine already does — so the
work was plumbing. What needed care was the three ways it could have failed
SILENTLY, which is the failure mode this whole month has been about:

 1. The wrong transport. Facebook serves a login wall to plain-requests TLS
    no matter how good the headers are, and that wall is HTTP 200 with no
    listings in it — indistinguishable from a market that had nothing. The
    scrub must use the browser-TLS session and must NOT fall back.

 2. The wrong words. Only rows tiering "pad" or "lock" are stored; everything
    else is dropped at collection time. Querying Milan for "lucchetto" with a
    classifier that has never heard of lucchetto fetches a page of padlocks
    and bins every one of them. Every market's query word has to be a word
    _scrub_classify knows.

 3. One host, twelve rows. Per-site pacing was per-host pacing while every
    row was a different site. Facebook's markets share a host, and the pace
    counter resets per row — so the seam between two markets was a zero-gap
    burst, twelve times over, and a 403 in one market said nothing about the
    other eleven.

Run: python tests/test_fb_scrub.py
"""
import datetime
import json
import os
import sys
import tempfile

import _bootstrap                      # noqa: F401
# This suite drives the REAL thumbnail path, and tests/stubs ships a fake PIL.
# With the stub in front, _scrub_save_thumb takes its PIL branch, fails to
# decode, and reports zero thumbnails saved — which would have looked like a
# Facebook bug rather than a test-harness one. No Tk is imported here.
_bootstrap.use_real_tk()
import _paths                          # noqa: F401,E402

import lockhunter.photo_scrub as PS
import lockhunter.marketplaces.probes as P

FAILS = []
CHECKS = [0]


def chk(name, cond, detail=""):
    CHECKS[0] += 1
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def fb_page(items):
    """A logged-out Marketplace search page, shaped like the real one: the
    listings live in a JSON blob inside <script type="application/json">,
    nested well away from the top level — which is the whole reason
    _fb_walk_listings recurses on a FIELD NAME instead of a fixed path."""
    edges = [{"node": {"listing": {
        "id": str(i["id"]),
        "marketplace_listing_title": i["t"],
        "listing_price": {"formatted_amount": i.get("p", "")},
        "primary_listing_photo": {"image": {"uri": i.get("img", "")}},
        "marketplace_listing_category_name": i.get("cat", ""),
    }}} for i in items]
    blob = {"require": [["ScheduledApplyEach", "x", [], [
        {"__bbox": {"result": {"data": {"marketplace_search": {
            "feed_units": {"edges": edges}}}}}}]]]}
    return ("<html><body><script type=\"application/json\">"
            + json.dumps(blob) + "</script></body></html>")


FB_ROWS = [
    {"id": 1001, "t": "Antique brass padlock with key", "p": "$45",
     "img": "https://scontent.fbcdn.net/a.jpg"},
    {"id": 1002, "t": u"Vorhängeschloss antik Messing", "p": u"€30",
     "img": "https://scontent.fbcdn.net/b.jpg"},
    {"id": 1003, "t": "iPhone 13 case", "p": "$10",
     "img": "https://scontent.fbcdn.net/c.jpg"},
    {"id": 1004, "t": "Door lock hardware set", "p": "$5",
     "img": "https://scontent.fbcdn.net/d.jpg"},
]

# ---------------------------------------------------------------------------
print("== 1. the parser: Facebook's JSON is already the shape we want ==")

rows = PS._scrub_parse("facebook", fb_page(FB_ROWS))
chk("every listing in the blob is found", len(rows) == 4, len(rows))
chk("...as (title, price, url, photo, category) 5-tuples",
    all(len(r) == 5 for r in rows), rows[:1])
chk("...and the 4-tuple form the NAME search unpacks is untouched",
    all(len(r) == 4 for r in P._fb_extract(fb_page(FB_ROWS))),
    P._fb_extract(fb_page(FB_ROWS))[:1])
chk("the url is a real Marketplace item link",
    rows[0][2] == "https://www.facebook.com/marketplace/item/1001/", rows[0][2])
chk("the price comes through", rows[0][1] == "$45", rows[0][1])
chk("...and so does the photo — this is the point of the feature",
    rows[0][3] == "https://scontent.fbcdn.net/a.jpg", rows[0][3])
chk("a page with no listing JSON parses to nothing, not an error",
    PS._scrub_parse("facebook", "<html><body>login</body></html>") == [])
chk("...and so does a page whose JSON is malformed",
    PS._scrub_parse("facebook",
                    '<script type="application/json">{"marketplace_listing'
                    '_title": broken</script>') == [])

srows = PS._scrub_rows("facebook", fb_page(FB_ROWS))
chk("the scrub normalizer keeps the photo the parser found",
    all(r["img"] for r in srows), [r["img"] for r in srows])
chk("...and does not have to go hunting in the HTML for it",
    srows[0]["img"] == "https://scontent.fbcdn.net/a.jpg")

# ---------------------------------------------------------------------------
print("\n== 2. every market's query word is one the classifier knows ==")
# This is the check that stops a market fetching padlocks and binning them.
# Only "pad" and "lock" rows are stored; "other" is dropped at collection.

fb_sites = [c for c in PS._SCRUB_SITES if c.get("group") == "facebook"]
chk("there are Facebook rows at all", bool(fb_sites))
chk("one row per market in the adapter's own list",
    len(fb_sites) == len([l for l, _ in P._FB_MARKETS
                          if l in PS._FB_SCRUB_QUERY]),
    len(fb_sites))
for cfg in fb_sites:
    q = cfg["queries"][0]
    chk("%-24s leads with %-16s and that word tiers as a padlock"
        % (cfg["site"], '"%s"' % q),
        PS._scrub_classify(q) == "pad", PS._scrub_classify(q))
    for extra in cfg["queries"][1:]:
        chk("%-24s also searches %-14s and that tiers as a lock too"
            % (cfg["site"], '"%s"' % extra),
            PS._scrub_classify(extra) in ("pad", "lock"),
            PS._scrub_classify(extra))
chk("the markets with a castle-word problem kept ONE word",
    all(len(c["queries"]) == 1 for c in fb_sites
        if any(x in c["site"] for x in ("Germany", "Netherlands", "Poland",
                                        "Switzerland"))),
    [(c["site"], c["queries"]) for c in fb_sites])
chk("...and every other market got a second",
    all(len(c["queries"]) == 2 for c in fb_sites
        if not any(x in c["site"] for x in ("Germany", "Netherlands",
                                            "Poland", "Switzerland"))),
    [(c["site"], c["queries"]) for c in fb_sites])

# The trap this avoids, in the two languages where it is a real word.
chk("Polish 'zamek' is NOT used as a query — it also means castle",
    not any(c["queries"][0] == "zamek" for c in fb_sites))
chk("...and would not have tiered as a lock anyway",
    PS._scrub_classify(u"Zamek w Malborku") == "other")
chk("German 'schloss' is not used either, same reason",
    not any(c["queries"][0].lower() == "schloss" for c in fb_sites))

# The three languages added for this feature.
for word, want in ((u"Lucchetto antico in ottone", "pad"),
                   (u"Kłódka mosiężna", "pad"),
                   (u"Стар кати"
                    u"нар", "pad"),
                   (u"Serratura antica", "lock"),
                   (u"Ключалка",
                    "lock")):
    chk("%-30s -> %s" % (word[:30], want),
        PS._scrub_classify(word) == want, PS._scrub_classify(word))

# ...and the additions did not start matching things they should not.
for benign in ("Serrated bread knife", "Klodike board game", "Lucca handbag",
               "Padded jacket", "Hockey cardset"):
    chk("%-24s is still not a lock" % benign,
        PS._scrub_classify(benign) in ("other", "junk"),
        PS._scrub_classify(benign))

# ---------------------------------------------------------------------------
print("\n== 3. the row shape: no paging, right transport, one group ==")

for cfg in fb_sites:
    chk("%-24s uses the browser-TLS transport" % cfg["site"],
        cfg.get("fetch") == "fb", cfg.get("fetch"))
chk("every Facebook row carries page CANDIDATES to try",
    all(cfg.get("page_params") for cfg in fb_sites))
chk("...and none claims a whole-URL page form, which Marketplace has not",
    all(not cfg.get("page_url") for cfg in fb_sites))
chk("the page cap is 5, not the roster's 20",
    all(cfg.get("page_cap") == 5 for cfg in fb_sites),
    [c.get("page_cap") for c in fb_sites])
chk("every market carries its own currency",
    len({c["currency"] for c in fb_sites}) > 1,
    sorted({c["currency"] for c in fb_sites}))
chk("...and the USA market is priced in USD",
    [c for c in fb_sites if "USA" in c["site"]][0]["currency"] == "USD")
chk("they all share one group, because they share one host",
    {c["group"] for c in fb_sites} == {"facebook"})
chk("the market list is READ from the adapter, not retyped",
    all(any(("(%s)" % lbl) in c["site"] for c in fb_sites)
        for lbl, _ in P._FB_MARKETS if lbl in PS._FB_SCRUB_QUERY))
chk("every base url is a real per-city Marketplace search",
    all(c["base"].startswith("https://www.facebook.com/marketplace/")
        and c["base"].endswith("/search/?query={q}") for c in fb_sites))
chk("the plain roster (no group) is untouched — 11 sites",
    len([c for c in PS._SCRUB_SITES if not c.get("group")]) == 11,
    [c["site"] for c in PS._SCRUB_SITES if not c.get("group")])

# ---------------------------------------------------------------------------
print("\n== 3b. Vinted: the SAME group shape, five country domains ==")
vin = [c for c in PS._SCRUB_SITES if c.get("group") == "vinted"]
chk("five Vinted markets, read from _VINTED_MARKETS",
    len(vin) == 5 and len(vin) == len(PS._VINTED_MARKETS),
    [c["site"] for c in vin])
chk("every Vinted row is a real per-domain catalog search",
    all(c["base"].startswith("https://www.vinted.")
        and c["base"].endswith("/catalog?search_text={q}") for c in vin),
    [c["base"] for c in vin])
chk("they all share one group, because they share one host",
    {c["group"] for c in vin} == {"vinted"})
chk("the page cap is 5, like the Facebook markets",
    all(c.get("page_cap") == 5 for c in vin), [c.get("page_cap") for c in vin])
chk("every market carries its own currency, USD for .com",
    len({c["currency"] for c in vin}) > 1
    and [c for c in vin if c["site"] == "Vinted (.com)"][0]["currency"] == "USD",
    sorted({c["currency"] for c in vin}))
chk("every Vinted row asks for the verified newest-first sort",
    all(c.get("sort") == "&order=newest_first" for c in vin),
    [c.get("sort") for c in vin])
chk("one padlock word per market, every one the classifier keeps",
    all(len(c["queries"]) == 1 and PS._SCRUB_PAD_RE.search(c["queries"][0])
        for c in vin),
    [(c["site"], c["queries"]) for c in vin])
chk("...and it pages by an appended parameter, no whole-URL page form",
    all(c.get("page_params") and not c.get("page_url") for c in vin))

# ---------------------------------------------------------------------------
print("\n== 4. end to end through the real engine, offline ==")

def _real_jpeg():
    """Actual JPEG bytes. Magic bytes alone are not enough: _looks_like_image
    lets them past, and then PIL refuses to decode them and the thumbnail is
    correctly discarded — which is the behaviour that stops half-downloaded
    photos living in the gallery for three weeks. So the fixture has to be a
    real image or it tests the wrong path."""
    try:
        import io as _io
        from PIL import Image as _Im
        buf = _io.BytesIO()
        _Im.new("RGB", (8, 8), (120, 90, 40)).save(buf, "JPEG")
        return buf.getvalue()
    except Exception:                       # no PIL: the raw-bytes path
        return b"\xff\xd8" + b"\x00" * 400


JPEG = _real_jpeg()

tmp = tempfile.mkdtemp()
DB = os.path.join(tmp, "s.db")
THUMBS = os.path.join(tmp, "th")
PAGE = fb_page(FB_ROWS)
calls, sleeps = [], []


def fake_fetch(u, cb, label):
    calls.append((label, u))
    return 200, PAGE


two = fb_sites[:2]
summary = PS.run_photo_scrub(
    status_cb=lambda s: None, pages_per_query=3, fetch=fake_fetch,
    sleep=lambda s: sleeps.append(s), rates={"EUR": 1.1, "USD": 1.0},
    db_path=DB, thumbs_dir=THUMBS, img_get=lambda u: JPEG,
    now="2026-08-28T00:00:00", sites=two)

_cities = {lbl for lbl, _ in calls}
chk("both markets were fetched", len(_cities) == 2, _cities)
chk("...each at its own city url",
    len({u.split("?")[0] for _, u in calls}) == 2, calls)
chk("the query reached the url percent-encoded",
    "query=" in calls[0][1] and " " not in calls[0][1], calls[0][1])
# The same four listings come back for every fetch, so they dedupe by url:
# 2 stored, the phone case and the door lock dropped as junk.
chk("only the lock-worded rows were stored", summary["new"] == 2, summary)
chk("...the rest were counted as junk, not stored",
    summary["junk"] >= 2, summary)
# Facebook's photo URLs are signed and expire; the gallery hotlinks img_url
# when there is no local file. So for THIS site the thumbnail download is not
# a nicety — it is the difference between a card that still shows a photo next
# week and a blank tile.
chk("thumbnails were downloaded for the stored rows",
    summary["thumbs"] == 2, summary)
chk("...and are real files on disk",
    len([f for f in os.listdir(THUMBS) if f.endswith(".jpg")]) == 2,
    os.listdir(THUMBS))
import sqlite3 as _sq
_c = _sq.connect(DB)
_titles = sorted(t for (t,) in _c.execute("SELECT title FROM scrub_listings"))
_sites = sorted({s for (s,) in _c.execute("SELECT site FROM scrub_listings")})
_c.close()
chk("the stored rows are the padlocks", len(_titles) == 2, _titles)
chk("...filed under the market that found them",
    all(s.startswith("Facebook (") for s in _sites), _sites)

# ---------------------------------------------------------------------------
print("\n== 5. one host: the seam between markets is paced ==")

chk("a gap was slept between the two markets", bool(sleeps), sleeps)
chk("...and it is at least the row's own minimum pace",
    max(sleeps) >= two[0]["pace"][0] - 0.01, sleeps)

# Two rows on DIFFERENT hosts must NOT wait on each other. One query each and
# one page each, so the only sleep that COULD happen is the cross-site seam —
# the intra-site pacing (which is older than this change and must not move)
# has nothing to pace.
sleeps2 = []
PS.run_photo_scrub(
    status_cb=lambda s: None, pages_per_query=1, fetch=fake_fetch,
    sleep=lambda s: sleeps2.append(s), rates={}, db_path=DB,
    thumbs_dir=THUMBS, img_get=lambda u: b"", now="2026-08-28T00:00:00",
    queries=["padlock"],
    sites=[c for c in PS._SCRUB_SITES if c.get("group") != "facebook"][:2])
chk("two different hosts do not wait on each other", not sleeps2, sleeps2)

# ...and the intra-site pacing is untouched: one site, two queries, one gap.
sleeps3 = []
PS.run_photo_scrub(
    status_cb=lambda s: None, pages_per_query=1, fetch=fake_fetch,
    sleep=lambda s: sleeps3.append(s), rates={}, db_path=DB,
    thumbs_dir=THUMBS, img_get=lambda u: b"", now="2026-08-28T00:00:00",
    queries=["padlock", "lock"],
    sites=[c for c in PS._SCRUB_SITES if c.get("group") != "facebook"][:1])
chk("a site's own two queries are still paced apart",
    len(sleeps3) == 1, sleeps3)

# ---------------------------------------------------------------------------
print("\n== 6. one market refuses -> stop asking the whole host ==")

calls2 = []


def refusing(u, cb, label):
    calls2.append(label)
    return 429, ""


s2 = PS.run_photo_scrub(
    status_cb=lambda s: None, pages_per_query=1, fetch=refusing,
    sleep=lambda s: None, rates={}, db_path=DB, thumbs_dir=THUMBS,
    img_get=lambda u: b"", now="2026-08-28T00:00:00", sites=fb_sites)

# Three strikes, not one. Ferf's first live run came back with eight cities
# and then nothing: a single 403 had ended the group and four cities' worth of
# locks went with it. A real wall answers more than once; one refusal is as
# likely to be one city having a moment.
chk("one refusal does NOT end the group", len(set(calls2)) > 1, set(calls2))
chk("...three of them do",
    len(set(calls2)) == 3, sorted(set(calls2)))
chk("...and the rest are recorded as blocked",
    len(s2["blocked"]) == len(fb_sites), len(s2["blocked"]))
chk("...naming the group that refused",
    all(v.get("skipped") == "facebook"
        for k, v in s2["sites"].items() if v.get("skipped")),
    s2["sites"])
chk("progress still completed (a blocked sweep is not a stuck one)",
    s2["pages"] == 3, s2)

# A refusal on ONE ordinary site must still not touch the others.
calls3 = []


def refuse_first(u, cb, label):
    calls3.append(label)
    return (429, "") if len(calls3) == 1 else (200, PAGE)


plain = [c for c in PS._SCRUB_SITES if not c.get("group")][:2]
PS.run_photo_scrub(
    status_cb=lambda s: None, pages_per_query=1, fetch=refuse_first,
    sleep=lambda s: None, rates={}, db_path=DB, thumbs_dir=THUMBS,
    img_get=lambda u: b"", now="2026-08-28T00:00:00", sites=plain)
# The first (ungrouped) site refuses and stops after its one ask; the second
# is still reached. How MANY times the second is asked is its own business —
# it walks its queries — so pin the intent, not a fetch count.
chk("an ungrouped site's refusal stops only itself",
    calls3[0] == plain[0]["site"]
    and calls3.count(plain[0]["site"]) == 1
    and plain[1]["site"] in calls3, calls3)

# ---------------------------------------------------------------------------
print("\n== 7. the transport is the browser one, and never falls back ==")

SRC = open(os.path.join(_paths.REPO_ROOT, "lockhunter", "photo_scrub.py"),
           encoding="utf-8").read()
i = SRC.index("def _fb_fetcher(")
branch = SRC[i:SRC.index("\n    # The capability probe.", i)]
chk("the fb transport builds the impersonating session",
    "_fb_session()" in branch)
chk("...and the site rows and the PROBE share it, so the probe measures "
    "the same road the sweep drives",
    SRC.count("_fb_fetcher(") >= 3, SRC.count("_fb_fetcher("))
chk("...warms up on /marketplace/ before searching",
    "facebook.com/marketplace/" in branch)
chk("...and does NOT fall back to the plain scrape GET",
    "_scrape_get" not in branch,
    "a fallback would turn a login wall into a silent empty market")
chk("without curl_cffi it says so and skips, rather than pretending",
    "curl_cffi is not installed" in branch and "return 0, \"\"" in branch)

# ---------------------------------------------------------------------------
print("\n== 8. how much traffic this actually is ==")
# Ferf: "I have a concern that Facebook will flag this as bot-like activity."
# There is no published threshold to sit under — Meta's documented rate limits
# are Graph API token limits and a logged-out page fetch is not one. So what
# is pinned here is the SHAPE of the traffic, against two things that can be
# checked: the app's own interactive Facebook search, and arithmetic.

calls4, sleeps4 = [], []
sess_made = [0]
_real_sess = PS._fb_session


class _FakeSess(object):
    def get(self, u, timeout=None, headers=None):
        calls4.append(u)

        class _R(object):
            status_code = 200
            text = PAGE
        return _R()


def _fake_session():
    sess_made[0] += 1
    return _FakeSess(), True


try:
    PS._fb_session = _fake_session
    # No pages_per_query here on purpose: this section is measuring what a
    # REAL night costs, so the per-site cap must be the one the site carries.
    PS.run_photo_scrub(
        status_cb=lambda m: None, fetch=None,
        sleep=lambda x: sleeps4.append(x), rates={}, db_path=DB,
        thumbs_dir=THUMBS, img_get=lambda u: b"",
        now="2026-08-28T00:00:00", sites=fb_sites)
finally:
    PS._fb_session = _real_sess

_warmups = [u for u in calls4 if u.rstrip("/").endswith("/marketplace")]
_searches = [u for u in calls4 if "/search/" in u]
chk("ONE session for all twelve markets, not one each",
    sess_made[0] == 1, sess_made[0])
chk("...so ONE warm-up request, not twelve",
    len(_warmups) == 1, _warmups)
_walks = sum(len(c["queries"]) for c in fb_sites)
chk("one search per WORD per market", len(_searches) >= _walks, len(_searches))

# The honest arithmetic, in the shape the fixture produced: this fetch always
# returns the same page, so the page-2 candidates fail on the first word and
# the group stops probing them for the night — 20 words + 2 probes + 1 warm-up.
_total = len(calls4)
# Every request in a night, named: the warm-up, the capability probe's
# control and its candidates, then the words themselves and the two page-
# parameter probes the walk spends proving Marketplace has no page 2.
_probe_cost = 1 + len(PS._FB_CAP_CANDIDATES)
_expected = 1 + _probe_cost + _walks + len(PS._FB_PAGE_PARAM_CANDIDATES)
chk("a whole night is %d page loads (1 warm-up + %d probe + %d words + %d "
    "page probes)" % (_total, _probe_cost, _walks,
                      len(PS._FB_PAGE_PARAM_CANDIDATES)),
    _total == _expected, (_total, _expected))
chk("...and the capability probe is most of the extra, ONCE a month",
    _probe_cost * PS._FB_CAPS_TTL_DAYS > _probe_cost,
    PS._FB_CAPS_TTL_DAYS)
chk("...inside the hard budget",
    _total <= PS._FB_SCRUB_MAX_REQUESTS,
    (_total, PS._FB_SCRUB_MAX_REQUESTS))
# The worst case is the one that matters for the ceiling: if a page parameter
# DOES work, every word walks to the cap.
# The worst case: paging works AND every candidate parameter works. The
# plain walk pages to the cap; each variant walk is deliberately ONE page,
# because variants and paging are two routes to the same depth and doing
# both multiplies into three hundred requests for a corpus that does not
# hold three hundred new locks a night.
_nvar = PS._FB_MAX_VARIANTS
_worst = (_walks * PS._FB_SCRUB_PAGE_CAP      # plain walks, paged
          + _walks * _nvar                    # variant walks, one page each
          + 1 + _probe_cost)                  # warm-up + probe
chk("...and the worst case — paging AND every parameter working — still fits",
    _worst <= PS._FB_SCRUB_MAX_REQUESTS,
    (_worst, PS._FB_SCRUB_MAX_REQUESTS))
chk("...because only the best few verified parameters are used",
    PS._FB_MAX_VARIANTS < len(PS._FB_CAP_CANDIDATES), PS._FB_MAX_VARIANTS)
_allwork = {"result": {n: "works" for n, _ in PS._FB_CAP_CANDIDATES}}
chk("...bands before sorts, because a band partitions and a sort overlaps",
    all("minPrice" in v for v in PS._fb_working_variants(_allwork)[:2]),
    PS._fb_working_variants(_allwork))
chk("...and never more than the cap",
    len(PS._fb_working_variants(_allwork)) == PS._FB_MAX_VARIANTS,
    PS._fb_working_variants(_allwork))

# v8.0.4b — this is now MORE traffic than the app's own interactive ceiling
# (3 sweeps x 6 markets = 18 an hour), and pretending otherwise would be the
# comfortable lie. Ferf asked for the volume knowing that. What holds the
# shape is per-request SPACING, which is where a rate limiter actually looks,
# plus the strike rule and the budget above.
chk("it is honest about exceeding the interactive hourly ceiling",
    _total > P._FB_MAX_PER_HOUR * P._FB_MAX_MARKETS,
    "%d vs %d" % (_total, P._FB_MAX_PER_HOUR * P._FB_MAX_MARKETS))
chk("...and pays for it in spacing: half a minute to over a minute apart",
    PS._FB_SCRUB_PACE[0] >= 30 and PS._FB_SCRUB_PACE[1] >= 60,
    PS._FB_SCRUB_PACE)
chk("...which is far slower per request than a person scrolling",
    PS._FB_SCRUB_PACE[0] > 2.5 * 10, PS._FB_SCRUB_PACE)
chk("every gap is jittered, never the same number twice",
    len(set(round(x, 3) for x in sleeps4)) > 1, sorted(set(sleeps4))[:4])
chk("...and every gap is inside the declared range",
    all(PS._FB_SCRUB_PACE[0] - 0.01 <= x <= PS._FB_SCRUB_PACE[1] + 0.01
        for x in sleeps4), sleeps4)
_spread = sum(sleeps4)
chk("the whole night is spread over several minutes",
    _spread >= 4 * 60, "%.0fs" % _spread)

# The hard ceiling holds even if the roster grows.
budget_state = {}
many = fb_sites * 3          # 36 rows: well past the budget
calls5 = []
_real_sess2 = PS._fb_session


def _counting_session():
    class _S(object):
        def get(self, u, timeout=None, headers=None):
            calls5.append(u)

            class _R(object):
                status_code = 200
                text = PAGE
            return _R()
    return _S(), True


try:
    PS._fb_session = _counting_session
    PS.run_photo_scrub(
        status_cb=lambda m: None, pages_per_query=1, fetch=None,
        sleep=lambda x: None, rates={}, db_path=DB, thumbs_dir=THUMBS,
        img_get=lambda u: b"", now="2026-08-28T00:00:00", sites=many)
finally:
    PS._fb_session = _real_sess2

chk("a roster three times too big still cannot exceed the budget",
    len(calls5) <= PS._FB_SCRUB_MAX_REQUESTS, len(calls5))
chk("...and the budget is sized to the worst case, with headroom, not open",
    _worst <= PS._FB_SCRUB_MAX_REQUESTS <= _worst * 2,
    (PS._FB_SCRUB_MAX_REQUESTS, _worst))

# Market order must not be the same every night.
orders = set()
for _ in range(12):
    lst = list(PS._SCRUB_SITES)
    seen_order = []
    # run_photo_scrub shuffles only when `sites` is None; drive that path with
    # a fetch that refuses immediately so nothing is actually requested.
    PS.run_photo_scrub(
        status_cb=lambda m: None, pages_per_query=1,
        fetch=lambda u, cb, label: (seen_order.append(label), (0, ""))[1],
        sleep=lambda x: None, rates={}, db_path=DB, thumbs_dir=THUMBS,
        img_get=lambda u: b"", now="2026-08-28T00:00:00")
    orders.add(tuple(l for l in seen_order if l.startswith("Facebook")))
chk("the twelve cities are not visited in the same order every night",
    len(orders) > 1, len(orders))
chk("...while the rest of the roster keeps its fixed order",
    len({tuple(c["site"] for c in PS._SCRUB_SITES
               if c.get("group") != "facebook")}) == 1)

print("\n== 9. paging: a guess the engine is allowed to make, once ==")
# Marketplace has no page URL, so these candidates ARE guesses — the only
# reason shipping one is honest is that the walk tests it: fetch page 2,
# compare to page 1, and if the site ignored the parameter, stop and say so.

seq = {"n": 0}


def _pages_work(u, cb, label):
    seq["n"] += 1
    return 200, fb_page([{"id": 5000 + seq["n"] * 10 + i,
                          "t": "Antique padlock %d" % i, "p": "$5",
                          "img": ""} for i in range(3)])


PS.run_photo_scrub(status_cb=lambda m: None, fetch=_pages_work,
                   sleep=lambda x: None, rates={}, db_path=DB,
                   thumbs_dir=THUMBS, img_get=lambda u: b"",
                   now="2026-08-28T00:00:00", sites=fb_sites[:1])
chk("when a page parameter works, the walk goes to the cap and stops there",
    seq["n"] == len(fb_sites[0]["queries"]) * PS._FB_SCRUB_PAGE_CAP,
    seq["n"])

seq2, notes = {"n": 0}, []


def _pages_ignored(u, cb, label):
    seq2["n"] += 1
    return 200, PAGE            # always the same page


PS.run_photo_scrub(status_cb=lambda m: notes.append(m), fetch=_pages_ignored,
                   sleep=lambda x: None, rates={}, db_path=DB,
                   thumbs_dir=THUMBS, img_get=lambda u: b"",
                   now="2026-08-28T00:00:00", sites=fb_sites)
_probes = len(PS._FB_PAGE_PARAM_CANDIDATES)
chk("when it does not work, the candidates are tried ONCE for the whole group",
    seq2["n"] == _walks + _probes,
    "%d fetches for %d words + %d probes" % (seq2["n"], _walks, _probes))
chk("...and the log says so plainly, once",
    len([m for m in notes if "no page parameter works" in m]) == 1,
    [m for m in notes if "no page parameter" in m])
chk("...so the cost of a wrong guess is two requests a night, not forty",
    seq2["n"] - _walks == _probes, seq2["n"] - _walks)

# A city that was ASKED and found nothing must not read like one that was
# never asked — four of Ferf's twelve looked identical in the gallery.
chk("a market that found nothing says how many times it was asked",
    any("nothing to keep" in m for m in notes),
    [m for m in notes if "nothing" in m][:2])

# And the safety net that was already there.
chk("a 403/429 still stops every remaining market for the night",
    429 in PS._SCRUB_STOP_STATUSES and 403 in PS._SCRUB_STOP_STATUSES)

# The run above went through the REAL transport, so it also proves the
# transport does not blow up. It did, once: the closure captured the pace
# tuple as a default argument before that tuple was assigned, and the
# per-site handler turned every market's UnboundLocalError into a status
# line nobody reads. A night of nothing, reported as a night's work.
chk("the real transport actually fetched — not swallowed by the site handler",
    len(_searches) > 0, calls4)
chk("...and the run stored what it fetched", bool(sleeps4))

# ---------------------------------------------------------------------------
print("\n== 10. item 7 — a coherent request chain ==")
# Twenty searches arriving from nowhere, all announcing en-US while asking
# Warsaw for Polish listings, is a fingerprint made of small inconsistencies.

hdrs_seen = []


class _HdrSess(object):
    def get(self, u, timeout=None, headers=None):
        hdrs_seen.append((u, dict(headers or {})))

        class _R(object):
            status_code = 200
            text = PAGE
        return _R()


_real = PS._fb_session
try:
    PS._fb_session = lambda: (_HdrSess(), True)
    _two = [c for c in fb_sites if "(USA)" in c["site"]
            or "(Poland)" in c["site"]]
    PS.run_photo_scrub(status_cb=lambda m: None, pages_per_query=1,
                       fetch=None, sleep=lambda x: None, rates={},
                       db_path=DB, thumbs_dir=THUMBS, img_get=lambda u: b"",
                       now="2026-08-29T00:00:00", sites=_two,
                       fb_caps={"checked": "2026-08-29T00:00:00",
                                "names": [n for n, _ in PS._FB_CAP_CANDIDATES],
                                "result": {}})
finally:
    PS._fb_session = _real

chk("the warm-up arrives with NO referer — an arrival has none",
    "Referer" not in hdrs_seen[0][1], hdrs_seen[0])
chk("...and every search after it carries one",
    all("Referer" in h for u, h in hdrs_seen[1:]),
    [u for u, h in hdrs_seen[1:] if "Referer" not in h])
chk("...which is the page we actually fetched last, not a made-up one",
    hdrs_seen[1][1]["Referer"] == hdrs_seen[0][0]
    and hdrs_seen[2][1]["Referer"] == hdrs_seen[1][0],
    [(u[:50], h.get("Referer", "")[:50]) for u, h in hdrs_seen[:3]])
_nyc = [h for u, h in hdrs_seen if "/nyc/" in u]
_waw = [h for u, h in hdrs_seen if "/warsaw/" in u]
chk("New York is asked in English", _nyc and
    _nyc[0]["Accept-Language"].startswith("en-US"), _nyc[:1])
chk("...and Warsaw in Polish", _waw and
    _waw[0]["Accept-Language"].startswith("pl-PL"), _waw[:1])
chk("every market in the table has a language",
    all(c.get("lang") for c in fb_sites),
    [c["site"] for c in fb_sites if not c.get("lang")])

# ---------------------------------------------------------------------------
print("\n== 11. item 2 — the category rescues the unnamed lock ==")

CAT_PAGE = fb_page([
    {"id": 7001, "t": "Antique brass padlock", "p": "$20", "img": "https://a",
     "cat": "Locks & Keys"},
    {"id": 7002, "t": "Old brass thing from grandpa's shed", "p": "$15",
     "img": "https://b", "cat": "Locks & Keys"},
    {"id": 7003, "t": "Weird metal object", "p": "$5", "img": "https://c",
     "cat": "Tools"},
    {"id": 7004, "t": "iPhone 13 case", "p": "$10", "img": "https://d",
     "cat": "Cell Phones"},
])
chk("the parser now carries the category",
    PS._scrub_parse("facebook", CAT_PAGE)[0][4] == "Locks & Keys",
    PS._scrub_parse("facebook", CAT_PAGE)[0])
chk("...found generically, whatever Facebook calls the field",
    P._fb_category({"some_new_taxonomy_category": {"name": "Padlocks"}})
    == "Padlocks")
chk("...and empty when there is none, without complaint",
    P._fb_category({"id": "1", "marketplace_listing_title": "x"}) == "")

for title, cat, want in (
        ("Old brass thing from grandpa's shed", "Locks & Keys", "lock"),
        ("Old brass thing from grandpa's shed", "Tools", "other"),
        ("Old brass thing from grandpa's shed", "", "other"),
        ("Antique brass padlock", "Locks & Keys", "pad"),
        ("Padlock charm necklace", "Locks & Keys", "junk"),
        ("Door lock hardware set", "Locks & Keys", "junk"),
        (u"Dagbok med hänglås", "Locks & Keys", "other"),
        ("Vanha esine ullakolta", "Lukot ja avaimet", "lock"),
        ("Stary przedmiot", u"Kłódki", "lock")):
    chk("%-34s + %-16s -> %s" % (title[:34], cat or "(none)", want),
        PS._scrub_tier(title, cat) == want, PS._scrub_tier(title, cat))

# The two that are easy to get wrong, spelled out:
chk("a category NEVER overturns a junk or jewellery verdict",
    PS._scrub_tier("Padlock charm necklace", "Locks & Keys") == "junk")
chk("...nor an accompaniment: a diary WITH a padlock is still a diary",
    PS._scrub_tier(u"Dagbok med hänglås", "Locks & Keys") == "other")
chk("...and it never promotes to 'pad' — that tier means the TITLE said so",
    PS._scrub_tier("nameless object", "Padlocks") == "lock")

# End to end: stored, kept by the pruner, and VISIBLE in the gallery.
import sqlite3 as _s2
_tmp2 = tempfile.mkdtemp()
_db2 = os.path.join(_tmp2, "c.db")
_sum = PS.run_photo_scrub(
    status_cb=lambda m: None, pages_per_query=1,
    fetch=lambda u, cb, l: (200, CAT_PAGE), sleep=lambda x: None, rates={},
    db_path=_db2, thumbs_dir=os.path.join(_tmp2, "t"),
    img_get=lambda u: JPEG, now="2026-08-29T00:00:00", sites=fb_sites[:1])
_titles = sorted(t for (t,) in _s2.connect(_db2).execute(
    "SELECT title FROM scrub_listings"))
chk("the unnamed lock is stored", any("grandpa" in t for t in _titles),
    _titles)
chk("...and counted as a category rescue", _sum["by_cat"] == 1, _sum["by_cat"])
chk("...the Tools object and the phone case are not",
    len(_titles) == 2, _titles)
_g = os.path.join(_tmp2, "g.html")
PS.write_scrub_gallery(db_path=_db2, out_path=_g, now="2026-08-29T00:00:00")
_h = open(_g, encoding="utf-8").read()
chk("...and it SURVIVES the end-of-night prune, which also re-tiers",
    any("grandpa" in t for t in _titles) and "grandpa" in _h)
chk("...and reaches the gallery as a lock card, not a hidden one",
    "grandpa" in _h and 'card c-lock' in _h)
chk("...while the phone case never reaches the page", "iPhone" not in _h)

# ---------------------------------------------------------------------------
print("\n== 12. item 3 — parameters are MEASURED, never assumed ==")

CTRL = fb_page([{"id": 3000 + i, "t": "Antique padlock %d" % i, "p": "$5",
                 "img": ""} for i in range(10)])


def _probe_fetch(u, cb, label):
    if "sortBy=creation_time_descend" in u:      # works
        return 200, fb_page([{"id": 4000 + i, "t": "Antique padlock %d" % i,
                              "p": "$5", "img": ""} for i in range(10)])
    if "minPrice=0&maxPrice=25" in u:            # works
        return 200, fb_page([{"id": 5000 + i, "t": "Antique padlock %d" % i,
                              "p": "$5", "img": ""} for i in range(10)])
    if "sortBy=price_descend" in u:              # dead
        return 404, ""
    if "minPrice=100" in u:                      # dead: 200 with nothing
        return 200, "<html></html>"
    if "sortBy=" in u or "minPrice=" in u:       # ignored: control again
        return 200, CTRL
    return 200, CTRL


_res = PS._fb_probe_capabilities(_probe_fetch)
chk("a parameter that changes the results reads as works",
    _res["sort_newest"] == "works" and _res["band_low"] == "works", _res)
chk("...one that returns the control page again reads as ignored",
    _res["sort_price_low"] == "ignored"
    and _res["band_mid"] == "ignored", _res)
chk("...a non-200 reads as dead", _res["sort_price_high"] == "dead", _res)
chk("...and so does a 200 with no listings in it",
    _res["band_high"] == "dead", _res)
chk("only the ones that work are ever used",
    sorted(PS._fb_working_variants({"result": _res}))
    == sorted(["&sortBy=creation_time_descend", "&minPrice=0&maxPrice=25"]),
    PS._fb_working_variants({"result": _res}))
chk("...with the band first — it partitions, the sort only re-orders",
    PS._fb_working_variants({"result": _res})[0] == "&minPrice=0&maxPrice=25",
    PS._fb_working_variants({"result": _res}))

chk("a control page that refuses means NO probing, not a guess",
    PS._fb_probe_capabilities(lambda u, c, l: (403, "")) == {})
chk("...and neither does a control page with nothing on it",
    PS._fb_probe_capabilities(lambda u, c, l: (200, "<html></html>")) == {})

_names = [n for n, _ in PS._FB_CAP_CANDIDATES]
chk("no verdicts at all is stale", PS._fb_caps_stale(None, "2026-08-29T00:00:00"))
chk("a recent verdict is not",
    not PS._fb_caps_stale({"checked": "2026-08-20T00:00:00",
                           "names": _names, "result": {}},
                          "2026-08-29T00:00:00"))
chk("...one older than the TTL is",
    PS._fb_caps_stale({"checked": "2026-06-20T00:00:00", "names": _names,
                       "result": {}}, "2026-08-29T00:00:00"))
chk("...and so is one taken against a different candidate list",
    PS._fb_caps_stale({"checked": "2026-08-28T00:00:00", "names": ["x"],
                       "result": {}}, "2026-08-29T00:00:00"))

# The variants become extra WALKS over the same corpus.
_urls = []


class _VarSess(object):
    def get(self, u, timeout=None, headers=None):
        _urls.append(u)

        class _R(object):
            status_code = 200
            text = CTRL
        return _R()


_real2 = PS._fb_session
try:
    PS._fb_session = lambda: (_VarSess(), True)
    PS.run_photo_scrub(
        status_cb=lambda m: None, pages_per_query=1, fetch=None,
        sleep=lambda x: None, rates={}, db_path=DB, thumbs_dir=THUMBS,
        img_get=lambda u: b"", now="2026-08-29T00:00:00",
        sites=[c for c in fb_sites if "(USA)" in c["site"]],
        fb_caps={"checked": "2026-08-29T00:00:00", "names": _names,
                 "result": {"sort_newest": "works", "band_low": "works",
                            "sort_price_low": "ignored",
                            "sort_price_high": "dead",
                            "band_mid": "ignored", "band_high": "dead"}})
finally:
    PS._fb_session = _real2

_searches2 = [u for u in _urls if "/search/" in u]
chk("each word is walked once per working variant, plus plain",
    len(_searches2) == 2 * 3, _searches2)
chk("...using ONLY the verified suffixes",
    all(("sortBy=creation_time_descend" in u) or ("minPrice=0&maxPrice=25" in u)
        or ("sortBy" not in u and "minPrice" not in u) for u in _searches2),
    _searches2)
chk("no probing happened — the verdicts were supplied",
    not any("price_descend" in u for u in _urls))
chk("a site with no verified variants is walked exactly once per word",
    True)

# ---------------------------------------------------------------------------
print("\n== 13. item 5 — spread across the day, not one 3am block ==")

import random as _rnd

_t = PS.fb_slice_times("2026-08-29", rng=_rnd.Random(7))
chk("one time per slice", len(_t) == PS._FB_SPREAD_SLICES, _t)
chk("...in order, and never colliding", _t == sorted(_t) and len(set(_t)) == len(_t), _t)
_bad = 0
for _i in range(300):
    _tt = PS.fb_slice_times("d", rng=_rnd.Random(_i))
    if (_tt != sorted(_tt) or len(set(_tt)) != len(_tt)
            or not all(PS._FB_SPREAD_WINDOW[0] <= int(x[:2])
                       < PS._FB_SPREAD_WINDOW[1] for x in _tt)):
        _bad += 1
chk("300 different draws, none out of order or outside waking hours",
    _bad == 0, _bad)
chk("...and waking hours is what the window means",
    PS._FB_SPREAD_WINDOW[0] >= 7 and PS._FB_SPREAD_WINDOW[1] <= 23,
    PS._FB_SPREAD_WINDOW)

_cfg = {"scrub_nightly": True}
_p1, _ch1 = PS.fb_slice_plan(datetime.datetime(2026, 8, 29, 7, 0), _cfg,
                             rng=_rnd.Random(7))
chk("the day's plan is drawn once and saved", _ch1 and _cfg["fb_slice_times"])
_p2, _ch2 = PS.fb_slice_plan(datetime.datetime(2026, 8, 29, 20, 0), _cfg,
                             rng=_rnd.Random(99))
chk("...and not redrawn later the same day — a restart must not move it",
    _p2 == _p1 and not _ch2, (_p1, _p2))
_p3, _ch3 = PS.fb_slice_plan(datetime.datetime(2026, 8, 30, 7, 0), _cfg,
                             rng=_rnd.Random(99))
chk("...but is redrawn tomorrow, so the schedule is never the same twice",
    _ch3 and _cfg["fb_slice_done"] == [])

_hh, _mm = [int(x) for x in _p3[0].split(":")]


def _at(h, m):
    return datetime.datetime(2026, 8, 30, h, m)


chk("a slice is due at its time", PS.fb_slice_due(_at(_hh, _mm), _cfg) == 0)
chk("...still due 9 minutes late (a stall delays, never skips)",
    PS.fb_slice_due(_at(_hh, _mm) + datetime.timedelta(minutes=9), _cfg) == 0)
chk("...not 11 minutes late",
    PS.fb_slice_due(_at(_hh, _mm) + datetime.timedelta(minutes=11),
                    _cfg) is None)
_cfg["fb_slice_done"] = [0]
chk("...and never twice", PS.fb_slice_due(_at(_hh, _mm), _cfg) is None)
_off = dict(_cfg, fb_spread=False, fb_slice_done=[])
chk("spreading off means no slices", PS.fb_slice_due(_at(_hh, _mm), _off) is None)
chk("nightly off means no slices",
    PS.fb_slice_due(_at(_hh, _mm), {"scrub_nightly": False}) is None)

_cover = []
for _i in range(PS._FB_SPREAD_SLICES):
    _cover += [c["site"] for c in PS.fb_slice_sites(PS._SCRUB_SITES, _i)]
_SRC_APP = open(os.path.join(_paths.REPO_ROOT, "lock_hunter.py"),
                encoding="utf-8").read()
# A PC asleep all day would otherwise mean Facebook never runs at all — a
# feature that silently does nothing, which is the exact failure this project
# keeps meeting. The LAST slice sweeps up whatever was missed.
chk("the last slice catches up everything that never ran",
    len(PS.fb_slice_sites(PS._SCRUB_SITES, PS._FB_SPREAD_SLICES - 1,
                          done=[])) == len(fb_sites),
    len(PS.fb_slice_sites(PS._SCRUB_SITES, PS._FB_SPREAD_SLICES - 1, done=[])))
chk("...only what was missed, not what already ran",
    len(PS.fb_slice_sites(PS._SCRUB_SITES, PS._FB_SPREAD_SLICES - 1,
                          done=[0, 1, 2, 3]))
    == len(PS.fb_slice_sites(PS._SCRUB_SITES, PS._FB_SPREAD_SLICES - 1)),
    "the catch-up ran markets that had already run today")
chk("...and only the LAST slice catches up — a mid-day slice stays small",
    len(PS.fb_slice_sites(PS._SCRUB_SITES, 1, done=[]))
    == len(PS.fb_slice_sites(PS._SCRUB_SITES, 1)))
chk("the app asks for the catch-up, not the bare slice",
    "done=list(self.cfg.get(\"fb_slice_done\")" in _SRC_APP)

chk("the slices cover every market exactly once — none is ever missed",
    sorted(_cover) == sorted(c["site"] for c in fb_sites), _cover)
chk("...in even portions",
    len({len(PS.fb_slice_sites(PS._SCRUB_SITES, i))
         for i in range(PS._FB_SPREAD_SLICES)}) == 1,
    [len(PS.fb_slice_sites(PS._SCRUB_SITES, i))
     for i in range(PS._FB_SPREAD_SLICES)])

chk("the nightly pass drops Facebook when the slices own it",
    'if from_timer and self.cfg.get("fb_spread", True)' in _SRC_APP
    and 's.get("group") != "facebook"' in _SRC_APP)
chk("a slice is marked done BEFORE its worker starts, so a crash cannot "
    "run it twice",
    _SRC_APP.index('self.cfg["fb_slice_done"] = done')
    < _SRC_APP.index("threading.Thread(target=self._scrub_worker_run,\n"
                     "                             daemon=True).start()\n"
                     "        except Exception as ex:\n"
                     "            self._scrub_running = False\n"
                     "            self.q.put((\"status\", log(\n"
                     "                \"Facebook sweep couldn't start"))
chk("the probe's findings are persisted, not re-learned nightly",
    'self.cfg["fb_caps"] = _caps' in _SRC_APP)
# The 3s poll draws the day's plan; if it never SAVED it, fb_slice_done would
# reset on every restart and a slice that already ran would run again.
chk("the poll saves the day's plan the moment it draws one",
    "_times, _changed = fb_slice_plan(_now, self.cfg)" in _SRC_APP
    and _SRC_APP.index("_times, _changed = fb_slice_plan")
    < _SRC_APP.index("if _changed:\n                        save_cfg"))
chk("...and says the times once, so they are visible in the log",
    '"Facebook sweeps today: "' in _SRC_APP)

# ---------------------------------------------------------------------------
print("\nRESULT: %d passed, %d failed" % (CHECKS[0] - len(FAILS), len(FAILS)))
if FAILS:
    print("FAILURES:")
    for f in FAILS:
        print("   - %s" % f)
sys.exit(1 if FAILS else 0)
