"""Tests for PRIORITY locks: the right-click toggle on the Locks tab, the
"My priorities" view, hunting them as a batch, and the blue/top-of-table
treatment in the results.

Runs the REAL storage helpers and the REAL _batch_hunt_names against a live
SQLite DB, plus the real _refresh_table ordering with fake widgets."""
import os
import re
import sys
import tempfile
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "stubs"))
import lock_hunter as lh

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
lh._upsert_catalog_rows([
    ("a1", "Abloy PL341", "Black", "Black 2", None, None, 4),
    ("a2", "ABUS 83/45", "Blue", "Blue", None, None, 30),
    ("a3", "Medeco Biaxial", "Purple", "Purple", None, None, 12),
    ("a4", "Kaba 8", "Green", "Green", None, None, 20),
])
conn = lh.db()
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('a2','own')")
conn.execute("INSERT INTO my_collection(lock_id,status) VALUES('a3','wishlist')")
conn.commit()
conn.close()

print("=== schema ===")
c = lh.db()
cols = [r[1] for r in c.execute("PRAGMA table_info(priority_locks)")]
c.close()
chk("priority_locks table exists", set(cols) == {"lock_id", "added_at"}, str(cols))

print("=== mark / unmark ===")
chk("nothing is a priority to begin with", lh.priority_lock_ids() == set())
chk("marking two returns 2", lh.set_priority_locks(["a1", "a3"], True) == 2)
chk("both are stored", lh.priority_lock_ids() == {"a1", "a3"})
chk("marking again is a no-op", lh.set_priority_locks(["a1"], True) == 0)
chk("unmarking one returns 1", lh.set_priority_locks(["a1"], False) == 1)
chk("only the other remains", lh.priority_lock_ids() == {"a3"})
chk("unmarking a non-priority is a no-op",
    lh.set_priority_locks(["a4"], False) == 0)
chk("empty input is safe", lh.set_priority_locks([], True) == 0)
chk("priority is INDEPENDENT of owned/wishlist",
    lh.set_priority_locks(["a2"], True) == 1 and
    lh.priority_lock_ids() == {"a2", "a3"})
chk("names come back folded for result matching",
    lh.priority_lock_names() == {lh._fold("ABUS 83/45"), lh._fold("Medeco Biaxial")},
    str(lh.priority_lock_names()))

print("=== the 'My priorities' view ===")
q = ("SELECT locks.name FROM locks WHERE 1=1"
     " AND EXISTS(SELECT 1 FROM priority_locks p WHERE p.lock_id=locks.id)"
     " ORDER BY locks.name")
c = lh.db()
names = [r[0] for r in c.execute(q)]
c.close()
chk("view lists exactly the priorities", names == ["ABUS 83/45", "Medeco Biaxial"],
    str(names))


class Var:
    def __init__(s, v=""): s.v = v
    def get(s): return s.v
    def set(s, v): s.v = v


class FakeTree:
    def __init__(s): s.children = []; s.sel = []
    def get_children(s, *a): return list(s.children)
    def selection(s): return list(s.sel)


def mk(mode="All locks"):
    s = types.SimpleNamespace()
    s.locks_tree = FakeTree()
    s._locks_names = {}
    s.locks_show_var = Var(mode)
    s.locks_belt_var = Var("All belts")
    s.locks_find_var = Var("")
    s._owned_lock_names = lambda: lh.LockHunter._owned_lock_names(s)
    return s


def fill(s, names):
    for i, n in enumerate(names):
        s.locks_tree.children.append(f"I{i}")
        s._locks_names[f"I{i}"] = n


print("=== 'Hunt these locks' on the priorities view ===")
s = mk("My priorities")
fill(s, ["ABUS 83/45", "Medeco Biaxial"])      # ABUS 83/45 is OWNED
got, desc = lh.LockHunter._batch_hunt_names(s)
chk("hunts every priority, owned included",
    got == ["ABUS 83/45", "Medeco Biaxial"], f"got {got}")
chk("description doesn't claim it skipped anything", "already own" not in desc, desc)
# a normal view still skips owned locks
s = mk("All locks")
fill(s, ["ABUS 83/45", "Medeco Biaxial"])
got2, desc2 = lh.LockHunter._batch_hunt_names(s)
chk("the ordinary view still skips owned locks", got2 == ["Medeco Biaxial"],
    f"got {got2}")

