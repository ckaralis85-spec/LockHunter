"""v8.0.2: the two Compare views on the DESKTOP, driven through the real
_compare_worker, _render_compare and the export path against a live SQLite DB.

Ferf: "One for comparing that person's owned lock to your wishlist. Another
that compares that persons owned locks to locks not owned by you. Have the
ability to toggle it post compare without rerunning."

The load-bearing property is the last clause. _compare_worker used to compute
`own & my_wish` and discard everything else, so the wide view was not a filter
of anything held — it was data already thrown away, and switching to it would
have meant reading their profile from LPU again. These checks pin that the
worker keeps the whole set, that the toggle is a pure redraw, and that the
export follows whatever is on screen.

Run: python tests/test_compare_modes.py
"""
import io
import os
import sqlite3
import sys
import tempfile
import types

import _bootstrap                      # noqa: F401  (stub tkinter + sys.path)
import lock_hunter as lh

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


# --------------------------------------------------------------- fake widgets
class Var:
    def __init__(self, v=""):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


class Tree:
    def __init__(self):
        self.rows = {}
        self._n = 0
        self.heads = {}

    def get_children(self, *a):
        return list(self.rows.keys())

    def delete(self, i):
        self.rows.pop(i, None)

    def insert(self, parent, idx, values=None, tags=None):
        self._n += 1
        iid = "I%d" % self._n
        self.rows[iid] = {"values": tuple(values or ()),
                          "tags": tuple(tags or ())}
        return iid

    def heading(self, col, text=None, **k):
        if text is not None:
            self.heads[col] = text

    def tag_configure(self, *a, **k):
        pass


def bind(obj, *names):
    for n in names:
        setattr(obj, n, types.MethodType(getattr(lh.LockHunter, n), obj))


# ------------------------------------------------------------------ temp DB
tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp
lh.DB_PATH = os.path.join(tmp, "t.db")
lh.LOG_PATH = os.path.join(tmp, "t.log")
lh.CFG_PATH = os.path.join(tmp, "c.json")
lh.IMG_DIR = os.path.join(tmp, "img")
lh.init_db()

# own1  I own, they own          -> NEITHER view (already mine)
# wish1 on my wishlist, they own -> BOTH views
# only1 they own, I neither      -> wide view only
# only2 same
# own2  I own, on THEIR wishlist -> the "you" group, both views
# ghost they own, NOT in my catalog -> dropped by _compare_display_row
CATALOG = ["own1", "own2", "wish1", "wish2", "only1", "only2"]
conn = sqlite3.connect(lh.DB_PATH)
for lid in CATALOG:
    conn.execute("INSERT OR REPLACE INTO locks(id, name, belt, image_url, "
                 "page_url, source, belt_full) VALUES (?,?,?,?,?,?,?)",
                 (lid, lid.upper(), "Black", "",
                  "https://lpubelts.com/locks/%s.html" % lid, "t", "Black 2"))
for lid in ("own1", "own2"):
    conn.execute("INSERT OR REPLACE INTO my_collection VALUES (?,'own')", (lid,))
for lid in ("wish1", "wish2"):
    conn.execute("INSERT OR REPLACE INTO my_collection VALUES (?,'wishlist')",
                 (lid,))
conn.commit()
conn.close()

THEIR_OWN = {"own1", "wish1", "only1", "only2", "ghost"}
THEIR_WISH = {"own2"}

READS = {"n": 0}


def fake_import(url, cb, other=False):
    READS["n"] += 1
    return set(THEIR_OWN), set(THEIR_WISH), "OTHERUID"


lh.import_lpu_profile = fake_import

print("== the worker keeps the WHOLE set, not just the wishlist hits ==")
worker = types.SimpleNamespace()
worker.q = types.SimpleNamespace(items=[])
worker.q.put = worker.q.items.append
bind(worker, "_compare_worker")
worker._compare_worker("https://lpubelts.com/#/profile/OTHERUID12?name=Bob")

kinds = [k for k, _ in worker.q.items]
chk("the worker produced results", "compare_results" in kinds, kinds)
who, their_total, their_wish_total, rows = [
    v for k, v in worker.q.items if k == "compare_results"][0]
chk("it read their profile exactly once", READS["n"] == 1, READS)
chk("the name from ?name= is used", who == "Bob", who)

they = sorted(r[0] for r in rows if r[3] == "they")
you = sorted(r[0] for r in rows if r[3] == "you")
chk("every lock of theirs I don't own is kept",
    they == ["ONLY1", "ONLY2", "WISH1"], they)
chk("...a lock I ALREADY own is not among them", "OWN1" not in they, they)
chk("...one not in my catalog is DROPPED, as before", "ghost" not in
    [r[0] for r in rows], [r[0] for r in rows])
chk("my side of the trade is unchanged", you == ["OWN2"], you)
chk("every row carries the wishlist flag", all(len(r) == 5 for r in rows),
    [len(r) for r in rows])
