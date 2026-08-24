"""The façade contract: whatever the code is split into, `lock_hunter` still
exposes the same names, loaded either way.

Twenty-seven existing suites reach into the module by name — `lh._fold`,
`lh._SITE_DEFAULT_LOCATION`, `lh.LockHunter._refresh_table`, and hundreds
more. They load it in one of two ways:

    (A) import lock_hunter as lh
    (B) importlib.util.spec_from_file_location("lh", ".../lock_hunter.py")

Both must keep working after the code moves into a package, or the estate
stops being able to say whether the refactor broke anything. That means the
root lock_hunter.py has to stay importable AND re-export the surface, and it
must use ABSOLUTE imports — a module loaded by (B) is not part of a package,
so a relative import inside it raises immediately.

golden/public_surface.json is the surface as it stood at the pre-refactor
baseline (503 names). A name may not vanish from it without this test going
red and someone deciding that on purpose.

Run: python tests/test_public_surface.py
"""
import importlib
import importlib.util
import io
import json
import os
import subprocess
import sys

import _bootstrap                       # noqa: F401  (stub tkinter + sys.path)
import _paths

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


GOLDEN = os.path.join(_paths.TESTS_DIR, "golden", "public_surface.json")
want = json.loads(io.open(GOLDEN, encoding="utf-8").read())
# A name may leave the surface, but only on purpose and only on the record.
# "removed_since" is that record: an entry has to name a real baseline name
# that is genuinely gone, or this suite fails on the entry itself.
REMOVED = dict(want.get("removed_since", {}))
WANT = set(want["names"]) - set(REMOVED)

print("== (A) import lock_hunter ==")
sys.argv = ["lock_hunter.py"]            # the argv fast paths exit the process
import lock_hunter as lh                 # noqa: E402
chk("imports cleanly", lh is not None)
_not_baseline = sorted(n for n in REMOVED if n not in set(want["names"]))
chk("every declared removal was in the baseline surface", not _not_baseline,
    str(_not_baseline))
_still = sorted(n for n in REMOVED if hasattr(lh, n))
chk("…and every one of them is actually gone", not _still, str(_still))
if REMOVED:
    print("     (%d removed on purpose: %s)"
          % (len(REMOVED), ", ".join(sorted(REMOVED))))
missing = sorted(n for n in WANT if not hasattr(lh, n))
chk("all %d baseline names are exposed" % len(WANT), not missing,
    "missing %d: %s" % (len(missing), missing[:8]))

print("== (B) spec_from_file_location ==")
spec = importlib.util.spec_from_file_location("lh_direct", _paths.LOCK_HUNTER)
mod = importlib.util.module_from_spec(spec)
sys.modules["lh_direct"] = mod
try:
    spec.loader.exec_module(mod)
    loaded = True
except Exception as ex:
    loaded = False
    chk("loads by file path", False, "%s: %s" % (type(ex).__name__, ex))
if loaded:
    chk("loads by file path", True)
    missing_b = sorted(n for n in WANT if not hasattr(mod, n))
    chk("…and exposes the same surface", not missing_b,
        "missing %d: %s" % (len(missing_b), missing_b[:8]))
    chk("…and it is the same VERSION", getattr(mod, "VERSION", None) == lh.VERSION)

print("== the entry point still runs as a script ==")
r = subprocess.run([sys.executable, _paths.LOCK_HUNTER, "--write-version-file",
                    os.devnull], capture_output=True, text=True, timeout=120,
                   env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"})
chk("python lock_hunter.py <arg> still works", r.returncode == 0, r.stderr[-200:])

print("== no relative imports in the root module ==")
# A file loaded by spec_from_file_location has no package context, so any
# `from . import x` in it raises ImportError before anything else happens.
src = io.open(_paths.LOCK_HUNTER, encoding="utf-8").read()
rel = [l.strip() for l in src.splitlines()
       if l.startswith(("from .", "from  ."))]
chk("lock_hunter.py uses only absolute imports", not rel, str(rel[:4]))

print("== the surface only ever grows on purpose ==")
import ast                              # noqa: E402
tree = ast.parse(src)
now = set()
for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        now.add(n.name)
    elif isinstance(n, ast.Assign):
        for t in n.targets:
            if isinstance(t, ast.Name):
                now.add(t.id)
# This printed `added` as a note and then re-asserted `missing`, which line 53
# had already asserted — so the section headed "the surface only ever grows on
# purpose" contained no guard on growth at all, and a brand-new public name
# slipped in silently.
KNOWN_NEW = set(want.get("added_since", []))
added = sorted(now - WANT)
surprise = sorted(n for n in added if n not in KNOWN_NEW)
chk("every name added since the baseline is listed in the golden file",
    not surprise,
    "%d new: %s — add them to golden/public_surface.json 'added_since' "
    "if they are meant to be public" % (len(surprise), surprise[:8]))
stale_new = sorted(n for n in KNOWN_NEW if n not in now)
chk("…and the golden file lists nothing that is gone", not stale_new,
    str(stale_new[:6]))

print()
print("RESULT:", "ALL PASS" if not FAILS else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