print("=== results: priority rows are blue and float to the top ===")
conn = lh.db()
rows = [("Kaba 8", "Kaba 8 Zylinder", "eBay", "u1"),
        ("Abloy PL341", "Abloy PL341 padlock", "eBay", "u2"),
        ("Medeco Biaxial", "Medeco Biaxial mortise cylinder", "eBay", "u3"),
        ("ABUS 83/45", "ABUS 83/45 Vorhangschloss", "Catawiki", "u4")]
for ln, t, site, u in rows:
    conn.execute("INSERT INTO listings(lock_name,title,price,currency,site,"
                 "url,found_at) VALUES(?,?,?,?,?,?,datetime('now'))",
                 (ln, t, "10", "EUR", site, u))
conn.commit()
conn.close()


class Tree:
    def __init__(s): s.rows = {}; s._n = 0; s.cfg = {}
    def get_children(s, *a): return list(s.rows.keys())
    def delete(s, i): s.rows.pop(i, None)
    def insert(s, p, idx, values=None, tags=None):
        s._n += 1
        iid = f"R{s._n}"
        s.rows[iid] = {"values": tuple(values or ()), "tags": tuple(tags or ())}
        return iid
    def tag_configure(s, n, **kw): s.cfg[n] = kw
    def heading(s, *a, **k): pass
    def selection(s): return []


class Menu:
    def __init__(s): s.items = []
    def delete(s, a, b=None): s.items = []
    def add_command(s, label=None, foreground=None, command=None, **kw):
        s.items.append((label, foreground))


def mk_results():
    s = types.SimpleNamespace()
    for a in dir(lh.LockHunter):
        if a.startswith("C_"):
            setattr(s, a, getattr(lh.LockHunter, a))
    s.tree = Tree()
    s.filter_var = Var(""); s.shipto_var = Var(False); s.pickup_var = Var(False)
    s.lockonly_var = Var(True); s.usd_var = Var(False)
    s.price_min_var = Var(""); s.price_max_var = Var("")
    s.site_filter_var = Var("All sites"); s.site_filter_menu = Menu()
    s._site_menu_state = None; s._broken_site_cache = lambda: {}
    s._rebuild_site_menu = lambda ch, br: lh.LockHunter._rebuild_site_menu(s, ch, br)
    s.results_count_var = Var("")
    s._sort_col = None; s._sort_rev = False
    s._ensure_rates_async = lambda *a, **k: None
    s.translate_var = Var(False)
    s._display_title = lambda t: lh.LockHunter._display_title(s, t)
    s._maybe_translate_async = lambda: None
    s._priority_names = None
    s._priority_name_set = lambda: lh.LockHunter._priority_name_set(s)
    s._row_urls = {}; s._row_images = {}; s._lpu_img_by_name = {}
    s._visible_titles = []
    return s


s = mk_results()
lh.LockHunter._refresh_table(s)
out = [s.tree.rows[i] for i in s.tree.get_children()]
names = [r["values"][1] for r in out]
chk("all four rows render", len(out) == 4, str(names))
chk("the two priorities are the first two rows",
    set(names[:2]) == {"ABUS 83/45", "Medeco Biaxial"}, str(names))
pri_tagged = [r["values"][1] for r in out if "priority" in r["tags"]]
chk("exactly the priorities carry the blue tag",
    set(pri_tagged) == {"ABUS 83/45", "Medeco Biaxial"}, str(pri_tagged))
# the tag itself is configured in _build_search_tab (not on every refresh),
# so it is asserted against a REAL Tk widget in ui_test.py; here just confirm
# the wiring exists in the source
import inspect  # noqa: E402
_src = inspect.getsource(lh.LockHunter._build_search_tab)
chk("results tree configures a blue 'priority' tag",
    'tag_configure("priority"' in _src and "C_PRIORITY" in _src)
chk("non-priority rows are not tagged blue",
    all("priority" not in r["tags"] for r in out
        if r["values"][1] not in ("ABUS 83/45", "Medeco Biaxial")))

