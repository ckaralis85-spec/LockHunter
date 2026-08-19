"""Integration test for the Collection dashboard + Hunt-next: runs the REAL
_collection_stats and _refresh_collection_tab / _refresh_hunt_next against a
live SQLite DB with functional fake widgets, asserting the belt math, rarest
lists, and hunt-next ranking/verdicts."""
import sys, os, tempfile, datetime, types
import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

FAILS = []
def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond: FAILS.append(name)

class Var:
    def __init__(s, v=""): s.v = v
    def get(s): return s.v
    def set(s, v): s.v = v
class Tree:
    def __init__(s): s.rows = {}; s._n = 0
    def get_children(s, *a): return list(s.rows.keys())
    def delete(s, i): s.rows.pop(i, None)
    def insert(s, p, idx, values=None, tags=None):
        s._n += 1; iid = f"I{s._n}"
        s.rows[iid] = {"values": tuple(values or ()), "tags": tuple(tags or ())}
        return iid
    def tag_configure(s, *a, **k): pass
    def selection(s): return []
class FakeFrame:   # coll_belts: only needs winfo_children/destroy for the clear loop
    def winfo_children(s): return []
    def destroy(s): pass

BELT_ROWS = []     # (column_object, belt) recorded by the fake _build_belt_row

# --- temp DB with a tiny catalog + collection + history ---
tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp; lh.DB_PATH = os.path.join(tmp, "t.db")
lh.LOG_PATH = os.path.join(tmp, "t.log"); lh.CFG_PATH = os.path.join(tmp, "c.json")
lh.IMG_DIR = os.path.join(tmp, "img")
lh.init_db()
lh._rates_cache.update(rates={"USD": 1.0, "EUR": 0.9}, at=datetime.datetime.now())

lh._upsert_catalog_rows([
    ("wA", "White A", "White", "White", None, None, 100),   # common
    ("wB", "White B", "White", "White", None, None, 50),
    ("bX", "Blue X",  "Blue",  "Blue",  None, None, 10),     # rare
    ("bY", "Blue Y",  "Blue",  "Blue",  None, None, 8),      # rare
    ("kZ", "Black Z", "Black", "Black 3", None, None, 3),    # very rare
])
conn = lh.db()
# own White A + Blue X; wishlist Blue Y + Black Z
for lid, st in [("wA", "own"), ("bX", "own"), ("bY", "wishlist"), ("kZ", "wishlist")]:
    conn.execute("INSERT INTO my_collection(lock_id,status) VALUES(?,?)", (lid, st))
# history: Blue Y seen 4x at $100; Black Z never seen
now = datetime.datetime.now().isoformat(timespec="seconds")
for i in range(4):
    conn.execute("INSERT INTO listing_history(lock_name,price,currency,url,found_at)"
                 " VALUES('Blue Y','100','USD',?,?)", (f"u{i}", now))
conn.commit(); conn.close()

print("=== _collection_stats: belt math + counts + rarest ===")
st = lh.LockHunter._collection_stats(object())
chk("total_by_belt White=2 Blue=2 Black=1",
    st["total_by_belt"]["White"] == 2 and st["total_by_belt"]["Blue"] == 2
    and st["total_by_belt"]["Black"] == 1)
chk("owned_by_belt White=1 Blue=1 Black=0",
    st["owned_by_belt"]["White"] == 1 and st["owned_by_belt"]["Blue"] == 1
    and st["owned_by_belt"]["Black"] == 0)
chk("n_own=2 n_wish=2 n_cat=5",
    st["n_own"] == 2 and st["n_wish"] == 2 and st["n_cat"] == 5)
# rarest owned: Blue X (10) before White A (100)
ro = [(r[0], r[2]) for r in st["rarest_own"]]
chk("rarest owned = Blue X then White A", ro == [("Blue X", 10), ("White A", 100)],
    f"got {ro}")
# rarest missing: Black Z(3), Blue Y(8), White B(50)  (owned excluded)
rm = [(r[0], r[2]) for r in st["rarest_miss"]]
chk("rarest missing = Black Z, Blue Y, White B",
    rm == [("Black Z", 3), ("Blue Y", 8), ("White B", 50)], f"got {rm}")

