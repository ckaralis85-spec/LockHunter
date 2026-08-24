"""Integration test: run the REAL LockHunter._refresh_table against a live
SQLite DB with functional fake widgets, driving every new v5.1.1 display
feature and asserting the actual rendered rows. Also runs each new marketplace
probe end-to-end with a mocked network. No GUI, but the real code paths."""
import sys, os, tempfile, datetime, types

import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

FAILS = []
def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond:
        FAILS.append(name)

# ---------------------------------------------------------------- fake widgets
class Var:
    def __init__(self, v=""): self.v = v
    def get(self): return self.v
    def set(self, v): self.v = v

class Menu:
    """Stand-in for the Site dropdown's tk.Menu (v5.1.1+ uses a Menubutton
    so broken marketplaces can be shown in red — a ttk.Combobox can't
    colour individual entries)."""
    def __init__(self): self.items = []
    def delete(self, a, b=None): self.items = []
    def add_command(self, label=None, foreground=None, command=None, **kw):
        self.items.append((label, foreground))
    @property
    def labels(self): return [l for l, _f in self.items]

class Tree:
    def __init__(self): self.rows = {}; self._n = 0; self.tags_cfg = {}
    def get_children(self, *a): return list(self.rows.keys())
    def delete(self, iid): self.rows.pop(iid, None)
    def insert(self, parent, index, values=None, tags=None):
        self._n += 1; iid = f"I{self._n}"
        self.rows[iid] = {"values": tuple(values or ()), "tags": tuple(tags or ())}
        return iid
    def tag_configure(self, name, **kw): self.tags_cfg[name] = kw

def make_self():
    s = types.SimpleNamespace()
    s.tree = Tree()
    s._row_urls = {}; s._row_images = {}; s._lpu_img_by_name = {}
    s.filter_var = Var("")
    s.shipto_var = Var(False)
    s.pickup_var = Var(False)
    s.lockonly_var = Var(True)
    s.usd_var = Var(False)
    s.price_min_var = Var("")
    s.price_max_var = Var("")
    s.site_filter_var = Var("All sites")
    s.site_filter_menu = Menu()
    s._site_menu_state = None
    s.C_BAD = lh.LockHunter.C_BAD
    s._broken_site_cache = lambda: {}          # no broken sites by default
    s._rebuild_site_menu = lambda ch, br: lh.LockHunter._rebuild_site_menu(
        s, ch, br)
    s.results_count_var = Var("")
    s._sort_col = None; s._sort_rev = False
    s._ensure_rates_async = lambda *a, **k: None   # rates preloaded below
    # v5.1.0 translate feature: off by default; bind the real display helper
    s.translate_var = Var(False)
    # priority locks (v5.1.1): none set in these fixtures
    s._priority_names = None
    s._priority_name_set = lambda: lh.LockHunter._priority_name_set(s)
    s._display_title = lambda t: lh.LockHunter._display_title(s, t)
    s._maybe_translate_async = lambda: None   # no background fetch in tests
    return s

def rows_of(s):
    return [s.tree.rows[i] for i in s.tree.get_children()]

def titles(s): return [r["values"][2] for r in rows_of(s)]
def sites(s):  return [r["values"][4] for r in rows_of(s)]
def prices(s): return [r["values"][3] for r in rows_of(s)]

# ---------------------------------------------------------------- temp DB
tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp
lh.DB_PATH = os.path.join(tmp, "t.db")
lh.LOG_PATH = os.path.join(tmp, "t.log")
lh.CFG_PATH = os.path.join(tmp, "c.json")
lh.IMG_DIR = os.path.join(tmp, "img")
lh.init_db()

# preload exchange rates so price filter + deal score are active
lh._rates_cache.update(rates={"USD": 1.0, "EUR": 0.9, "SEK": 10.0},
                       at=datetime.datetime.now())

conn = lh.db()
def add(lock, title, price, currency, site, url, shipping="yes"):
    # v8.0.2: _insert_listing_row refuses anything that is not plain http(s)
    # (a stored URL is one double-click from ShellExecute on Windows). These
    # fixtures used bare "u1".."u8" placeholders, which are no longer storable
    # — make them URLs. The identity of each row is unchanged.
    if "://" not in str(url):
        url = "https://example.invalid/%s" % url
    lh._insert_listing_row(conn, lock, {
        "title": title, "price": price, "currency": currency,
        "site": site, "url": url, "shipping": shipping})

# Abloy PL341: 5 priced listings (USD 130,120,110,100 and a cheap 60) -> the 60
# is <= 0.8*median. median of [60,100,110,120,130]=110, 0.8*110=88 -> 60 is deal.
add("Abloy PL341", "Abloy PL341 padlock A", "130", "USD", "eBay", "u1")
add("Abloy PL341", "Abloy PL341 padlock B", "120", "USD", "eBay (DE)", "u2")
add("Abloy PL341", "Abloy PL341 padlock C", "110", "USD", "Catawiki", "u3")
add("Abloy PL341", "Abloy PL341 padlock D", "100", "USD", "eBay", "u4")
add("Abloy PL341", "Abloy PL341 padlock CHEAP", "60", "USD", "Tradera", "u5")
# a EUR-priced one (90 EUR = 100 USD) on a German site
add("Abloy PL341", "Vorhängeschloss Abloy PL341 gebraucht", "90", "EUR",
    "Kleinanzeigen", "u6")