print("=== a column sort still sorts, priorities still lead ===")
s2 = mk_results(); s2._sort_col = "lock"; s2._sort_rev = False
lh.LockHunter._refresh_table(s2)
n2 = [r["values"][1] for r in (s2.tree.rows[i] for i in s2.tree.get_children())]
chk("priorities lead even when sorted by Lock",
    set(n2[:2]) == {"ABUS 83/45", "Medeco Biaxial"}, str(n2))
chk("…and each group is itself sorted",
    n2[0] == "ABUS 83/45" and n2[2] < n2[3], str(n2))

print("=== no priorities -> ordinary behaviour ===")
lh.set_priority_locks(["a2", "a3"], False)
s3 = mk_results()
lh.LockHunter._refresh_table(s3)
out3 = [s3.tree.rows[i] for i in s3.tree.get_children()]
chk("nothing is blue once priorities are cleared",
    not any("priority" in r["tags"] for r in out3))
chk("all rows still shown", len(out3) == 4)

print("=== deleting a lock from the catalog leaves no dangling priority ===")
lh.set_priority_locks(["a1"], True)
c = lh.db()
c.execute("DELETE FROM locks WHERE id='a1'")
c.commit()
c.close()
chk("priority names simply omit the missing lock",
    lh.priority_lock_names() == set(), str(lh.priority_lock_names()))
chk("the id row survives until the next catalog sync",
    lh.priority_lock_ids() == {"a1"})
# ...and the next catalog write sweeps the orphan away, so it can't sit in the
# table forever invisible and un-unmarkable
lh._upsert_catalog_rows([("a2", "ABUS 83/45", "Blue", "Blue", None, None, 30)])
chk("a catalog sync purges the orphaned priority",
    lh.priority_lock_ids() == set(), str(lh.priority_lock_ids()))
# and it must NOT purge live ones
lh.set_priority_locks(["a2"], True)
lh._upsert_catalog_rows([("a2", "ABUS 83/45", "Blue", "Blue", None, None, 31)])
chk("a catalog sync keeps priorities whose lock still exists",
    lh.priority_lock_ids() == {"a2"}, str(lh.priority_lock_ids()))
lh.set_priority_locks(["a2"], False)

print("=== a name repeated across belts marks/clears together ===")
# the LPU catalog legitimately repeats a name on two belts; listings carry a
# NAME, so marking one id and not its twin would make the Locks tab (star by
# id) and the results (blue by name) disagree
lh._upsert_catalog_rows([
    ("d1", "Twin Lock", "Green", "Green", None, None, 5),
    ("d2", "Twin Lock", "Brown", "Brown", None, None, 5)])
chk("marking one twin marks both ids", lh.set_priority_locks(["d1"], True) == 2)
chk("both ids stored", lh.priority_lock_ids() == {"d1", "d2"},
    str(lh.priority_lock_ids()))
chk("unmarking one twin clears both", lh.set_priority_locks(["d2"], False) == 2)
chk("nothing left", lh.priority_lock_ids() == set())

print("=== a failed write is reported as a FAILURE, not as 'already done' ===")
_real_db = lh.db
def _boom():
    raise lh.sqlite3.OperationalError("database is locked")
lh.db = _boom
try:
    chk("set_priority_locks returns None when the DB can't be opened",
        lh.set_priority_locks(["a2"], True) is None)
    chk("priority_lock_names returns None (not an empty set) on failure",
        lh.priority_lock_names() is None)
finally:
    lh.db = _real_db
chk("and it recovers once the DB is back", lh.priority_lock_names() == set(),
    str(lh.priority_lock_names()))

print("=== _priority_name_set never caches a read failure ===")
sp = types.SimpleNamespace()
sp._priority_name_set = lambda: lh.LockHunter._priority_name_set(sp)
sp._priority_names = None
lh.db = _boom
try:
    chk("a failed read yields an empty set", sp._priority_name_set() == set())
    chk("…and is NOT cached", sp._priority_names is None)
finally:
    lh.db = _real_db
lh.set_priority_locks(["a2"], True)
chk("the next read succeeds and IS cached",
    sp._priority_name_set() == {lh._fold("ABUS 83/45")} and
    sp._priority_names == {lh._fold("ABUS 83/45")})
lh.set_priority_locks(["a2"], False)

