"""Nothing from the SHIPPED v7.0.3 has been lost.

tests/move_audit.py compares the package against `9fa3aeb3db03`, which already has
phases 0 and 1 applied — the version number and the embedded icon data had
already moved out of lock_hunter.py by then, and move_audit skips version.py
and assets.py for exactly that reason. So the two phases that ran first were
the two nothing checked.

This audits against `03d7f9532c6d`, "Import Lock Hunter v7.0.3 exactly as shipped":
the 21,870-line single file and the 82 files around it, before anything was
touched. Three questions, none of which move_audit asks:

  1. Is every FILE that shipped still here, and still byte-identical unless
     it is one we deliberately edited?
  2. Does every top-level DEFINITION from the original still exist somewhere,
     byte-identical unless it is on the list below with a reason?
  3. Did any module-level STATEMENT — the table-building and constant
     assignments that never appear in a def — disappear?

Run: python tests/origin_audit.py [git-ref]
"""
import ast
import hashlib
import io
import os
import subprocess
import sys

import _paths

ORIGIN = sys.argv[1] if len(sys.argv) > 1 else "03d7f9532c6d"

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


def sha(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def show(ref, path):
    r = subprocess.run(["git", "show", "%s:%s" % (ref, path)],
                       capture_output=True, cwd=_paths.REPO_ROOT)
    return r.stdout if r.returncode == 0 else None


# --- definitions that legitimately differ from the shipped file -------------
# name -> (why, sha1[:12] of the text it is expected to have now)
ORIGIN_EDITS = {
    "search_njuskalo_direct": ("asks /search/?keywords= — the old /?trazi= was the homepage and ignored the query",
                              "cb8ce4de3c26"),
    "run_extra_marketplace_probes": ("skips sites latched off earlier in a batch hunt",
                                    "148ef40ee66b"),
    "LockHunter": ("the batch hunt arms and disarms the block latch",
                  "1fcdb5a9629d"),
    "_probe_stats_note": ("feeds the batch-hunt block latch",
                         "b466da917c8b"),
    "_probe_summary_lines": ("names the sites dropped earlier in the batch",
                            "e413548bbcb7"),
    "VERSION": ("the version number was bumped to 8.0.1",
               "c6e0ecefa4f7"),
    "GITHUB_REPO": ("repository renamed to ckaralis85-spec/LockHunter",
                   "4610371ffedc"),
    # crash fixes made before the split
    "_parse_huuto_api": ("json.loads('null') is valid JSON but not a dict",
                        "04e83b2b8f9b"),
    "_PhoneServer": ("same non-dict JSON body crash as the walled bridge",
                    "e66b86a63bb0"),
    "_WalledBridge": ("a body of null/[]/\"x\" parses, then killed payload.get()",
                      "907d31eed6bc"),
    # v7.0.4 search fixes
    "_alias_variants": ("brand aliases matched inside words; boundary-guarded now",
                       "317c5348ee83"),
    "_parse_ebay_search": ("split so the caller can see WHY a page yielded nothing",
                          "866b4cc17da0"),
    "search_ebay_direct": ("reports eBay's substitute-results grid instead of 0",
                          "12ff2b375023"),
    # the refactor itself
    "resource_path": ("APP_ROOT replaces dirname(__file__)",
                     "a6977bae927a"),
    "_materialize_embedded_asset": ("imports EMBEDDED_ASSETS lazily",
                                   "de651e0ebee9"),
    "log": ("reads paths.LOG_PATH at call time",
           "2cdbef6a2583"),
    "_rotate_log": ("reads paths.LOG_PATH at call time",
                   "85f8f50c22da"),
    "write_crash_log": ("reads paths.CRASH_LOG_PATH at call time",
                       "c4621b6491e2"),
    "load_cfg": ("reads paths.CFG_PATH at call time",
                "a3442e568151"),
    "save_cfg": ("reads paths.CFG_PATH at call time",
                "33ccf88a8907"),
    "_write_json_atomic": ("tmp bound before the try",
                          "fda3c19d5c94"),
    "run_photo_scrub": ("paths.APP_DIR / paths.DB_PATH read through the module",
                       "42172b8c7fe1"),
    "write_scrub_gallery": ("paths.APP_DIR read through the module",
                           "9b46f86b62dd"),
    "_scrub_conn": ("paths.APP_DIR read through the module",
                   "87a643f66198"),
    "_scrub_purge_all": ("paths.APP_DIR read through the module",
                        "e8719cbb1b5d"),
}

# Renamed, not lost. name in the original -> (module, name now).
RENAMED = {
    "_EMBEDDED_ASSETS": ("lockhunter.assets", "EMBEDDED_ASSETS"),
}

# Files we changed on purpose since v7.0.3. Everything else must be identical.
EDITED_FILES = {
    "lock_hunter.py", "README.md", "README.txt", "HOW-TO-INSTALL.md",
    "package_release.bat", "DEVELOPER ONLY - Build EXE.bat",
    "Install LockHunter.bat",
}


def defs_of(src):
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
        out[name] = "\n".join(lines[s:n.end_lineno]).rstrip()
    return out


def statements_of(src):
    out = []
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                          ast.Import, ast.ImportFrom)):
            continue
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            continue
        out.append(ast.unparse(n).split("\n")[0])
    return out


