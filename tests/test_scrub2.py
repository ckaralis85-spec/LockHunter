import _paths
import _source
import re, os, sys, json, time, datetime, sqlite3, urllib.parse, tempfile, shutil
import html as _htmlmod

SRC = open(_paths.LOCK_HUNTER, encoding="utf-8").read()
LINES = SRC.split("\n")

def grab_block(name):
    """The source of one top-level def/class/const, from whichever
    application file holds it. Delegated to tests/_source.py so a name
    can move between refactor phases without this suite being
    rewritten first."""
    return _source.grab(name)

NAMES = [
    # image helpers
    "_ATTR_VAL", "_attr_val", "_clean_img_url", "_first_image_url",
    "_img_near_link",
    # parser web
    "_jsonld_products", "_offer_price", "_offer_image",
    "_enrich_prices_from_html", "_mp_price_near", "_anchor_scan",
    "_ld_or_anchor", "_parse_tradera",
    # misc
    "_unescape_entities", "_sanitize_title", "_canon_listing_url",
    "_strip_css_junk",
    "_mp_price_scan",
    "_MP_CUR_PRE",
    "_MP_AMT",
    "_MP_CUR_SUF",
    "_IMG_JUNK",
    "_parse_leboncoin",
    "_find_listing_link_pos",
    # v6.6.0/v6.7.0 site parsers (all shipped app parsers, reused by scrub)
    "_parse_recommerce", "_parse_finn", "_parse_tori",
    "_script_json_blobs",          # v7.0.2 helper for the Marktplaats JSON path
    "_parse_kleinanzeigen", "_parse_marktplaats", "_parse_skelbiu",
    # price/fx
    "_CUR_CODES", "_CUR_SYMBOLS", "_parse_price",
    "_rates_cache", "_usd_rates", "_usd_estimate",
    # scrub core + engine (now extracted straight from the SHIPPED file)
    "_SCRUB_QUERIES", "_SCRUB_PAGE_CAP", "_SCRUB_EXPIRE_DAYS",
    "_SCRUB_THUMB_CAP", "_SCRUB_STOP_STATUSES", "_SCRUB_SITES",
    "_parse_huuto_api", "_scrub_parse",
    "_scrub_img_for_link", "_scrub_price_for_link", "_scrub_rows",
    "_scrub_origin",
    "_SCRUB_PAD_RE", "_SCRUB_JUNK_RE", "_SCRUB_LOCKISH_RE",
    "_SCRUB_JEWELRY_RE", "_SCRUB_LOCKANY_RE", "_SCRUB_WITH_RE",
    "_SCRUB_QTY_RE", "_scrub_is_accompaniment",
    "_scrub_classify", "_scrub_tier",
    # v8.0.4c: the Facebook side of the engine. run_photo_scrub now reaches
    # for the capability probe, the verified-variant list and the browser
    # transport, so this extractor has to carry them or the exec'd copy of
    # the engine is missing names the shipped one has.
    "_FB_SCRUB_PACE", "_FB_SCRUB_PAGE_CAP", "_FB_SCRUB_MAX_REQUESTS",
    "_FB_MARKET_LANG", "_FB_CAPS_TTL_DAYS", "_FB_PROBE_URL",
    "_FB_CAP_CANDIDATES", "_FB_MAX_VARIANTS", "_FB_PAGE_PARAM_CANDIDATES",
    "_FB_SCRUB_QUERY", "_fb_scrub_sites",
    # v8.0.4: Vinted as a Facebook-style multi-domain GROUP. Its bare
    # `_SCRUB_SITES += _vinted_scrub_sites()` rides at the end of the
    # generator's block (same as Facebook's), so extracting the generator
    # appends the markets — hence it must come AFTER _SCRUB_SITES,
    # _FB_SCRUB_PAGE_CAP and the two _VINTED_* constants in this list.
    "_VINTED_MARKETS", "_VINTED_SORT_NEWEST", "_vinted_scrub_sites",
    "_fb_probe_capabilities", "_fb_caps_stale", "_fb_working_variants",
    "_FB_SPREAD_SLICES", "_FB_SPREAD_WINDOW",
    "fb_slice_times", "fb_slice_plan", "fb_slice_due", "fb_slice_sites",
    "_scrub_conn", "_scrub_thumb_name", "_looks_like_image",
    "_scrub_save_thumb", "_scrub_prune", "_scrub_purge_all",
    "_scrub_should_purge", "run_photo_scrub", "write_scrub_gallery",
    "_valid_scrub_time", "scrub_due",
]

import threading
ns = {"re": re, "os": os, "json": json, "time": time, "threading": threading,
      "log": lambda m: m,            # v7.0.2: parser errors are logged, not raised
      "datetime": datetime, "sqlite3": sqlite3, "urllib": urllib,
      "html": _htmlmod, "tempfile": tempfile,
      "requests": None, "_MP_UA": {"User-Agent": "test"},
      "_lbc_fetch": lambda u, cb: (404, ""),
      # v8.0.4c: the Facebook pieces the engine imports from probes. Stubbed,
      # not extracted — this suite tests the scrub ENGINE, and the Facebook
      # adapter has its own suite (test_fb_scrub.py) that drives the real one.
      "_FB_MARKETS": [("USA", "nyc"), ("UK", "london"), ("Germany", "berlin"),
                      ("France", "paris"), ("Netherlands", "amsterdam"),
                      ("Italy", "milan"), ("Poland", "warsaw"),
                      ("Sweden", "stockholm"), ("Denmark", "copenhagen"),
                      ("Finland", "helsinki"), ("Switzerland", "zurich"),
                      ("Bulgaria", "sofia")],
      "_fb_extract_rows": lambda h: [],
      "_fb_session": lambda: (None, False),
      "_scrape_get": lambda u, cb, label="", headers=None: (404, ""),
      "APP_DIR": _paths.scratch("scrubtest2_app"), "DB_PATH": _paths.scratch("scrubtest2_app", "db.sqlite")}
# The scrub code reads its locations as paths.APP_DIR / paths.DB_PATH now
# (Phase 6 moved it into the package, where a from-import would freeze the
# value and break every suite's redirect). The bare APP_DIR/DB_PATH above
# stopped being read at that point, so the default-path branches would raise
# NameError instead of using the scratch dir. Give the namespace the module
# the code actually asks for.
import types as _types
ns["paths"] = _types.SimpleNamespace(
    APP_DIR=ns["APP_DIR"], DB_PATH=ns["DB_PATH"],
    IMG_DIR=_paths.scratch("scrubtest2_app", "img"),
    ensure_dirs=lambda: os.makedirs(ns["APP_DIR"], exist_ok=True))
os.makedirs(_paths.scratch("scrubtest2_app"), exist_ok=True)
code = "\n\n".join(grab_block(n) for n in NAMES)
exec(compile(code, "extracted", "exec"), ns)

P = F = 0
def chk(name, cond, extra=""):
    global P, F
    if cond: P += 1; print(f"  [ok] {name}")
    else: F += 1; print(f"  [FAIL] {name}  {extra}")

# ---------------- fixtures ----------------
def tradera_page(items):
    ld = {"@context": "https://schema.org", "@type": "ItemList",
          "itemListElement": [
              {"@type": "ListItem", "position": i + 1, "item": {
                  "@type": "Product", "name": t,
                  "url": f"https://www.tradera.com/item/342/{iid}/slug",
                  "offers": {"@type": "Offer", "price": str(p),
                             "priceCurrency": "SEK"}}}
              for i, (iid, t, p, _g) in enumerate(items)]}
    cards = "".join(
        f'<div class="card"><a href="/item/342/{iid}/slug">'
        f'<img src="{img}"><span>{t}</span></a>'
        f'<span class="price">{p} kr</span></div>'
        for iid, t, p, img in items)
    return (f'<html><head><script type="application/ld+json">'
            f'{json.dumps(ld)}</script></head><body>{cards}</body></html>')

def vinted_page(items):
    cards = "".join(
        f'<div class="feed-item"><a href="/items/{iid}-slug" '
        f'title="{t}"><img src="{img}"><span>{t}</span></a>'
        f'<span class="price">{p}</span></div>'
        for iid, t, p, img in items)
    return f"<html><body>{cards}</body></html>"

T_P1 = tradera_page([(612001, "Gammalt hänglås med nyckel", 129,
                      "https://img.tradera.net/a1.jpg"),
                     (612002, "Hänglås mässing antik", 250,
                      "https://img.tradera.net/a2.jpg")])
T_P2_spage = tradera_page([(612003, "Lås järn 1800-tal", 75,
                            "https://img.tradera.net/a3.jpg")])
T_P3_spage = T_P2_spage

V_P1 = vinted_page([(7100001, "Hänglås med 2 nycklar!", "15,00 kr",
                     "https://images1.vinted.net/v1.jpg"),
                    (7100002, "Rosa hänglås", "50,00 kr / 60,00 kr inkl.",
                     "https://images1.vinted.net/v2.jpg")])

try:
    from PIL import Image as _PI
    import io as _io
    _b = _io.BytesIO(); _PI.new("RGB", (64, 48), (200, 60, 30)).save(_b, "JPEG")
    JPEG = _b.getvalue()
    HAVE_PIL = True
except Exception:
    JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9") * 20
    HAVE_PIL = False

_h = ('<div class="card"><a href="/item/342/999001/slug">'
      '<img src="https://img.tradera.net/p1.jpg"><span>x</span></a></div>')
try:
    _r = ns["_first_image_url"](_h)
except NameError as e:
    print("MISSING-DEP:", e); sys.exit(3)
chk("probe: _first_image_url finds card img", _r == "https://img.tradera.net/p1.jpg", repr(_r))

# ---------------- unit: parsers + normalize (legacy regression) -------------
print("== parser normalization (real app parsers) ==")
rows = ns["_scrub_rows"]("tradera", T_P1)
by_id = {r["url"].split("/")[5]: r for r in rows}
chk("tradera rows parsed", len(rows) == 2 and {"612001", "612002"} == set(by_id), rows)
chk("tradera titles", by_id["612001"]["title"].startswith("Gammalt"), by_id.get("612001"))
chk("tradera image attached via _img_near_link (script-stripped)",
    by_id["612001"]["img"] == "https://img.tradera.net/a1.jpg"
    and by_id["612002"]["img"] == "https://img.tradera.net/a2.jpg",
    {k: v["img"] for k, v in by_id.items()})
