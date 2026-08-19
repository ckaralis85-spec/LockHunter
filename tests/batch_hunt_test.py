"""Tests for the batch-hunt feature: _batch_hunt_names (selection / filtered
view / skip-owned rules) against a live SQLite DB, and the REAL
_wishlist_hunt_worker end-to-end with mocked network — proving batch hunts
store results but never touch the wishlist 'only new' baseline, while
wishlist hunts still do."""
import sys, os, tempfile, queue, types
import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

FAILS = []
def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond: FAILS.append(name)

tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp; lh.DB_PATH = os.path.join(tmp, "t.db")
lh.LOG_PATH = os.path.join(tmp, "t.log"); lh.CFG_PATH = os.path.join(tmp, "c.json")
lh.IMG_DIR = os.path.join(tmp, "img")
lh.init_db()

lh._upsert_catalog_rows([
    ("p1", "Purple One",  "Purple", "Purple", None, None, 10),
    ("p2", "Purple Two",  "Purple", "Purple", None, None, 20),
    ("p3", "Purple Three","Purple", "Purple", None, None, 30),
    ("b1", "Blue One",    "Blue",   "Blue",   None, None, 40),
])
conn = lh.db()
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('p2','own')")
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('b1','own')")
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('p1','wishlist')")
conn.commit(); conn.close()

class Var:
    def __init__(s, v=""): s.v = v
    def get(s): return s.v
    def set(s, v): s.v = v
class FakeTree:
    def __init__(s): s.children = []; s.sel = []
    def get_children(s, *a): return list(s.children)
    def selection(s): return list(s.sel)

def mk(mode="All locks", belt="All belts", find=""):
    s = types.SimpleNamespace()
    s.locks_tree = FakeTree()
    s._locks_names = {}
    s.locks_show_var = Var(mode); s.locks_belt_var = Var(belt)
    s.locks_find_var = Var(find)
    s._owned_lock_names = lambda: lh.LockHunter._owned_lock_names(s)
    return s

def fill(s, names):
    for i, n in enumerate(names):
        iid = f"I{i}"
        s.locks_tree.children.append(iid)
        s._locks_names[iid] = n

print("=== _batch_hunt_names: view hunt skips owned ===")
s = mk(mode="All locks", belt="Purple")
fill(s, ["Purple One", "Purple Two", "Purple Three"])   # Two is owned
names, desc = lh.LockHunter._batch_hunt_names(s)
chk("view hunt: owned lock skipped", names == ["Purple One", "Purple Three"],
    f"got {names}")
chk("desc mentions the skip", "already own" in desc and "2 lock(s)" in desc,
    f"got {desc!r}")
chk("desc names the view", "Purple belt" in desc, f"got {desc!r}")

print("=== 'every Purple I don't own' == belt filter + this button ===")
# exactly the roadmap's promise: Purple view minus owned = One + Three
chk("purple-not-owned set is correct", set(names) == {"Purple One", "Purple Three"})

print("=== _batch_hunt_names: 'Locks I own' view keeps owned ===")
s = mk(mode="Locks I own")
fill(s, ["Purple Two", "Blue One"])
names, desc = lh.LockHunter._batch_hunt_names(s)
chk("own-view: owned locks kept", names == ["Purple Two", "Blue One"], f"got {names}")
chk("own-view desc", "2 lock(s)" in desc and "already own" not in desc, f"{desc!r}")

print("=== _batch_hunt_names: hand-picked selection wins, exact, deduped ===")
s = mk(mode="All locks")
fill(s, ["Purple One", "Purple Two", "Purple Three", "Blue One"])
s.locks_tree.sel = ["I1", "I3", "I1"]     # Purple Two (owned!) + Blue One + dup
names, desc = lh.LockHunter._batch_hunt_names(s)
chk("selection: exact picks, even owned, deduped",
    names == ["Purple Two", "Blue One"], f"got {names}")
