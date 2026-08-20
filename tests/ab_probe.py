"""Identical calls against whichever lock_hunter.py is on sys.path, printed as
a stable, comparable transcript.

This is the stateful half: the database round trip, the LPU profile parsers,
listing verification's dead/live/bot-walled verdicts, the AI prompt, belts,
versions, prices and the wishlist baseline. The network is faked; nothing
here reaches outside the process.
"""
import sys, os, tempfile
sys.argv = ["lock_hunter.py"]
import _bootstrap, _paths                      # noqa: F401
import lock_hunter as lh

tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp
lh.DB_PATH = os.path.join(tmp, "t.db")
lh.IMG_DIR = os.path.join(tmp, "img")
lh.LOG_PATH = os.path.join(tmp, "t.log")
lh.CFG_PATH = os.path.join(tmp, "c.json")
lh.init_db()
out = []


def rec(label, fn):
    try:
        v = fn()
    except Exception as e:
        v = "%s: %s" % (type(e).__name__, e)
    out.append("%-52s %r" % (label, v))


i = lh.add_custom_lock("My Homemade Lock")
rec("add_custom_lock -> truthy", lambda: bool(i))
rec("custom_lock_rows count", lambda: len(lh.custom_lock_rows()))
ids = lh.catalog_ids_for_name("My Homemade Lock")
rec("catalog_ids_for_name count", lambda: len(ids))
lh.set_priority_locks(ids, True)
rec("priority_lock_names", lambda: sorted(lh.priority_lock_names()))
rec("priority_lock_ids", lambda: sorted(lh.priority_lock_ids()))
lh.set_priority_locks(ids, False)
rec("priority_lock_names after clearing", lambda: sorted(lh.priority_lock_names()))
lh.remove_custom_locks(ids)
rec("custom_lock_rows after removal", lambda: len(lh.custom_lock_rows()))

for s in ("https://lpubelts.com/#/profile/3f73d2ce?collection=Any",
          "3f73d2ce", "https://lpubelts.com/#/profile/3f73d2ce",
          "https://lpulocks.com/api/profile?token=t&id=3f73d2ce",
          "not a link at all"):
    rec("extract_profile_uid %r" % s, lambda s=s: lh.extract_profile_uid(s))
rec("canonical_profile_url('3f73d2ce')", lambda: lh.canonical_profile_url("3f73d2ce"))

for t in ('{"tag_name": "v7.1.1"}', 'Release v7.0.9 is out', 'nothing here'):
    rec("_latest_from_text %r" % t[:24], lambda t=t: lh._latest_from_text(t))
for raw in ("Black 3", "  blue ", "nonsense", ""):
    rec("_canonical_belt %r" % raw, lambda raw=raw: lh._canonical_belt(raw))
for n in (0, 1, 3, 50, 500):
    rec("_rarity_stars %d" % n, lambda n=n: lh._rarity_stars(n))
for s, c in (("US $40.00", ""), ("1.234,56", "EUR"), ("249 kr", "SEK"), ("", "")):
    rec("_parse_price %r %r" % (s, c), lambda s=s, c=c: lh._parse_price(s, c))
for v in ("7.0.4", "7.1.1", "7.0.9", "6.2.11"):
    rec("_version_tuple %r" % v, lambda v=v: lh._version_tuple(v))
rec("build_prompt length band",
    lambda: len(lh.build_prompt("Abloy PL 350", "used", "", deep=True, sales="Both")) // 500)
rec("build_prompt names the lock",
    lambda: "Abloy PL 350" in lh.build_prompt("Abloy PL 350", "used", "", sales="Both"))
rec("_looks_like_claude_key junk", lambda: lh._looks_like_claude_key("hello"))
rec("_looks_like_claude_key real",
    lambda: lh._looks_like_claude_key("sk-ant-api03-" + "x" * 80))

lh._scrape_get = lambda url, *a, **k: {
    "http://live/1": (200, "<html>" + "x" * 30000 + "Buy It Now Add to cart</html>"),
    "http://dead/1": (404, ""),
    "http://walled/1": (403, "just a moment... checking your browser"),
}[url]
rows = [{"title": "a", "url": "http://live/1", "site": "eBay"},
        {"title": "b", "url": "http://dead/1", "site": "eBay"},
        {"title": "d", "url": "http://walled/1", "site": "Etsy"}]
rec("verify_listings keeps",
    lambda: sorted(r["url"] for r in lh.verify_listings(rows, lambda s: None)))

lh._wl_save_seen({"http://a", "http://b"})
rec("_wl_load_seen", lambda: sorted(lh._wl_load_seen()))
rec("_wl_has_baseline", lambda: lh._wl_has_baseline())

conn = lh.db()
lh._insert_listing_row(conn, "Abloy PL 350",
                       {"title": "Abloy PL 350 padlock", "url": "http://x/1",
                        "site": "eBay", "price": "$40", "currency": "",
                        "condition": "used"})
lh._insert_listing_row(conn, "Bond",
                       {"title": "James Bond 007 DVD", "url": "http://x/2",
                        "site": "eBay", "price": "$5", "currency": "",
                        "condition": "used"})
conn.commit()
rec("listings stored", lambda: conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0])
rec("price history rows",
    lambda: conn.execute("SELECT COUNT(*) FROM listing_history").fetchone()[0])
rec("tables", lambda: sorted(r[0] for r in conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table'")))
rec("locks columns", lambda: [r[1] for r in conn.execute("PRAGMA table_info(locks)")])
conn.close()
print("\n".join(out))
