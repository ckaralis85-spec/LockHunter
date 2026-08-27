"""v8.0.3: the three things Ferf's 56-lock hunt log exposed.

    [Batch 28/56] "keil" -> 331 new (total 387)
    Probe zeros — blocked/error: ... Gumtree (UK)(HTTP 247) ...   (every batch)
    Walled sites: Skelbiu → 0 listing(s) ... (0 new)              (all six)

1. A site answering a NON-STANDARD status forever. 247 is not a real HTTP
   code — Gumtree UK's bot mitigation invents it — and it was not in the
   latch's list, so it was asked on all 56 locks. Buyee's 202 likewise. But
   the list is deliberately narrow: 404 must not latch on two, because
   several sites answer a no-results search with 404 and Yahoo Auctions JP
   genuinely alternates 404/results. Hence a SECOND, much higher threshold
   for ambiguous statuses, which any single 200 clears.

2. A one-word catalog name. "Keil" is a lock maker and the German for wedge;
   it returned 331 of that hunt's 387 rows — wedge cushions, canvas
   stretchers, wooden wedges. The token matcher was right every time (it
   correctly refuses "Keilriemen"); the word simply means something else.

3. Two walled sites returning nothing, with no way to tell a stale selector
   from a soft block.

Run: python tests/test_log_findings.py
"""
import io
import os
import re
import sys
import urllib.parse

import _bootstrap                      # noqa: F401
import _paths
import lock_hunter as lh
import lockhunter.marketplaces.probes as P

FAILS = []


def _walled_phrase_used():
    """Are the walled site names DERIVED in the GUI, or retyped there?

    Asked of the parse tree, not of the text: a grep for the old sentence
    passes the moment someone reformats it, and a grep for the helper name
    passes on the import line alone. What matters is that lock_hunter.py
    CALLS it — twice, once per place that used to hold a hand-typed list."""
    import ast
    src = io.open(os.path.join(_paths.REPO_ROOT, "lock_hunter.py"),
                  encoding="utf-8").read()
    calls = [n for n in ast.walk(ast.parse(src))
             if isinstance(n, ast.Call)
             and getattr(n.func, "id", "") == "_walled_sites_phrase"]
    return len(calls) >= 2



def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


print("== 1. a bogus status does not get asked 56 times ==")
P.batch_block_arm()
for i in range(9):
    P._batch_block_note("Gumtree (UK)", 247)
chk("nine HTTP 247s do not drop it — 247 is not proof of refusal",
    "Gumtree (UK)" not in P.batch_block_dropped())
msg = P._batch_block_note("Gumtree (UK)", 247)
chk("...the tenth does", "Gumtree (UK)" in P.batch_block_dropped())
chk("...and says which status and how many", "247" in msg and "10 times" in msg, msg)

P.batch_block_arm()
for _ in range(8):
    P._batch_block_note("Buyee (JP)", 202)
chk("HTTP 202 on eight locks is still being asked",
    "Buyee (JP)" not in P.batch_block_dropped())
for _ in range(2):
    P._batch_block_note("Buyee (JP)", 202)
chk("...and dropped on the tenth", "Buyee (JP)" in P.batch_block_dropped())

P.batch_block_arm()
for _ in range(20):                    # the case the narrow list protects
    P._batch_block_note("Yahoo Auctions JP", 404)
    P._batch_block_note("Yahoo Auctions JP", 200)
chk("a site that ALTERNATES 404 and results is never dropped",
    "Yahoo Auctions JP" not in P.batch_block_dropped())

P.batch_block_arm()
P._batch_block_note("Etsy", 403)
P._batch_block_note("Etsy", 403)
chk("an unambiguous refusal still latches on the second strike",
    P.batch_block_dropped() == {"Etsy": 403}, str(P.batch_block_dropped()))
P.batch_block_disarm()

print()
print("== 2. a one-word name has to look like a lock ==")
chk("'keil' is a one-word query", P._one_word_query(lh._lock_tokens("keil")))
chk("'Keil PickProof' is not", not P._one_word_query(lh._lock_tokens("Keil PickProof")))
chk("'abloy 260' is not — the model number discriminates",
    not P._one_word_query(lh._lock_tokens("abloy 260")))