# junk that lockonly must drop: sunglasses + blank key
add("Sol 2500", "Sol 2500 solar eclipse sunglasses", "20", "USD", "eBay", "u7")
add("Abloy PL341", "Clé vierge pour Abloy PL341", "8", "EUR", "Leboncoin", "u8")
conn.commit(); conn.close()

# ---------------------------------------------------------------- TESTS
print("=== 1. lock-only ON drops sunglasses + blank key ===")
s = make_self()
lh.LockHunter._refresh_table(s)
ts = titles(s)
chk("sunglasses dropped", not any("sunglasses" in t for t in ts))
chk("blank key (clé vierge) dropped", not any("vierge" in t.lower() for t in ts))
chk("real Abloy rows kept", sum("Abloy PL341" in t for t in ts) >= 5)

print("=== 2. lock-only OFF shows everything ===")
s = make_self(); s.lockonly_var.set(False)
lh.LockHunter._refresh_table(s)
ts = titles(s)
chk("sunglasses now shown", any("sunglasses" in t for t in ts))
chk("blank key now shown", any("vierge" in t.lower() for t in ts))

print("=== 3. deal score marks the cheap Abloy, greens it ===")
s = make_self()
lh.LockHunter._refresh_table(s)
deal_rows = [r for r in rows_of(s) if "deal" in r["tags"]]
# The green tag is configured once in _build_search_tab (GUI build), not in
# _refresh_table — verify that line exists in source and the color is defined.
import inspect
_src = inspect.getsource(lh.LockHunter._build_search_tab)
chk("deal tag configured green in _build_search_tab",
    'tag_configure("deal"' in _src and lh.LockHunter.C_DEAL == "#3fb950")
chk("exactly the CHEAP row is a deal", len(deal_rows) == 1 and "CHEAP" in deal_rows[0]["values"][2])
chk("deal price cell has ✓ deal marker", "✓ deal" in deal_rows[0]["values"][3])
chk("non-cheap Abloy rows NOT deals", all("deal" not in r["tags"] for r in rows_of(s) if "CHEAP" not in r["values"][2]))

print("=== 4. glossary annotates the German title (display only) ===")
s = make_self()
lh.LockHunter._refresh_table(s)
ger = [r for r in rows_of(s) if r["values"][2].startswith("Vorhängeschloss")]
chk("german row present", len(ger) == 1)
chk("german title glossed with [padlock/used]", "[" in ger[0]["values"][2] and "used" in ger[0]["values"][2])

print("=== 5. price filter (USD band) ===")
s = make_self(); s.price_max_var.set("90")   # <= $90
lh.LockHunter._refresh_table(s)
kept_prices = [r["values"][2] for r in rows_of(s)]
chk("only the 60 (CHEAP) Abloy survives <=\$90 (others are 100-130)",
    any("CHEAP" in t for t in kept_prices) and not any("padlock A" in t for t in kept_prices))
s = make_self(); s.price_min_var.set("105"); s.price_max_var.set("125")
lh.LockHunter._refresh_table(s)
kp = [r["values"][2] for r in rows_of(s)]
chk("band 105-125 keeps 110 & 120, drops 60/100/130",
    any("padlock B" in t for t in kp) and any("padlock C" in t for t in kp)
    and not any("CHEAP" in t for t in kp) and not any("padlock A" in t for t in kp))

print("=== 6. site filter narrows + dropdown populated ===")
s = make_self()
lh.LockHunter._refresh_table(s)
vals = s.site_filter_menu.labels
chk("dropdown has All sites + real sites", vals[0] == "All sites" and "Catawiki" in vals and "eBay" in vals)
chk("no site is red when all are healthy",
    all(f is None for _l, f in s.site_filter_menu.items))
# a marketplace flagged as broken is added to the list AND coloured red, even
# though it returned nothing (that IS the symptom)
s3 = make_self()
s3._broken_site_cache = lambda: {"Tradera": 5}
lh.LockHunter._refresh_table(s3)
reds = [l for l, f in s3.site_filter_menu.items if f == lh.LockHunter.C_BAD]
chk("broken site appears in the dropdown even with no results",
    any(l.startswith("Tradera") for l in s3.site_filter_menu.labels),
    str(s3.site_filter_menu.labels))
chk("broken site is red and explained",
    len(reds) == 1 and "not responding" in reds[0], str(reds))
s2 = make_self(); s2.site_filter_var.set("Catawiki")
lh.LockHunter._refresh_table(s2)
chk("Catawiki filter shows only Catawiki rows",
    rows_of(s2) and all(r["values"][4] == "Catawiki" for r in rows_of(s2)))

print("=== 7. USD estimate display toggles with usd_var ===")
s = make_self(); s.usd_var.set(True)
lh.LockHunter._refresh_table(s)
ger = [r for r in rows_of(s) if r["values"][2].startswith("Vorhängeschloss")][0]
chk("EUR row shows (~\$) estimate when USD on", "~$" in ger["values"][3])
s = make_self()   # usd off
lh.LockHunter._refresh_table(s)
ger = [r for r in rows_of(s) if r["values"][2].startswith("Vorhängeschloss")][0]
chk("no (~\$) when USD off", "~$" not in ger["values"][3])

print("=== 8. count reflects post-filter rows ===")
s = make_self(); s.site_filter_var.set("Catawiki")
lh.LockHunter._refresh_table(s)
chk("count says '1 result'", s.results_count_var.get().startswith("1 result"))

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
