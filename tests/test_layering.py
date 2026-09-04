"""The architectural rule, enforced: presentation code and everything else
stay on opposite sides of a line.

The refactor's whole premise is that the seam already exists — that not one
of the 317 top-level functions in lock_hunter.py can see a widget. That is a
measurable property, so it is measured here rather than asserted in a
document. It passes against the monolith today, which makes it a genuine
regression guard from the first commit rather than an aspiration.

Three rules:

  1. No top-level function in lock_hunter.py references a tkinter name or a
     GUI class. This is what makes the service layer liftable.
  2. The headless servers (_PhoneServer, _WalledBridge, _MDNSResponder) stay
     free of tkinter. They are already dependency-injected; they must not
     acquire a widget on the way out of the monolith.
  3. Once the package exists: no module under lockhunter/ outside
     lockhunter/gui/ may import tkinter, and nothing inside the package may
     import the root shim (that would be a cycle).

Run: python tests/test_layering.py
"""
import ast
import io
import os
import sys

import _paths
import _source

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


TK_NAMES = {"tk", "ttk", "messagebox", "filedialog", "tkfont",
            "simpledialog", "scrolledtext", "ImageTk"}
GUI_CLASSES = {"LockHunter", "FlatButton", "Tooltip"}


def bound_names(fn):
    """Names local to a function: parameters, assignments, imports.

    Without this, two functions that take a parameter literally called `tk`
    (_token_occurs and _match_tokens both do) look like they touch tkinter.
    """
    out = set()
    a = fn.args
    for x in list(a.posonlyargs) + list(a.args) + list(a.kwonlyargs):
        out.add(x.arg)
    if a.vararg:
        out.add(a.vararg.arg)
    if a.kwarg:
        out.add(a.kwarg.arg)
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for al in n.names:
                out.add((al.asname or al.name).split(".")[0])
    return out


def gui_refs(fn):
    local = bound_names(fn)
    hits = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            if n.id in TK_NAMES and n.id not in local:
                hits.append("%s (line %d)" % (n.id, n.lineno))
            elif n.id in GUI_CLASSES:
                hits.append("%s (line %d)" % (n.id, n.lineno))
    return hits


print("== rule 1: the service layer cannot see a widget ==")
# Checked across EVERY application source. Reading lock_hunter.py alone was
# the whole app once; as the refactor empties that file the rule would
# quietly go from checking 317 functions to checking a handful — still
# green, and no longer a guard. lockhunter/gui/ is exempt: that is the layer
# allowed to draw.
SRC = io.open(_paths.LOCK_HUNTER, encoding="utf-8").read()
tree = ast.parse(SRC)
# Every function, not only the top-level ones. Iterating tree.body skipped
# every method of every class, so a widget call inside a service class was
# exempt — and the GUI split still ahead will add more classes, not fewer.
top, offenders = [], []
for _p in _source.sources():
    if os.sep + "gui" + os.sep in _p:
        continue
    _base = os.path.basename(_p)
    _tree = ast.parse(io.open(_p, encoding="utf-8").read())
    # The GUI classes have not moved out of lock_hunter.py yet, and they are
    # allowed to draw. Skip their bodies — everything else in the file, and
    # every method of every OTHER class, is in scope.
    _nodes = []
    for _n in ast.iter_child_nodes(_tree):
        if isinstance(_n, ast.ClassDef) and _n.name in GUI_CLASSES:
            continue
        _nodes.extend(ast.walk(_n))
    for f in _nodes:
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            top.append(f)
            hits = gui_refs(f)
            if hits:
                offenders.append(("%s::%s" % (_base, f.name), hits))
chk("no function anywhere references tkinter or a GUI class (%d checked)" % len(top),
    not offenders, str(offenders[:4]))
chk("…and that is far more functions than the top-level-only walk saw",
    len(top) > 380,
    "%d functions" % len(top))

print("== rule 2: the headless servers stay headless ==")
# They moved into lockhunter/phone/ and lockhunter/walled/ in Phase 4, so look
# for them wherever they are now rather than only in lock_hunter.py. The rule
# is about the classes, not about which file holds them.
classes = {}
for _p in _source.sources():
    for n in ast.parse(io.open(_p, encoding="utf-8").read()).body:
        if isinstance(n, ast.ClassDef) and n.name not in classes:
            classes[n.name] = n
for cname in ("_PhoneServer", "_WalledBridge", "_MDNSResponder"):
    c = classes.get(cname)
    if c is None:
        chk("%s exists" % cname, False, "class not found")
        continue
    hits = []
    for n in ast.walk(c):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in TK_NAMES:
            hits.append("%s@%d" % (n.id, n.lineno))
        if isinstance(n, ast.Name) and n.id in GUI_CLASSES:
            hits.append("%s@%d" % (n.id, n.lineno))
    chk("%s has no tkinter or GUI-class reference" % cname, not hits, str(hits[:4]))

