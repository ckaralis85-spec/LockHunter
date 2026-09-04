# -*- coding: utf-8 -*-
"""Compare an lpubelts.com CSV export against Lock Hunter's local database.

When the app's Owned/Wishlist totals disagree with the site's, the useful
question is not "how many" but "which ones", and that needs both lists side
by side. The site exports CSV; the app keeps sqlite. This puts them next to
each other and names every row that differs.

It reports three kinds of difference, and they have different causes:

  IN THE EXPORT, NOT IN THE DATABASE
      the app never stored it. Either the profile service returned a
      shorter list than the website holds (it has been seen lagging), or
      the import has not been run since the change.

  IN THE DATABASE, NOT IN THE EXPORT
      the app is holding something the site no longer lists — typically an
      entry LPU has since retired, or a stale import.

  STATUS DISAGREES
      the id is in both, filed differently. This one is worth knowing about:
      my_collection is keyed on lock_id with a single `status` column, and
      save_profile() writes `own` first and `wishlist` second, so a lock
      that LPU has flagged BOTH ways is stored as wishlist and vanishes
      from the owned count. LPU permits both flags at once; this table
      cannot.

Read-only — it opens the database, reads, and closes it.

Usage:
    python tools/csv_compare.py lpubeltsData.csv
    python tools/csv_compare.py owned.csv --status own
    python tools/csv_compare.py wish.csv  --status wishlist --out diff.txt
"""
import argparse
import csv
import io
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read_csv(path):
    """{id: (name, version, belt)} from an lpubelts export. The id column is
    required; everything else is for saying WHICH lock, not for matching."""
    out = {}
    with io.open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = None
            for k in row:
                if (k or "").strip().lower() == "id":
                    key = k
                    break
            if key is None:
                raise SystemExit("  that CSV has no 'id' column — is it an "
                                 "lpubelts.com export?")
            i = (row.get(key) or "").strip()
            if i:
                out[i] = ((row.get("name") or "").strip(),
                          (row.get("version") or "").strip(),
                          (row.get("belt") or "").strip())
    return out


def read_db(say):
    from lockhunter.paths import DB_PATH
    if not os.path.exists(DB_PATH):
        raise SystemExit("  no Lock Hunter database at %s" % DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    try:
        coll = {str(i): str(s or "") for i, s in
                conn.execute("SELECT lock_id, status FROM my_collection")}
        names = {str(i): str(n or "") for i, n in
                 conn.execute("SELECT id, name FROM locks")}
    finally:
        conn.close()
    say("  database : %d collection rows, %d locks cached"
        % (len(coll), len(names)))
    return coll, names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("--status", default="own", choices=("own", "wishlist"),
                    help="what the export represents (default: own)")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    lines = []
    def say(s=""):
        print(s)
        lines.append(s)

    say("Lock Hunter - LPU export vs the local database")
    say("=" * 70)
    exp = read_csv(args.csv_path)
    say("  export   : %d rows (%s)" % (len(exp), args.status))
    coll, names = read_db(say)

    db_ids = {i for i, s in coll.items() if s == args.status}
    say("  database holds %d marked '%s'" % (len(db_ids), args.status))
    say()

    def label(i):
        nm, ver, belt = exp.get(i, (names.get(i, ""), "", ""))
        bits = [nm or "(no name)"]
        if ver:
            bits.append("[%s]" % ver)
        if belt:
            bits.append("(%s)" % belt)
        return "  ".join(bits)

    missing = sorted(set(exp) - db_ids)
    say("-" * 70)
    say("IN THE EXPORT, NOT MARKED '%s' IN THE DATABASE: %d"
        % (args.status, len(missing)))
    say("-" * 70)
    if not missing:
        say("   none.")
    for i in missing:
        here = coll.get(i)
        note = ("  <-- the database has it as '%s' instead" % here) if here \
            else "  <-- not in the database at all"
        say("   %s   %s%s" % (i, label(i), note))

    extra = sorted(db_ids - set(exp))
    say()
    say("-" * 70)
    say("IN THE DATABASE, NOT IN THE EXPORT: %d" % len(extra))
    say("-" * 70)
    if not extra:
        say("   none.")
    for i in extra:
        say("   %s   %s" % (i, names.get(i, "(no name cached)")))

    crossed = sorted(i for i in set(exp) & set(coll) if coll[i] != args.status)
    say()
    say("-" * 70)
    say("FILED UNDER A DIFFERENT STATUS: %d" % len(crossed))
    say("-" * 70)
    if not crossed:
        say("   none.")
    else:
        say("   my_collection keys on lock_id with ONE status column, and")
        say("   save_profile() writes own first, wishlist second — so a lock")
        say("   LPU has flagged BOTH ways ends up stored as wishlist and")
        say("   disappears from the owned count. That is a real difference in")
        say("   what the two can represent, not a sync problem.")
        say()
    for i in crossed:
        say("   %s   %s   export='%s'  database='%s'"
            % (i, label(i), args.status, coll[i]))

    say()
    say("-" * 70)
    say("  export %d   database %d   difference %+d"
        % (len(exp), len(db_ids), len(db_ids) - len(exp)))
    say("-" * 70)
    if not missing and not extra and not crossed:
        say("  The two agree exactly.")
    else:
        say("  If rows are listed as 'not in the database at all', run")
        say("  \"Update profile\" in Lock Hunter and try again: the app only")
        say("  knows what the profile service returned on its last import,")
        say("  and that service has been seen returning a shorter list than")
        say("  the website holds.")

    if args.out:
        io.open(args.out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        print("\nSaved: %s" % os.path.abspath(args.out))


if __name__ == "__main__":
    main()
