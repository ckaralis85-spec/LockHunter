"""Every name that moved out of lock_hunter.py must have moved UNCHANGED.

The tool that did the moves finds the end of a block from the AST. An earlier
version scanned for the next line that looked like a definition, which reads
the inside of a long triple-quoted string as code; it cut one function in half
that way. That failure was loud — both files stopped parsing — but the same
mistake is SILENT whenever the stranded lines happen to still parse on their
own.

So this compares the source text of every top-level definition now in the
package against the same definition in the pre-refactor monolith, and reports
anything that is not identical. Deliberate edits are expected and listed in
EXPECTED_EDITS with the reason; anything else is damage.

Run: python tests/move_audit.py [baseline-git-ref]
"""
import ast
import hashlib
import io
import os
import subprocess
import sys

import _paths

BASELINE = sys.argv[1] if len(sys.argv) > 1 else "f0daeee"

# name -> why it legitimately differs from the baseline
EXPECTED_EDITS = {
    "resource_path": "APP_ROOT replaces dirname(__file__) — the package sits a folder down",
    "_materialize_embedded_asset": "imports EMBEDDED_ASSETS lazily instead of using a module global",
    "log": "reads paths.LOG_PATH at call time so the estate's redirect still lands",
    "_rotate_log": "reads paths.LOG_PATH at call time",
    "write_crash_log": "reads paths.CRASH_LOG_PATH at call time",
    "load_cfg": "reads paths.CFG_PATH at call time",
    "save_cfg": "reads paths.CFG_PATH at call time",
    "ensure_dirs": "reads its own module globals",
    "_write_json_atomic": "tmp initialised before the try, so the failure handler cannot UnboundLocalError",
    "run_photo_scrub": "paths.APP_DIR / paths.DB_PATH read through the module",
    "write_scrub_gallery": "paths.APP_DIR read through the module",
    "_scrub_conn": "paths.APP_DIR read through the module",
    "_scrub_save_thumb": "paths.APP_DIR read through the module",
    "_scrub_prune": "paths.APP_DIR read through the module",
    "_scrub_purge_all": "paths.APP_DIR read through the module",
    "_scrub_should_purge": "paths.APP_DIR read through the module",
    "scrub_due": "paths.APP_DIR read through the module",
    "_scrub_rows": "paths.APP_DIR read through the module",
    "_scrub_thumb_name": "paths.APP_DIR read through the module",
}

# The exact text each whitelisted edit is expected to have. The whitelist says
# WHY a definition differs from the baseline; this stops it also excusing every
# LATER change to the same definition. Regenerate a line deliberately, from
# this suite's own output, when you mean to.
PINNED_EDITS = {
    "_materialize_embedded_asset": "aa5f657267e6",
    "_rotate_log": "85f8f50c22da",
    "_scrub_conn": "87a643f66198",
    "_scrub_purge_all": "e8719cbb1b5d",
    "_write_json_atomic": "fda3c19d5c94",
    "load_cfg": "a3442e568151",
    "log": "2cdbef6a2583",
    "resource_path": "9b49ed0abcda",
    "run_photo_scrub": "42172b8c7fe1",
    "save_cfg": "33ccf88a8907",
    "write_crash_log": "c4621b6491e2",
    "write_scrub_gallery": "9b46f86b62dd",
}


def sha(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def defs_of(src):
    """{name: exact source text} for every top-level definition."""
    lines = src.split("\n")
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = n.name
        elif isinstance(n, ast.Assign):
            names = [t.id for t in n.targets if isinstance(t, ast.Name)]
            if not names:
                continue
            name = names[0]
        else:
            continue
        s = (min(d.lineno for d in n.decorator_list)
             if getattr(n, "decorator_list", None) else n.lineno) - 1
        out.setdefault(name, "\n".join(lines[s:n.end_lineno]).rstrip())
    return out


def package_files():
    root = os.path.join(_paths.REPO_ROOT, "lockhunter")
    for r, d, f in os.walk(root):
        d[:] = [x for x in d if x != "__pycache__"]
        for n in sorted(f):
            if n.endswith(".py"):
                yield os.path.join(r, n)


base_src = subprocess.run(["git", "show", "%s:lock_hunter.py" % BASELINE],
                          capture_output=True, text=True,
                          cwd=_paths.REPO_ROOT).stdout
if not base_src:
    print("could not read lock_hunter.py at %s" % BASELINE)
    raise SystemExit(2)
base = defs_of(base_src)
print("baseline %s: %d top-level definitions" % (BASELINE, len(base)))

same = changed = new = 0
problems, unpinned = [], []
for path in package_files():
    rel = os.path.relpath(path, _paths.REPO_ROOT)
    if rel.endswith(("version.py", "assets.py")):
        continue                      # phase 0/1, generated and separately pinned
    for name, text in defs_of(io.open(path, encoding="utf-8").read()).items():
        if name not in base:
            new += 1
        elif text == base[name]:
            same += 1
        elif name in EXPECTED_EDITS:
            want = PINNED_EDITS.get(name)
            if want is None:
                changed += 1
                unpinned.append((name, sha(text)))
            elif want == sha(text):
                changed += 1
            else:
                problems.append((rel, name, base[name], text))
        else:
            problems.append((rel, name, base[name], text))

# The other silent failure: a definition that is in NEITHER place. The
# extractor removes lines from the monolith and writes them to the module, so
# a bad span could drop something entirely.
mono_now = defs_of(io.open(_paths.LOCK_HUNTER, encoding="utf-8").read())
pkg_now = {}
for _p in package_files():
    pkg_now.update(defs_of(io.open(_p, encoding="utf-8").read()))
lost = sorted(n for n in base if n not in mono_now and n not in pkg_now)

if unpinned:
    print("\nAdd these to PINNED_EDITS (whitelisted but not pinned):")
    for n, h in sorted(unpinned):
        print('    "%s": "%s",' % (n, h))
print("lost entirely          : %d" % len(lost))
if lost:
    print("   " + ", ".join(lost))
print("moved unchanged        : %d" % same)
print("changed on purpose     : %d" % changed)
print("new since the baseline : %d" % new)
print("UNEXPLAINED DIFFERENCES: %d" % len(problems))
for rel, name, b, a in problems:
    bl, al = b.split("\n"), a.split("\n")
    print("\n  === %s :: %s   (%d lines -> %d) ===" % (rel, name, len(bl), len(al)))
    for i in range(max(len(bl), len(al))):
        x = bl[i] if i < len(bl) else "<absent>"
        y = al[i] if i < len(al) else "<absent>"
        if x != y:
            print("    baseline %4d| %s" % (i + 1, x[:100]))
            print("    now      %4d| %s" % (i + 1, y[:100]))
            break

print()
_checks = same + changed
_fails = len(problems) + len(lost)
print("RESULT: %d passed, %d failed" % (_checks, _fails))
raise SystemExit(1 if _fails else 0)