vrows = ns["_scrub_rows"]("vinted_se", V_P1)
vby = {r["url"].split("/items/")[1].split("-")[0]: r for r in vrows}
chk("vinted rows parsed", len(vrows) == 2 and {"7100001", "7100002"} == set(vby), vrows)
chk("vinted url absolute", vby["7100001"]["url"].startswith("https://www.vinted.se/items/7100001"))
chk("vinted image attached", vby["7100001"]["img"] == "https://images1.vinted.net/v1.jpg",
    {k: v["img"] for k, v in vby.items()})
chk("vinted price captured", "15,00" in vby["7100001"]["price"], vby["7100001"]["price"])
# v8.0.4: one parser, five country domains. A relative /items/<id> link must
# resolve to whichever domain served the page — the `base` origin the engine
# threads in — not to a hard-coded .se. Default (no base) stays .se so nothing
# older changes.
vfr = ns["_scrub_rows"]("vinted_se", V_P1, base="https://www.vinted.fr")
vfrby = {r["url"].split("/items/")[1].split("-")[0]: r for r in vfr}
chk("vinted relative link resolves to the serving domain",
    vfrby["7100001"]["url"].startswith("https://www.vinted.fr/items/7100001"),
    vfrby["7100001"]["url"])
chk("vinted origin helper: scheme+host from a base url",
    ns["_scrub_origin"]("https://www.vinted.de/catalog?search_text={q}")
    == "https://www.vinted.de"
    and ns["_scrub_origin"]("not a url") is None)

print("== price -> USD (real _parse_price/_usd_estimate) ==")
FX = {"SEK": 10.0, "EUR": 0.9, "NOK": 10.0, "DKK": 6.5}
chk("'15,00 kr' @SEK -> $1.50", abs(ns["_usd_estimate"]("15,00 kr", "SEK", FX) - 1.5) < 1e-9)
chk("double price takes item price", abs(ns["_usd_estimate"]("50,00 kr / 60,00 kr inkl.", "SEK", FX) - 5.0) < 1e-9)
chk("'1 234 kr' thousands", abs(ns["_usd_estimate"]("1 234 kr", "SEK", FX) - 123.4) < 1e-9)
chk("'75 kr' @NOK -> $7.50", abs(ns["_usd_estimate"]("75 kr", "NOK", FX) - 7.5) < 1e-9)
chk("'250 kr.' @DKK -> $38.46", abs(ns["_usd_estimate"]("250 kr.", "DKK", FX) - 250/6.5) < 1e-6)
chk("'12€' -> $13.33", abs(ns["_usd_estimate"]("12€", "EUR", FX) - 12/0.9) < 1e-6)
chk("'€ 1,00' comma-decimal -> $1.11", abs(ns["_usd_estimate"]("€ 1,00", "EUR", FX) - 1/0.9) < 1e-6)

# ---------------- engine (legacy regression, fully injected) ----------------
print("== engine: pagination self-validation, dedupe, thumbs, block-stop ==")
tmp = tempfile.mkdtemp(prefix="scrub2_")
dbp = os.path.join(tmp, "t.sqlite"); tdir = os.path.join(tmp, "thumbs")
slept = []

def make_fetch(block_vinted_p2=False):
    def fetch(url, cb, label):
        if "tradera.com" in url:
            if "paging=3" in url: return 200, T_P3_spage
            if "paging=2" in url: return 200, T_P2_spage
            if "paging=" in url:  return 200, T_P1
            return 200, T_P1
        if "vinted.se" in url:
            if "page=2" in url:
                return (403, "") if block_vinted_p2 else (200, vinted_page([]))
            return 200, V_P1
        return 404, ""
    return fetch

imgs_fetched = []
def img_get(u):
    imgs_fetched.append(u); return JPEG

# Vinted is a GROUP now (one row per country domain); the fixtures drive the
# .se market, whose base carries "vinted.se" the fake fetch keys on.
TV = [s for s in ns["_SCRUB_SITES"] if s["site"] in ("Tradera", "Vinted (.se)")]
summary = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=4,
    fetch=make_fetch(), sleep=lambda s: slept.append(s),
    rates=FX, db_path=dbp, thumbs_dir=tdir, img_get=img_get,
    now="2026-08-12T23:30:00", queries=["hänglås"], sites=TV)
conn = sqlite3.connect(dbp)
n_rows = conn.execute("SELECT COUNT(*) FROM scrub_listings").fetchone()[0]
chk("summary new == 5 (2+1 tradera pages, 2 vinted)", summary["new"] == 5, summary)
chk("db rows == 5", n_rows == 5, n_rows)
chk("pagination locked (page-3==page-2 stop, no runaway)",
    summary["pages"] <= 12, summary["pages"])
usd = dict(conn.execute("SELECT title, usd FROM scrub_listings").fetchall())
chk("usd stored ($1.50 for 15,00 kr)",
    any(abs((v or 0) - 1.5) < 1e-9 for v in usd.values()), usd)
th = conn.execute("SELECT COUNT(*) FROM scrub_listings WHERE img_file != ''").fetchone()[0]
chk("thumbnails downloaded for all new rows", th == 5 and len(os.listdir(tdir)) == 5,
    (th, os.listdir(tdir)))
chk("pacing sleeps happened", len(slept) >= 2 and all(6.0 <= s <= 12.0 for s in slept), slept[:3])
# v8.0.4b: "asked" joined each site's entry — how many fetches that site
# actually took, so a market that was ASKED and found nothing can be told
# apart from one that was never asked at all. Compare the fields under test
# rather than the whole dict, so the next field added does not fail this.
def _site_counts(d):
    return {k: d[k] for k in ("new", "priced") if k in d}

chk("summary sites carry priced counts",
    _site_counts(summary["sites"]["Tradera"]) == {"new": 3, "priced": 3}
    and _site_counts(summary["sites"]["Vinted (.se)"]) == {"new": 2, "priced": 2},
    summary["sites"])
chk("...and how many times each site was asked",
    summary["sites"]["Tradera"].get("asked", 0) >= 1, summary["sites"])

s2 = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=4, fetch=make_fetch(),
    sleep=lambda s: None, rates=FX, db_path=dbp, thumbs_dir=tdir,
    img_get=img_get, now="2026-08-13T23:30:00", queries=["hänglås"], sites=TV)
chk("re-run: 0 new, all seen updated", s2["new"] == 0 and s2["seen"] == 5, s2)
ls = conn.execute("SELECT DISTINCT last_seen FROM scrub_listings").fetchall()
chk("last_seen advanced to run 2", ls == [("2026-08-13T23:30:00",)], ls)

s3 = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=4,
    fetch=make_fetch(block_vinted_p2=True), sleep=lambda s: None, rates=FX,
    db_path=dbp, thumbs_dir=tdir, img_get=img_get,
    now="2026-08-14T01:00:00", queries=["hänglås"], sites=TV)
chk("403 marks Vinted blocked, run continues",
    "Vinted (.se)" in s3["blocked"], s3)

SYN_P1 = vinted_page([(8200001, "Syn lås ett", "10,00 kr", "https://images1.vinted.net/s1.jpg")])
SYN_P2 = vinted_page([(8200002, "Syn lås tva", "20,00 kr", "https://images1.vinted.net/s2.jpg")])
def syn_fetch(url, cb, label):
    if "bad=" in url:  return 200, SYN_P1
    if "good=2" in url: return 200, SYN_P2
    if "good=" in url:  return 200, SYN_P2
    return 200, SYN_P1
sdb = os.path.join(tmp, "syn.sqlite")
ssum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=4, fetch=syn_fetch,
    sleep=lambda s: None, rates=FX, db_path=sdb,
    thumbs_dir=os.path.join(tmp, "synth"), img_get=img_get,
    now="2026-08-14T03:00:00", queries=["q"],
    sites=[{"site": "Syn", "base": "https://syn.test/s?q={q}",
            "page_params": ["&bad={p}", "&good={p}"], "parser": "vinted_se",
            "currency": "SEK", "pace": (0.0, 0.0)}])
sc = sqlite3.connect(sdb)
stitles = {r[0] for r in sc.execute("SELECT title FROM scrub_listings")}
sc.close()
chk("ignored param rejected, working param accepted",
    ssum["new"] == 2 and any("tva" in t for t in stitles), (ssum, stitles))

# ---------------- newest-first sort injection + fail-safe (v8.0.4) ----------
print("== newest-first sort (v8.0.4) ==")
sort_urls = []
def sort_fetch(url, cb, label):
    sort_urls.append(url)
    if "page=2" in url:
        return 200, vinted_page([(8300002, "Sorterat lås tva", "20,00 kr",
                                  "https://images1.vinted.net/o2.jpg")])
    return 200, vinted_page([(8300001, "Sorterat lås ett", "10,00 kr",
                             "https://images1.vinted.net/o1.jpg")])
sort_site = {"site": "SortTest", "base": "https://sorttest.test/c?q={q}",
             "page_params": ["&page={p}"], "parser": "vinted_se",
             "currency": "SEK", "sort": "&order=newest_first",
             "pace": (0.0, 0.0)}
ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=3, fetch=sort_fetch,
    sleep=lambda s: None, rates=FX, db_path=os.path.join(tmp, "sort.sqlite"),
    thumbs_dir=os.path.join(tmp, "sort_thumbs"), img_get=img_get,
    now="2026-08-14T06:00:00", queries=["q"], sites=[sort_site])
chk("sort appended to the page-1 url",
    any(u.endswith("&order=newest_first") and "page=" not in u
        for u in sort_urls), sort_urls)
chk("...and carried onto the paged urls",
    any("page=2" in u and "order=newest_first" in u for u in sort_urls),
    sort_urls)

# Fail-safe: a site that refuses the SORTED url but answers the same url
# unsorted is not blocked — the sort is dropped for the night and the walk
# carries on in the site's default order.
fs_urls = []
def failsafe_fetch(url, cb, label):
    fs_urls.append(url)
    if "order=newest_first" in url:
        return 429, ""                       # the sorted url is refused
    if "page=2" in url:
        return 200, vinted_page([])          # unsorted page 2 empty: walk ends
    return 200, vinted_page([(8400001, "Osorterat lås", "10,00 kr",
                             "https://images1.vinted.net/f1.jpg")])
fs_site = {"site": "FailSafe", "base": "https://failsafe.test/c?q={q}",
           "page_params": ["&page={p}"], "parser": "vinted_se",
           "currency": "SEK", "sort": "&order=newest_first",
           "group": "failsafe", "pace": (0.0, 0.0)}