flags = {r[0]: r[4] for r in rows if r[3] == "they"}
chk("...and only the wishlist lock is flagged",
    flags == {"WISH1": True, "ONLY1": False, "ONLY2": False}, flags)

print()
print("== switching view is a REDRAW, never a re-run ==")
ui = types.SimpleNamespace()
ui.compare_tree = Tree()
ui.compare_who_var = Var()
ui.compare_count_var = Var()
ui.cfg = {}
ui._compare_rows = list(rows)
ui._compare_who = who
ui._compare_total = their_total
ui._compare_sort = ("name", False)
ui._compare_mode = "wish"
ui.compare_mode_var = Var("wish")
bind(ui, "_render_compare", "_compare_visible_rows", "_compare_table_rows",
     "_update_compare_sort_indicator")

before = READS["n"]
ui._render_compare()
head_rows = [r["values"][0] for r in ui.compare_tree.rows.values()
             if "grp" in r["tags"]]
body_rows = [r["values"][0].strip() for r in ui.compare_tree.rows.values()
             if "grp" not in r["tags"]]
chk("wishlist view lists only the wishlist hit + my side",
    body_rows == ["WISH1", "OWN2"], body_rows)
chk("...headed 'on your wishlist'", "on your wishlist" in head_rows[0],
    head_rows)
chk("...and the summary reads as a trade check",
    "they have 1 lock(s) you want" in ui.compare_who_var.get(),
    ui.compare_who_var.get())

ui._compare_mode = "notmine"
ui._render_compare()
head_rows = [r["values"][0] for r in ui.compare_tree.rows.values()
             if "grp" in r["tags"]]
body_rows = [r["values"][0].strip() for r in ui.compare_tree.rows.values()
             if "grp" not in r["tags"]]
chk("wide view lists every lock of theirs I don't own + my side",
    body_rows == ["ONLY1", "ONLY2", "WISH1", "OWN2"], body_rows)
chk("...headed \"that you don't own\"", "that you don't own" in head_rows[0],
    head_rows)
chk("...my side survives the toggle, per Ferf: always show it",
    "YOU HAVE" in head_rows[1] and "OWN2" in body_rows, head_rows)
chk("...and the summary counts the wider set",
    "owns 3 lock(s) you don't have" in ui.compare_who_var.get(),
    ui.compare_who_var.get())
chk("NEITHER redraw went back to LPU", READS["n"] == before, READS)

print()
print("== the export follows the view you are looking at ==")
ui._compare_mode = "wish"
h1, d1 = ui._compare_table_rows()
ui._compare_mode = "notmine"
h2, d2 = ui._compare_table_rows()
chk("wishlist view exports 2 rows", len(d1) == 2, d1)
chk("wide view exports 4", len(d2) == 4, d2)
chk("...the header names the wishlist column",
    h2[-1] == "On my wishlist", h2)
chk("...and the wide export marks which ones you actually want",
    [r[-1] for r in d2] == ["", "", "yes", ""], d2)
chk("...'Who has it' still names them, not 'You', for their rows",
    d1[0][2] == "Bob" and d1[1][2] == "You", d1)

print()
print("== the view name is validated, not trusted ==")
chk("an unknown stored mode falls back", lh._compare_mode_ok("nonsense") ==
    lh.COMPARE_MODE_DEFAULT, lh._compare_mode_ok("nonsense"))
chk("...and both real ones survive",
    [lh._compare_mode_ok(m) for m in lh.COMPARE_MODES] ==
    list(lh.COMPARE_MODES))
chk("the filter never drops a 'you' row",
    len(lh._compare_filter([("A", "", "", "you", False)], "wish")) == 1)

print()
print("== a big collection does not blow SQLite's parameter cap ==")
# 1200 ids: over the 999-parameter limit older SQLite builds enforce, which
# one un-chunked IN(...) would hit for exactly the big collectors this view
# is most useful on.
BIG = {"big%04d" % i for i in range(1200)}
conn = sqlite3.connect(lh.DB_PATH)
conn.executemany("INSERT OR REPLACE INTO locks(id, name, belt, image_url, "
                 "page_url, source, belt_full) VALUES (?,?,?,?,?,?,?)",
                 [(lid, lid, "White", "", "https://lpubelts.com/locks/%s.html"
                   % lid, "t", "White") for lid in BIG])
conn.commit()
conn.close()
THEIR_OWN = set(BIG)
THEIR_WISH = set()
big = types.SimpleNamespace()
big.q = types.SimpleNamespace(items=[])
big.q.put = big.q.items.append
bind(big, "_compare_worker")
try:
    big._compare_worker("https://lpubelts.com/#/profile/BIGWHALE12?name=Whale")
    errs = [v for k, v in big.q.items if k == "compare_error"]
    got = [v for k, v in big.q.items if k == "compare_results"]
    chk("1200 owned locks compare without an OperationalError", not errs, errs)
    chk("...and all 1200 come back", got and len(got[0][3]) == 1200,
        len(got[0][3]) if got else None)
except sqlite3.OperationalError as ex:
    chk("1200 owned locks compare without an OperationalError", False, str(ex))

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
