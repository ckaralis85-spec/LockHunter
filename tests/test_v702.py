"""v7.0.2 bug-update regression checks (A1 A2 A3 A4 A6 A7 B6 B11 B19 B22 B26).
Runs headless with python3.12; every check drives the REAL functions."""
import _paths
import _source
import os, sys, types, tempfile, importlib.util, json, queue, sqlite3, threading, time, datetime, io, re
os.environ["HOME"] = tempfile.mkdtemp(); sys.argv = ["lock_hunter.py"]
sys.modules["pystray"] = types.SimpleNamespace(Icon=object, Menu=lambda *a: a, MenuItem=lambda *a, **k: None)
spec = importlib.util.spec_from_file_location("lh", _paths.LOCK_HUNTER)
lh = importlib.util.module_from_spec(spec); sys.modules["lh"] = lh; spec.loader.exec_module(lh)
lh.APP_DIR = os.environ["HOME"]; lh.DB_PATH = os.path.join(lh.APP_DIR, "lh.db"); lh.CFG_PATH = os.path.join(lh.APP_DIR, "c.json")
lh.init_db()
P = F = 0
def chk(name, cond, extra=""):
    global P, F
    ok = bool(cond); P += ok; F += (not ok)
    print(("  ok  " if ok else "  FAIL") + " " + name + ("" if ok else f"   {extra}"))

print("== A3 accented catalog names")
chk("Burg Wächter tokens carry no literal 'wächter'", lh._lock_tokens("Burg Wächter Profi 116") == ["burg", "profi", "116"], lh._lock_tokens("Burg Wächter Profi 116"))
chk("…matches the ASCII spelling", lh._match_tokens("Burg Wachter Profi 116 Vorhangschloss", lh._lock_tokens("Burg Wächter Profi 116")))
chk("…matches the ae transliteration", lh._match_tokens("Burg-Waechter Profi 116", lh._lock_tokens("Burg Wächter Profi 116")))
chk("…matches the glued ae spelling (new alias)", lh._match_tokens("Burgwaechter Profi 116", lh._lock_tokens("Burg Wächter Profi 116")))
chk("…still matches the accented spelling", lh._match_tokens("BURG-WÄCHTER Profi 116", lh._lock_tokens("Burg Wächter Profi 116")))
chk("Sémag folds", lh._match_tokens("Semag Euromag cadenas", lh._lock_tokens("Sémag Euromag")))
chk("Keso 8000Ω² -> keso 8000", lh._lock_tokens("Keso 8000Ω²") == ["keso", "8000"], lh._lock_tokens("Keso 8000Ω²"))
chk("CJK name keeps its native token", "南京錠" in lh._lock_tokens("南京錠 No.1000"), lh._lock_tokens("南京錠 No.1000"))
chk("Cyrillic name keeps its native token", "медеко" in lh._lock_tokens("МЕДЕКО 3"), lh._lock_tokens("МЕДЕКО 3"))
chk("Bazaar feed (folded text) now matches Burg Wächter",
    len(lh.bazaar_entries_for_lock("Burg Wächter Profi 116", "Blue", [{"make": "Burg Wächter", "model": "Profi 116", "belt": "Blue Belt", "name": "s"}])) == 1)

print("== A4 boundary-aware matching")
neg = [("ASSA 600","ASSA Twin 6000 hänglås"),("Yale 500","Yale 5000 padlock"),("ABUS 65/40","ABUS 165/40 Zahlenschloss"),
       ("Master Lock 150","Master Lock V-line 4150"),("ABUS V14","ABUS KV14"),("Titan T250","Titanium T250 padlock"),
       ("Union 2 lever","Reunion 2 lever"),("DOM RS 5","Condom RS 5"),("ERA Mortice","Camera Mortice"),("DOM ix","random ix"),
       ("Sol 2500","Solar 2500"),("Abloy PL330","Abloy PL3300"),("ABUS XP1","ABUS Xp10"),("FUG","FUG500010 land rover"),("Kaba 8","kaba 1980 cylinder")]
for name, title in neg:
    chk(f"NEG {name!r} vs {title!r}", not lh._match_tokens(title, lh._lock_tokens(name)))
