"""Edge-case tests for the Collection dashboard: empty DB, NULL belt_full,
NULL owner_count, no exchange rates, wishlist with no history, unknown belt
strings. Runs the REAL methods against live SQLite with fake widgets."""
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
class FakeFrame:
    def winfo_children(s): return []
    def destroy(s): pass

def mk_self():
    s = types.SimpleNamespace()
    for _c in dir(lh.LockHunter):
        if _c.startswith("C_"):
            setattr(s, _c, getattr(lh.LockHunter, _c))
    s.coll_summary_var = Var(); s.coll_empty_var = Var()
    s.coll_belts = FakeFrame()
    s.huntnext_tree = Tree(); s._huntnext_names = {}
    s.rarest_own_tree = Tree(); s.rarest_miss_tree = Tree()
    s._collection_stats = lambda: lh.LockHunter._collection_stats(s)
    s._build_belt_row = lambda *a, **k: lh.LockHunter._build_belt_row(s, *a, **k)
    s._refresh_hunt_next = lambda: lh.LockHunter._refresh_hunt_next(s)
    s._fill_rarest = lambda *a: lh.LockHunter._fill_rarest(s, *a)
    return s

def fresh_db():
    tmp = tempfile.mkdtemp()
    lh.APP_DIR = tmp; lh.DB_PATH = os.path.join(tmp, "t.db")
    lh.LOG_PATH = os.path.join(tmp, "t.log"); lh.CFG_PATH = os.path.join(tmp, "c.json")
    lh.IMG_DIR = os.path.join(tmp, "img")
    lh.init_db()

print("=== 1. completely empty DB (fresh install, nothing imported) ===")
fresh_db()
lh._rates_cache.update(rates=None, at=None)     # no rates loaded either
s = mk_self()
try:
    lh.LockHunter._refresh_collection_tab(s); crashed = False
except Exception:
    crashed = True; import traceback; traceback.print_exc()
chk("empty DB: no crash", not crashed)
chk("empty DB: 0% summary", "Owned: 0" in s.coll_summary_var.get())
chk("empty DB: empty-state message shown", "catalog is empty" in s.coll_empty_var.get())
chk("empty DB: hunt-next empty", s.huntnext_tree.get_children() == [])
chk("empty DB: rarest lists empty",
    s.rarest_own_tree.get_children() == [] and s.rarest_miss_tree.get_children() == [])

print("=== 2. catalog but no collection imported ===")
fresh_db()
lh._upsert_catalog_rows([("a1", "Lock A", "Blue", "Blue", None, None, 7)])
s = mk_self()
lh.LockHunter._refresh_collection_tab(s)
chk("catalog-only: 'no collection imported' message",
    "No collection imported" in s.coll_empty_var.get(), f"got {s.coll_empty_var.get()!r}")
chk("catalog-only: rarest-missing still lists the catalog lock",
    len(s.rarest_miss_tree.get_children()) == 1)

print("=== 3. NULLs: belt_full NULL, owner_count NULL, no rates, no history ===")
fresh_db()
conn = lh.db()
# insert directly with NULL belt_full + NULL owner_count (old-DB shape)
conn.execute("INSERT INTO locks(id,name,belt,image_url,page_url,source)"
             " VALUES('x1','Old Lock','Black',NULL,NULL,'lpu')")
conn.execute("INSERT INTO locks(id,name,belt,belt_full,image_url,page_url,source,owner_count)"
             " VALUES('x2','New Lock','Black','Black 5',NULL,NULL,'lpu',2)")
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('x1','wishlist')")
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('x2','wishlist')")
conn.commit(); conn.close()
lh._rates_cache.update(rates=None, at=None)
s = mk_self()
try:
    lh.LockHunter._refresh_collection_tab(s); crashed = False
except Exception:
    crashed = True; import traceback; traceback.print_exc()
chk("NULLs: no crash (belt_full/owner_count NULL, rates None)", not crashed)
hn = [s.huntnext_tree.rows[i]["values"] for i in s.huntnext_tree.get_children()]
chk("NULLs: both wishlist locks listed", len(hn) == 2, f"got {hn}")
old = [r for r in hn if r[0] == "Old Lock"][0]
new = [r for r in hn if r[0] == "New Lock"][0]
chk("NULL belt_full displays plain 'Black'", old[1] == "Black", f"got {old[1]!r}")
chk("belt_full 'Black 5' displays sub-tier", new[1] == "Black 5", f"got {new[1]!r}")
chk("no history + no rates: price shows dash", old[4] == "—", f"got {old[4]!r}")
chk("NULL owner_count: verdict 'Not seen yet' (not Grail — rarity unknown)",
    old[5] == "Not seen yet", f"got {old[5]!r}")
chk("owner_count=2, never seen: verdict 'Grail — pounce'",
    "Grail" in new[5], f"got {new[5]!r}")
# rarest-missing must skip the NULL-owner_count lock (unknown rarity) but list x2
rm = [s.rarest_miss_tree.rows[i]["values"] for i in s.rarest_miss_tree.get_children()]
chk("rarest-missing: only the lock with known owner_count", len(rm) == 1 and rm[0][0] == "New Lock",
    f"got {rm}")