fssum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=3, fetch=failsafe_fetch,
    sleep=lambda s: None, rates=FX, db_path=os.path.join(tmp, "failsafe.sqlite"),
    thumbs_dir=os.path.join(tmp, "fs_thumbs"), img_get=img_get,
    now="2026-08-14T07:00:00", queries=["q"], sites=[fs_site])
chk("fail-safe: a refused sort does not block the site",
    "FailSafe" not in fssum["blocked"] and fssum["new"] == 1, fssum)
chk("fail-safe: the same url was retried unsorted",
    any("order=newest_first" in u for u in fs_urls)
    and any("order=newest_first" not in u and "q=q" in u for u in fs_urls),
    fs_urls)

conn.execute("UPDATE scrub_listings SET last_seen='2026-07-01T00:00:00' WHERE title LIKE 'Rosa%'")
conn.commit(); conn.close()
c2 = ns["_scrub_conn"](dbp)
ns["_scrub_prune"](c2, tdir, "2026-08-14T02:00:00")
left = c2.execute("SELECT COUNT(*) FROM scrub_listings").fetchone()[0]
chk("prune removed 21-day-old row", left == 4, left)
c2.close()

# ---------------- gallery (legacy) ----------------
print("== gallery ==")
gpath = ns["write_scrub_gallery"](db_path=dbp, out_path=os.path.join(tmp, "g.html"),
                                  now="2026-08-14T02:10:00")
g = open(gpath, encoding="utf-8").read()
chk("gallery written", os.path.exists(gpath) and len(g) > 2000)
chk("cards link to listings", 'href="https://www.tradera.com/item/342/612001' in g)
chk("USD under thumb", "$1.50" in g or "$12.34" in g or "$7.50" in g, "")
chk("relative thumb paths", 'src="scrub_thumbs/' in g)
chk("new-24h section logic", "Everything else" in g)
chk("hide JS present", "lh_scrub_hidden" in g)
c3 = ns["_scrub_conn"](dbp)
c3.execute("INSERT OR REPLACE INTO scrub_listings (url, link, site, title,"
           " price, usd, img_url, img_file, query, first_seen,"
           " last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           ("https://x/evil", "https://x/evil", "Tradera",
            '<script>alert(1)</script> hänglås "onmouseover="x', "1 kr", 0.1, "", "",
            "hänglås", "2026-08-14T02:00:00", "2026-08-14T02:00:00"))
c3.commit(); c3.close()
g2 = open(ns["write_scrub_gallery"](db_path=dbp, out_path=os.path.join(tmp, "g2.html"),
                                    now="2026-08-14T02:20:00"), encoding="utf-8").read()
chk("hostile title escaped", "<script>alert(1)</script>" not in g2
    and "&lt;script&gt;" in g2)

# ---------------- nightly due-check (legacy) ----------------
print("== scrub_due ==")
DT = datetime.datetime
base_cfg = {"scrub_nightly": True, "scrub_time": "02:30", "scrub_last_date": ""}
chk("fires at the minute", ns["scrub_due"](DT(2026, 8, 14, 2, 30, 45), dict(base_cfg)))
chk("fires within the 10-min window (stall recovery)", ns["scrub_due"](DT(2026, 8, 14, 2, 37), dict(base_cfg)))
chk("not before the scheduled minute", not ns["scrub_due"](DT(2026, 8, 14, 2, 29), dict(base_cfg)))
chk("not after the window", not ns["scrub_due"](DT(2026, 8, 14, 2, 41), dict(base_cfg)))
chk("not when disabled", not ns["scrub_due"](DT(2026, 8, 14, 2, 30), dict(base_cfg, scrub_nightly=False)))
chk("not twice same day", not ns["scrub_due"](DT(2026, 8, 14, 2, 30), dict(base_cfg, scrub_last_date="2026-08-14")))
chk("fires next day", ns["scrub_due"](DT(2026, 8, 15, 2, 30), dict(base_cfg, scrub_last_date="2026-08-14")))
chk("invalid time rejected", not ns["scrub_due"](DT(2026, 8, 14, 2, 30), dict(base_cfg, scrub_time="25:99")))
chk("_valid_scrub_time", ns["_valid_scrub_time"]("23:59") and ns["_valid_scrub_time"]("2:05")
    and not ns["_valid_scrub_time"]("24:00") and not ns["_valid_scrub_time"]("0230"))

print("== leboncoin (real parser) + EUR ==")
def lbc_page(items):
    cards = "".join(
        f'<div class="ad"><a href="https://www.leboncoin.fr/ad/{iid}" '
        f'title="{t}"><img src="{img}"><span>{t}</span></a>'
        f'<span class="price">{p}</span></div>'
        for iid, t, p, img in items)
    return f"<html><body>{cards}</body></html>"
L_P1 = lbc_page([(9000001, "Cadenas ancien laiton", "12 €",
                  "https://img.leboncoin.fr/l1.jpg"),
                 (9000002, "Vieux cadenas avec clef", "25 €",
                  "https://img.leboncoin.fr/l2.jpg")])
def lbc_fetch(url, cb, label):
    if "leboncoin" in url:
        if "page=" in url: return 200, lbc_page([])
        return 200, L_P1
    return 404, ""
ldb = os.path.join(tmp, "lbc.sqlite")
lsum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=3, fetch=lbc_fetch,
    sleep=lambda s: None, rates={"EUR": 0.9, "SEK": 10.0}, db_path=ldb,
    thumbs_dir=os.path.join(tmp, "lbc_thumbs"), img_get=img_get,
    now="2026-08-14T04:00:00",
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Leboncoin"])
lc = sqlite3.connect(ldb)
lrows = lc.execute("SELECT title, price, usd, site, query FROM scrub_listings").fetchall()
lc.close()
chk("leboncoin: rows collected via real parser (both FR queries, deduped)",
    lsum["new"] == 2 and len(lrows) == 2, (lsum, lrows))
chk("leboncoin: EUR -> USD (12 eur @0.9 = $13.33)",
    any(abs((r[2] or 0) - 12/0.9) < 0.01 for r in lrows), lrows)
chk("leboncoin: queries were French", all(r[4] in ("cadenas", "serrure") for r in lrows), lrows)

print("== roster (v6.7.0) ==")
# v8.0.4 turned two roster rows into multi-row GROUPS appended after the plain
# sites: twelve Facebook markets and five Vinted country domains. The PLAIN
# roster (no group) is what this suite's fixtures walk, and its order is what
# this pins; the grouped markets have their own suites.
_plain = [s["site"] for s in ns["_SCRUB_SITES"] if not s.get("group")]
chk("the plain roster is configured, in order",
    _plain ==
    ["Tradera", "Leboncoin", "Finn.no", "DBA.dk", "Tori.fi",
     "Huuto.net", "Osta.ee", "Kleinanzeigen", "Marktplaats",
     "Blocket", "Skelbiu"], _plain)
chk("...and the grouped markets come after them, never interleaved",
    [i for i, s in enumerate(ns["_SCRUB_SITES"]) if s.get("group")]
    == list(range(11, len(ns["_SCRUB_SITES"]))),
    [(i, s["site"]) for i, s in enumerate(ns["_SCRUB_SITES"])])
_by_site = {s["site"]: s for s in ns["_SCRUB_SITES"]}
chk("local-language queries per site",
    _by_site["Finn.no"]["queries"] == ["hengelås", "lås"]
    and _by_site["DBA.dk"]["queries"] == ["hængelås", "lås"]
    and _by_site["Tori.fi"]["queries"] == ["riippulukko", "lukko"]
    and _by_site["Osta.ee"]["queries"] == ["tabalukk", "lukk"]
    and _by_site["Kleinanzeigen"]["queries"] == ["vorhaengeschloss"]
    and _by_site["Marktplaats"]["queries"] == ["hangslot"]
    and _by_site["Blocket"]["queries"] == ["hänglås", "lås"]
    and _by_site["Skelbiu"]["queries"] == ["spyna"])
chk("currencies per site",
    [_by_site[s]["currency"] for s in
     ("Finn.no", "DBA.dk", "Tori.fi", "Huuto.net", "Osta.ee",
      "Kleinanzeigen", "Marktplaats", "Blocket", "Skelbiu")] ==
    ["NOK", "DKK", "EUR", "EUR", "EUR", "EUR", "EUR", "SEK", "EUR"])
chk("...and every Facebook market carries one of its own",
    all(s.get("currency") for s in ns["_SCRUB_SITES"]
        if s.get("group") == "facebook")
    and len({s["currency"] for s in ns["_SCRUB_SITES"]
             if s.get("group") == "facebook"}) > 1,
    sorted({s["currency"] for s in ns["_SCRUB_SITES"]
            if s.get("group") == "facebook"}))
# v8.0.4: the Vinted GROUP — five country domains, one shared group (so one
# pace clock and one block verdict), a per-market currency and padlock word,
# page cap 5 like Facebook, and the verified newest-first sort on every row.
_vin = [s for s in ns["_SCRUB_SITES"] if s.get("group") == "vinted"]
chk("Vinted is five country-domain markets, in order",
    [s["site"] for s in _vin] ==
    ["Vinted (.com)", "Vinted (.co.uk)", "Vinted (.fr)",
     "Vinted (.de)", "Vinted (.se)"], [s["site"] for s in _vin])
chk("...all page cap 5 with the newest-first sort",
    all(s.get("page_cap") == 5 and s.get("sort") == "&order=newest_first"
        for s in _vin))
chk("...each a real per-domain Vinted catalog search",
    all(s["base"].startswith("https://www.vinted.")
        and s["base"].endswith("/catalog?search_text={q}") for s in _vin))
chk("...priced per market, USD for .com",
    len({s["currency"] for s in _vin}) > 1
    and _by_site["Vinted (.com)"]["currency"] == "USD")
chk("...one padlock word each, every one known to the classifier",
    all(len(s["queries"]) == 1 and ns["_SCRUB_PAD_RE"].search(s["queries"][0])
        for s in _vin),
    [(s["site"], s["queries"]) for s in _vin])

print("== viewed-gallery purge (legacy) ==")
sp = ns["_scrub_should_purge"]
chk("no purge before any run", not sp({}))
chk("no purge: run finished, never opened", not sp({"scrub_finished_at": "2026-08-14T02:00:00"}))
chk("no purge: opened BEFORE last run finished",
    not sp({"scrub_finished_at": "2026-08-14T02:00:00", "scrub_opened_at": "2026-08-14T01:00:00"}))