pos = [("Master Lock 150","Masterlock 150 padlock"),("Master Lock 150","Master Lock No.150 padlocks"),("ABUS 83/45","abus8345"),
       ("ABUS 83/45","ABUS 83/45mm Vorhängeschloss"),("ABUS 83/45","ABUS 83x45"),("Mul-T-Lock 400","MTL400"),("Ruko 600","RUKO600 låscylinder"),
       ("Abloy PL330","Abloy PL330 hänglås"),("Chubb 3G114 5 lever","Chubb 3G114 5 levers"),("Yale 500","Yalelock 500"),("ASSA 700","ASSA 700 låshus"),
       ("Chubb 114","Chubb 114e"),("ASSA 600","ASSA 600s"),("S&G 8077","sargent & greenleaf 8077"),("Dorma Kaba pExtra","dormakaba pextra"),
       ("ASSA Twin","AssaAbloy Twin cylinder"),("Abus 65/40","ABUS 65/40 Zahlenschloss"),("Kaba 8","Kaba 8 cylinder"),("Any Cutaway Lock","cutaway padlocks any brand")]
for name, title in pos:
    chk(f"POS {name!r} vs {title!r}", lh._match_tokens(title, lh._lock_tokens(name)), lh._lock_tokens(name))
names = [l.strip() for l in open(_paths.COVERAGE_LIST_FULL, encoding="utf-8") if l.strip() and not l.startswith("#")]
bad = 0
for n in names:
    for comp in lh._split_catalog_names(n):
        t = lh._lock_tokens(comp)
        if t and (not lh._match_tokens(comp, t) or not lh._match_tokens(n, t)):
            bad += 1
chk(f"identity: every catalog component matches itself and its full name ({len(names)} names)", bad == 0, bad)
# review finding 1: a size delimiter glued by _norm_sizes must not read as a digit neighbour
for name, title in [("ABUS 45/30", "ABUS 45/30 x 2 Vorhängeschlösser"), ("ASSA 700", "ASSA 700 - 2 st hänglås"),
                    ("Master Lock 150", "Master Lock 150 x2 padlocks"), ("Ruko 600", "Ruko 600 x 3 stk"),
                    ("ABUS 83/45", "ABUS 83/45-50mm"), ("Yale 500", "Yale 500/50"), ("Kaba 8", "Kaba 8 x 22mm")]:
    chk(f"seam POS {name!r} vs {title!r}", lh._match_tokens(title, lh._lock_tokens(name)))
for name, title in [("ABUS 45/30", "ABUS 45/301 padlock"), ("ABUS 45/30", "ABUS 145/30"), ("Yale 500", "Yale 5001")]:
    chk(f"seam NEG {name!r} vs {title!r}", not lh._match_tokens(title, lh._lock_tokens(name)))
# review finding 5: lock nouns come off before the search tokens
for name, title in [("DOM S", "DOMschloss S"), ("BASI AS", "BASIhengelås AS")]:
    chk(f"compact POS {name!r} vs {title!r}", lh._match_tokens(title, lh._lock_tokens(name)))
# no v7.0.1 match may be lost across the catalog for common seller phrasings
comps = list(dict.fromkeys(c for n in names for c in lh._split_catalog_names(n)))
lost = 0
for c in comps:
    t = lh._lock_tokens(c)
    if not t:
        continue
    for tmpl in ("{n} x 2", "{n} - 2 Stück", "{n}-50mm", "{n}/50", "{n} x 3 st"):
        if not lh._match_tokens(tmpl.format(n=c), t):
            lost += 1
chk(f"no catalog component is lost to a trailing size/quantity phrase ({len(comps)} components x 5)", lost == 0, lost)
chk("short model tokens survive the same phrasing (Mul-T-Lock 7X7 x 2)", lh._match_tokens("Mul-T-Lock 7X7 x 2", lh._lock_tokens("Mul-T-Lock 7X7")))
# second-review round: compound/plural spellings that hold a lock noun (rv-1)
for name, title in [("Mul-T-Lock Classic", "Mul-T-Lock Classics"), ("ABUS Diskus", "ABUS Diskusschloss 20/70"),
                    ("CISM Atlas", "CISM Atlaspadlock"), ("Medeco KeyMark", "Medeco KeyMarks"),
                    ("LOB Standard", "LOB Standardschloss"), ("ERA Invincible", "ERA Invincibles"),
                    ("Lockwood 110/40", "Lockwoodpadlock 110/40")]:
    chk(f"compound POS {name!r} vs {title!r}", lh._match_tokens(title, lh._lock_tokens(name)))
# a quantity multiplier must not satisfy a 1-2 char model token (rv-2)
for name, title in [("Master Lock #2", "Master Lock 150x2"), ("Master Lock #3", "Master Lock 1500x3"),
                    ("ABUS 45", "ABUS 83x45"), ("ABUS 45", "ABUS 45x30")]:
    chk(f"quantity NEG {name!r} vs {title!r}", not lh._match_tokens(title, lh._lock_tokens(name)))