def app_sources():
    yield _paths.LOCK_HUNTER
    root = os.path.join(_paths.REPO_ROOT, "lockhunter")
    for r, d, f in os.walk(root):
        d[:] = [x for x in d if x != "__pycache__"]
        for n in sorted(f):
            if n.endswith(".py"):
                yield os.path.join(r, n)


origin_src = show(ORIGIN, "lock_hunter.py")
if origin_src is None:
    print("could not read lock_hunter.py at %s" % ORIGIN)
    raise SystemExit(2)
origin_src = origin_src.decode("utf-8")

print("== every file that shipped is still here ==")
listing = subprocess.run(["git", "ls-tree", "-r", "--name-only", ORIGIN],
                         capture_output=True, text=True,
                         cwd=_paths.REPO_ROOT).stdout.split("\n")
shipped = [f for f in listing if f]
chk("the origin ref lists a whole tree, not a fragment", len(shipped) > 50,
    "%d files" % len(shipped))
gone, differ = [], []
for rel in shipped:
    blob = show(ORIGIN, rel)
    full = os.path.join(_paths.REPO_ROOT, rel)
    if not os.path.exists(full):
        gone.append(rel)
    elif io.open(full, "rb").read() != blob:
        differ.append(rel)
chk("no file that shipped in v7.0.3 has been deleted", not gone, str(gone[:6]))
unexpected = sorted(f for f in differ
                    if f not in EDITED_FILES and not f.startswith("tests/")
                    and not f.startswith("phonepage/"))
chk("nothing outside the files we meant to edit has changed", not unexpected,
    str(unexpected[:6]))
assets = sorted(f for f in differ if f.startswith(("assets/", "chrome-extension/")))
chk("no shipped asset or extension file was touched", not assets, str(assets))
print("     (%d identical, %d edited on purpose, %d test files adapted)"
      % (len(shipped) - len(differ),
         len([f for f in differ if f in EDITED_FILES]),
         len([f for f in differ if f.startswith(("tests/", "phonepage/"))])))

print("== every definition that shipped still exists ==")
origin = defs_of(origin_src)
now, where = {}, {}
for path in app_sources():
    for k, v in defs_of(io.open(path, encoding="utf-8").read()).items():
        now[k] = v
        where[k] = os.path.relpath(path, _paths.REPO_ROOT)
chk("the original parses into a full application", len(origin) > 400,
    "%d definitions" % len(origin))

