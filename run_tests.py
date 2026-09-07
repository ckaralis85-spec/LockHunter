#!/usr/bin/env python3
"""Run the Lock Hunter test estate — every suite, one command, one total.

    python run_tests.py                 # everything that can run here
    python run_tests.py --list          # what exists, and what each needs
    python run_tests.py --only profile  # just the suites whose name matches
    python run_tests.py --quick         # skip the slow browser suites

Before this existed each suite was launched by hand and its result read off
the console; there was no runner, no CI, and no single number. Three things
it takes care of that people used to get wrong:

  * **The interpreter.** Some suites import the GUI module, which needs
    tkinter. `python3` on many Linux boxes has no tkinter at all. The runner
    finds an interpreter that does and uses it for everything; the suites
    that want the *stub* tkinter get it from tests/stubs, which sits ahead of
    the real one on sys.path.
  * **The display.** Only the suites that actually open a window need one.
    On Linux the runner starts Xvfb if DISPLAY is unset; on Windows and macOS
    the desktop session is already a display and nothing is needed.
  * **Prerequisites.** A missing node, playwright or display is reported as
    SKIP, never as a failure — a machine without Chromium should not look
    like a broken build.

Exit code is 0 only if nothing failed. Skips do not fail the run, but they
are counted and listed, so "green" never quietly means "nothing ran".
"""
import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(REPO, "tests")
PHONE = os.path.join(REPO, "phonepage")

# name, path, needs_display, tags
SUITES = [
    # --- pure/engine suites, stub tkinter -------------------------------
    ("test_harness",        "tests/test_harness.py",       False, "core"),
    ("priority_test",       "tests/priority_test.py",      False, "core"),
    ("audit_fixes_test",    "tests/audit_fixes_test.py",   False, "core"),
    ("housekeeping_test",   "tests/housekeeping_test.py",  False, "core"),
    ("collection_test",     "tests/collection_test.py",    False, "core"),
    ("collection_edge_test","tests/collection_edge_test.py",False,"core"),
    ("render_test",         "tests/render_test.py",        False, "core"),
    ("translate_test",      "tests/translate_test.py",     False, "core"),
    ("probe_test",          "tests/probe_test.py",         False, "core"),
    ("batch_hunt_test",     "tests/batch_hunt_test.py",    False, "core"),
    ("site_health_test",    "tests/site_health_test.py",   False, "core"),
    ("smoke_test",          "tests/smoke_test.py",         True,  "gui"),
    ("test_server_robustness", "tests/test_server_robustness.py", False, "phone,net"),
    # --- refactor tripwires ----------------------------------------------
    ("test_layering",       "tests/test_layering.py",      False, "tripwire"),
    ("test_entrypoints",    "tests/test_entrypoints.py",   False, "tripwire,release"),
    ("test_public_surface", "tests/test_public_surface.py",False, "tripwire"),
    ("test_kernel",         "tests/test_kernel.py",        False, "tripwire"),
    ("test_batch_latch",  "tests/test_batch_latch.py",    False, "tripwire"),
    ("bazaar_feed",       "tests/bazaar_feed_test.py",   False, "tripwire"),
    ("test_paging",      "tests/test_paging.py",         False, "tripwire"),
    ("test_v802_fixes",  "tests/test_v802_fixes.py",     False, "tripwire"),
    ("test_compare_modes","tests/test_compare_modes.py",  False, "tripwire,compare"),
    ("test_gallery_open", "tests/test_gallery_open.py",   False, "tripwire,scrub"),
    ("test_walled_match", "tests/test_walled_match.py",   False, "tripwire,walled"),
    ("test_log_findings", "tests/test_log_findings.py",   False, "tripwire,walled"),
    ("test_site_check",   "tests/test_site_check.py",     False, "tripwire,net"),
    ("test_csv_compare",  "tests/test_csv_compare.py",    False, "tripwire,profile"),
    ("test_own_wish_overlap","tests/test_own_wish_overlap.py", False, "tripwire,profile"),
    ("differential",     "tests/differential.py",       False, "tripwire slow git"),
    ("origin_audit",     "tests/origin_audit.py",       False, "tripwire git"),
    ("move_audit",          "tests/move_audit.py",         False, "tripwire git"),
    # --- release / policy tripwires -------------------------------------
    ("batfile_test",        "tests/batfile_test.py",       False, "release"),
    ("wake_bat_test",       "tests/wake_bat_test.py",      False, "release,scrub"),
    ("test_db_policy",      "tests/test_db_policy.py",     False, "policy"),
    ("test_v702",           "tests/test_v702.py",          False, "release"),
    ("test_v702b",          "tests/test_v702b.py",         False, "release"),
    # --- LPU profile service --------------------------------------------
    ("test_profile_api",    "tests/test_profile_api.py",   False, "profile"),
    ("test_resolve_collector", "tests/test_resolve_collector.py", False, "profile,net"),
    ("parity_uid",          "tests/parity_uid.py",         False, "profile,node"),
    ("test_profile_page",   "tests/test_profile_page.py",  True,  "profile,node"),
    ("test_lpu_connect",    "tests/test_lpu_connect.py",   True,  "profile,gui"),
    # --- photo scrub -----------------------------------------------------
    ("test_scrub2",         "tests/test_scrub2.py",        False, "scrub"),
    ("test_fb_scrub",       "tests/test_fb_scrub.py",      False, "scrub"),
    # --- GUI / tray / owners ---------------------------------------------
    ("test_tray_single",    "tests/test_tray_single.py",   True,  "gui"),
    ("owners_tripwire",     "tests/owners_tripwire.py",    True,  "gui"),
    ("bridge_test",         "tests/bridge_test.py",        True,  "gui"),
    ("ui_test",             "tests/ui_test.py",            True,  "gui,slow"),
    # --- phone: LAN end-to-end and the page itself ------------------------
    ("e2e_server2",         "tests/e2e_server2.py",        True,  "phone,node,slow,playwright"),
    ("test_r2a",            "tests/test_r2a.cjs",          True,  "phone,node,slow,playwright"),
    ("test_profile_ui",     "tests/test_profile_ui.cjs",   True,  "phone,node,slow,playwright"),
    ("test_phone_onboarding","tests/test_phone_onboarding.cjs", True, "phone,node,slow,playwright,profile"),
    ("test_compare_ui",  "tests/test_compare_modes.cjs", True,  "phone,node,slow,playwright,compare"),
    ("test_page",           "phonepage/test_page.mjs",     False, "phone,node"),
    ("pw_test",             "phonepage/pw_test.cjs",       True,  "phone,node,slow,playwright"),
]