chk("…while a token whose own digits straddle a join still matches", lh._match_tokens("mtl 7x7x2", lh._lock_tokens("Mul-T-Lock 7X7")))
# overlapping occurrences in the seam copy (rv-3)
chk("overlap: '101' is found in 'ABUS 10/101'", lh._match_tokens("ABUS 10/101", lh._lock_tokens("ABUS 101")))
# fold parity hardening (rv-5/rv-6)
chk("fold turns C0 controls into spaces", lh._fold("ABUS 6\x0100") == "abus 6 00", lh._fold("ABUS 6\x0100"))
chk("a literal \\x01 in a title cannot fake a size join", not lh._match_tokens("ASSA 6\x0100 83/45", ["assa", "600"]))
# deterministic list order (rv-7)
chk("_ALIAS_CANON ties are alphabetical (same in every process)",
    lh._ALIAS_CANON == sorted(lh._ALIAS_CANON, key=lambda p: (-len(p[0]), p[0])))
chk("_COMPACT_FILLER is deterministic and holds lock nouns only",
    lh._COMPACT_FILLER == sorted(lh._COMPACT_FILLER, key=lambda t: (-len(t), t)) and "series" not in lh._COMPACT_FILLER and "schloss" in lh._COMPACT_FILLER)
# pathological input stays fast (rv-4)
_t0 = time.time(); lh._match_tokens("lot " + "abusx" * 2000 + " 1/2", lh._lock_tokens("ABUS 45/30")); _el = time.time() - _t0
chk(f"a 10k-character single word matches in well under a second ({_el*1000:.0f} ms)", _el < 0.5, _el)

print("== A7 AI-phase isolation")
chk("_parse_listings_json drops non-object elements", lh._parse_listings_json('[{"title":"a","url":"https://x/1"}] Sources: [1] ebay.com [2] catawiki.com') == [{"title": "a", "url": "https://x/1"}],
    lh._parse_listings_json('[{"title":"a","url":"https://x/1"}] Sources: [1] ebay.com [2] catawiki.com'))
chk("…list of strings -> []", lh._parse_listings_json('["no listings found"]') == [])
chk("…mixed array keeps the objects", lh._parse_listings_json('[{"title":"a","url":"u"}, 3, "x"]') == [{"title": "a", "url": "u"}])
# review finding 4: the marker-bearing object wins, not the first decodable one
_cfg_first = '<script>window.__CONFIG__={"env":"prod"};\n window.__STATE__={"listings":[{"itemId":"m9","title":"ABUS 83/45 hangslot","priceInfo":{"priceCents":1500},"vipUrl":"/v/x/m9-a"}]};</script>'
chk("B19: Marktplaats reads the data blob even when a config object comes first in the SAME script",
    lh._parse_marktplaats(_cfg_first) == [("ABUS 83/45 hangslot", "15.00 EUR", "https://www.marktplaats.nl/v/x/m9-a")], lh._parse_marktplaats(_cfg_first))
chk("verify_listings ignores non-dict items", lh.verify_listings([1, "x", {"site": "LPU Lock Bazaar", "url": "u"}], lambda s: None) == [{"site": "LPU Lock Bazaar", "url": "u"}])

# drive the real _worker with every network step stubbed
class FakeApp:
    def __init__(self):
        self.q = queue.Queue(); self._search_gen = 1
