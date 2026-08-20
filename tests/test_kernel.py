"""The kernel seam: paths, config and logging live in the package.

Two things moved that nothing else could have caught, so they are pinned here.

1. resource_path() used to read dirname(__file__) and __file__ WAS the
   application root. In lockhunter/paths.py it is one level down. Getting that
   wrong does not raise — resource_path would simply stop finding assets/ from
   source and fall back to the copy embedded in lockhunter/assets.py, so the
   icon would still appear and nothing would look broken while the shipped
   assets folder went unread.

2. The whole estate redirects the application by ASSIGNING to lock_hunter's
   names — path constants for a scratch database, functions to fake the
   network. Those assignments must reach every package module holding the
   same object, or the tests run against the real ~/.lockhunter and the real
   internet. That includes functions: the one idiom this cannot preserve is
   restoring a patch by re-importing lock_hunter, and housekeeping_test keeps
   a reference from before the patch instead.

Run: python tests/test_kernel.py
"""
import importlib
import io
import json
import os
import sys
import shutil
import tempfile
import types as _types

import _bootstrap                       # noqa: F401  (stub tkinter + sys.path)
import _paths

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


sys.argv = ["lock_hunter.py"]            # the argv fast paths exit the process
import lock_hunter as lh                 # noqa: E402
from lockhunter import config as lhconfig    # noqa: E402
from lockhunter import logging_setup as lhlog  # noqa: E402
from lockhunter import paths as lhpaths       # noqa: E402

print("== resource_path finds what the app ships with ==")
ROOT = os.path.dirname(os.path.abspath(_paths.LOCK_HUNTER))
chk("APP_ROOT is the folder lock_hunter.py lives in",
    os.path.normcase(lhpaths.APP_ROOT) == os.path.normcase(ROOT),
    "%r vs %r" % (lhpaths.APP_ROOT, ROOT))
# From ANOTHER directory. os.getcwd() is the 4th search base and the estate
# always runs from the repo root, so this check used to pass on the cwd alone:
# breaking APP_ROOT outright left it green.
_cwd = os.getcwd()
_elsewhere = tempfile.mkdtemp(prefix="lh_cwd_")
try:
    os.chdir(_elsewhere)
    ico = lh.resource_path("assets", "lpu_icon.ico")
finally:
    os.chdir(_cwd)
    shutil.rmtree(_elsewhere, ignore_errors=True)
chk("resource_path resolves the shipped icon from another working directory",
    os.path.normcase(ico) == os.path.normcase(
        os.path.join(ROOT, "assets", "lpu_icon.ico")) and os.path.exists(ico),
    ico)
chk("…and the package's own folder is not a search base",
    not os.path.exists(lh.resource_path("paths.py")),
    lh.resource_path("paths.py"))
chk("resource_path returns a stable guess for something that does not exist",
    lh.resource_path("assets", "no_such_file.png").endswith("no_such_file.png"))

print("== path constants are written through to the package ==")
tmp = tempfile.mkdtemp(prefix="lh_kernel_")
saved = {n: getattr(lh, n) for n in
         ("APP_DIR", "CFG_PATH", "DB_PATH", "IMG_DIR", "LOG_PATH",
          "CRASH_LOG_PATH")}
try:
    for name, value in (("APP_DIR", tmp),
                        ("CFG_PATH", os.path.join(tmp, "c.json")),
                        ("DB_PATH", os.path.join(tmp, "t.db")),
                        ("IMG_DIR", os.path.join(tmp, "img")),
                        ("LOG_PATH", os.path.join(tmp, "t.log")),
                        ("CRASH_LOG_PATH", os.path.join(tmp, "crash.txt"))):
        setattr(lh, name, value)
        chk("lh.%s reaches lockhunter.paths" % name,
            getattr(lhpaths, name) == value,
            "%r vs %r" % (getattr(lhpaths, name), value))
        chk("lh.%s reads back" % name, getattr(lh, name) == value)

    lh.save_cfg({"a": 1})
    chk("save_cfg wrote to the redirected config", os.path.exists(lh.CFG_PATH))
    chk("load_cfg read it back", lh.load_cfg() == {"a": 1})
    lh.log("kernel seam check")
    chk("log wrote to the redirected log", os.path.exists(lh.LOG_PATH))
    body = io.open(lh.LOG_PATH, encoding="utf-8").read()
    chk("log line is stamped and returned",
        "kernel seam check" in body
        and lh.log("x").startswith("[") and lh.log("x").endswith("x"))

    try:
        raise ValueError("deliberate")
    except ValueError:
        where = lh.write_crash_log(*sys.exc_info(), where="test_kernel")
    chk("write_crash_log honours the redirect",
        where == lh.CRASH_LOG_PATH and os.path.exists(where), str(where))
    chk("crash report names the version",
        ("Version:  " + lh.VERSION) in io.open(where, encoding="utf-8").read())

    print("== rotation ==")
    with io.open(lh.LOG_PATH, "w", encoding="utf-8") as f:
        f.write("filler line\n" * 200000)
    chk("_rotate_log trims an oversized log", lh._rotate_log() is True)
    head = io.open(lh.LOG_PATH, encoding="utf-8").readline()
    chk("rotated log says so on line 1", "log rotated" in head, head.strip())
    chk("_rotate_log leaves a small log alone", lh._rotate_log() is False)

    print("== atomic json ==")
    tgt = os.path.join(tmp, "deep", "side.json")
    chk("_write_json_atomic creates the folder and the file",
        lh._write_json_atomic(tgt, {"k": [1, 2]}) is True
        and json.load(io.open(tgt, encoding="utf-8")) == {"k": [1, 2]})
    chk("_write_json_atomic leaves no temp file behind",
        not [f for f in os.listdir(os.path.dirname(tgt)) if f.endswith(".tmp")])
    # a path that cannot be created must return False, not raise. Before this
    # phase the failure handler referenced `tmp` before it was assigned and
    # raised UnboundLocalError out of its own except block.
    chk("_write_json_atomic returns False on an impossible path",
        lh._write_json_atomic(os.path.join(tgt, "under-a-file.json"),
                              {"k": 1}) is False)

    print("== a damaged config is kept, never silently replaced ==")
    with io.open(lh.CFG_PATH, "w", encoding="utf-8") as f:
        f.write("{not json at all")
    chk("load_cfg falls back to defaults", lh.load_cfg() == {})
    chk("…and keeps the damaged file aside",
        os.path.exists(lh.CFG_PATH + ".corrupt"))
    chk("…without having overwritten the original",
        io.open(lh.CFG_PATH, encoding="utf-8").read() == "{not json at all")