chk("PURGE: opened after last run finished",
    sp({"scrub_finished_at": "2026-08-14T02:00:00", "scrub_opened_at": "2026-08-14T08:30:00"}))
pdb = os.path.join(tmp, "purge.sqlite"); ptdir = os.path.join(tmp, "purge_thumbs")
ns["run_photo_scrub"](status_cb=lambda s: None, pages_per_query=1, fetch=make_fetch(),
    sleep=lambda s: None, rates=FX, db_path=pdb, thumbs_dir=ptdir, img_get=img_get,
    now="2026-08-14T05:00:00", queries=["hänglås"], sites=TV)
pc = sqlite3.connect(pdb); before = pc.execute("SELECT COUNT(*) FROM scrub_listings").fetchone()[0]; pc.close()
msgs = []
ns["run_photo_scrub"](status_cb=msgs.append, pages_per_query=1, fetch=make_fetch(),
    sleep=lambda s: None, rates=FX, db_path=pdb, thumbs_dir=ptdir, img_get=img_get,
    now="2026-08-15T05:00:00", queries=["hänglås"], purge_first=True, sites=TV)
pc = sqlite3.connect(pdb)
after_rows = pc.execute("SELECT COUNT(*) FROM scrub_listings").fetchone()[0]
fs = pc.execute("SELECT DISTINCT first_seen FROM scrub_listings").fetchall(); pc.close()
chk("purge_first wiped and re-collected (fresh first_seen)",
    before > 0 and after_rows == before and fs == [("2026-08-15T05:00:00",)], (before, after_rows, fs))
chk("purge status line emitted", any("starting fresh" in m for m in msgs), msgs[:2])

print("== price retry on script-stripped page (legacy) ==")
BIGSCRIPT = "<script>" + ("x" * 2000) + "</script>"
tp_html = ('<html><head><script type="application/ld+json">'
           + json.dumps({"@context": "https://schema.org", "@type": "ItemList",
                         "itemListElement": [{"@type": "ListItem", "position": 1,
                             "item": {"@type": "Product", "name": "Gammalt lås utan pris i LD",
                                      "url": "https://www.tradera.com/item/342/777001/slug"}}]})
           + "</script></head><body>"
           + '<div class="card"><a href="/item/342/777001/slug">'
           + '<img src="https://img.tradera.net/p7.jpg"><span>Gammalt lås</span></a>'
           + BIGSCRIPT + '<span class="price">129 kr</span></div></body></html>')
prow = ns["_scrub_rows"]("tradera", tp_html)
chk("price recovered via script-stripped retry", len(prow) == 1 and "129" in prow[0]["price"], prow)

print("== hardening: thumb sniff + NULL-tolerant gallery (legacy) ==")
chk("HTML body rejected as thumbnail (magic bytes)",
    not ns["_looks_like_image"](b"<html><body>consent page padding padding padding padding padding padding padding padding padding padding padding padding</body></html>" * 3))
chk("real JPEG accepted", ns["_looks_like_image"](JPEG))
chk("PNG accepted", ns["_looks_like_image"](b"\x89PNG\r\n\x1a\n" + b"0" * 300))
c4 = ns["_scrub_conn"](dbp)
c4.execute("INSERT OR REPLACE INTO scrub_listings (url, link, site, title,"
           " price, usd, img_url, img_file, query, first_seen,"
           " last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           ("https://x/nulls", "https://x/nulls", None, None, None, None, None, None, None, None, "2026-08-14T02:00:00"))
c4.commit(); c4.close()
g3p = ns["write_scrub_gallery"](db_path=dbp, out_path=os.path.join(tmp, "g3.html"), now="2026-08-14T02:30:00")
g3 = open(g3p, encoding="utf-8").read()
chk("NULL row: gallery survives, nothing leaks (strict skips it)",
    len(g3) > 1000 and "· None<" not in g3 and "None</div>" not in g3)
chk("atomic write left no temp file",
    not [f for f in os.listdir(tmp) if f.endswith(".tmp")])

# =====================================================================
# ================= NEW in v6.6.0: the northern roster ================
# =====================================================================
print("== recommerce parser (Finn.no / DBA.dk / Tori.fi) ==")
def recommerce_page(domain, items):
    """<article> cards per _parse_recommerce's LIVE-verified contract:
    EMPTY overlay anchor; <h2 id="search-ad-<id>-…">title; bare price span
    ('75 kr' / '25 €'); CDN img."""
    arts = "".join(
        f'<article class="sf-card">'
        f'<a href="https://www.{domain}/recommerce/forsale/item/{iid}"></a>'
        f'<h2 id="search-ad-{iid}-t">{t}</h2>'
        f'<span>{p}</span>'
        f'<img src="{img}">'
        f'</article>'
        for iid, t, p, img in items)
    return f"<html><body>{arts}</body></html>"

FINN_P1 = recommerce_page("finn.no", [
    (473158276, "Hengelås Abus 85/40", "75 kr", "https://images.finncdn.no/f1.jpg"),
    (459830840, "Trioving hengelås vintage", "465 kr", "https://images.finncdn.no/f2.jpg")])
FINN_P2 = recommerce_page("finn.no", [
    (473042708, "Låsesmed rest: gamle låser", "200 kr", "https://images.finncdn.no/f3.jpg")])
DBA_P1 = recommerce_page("dba.dk", [
    (22058270, "Hængelås Ruko m. nøgler", "250 kr.", "https://billeder.dba.dk/d1.jpg")])
TORI_P1 = recommerce_page("tori.fi", [
    (45565385, "Abloy riippulukko 3045", "25 €", "https://images.tori.fi/t1.jpg")])

frows = ns["_scrub_rows"]("finn", FINN_P1)
chk("finn rows via shipped recommerce parser", len(frows) == 2
    and frows[0]["url"] == "https://www.finn.no/recommerce/forsale/item/473158276"
    and frows[0]["title"] == "Hengelås Abus 85/40", frows)
chk("finn price + img from card", frows[0]["price"] == "75 kr"
    and frows[0]["img"] == "https://images.finncdn.no/f1.jpg", frows[0])
drows = ns["_scrub_rows"]("recommerce", DBA_P1)
chk("dba rows via shared parser (kr. price kept)", len(drows) == 1
    and drows[0]["price"] == "250 kr."
    and "dba.dk/recommerce/forsale/item/22058270" in drows[0]["url"], drows)
trows = ns["_scrub_rows"]("tori", TORI_P1)
chk("tori rows (€ price)", len(trows) == 1 and trows[0]["price"] == "25 €", trows)

print("== huuto_api parser (public JSON API) ==")
HUUTO_P1 = json.dumps({"totalCount": 123, "items": [
    {"id": 649052251, "title": "Stahlex riippulukko 20mm *UUSI*",
     "currentPrice": 3.9, "buyNowPrice": 3.9,
     "links": {"self": "https://api.huuto.net/1.1/items/649052251",
               "alternative": "https://www.huuto.net/kohteet/stahlex-riippulukko-20mm/649052251"},
     "images": [{"links": {"thumbnail": "https://images.huuto.net/x/517071313-s.jpg",
                           "medium": "https://images.huuto.net/x/517071313-m.jpg"}}]},
    {"id": 634623068, "title": "Riippulukko", "currentPrice": None,
     "buyNowPrice": 12.5,
     "links": {"alternative": "https://www.huuto.net/kohteet/riippulukko/634623068"},
     "images": []},
    {"id": 1, "title": "", "currentPrice": 5,
     "links": {"alternative": "https://www.huuto.net/kohteet/x/1"}},
]})
HUUTO_P2 = json.dumps({"totalCount": 123, "items": [
    {"id": 650182174, "title": "Abloy PL340 riippulukko", "currentPrice": 19.9,
     "links": {"alternative": "https://www.huuto.net/kohteet/abloy-pl340/650182174"},
     "images": [{"links": {"medium": "https://images.huuto.net/x/573567541-m.jpg"}}]}]})
hraw = ns["_parse_huuto_api"](HUUTO_P1)
chk("huuto: valid items parsed, empty-title skipped", len(hraw) == 2, hraw)
chk("huuto: price + buyNow fallback + medium img",
    hraw[0][1] == "3.9 €" and hraw[1][1] == "12.5 €"
    and hraw[0][3].endswith("-m.jpg"), hraw)
chk("huuto: garbage JSON -> []", ns["_parse_huuto_api"]("<html>oops") == [])
hr = ns["_scrub_rows"]("huuto_api", HUUTO_P1)
chk("huuto rows normalized (canon key, EUR text)", len(hr) == 2
    and hr[0]["url"].startswith("https://www.huuto.net/kohteet/"), hr)

print("== kleinanzeigen parser + path pagination ==")
def ka_page(items):
    arts = "".join(
        f'<article class="aditem" data-href="/s-anzeige/{slug}/{iid}-87-1234">'
        f'<h2 class="text-module-begin">{t}</h2>'
        f'<p class="aditem-main--middle--price-shipping--price">{p}</p>'
        f'<img src="{img}">'
        f'</article>'
        for slug, iid, t, p, img in items)
    return f"<html><body>{arts}</body></html>"
KA_P1 = ka_page([("vorhaengeschloesser-liebesschloesser", 3483732987,
                  "Vorhängeschlösser Liebesschlösser", "2 €",
                  "https://img.kleinanzeigen.de/k1.jpg"),
                 ("abus-87-50-vorhaengeschloss", 3483674303,
                  "ABUS 87/50 Vorhängeschloss", "1 € VB",
                  "https://img.kleinanzeigen.de/k2.jpg")])
KA_P2 = ka_page([("burg-waechter-schloss", 3482835853,
                  "2x Vorhängeschloss Burgwächter", "5 €",
                  "https://img.kleinanzeigen.de/k3.jpg")])
krows = ns["_scrub_rows"]("kleinanzeigen", KA_P1)
chk("kleinanzeigen rows (article/data-href cards)", len(krows) == 2
    and krows[0]["url"] == "https://www.kleinanzeigen.de/s-anzeige/vorhaengeschloesser-liebesschloesser/3483732987-87-1234"
    and krows[0]["price"] == "2 €", krows)

ka_urls = []
def ka_fetch(url, cb, label):
    ka_urls.append(url)
    if "s-seite:2/" in url: return 200, KA_P2
    if "s-seite:3/" in url: return 200, KA_P2          # repeat -> stop
    if "/s-vorhaengeschloss/k0" in url: return 200, KA_P1
    return 404, ""
kdb = os.path.join(tmp, "ka.sqlite")
ksum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=4, fetch=ka_fetch,
    sleep=lambda s: None, rates=FX, db_path=kdb,
    thumbs_dir=os.path.join(tmp, "ka_thumbs"), img_get=img_get,
    now="2026-08-14T06:00:00",
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Kleinanzeigen"])
chk("kleinanzeigen: page-1 URL is the site's own /s-{q}/k0 form",
    ka_urls and ka_urls[0] == "https://www.kleinanzeigen.de/s-vorhaengeschloss/k0", ka_urls[:2])
chk("kleinanzeigen: page 2 via /s-seite:{p}/ PATH template",
    any(u == "https://www.kleinanzeigen.de/s-seite:2/vorhaengeschloss/k0" for u in ka_urls), ka_urls)
chk("kleinanzeigen: 3 rows over 2 pages, EUR priced",
    ksum["new"] == 3 and ksum["sites"]["Kleinanzeigen"]["priced"] == 3, ksum)

print("== marktplaats parser (JSON blob + anchors) + p/2 safety ==")
MP_P1 = ('<html><body><script>window.__CONFIG__='
         + json.dumps({"searchRequestAndResponse": {"listings": [
             {"itemId": "m2430462654", "title": "Stevig motorslot met hangslot",
              "priceInfo": {"priceCents": 2500},
              "vipUrl": "/v/doe-het-zelf/hang-en-sluitwerk/m2430462654-stevig-motorslot"},
             {"itemId": "a1529677675", "title": "Veiling ABUS hangslot Titalium",
              "priceInfo": {"priceCents": 100},
              "vipUrl": "/v/doe-het-zelf/hang-en-sluitwerk/a1529677675-veiling-abus"}]}})
         + '</script></body></html>')
mrows = ns["_scrub_rows"]("marktplaats", MP_P1)
mby = {r["title"]: r for r in mrows}
chk("marktplaats rows from embedded JSON (order-independent)", len(mrows) == 2
    and all(r["url"].startswith("https://www.marktplaats.nl/v/") for r in mrows)
    and mby.get("Stevig motorslot met hangslot", {}).get("price") == "25.00 EUR"
    and mby.get("Veiling ABUS hangslot Titalium", {}).get("price") == "1.00 EUR",
    mrows)
MP_ANCHOR = ('<div><a href="/v/hobby/m999111-oud-hangslot" title="Oud hangslot brocante">'
             'Oud hangslot brocante</a><span>€ 7,50</span></div>')
marows = ns["_scrub_rows"]("marktplaats", f"<html><body>{MP_ANCHOR}</body></html>")
chk("marktplaats anchor fallback works", len(marows) == 1
    and "7,50" in marows[0]["price"], marows)

mp_urls = []
def mp_fetch(url, cb, label):
    mp_urls.append(url)
    return 200, MP_P1               # server ignores /p/2/ -> same page 1
mdb = os.path.join(tmp, "mp.sqlite")
msum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=4, fetch=mp_fetch,
    sleep=lambda s: None, rates=FX, db_path=mdb,
    thumbs_dir=os.path.join(tmp, "mp_thumbs"), img_get=img_get,
    now="2026-08-14T07:00:00",
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Marktplaats"])
chk("marktplaats: /p/2/ probed once, repeat rejected; accomp title filtered",
    msum["new"] == 1 and msum["junk"] >= 1
    and any("/q/hangslot/p/2/" in u for u in mp_urls)
    and not any("/p/3/" in u for u in mp_urls), (msum["new"], mp_urls))

print("== osta.ee: single-page site (empty page_params) ==")
OSTA_P1 = ('<html><body>'
           '<div class="offer"><a href="https://www.osta.ee/tabalukk-abus-717al45-kollane-196516572.html" '
           'title="Tabalukk Abus 717AL/45 kollane">Tabalukk Abus 717AL/45 kollane</a>'
           '<span class="price">12€</span></div>'
           '<div class="offer"><a href="https://www.osta.ee/noukogudeaegne-tabalukk-256121119.html" '
           'title="Nõukogudeaegne tabalukk">Nõukogudeaegne tabalukk</a>'
           '<span class="price">4€</span></div>'
           '</body></html>')
orows = ns["_scrub_rows"]("osta", OSTA_P1)
chk("osta rows parsed (absolute .html links)", len(orows) == 2
    and orows[0]["url"].endswith("-196516572.html"), orows)
osta_urls = []
def osta_fetch(url, cb, label):
    osta_urls.append(url); return 200, OSTA_P1
odb = os.path.join(tmp, "osta.sqlite")
osum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=4, fetch=osta_fetch,
    sleep=lambda s: None, rates=FX, db_path=odb,
    thumbs_dir=os.path.join(tmp, "osta_thumbs"), img_get=img_get,
    now="2026-08-14T08:00:00",
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Osta.ee"])
chk("osta: EXACTLY one fetch per query (no dead candidate probing)",
    len(osta_urls) == 2 and all("fuseaction=search.search" in u for u in osta_urls),
    osta_urls)
chk("osta: q[q] carried the query", any("q%5Bq%5D=tabalukk" in u for u in osta_urls)
    and any("q%5Bq%5D=lukk" in u for u in osta_urls), osta_urls)
chk("osta: 2 rows, EUR priced ('12€' form)", osum["new"] == 2
    and _site_counts(osum["sites"]["Osta.ee"]) == {"new": 2, "priced": 2},
    osum)

print("== full-roster engine run (finn NOK end-to-end) ==")
def roster_fetch(url, cb, label):
    if "finn.no" in url:
        if "page=2" in url: return 200, FINN_P2
        if "page=3" in url: return 200, FINN_P2
        return 200, FINN_P1
    if "dba.dk" in url:   return 200, DBA_P1
    if "tori.fi" in url:  return 200, TORI_P1
    if "api.huuto.net" in url:
        if "page=" in url: return 200, HUUTO_P2
        return 200, HUUTO_P1
    return 404, ""
rdb = os.path.join(tmp, "roster.sqlite")
rsum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=3, fetch=roster_fetch,
    sleep=lambda s: None, rates=FX, db_path=rdb,
    thumbs_dir=os.path.join(tmp, "roster_thumbs"), img_get=img_get,
    now="2026-08-14T09:00:00", queries=["x"],
    sites=[s for s in ns["_SCRUB_SITES"]
           if s["site"] in ("Finn.no", "DBA.dk", "Tori.fi", "Huuto.net")])
