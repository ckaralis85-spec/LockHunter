"""Regression tests for the deep-dive audit round (v5.1.2).

Every check here corresponds to a defect an independent audit reproduced:
results being silently discarded, listings hidden forever by a mis-advanced
"only new" baseline, real locks thrown away by the junk filter, prices read
from the neighbouring card, a currency 20x out, config and side-files
corrupted by concurrent writes, and a reset that didn't reset.

Runs the REAL functions against real data. No GUI.
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading

import _source
import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh   # noqa: E402

FAILS = []


def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond:
        FAILS.append(name)


tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp
lh.DB_PATH = os.path.join(tmp, "t.db")
lh.LOG_PATH = os.path.join(tmp, "t.log")
lh.CFG_PATH = os.path.join(tmp, "c.json")
lh.IMG_DIR = os.path.join(tmp, "img")
lh.init_db()

print("=== the junk filter keeps terse REAL listings ===")
# Most listings for a specific lock are just the lock's name. Requiring a
# lock word in the title threw away the majority of genuine hits.
REAL = [("Abloy Protec2 CY322", "Abloy Protec2 CY322"),
        ("Abloy Protec2 PL362", "Abloy Protec2 PL362 Hardened Shackle"),
        ("Medeco Biaxial", "Medeco Biaxial Original"),
        ("EVVA 3KS", "EVVA 3KS"),
        ("Chubb Manifoil Mk4", "Chubb Manifoil Mk4"),
        ("Mauer Variator A 70091", "Mauer Variator A 70091 NOS"),
        ("RUKO Garant Plus 600", "RUKO Garant Plus 600"),
        ("Sargent Signature Series 6300", "Sargent Signature Series 6300")]
lost = [f"{n}/{t}" for n, t in REAL
        if not lh._looks_like_lock_listing(n, t, "eBay")]
chk("a title that IS the lock's name counts as a lock", not lost, str(lost))

print("=== …and still rejects the things that aren't locks ===")
JUNK = [("Sol 2500", "Sol 2500 solar eclipse sunglasses"),
        ("Sol 2500", "Sol 2500 Watt power inverter"),
        ("Bond", "Bond No.9 perfume 100ml"),
        ("Abloy PL341", "Cle vierge pour Abloy PL341"),
        ("Medeco Biaxial", "Medeco Biaxial bottom pins 100pcs assortment"),
        ("Master 3KAVC", "Master 3KAVC vinyl record"),
        ("Fichet 787", "Fichet 787 keyless remote fob"),
        ("Abus 4960", "Abus 4960 bike helmet size M")]
leak = [f"{n}/{t}" for n, t in JUNK
        if lh._looks_like_lock_listing(n, t, "eBay")]
chk("non-lock products are still dropped", not leak, str(leak))

print("=== words that belong in genuine lock listings ===")
for t in ("Yale Assure Lock 2 Keyless Entry Smart Deadbolt",
          "Schlage Keyless Entry Deadbolt BE365",
          "Master Lock 3KAVC Vinyl Covered Laminated Padlock",
          "ABUS 83/45 vinyl coated brass padlock"):
    chk(f"kept: {t[:38]}", lh._has_lock_context(t))
for t in ("LAS VEGAS neon sign for man cave",
          "Las Palmas travel poster, av 1970",
          "Genuine leather key pouch for car keys",
          "Skeleton Key Necklace Pendant Jewelry",
          "Land Rover Discovery door lock actuator"):
    chk(f"dropped: {t[:38]}", not lh._has_lock_context(t))

print("=== non-Latin lock names actually filter ===")
for name in ("МЕДЕКО", "南京錠", "アブロイ 341"):
    chk(f"{name} produces match tokens", bool(lh._lock_tokens(name)),
        str(lh._lock_tokens(name)))
ru = lh._lock_tokens("МЕДЕКО")
chk("a Cyrillic name rejects unrelated titles",
    not lh._match_tokens("Levi's 501 jeans W32", ru))
chk("…and accepts its own", lh._match_tokens("Замок МЕДЕКО навесной", ru))
jp = lh._lock_tokens("南京錠")
chk("a Japanese name rejects unrelated titles",
    not lh._match_tokens("Nintendo Switch OLED console", jp))
chk("…and accepts its own", lh._match_tokens("ALPHA 南京錠 No.1000", jp))

print("=== compact brand+model spellings survive the part-number rule ===")
for name, title, want in (("Ruko", "RUKO600 cylinder lock", True),
                          ("Abus", "ABUS85/40 padlock", True),
                          ("FUG", "FUG500010 Land Rover tailgate", False),
                          ("Motul", "MTL104510 motor oil 5L", False)):
    got = lh._match_tokens(title, lh._lock_tokens(name))
    chk(f"{name} vs {title[:26]}", got == want, f"got {got}")

print("=== a size fragment is not a lock name ===")
chk("'ABUS 74/40 LOTO' is one lock",
    lh._search_terms("ABUS 74/40 LOTO") == ["ABUS 74/40 LOTO"],
    str(lh._search_terms("ABUS 74/40 LOTO")))
chk("a real multi-lock entry still splits",
    lh._search_terms("Anbo X18u / Lex X18")
    == ["Anbo X18u / Lex X18", "Anbo X18u", "Lex X18"],
    str(lh._search_terms("Anbo X18u / Lex X18")))

print("=== a title with a colon is not a JSON payload ===")
chk("quoted words survive",
    lh._sanitize_title('Vintage "Yale" : "Rare" brass padlock')
    == 'Vintage "Yale" : "Rare" brass padlock')
chk("a real payload is still unwrapped",
    lh._sanitize_title('{"creditText":"x","title":"ABUS 65/40"}') == "ABUS 65/40")

print("=== prices come from the listing's OWN card ===")
before = ('<div><img src=a><span>450 €</span>'
          '<a href="/kohde/111">Abloy Protec PL330</a></div>'
          '<div><img src=b><span>25 €</span>'
          '<a href="/kohde/222">Abloy Protec avain</a></div>')
rows = lh._anchor_scan(before, r'href="(/kohde/(\d+))"[^>]*>(.*?)</a>', "https://x")
chk("price above the title is read correctly",
    [r[1] for r in rows] == ["450 €", "25 €"], str(rows))
after = ('<div><a href="/kohde/1">ABUS 83/45</a><span>99 €</span></div>'
         '<div><a href="/kohde/2">ABUS 65/40</a><span>45 €</span></div>')
rows = lh._anchor_scan(after, r'href="(/kohde/(\d+))"[^>]*>(.*?)</a>', "https://x")
chk("price below the title still works",
    [r[1] for r in rows] == ["99 €", "45 €"], str(rows))

print("=== ¥ is not assumed to be yen ===")
chk("Taobao ¥ resolves to CNY",
    lh._resolve_currency("¥1200.00", "", "Taobao (CN)") == "CNY")
chk("the fullwidth ￥ too",
    lh._resolve_currency("￥1200.00", "", "Taobao (CN)") == "CNY")
chk("a Japanese site still means JPY",
    lh._resolve_currency("¥3,000", "", "Mercari JP") == "JPY")

print("=== one canonical URL per listing ===")
chk("eBay API host and scrape host agree",
    lh._canon_listing_url("https://www.ebay.de/itm/335284991123?hash=a")
    == lh._canon_listing_url("https://www.ebay.com/itm/335284991123"))
chk("tracking parameters are dropped",
    lh._canon_listing_url(
        "https://www.finn.no/ad.html?finnkode=345&utm_source=s&sort=1")
    == "https://www.finn.no/ad.html?finnkode=345")
chk("a real id parameter is kept",
    lh._canon_listing_url("https://item.taobao.com/item.htm?id=778899&spm=a")
    == "https://item.taobao.com/item.htm?id=778899")

print("=== settings survive concurrent writes ===")
lh.save_cfg({"api_key": "sk-secret", "profile_url": "https://lpu/x"})
errs = []
def _hammer(n):
    for i in range(60):
        try:
            lh.save_cfg({"api_key": "sk-secret", "profile_url": "https://lpu/x",
                         "n": n, "i": i})
        except Exception as e:      # noqa: BLE001
            errs.append(repr(e))
ts = [threading.Thread(target=_hammer, args=(k,)) for k in range(8)]
[t.start() for t in ts]
[t.join() for t in ts]
chk("no exception escapes save_cfg", not errs, str(errs[:2]))
try:
    with open(lh.CFG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    ok = cfg.get("api_key") == "sk-secret"
except Exception as e:              # noqa: BLE001
    ok = False
    cfg = repr(e)
chk("config.json is still valid JSON with the key intact", ok, str(cfg)[:80])
leftovers = [f for f in os.listdir(tmp) if f.endswith(".tmp")]
chk("no temp files left behind", not leftovers, str(leftovers))

print("=== a corrupt config is preserved, not overwritten ===")
with open(lh.CFG_PATH, "w", encoding="utf-8") as f:
    f.write('{"api_key": "sk-USER-SECRET", "profile_u')
chk("load_cfg falls back to defaults", lh.load_cfg() == {})
chk("…and keeps a copy of the damaged file",
    os.path.exists(lh.CFG_PATH + ".corrupt"))
with open(lh.CFG_PATH + ".corrupt", encoding="utf-8") as f:
    chk("…with the user's key still recoverable from it",
        "sk-USER-SECRET" in f.read())

print("=== side-files are written atomically ===")
p = os.path.join(tmp, "side.json")
chk("write succeeds", lh._write_json_atomic(p, {"a": [1, 2, 3]}))
with open(p, encoding="utf-8") as f:
    chk("…and reads back", json.load(f) == {"a": [1, 2, 3]})
chk("no temp left", not [f for f in os.listdir(tmp) if f.endswith(".tmp")])

print("=== the price-history index exists ===")
c = lh.db()
idx = {r[0] for r in c.execute(
    "SELECT name FROM sqlite_master WHERE type='index'")}
c.close()
for want in ("ix_hist_lock", "ix_listings_lock", "ix_coll_status"):
    chk(f"index {want}", want in idx, str(sorted(i for i in idx if not i.startswith("sqlite_"))))

print("=== the legacy locks migration keeps every column ===")
old_db = os.path.join(tmp, "legacy.db")
c = sqlite3.connect(old_db)
c.execute("CREATE TABLE locks(id TEXT PRIMARY KEY, name TEXT UNIQUE,"
          " belt TEXT, image_url TEXT, page_url TEXT, source TEXT,"
          " belt_full TEXT, owner_count INTEGER)")
for i in range(50):
    c.execute("INSERT INTO locks VALUES(?,?,?,?,?,?,?,?)",
              (f"L{i}", f"Lock {i}", "Black", None, None, "lpu", "Black 3", 7))
c.commit()
c.close()
_real = lh.DB_PATH
lh.DB_PATH = old_db
lh.init_db()
c = lh.db()
kept = c.execute("SELECT COUNT(*) FROM locks WHERE belt_full='Black 3'"
                 " AND owner_count=7").fetchone()[0]
ddl = c.execute("SELECT sql FROM sqlite_master WHERE name='locks'").fetchone()[0]
c.close()
lh.DB_PATH = _real
chk("Black sub-tiers and rarity survive the rebuild", kept == 50, str(kept))
chk("…and the UNIQUE constraint is gone", "UNIQUE" not in ddl.upper(), ddl[:90])

print("=== PyInstaller one-file temp folder is releasable ===")
# "Failed to remove temporary directory: ...\\Temp\\_MEIxxxxxx" on exit means
# something still had that folder open. The two things that did: the app's own
# working directory, and every browser it launched inheriting it.
fake_temp = os.path.join(tmp, "Temp")
mei = os.path.join(fake_temp, "_MEI287682")
os.makedirs(mei, exist_ok=True)
_cwd = os.getcwd()
try:
    sys._MEIPASS = mei
    os.chdir(mei)
    lh._leave_bundle_dir()
    chk("the app steps out of the unpack folder",
        os.path.abspath(os.getcwd()) != os.path.abspath(mei), os.getcwd())
    # running from source must be left alone
    del sys._MEIPASS
    os.chdir(tmp)
    lh._leave_bundle_dir()
    chk("…and does nothing when not frozen",
        os.path.abspath(os.getcwd()) == os.path.abspath(tmp))
    # stale folders from earlier runs are swept, the live one is not
    sys._MEIPASS = mei
    old_mei = os.path.join(fake_temp, "_MEI111111")
    os.makedirs(old_mei, exist_ok=True)
    open(os.path.join(old_mei, "python3.dll"), "w", encoding="utf-8").write("x")
    os.utime(old_mei, (0, 0))
    fresh = os.path.join(fake_temp, "_MEI999999")
    os.makedirs(fresh, exist_ok=True)
    n = lh._sweep_stale_bundle_dirs()
    chk("a stale unpack folder is cleaned up",
        n == 1 and not os.path.exists(old_mei), f"removed {n}")
    chk("…this run's own folder is never touched", os.path.isdir(mei))
    chk("…and a folder that may belong to a running copy is left alone",
        os.path.isdir(fresh))
finally:
    os.chdir(_cwd)
    if hasattr(sys, "_MEIPASS"):
        del sys._MEIPASS

print("=== links open without handing over the working directory ===")
import inspect  # noqa: E402
# across the WHOLE app, not just lock_hunter.py — open_url moved into
# lockhunter/runtime.py (see tests/_source.py)
# Counting occurrences across the concatenated sources was satisfied by the
# WRONG file: deleting the call from open_url and adding a raw one elsewhere
# kept the count at 1 and the check green. Locate them per file instead, and
# require the single one to be inside open_url.
# Exempt open_url by LOCATION. Exempting it by line TEXT still let a raw
# `webbrowser.open(url)` at the same indentation, in any other file, pass.
_open_url_src = inspect.getsource(lh.open_url)
_own_file = os.path.abspath(inspect.getsourcefile(lh.open_url))
_own_lines, _own_start = inspect.getsourcelines(lh.open_url)
_own_range = range(_own_start, _own_start + len(_own_lines))
_raw = []
for _q in _source.sources():
    _txt = open(_q, encoding="utf-8").read()
    for _i, _line in enumerate(_txt.split("\n"), 1):
        if "webbrowser.open(" not in _line:
            continue
        if os.path.abspath(_q) == _own_file and _i in _own_range:
            continue
        _raw.append("%s:%d" % (os.path.basename(_q), _i))
chk("open_url is the only place that opens a browser", not _raw, str(_raw[:4]))
chk("…and open_url really does open one",
    "webbrowser.open(" in _open_url_src)
chk("open_url steps out of the bundle first",
    "_leave_bundle_dir()" in _open_url_src)

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