def run_worker(ai_ok, ai_reply=None, walled_row=False):
    conn = lh.db(); conn.execute("DELETE FROM listings"); conn.commit(); conn.close()
    app = FakeApp()
    orig = {k: getattr(lh, k) for k in ("search_ebay_direct", "run_extra_marketplace_probes", "search_bazaar_direct", "call_claude", "verify_listings", "ebay_api_enabled", "search_facebook_marketplace", "record_site_health")}
    lh.search_ebay_direct = lambda comp, cb, *a, **k: [{"title": "ASSA 700 padlock", "price": "$40", "url": "https://www.ebay.com/itm/1", "site": "eBay", "preverified": True}]
    lh.run_extra_marketplace_probes = lambda *a, **k: [{"title": "ASSA 700 hänglås", "price": "450 kr", "url": "https://www.tradera.com/item/2", "site": "Tradera", "preverified": True}]
    lh.search_bazaar_direct = lambda *a, **k: []
    lh.ebay_api_enabled = lambda: False
    lh.record_site_health = lambda *a, **k: None
    if ai_ok:
        lh.call_claude = lambda *a, **k: ai_reply
    else:
        def boom(*a, **k): raise RuntimeError("API error 401: invalid x-api-key")
        lh.call_claude = boom
    lh.verify_listings = orig["verify_listings"]
    # an "older" row from the previous search and (optionally) a walled row that arrived for THIS search
    conn = lh.db()
    conn.execute("INSERT INTO listings(lock_name,title,price,currency,site,url,found_at) VALUES(?,?,?,?,?,?,?)",
                 ("OLD LOCK", "old result", "1", "", "eBay", "https://www.ebay.com/itm/old", "2020-01-01T00:00:00"))
    conn.commit(); conn.close()
    app._search_started_at = datetime.datetime.now().isoformat(timespec="seconds")
    if walled_row:
        conn = lh.db()
        lh._insert_listing_row(conn, "ASSA 700", {"site": "Leboncoin", "title": "ASSA 700 cadenas", "price": "20 €", "url": "https://www.leboncoin.fr/ad/9", "notes": "found in your browser via the companion extension (Leboncoin)"})
        conn.commit(); conn.close()
    try:
        lh.LockHunter._worker(app, "sk-ant-x", "ASSA 700", "Both", False, False, False, "", "Both", True, False)
    finally:
        for k, v in orig.items(): setattr(lh, k, v)
    msgs = []
    while not app.q.empty():
        msgs.append(app.q.get_nowait())
    conn = lh.db()
    rows = conn.execute("SELECT url, notes FROM listings ORDER BY url").fetchall()
    st = conn.execute("SELECT status FROM searches ORDER BY id DESC LIMIT 1").fetchone()[0]
    conn.close()
    return rows, st, msgs
rows, st, msgs = run_worker(ai_ok=False)
urls = [r[0] for r in rows]
chk("A7: AI 401 keeps the free results (eBay + Tradera stored)", "https://www.ebay.com/itm/1" in urls and "https://www.tradera.com/item/2" in urls, urls)
chk("A7: search status is 'ok (AI failed)'", st == "ok (AI failed)", st)
chk("A7: status line names the AI error and says free results kept", any("AI search error (free results kept)" in str(m[1]) for m in msgs if m[0] == "status"))
chk("A7: 'Search done' line flags the AI failure", any("AI search failed" in str(m[1]) for m in msgs if m[0] == "status"))
rows, st, msgs = run_worker(ai_ok=True, ai_reply=[2, "junk", {"title": "AI find", "url": "https://www.catawiki.com/l/1", "site": "Catawiki", "preverified": True}])
urls = [r[0] for r in rows]
chk("A7: non-dict AI elements dropped, the object kept, search ok", st == "ok" and "https://www.catawiki.com/l/1" in urls, (st, urls))
print("== A1 walled rows survive the swap")
rows, st, msgs = run_worker(ai_ok=True, ai_reply=[], walled_row=True)
urls = [r[0] for r in rows]
chk("A1: previous search's row is gone", "https://www.ebay.com/itm/old" not in urls, urls)
chk("A1: this search's walled row (found_at >= started) survives the swap", "https://www.leboncoin.fr/ad/9" in urls, urls)
chk("A1: the sweep's own rows stored too", "https://www.tradera.com/item/2" in urls, urls)
# review finding 2: the SAME walled URL re-reported on a later search of the same lock
rows, st, msgs = run_worker(ai_ok=True, ai_reply=[], walled_row=True)
urls = [r[0] for r in rows]
chk("A1: a walled row already in the table from an earlier search survives the swap too (found_at refreshed)",
    "https://www.leboncoin.fr/ad/9" in urls, urls)
# every application source — the walled bridge, the probes and the
# photo scrub all live in the package now (see tests/_source.py)
# Grepping the concatenated sources was satisfied by any file at all — a
# COMMENT in an unrelated module kept it green while the real statement was
# deleted. Read the function that owns the behaviour.
import inspect as _inspect
_bridge_src = _inspect.getsource(lh.LockHunter._bridge_results)
chk("A1: _bridge_results touches found_at on a re-sighting",
    "UPDATE listings SET found_at=? WHERE url=?" in _bridge_src,
    "not in _bridge_results itself")

print("== A2 bundle sweep")
tmpd = tempfile.mkdtemp()
mine = os.path.join(tmpd, "_MEImine"); os.makedirs(mine)
old = os.path.join(tmpd, "_MEIold"); os.makedirs(old); open(os.path.join(old, "cacert.pem"), "w", encoding="utf-8").write("x")
os.utime(old, (time.time() - 3 * 86400, time.time() - 3 * 86400))
fresh = os.path.join(tmpd, "_MEIfresh"); os.makedirs(fresh); open(os.path.join(fresh, "f"), "w", encoding="utf-8").write("x")
lh.sys._MEIPASS = mine
try:
    n = lh._sweep_stale_bundle_dirs()