print("=== hand-added custom locks (not in the LPU catalog) ===")
c = lh.db()
_before = [r[0] for r in c.execute("SELECT name FROM locks ORDER BY name")]
c.close()
chk("nothing custom to start with", lh.custom_lock_rows() == [])
chk("adding one reports it", lh.add_custom_lock("Bramah Rim") == ("added", "Bramah Rim"))
chk("it is stored under a unicode-safe key",
    lh.custom_lock_rows() == [(lh._pkey("Bramah Rim"), "Bramah Rim")],
    str(lh.custom_lock_rows()))
chk("adding it again is a no-op, not a duplicate",
    lh.add_custom_lock("  bramah   rim ")[0] == "exists"
    and len(lh.custom_lock_rows()) == 1, str(lh.custom_lock_rows()))
chk("blank input is rejected", lh.add_custom_lock("   ")[0] == "empty")
chk("punctuation-only input is rejected", lh.add_custom_lock("!!!")[0] == "empty")
# THE key promise: custom locks never touch the catalog
c = lh.db()
_after = [r[0] for r in c.execute("SELECT name FROM locks ORDER BY name")]
c.close()
chk("the LPU catalog is untouched (no skewed belt counts / percentages)",
    _after == _before, str(_after))
# a name that IS in the catalog prioritises the real lock instead
chk("a catalog name is redirected to the real lock",
    lh.add_custom_lock("abus 83/45") == ("catalog", "ABUS 83/45"))
chk("…and no look-alike was created", len(lh.custom_lock_rows()) == 1)
chk("…and the caller can find the real ids",
    lh.catalog_ids_for_name("ABUS 83/45") == ["a2"],
    str(lh.catalog_ids_for_name("ABUS 83/45")))

print("=== custom locks behave like any other priority ===")
chk("it appears as a synthetic priority id",
    lh.CUSTOM_ID_PREFIX + lh._fold("Bramah Rim") in lh.priority_lock_ids(),
    str(lh.priority_lock_ids()))
chk("its folded name is in the results-highlight set",
    lh._fold("Bramah Rim") in lh.priority_lock_names(),
    str(lh.priority_lock_names()))
# results rows for it turn blue and float to the top
conn = lh.db()
conn.execute("INSERT INTO listings(lock_name,title,price,currency,site,url,"
             "found_at) VALUES('Bramah Rim','Bramah rim lock brass','40','GBP',"
             "'eBay','ub',datetime('now'))")
conn.commit(); conn.close()
s4 = mk_results()
lh.LockHunter._refresh_table(s4)
out4 = [s4.tree.rows[i] for i in s4.tree.get_children()]
chk("the custom lock's listing is the first row",
    out4[0]["values"][1] == "Bramah Rim", str([r["values"][1] for r in out4]))
chk("…and it is tagged blue", "priority" in out4[0]["tags"], str(out4[0]["tags"]))

print("=== un-prioritising a custom lock deletes it ===")
cid = lh.CUSTOM_ID_PREFIX + lh._pkey("Bramah Rim")
chk("marking an existing custom lock again changes nothing",
    lh.set_priority_locks([cid], True) == 0)
chk("removing it reports one change", lh.set_priority_locks([cid], False) == 1)
chk("it is gone from storage", lh.custom_lock_rows() == [])
chk("…and out of the priority ids", cid not in lh.priority_lock_ids())
chk("…and out of the highlight set",
    lh._fold("Bramah Rim") not in lh.priority_lock_names())
chk("removing it twice is a no-op", lh.set_priority_locks([cid], False) == 0)

print("=== a mixed batch of real + custom ids ===")
lh.add_custom_lock("Bramah Rim")
cid = lh.CUSTOM_ID_PREFIX + lh._pkey("Bramah Rim")
lh.set_priority_locks(["a3"], True)          # Medeco Biaxial, a real lock
chk("both kinds are priorities",
    {cid, "a3"} <= lh.priority_lock_ids(), str(lh.priority_lock_ids()))
chk("one call clears both", lh.set_priority_locks([cid, "a3"], False) == 2)
chk("nothing left", lh.priority_lock_ids() == set(), str(lh.priority_lock_ids()))