finally:
    for n, v in saved.items():
        setattr(lh, n, v)

print("== functions are written through too, to EVERY copy ==")
real_save = lhconfig.save_cfg
lh.save_cfg = lambda cfg: None
chk("patching lh.save_cfg reaches lockhunter.config",
    lhconfig.save_cfg is lh.save_cfg)
lh.save_cfg = real_save
chk("…and restoring it puts the real one back", lhconfig.save_cfg is real_save)

real_log = lhlog.log
lh.log = lambda m: m
chk("patching lh.log reaches lockhunter.logging_setup", lhlog.log is lh.log)
lh.log = real_log

print("== the façade covers EVERY name it re-exports ==")
# Derived from the filesystem, not typed out: a list written once and never
# grown walks a shrinking fraction of the package as more modules land, and
# stays green while a whole module sits outside the map.
_PKG_MODULES = []
for _root, _dirs, _files in os.walk(os.path.join(_paths.REPO_ROOT, "lockhunter")):
    _dirs[:] = [_d for _d in _dirs if _d != "__pycache__"]
    for _f in sorted(_files):
        if _f.endswith(".py") and _f != "__init__.py":
            _rel = os.path.relpath(os.path.join(_root, _f), _paths.REPO_ROOT)
            _PKG_MODULES.append(_rel[:-3].replace(os.sep, "."))
# This used to compare lh._package_home() against a filesystem walk using the
# SAME predicate the map is built from, which cannot fail: breaking the
# write-through for one module (or for 42 of the 45) left it green. So do the
# thing instead of describing it — assign a sentinel to every shared name and
# look for it in every module that was holding the old object.
_holders = {}
for _mn in _PKG_MODULES:
    _m = importlib.import_module(_mn)
    for _n, _v in vars(_m).items():
        if _n.startswith("__") or isinstance(_v, _types.ModuleType):
            continue                     # stdlib module objects are not app names
        if hasattr(lh, _n) and getattr(lh, _n) is _v:
            _holders.setdefault(_n, []).append(_m)

_stale, _unrestored = [], []
for _n, _mods in sorted(_holders.items()):
    _orig = getattr(lh, _n)
    _sent = object()
    setattr(lh, _n, _sent)
    for _m in _mods:
        if vars(_m).get(_n, None) is not _sent:
            _stale.append("%s (%s)" % (_n, _m.__name__))
    setattr(lh, _n, _orig)
    for _m in _mods:
        if vars(_m).get(_n, None) is not _orig:
            _unrestored.append("%s (%s)" % (_n, _m.__name__))

chk("assigning lock_hunter.X reaches all %d modules holding X (%d names)"
    % (len(_PKG_MODULES), len(_holders)), not _stale,
    "%d did not see it: %s" % (len(_stale), _stale[:6]))
chk("…and assigning the original back restores every one of them",
    not _unrestored, "%d left patched: %s" % (len(_unrestored), _unrestored[:6]))
chk("the shared-name set is not trivially small", len(_holders) > 100,
    str(len(_holders)))
chk("every module on disk was reached", len(_PKG_MODULES) >= 36,
    str(len(_PKG_MODULES)))

print("== the constants are restored ==")
chk("APP_DIR is back under the home directory",
    lh.APP_DIR.endswith(".lockhunter") and lhpaths.APP_DIR == lh.APP_DIR)

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