# Deliberately NOT run by default:
#   tests/coverage_test.py  — hits ~50 LIVE marketplaces for 547 lock names.
#                             "an overnight-sized job." Run it by hand.
#   tests/gen_expected.py   — regenerates the phone parity fixture; a
#                             generator, not a test.
MANUAL = ["tests/coverage_test.py", "tests/gen_expected.py",
          # driven by tests/differential.py, which runs them in both trees
          "tests/ab_probe.py", "tests/fuzz_probe.py",
          "tests/parse_probe.py"]

RESULT_RE = re.compile(
    r"RESULT:\s*(?:(?P<p>\d+)\s+passed,\s*(?P<f>\d+)\s+failed"
    r"|(?P<allpass>ALL PASS)"
    r"|(?P<nfail>\d+)\s+FAILURES)"
    r"|(?P<cases>\d+)\s+cases,\s*(?P<mm>\d+)\s+mismatches")


def find_python():
    """An interpreter that can import tkinter. The stub suites work on any
    interpreter, but the ones loading lock_hunter.py directly need the real
    module to exist, so one interpreter for all of them is simplest."""
    cands = [sys.executable, "python3.12", "python3.13", "python3.11", "python3", "python"]
    for c in cands:
        exe = shutil.which(c) if not os.path.isabs(c) else c
        if not exe:
            continue
        try:
            r = subprocess.run([exe, "-c", "import tkinter"],
                               capture_output=True, timeout=30)
            if r.returncode == 0:
                return exe
        except Exception:
            continue
    return sys.executable          # no tkinter anywhere; GUI suites will SKIP


NATIVE_DISPLAY = "<native>"      # Windows/macOS: the desktop session itself


def ensure_display():
    """Return (display_value, note). Starts Xvfb on Linux when needed.

    On Windows and macOS the desktop IS the display and there is no DISPLAY
    variable — returning "" there made every GUI suite report SKIP, which is
    exactly the kind of quiet non-result this runner exists to prevent.
    """
    if os.name == "nt" or sys.platform == "darwin":
        return NATIVE_DISPLAY, "native desktop"
    if os.environ.get("DISPLAY"):
        return os.environ["DISPLAY"], "inherited"
    if not shutil.which("Xvfb"):
        return "", "no DISPLAY and no Xvfb"
    for lock in ("/tmp/.X99-lock", "/tmp/.X11-unix/X99"):
        try:
            os.path.exists(lock) and os.remove(lock)
        except Exception:
            pass
    subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1280x900x24"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2.5)
    return ":99", "started Xvfb :99"