print("=== non-Latin names are real lock names ===")
# _fold() flattens everything to ASCII, so it turns these into "" or collides
# them; the identity key must not.
chk("a Japanese name is accepted",
    lh.add_custom_lock("\u5357\u4eac\u9320") == ("added", "\u5357\u4eac\u9320"))
chk("a Cyrillic name is accepted",
    lh.add_custom_lock("\u041c\u0415\u0414\u0415\u041a\u041e")[0] == "added")
chk("two names that FOLD alike stay distinct",
    lh.add_custom_lock("\u30a2\u30d6\u30ed\u30a4 341")[0] == "added"
    and lh.add_custom_lock("\u0410\u0431\u043b\u043e\u0439 341")[0] == "added",
    str(lh.custom_lock_rows()))
chk("…and all four are stored", len(lh.custom_lock_rows()) == 4,
    str(len(lh.custom_lock_rows())))
_pn = lh.priority_lock_names()
chk("each non-Latin name is in the highlight set",
    all(lh._pkey(n) in _pn for n in ("\u5357\u4eac\u9320", "\u30a2\u30d6\u30ed\u30a4 341")),
    str(_pn))
chk("the empty fold is NOT in the highlight set (it would match everything)",
    "" not in _pn, str(_pn))
lh.remove_custom_locks([k for k, _n in lh.custom_lock_rows()])
chk("cleaned back to nothing", lh.custom_lock_rows() == [])

print("=== a custom lock is promoted when LPU catalogues it ===")
lh.add_custom_lock("Bramah Rim")
chk("Bramah Rim is still custom",
    lh.custom_lock_rows() == [(lh._pkey("Bramah Rim"), "Bramah Rim")])
lh._upsert_catalog_rows([("b9", "Bramah Rim", "Red", "Red", None, None, 2)])
chk("the custom entry is gone", lh.custom_lock_rows() == [],
    str(lh.custom_lock_rows()))
chk("…and the real catalog lock is now the priority",
    "b9" in lh.priority_lock_ids(), str(lh.priority_lock_ids()))
chk("…so both surfaces agree on one lock",
    lh.priority_lock_names() == {lh._fold("Bramah Rim"), lh._pkey("Bramah Rim")},
    str(lh.priority_lock_names()))
lh.set_priority_locks(["b9"], False)
c = lh.db(); c.execute("DELETE FROM locks WHERE id='b9'"); c.commit(); c.close()

print("=== a custom lock is never destroyed by a half-failed write ===")
lh.add_custom_lock("Bramah Rim")
_cid = lh.CUSTOM_ID_PREFIX + lh._pkey("Bramah Rim")
lh.set_priority_locks(["a3"], True)
# break the OTHER half of the write: the custom delete must not be left
# applied when the priority_locks write blows up
c = lh.db(); c.execute("ALTER TABLE priority_locks RENAME TO _pl_hidden")
c.commit(); c.close()
_res = lh.set_priority_locks([_cid, "a3"], False)
c = lh.db(); c.execute("ALTER TABLE _pl_hidden RENAME TO priority_locks")
c.commit(); c.close()
chk("the half-failed write reports failure", _res is None, str(_res))
chk("…and the custom lock survived it", lh.custom_lock_rows() != [],
    str(lh.custom_lock_rows()))
chk("…and the real priority survived too", "a3" in lh.priority_lock_ids(),
    str(lh.priority_lock_ids()))
lh.set_priority_locks([_cid, "a3"], False)
chk("once the DB is healthy both go", lh.custom_lock_rows() == []
    and lh.priority_lock_ids() == set(), str(lh.priority_lock_ids()))

print("=== a failed custom write is reported, not silently swallowed ===")
lh.db = _boom
try:
    chk("add_custom_lock returns None on a DB failure",
        lh.add_custom_lock("Whatever") == (None, ""))
    chk("remove_custom_locks returns None on a DB failure",
        lh.remove_custom_locks(["x"]) is None)
    chk("catalog_ids_for_name returns None (not []) on a DB failure",
        lh.catalog_ids_for_name("ABUS 83/45") is None)
    chk("set_priority_locks propagates that failure",
        lh.set_priority_locks([lh.CUSTOM_ID_PREFIX + "x"], False) is None)
finally:
    lh.db = _real_db

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