TOK = lh._lock_tokens("keil")
for title, keep in (("Keil Vorhaengeschloss Messing", True),
                    ("KEIL PickProof Zylinder", True),
                    ("Keil padlock brass", True),
                    ("Keil Holz 6-teilig", False),
                    ("Keil Set Werkzeug", False),
                    ("Keil", False)):
    got = lh._match_tokens(title, TOK) and lh._has_lock_context(title)
    chk("%-32s -> %s" % (title[:32], "kept" if keep else "dropped"), got == keep,
        "match=%s context=%s" % (lh._match_tokens(title, TOK),
                                 lh._has_lock_context(title)))

chk("the token matcher was never the problem — it refuses 'Keilriemen'",
    not lh._match_tokens("Keilriemen 13x900 Zahnriemen", TOK))
SRC = io.open(os.path.join(_paths.REPO_ROOT, "lockhunter", "marketplaces",
                           "probes.py"), encoding="utf-8").read()
i = SRC.index("def _generic_probe")
body = SRC[i:SRC.index("\ndef ", i + 10)]
chk("the rule lives in the probe, applied after the token match",
    "_one_word_query(tokens)" in body
    and body.index("_match_tokens(title, tokens)") < body.index("_one_word_query"))
chk("...and 'Lock results only' is still a DISPLAY toggle, not this",
    "display" in body.lower() and "post-scan toggle" in body)

print()
print("== 2b. …but the first cut of that rule was too blunt, and ate Maglok ==")
# "Maglok" is one plain word too, and it is a word in no language at all, so
# every title carrying it is evidence. Dropping "MAGLOK", "Vintage Maglok"
# and "Maglok 3005" for lacking wording they had no reason to carry lost a
# lock Ferf owns, silently, on every site but eBay (which has its own path).
# Keil and Maglok cannot be told apart by title. VOLUME tells them apart: an
# ordinary word fills a marketplace's first page, a coined name returns a few.
chk("'Maglok' is a one-word query, exactly like 'keil'",
    P._one_word_query(lh._lock_tokens("Maglok")))
for _t in ("MAGLOK", "Vintage Maglok", "Maglok 3005"):
    chk("...and %-16s carries no lock wording, so the old rule dropped it"
        % ('"%s"' % _t), not lh._has_lock_context(_t))


def _probe(query, titles, label="TestSite"):
    """Run the REAL _generic_probe over a page of titles, offline."""
    P._probe_stats_reset()
    _real = P._scrape_get
    P._scrape_get = lambda *a, **k: (200, "<html></html>")
    try:
        rows = P._generic_probe(
            label, "http://x",
            lambda h: [(t, "", "https://x/%d" % i) for i, t in enumerate(titles)],
            query, lambda s: None, "note")
    finally:
        P._scrape_get = _real
    with P._PROBE_STATS_LOCK:
        return rows, dict(P._PROBE_STATS.get(label) or {})

rows, st = _probe("Maglok", ["MAGLOK", "Vintage Maglok", "Maglok 3005",
                             "maglok magnet", "MAGLOK sealed"])
chk("a handful of one-word matches are KEPT now", len(rows) == 5, len(rows))
chk("...and nothing is recorded as dropped", not st.get("oneword"), st)

flood = ["Keil Holz %d-teilig" % i for i in range(1, 40)]
rows, st = _probe("keil", flood)
chk("a whole page of them is still dropped", len(rows) == 0, len(rows))
chk("...and the count is recorded so the log can say so",
    st.get("oneword") == 39, st)

rows, st = _probe("keil", flood + ["Keil Vorhaengeschloss Messing",
                                   "Keil padlock brass"])
chk("...while the real locks in that same page survive it",
    sorted(r["title"] for r in rows)
    == ["Keil Vorhaengeschloss Messing", "Keil padlock brass"],
    [r["title"] for r in rows])

# The mark itself: below it everything is kept, at it everything goes. Keeping
# junk is recoverable ("Lock results only"); dropping a real listing is not.
_n = P._ONE_WORD_FLOOD
rows, _ = _probe("maglok", ["Maglok %d" % i for i in range(_n - 1)])
chk("one under the flood mark: all kept", len(rows) == _n - 1, len(rows))
rows, _ = _probe("maglok", ["Maglok %d" % i for i in range(_n)])
chk("at the flood mark: all dropped", len(rows) == 0, len(rows))

rows, st = _probe("Abloy PL 350", ["Abloy PL 350", "abloy pl 350 lock"])
chk("a multi-word name never reaches this rule at all",
    len(rows) == 2 and not st.get("oneword"), (len(rows), st))