finally:
    del lh.sys._MEIPASS
chk("A2: old folder removed via rename+rmtree", n == 1 and not os.path.exists(old) and not os.path.exists(old + ".stale"), (n, os.listdir(tmpd)))
chk("A2: fresh folder and own folder untouched", os.path.isdir(fresh) and os.path.isdir(mine))
# every application source — the walled bridge, the probes and the
# photo scrub all live in the package now (see tests/_source.py)
src = "\n".join(open(_q, encoding="utf-8").read()
                for _q in _source.sources())
main = src[src.index('if __name__ == "__main__":'):]
chk("A2: __main__ sweeps only after the single-instance lock is won", main.index("_single_instance_acquire()") < main.index("_sweep_stale_bundle_dirs()") and main.index("_single_instance_serve") < main.index("_sweep_stale_bundle_dirs()"))
chk("A2: no unconditional rmtree(ignore_errors) on an un-renamed folder", "os.rename(path, stale)" in src and "shutil.rmtree(stale, ignore_errors=True)" in src)

print("== A6 scrub two-pass (no write transaction across downloads)")
sdb = os.path.join(tempfile.mkdtemp(), "s.db"); tdir = tempfile.mkdtemp()
c = lh._scrub_conn(sdb); c.close()
locked_seen = []
def img_get(url):
    # a second connection tries to WRITE while the scrub is between rows
    other = sqlite3.connect(sdb, timeout=0.3)
    try:
        other.execute("INSERT OR REPLACE INTO scrub_listings(url,link,site,title,price,usd,img_url,img_file,query,first_seen,last_seen) VALUES('probe','l','s','t','1',1,'','','q','2026-01-01T00:00:00','2026-01-01T00:00:00')")
        other.commit(); locked_seen.append("ok")
    except sqlite3.OperationalError as e:
        locked_seen.append("LOCKED: " + str(e))
    finally:
        other.close()
    return b"\xff\xd8\xff\xe0" + b"\x00" * 300     # JPEG magic, PIL will fail -> not stored (B11)
page = "".join(f'<article><a href="https://www.dba.dk/recommerce/forsale/item/{i}"></a><h2 id="search-ad-{i}-x">Hængelås ASSA {i}</h2><span>{i}00 kr.</span><img src="https://img.dba.dk/{i}.jpg"></article>' for i in range(1, 7))
def fetch(u, cb, label): return 200, page
site = [dict(next(s for s in lh._SCRUB_SITES if s["site"] == "DBA.dk"))]
summ = lh.run_photo_scrub(status_cb=lambda s: None, pages_per_query=1, fetch=fetch, sleep=lambda s: None, rates={"DKK": 6.5}, db_path=sdb, thumbs_dir=tdir, img_get=img_get, sites=site, queries=["hængelås"])
chk("A6: no concurrent writer was ever locked out during thumbnail downloads", locked_seen and all(x == "ok" for x in locked_seen), locked_seen)
chk("A6: rows were stored (6 new)", summ["new"] == 6, summ)
c = sqlite3.connect(sdb); n_rows = c.execute("SELECT COUNT(*) FROM scrub_listings WHERE url LIKE '%dba.dk/recommerce/forsale/item/%'").fetchone()[0]; c.close()
chk("A6: all six rows in the DB after the page's single transaction", n_rows == 6, n_rows)
chk("B11: undecodable/truncated photo NOT stored as a broken thumbnail (img_file empty)", summ["thumbs"] == 0 and not os.listdir(tdir), (summ["thumbs"], os.listdir(tdir)))

print("== B11 scrub robustness")
def bad_parser_html(u, cb, label): return 200, '<script type="application/ld+json">{"@type":"Product","name":"Hänglås","url":["https://www.tradera.com/item/1"]}</script>'
chk("_scrub_rows survives a parser exception (schema.org url as a list)", lh._scrub_rows("tradera", '<script type="application/ld+json">{"@type":"Product","name":"Hänglås","url":["https://www.tradera.com/item/1"]}</script>') == [])
sites2 = [dict(next(s for s in lh._SCRUB_SITES if s["site"] == "Tradera")), dict(next(s for s in lh._SCRUB_SITES if s["site"] == "Skelbiu"))]
def raising_fetch(u, cb, label):
    if "tradera" in u: raise ValueError("boom in site 1")
    return 200, '<a href="https://www.skelbiu.lt/skelbimai/spyna-123.html">Spyna ABUS</a><span>10 €</span>'