OK_RE = re.compile(r"^\s*(?:\[ok\]|ok\s)", re.M)
FAIL_RE = re.compile(r"^\s*(?:\[FAIL\]|FAIL\b|ok?FAIL)", re.M)


def parse_result(out, rc):
    """(passed, failed, summary). Exit code wins over any printed line.

    Suites report in three different dialects. Two of them state a number;
    the third just says "ALL PASS", so its checks are counted from the
    per-check lines it printed — otherwise a 55-check suite would contribute
    1 to the total and the headline number would mean nothing.
    """
    m = None
    for m2 in RESULT_RE.finditer(out):
        m = m2
    if m:
        if m.group("p") is not None:
            p, f = int(m.group("p")), int(m.group("f"))
        elif m.group("allpass"):
            p, f = len(OK_RE.findall(out)), 0
        elif m.group("nfail"):
            p, f = len(OK_RE.findall(out)), int(m.group("nfail"))
        else:
            p, f = int(m.group("cases")), int(m.group("mm"))
        if rc != 0 and f == 0:
            f = 1                      # printed green but exited non-zero
        # A suite that claims to pass while printing [FAIL] lines is lying, and
        # a suite reduced to a single `print("RESULT: ALL PASS")` contributes
        # zero checks. Both used to be counted green.
        n_fail_lines = len(FAIL_RE.findall(out))
        if f == 0 and n_fail_lines:
            f = n_fail_lines
            return p, f, "%s  (but printed %d [FAIL] line(s))" % (m.group(0),
                                                                 n_fail_lines)
        if p == 0 and f == 0:
            return 0, 1, "claimed to pass but reported 0 checks"
        return p, f, m.group(0)
    return (0, 1, "no RESULT line — a suite that says nothing is not a pass") if rc == 0 else (0, 1, "no RESULT line, rc=%d" % rc)


