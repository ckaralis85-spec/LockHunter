# -*- coding: utf-8 -*-
"""A lock LPU flags BOTH owned and wishlisted must survive the import.

Reported with screenshots: the import dialog said "Owned locks: 708,
Wishlist locks: 210" and the header underneath then read "Owned 706 ·
Wishlist 210". Nothing failed, nothing logged, and the CSV export from
lpubelts.com had 708 rows with no duplicates and no ids missing from the
catalog — every external explanation was eliminated before the code was
looked at.

The cause was in save_profile(). my_collection is keyed on lock_id, and it
wrote every owned id and then every wishlisted id with INSERT OR REPLACE, so
the second loop overwrote the first for anything on both lists. Two locks on
both lists = two owned rows silently relabelled.

The fix is a third status, 'both', rather than a second row per lock: the
Locks tab JOINs this table, and a row per lock+status would draw such a lock
twice. That trade is the reason every reader has to treat 'both' as a member
of each list, and these checks hold that line — a missed predicate would
under-count in exactly the way the original bug did.

Run: python tests/test_own_wish_overlap.py
"""
import os
import sqlite3
import sys
import tempfile

os.environ["HOME"] = tempfile.mkdtemp(prefix="lh-overlap-")

import _bootstrap                      # noqa: F401
import _paths                          # noqa: F401

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           ("  " + str(detail)) if not cond else ""))
    if not cond:
        FAILS.append(name)


from lockhunter.paths import APP_DIR                             # noqa: E402
from lockhunter.database import db, init_db                      # noqa: E402
from lockhunter.services.lpu_profile import save_profile         # noqa: E402

os.makedirs(APP_DIR, exist_ok=True)     # a fresh HOME has no ~/.lockhunter yet
init_db()

# Ferf's real shape: 708 owned, 210 wishlisted, 2 on both lists.
OWN = {"o%03d" % i for i in range(708)}
WISH = {"w%03d" % i for i in range(208)} | {"o000", "o001"}
BOTH = OWN & WISH
chk("the fixture reproduces the reported overlap",
    len(OWN) == 708 and len(WISH) == 210 and len(BOTH) == 2,
    "%d/%d/%d" % (len(OWN), len(WISH), len(BOTH)))

# One connection for all 916 rows: db() opens a new one each call, and a
# per-row call leaves them all open until GC — sqlite answers "database is
# locked" long before that.
conn = db()
try:
    conn.executemany("INSERT OR REPLACE INTO locks(id,name,belt) VALUES(?,?,?)",
                     [(i, "Name " + i, "Green") for i in sorted(OWN | WISH)])
    conn.commit()
finally:
    conn.close()

save_profile("TESTUID", OWN, WISH)

conn = db()
try:
    rows = {str(i): str(s) for i, s in
            conn.execute("SELECT lock_id, status FROM my_collection")}
    n_own = conn.execute("SELECT COUNT(*) FROM my_collection WHERE"
                         " status IN ('own','both')").fetchone()[0]
    n_wish = conn.execute("SELECT COUNT(*) FROM my_collection WHERE"
                          " status IN ('wishlist','both')").fetchone()[0]
    n_both = conn.execute("SELECT COUNT(*) FROM my_collection WHERE"
                          " status='both'").fetchone()[0]
finally:
    conn.close()

# --- the counts the user reads -------------------------------------------
chk("the owned count matches what the import reported", n_own == 708, n_own)
chk("the wishlist count matches what the import reported", n_wish == 210, n_wish)
chk("the overlap is stored as 'both'", n_both == 2, n_both)
chk("one row per lock, not one per lock+status",
    len(rows) == len(OWN | WISH) == 916, "%d rows" % len(rows))

# --- the two that used to disappear --------------------------------------
for i in sorted(BOTH):
    chk("%s is not silently relabelled 'wishlist'" % i,
        rows.get(i) == "both", rows.get(i))

# --- the header, which is where it was noticed ---------------------------
conn = db()
try:
    hdr_own = conn.execute("SELECT COUNT(*) FROM my_collection WHERE"
                           " status IN ('own','both')").fetchone()[0]
finally:
    conn.close()
chk("the header total equals the imported owned count", hdr_own == len(OWN),
    "%d vs %d" % (hdr_own, len(OWN)))

# --- no reader may still use exact equality -------------------------------
import glob                                                      # noqa: E402
import re                                                        # noqa: E402
bad = []
for f in ([os.path.join(_paths.REPO_ROOT, "lock_hunter.py")]
          + glob.glob(os.path.join(_paths.REPO_ROOT, "lockhunter", "**", "*.py"),
                      recursive=True)):
    src = open(f, encoding="utf-8", errors="replace").read()
    for m in re.finditer(r"status\s*=\s*'(own|wishlist)'", src):
        bad.append("%s: %s" % (os.path.basename(f), m.group(0)))
    for m in re.finditer(r'status\s*==\s*"(own|wishlist)"(?!\s*,)', src):
        bad.append("%s: %s" % (os.path.basename(f), m.group(0)))
chk("no query or comparison still tests status by exact equality",
    not bad, bad[:4])

# --- the phone must receive it in both lists ------------------------------
# The phone gets two flat lists, so a 'both' lock has to appear in each. It
# is one row here only because of the JOIN; that is an internal detail and
# must not travel.
from lockhunter.phone.api import _phone_collection               # noqa: E402
payload = _phone_collection()
p_own = set(payload.get("own") or [])
p_wish = set(payload.get("wishlist") or payload.get("wish") or [])
chk("the phone is sent every owned lock", len(p_own) == 708, len(p_own))
chk("the phone is sent every wishlisted lock", len(p_wish) == 210, len(p_wish))
chk("a both-flagged lock reaches the phone in BOTH lists",
    all(i in p_own and i in p_wish for i in BOTH),
    [(i, i in p_own, i in p_wish) for i in sorted(BOTH)])

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