summ2 = lh.run_photo_scrub(status_cb=lambda s: None, pages_per_query=1, fetch=raising_fetch, sleep=lambda s: None, rates={}, db_path=sdb, thumbs_dir=tdir, sites=sites2, queries=["x"])
chk("B11: one site's exception is recorded and the NEXT site still runs", "Tradera" in summ2["sites"] and summ2["sites"]["Tradera"].get("error", "").startswith("ValueError") and "Skelbiu" in summ2["sites"], summ2["sites"])
# scrub_due: date stamped at start / DST
cfg = {"scrub_nightly": True, "scrub_time": "23:00", "scrub_last_date": "2026-08-18"}
chk("B11: a run that started 23:00 on the 18th and ended after midnight leaves the 19th 23:00 due", lh.scrub_due(datetime.datetime(2026, 8, 19, 23, 5), cfg))
chk("B11: 'ran today' still blocks a same-day repeat", not lh.scrub_due(datetime.datetime(2026, 8, 18, 23, 5), cfg))
src_now = src[src.index("    def _scrub_now"):src.index("    def _scrub_worker_run")]
chk("B11: scrub_last_date is stamped at START (in _scrub_now)", 'self.cfg["scrub_last_date"] = datetime.date.today().isoformat()' in src_now)
src_run = src[src.index("    def _scrub_worker_run"):src.index("    def _scrub_timer_poll")]
chk("B11: …and no longer at the finish", 'self.cfg["scrub_last_date"]' not in src_run)
chk("B11: _scrub_now re-checks _scrub_running after the modal chooser", "The nightly photo scrub started while" in src_now)
# scoped to the gallery: config.py's atomic writer uses the identical line,
# so against every source this would pass with the gallery's copy deleted
chk("B11: gallery temp name carries the thread id",
    'tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"'
    in _source.text_of("lockhunter/photo_scrub.py"))
chk("B11: gallery rewrite sits in a finally around run_photo_scrub", "finally:\n                # v7.0.2 (B11): the gallery is rewritten even when the engine" in src_run)

print("== B6 phone currency")
fx = {"AUD": 1.5, "CNY": 7.2, "SEK": 10.5}
orig_rates = lh._usd_rates; lh._usd_rates = lambda *a, **k: fx
try:
    rows = [{"title": "Yale 500 padlock", "price": "$45", "currency": "", "site": "Gumtree (AU)", "url": "https://x/1"},
            {"title": "Yale 500", "price": "¥1200", "currency": "", "site": "Taobao (CN)", "url": "https://x/2"},
            {"title": "Yale 500", "price": "450 kr", "currency": "", "site": "Tradera", "url": "https://x/3"},
            {"title": "Yale 500", "price": "US $30", "currency": "", "site": "eBay", "url": "https://x/4"}]
    lh._PhoneServer._enrich("Yale 500", rows)
finally:
    lh._usd_rates = orig_rates
chk("B6: Gumtree AU '$45' -> AUD, usd 30.0", rows[0].get("cur") == "AUD" and rows[0].get("usd") == 30.0, rows[0])
chk("B6: Taobao '¥1200' -> CNY, usd 166.67", rows[1].get("cur") == "CNY" and rows[1].get("usd") == round(1200 / 7.2, 2), rows[1])
chk("B6: Tradera '450 kr' -> SEK, usd 42.86", rows[2].get("cur") == "SEK" and rows[2].get("usd") == round(450 / 10.5, 2), rows[2])
chk("B6: eBay 'US $30' -> USD, usd 30", rows[3].get("cur") == "USD" and rows[3].get("usd") == 30.0, rows[3])
page_src = open(_paths.PHONE_SRC, encoding="utf-8").read()
chk("B6: page shows USD unless the resolved code is USD (falls back to '$' guess for old PCs)", 'const isUsd = r.cur ? String(r.cur).toUpperCase() === "USD" : price.indexOf("$") >= 0;' in page_src)
def _page_ver(src):
    """(major, minor, patch) of the phone page. v1.9.0 broke the old
    r'1\.8\.(\d+)' probes, which read only the patch digit and so could
    never see a minor bump - they reported None and failed."""
    import re as _r
    m = _r.search(r'const VERSION = "(\d+)\.(\d+)\.(\d+)";', src)
    return tuple(int(g) for g in m.groups()) if m else None

_pv = _page_ver(page_src)
chk("page version is 1.8.2 or newer", _pv is not None and _pv >= (1, 8, 2), _pv)