print("=== full _refresh_collection_tab end-to-end (fake widgets) ===")
s = types.SimpleNamespace()
# class-level color constants the real instance inherits from LockHunter
for _c in dir(lh.LockHunter):
    if _c.startswith("C_"):
        setattr(s, _c, getattr(lh.LockHunter, _c))
s.coll_summary_var = Var(); s.coll_empty_var = Var()
s.coll_belts = FakeFrame()
s.huntnext_tree = Tree(); s._huntnext_names = {}
s.rarest_own_tree = Tree(); s.rarest_miss_tree = Tree()
s._collection_stats = lambda: lh.LockHunter._collection_stats(s)
def _record_belt_row(parent, belt, owned, total):
    BELT_ROWS.append((id(parent), belt))
    return lh.LockHunter._build_belt_row(s, parent, belt, owned, total)
s._build_belt_row = _record_belt_row
s._refresh_hunt_next = lambda: lh.LockHunter._refresh_hunt_next(s)
s._fill_rarest = lambda *a: lh.LockHunter._fill_rarest(s, *a)
# stub tk widget classes are no-ops, so _build_belt_row won't crash
try:
    lh.LockHunter._refresh_collection_tab(s)
    crashed = False
except Exception as e:
    crashed = True
    import traceback; traceback.print_exc()
chk("_refresh_collection_tab runs without crashing", not crashed)
chk("summary shows Owned 2 / Wishlist 2 / Catalog 5",
    "Owned: 2" in s.coll_summary_var.get() and "Wishlist: 2" in s.coll_summary_var.get()
    and "Catalog: 5" in s.coll_summary_var.get(), f"got {s.coll_summary_var.get()!r}")
chk("overall 40% (2 of 5 owned)", "40%" in s.coll_summary_var.get())
# belt rows are split across TWO columns, in order, left column first
_cols = []
for _cid, _b in BELT_ROWS:
    if _cid not in _cols:
        _cols.append(_cid)
chk("belt rows use exactly two columns", len(_cols) == 2, f"got {len(_cols)}")
_left = [b for c, b in BELT_ROWS if c == _cols[0]]
_right = [b for c, b in BELT_ROWS if c == _cols[1]]
chk("belts split evenly, left column gets the extra row",
    len(_left) >= len(_right) and len(_left) - len(_right) <= 1,
    f"left={_left} right={_right}")
chk("belt order preserved down then across (White first, Black last)",
    _left[0] == "White" and (_right or _left)[-1] in ("Black", "Unranked"),
    f"left={_left} right={_right}")
chk("no belt duplicated across columns", len(set(_left) & set(_right)) == 0)
chk("rarest-own tree filled (2)", len(s.rarest_own_tree.get_children()) == 2)
chk("rarest-miss tree filled (3)", len(s.rarest_miss_tree.get_children()) == 3)
# LPU fidelity: Black sub-tier renders as "Black 3", not bare "Black"
miss_rows = [s.rarest_miss_tree.rows[i]["values"] for i in s.rarest_miss_tree.get_children()]
black = [r for r in miss_rows if r[0] == "Black Z"]
chk("Black Z shows sub-tier 'Black 3' in rarest-missing",
    bool(black) and black[0][1] == "Black 3", f"got {black}")

print("=== hunt-next ranking + verdicts ===")
hn = [s.huntnext_tree.rows[i]["values"] for i in s.huntnext_tree.get_children()]
chk("hunt-next has 2 wishlist locks", len(hn) == 2, f"got {hn}")
# order: Blue Y (seen 4) before Black Z (seen 0)
chk("most-seen first: Blue Y then Black Z", hn[0][0] == "Blue Y" and hn[1][0] == "Black Z")
# Blue Y: seen col=4, price ~$100, verdict shows-up-often (rare so not 'Grab it')
chk("Blue Y seen=4, price ~$100", hn[0][3] == 4 and "100" in hn[0][4])
chk("Blue Y verdict 'Shows up often'", hn[0][5] == "Shows up often", f"got {hn[0][5]}")
# Black Z: seen 0, rare -> Grail
chk("Black Z seen=0, verdict 'Grail — pounce'",
    hn[1][3] == 0 and "Grail" in hn[1][5], f"got {hn[1]}")

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