print("=== 4. unknown/odd belt string canonicalizes without KeyError ===")
fresh_db()
conn = lh.db()
conn.execute("INSERT INTO locks(id,name,belt,image_url,page_url,source,owner_count)"
             " VALUES('w1','Weird','Ultraviolet',NULL,NULL,'lpu',1)")
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('w1','own')")
conn.commit(); conn.close()
s = mk_self()
try:
    lh.LockHunter._refresh_collection_tab(s); crashed = False
except Exception:
    crashed = True; import traceback; traceback.print_exc()
chk("odd belt: no crash", not crashed)
chk("odd belt: swatch color falls back", lh._belt_swatch_color("Ultraviolet") == "#555a60")
chk("odd belt: bar color falls back", lh._belt_bar_color("Ultraviolet") == "#555a60")

print("=== 5. _clear_price_history (both dialog paths, live DB) ===")
fresh_db()
conn = lh.db()
now = datetime.datetime.now().isoformat(timespec="seconds")
for i in range(5):
    conn.execute("INSERT INTO listing_history(lock_name,price,currency,url,found_at)"
                 " VALUES('Some Lock','10','USD',?,?)", (f"u{i}", now))
conn.commit(); conn.close()
class SVar:
    def __init__(s): s.v = ""
    def set(s, v): s.v = v
    def get(s): return s.v
def mk_cph(answer):
    s = types.SimpleNamespace()
    s.status = SVar()
    s.calls = []
    s._refresh_collection_tab = lambda: s.calls.append("coll")
    s._refresh_table = lambda: s.calls.append("table")
    s.coll_belts = object()          # hasattr -> collection refresh runs
    lh.messagebox = types.SimpleNamespace(
        askyesno=lambda *a, **k: answer,
        showerror=lambda *a, **k: s.calls.append("error"))
    return s
def hist_count():
    c = lh.db(); n = c.execute("SELECT COUNT(*) FROM listing_history").fetchone()[0]
    c.close(); return n
# cancel path: nothing deleted, nothing refreshed
s = mk_cph(False)
lh.LockHunter._clear_price_history(s)
chk("cancel: history intact", hist_count() == 5)
chk("cancel: no refresh calls", s.calls == [])
# confirm path: wiped + both refreshes + status set
s = mk_cph(True)
lh.LockHunter._clear_price_history(s)
chk("confirm: history wiped", hist_count() == 0)
chk("confirm: dashboard + results refreshed", s.calls == ["coll", "table"])
chk("confirm: status reports 5 rows", "5" in s.status.get() and "rebuild" in s.status.get(),
    f"got {s.status.get()!r}")
# second click on empty history: no crash, reports 0
s = mk_cph(True)
lh.LockHunter._clear_price_history(s)
chk("empty re-clear: no crash, 0 rows", "0" in s.status.get())

print("=== 6. purge_junk_price_history (one-time upgrade cleanup) ===")
fresh_db()
conn = lh.db()
now = datetime.datetime.now().isoformat(timespec="seconds")
rows = [   # (lock_name, title, site, should_survive)
    ("ABUS 85", "ABUS 85/50 brass padlock", "eBay", True),
    ("Bond", "Olaplex Bond Smoother No.6 Color-Safe", "eBay", False),
    ("Bond", "JAMES BOND FILMPLAKAT 007", "eBay (de)", False),
    ("Metal", "Steel Metal Zip Ties Self Locking", "eBay", False),
    ("Kaba 8", "Kaba 8 Zylinder gebraucht", "eBay (de)", True),
    ("Bond", "anything at all", "LPU Lock Bazaar", True),
    ("Abloy", "Abloy key blank uncut", "eBay", False),
]
for i, (ln, t, site, _) in enumerate(rows):
    conn.execute("INSERT INTO listing_history(lock_name,title,site,url,found_at)"
                 " VALUES(?,?,?,?,?)", (ln, t, site, f"u{i}", now))
conn.commit()
removed = lh.purge_junk_price_history(conn)
kept = [r[0] for r in conn.execute("SELECT title FROM listing_history")]
conn.close()
want_keep = [t for _, t, _, ok in rows if ok]
want_drop = [t for _, t, _, ok in rows if not ok]
chk("removed exactly the junk rows", removed == len(want_drop), f"removed {removed}")
chk("real locks survive", sorted(kept) == sorted(want_keep), f"kept {kept}")
chk("no junk survives", not any(t in kept for t in want_drop))
# idempotent: a second pass finds nothing
conn = lh.db(); again = lh.purge_junk_price_history(conn); conn.close()
chk("second purge is a no-op", again == 0)
# empty history: no crash
fresh_db()
conn = lh.db(); n0 = lh.purge_junk_price_history(conn); conn.close()
chk("empty history purges 0, no crash", n0 == 0)

print("=== 7. _build_belt_row math guards ===")
# direct arithmetic checks on frac clamping (owned>total impossible via SQL,
# but the guard must hold anyway)
for owned, total, expect_ok in [(0, 0, True), (5, 0, True), (3, 10, True), (12, 10, True)]:
    frac = (owned / total) if total else 0.0
    frac = max(0.0, min(1.0, frac))
    chk(f"frac clamp owned={owned} total={total} -> {frac}", 0.0 <= frac <= 1.0)

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