rc = sqlite3.connect(rdb)
rr = {r[0]: (r[1], r[2]) for r in rc.execute(
    "SELECT title, usd, site FROM scrub_listings")}
rc.close()
chk("roster: all four northern sites yielded rows",
    {v[1] for v in rr.values()} == {"Finn.no", "DBA.dk", "Tori.fi", "Huuto.net"}, rr)
chk("roster: NOK converted (75 kr -> $7.50)",
    abs((rr.get("Hengelås Abus 85/40", (0,))[0] or 0) - 7.5) < 1e-9, rr)
chk("roster: DKK converted (250 kr. -> $38.46)",
    abs((rr.get("Hængelås Ruko m. nøgler", (0,))[0] or 0) - 250/6.5) < 1e-6, rr)
chk("roster: huuto page-2 walked via API pagination",
    any("PL340" in t for t in rr), list(rr))
chk("roster: priced counts in summary",
    _site_counts(rsum["sites"]["Finn.no"]) == {"new": 3, "priced": 3}
    and rsum["sites"]["Huuto.net"]["new"] == 3, rsum["sites"])

# =====================================================================
# ================= NEW in v6.7.0: real saved pages ===================
# =====================================================================
UP = _paths.FIXTURES
print("== REAL Tradera page: the price fix, proven on actual markup ==")
T_REAL = open(f"{UP}/04a3c446-h_ngl_s___K_p__s_lj_p__Tradera.html",
              encoding="utf-8", errors="replace").read()
tr = ns["_scrub_rows"]("tradera", T_REAL)
chk("real tradera: rows parsed", len(tr) >= 20, len(tr))
chk("real tradera: EVERY row priced (was 0/760 in production)",
    len(tr) > 0 and all(r["price"] for r in tr),
    f"{sum(1 for r in tr if r['price'])}/{len(tr)}")
chk("real tradera: every row has a photo", all(r["img"] for r in tr))
# per-card ground truth: each row's price must equal the FIRST
# data-testid="price" span after that card's own title anchor
H_REAL = re.sub(r"<script\b.*?</script>", " ", T_REAL, flags=re.S | re.I)
ok = bad = 0
for r in tr:
    path = re.sub(r"^https?://[^/]+", "", r["url"]).split("?")[0]
    occ = [m.start() for m in re.finditer(re.escape(path), H_REAL)]
    if not occ:
        continue
    after = H_REAL.find('data-testid="price"', occ[-1])
    if after < 0:
        continue
    m = re.match(r'>([^<]*)', H_REAL[after + len('data-testid="price"'):])
    want = (m.group(1) if m else "").replace("\xa0", " ").strip()
    got = r["price"].replace("\xa0", " ").strip()
    if want and got == want:
        ok += 1
    elif want:
        bad += 1
chk("real tradera: price matches the card's own span (no neighbour theft)",
    ok >= 20 and bad == 0, (ok, bad))
sek_usd = [ns["_usd_estimate"](r["price"], "SEK", {"SEK": 9.51}) for r in tr]
chk("real tradera: SEK->USD flows", all(v is not None and v > 0 for v in sek_usd),
    sek_usd[:4])

print("== price fence: a price-less card must NOT steal the neighbour's ==")
FENCE_HTML = (
    '<div class="card"><a href="/item/1/111111/one"><img src="https://i.t/1.jpg">'
    '<span>Utan pris</span></a></div>'                       # no price at all
    '<div class="card"><a href="/item/1/222222/two"><img src="https://i.t/2.jpg">'
    '<span>Med pris</span></a><span class="p">55 kr</span></div>')
f_fence = []
for lp in ("/item/1/111111/one", "/item/1/222222/two"):
    f_fence.extend(m.start() for m in re.finditer(re.escape(lp), FENCE_HTML))
f_fence.sort()
p1 = ns["_scrub_price_for_link"](FENCE_HTML, "https://t/item/1/111111/one", f_fence)
p2 = ns["_scrub_price_for_link"](FENCE_HTML, "https://t/item/1/222222/two", f_fence)
chk("fence: price-less card stays price-less", p1 == "", repr(p1))
chk("fence: neighbour still gets its own price", "55" in p2, repr(p2))