print("== rule 2b: nothing at the repo root may shadow a stdlib module ==")
# lock_hunter.py now puts its own directory on sys.path so the package
# resolves however the file is reached. That means any .py added at the repo
# root would shadow a stdlib module of the same name for the whole process —
# for the app AND for anything that imports it. There is no collision today;
# this is what keeps it that way.
import sysconfig                                    # noqa: E402
# sys.stdlib_module_names is 3.10+. Lock Hunter documents 3.9 as its minimum,
# and on 3.9 the attribute is absent — which silently reduced this rule to a
# six-name list and let a socket.py at the repo root pass. Fall back to
# reading the stdlib directory.
if hasattr(sys, "stdlib_module_names"):
    _stdlib = set(sys.stdlib_module_names)
else:
    _stdlib = set(sys.builtin_module_names)
    _libdir = sysconfig.get_paths().get("stdlib") or ""
    if os.path.isdir(_libdir):
        for _e in os.listdir(_libdir):
            if _e.endswith(".py"):
                _stdlib.add(_e[:-3])
            elif os.path.isfile(os.path.join(_libdir, _e, "__init__.py")):
                _stdlib.add(_e)
chk("the stdlib name list is populated (not silently empty)",
    len(_stdlib) > 100, "%d names" % len(_stdlib))
_third = {"requests", "curl_cffi", "PIL", "openpyxl", "pystray", "playwright"}
_root_mods = {f[:-3] for f in os.listdir(_paths.REPO_ROOT)
              if f.endswith(".py")}
_root_pkgs = {d for d in os.listdir(_paths.REPO_ROOT)
              if os.path.isfile(os.path.join(_paths.REPO_ROOT, d, "__init__.py"))}
_clash = sorted((_root_mods | _root_pkgs) & (_stdlib | _third))
chk("no module or package at the repo root shadows an import the app uses",
    not _clash, str(_clash))

print("== rule 2c: every text file operation names its encoding ==")
# Windows opens text files in the ANSI code page, not UTF-8. This codebase is
# full of em-dashes, curly quotes and ✓ ★ ▶ ●, so an open() without an
# explicit encoding reads or writes the wrong bytes there - or raises. Cheap
# to require, invisible until someone runs on Windows.
_unencoded = []
for _root, _dirs, _files in os.walk(_paths.REPO_ROOT):
    _dirs[:] = [d for d in _dirs if d not in (".git", "__pycache__", "docs",
                                              "build", "dist", "stubs")]
    for _f in sorted(_files):
        if not _f.endswith(".py"):
            continue
        _p = os.path.join(_root, _f)
        try:
            _t = ast.parse(io.open(_p, encoding="utf-8").read())
        except Exception:
            continue
        for _n in ast.walk(_t):
            _kw = {k.arg for k in getattr(_n, "keywords", [])}
            if (isinstance(_n, ast.Call) and isinstance(_n.func, ast.Name)
                    and _n.func.id == "open"):
                _mode = ""
                if len(_n.args) > 1 and isinstance(_n.args[1], ast.Constant):
                    _mode = str(_n.args[1].value)
                if "b" not in _mode and "encoding" not in _kw:
                    _unencoded.append("%s:%d" % (os.path.relpath(_p, _paths.REPO_ROOT), _n.lineno))
            if (isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute)
                    and _n.func.attr in ("read_text", "write_text")
                    and "encoding" not in _kw):
                _unencoded.append("%s:%d" % (os.path.relpath(_p, _paths.REPO_ROOT), _n.lineno))
chk("no text open() without an explicit encoding", not _unencoded,
    "%d: %s" % (len(_unencoded), _unencoded[:6]))

print("== rule 3: the package layering (checked as it appears) ==")
PKG = os.path.join(_paths.REPO_ROOT, "lockhunter")
if not os.path.isdir(PKG):
    print("      lockhunter/ does not exist yet — rules 3a/3b have nothing to")
    print("      check. They start biting the moment the package appears.")
    chk("package layering rules are wired up and waiting", True)