chk("selection desc says ONLY the picked count", "ONLY the 2 lock(s)" in desc,
    f"got {desc!r}")
chk("selection desc names the picked locks",
    "“Purple Two”" in desc and "“Blue One”" in desc, f"got {desc!r}")
chk("selection desc warns about the rows it will NOT search",
    "other 2 lock(s)" in desc and "NOT be searched" in desc, f"got {desc!r}")
chk("selection desc tells you how to hunt everything", "Esc" in desc,
    f"got {desc!r}")

print("=== _batch_hunt_names: empty cases ===")
s = mk(mode="All locks")
fill(s, ["Purple Two", "Blue One"])       # everything shown is owned
names, _ = lh.LockHunter._batch_hunt_names(s)
chk("all-owned view -> empty list", names == [])
s = mk()
names, _ = lh.LockHunter._batch_hunt_names(s)
chk("empty table -> empty list", names == [])

print("=== find-filter mentioned in description ===")
s = mk(mode="All locks", find="purple")
fill(s, ["Purple One", "Purple Three"])
_, desc = lh.LockHunter._batch_hunt_names(s)
chk("desc quotes the find text", "purple" in desc, f"got {desc!r}")

print("=== REAL worker end-to-end: batch stores results, baseline untouched ===")
# mock every network entry point the worker calls
lh.ebay_api_enabled = lambda: False
lh.search_ebay_direct = lambda *a, **k: [{
    "title": "Purple One 20/70 padlock", "price": "50", "currency": "USD",
    "site": "eBay probe", "url": "https://ebay.com/itm/111", "shipping": "yes",
}]
lh.run_extra_marketplace_probes = lambda *a, **k: []
lh.search_bazaar_direct = lambda *a, **k: []
lh.verify_listings = lambda results, cb: results
baseline_writes = []
lh._wl_save_seen = lambda urls: baseline_writes.append(set(urls))

def mk_worker_self():
    s = types.SimpleNamespace()
    s.q = queue.Queue()
    s._wishlist_hunt_cancel = False
    s._wishlist_hunt_running = True
    # the worker now also hands walled sites to the browser extension; stub it
    # (a real app has the method — here we just prove it's called harmlessly)
    s._dispatch_walled = lambda *a, **k: None
    return s

# batch run: record_baseline=False
w = mk_worker_self()
# Keyword args on purpose: this call broke silently when the 3rd positional
# parameter `lock_only` was dropped from the signature (lock-context
# filtering became a display-time toggle). The test kept passing it, so the
# remaining values all shifted by one and the suite died with a TypeError
# before reaching its assertions.
lh.LockHunter._wishlist_hunt_worker(w, ["Purple One"], "",
                                    new_only=False, record_baseline=False,
                                    status_tag="Batch", hunt_noun="locks")
conn = lh.db()
n_listings = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
conn.close()
chk("batch: result stored in listings", n_listings == 1, f"got {n_listings}")
chk("batch: wishlist baseline NOT written", baseline_writes == [],
    f"got {baseline_writes}")
chk("batch: running flag cleared", w._wishlist_hunt_running is False)
msgs = []
while not w.q.empty(): msgs.append(w.q.get())
kinds = [m[0] for m in msgs]
chk("batch: done signal sent", kinds[-1] == "wishlist_hunt_done")
texts = " | ".join(str(m[1]) for m in msgs if m[0] == "status")
chk("batch: status says 'Batch', not 'Wishlist'",
    "Batch 1/1" in texts and "Wishlist" not in texts, f"got {texts!r}")

# wishlist run on the same mocks: baseline IS written
w = mk_worker_self()
lh.LockHunter._wishlist_hunt_worker(w, ["Purple One"], "")
chk("wishlist: baseline written with the found url",
    baseline_writes and baseline_writes[-1] == {"https://ebay.com/itm/111"},
    f"got {baseline_writes}")

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