missing, changed, identical = [], [], 0
for name, text in origin.items():
    if name in RENAMED:
        continue
    if name not in now:
        missing.append(name)
    elif now[name] == text:
        identical += 1
    else:
        changed.append(name)
chk("nothing that shipped has been lost", not missing, str(sorted(missing)))

unexplained = sorted(n for n in changed if n not in ORIGIN_EDITS)
chk("every definition that differs is on the list, with a reason",
    not unexplained, str(unexplained[:8]))
# …and with a HASH. A reason alone says only that it MAY differ, never how, so
# it excuses every later edit as well — the same hole this file's own commit
# closed in move_audit, left open here. sha() was defined and never called.
drifted, unpinned_here = [], []
for name in changed:
    entry = ORIGIN_EDITS.get(name)
    if entry is None:
        continue
    want = entry[1]
    if want is None:
        unpinned_here.append((name, sha(now[name])))
    elif want != sha(now[name]):
        drifted.append("%s: pinned %s, is %s" % (name, want, sha(now[name])))
chk("every whitelisted definition is pinned to its exact text",
    not unpinned_here,
    "add: %s" % ["%s -> %s" % t for t in sorted(unpinned_here)][:4])
chk("…and none has drifted from what it was pinned to", not drifted,
    str(drifted[:4]))
stale = sorted(n for n in ORIGIN_EDITS if n not in changed and n in origin)
chk("…and the list has no entry for something that does not differ",
    not stale, "%s — delete them, or they excuse a future edit" % stale)
print("     (%d of %d definitions are byte-identical to the shipped file)"
      % (identical, len(origin)))

print("== renamed, not lost ==")
sys.path.insert(0, _paths.REPO_ROOT)
for old, (modname, newname) in sorted(RENAMED.items()):
    try:
        mod = __import__(modname, fromlist=[newname])
        chk("%s is now %s.%s" % (old, modname, newname),
            hasattr(mod, newname))
    except Exception as ex:
        chk("%s is now %s.%s" % (old, modname, newname), False, str(ex))
# and the data behind it, byte for byte
try:
    ns = {}
    tree = ast.parse(origin_src)
    want = {"_ICO_B64", "_PNG_B64", "_PNG256_B64", "_EMBEDDED_ASSETS"}
    body = [n for n in tree.body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id in want for t in n.targets)]
    exec(compile(ast.Module(body=body, type_ignores=[]), "<origin>", "exec"), ns)
    from lockhunter.assets import EMBEDDED_ASSETS
    old_map = ns["_EMBEDDED_ASSETS"]
    chk("the embedded assets are the same set",
        sorted(old_map) == sorted(EMBEDDED_ASSETS),
        "%s vs %s" % (sorted(old_map), sorted(EMBEDDED_ASSETS)))
    bad = [k for k in old_map if old_map[k] != EMBEDDED_ASSETS.get(k)]
    chk("…and every embedded blob is byte-identical", not bad, str(bad))
except Exception as ex:
    chk("the embedded asset data could be compared", False,
        "%s: %s" % (type(ex).__name__, ex))

print("== module-level statements ==")
# The tables, constants and index-building loops that live outside any def.
# A bad extraction span could drop one of these without touching a single
# definition, and definition-level auditing would never see it.
from collections import Counter
before = Counter(statements_of(origin_src))
after = Counter()
for path in app_sources():
    after += Counter(statements_of(io.open(path, encoding="utf-8").read()))
lost_stmts = sorted((before - after).elements())
EXPECT_GONE = {
    "GITHUB_REPO = 'ckaralis85-spec/lock-hunter'",
    "VERSION = '7.0.3'",
    "_EMBEDDED_ASSETS = {'lpu_icon.ico': _ICO_B64, "
    "'lpu_icon_256.png': _PNG256_B64}",
}
surprise = [s for s in lost_stmts if s not in EXPECT_GONE]
chk("no module-level statement vanished (%d checked)" % sum(before.values()),
    not surprise, str(surprise[:6]))

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
