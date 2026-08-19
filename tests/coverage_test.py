#!/usr/bin/env python3
"""Lock Hunter COVERAGE TEST — which locks return NOTHING under "Locks only"?

Drop this file (plus coverage_list.txt) into the folder that contains your
lock_hunter.py, then double-click "Run Coverage Test.bat" (or run
`python coverage_test.py`). No window opens; it prints progress and writes:

    coverage_report.xlsx   — one row per lock: raw matches found, how many
                             survive the "Locks only" filter, and the verdict.
                             The "ZERO under Locks only" sheet is the list
                             Ferf asked for.
    coverage_progress.json — resume file. Ctrl+C any time; running it again
                             continues where it stopped instead of starting
                             over. Delete it to restart from scratch.

It uses Lock Hunter's OWN engine — the same eBay probe, the same ~46
marketplace probes, the same Lock Bazaar feed, the same name expansion and
the same "Locks only" judgement (`_looks_like_lock_listing`) the app applies
in the results table — so a verdict here is exactly what the app would show.

Scope and honesty:
  - Searches run from YOUR internet connection at the app's own pace.
    Budget roughly 12–25 seconds per lock; the default 593-lock list is an
    overnight job. Progress and an ETA print as it goes.
  - "ZERO under Locks only" means: at the time you ran it, no site returned
    a listing for that lock (or its expanded variants) that the Locks-only
    filter accepts. Marketplaces churn — a Grail can appear tomorrow.
  - A lock whose every probe FAILED (no site answered at all) is reported as
    "no data (sites unreachable)", never as ZERO — a dead connection must
    not masquerade as a missing lock.
"""
import datetime
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import lock_hunter as lh
except Exception as ex:
    print("ERROR: couldn't import lock_hunter.py from this folder.")
    print("Put coverage_test.py NEXT TO lock_hunter.py and run it there.")
    print(f"({type(ex).__name__}: {ex})")
    sys.exit(1)

HERE = os.path.dirname(os.path.abspath(__file__))
LIST_PATH = os.path.join(HERE, "coverage_list.txt")
PROG_PATH = os.path.join(HERE, "coverage_progress.json")
OUT_PATH = os.path.join(HERE, "coverage_report.xlsx")


def _load_list():
    if not os.path.exists(LIST_PATH):
        print(f"ERROR: {os.path.basename(LIST_PATH)} not found next to this "
              f"script.")
        sys.exit(1)
    names, seen = [], set()
    with open(LIST_PATH, encoding="utf-8") as f:
        for line in f:
            n = line.strip()
            if not n or n.startswith("#"):
                continue
            k = lh._fold(n)
            if k not in seen:
                seen.add(k)
                names.append(n)
    return names