def needs_real_tk(path):
    """True only for a suite that asks for the GENUINE toolkit.

    Two suites drive a real Tk window and say so, by calling
    `_bootstrap.use_real_tk()`. Everything else either stubs tkinter or never
    touches it, and runs perfectly well on an interpreter with no Tk — the
    refactor tripwires (move_audit, origin_audit, differential,
    test_entrypoints, test_layering, batfile_test) among them.

    The first version of this asked the opposite question — "does the file
    mention _bootstrap" — and got both halves wrong: ui_test and bridge_test
    mention it (that is where use_real_tk lives) so they stopped being
    skipped and failed, while the tripwires import _paths rather than
    _bootstrap and carried on being skipped. On a machine with no Tk the
    estate then reported 18 suites skipped and 2 failed, having run none of
    the checks that prove the refactor is sound."""
    try:
        return "use_real_tk" in io.open(path, encoding="utf-8").read()
    except Exception:
        return True                    # unreadable: be conservative, skip it


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--quick", action="store_true", help="skip suites tagged slow")
    ap.add_argument("--timeout", type=int, default=1200)
    args = ap.parse_args()

    if args.list:
        print("%-20s %-32s %-8s %s" % ("SUITE", "PATH", "DISPLAY", "TAGS"))
        for n, p, d, t in SUITES:
            print("%-20s %-32s %-8s %s" % (n, p, "yes" if d else "-", t))
        print("\nnot run by default:")
        for p in MANUAL:
            print("  %s" % p)
        return 0

    py = find_python()
    has_tk = subprocess.run([py, "-c", "import tkinter"],
                            capture_output=True).returncode == 0
    node = shutil.which("node")
    # playwright is a separate install from node, and four suites drive a real
    # Chromium. Probe once here rather than letting each suite die with
    # "Cannot find module", which the runner would report as a FAILURE when it
    # is really a missing prerequisite.
    have_pw = False
    if node:
        probe = os.path.join(TESTS, "_playwright.cjs")
        have_pw = subprocess.run(
            [node, "-e", "process.exit(require('%s').tryLoad() ? 0 : 1)"
             % probe.replace("\\", "/")],
            capture_output=True).returncode == 0
    have_git = (os.path.isdir(os.path.join(REPO, ".git"))
                and shutil.which("git") is not None
                and subprocess.run(["git", "cat-file", "-e", "03d7f95^{commit}"],
                                   cwd=REPO, capture_output=True).returncode == 0)
    disp, disp_note = ensure_display()

    print("Lock Hunter test estate")
    print("  interpreter : %s%s" % (py, "" if has_tk else "   (no tkinter — GUI suites will SKIP)"))
    print("  node        : %s" % (node or "not found — node suites will SKIP"))
    print("  git history : %s" % ("present" if have_git else
                                  "absent — the baseline comparisons will SKIP"))
    print("  playwright  : %s" % ("installed" if have_pw else
                                  "not installed — browser suites will SKIP"))
    print("  display     : %s (%s)" % (
        "the desktop" if disp == NATIVE_DISPLAY else (disp or "none"), disp_note))
    print()

    env = dict(os.environ)
    if disp and disp != NATIVE_DISPLAY:
        env["DISPLAY"] = disp       # X11 only; meaningless on Windows/macOS
    env["PYTHONPATH"] = os.pathsep.join([TESTS, REPO, env.get("PYTHONPATH", "")]).strip(os.pathsep)
    # Force UTF-8 in and out of every child process. The suites print ✓ ★ ▶ ●
    # and — in their output; on Windows a child Python writes a pipe using the
    # ANSI code page (cp1252), which has none of those characters, so the
    # child dies with UnicodeEncodeError and the suite "fails" for reasons
    # that have nothing to do with the code under test.
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    tot_p = tot_f = ran = 0
    failed, skipped = [], []
    t0 = time.time()

    for name, rel, needs_disp, tags in SUITES:
        if args.only and args.only not in name:
            continue
        if args.quick and "slow" in tags:
            skipped.append((name, "slow")); continue
        path = os.path.join(REPO, rel)
        if not os.path.exists(path):
            # A suite file that is not there is a BROKEN estate, not a
            # prerequisite the machine happens to lack. Reported as a skip it
            # silently subtracted its checks from the headline and left the
            # run green.
            print("  %-20s %-34s %6s %s"
                  % (name, "the suite file is not there", "", "  <-- FAILED"))
            tot_f += 1; ran += 1
            failed.append(name)
            continue
        is_node = rel.endswith((".cjs", ".mjs"))
        if is_node and not node:
            skipped.append((name, "needs node")); continue
        if "node" in tags and not node:
            skipped.append((name, "needs node")); continue
        if "playwright" in tags and not have_pw:
            skipped.append((name, "needs playwright")); continue
        # move_audit, origin_audit and differential all compare this tree
        # against a git ref. Run from an extracted zip with no .git they
        # cannot work, and used to die with "could not read lock_hunter.py at
        # 03d7f95" or a git traceback, reported as a FAILURE. Say what is
        # actually missing.
        if "git" in tags and not have_git:
            skipped.append((name, "needs the git history (run from the clone)"))
            continue
        if needs_disp and not disp:
            skipped.append((name, "needs a display")); continue
        if not is_node and not has_tk and needs_real_tk(path):
            skipped.append((name, "needs real tkinter")); continue

        cmd = [node, path] if is_node else [py, path]
        cwd = PHONE if rel.startswith("phonepage/") else REPO
        print("  %-20s " % name, end="", flush=True)
        t1 = time.time()
        try:
            # decode explicitly too: text=True would otherwise decode the
            # child's UTF-8 output with the parent's locale encoding
            r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               timeout=args.timeout)
            out = (r.stdout or "") + (r.stderr or "")
            p, f, summary = parse_result(out, r.returncode)
        except subprocess.TimeoutExpired:
            p, f, summary, out = 0, 1, "TIMEOUT after %ds" % args.timeout, ""
        tot_p += p; tot_f += f; ran += 1
        dur = time.time() - t1
        print("%-34s %6.1fs %s" % (summary, dur, "" if not f else "  <-- FAILED"))
        if f:
            failed.append(name)
            tail = [l for l in out.splitlines()
                    if "FAIL" in l or "Error" in l or "Traceback" in l][-6:]
            for l in tail:
                print("        | %s" % l[:150])

    print()
    print("  %d checks passed, %d failed, across %d suites (%d skipped), %.0fs"
          % (tot_p, tot_f, ran, len(skipped), time.time() - t0))
    if skipped:
        print("  skipped: " + ", ".join("%s (%s)" % s for s in skipped))
    if failed:
        print("  FAILED:  " + ", ".join(failed))
    return 1 if tot_f else 0


if __name__ == "__main__":
    sys.exit(main())
