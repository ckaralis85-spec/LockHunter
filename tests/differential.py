"""Run the same calls against this tree and against a pre-refactor one, and
diff the answers.

The refactor's claim is that code MOVED and nothing else. tests/move_audit.py
checks that claim on the source text; this checks it on behaviour, which is
the part that matters when a move was not quite verbatim — an import that
resolved to a different object, a table that ended up empty, a memo that is
now per-module instead of shared.

It works by checking out a baseline revision into a temporary git worktree,
running the probe scripts in BOTH trees, and diffing the transcripts. The
probes call only pure functions and parsers driven by the captured pages in
tests/fixtures — nothing here touches the network.

    python tests/differential.py                 # against the pre-refactor tree
    python tests/differential.py <git-ref>

Not part of `run_tests.py`: it needs git and a second checkout, and it is a
refactor tool rather than a per-run test.
"""
import os
import shutil
import subprocess
import sys
import tempfile

import _paths

BASELINE = sys.argv[1] if len(sys.argv) > 1 else "9fa3aeb3db03"
PROBES = ["ab_probe.py", "fuzz_probe.py", "parse_probe.py"]


def run(script, tests_dir):
    r = subprocess.run([sys.executable, script], cwd=tests_dir,
                       capture_output=True, text=True, timeout=1800)
    return (r.stdout or "") + (r.stderr or "")


def main():
    tmp = tempfile.mkdtemp(prefix="lh_diff_")
    tree = os.path.join(tmp, "baseline")
    subprocess.run(["git", "worktree", "add", "--detach", tree, BASELINE],
                   cwd=_paths.REPO_ROOT, capture_output=True, text=True, check=True)
    try:
        for p in PROBES:
            shutil.copy2(os.path.join(_paths.TESTS_DIR, p),
                         os.path.join(tree, "tests", p))
        for f in os.listdir(_paths.FIXTURES):
            dst = os.path.join(tree, "tests", "fixtures", f)
            if not os.path.exists(dst):
                shutil.copy2(os.path.join(_paths.FIXTURES, f), dst)
        bad = 0
        for p in PROBES:
            now = run(p, _paths.TESTS_DIR)
            was = run(p, os.path.join(tree, "tests"))
            calls = max(0, len(now.strip().split("\n")) - 1)
            if now == was:
                print("  [ok] %-16s identical across %d calls" % (p, calls))
            else:
                bad += 1
                print("  [FAIL] %-14s DIFFERS" % p)
                nl, wl = now.split("\n"), was.split("\n")
                shown = 0
                for i in range(max(len(nl), len(wl))):
                    a = wl[i] if i < len(wl) else "<absent>"
                    b = nl[i] if i < len(nl) else "<absent>"
                    if a != b and shown < 6:
                        print("      baseline| %s" % a[:150])
                        print("      now     | %s" % b[:150])
                        shown += 1
        print()
        print("RESULT:", "ALL PASS" if not bad else "%d probe(s) differ" % bad)
        return 1 if bad else 0
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", tree],
                       cwd=_paths.REPO_ROOT, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


raise SystemExit(main())