print("== REAL Blocket page: shared recommerce parser ==")
B_REAL = open(f"{UP}/822d06aa-_padlock____For_sale___Blocket.html",
              encoding="utf-8", errors="replace").read()
br = ns["_scrub_rows"]("recommerce", B_REAL)
chk("real blocket: 50+ rows", len(br) >= 50, len(br))
chk("real blocket: all priced + photographed",
    all(r["price"] and r["img"] for r in br),
    f"{sum(1 for r in br if r['price'])}/{len(br)}")
chk("real blocket: known lock present (Abloy 350, 700 kr)",
    any("Abloy 350" in r["title"] and r["price"] == "700 kr" for r in br))
chk("real blocket: recommerce item URLs",
    all("blocket.se/recommerce/forsale/item/" in r["url"] for r in br))

print("== REAL Skelbiu page: dedicated parser ==")
S_REAL = open(f"{UP}/a10da314-spyna_skelbimai__Skelbiu.lt.html",
              encoding="utf-8", errors="replace").read()
sr = ns["_scrub_rows"]("skelbiu", S_REAL)
chk("real skelbiu: 20+ rows", len(sr) >= 20, len(sr))
chk("real skelbiu: absolute .html URLs",
    all(r["url"].startswith("https://www.skelbiu.lt/skelbimai/")
        and r["url"].endswith(".html") for r in sr))
chk("real skelbiu: euro entity decoded ('240 000 €' style prices)",
    any("€" in r["price"] for r in sr)
    and not any("&euro;" in r["price"] for r in sr),
    [r["price"] for r in sr[:4]])
chk("real skelbiu: photos on skelbiu-img CDN",
    sum(1 for r in sr if "skelbiu-img" in r["img"]) >= 10,
    sum(1 for r in sr if r["img"]))
eur_usd = [ns["_usd_estimate"](r["price"], "EUR", {"EUR": 0.9})
           for r in sr if r["price"]]
chk("real skelbiu: EUR->USD flows", all(v is not None for v in eur_usd),
    eur_usd[:4])

print("== skelbiu engine: PATH pagination /skelbimai/{p}?keywords= ==")
SK_P2 = ('<a href="/skelbimai/kita-spyna-99887766.html" class="standard-list-item" '
         'data-item-id="99887766" id="ads99887766">'
         '<div class="title">Kita spyna</div>'
         '<div class="price-item"><div class="price">7 &euro;</div></div>'
         '<img src="https://skelbiu-img.dgn.lt/x/kita.jpg"></a>')
sk_urls = []
def sk_fetch(url, cb, label):
    sk_urls.append(url)
    if "/skelbimai/2?keywords=" in url:
        return 200, f"<html><body>{SK_P2}</body></html>"
    if "/skelbimai/3?keywords=" in url:
        return 200, f"<html><body>{SK_P2}</body></html>"   # repeat -> stop
    if "/skelbimai/?keywords=spyna" in url:
        return 200, S_REAL
    return 404, ""
skdb = os.path.join("/tmp", "sk_test.sqlite")
if os.path.exists(skdb):
    os.remove(skdb)
sksum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=3, fetch=sk_fetch,
    sleep=lambda s: None, rates={"EUR": 0.9}, db_path=skdb,
    thumbs_dir=_paths.scratch("sk_thumbs_test"), img_get=img_get,
    now="2026-08-14T10:00:00",
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Skelbiu"])
chk("skelbiu: page 1 is /skelbimai/?keywords=spyna",
    sk_urls and sk_urls[0] == "https://www.skelbiu.lt/skelbimai/?keywords=spyna",
    sk_urls[:2])
chk("skelbiu: page 2 via PATH template /skelbimai/2?keywords=",
    any(u == "https://www.skelbiu.lt/skelbimai/2?keywords=spyna" for u in sk_urls),
    sk_urls)
chk("skelbiu: lock-worded rows land, fuzzy strays filtered (strict)",
    sksum["new"] >= 5 and sksum["junk"] >= 15
    and sksum["sites"]["Skelbiu"]["new"] >= 5, sksum)
shutil.rmtree(_paths.scratch("sk_thumbs_test"), ignore_errors=True)
if os.path.exists(skdb):
    os.remove(skdb)

print("== classifier (v6.9.0): real titles from Ferf's 9.5k gallery ==")
CL = ns["_scrub_classify"]
pad_titles = ["Gammalt hänglås med nyckel", "Abloy riippulukko 3045",
              "Hængelås Ruko m. nøgler", "ABUS 87/50 Vorhängeschloss",
              "Gammalt Bultlås i Smidesjärn-1700-talet /Allmoge",
              "Vintage padlock brass", "Cadenas ancien laiton",
              "Tabalukk Abus 717AL/45 kollane", "Kombinationslås mässing",
              "ABUS Hänglås med Kodlås 158/65",
              "Stort parti med hänglås och nycklar"]   # lot-of guard
junk_titles = ["Rauman Lukko Paita", "Lukko jääkiekkokortit",
               "Bordeaux lynlås kuffert.", "Vetoketjuja ja pompuloita",
               "Abus Granit City Chain 1060 sykkellås (FG-godkjent)",
               "Rattlås, godkänt, Varumärke: ABUS",
               "Cylinderlås ASSA & nyckeln",
               "Dörrlås ASSA 2002 med kolv",
               "Verktygslåda i stål på hjul, låsbar",
               "Motorlås ABUS Nemo 38", "Habo wirelås 6,5 mm GALV SB"]
lock_titles = ["Antikt kinesiskt mässingslås",
               "Antikt mässingslås Guard 1902 – Slaymaker",
               "Burg kombinationslås",       # pad actually — see below
               "Gammalt lås utan nyckel", "Nyckel antik järn",
               "Vanha lukko", "Old lock with key", "Låssmed verktyg"]
other_titles = ["Hänglar & Wings stämplar", "Hångla mer! av Klas Hallberg",
                "Rullbar kabinväska Samsonite svart",
                # (the old "Louis Vuitton ... kabinväska" fixture moved to
                # junk in v6.2.6 — LV bags are a measured junk family now)
                "Klocka Omega automatic",       # klocka must NOT match lock
                "Sherlock Holmes bok", "Plåster barn 20-pack",
                "Kalustesarana ovelle", "THULE Skåpsläp/Flyttsläp"]
chk("padlock titles -> pad", all(CL(t) == "pad" for t in pad_titles),
    [(t, CL(t)) for t in pad_titles if CL(t) != "pad"])
chk("known junk -> junk", all(CL(t) == "junk" for t in junk_titles),
    [(t, CL(t)) for t in junk_titles if CL(t) != "junk"])
chk("lock-word titles -> lock or pad (never other/junk)",
    all(CL(t) in ("lock", "pad") for t in lock_titles),
    [(t, CL(t)) for t in lock_titles if CL(t) not in ("lock", "pad")])
chk("fuzzy strays -> other (klocka/Sherlock/plåster guarded)",
    all(CL(t) == "other" for t in other_titles),
    [(t, CL(t)) for t in other_titles if CL(t) != "other"])
chk("padlock word beats junk word (padlock+chain lot)",
    CL("Hänglås med kätting, gammalt cykellås på köpet") == "pad")

print("== classifier round 2 (v6.9.1): accompaniment / jewelry / new junk ==")
accomp_other = ["Dagbok med hänglås", "Metallschrank mit Vorhängeschloss",
                "Glas vitrineskab med lås og hylder",
                "Triumph arkivskab i grå med fire skuffer og lås",
                "Arkku riippulukolla", "Kist met slot antiek",
                "Stevig motorslot met hangslot",
                "Travelon sikkerhetspose grå med kodelås",
                "Retro sparbössa i trä med hänglås"]
chk("'X med lås' items demoted to other",
    all(CL(t) == "other" for t in accomp_other),
    [(t, CL(t)) for t in accomp_other if CL(t) != "other"])
jewelry = ["Unikt halsband med hänglås", "Armbånd i sølv med hjertelås",
           "Berlock hänglås 925 silver", "Gullbelagt armbånd klolås",
           "Kaulakoru riipus lukko"]
chk("jewelry with lock charms/clasps -> junk",
    all(CL(t) == "junk" for t in jewelry),
    [(t, CL(t)) for t in jewelry if CL(t) != "junk"])
junk2 = ["Lukko cardset 2021-22", "Takaluukun lukko Volvo V70",
         "ABUS lås till cykel", "Polkupyörän lukko avaimilla",
         "Låsolja CRC 100ML Lock oil spray", "Lås cylinder ASSA 5-pack"]
chk("round-2 junk families (cardset/car/bike-spaced/oil/cylinder)",
    all(CL(t) == "junk" for t in junk2),
    [(t, CL(t)) for t in junk2 if CL(t) != "junk"])
chk("quantity guard: lots/collections with med stay locks",
    CL("Samling med gamla lås och nycklar") in ("lock", "pad")
    and CL("Blandade med stora klo lås") == "junk")   # klolås = clasp
chk("marktplaats UI prefix stripped by sanitize",
    ns["_sanitize_title"]("Bewaren in Mijn Favorieten Stevig hangslot ABUS")
    == "Stevig hangslot ABUS")