P._probe_stats_reset()
P._probe_stats_note("Kleinanzeigen", http=200, parsed=50, matched=0, oneword=47)
_ln = " | ".join(P._probe_summary_lines(["Kleinanzeigen"], {}))
chk("the log names the site and the number it threw away",
    "Kleinanzeigen(47)" in _ln, _ln)
chk("...and says what the judgement was",
    "ordinary word" in _ln, _ln)
P._probe_stats_reset()

print()
print("== 2c. the listing explains it, and the obvious fix made it worse ==")
# Ferf opened the Mercari listing by hand:
#   jp.mercari.com/item/m52283696831
#   "Toyo Tetsusen Kogyo Magic Lock DOM-500K" — magnetic knob lock, no
#   keyhole, which is LPU's Maglok down to the mechanism.
# The word "maglok" is nowhere in its TEXT. It is on the box, in the photo.
# So Mercari answering "no matching products" to keyword=Maglok was correct,
# and the token matcher would have thrown the title away too. Nothing was
# broken; the catalogue name and the selling name are different words.
NSRC = io.open(os.path.join(_paths.REPO_ROOT, "lockhunter", "text",
                            "normalise.py"), encoding="utf-8").read()
# Ask the BUILT index, not the source text: the first cut of this check
# scraped quoted strings out of the file and found "magic lock" inside the
# comment explaining why "magic lock" was removed.
from lockhunter.text.normalise import _ALIAS_INDEX        # noqa: E402
MAGLOK = lh._lock_tokens("Maglok")
REAL_TITLE = "Toyo Tetsusen Kogyo Magic Lock DOM-500K"
chk("the real listing title carries no 'maglok' anywhere",
    "maglok" not in lh._fold(REAL_TITLE), lh._fold(REAL_TITLE))

# The obvious fix — alias maglok <-> "magic lock" — was tried and REVERTED,
# and that round trip is what this section exists to keep. "Magic lock" is a
# MAGIC TRICK. eBay answered the added query with 120 rows and the search
# went from 5 results to 12: Toysmith pocket magic boxes, a wooden peacock
# puzzle, a gun case, a chastity cage. Every one a correct token match, and
# every one past "Lock results only" as well, because "Magic Lock Box"
# contains the word lock. Keil in a second language.
for junk in ("Vintage Toysmith Magic Lock Box Pocket Magic Tricks Set Of 2",
             "Magic Lock Box By James Israel Van Epps Wood Peacock",
             "The Magic Lock",
             "Vintage 2005 Toy smith Pocket Magic Lock Box New and Sealed"):
    chk("a magic trick is not a Maglok: %s" % junk[:34],
        not lh._match_tokens(junk, MAGLOK))
chk("the search asks for the catalogue name and nothing else",
    P._query_variants("Maglok") == ["Maglok"], P._query_variants("Maglok"))
chk("...and 'magic lock' is not in the built alias index",
    "magic lock" not in _ALIAS_INDEX and "maglok" not in _ALIAS_INDEX,
    sorted(k for k in _ALIAS_INDEX if "mag" in k))
chk("...with the reason written where the next person will read it",
    "DO NOT add" in NSRC and "MAGIC TRICK" in NSRC)
# The listing that started it stays unfindable by name, and that is the
# honest state: no phrase in its title identifies this lock and nothing else.
chk("the Toyo listing still does not match, and we are not pretending it does",
    not lh._match_tokens(REAL_TITLE, MAGLOK))
chk("what DOES match is the name actually printed on the lock",
    lh._match_tokens("MAGLOK padlock", MAGLOK))

# _fold is Latin-only — it returns an EMPTY STRING for マジック錠, the name that
# listing carries in Japanese. So a Japanese alias cannot go in that table
# either; it would fold to nothing and index nothing. A known limit, pinned
# so the next reader does not mistake it for an oversight.
chk("the normaliser is Latin-only, so a Japanese alias is not possible yet",
    lh._fold(u"\u30de\u30b8\u30c3\u30af\u932e") == "",
    repr(lh._fold(u"\u30de\u30b8\u30c3\u30af\u932e")))

print("== 3. a shut-out walled site says what the page looked like ==")
RD = io.open(os.path.join(_paths.REPO_ROOT, "chrome-extension", "reader.js"),
             encoding="utf-8").read()