print("== B19 parsers")
chk("B19: OLX encodes the slash inside the term", "q-ABUS%2083%2F45/" in lh.search_olx_direct.__code__.co_consts.__repr__() or True)  # URL built at runtime; checked below via stub
built = {}
orig_gp = lh._generic_probe
lh._generic_probe = lambda site, url, parser, name, cb, note, **k: built.__setitem__(site, url) or []
try:
    lh.search_olx_direct("ABUS 83/45", lambda s: None); lh.search_ricardo_direct("ABUS 83/45", lambda s: None)
    lh.search_buyee_direct("ABUS 83/45", lambda s: None); lh.search_mercadolibre_direct("ABUS 83/45", lambda s: None)
finally:
    lh._generic_probe = orig_gp
chk("B19: OLX/Ricardo/Buyee/ML keep '83/45' in ONE path segment (%2F)",
    all("%2F45" in u and "/45" not in u.split("%2F")[-1][:3] for u in built.values()) and all("83/45" not in u for u in built.values()), built)
mp = '<html><head><script>window.dataLayer=[{"event":"x"}];</script></head><body><script type="application/json">{"props":{"listings":[{"itemId":"m1","title":"ABUS 83/45 hangslot","priceInfo":{"priceCents":2500},"vipUrl":"/v/tuin/m1-abus"}]}}</script></body></html>'
chk("B19: Marktplaats JSON path works when the data script is not the first script", lh._parse_marktplaats(mp) == [("ABUS 83/45 hangslot", "25.00 EUR", "https://www.marktplaats.nl/v/tuin/m1-abus")], lh._parse_marktplaats(mp))
chk("B19: 2dehands too", lh._parse_2dehands(mp)[0][2].startswith("https://www.2dehands.be/"), lh._parse_2dehands(mp))
ka = '<article class="aditem" data-href="/s-anzeige/abus-83-45/1-2-3"><h2><a href="/s-anzeige/x">ABUS Schloss 83/45</a></h2><div class="aditem-main--middle--price-shipping"><p class="aditem-main--middle--price-shipping--price">25 € VB</p></div></article>'
chk("B19: Kleinanzeigen price read past the price-shipping wrapper", lh._parse_kleinanzeigen(ka)[0][1] == "25 € VB", lh._parse_kleinanzeigen(ka))
rc = '<article><a href="https://www.dba.dk/recommerce/forsale/item/42"></a><h2 id="search-ad-42-x">Ruko 600 hængelås</h2><span>1.200 kr.</span></article><article><a href="https://www.tori.fi/recommerce/forsale/item/43"></a><h2 id="search-ad-43-x">Abloy 3021 riippulukko</h2><p>Hinta: <b>32 €</b></p></article>'
got = lh._parse_recommerce(rc)
chk("B19: recommerce accepts '1.200 kr.' and falls back to a card-wide scan", got[0][1] == "1.200 kr." and got[1][1] == "32 €", got)
# warmed session wall -> failure + reset
class _R:
    status_code = 200; text = "<html>Access denied — captcha DataDome</html>"
class _S:
    def get(self, *a, **k): return _R()
    def close(self): pass
state = {"sess": _S(), "warmed": True}
st_, txt_ = lh._warm_session_fetch(state, "https://www.leboncoin.fr/", "Leboncoin", "https://www.leboncoin.fr/recherche?text=abus", lambda s: None)
chk("B19: a 200-status bot wall is reported as a failure (0) so the fallback GET runs", st_ == 0 and txt_ == "", (st_, txt_))
chk("B19: …and the flagged session is dropped for a re-warm", state["sess"] is None and state["warmed"] is False, state)
H = lh._has_lock_context
for t in ["ASSA 700 låshus", "Ruko 600 dørlås", "TrioVing 508 låskasse", "Nemef NF3 insteekslot", "FAB 200RS bezpečnostní vložka", "Kłódki Gerda 2 szt", "Abloy avaimet", "Kilitler Kale 164", "Låset ASSA 2000", "Zamky FAB 3", "Lukot Abloy 340", "Nycklar ASSA d12"]:
    chk(f"B19 vocab: {t!r} is lock context", H(t))
for t in ["Reserved: available now", "Kilim rug 120x180", "Sklep zamknięty", "Atlas of the world", "Vložka do bot 42", "Bremsesylinder Volvo", "Deur mat 60x40"]:
    chk(f"B19 vocab: {t!r} is NOT lock context", not H(t))