print("== classifier round 3 (v6.2.6): 2026-08-14 strict-gallery families ==")
junk3 = [
    # trailer / caravan hitch locks
    "Trailerlås, Skick: Ny med prislapp", "Släpvagnslås för släp mm",
    "Tilhengerlås galvanisert", "Perävaunuun aisalukko",
    "Lås till husvagn med kuladapter", "Al-ko lås til campingvogn",
    "Husvagnslås Winterhoff", "Asuntovaunun kitkavetopään lukko",
    "Lemlåser til tilhenger 3+1", "Lås till släp, Varumärke: Trailer",
    # bike / e-bike / moto / scooter / boat motor
    "U-lukko polkupyörään", "Kaarilukko ja lukitusketju",
    "UUDET AXA Runkolukko + AXA Lukitusketju ketju pyörä lukko",
    "AXA Ringlås med Bosch stel lås/batterilås",
    "ABUS Kjedelås Granit Power 37RK/60", "Pyörän lukko",
    "Ohjauspyörän lukko / rattilukko", "jonkun mopon basta lukko",
    "Lukko moottoripyörään mopoon", "Yamaha Stazo pro+ perämoottori lukko",
    "Lås til påhængsmotor - Abus Reef 808", "Ny! Zovii skive lås til sparkesykkel",
    "Lås for elsparkesykkel", "Kypärä Lukko ohjaustankoon moottoripyörä ym.",
    "Oxford Lukko Snow Boss Sport moottorikelkoille",
    "Cyclepro Crossroads stadscykel XL 28\" herr ink. Pump och Lås.",
    # laptop / cable / USB / SATA
    "Kensington Portabelt Kombinationslås för Laptop", "Dell laptop lås",
    "Kensington kabellås till dator med nycklar", "Cable lås til bærbar PC",
    "PC lås", "USB port-lås med kodelås-Dacota Platinum 150 kr",
    "Deltaco SATA kaapeli, SATA lukko kulma oikea - vasen, 0.3m",
    "Deltaco SATA kaapeli, SATA 6Gb/s, lukkoklipsit, 0.7m, musta",
    # car parts
    "Plaststykke til Golf 3 1995 bakluke-lås - baklukens lås",
    "VW golf 6 koppa oik takaovi lukko", "Audi A6 C6 Avant 2.0TFSI virta lukko",
    "MB W190 Takakontin lukko", "Vas etuov lukkolaite  C6X1837013.  VW Bora",
    "Jeep Xj 1998 og frem central lås og remote", "Sentral lås med to nøkler",
    "Takaistuimen selkänojan runko ja lukko Hyundai i20",
    "Lancia A112, Lås til fronthjelm", "Hyundai lås til sikkerhetsbelte foran",
    # door / window installation hardware
    "Äldre SKJUTDÖRRSLÅS ASSA 7580 Ruko Låshus", "ASSA Connect 212 låshus",
    "Lås låskasser sylindre", "3 stk Låsekasse og dørgreb med lås og nøgle",
    "ASSA ABLOY LÅSCYLINDRAR 5-pack", "Triving sylinder lås med nøkkel",
    "Dörrhandtag, lås och nycklar", "Mini dør lås", "DÖRR LÅS SMART.",
    "Skyvelås / slå for dør eller port, metall", "Låsvred till toalettdörr",
    "Låsspärr till äldre dörrars lås .", "Ulko-ovi 9x21 karmeineen +lukko",
    "Oven kahvat, WC-lukko ja lukkorunko", "Vindu lås Nissan Terrano",
    "Nyt Vinduesgreb-sæt(3stk.) med lås", "Hoppe greb Tokyo vindue paskvilgreb",
    "Lås till fönster med tapp", "ABLOY EL580 Solenoidlås",
    "Danalock V3 Scandi (Bluetooth) – Smart lås", "Tankolukon lukko. Ovilukko 1561C RST",
    "Säkerhetsslutbleck ASSA 331348 brytskydd symmetrisk slutbleck lås dörr",
    "BabyDan barnsäkerhetslås för skåp", "Magnetisk Skapsdør Lås til Bobilen",
    # misc measured families
    "10st Ø-26mm husbil trycklås med handtagsfunktion",
    "Båttillbehör Ankare, lås och kätting (Öregrund) (A1)",
    "Låsbygel till laser segelbåt", "Automatisk parkeringsplads lås barriere",
    "LÅS FOR AUTOMATSIKRINGER", "mulksutaja, kääritustoru, vesilukk",
    "ÄÄRIVIIVATARRA °\"Vintage Avaimet & Lukot\"° / Kulta (1041)",
    "Outlaw snowboardstøvler + Northwave taske og Edge lås",
    "Veske lås til bunad", "Lås til bunadsveske", "Sølv taske lås fra sydamerika",
    "MC taske låsebeslag sæt", "Givi tankvesker 6 L Abus lås alarm",
    # hockey round 3 + designer bags
    "SM LIIGA # 160 Tapani Koskimäki LUKKO", "Tappara - lukko 13.3.2026",
    "2011-12 KHL All-Stars #24 Jakub Petruzalek Amur ex- Lukko",
    "9 x LUKKO ErikoisKortteja (C)", "Jonne Tammela (Lukko, TPS) 8 kpl kortteja",
    "HERMÈS PICOTIN LOCK 18", "Louis Vuitton Speedy 30 Epi – Lukko, laatikko",
    "Louis Vuitton lås og nøkkler"]
chk("round-3 junk families -> junk",
    all(CL(t) == "junk" for t in junk3),
    [(t, CL(t)) for t in junk3 if CL(t) != "junk"])
jewelry3 = ["Helminauha 74cm Hopealukko 835", "Korvakorut: lukko",
            "Ole Lynggaard oksidert kjede til lås", "Perlekjede hvitt sølv lås",
            "Liten karabinlås til veske - lås med reim",
            "2410 .. 14k Kulta Duble Kaunis Sydän Lukko .. Rannekoru",
            "Ring i 21 karat guld (Hængelås)",
            "Pandora Süßwasserzuchtperle Vorhängeschloss, 14 Karat Vergoldung"]
chk("round-3 jewelry (pearl strands, Lynggaard, karat-gold) -> junk",
    all(CL(t) == "junk" for t in jewelry3),
    [(t, CL(t)) for t in jewelry3 if CL(t) != "junk"])
pad3 = ["Vorhängeschlösser 3 Stück",            # German PLURAL now pad
        "3 BURG-WÄCHTER Vorhängeschlösser mit Schlüsseln",
        "RIIPPU/MUNA LUKKO  , 6 KPL", "Vanha munalukko ja avain",
        "Hængelås, BURG karat 217 40",           # Burg-Wächter Karat model
        "Hermès Vorhängeschloss mit Clochette und Schlüsseln",
        "KJETTING+ HENGELÅS",                    # +-lots stay for sale
        "ANTIKE SCHLÜSSEL + VORHÄNGESCHLOSS DEKOOBJEKTE",
        "NY Hængelås til trailerlås med 4-cifret kombination",
        "Aisalukko + riippulukko",               # pad beats trailer junk
        "Universal trailerlås med hængelås metal",
        "Mottura LP4L190 Hänglås Skjutdörrslås med Mottura Cylinder"]
chk("round-3 pad precedence (plurals, split words, brands, +-lots)",
    all(CL(t) == "pad" for t in pad3),
    [(t, CL(t)) for t in pad3 if CL(t) != "pad"])
keeps3 = ["Kammarlås från 1700-talet.", "ABLOY CLASSIC lukko",
          "CAWI Carl Wittkopp 1821 VDS Klass 2 -Säkerhetslås med 2 nycklar",
          "Antikk/ original Polhemslås med nøkkel - Sandberg nr. 57",
          "Lås smide järn, byggnadsvård", "ASSA ABLOY 410/411 MA Originallås",
          "Diverse Gamla Nycklar + ett litet lås.", "kellokosken lukko ym",
          "Nøkkelskap MASTERLOCK lock Box 503", "Møbellås til postkasser",
          "Alkuperäinen Bobi postilaatikon lukko", "Garderobslås med nyckel",
          "Lukkosarja (3 lukkoa, 6 avainta)", "M&M matkalaukku lukko",
          "GO TRAVEL MATKALAUKKUVYÖ TSA-NUMEROLUKKO   *UUSI*",
          "Millers Lås med 5 nycklar & lång Kätting med skyddsomslag"]
chk("round-3 collectible keeps (antiques, cabinet locks, safes, luggage)",
    all(CL(t) in ("lock", "pad") for t in keeps3),
    [(t, CL(t)) for t in keeps3 if CL(t) not in ("lock", "pad")])
chk("m/-marker accompaniment (Pengeskrin m/lås -> other)",
    CL("Pengeskrin m/lås") == "other"
    and CL("Retro/vintage Florvåg Verk skap m/lås.") == "other")

print("== classifier at scale: TODAY'S 3,977-card strict gallery ==")
import html as _h2
G3 = open(f"{UP}/f8a1bc11-scrub_gallery.html",
          encoding="utf-8", errors="replace").read()
g3_titles = [_h2.unescape(m) for m in
             re.findall(r'class="t" title="([^"]*)"', G3)]
d3 = {}
for t in g3_titles:
    d3[CL(t)] = d3.get(CL(t), 0) + 1
chk("3,977 titles classify without error", sum(d3.values()) == 3977, d3)
chk("round-3 scale: 1650+ pad, 550+ junk out, <=40 accompaniments, 3300+ kept",
    d3.get("pad", 0) >= 1650 and d3.get("junk", 0) >= 550
    and d3.get("other", 0) <= 40
    and d3.get("pad", 0) + d3.get("lock", 0) >= 3300, d3)

print("== classifier at scale: the real uploaded gallery ==")
import html as _h
G = open(f"{UP}/74d62801-scrub_gallery.html",
         encoding="utf-8", errors="replace").read()
g_titles = [_h.unescape(m) for m in
            re.findall(r'class="t" title="([^"]*)"', G)]
dist = {}
for t in g_titles:
    dist[CL(t)] = dist.get(CL(t), 0) + 1
chk("8.5k real titles classify without error",
    sum(dist.values()) == len(g_titles) and len(g_titles) > 8000,
    (len(g_titles), dist))
chk("scale sanity: 1500+ pad, 1500+ junk gone (round 3), med-lås demoted",
    dist.get("pad", 0) >= 1500 and dist.get("junk", 0) >= 1500
    and dist.get("other", 0) >= 3000 and dist.get("lock", 0) >= 1500, dist)

print("== engine keeps ONLY lock-worded rows (strict, v6.10.0) ==")
JUNK_PAGE = recommerce_page("finn.no", [
    (900001, "Hengelås Trioving antikk", "100 kr",
     "https://images.finncdn.no/j1.jpg"),
    (900002, "Abus Granit sykkellås kjetting", "450 kr",
     "https://images.finncdn.no/j2.jpg"),
    (900003, "Rauman Lukko fanipaita XL", "20 kr",
     "https://images.finncdn.no/j3.jpg"),
    (900004, "Gammel jerngjenstand fin patina", "30 kr",
     "https://images.finncdn.no/j4.jpg")])       # no lock word -> dropped
jdb = os.path.join("/tmp", "junk_test.sqlite")
if os.path.exists(jdb):
    os.remove(jdb)