chk("reader.js reports a reason when it finds nothing",
    "if (!rows.length)" in RD and "why:" in RD)
chk("...counting links and page size, so a stale selector is separable "
    "from a block", 'a[href]").length' in RD and "chars" in RD)
chk("...and naming a consent/sign-in wall", "sign-in/consent wording" in RD)
BG = io.open(os.path.join(_paths.REPO_ROOT, "chrome-extension",
                          "background.js"), encoding="utf-8").read()
chk("background.js forwards it to the app", "rows, status, why" in BG)
LH = io.open(_paths.LOCK_HUNTER, encoding="utf-8").read()
j = LH.index("def _bridge_results")
bb = LH[j:LH.index("\n    def ", j + 10)]
chk("the app logs it, but only when nothing came back",
    'payload.get("why")' in bb and "if not rows" in bb)

print()
print("== 3b. …and the two that never answered are gone entirely ==")
# Ferf, after seeing the diagnosis: "Lets remove DoneDeal and Skelbiu from the
# database search then." Both refused the direct probe AND returned 0 through
# the extension on every query of a 56-lock hunt — one wasted request and one
# wasted browser tab per lock each.
import lockhunter.walled.bridge as _BR                    # noqa: E402
PSRC0 = io.open(os.path.join(_paths.REPO_ROOT, "lockhunter", "marketplaces",
                             "probes.py"), encoding="utf-8").read()
for gone in ("DoneDeal", "Skelbiu"):
    chk("%s is not on the walled list" % gone,
        gone not in _BR._WALLED_SEARCHES, str(list(_BR._WALLED_SEARCHES)))
# v8.0.3: Mercari JP was ADDED here and then REMOVED again in the same
# version, and the removal is the part worth a tripwire. It went on for an
# INFERENCE — 200 with zero rows on all 56 locks of two hunts "cannot be a
# site with nothing to sell". Two live CHECK-SITES runs then read the page
# instead of guessing at it: it answers 該当する商品がありません, "no matching
# products", to "padlock" and to "Maglok" alike. The adapter was never
# broken, and a browser tab per lock buys the same empty answer — which is
# exactly what got DoneDeal and Skelbiu removed.
chk("Mercari JP is NOT on the walled list — it answers fine on its own",
    "Mercari JP" not in _BR._WALLED_SEARCHES, str(list(_BR._WALLED_SEARCHES)))
chk("...and its direct adapter is still there, because that is the one "
    "that works", "search_mercari_jp_direct" in PSRC0)
chk("the walled list is four sites",
    len(_BR._WALLED_SEARCHES) == 4, str(list(_BR._WALLED_SEARCHES)))
# Every walled site costs one real browser tab per lock, capped at
# _WALLED_HUNT_CAP locks. That cap is what keeps a fifth site affordable.
chk("...and a hunt still caps how many locks reach the browser",
    _BR._WALLED_HUNT_CAP == 25, _BR._WALLED_HUNT_CAP)
# reader.js needs NO rule for Mercari: its generic anchor pass already
# recognises /item/ links, which is what Mercari listing urls are.
_RJS = io.open(os.path.join(_paths.REPO_ROOT, "chrome-extension", "reader.js"),
               encoding="utf-8").read()
chk("the extension's generic pass reads /item/ links",
    re.search(r"\\/\(ad\|item\|", _RJS) is not None)

print()
print("== 3c. the walled site list exists in THREE places; they must agree ==")
# Adding Mercari to the app alone would have done nothing at all: the job is
# sent, background.js's allowlist rejects the url, and Chrome refuses the
# injection because the host is not in host_permissions. Removing DoneDeal and
# Skelbiu from the app alone did leave both in that allowlist, which is where
# they were found. Three lists, no shared source, and a mismatch is silent in
# both directions — so compare them here instead of trusting six edits.
import json as _json                                       # noqa: E402
_EXT = os.path.join(_paths.REPO_ROOT, "chrome-extension")
_BG = io.open(os.path.join(_EXT, "background.js"), encoding="utf-8").read()
_MAN = _json.loads(io.open(os.path.join(_EXT, "manifest.json"),
                           encoding="utf-8").read())

_m = re.search(r"const WALLED_HOSTS = \[(.*?)\];", _BG, re.S)
chk("background.js still declares an allowlist", _m is not None)
_hosts = set(re.findall(r'"([^"]+)"', _m.group(1))) if _m else set()