else:
    mods = []
    for root, _dirs, files in os.walk(PKG):
        for f in files:
            if f.endswith(".py"):
                mods.append(os.path.join(root, f))
    bad_tk, bad_cycle = [], []
    for path in mods:
        rel = os.path.relpath(path, _paths.REPO_ROOT).replace(os.sep, "/")
        t = ast.parse(io.open(path, encoding="utf-8").read())
        in_gui = rel.startswith("lockhunter/gui/")
        for n in ast.walk(t):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                names = ([a.name for a in n.names]
                         + ([n.module] if isinstance(n, ast.ImportFrom) and n.module else []))
                for nm in names:
                    head = (nm or "").split(".")[0]
                    # This read `if head in ("tkinter", "PIL") and not in_gui
                    # and head == "tkinter"` — the trailing clause made the
                    # PIL half unreachable, so the tuple was decoration. PIL
                    # itself is fine outside the GUI (photo_scrub makes
                    # thumbnails headlessly); PIL.ImageTk is not, because it
                    # imports Tk. Name the real rule instead of a dead one.
                    if not in_gui and (head == "tkinter"
                                       or (nm or "").startswith("PIL.ImageTk")
                                       or nm == "ImageTk"):
                        bad_tk.append("%s imports %s" % (rel, nm))
                    if head == "lock_hunter":
                        bad_cycle.append("%s imports the root shim" % rel)
    chk("no module outside lockhunter/gui/ imports tkinter or PIL.ImageTk (%d modules)"
        % len(mods),
        not bad_tk, str(bad_tk[:4]))
    chk("nothing inside the package imports the root shim (no cycle)",
        not bad_cycle, str(bad_cycle[:4]))

    # lockhunter/text/ is the pure-text layer: no network, no database, no
    # probes. It stopped being one when urls.py imported
    # lockhunter.marketplaces.probes for _canon_ebay_url, which made
    # lockhunter/database.py - an importer of text.urls - unloadable without
    # requests installed.
    LEAF = "lockhunter/text/"
    ALLOWED = ("lockhunter.text", "lockhunter.paths", "lockhunter.config",
               "lockhunter.errors", "lockhunter.version")
    bad_leaf = []
    for path in mods:
        rel = os.path.relpath(path, _paths.REPO_ROOT).replace(os.sep, "/")
        if not rel.startswith(LEAF):
            continue
        for n in ast.walk(ast.parse(io.open(path, encoding="utf-8").read())):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                names = ([a.name for a in n.names]
                         + ([n.module] if isinstance(n, ast.ImportFrom)
                            and n.module else []))
                for nm in names:
                    if not (nm or "").startswith("lockhunter"):
                        continue
                    if not any(nm == a or nm.startswith(a + ".")
                               for a in ALLOWED):
                        bad_leaf.append("%s imports %s" % (rel, nm))
    chk("lockhunter/text/ imports nothing above itself", not bad_leaf,
        str(sorted(set(bad_leaf))[:4]))

# --- 4. no suite may hard-code one machine's absolute paths ---------------
#
# _paths.py exists precisely because the suites grew up outside a repo and
# carried paths like "/home/claude/lockhunter/lock_hunter.py". One driver
# still did: tests/e2e_phone2.cjs read /home/claude/phonepage/*.json — the
# PARENT of wherever the repo sits. On the machine where it was written a
# stale folder of that name existed, so the suite passed for a long time by
# reading a DIFFERENT tree's fixtures. On a clean checkout it died with
# ENOENT, and on Windows — the platform Lock Hunter ships on — it could never
# have run at all. Passing for the wrong reason is worse than failing.
import glob as _glob                                            # noqa: E402
import re as _re                                                # noqa: E402
# A machine path only matters when something OPENS it. Windows-shaped
# literals are legitimate test DATA here (wake_bat_test.py feeds simulated
# "C:\\Lock Hunter\\" paths to its cmd.exe interpreter), so the rule is
# "an absolute POSIX path literal on a line that touches the filesystem".
_ABS = _re.compile(r"""['"](?:/home/|/Users/|/tmp/)""")
_FS = _re.compile(r"\b(?:open|readFileSync|writeFileSync|existsSync|readdirSync"
                  r"|mkdirSync|unlinkSync|realpath|listdir|makedirs|isfile|isdir"
                  r"|exists|Path|copyfile|rmtree)\s*\(""")
_offenders = []
for _pat in ("*.py", "*.cjs", "*.mjs"):
    for _f in _glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), _pat)):
        if os.path.basename(_f) == "_paths.py":
            continue        # the one module allowed to talk about real paths
        for _i, _line in enumerate(io.open(_f, encoding="utf-8",
                                           errors="replace").read().splitlines(), 1):
            _code = _line.split("#")[0].split("//")[0]
            if _ABS.search(_code) and _FS.search(_code):
                _offenders.append("%s:%d %s" % (os.path.basename(_f), _i,
                                                _line.strip()[:70]))
chk("no suite hard-codes a machine-specific absolute path",
    not _offenders, str(_offenders[:4]))

print()
print("RESULT:", "ALL PASS" if not FAILS else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