imgs_fetched.clear()
jsum = ns["run_photo_scrub"](
    status_cb=lambda s: None, pages_per_query=1,
    fetch=lambda u, cb, l: (200, JUNK_PAGE), sleep=lambda s: None,
    rates=FX, db_path=jdb, thumbs_dir=_paths.scratch("junk_thumbs_test"),
    img_get=img_get, now="2026-08-14T13:00:00", queries=["x"],
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Finn.no"])
jc = sqlite3.connect(jdb)
jrows = [r[0] for r in jc.execute("SELECT title FROM scrub_listings")]
jc.close()
chk("only the lock-worded row inserted",
    jrows == ["Hengelås Trioving antikk"], jrows)
chk("junk AND no-lock-word counted as filtered", jsum["junk"] == 3, jsum)
chk("no thumbnail fetched for filtered rows",
    all("j1" in u for u in imgs_fetched), imgs_fetched)

print("== prune retro-cleans junk AND no-lock-word rows (with thumbs) ==")
jc = ns["_scrub_conn"](jdb)
os.makedirs(_paths.scratch("junk_thumbs_test"), exist_ok=True)
open(_paths.scratch("junk_thumbs_test", "oldjunk.jpg"), "wb").write(JPEG)
open(_paths.scratch("junk_thumbs_test", "oldother.jpg"), "wb").write(JPEG)
jc.execute("INSERT OR REPLACE INTO scrub_listings (url, link, site, title,"
           " price, usd, img_url, img_file, query, first_seen,"
           " last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           ("https://f/old-junk", "https://f/old-junk", "Finn.no",
            "Sykkellås gammel kjetting", "50 kr", 5.0, "",
            "oldjunk.jpg", "x", "2026-08-14T13:00:00",
            "2026-08-14T13:00:00"))
jc.execute("INSERT OR REPLACE INTO scrub_listings (url, link, site, title,"
           " price, usd, img_url, img_file, query, first_seen,"
           " last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           ("https://f/old-other", "https://f/old-other", "Finn.no",
            "Louis Vuitton veske brun", "500 kr", 50.0, "",
            "oldother.jpg", "x", "2026-08-14T13:00:00",
            "2026-08-14T13:00:00"))
jc.commit()
ns["_scrub_prune"](jc, _paths.scratch("junk_thumbs_test"), "2026-08-14T13:30:00")
left = [r[0] for r in jc.execute("SELECT title FROM scrub_listings")]
jc.close()
chk("retro: junk + no-word rows deleted, lock row kept",
    left == ["Hengelås Trioving antikk"], left)
chk("retro thumbs removed",
    not os.path.exists(_paths.scratch("junk_thumbs_test", "oldjunk.jpg"))
    and not os.path.exists(_paths.scratch("junk_thumbs_test", "oldother.jpg")))

print("== gallery: strict two-button filter, no Everything ==")
gt = ns["write_scrub_gallery"](db_path=jdb,
                               out_path=_paths.scratch("tier_gallery.html"),
                               now="2026-08-14T13:40:00")
gh = open(gt, encoding="utf-8").read()
chk("cards carry tier classes", 'class="card c-pad"' in gh, "")
chk("two-button bar: Padlocks only / All locks",
    ">Padlocks only (1)<" in gh and ">All locks (1)<" in gh
    and "Everything" not in gh,
    re.findall(r'class="tbtn[^>]*>[^<]*<', gh))
chk("default mode = All locks", '<body class="mode-lock">' in gh)
# a no-lock-word row that somehow lingers in the DB is NOT rendered
jc = ns["_scrub_conn"](jdb)
jc.execute("INSERT OR REPLACE INTO scrub_listings (url, link, site, title,"
           " price, usd, img_url, img_file, query, first_seen,"
           " last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
           ("https://f/mystery", "https://f/mystery", "Finn.no",
            "Gammel jerngjenstand rustfri", "30 kr", 3.0, "",
            "", "x", "2026-08-14T13:41:00", "2026-08-14T13:41:00"))
jc.commit(); jc.close()
gh2 = open(ns["write_scrub_gallery"](db_path=jdb,
           out_path=_paths.scratch("tier_gallery2.html"),
           now="2026-08-14T13:42:00"), encoding="utf-8").read()
chk("no-lock-word row not rendered at all (strict)",
    "jerngjenstand" not in gh2 and 'class="card c-other"' not in gh2
    and ">All locks (1)<" in gh2, "")
shutil.rmtree(_paths.scratch("junk_thumbs_test"), ignore_errors=True)
os.remove(jdb)
for f in (_paths.scratch("tier_gallery.html"), _paths.scratch("tier_gallery2.html")):
    if os.path.exists(f):
        os.remove(f)

print("== v6.9.1: thumb repair, tier-aware cap, remote-img fallback ==")
rdb = os.path.join("/tmp", "repair_test.sqlite")
if os.path.exists(rdb):
    os.remove(rdb)
rdir = _paths.scratch("repair_thumbs_test")
shutil.rmtree(rdir, ignore_errors=True); os.makedirs(rdir)
REP_PAGE = recommerce_page("finn.no", [
    (700001, "Hengelås Krogen antikk", "99 kr",
     "https://images.finncdn.no/rep1.jpg")])
# first sweep collects it normally…
ns["run_photo_scrub"](status_cb=lambda s: None, pages_per_query=1,
    fetch=lambda u, cb, l: (200, REP_PAGE), sleep=lambda s: None, rates=FX,
    db_path=rdb, thumbs_dir=rdir, img_get=img_get,
    now="2026-08-14T15:00:00", queries=["x"],
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Finn.no"])
rc = ns["_scrub_conn"](rdb)
fn0 = rc.execute("SELECT img_file FROM scrub_listings").fetchone()[0]
# …then simulate a cap-strip (img_file cleared, thumb gone)
rc.execute("UPDATE scrub_listings SET img_file=''")
rc.commit(); rc.close()
for f in os.listdir(rdir):
    os.remove(os.path.join(rdir, f))
imgs_fetched.clear()
rsum2 = ns["run_photo_scrub"](status_cb=lambda s: None, pages_per_query=1,
    fetch=lambda u, cb, l: (200, REP_PAGE), sleep=lambda s: None, rates=FX,
    db_path=rdb, thumbs_dir=rdir, img_get=img_get,
    now="2026-08-15T15:00:00", queries=["x"],
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Finn.no"])
rc = sqlite3.connect(rdb)
fn1, iu1 = rc.execute(
    "SELECT img_file, img_url FROM scrub_listings").fetchone()
rc.close()
chk("re-sighted row got its thumbnail re-downloaded",
    fn1 == fn0 and os.path.exists(os.path.join(rdir, fn1))
    and imgs_fetched, (fn1, os.listdir(rdir)))
chk("repair counted as a thumb", rsum2["thumbs"] == 1, rsum2)

# cap: 3 lock-worded rows with thumbs, cap=2 -> the OLDEST loses its thumb
# (row survives), and the gallery falls back to its remote photo
rc = ns["_scrub_conn"](rdb)
rc.execute("DELETE FROM scrub_listings")
for i, (u, t, ls) in enumerate([
        ("https://f/keep-pad", "Gammalt hänglås 1800",
         "2026-08-15T15:00:00"),
        ("https://f/keep-lock", "Antikt mässingslås",
         "2026-08-15T15:00:00"),
        ("https://f/strip-oldest", "Hänglås utan nyckel",
         "2026-08-14T09:00:00")]):
    fn = f"cap{i}.jpg"
    open(os.path.join(rdir, fn), "wb").write(JPEG)
    rc.execute("INSERT INTO scrub_listings (url, link, site, title, price, usd,"
           " img_url, img_file, query, first_seen, last_seen)"
           " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (u, u, "Finn.no", t, "10 kr", 1.0,
                "https://images.finncdn.no/x.jpg", fn, "q",
                "2026-08-14T09:00:00", ls))
rc.commit()
ns["_scrub_prune"](rc, rdir, "2026-08-15T16:00:00", thumb_cap=2)
kept = dict(rc.execute(
    "SELECT url, img_file FROM scrub_listings").fetchall())
rc.close()
chk("cap strips the OLDEST thumb, row survives",
    kept["https://f/keep-pad"] and kept["https://f/keep-lock"]
    and kept["https://f/strip-oldest"] == "", kept)
gp = ns["write_scrub_gallery"](db_path=rdb, out_path=_paths.scratch("remote_g.html"),
                               now="2026-08-15T16:10:00")
gh3 = open(gp, encoding="utf-8").read()
chk("cap-stripped card falls back to the listing's remote photo",
    'src="https://images.finncdn.no/x.jpg"' in gh3, "")
chk("local thumbs still preferred when present",
    'src="scrub_thumbs/cap0.jpg"' in gh3, "")
shutil.rmtree(rdir, ignore_errors=True)
os.remove(rdb); os.remove(_paths.scratch("remote_g.html"))

print("== progress percent on status lines (v6.7.1) ==")
pm_msgs = []
def prog_fetch(url, cb, label):
    if "paging=" in url:
        return 200, T_P2_spage        # p2 fresh; p3 repeats p2 -> walk ends
    return 200, T_P1
pdb2 = os.path.join("/tmp", "prog_test.sqlite")
if os.path.exists(pdb2):
    os.remove(pdb2)
ns["run_photo_scrub"](
    status_cb=pm_msgs.append, pages_per_query=4, fetch=prog_fetch,
    sleep=lambda s: None, rates=FX, db_path=pdb2,
    thumbs_dir=_paths.scratch("prog_thumbs_test"), img_get=img_get,
    now="2026-08-14T12:00:00", queries=["hänglås", "lås"],
    sites=[s for s in ns["_SCRUB_SITES"] if s["site"] == "Tradera"])
page_lines = [m for m in pm_msgs if re.search(r"page \d+:", m)]
chk("every per-page line carries '· NN%'",
    page_lines and all(re.search(r"· \d+%$", m) for m in page_lines),
    page_lines[:3])
chk("query 1: page 1 = 12%, page 2 = 25% (2 walks, cap 4)",
    any("page 1:" in m and m.endswith("· 12%") for m in pm_msgs)
    and any("page 2:" in m and m.endswith("· 25%") for m in pm_msgs),
    pm_msgs[:4])
chk("query 2 starts past the unit boundary (>= 50%)",
    any('“lås”' in m and "page 1:" in m and
        int(m.rsplit("· ", 1)[1].rstrip("%")) >= 50 for m in pm_msgs),
    [m for m in pm_msgs if "lås" in m][:2])
pcts = [int(m.rsplit("· ", 1)[1].rstrip("%"))
        for m in pm_msgs if re.search(r"· \d+%$", m)]
chk("percent monotonic, 0-100", pcts == sorted(pcts)
    and all(0 <= x <= 100 for x in pcts), pcts)
shutil.rmtree(_paths.scratch("prog_thumbs_test"), ignore_errors=True)
if os.path.exists(pdb2):
    os.remove(pdb2)

shutil.rmtree(tmp, ignore_errors=True)
print(f"\nPIL available: {HAVE_PIL}")
print(f"RESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
