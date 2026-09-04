# -*- coding: utf-8 -*-
"""tools/csv_compare.py — naming the locks behind a count mismatch.

"lpubelts says 708, Lock Hunter says 706" is not answerable by counting
harder. Every hypothesis worth testing — duplicate ids, ids the catalog
dropped, locks flagged both owned and wishlisted — is a question about WHICH
rows, and answering it needs the two lists side by side.

The three differences this reports have three different causes, and the
checks below exist to keep them apart, because conflating them is what sends
someone hunting for a sync bug that is really a schema limit:

    missing   the app never stored it
    extra     the app holds something the site no longer lists
    crossed   both have it, filed differently — my_collection keys on
              lock_id with ONE status column and save_profile() writes own
              first, wishlist second, so a lock LPU flags BOTH ways is
              stored as wishlist and drops out of the owned count

Run: python tests/test_csv_compare.py
"""
import io
import os
import runpy
import sqlite3
import sys
import tempfile

os.environ["HOME"] = tempfile.mkdtemp(prefix="lh-csvcmp-")

import _bootstrap                      # noqa: F401
import _paths

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           ("  " + str(detail)) if not cond else ""))
    if not cond:
        FAILS.append(name)


TOOL = os.path.join(_paths.REPO_ROOT, "tools", "csv_compare.py")
chk("the tool is present", os.path.exists(TOOL), TOOL)

# --- a database and an export that differ in all three ways ---------------
SHARED = ["s%03d" % i for i in range(5)]
ONLY_CSV = "onlycsv1"        # exported, never stored
ONLY_DB = "onlydb01"         # stored, no longer exported
CROSSED = "crossed1"         # owned on LPU, wishlist here

app_dir = os.path.join(os.environ["HOME"], ".lockhunter")
os.makedirs(app_dir, exist_ok=True)
con = sqlite3.connect(os.path.join(app_dir, "lockhunter.db"))
con.execute("CREATE TABLE locks(id TEXT PRIMARY KEY, name TEXT, belt TEXT,"
            " image_url TEXT, page_url TEXT, source TEXT, belt_full TEXT)")
con.execute("CREATE TABLE my_collection(lock_id TEXT PRIMARY KEY, status TEXT)")
for i in SHARED + [ONLY_DB, CROSSED]:
    con.execute("INSERT OR REPLACE INTO locks VALUES(?,?,?,?,?,?,?)",
                (i, "Name " + i, "", "", "", "", ""))
    con.execute("INSERT OR REPLACE INTO my_collection VALUES(?,?)",
                (i, "wishlist" if i == CROSSED else "own"))
con.commit()
con.close()

csv_path = os.path.join(os.environ["HOME"], "export.csv")
with io.open(csv_path, "w", encoding="utf-8") as f:
    f.write("id,name,version,belt,notes\n")
    for i in SHARED:
        f.write('%s,"Shared %s",,Green,\n' % (i, i))
    f.write('%s,"Only In The Export","5 pins",Blue,\n' % ONLY_CSV)
    f.write('%s,"Owned And Wishlisted",,Purple,\n' % CROSSED)

out = os.path.join(os.environ["HOME"], "report.txt")
sys.argv = ["csv_compare.py", csv_path, "--status", "own", "--out", out]
_so, sys.stdout = sys.stdout, io.StringIO()
try:
    runpy.run_path(TOOL, run_name="__main__")
finally:
    sys.stdout = _so
rep = io.open(out, encoding="utf-8").read()

chk("it counts both sides", "export   : 7 rows" in rep and "holds 6 marked 'own'" in rep,
    [l for l in rep.splitlines() if "export" in l or "marked" in l][:2])

# missing — and it must say WHY it is missing, not merely that it is
chk("a row only in the export is named",
    ONLY_CSV in rep and "Only In The Export" in rep)
chk("...and marked as absent from the database entirely",
    any(ONLY_CSV in l and "not in the database at all" in l
        for l in rep.splitlines()),
    [l for l in rep.splitlines() if ONLY_CSV in l])
chk("...carrying the version, so twins can be told apart",
    any(ONLY_CSV in l and "5 pins" in l for l in rep.splitlines()))

# extra
chk("a row only in the database is named",
    any(ONLY_DB in l for l in rep.split("NOT IN THE EXPORT")[1].splitlines()[:6]),
    [l for l in rep.splitlines() if ONLY_DB in l])

# crossed — the one that is a schema limit rather than a sync problem
chk("a lock filed under the other status is reported separately",
    "FILED UNDER A DIFFERENT STATUS: 1" in rep,
    [l for l in rep.splitlines() if "DIFFERENT STATUS" in l])
chk("...and named with both statuses shown",
    any(CROSSED in l and "export='own'" in l and "database='wishlist'" in l
        for l in rep.splitlines()),
    [l for l in rep.splitlines() if CROSSED in l])
chk("...and explained as the single-status column, not a sync failure",
    "ONE status column" in rep and "save_profile" in rep)
chk("a crossed lock is NOT also called 'not in the database at all'",
    not any(CROSSED in l and "not in the database at all" in l
            for l in rep.splitlines()),
    [l for l in rep.splitlines() if CROSSED in l])

chk("the headline difference is signed and matches the two counts",
    "export 7   database 6   difference -1" in rep,
    [l for l in rep.splitlines() if "difference" in l])

# --- identical lists must produce a clean verdict, not a shrug ------------
csv2 = os.path.join(os.environ["HOME"], "same.csv")
with io.open(csv2, "w", encoding="utf-8") as f:
    f.write("id,name,version,belt,notes\n")
    for i in SHARED + [ONLY_DB]:
        f.write('%s,"Name %s",,Green,\n' % (i, i))
out2 = out + "2"
sys.argv = ["csv_compare.py", csv2, "--status", "own", "--out", out2]
_so, sys.stdout = sys.stdout, io.StringIO()
try:
    runpy.run_path(TOOL, run_name="__main__")
finally:
    sys.stdout = _so
same = io.open(out2, encoding="utf-8").read()
chk("matching lists are reported as matching",
    "The two agree exactly." in same and same.count("   none.") == 3, same[-300:])

# --- it must never write to the collection it is reporting on -------------
con = sqlite3.connect(os.path.join(app_dir, "lockhunter.db"))
n = con.execute("SELECT COUNT(*) FROM my_collection").fetchone()[0]
con.close()
chk("the database is untouched — this tool only reads", n == 7, n)

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