def _load_progress():
    try:
        with open(PROG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_progress(done):
    tmp = PROG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(done, f)
    os.replace(tmp, PROG_PATH)


def test_one(name):
    """Search ONE lock with the app's whole free stack and judge every result
    with the app's own Locks-only rule. Returns a result dict."""
    raw = 0
    lockish = 0
    sites_hit = set()
    probes_ok = 0
    probes_err = 0
    quiet = lambda _msg: None
    for term in lh._search_terms(name):
        origin = lh._origin_for_lock(term)
        # eBay (direct page probe, all domains the app uses for this origin)
        try:
            items = lh.search_ebay_direct(term, quiet, deep=False,
                                          origin=origin) or []
            probes_ok += 1
        except Exception:
            items = []
            probes_err += 1
        # the ~46 marketplaces
        try:
            probed = {}
            extra = lh.run_extra_marketplace_probes(term, quiet,
                                                    origin=origin,
                                                    probed=probed) or []
            probes_ok += sum(1 for _s, n in probed.items())
            items += extra
        except Exception:
            probes_err += 1
        # the LPU Lock Bazaar feed
        try:
            bz = lh.search_bazaar_direct(term, quiet) or []
            items += bz
            probes_ok += 1
        except Exception:
            probes_err += 1
        for it in items:
            title = str(it.get("title") or "")
            site = str(it.get("site") or "")
            raw += 1
            if lh._looks_like_lock_listing(term, title, site):
                lockish += 1
                sites_hit.add(site or "?")
    if raw == 0 and probes_ok == 0:
        verdict = "no data (sites unreachable)"
    elif lockish == 0:
        verdict = "ZERO under Locks only"
    else:
        verdict = "OK"
    return {"raw": raw, "locks_only": lockish, "verdict": verdict,
            "sites": ", ".join(sorted(sites_hit))[:200],
            "probes_ok": probes_ok, "probes_err": probes_err}


def write_report(done, total_planned):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    hf = Font(name="Arial", bold=True, color="FFFFFF", size=10)
    hp = PatternFill("solid", fgColor="C58A2E")
    body = Font(name="Arial", size=10)
    red = Font(name="Arial", size=10, color="B00000")

    def head(ws, cols, widths):
        ws.append(cols)
        for i in range(1, len(cols) + 1):
            c = ws.cell(row=1, column=i)
            c.font = hf
            c.fill = hp
            ws.column_dimensions[get_column_letter(i)].width = widths[i - 1]
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = "ZERO under Locks only"
    head(ws, ["Lock", "Raw matches (any kind)", "Locks-only matches",
              "Tested at"], [52, 22, 20, 20])
    z = [(n, r) for n, r in done.items()
         if r["verdict"] == "ZERO under Locks only"]
    for n, r in sorted(z, key=lambda x: x[0].lower()):
        ws.append([n, r["raw"], r["locks_only"], r.get("at", "")])
        for i in range(1, 5):
            ws.cell(row=ws.max_row, column=i).font = red if i == 1 else body

    w2 = wb.create_sheet("Every lock tested")
    head(w2, ["Lock", "Verdict", "Raw matches", "Locks-only matches",
              "Sites with locks-only hits", "Probe errors", "Tested at"],
         [52, 26, 14, 18, 46, 13, 20])
    for n, r in sorted(done.items(), key=lambda x: x[0].lower()):
        w2.append([n, r["verdict"], r["raw"], r["locks_only"],
                   r.get("sites", ""), r.get("probes_err", 0),
                   r.get("at", "")])
        for i in range(1, 8):
            c = w2.cell(row=w2.max_row, column=i)
            c.font = red if (i == 2 and "ZERO" in str(r["verdict"])) else body
            c.alignment = Alignment(wrap_text=(i == 5), vertical="top")

    w3 = wb.create_sheet("About this run")
    lines = [
        "Lock Hunter coverage test — which locks return nothing under "
        "'Locks only'.",
        f"Tested {len(done)} of {total_planned} planned locks "
        f"({len(z)} came back ZERO under Locks only).",
        "Engine: your installed lock_hunter.py (same probes, same Locks-only "
        "judgement as the results table).",
        "'no data (sites unreachable)' rows mean every probe failed — "
        "check your connection and re-run; they are NOT missing locks.",
        "Marketplaces churn constantly: ZERO means zero at test time, "
        "not zero forever.",
        f"Report written {datetime.datetime.now().isoformat(timespec='seconds')}.",
    ]
    for i, t in enumerate(lines, 1):
        c = w3.cell(row=i, column=1, value=t)
        c.font = Font(name="Arial", size=10, bold=(i == 1))
        c.alignment = Alignment(wrap_text=True, vertical="top")
    w3.column_dimensions["A"].width = 100
    wb.save(OUT_PATH)


def main():
    names = _load_list()
    done = _load_progress()
    todo = [n for n in names if n not in done]
    print(f"Coverage test: {len(names)} lock(s) in the list, "
          f"{len(done)} already done, {len(todo)} to go.")
    if not todo:
        write_report(done, len(names))
        print(f"Nothing left to test — report rewritten: {OUT_PATH}")
        return
    print("Ctrl+C is safe — progress is saved after every lock.\n")
    t0 = time.time()
    for i, n in enumerate(todo, 1):
        r = test_one(n)
        r["at"] = datetime.datetime.now().isoformat(timespec="seconds")
        done[n] = r
        _save_progress(done)
        per = (time.time() - t0) / i
        eta = datetime.datetime.now() + datetime.timedelta(
            seconds=per * (len(todo) - i))
        print(f"[{len(done)}/{len(names)}] {n}  ->  {r['verdict']} "
              f"(raw {r['raw']}, locks-only {r['locks_only']})   "
              f"ETA {eta.strftime('%H:%M')}")
        if i % 10 == 0 or i == len(todo):
            write_report(done, len(names))
    write_report(done, len(names))
    z = sum(1 for r in done.values()
            if r["verdict"] == "ZERO under Locks only")
    print(f"\nDONE. {z} lock(s) returned ZERO under Locks only.")
    print(f"Report: {OUT_PATH}")


if __name__ == "__main__":
    main()