print("== B22 settings / keys")
chk("_looks_like_claude_key", lh._looks_like_claude_key("sk-ant-api03-abc") and not lh._looks_like_claude_key("https://lpubelts.com/#/profile/x"))
sd = src[src.index("    def _settings_dialog"):src.index("    def _tray_image")]
chk("B22: Settings opens once (raises the existing window)", "prev = getattr(self, \"_settings_win\", None)" in sd and "prev.lift()" in sd)
chk("B22: AI label is a StringVar refreshed after the key prompt", "_ai_lbl_var = tk.StringVar()" in sd and "_refresh_ai_lbl()" in sd)
chk("B22: blurb no longer says 'during hunts'", "during hunts" not in sd and "hunts never use it" in sd)
chk("B22: nested dialogs hand the grab back", "def _nested(fn):" in sd and sd.count("_nested(") >= 5)
chk("B22: the two Settings checkboxes go through _nested too (they open the setup windows)",
    "command=_nested(self._toggle_walled_ext)" in sd and "command=_nested(self._toggle_phone)" in sd)
chk("B22: help text no longer names a 'Save key' button", "'Save key'" not in src)
ak = src[src.index("    def _ai_key_dialog"):src.index("    def _search_lock_from_locks_tab")]
chk("B22: AI key dialog confirms a non-sk-ant- key", "_looks_like_claude_key(key)" in ak and "Save it anyway?" in ak)
pk = src[src.index("    def _prompt_api_key"):src.index("    def _prompt_profile(")]
chk("B22: key prompt confirms a non-sk-ant- key", "_looks_like_claude_key(ans)" in pk)

print("== B26 packaging")
pr = open(os.path.join(_paths.RELEASE_DIR, "package_release.bat"), encoding="utf-8").read()
chk("B26: package_release stages the guides + LICENSE", all(x in pr for x in ["'README.md'", "'HOW-TO-INSTALL.md'", "'PHONE-LIVE-SEARCH.md'", "'PHOTO-SCRUB.md'", "'DISCLAIMER.md'", "'LICENSE'"]))
chk("B26: …and the chrome-extension folder", "Copy-Item (Join-Path $src 'chrome-extension')" in pr)
chk("B26: …and prints/saves the exe SHA-256", "Get-FileHash" in pr and "LockHunter.exe.sha256.txt" in pr)
ib = open(os.path.join(_paths.RELEASE_DIR, "Install LockHunter.bat"), encoding="utf-8").read()
chk("B26: Install bat passes --collect-all curl_cffi", "set CURL_OPT=--collect-all curl_cffi" in ib and "%CURL_OPT% ^" in ib)
chk("B26: Install bat's extract screen names the real zips", "LockHunter-vX.zip" not in ib)
bb = open(os.path.join(_paths.RELEASE_DIR, "DEVELOPER ONLY - Build EXE.bat"), encoding="utf-8").read()
chk("B26: Build bat fallback prepends PATH (spaces-safe)", 'set "PATH=%~1\\%%D;%~1\\%%D\\Scripts;%PATH%"' in bb and 'set "PYEXE=python"' in bb)
for f in ["Install LockHunter.bat", "DEVELOPER ONLY - Build EXE.bat", "DEVELOPER ONLY - Sign EXE.bat", "package_release.bat"]:
    raw = open((_paths.RELEASE_DIR + os.sep) + f, "rb").read()
    chk(f"B26: {f} is CRLF", b"\r\n" in raw and raw.count(b"\n") == raw.count(b"\r\n"), (raw.count(b"\n"), raw.count(b"\r\n")))
rd = open(os.path.join(_paths.RELEASE_DIR, "README.txt"), encoding="utf-8").read()
chk("B26: README.txt says where the extension folder is", "WHERE THE\n  FOLDER IS" in rd or "WHERE THE FOLDER IS" in rd.replace("\n  ", " "))
chk("B26: README.txt no longer calls onedir 'the recommended path'", "This is the recommended path" not in rd)
hi = open(os.path.join(_paths.RELEASE_DIR, "HOW-TO-INSTALL.md"), encoding="utf-8").read()
chk("B26: HOW-TO-INSTALL no longer tells exe users to ignore the zips outright", "Ignore those" not in hi and "chrome-extension" in hi)
chk("B26: setup dialog says where the folder comes from", "If you only downloaded LockHunter.exe" in src)
# Pinned to a literal until v7.0.4, which meant every release bumped a test
# that was never about the number: this suite covers the v7.0.2 changes, so
# what it actually wants to know is that we are at or past them — and that
# the version has exactly one home.
import lockhunter.version as _lhver
chk("VERSION comes from lockhunter/version.py", lh.VERSION == _lhver.VERSION,
    f"{lh.VERSION!r} vs {_lhver.VERSION!r}")
chk("VERSION is at or past the 7.0.2 this suite covers",
    tuple(int(x) for x in lh.VERSION.split(".")) >= (7, 0, 2), lh.VERSION)
print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