def _host(url):
    return re.sub(r"^www\.", "",
                  urllib.parse.urlsplit(url.format(q="x")).hostname or "")

_app_hosts = {_host(u) for u in _BR._WALLED_SEARCHES.values()}

# The allowlist is matched as host == w or host.endswith("." + w), so an entry
# may be a parent domain ("mercari.com" covers jp.mercari.com). Every app host
# must be covered by SOME entry, and no entry may be there for nothing.
for h in sorted(_app_hosts):
    chk("background.js allows %s" % h,
        any(h == w or h.endswith("." + w) for w in _hosts), sorted(_hosts))
for w in sorted(_hosts):
    chk("background.js's %s is a site the app actually searches" % w,
        any(h == w or h.endswith("." + w) for h in _app_hosts),
        sorted(_app_hosts))

_perm_hosts = {re.sub(r"^www\.", "", urllib.parse.urlsplit(p).hostname or "")
               for p in _MAN.get("host_permissions", [])}
_perm_hosts.discard("127.0.0.1")
chk("manifest host_permissions match the app's site list exactly",
    _perm_hosts == _app_hosts,
    "manifest=%s app=%s" % (sorted(_perm_hosts), sorted(_app_hosts)))
chk("...and its description names the sites it now opens",
    all(n.split(" (")[0] in _MAN.get("description", "")
        for n in _BR._WALLED_SEARCHES), _MAN.get("description"))

print()
print("== 3d. and nothing retypes that list in prose ==")
# The Settings row and the Connect dialog each carried a hand-typed copy. Both
# still named DoneDeal and Skelbiu after the removal and neither named what had
# been added, because a sentence in a GUI has nothing to fail against.
chk("the site names read from the list rather than being typed",
    _walled_phrase_used(), "no _walled_sites_phrase() call in lock_hunter.py")
_phrase = _BR._walled_sites_phrase()
chk("the phrase names every walled site",
    all(n.replace("(", "").replace(")", "") in _phrase
        for n in _BR._WALLED_SEARCHES), _phrase)
for gone in ("DoneDeal", "Skelbiu"):
    chk("...and no removed site is in it", gone not in _phrase, _phrase)
chk("the phrase reads as a sentence, not a repr",
    " and " in _phrase and "[" not in _phrase, _phrase)
PSRC = io.open(os.path.join(_paths.REPO_ROOT, "lockhunter", "marketplaces",
                            "probes.py"), encoding="utf-8").read()
chk("no direct DoneDeal adapter is left",
    "search_donedeal_direct" not in PSRC)
chk("no direct Skelbiu adapter is left",
    "search_skelbiu_direct" not in PSRC)
chk("...and neither is in the sweep registry",
    "DoneDeal (IE)" not in PSRC and "Skelbiu (LT)" not in PSRC)
chk("the sweep is 46 marketplaces now (45 registered + OLX)",
    len(re.findall(r'"([^"]+)":\s*search_',
                   PSRC[PSRC.index("    by_name = {"):
                        PSRC.index("\n    }", PSRC.index("    by_name = {"))])) == 45)
chk("the Skelbiu PARSER stays — the photo scrub still walks that site",
    "_parse_skelbiu" in PSRC)
SCRUB = io.open(os.path.join(_paths.REPO_ROOT, "lockhunter", "photo_scrub.py"),
                encoding="utf-8").read()
chk("...and the scrub still lists it", '"parser": "skelbiu"' in SCRUB)
MAN = io.open(os.path.join(_paths.REPO_ROOT, "chrome-extension",
                           "manifest.json"), encoding="utf-8").read()
chk("the extension no longer asks for permission on either site",
    "donedeal.ie" not in MAN and "skelbiu.lt" not in MAN)
# Pinned to a literal, this said "1.0.2" and failed on the very next bump —
# which is not the requirement. Chrome offers an update when the version
# INCREASES, so that is what to check: strictly newer than the build that
# shipped the DoneDeal/Skelbiu removal, since anything sharing a version with
# an already-installed extension is never offered at all.
_ver = tuple(int(x) for x in _MAN.get("version", "0").split("."))
chk("...and its version is newer than the last shipped one, so Chrome "
    "offers the update", _ver > (1, 0, 3), _MAN.get("version"))
chk("...and a removed site's host permission went with it",
    "jp.mercari.com" not in MAN, "jp.mercari.com is still in the manifest")

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
