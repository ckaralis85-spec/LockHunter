"""The build contract: `python lock_hunter.py --write-version-file` and
`--extract-icon`.

Nothing tested these before, and both are load-bearing:

  * "Install LockHunter.bat" and "DEVELOPER ONLY - Build EXE.bat" call them
    to give the built .exe its Windows version resource and its icon. A bare
    PyInstaller onefile exe with no version metadata is a well-known
    antivirus heuristic trigger, so a silent failure here does not just look
    untidy — it gets the release flagged.
  * Both fire from `if __name__ == "__main__"` blocks in the FIRST 120 LINES
    of lock_hunter.py, BEFORE the tkinter import, and exit the process. They
    must keep working on an interpreter with no GUI toolkit.
  * `--extract-icon` currently finds the icon by reading its own source file
    and regex-scraping the _ICO_B64 literal out of it. The moment that
    constant moves into a module, the regex matches nothing, the handler
    exits 1, and the build produces an unbranded .exe. Nothing would have
    caught that. This does.
  * `package_release.bat` reads the version with
    `findstr /b /c:"VERSION = " lock_hunter.py`, so exactly one line may
    begin that way.

Run: python tests/test_entrypoints.py
"""
import ast
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

import _paths
import _source

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


GOLDEN = os.path.join(_paths.TESTS_DIR, "golden")
SRC = io.open(_paths.LOCK_HUNTER, encoding="utf-8").read()
# Several checks below are about what lock_hunter.py must NOT contain, so
# SRC stays the monolith alone. ALL_SRC is every application source, for
# the checks whose subject moved into the package (see tests/_source.py).
ALL_SRC = "\n".join(io.open(_p, encoding="utf-8").read()
                    for _p in _source.sources())
VSRC = io.open(_paths.VERSION_FILE, encoding="utf-8").read()
VERSION = re.search(r'^VERSION = "([^"]+)"', VSRC, re.M).group(1)


def run_entry(args, env=None, cwd=None):
    e = dict(os.environ)
    e.pop("PYTHONPATH", None)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, _paths.LOCK_HUNTER] + args,
                          capture_output=True, text=True, timeout=180,
                          env=e, cwd=cwd or _paths.REPO_ROOT)



def _copy_tree_without(dst, missing):
    """A copy of what the app needs to START, with one part of the package
    removed — a zip the user extracted incompletely. Only lock_hunter.py and
    lockhunter/ are copied; the rest of the repo is test fixtures the app
    never opens."""
    os.makedirs(dst)
    shutil.copy2(_paths.LOCK_HUNTER, os.path.join(dst, "lock_hunter.py"))
    shutil.copytree(os.path.join(_paths.REPO_ROOT, "lockhunter"),
                    os.path.join(dst, "lockhunter"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    victim = os.path.join(dst, *missing.split("/"))
    (shutil.rmtree if os.path.isdir(victim) else os.remove)(victim)
    return os.path.join(dst, "lock_hunter.py")


print("== a half-extracted package says so, in words ==")
# The shapes are derived from the filesystem, not typed out, so a sub-package
# added by a later phase is covered without anyone remembering. Each is booted
# as a real subprocess with that part deleted.
_PKG = os.path.join(_paths.REPO_ROOT, "lockhunter")
_subpkgs = sorted(d for d in os.listdir(_PKG)
                  if d != "__pycache__" and os.path.isdir(os.path.join(_PKG, d)))
_shapes = ["lockhunter"] + ["lockhunter/" + f for f in sorted(os.listdir(_PKG))
                            if f.endswith(".py") and f != "__init__.py"]
_shapes += ["lockhunter/" + d for d in _subpkgs]
chk("there is at least one sub-package to check", bool(_subpkgs), str(_subpkgs))
for _missing in _shapes:
    _tmp = tempfile.mkdtemp(prefix="lh_partial_")
    try:
        _script = _copy_tree_without(os.path.join(_tmp, "tree"), _missing)
        _e = dict(os.environ)
        _e.pop("PYTHONPATH", None)
        # NO DISPLAY on purpose. With one, the guard does what it should for a
        # real user — opens a Tk message box and waits for a click — and eats
        # the whole timeout.
        _e.pop("DISPLAY", None)
        _r = subprocess.run([sys.executable, _script], capture_output=True,
                            text=True, timeout=60, env=_e,
                            cwd=os.path.dirname(_script))
        _out = (_r.stdout or "") + (_r.stderr or "")
        chk("missing %s -> the friendly message" % _missing,
            "Lock Hunter is missing part of itself" in _out,
            _out.strip().splitlines()[-1] if _out.strip() else "(no output)")
        chk("missing %s -> exit code 2, not a traceback" % _missing,
            _r.returncode == 2 and "Traceback" not in _out,
            "rc=%s" % _r.returncode)
    finally:
        shutil.rmtree(_tmp, ignore_errors=True)

print("== both build scripts refuse to start on a half-extracted package ==")
for _bat in ("DEVELOPER ONLY - Build EXE.bat", "Install LockHunter.bat"):
    _txt = io.open(os.path.join(_paths.REPO_ROOT, _bat), encoding="utf-8",
                   errors="replace").read()
    for _sub in _subpkgs:
        chk("%s checks for lockhunter\\%s\\" % (_bat, _sub),
            ("lockhunter\\%s\\" % _sub) in _txt,
            "no check for the %s sub-package" % _sub)
    # EVERY line, not "at least one". `b"\r\n" in raw` was satisfied by a
    # 404-line file with 403 CRLF and one bare LF, which is exactly the shape
    # a Python edit leaves behind when it touches one line.
    _raw = io.open(os.path.join(_paths.REPO_ROOT, _bat), "rb").read()
    chk("%s is CRLF on every line, as Windows needs" % _bat,
        b"\r\n" in _raw and _raw.count(b"\n") == _raw.count(b"\r\n"),
        "%d LF vs %d CRLF" % (_raw.count(b"\n"), _raw.count(b"\r\n")))

# and every sub-package must be reachable through an import guard, so a
# missing one produces the message rather than a traceback.
#
# This used to slice the source at the first "except Exception as _e:" and
# look for the imports in the text before it. That silently stopped testing
# anything the moment the guards were split in two (the version number is now
# imported by itself, first, so the argv fast paths can run before the rest of
# the package is touched) — the slice landed on the narrow guard and every
# sub-package "failed". Walk the syntax tree instead: find EVERY top-level
# try/except that calls _incomplete_install, and collect what it imports.
def _guarded_imports(src):
    """Module names imported inside a top-level guard that ends in
    _incomplete_install(). Returns (names, guard_count)."""
    names, guards = set(), 0
    for node in ast.parse(src).body:
        if not isinstance(node, ast.Try):
            continue
        calls = {getattr(c.func, "id", None)
                 for h in node.handlers for c in ast.walk(h)
                 if isinstance(c, ast.Call)}
        if "_incomplete_install" not in calls:
            continue
        guards += 1
        for sub in ast.walk(node):
            if isinstance(sub, ast.Import):
                names.update(a.name for a in sub.names)
            elif isinstance(sub, ast.ImportFrom) and sub.module:
                names.update("%s.%s" % (sub.module, a.name) for a in sub.names)
                names.add(sub.module)
    return names, guards


_guarded, _nguards = _guarded_imports(SRC)
chk("there is more than one import guard", _nguards >= 2, "%d found" % _nguards)
chk("the guards catch more than ImportError",
    "except Exception as _e:" in SRC and "except ImportError as _e:" not in SRC)
chk("the version number is imported inside a guard",
    "lockhunter.version.VERSION" in _guarded or "lockhunter.version" in _guarded)
for _sub in _subpkgs:
    chk("the import guard covers lockhunter.%s" % _sub,
        any(n.startswith("lockhunter.%s." % _sub) for n in _guarded),
        "nothing under lockhunter.%s is imported inside a guard" % _sub)

print("== both build scripts import the app before freezing it ==")
# The preflight above proves each part of the package EXISTS. It cannot tell
# that one of them is DAMAGED: a zero-byte module produced rc 0 from
# PyInstaller, an empty warn- file, a SUCCESS message and an .exe that died on
# launch. Importing the app once, first, is what catches that.
for _bat in ("DEVELOPER ONLY - Build EXE.bat", "Install LockHunter.bat"):
    _txt = io.open(os.path.join(_paths.REPO_ROOT, _bat), "rb").read().decode("utf-8")
    chk("%s imports lock_hunter before building" % _bat,
        'python -c "import lock_hunter"' in _txt)
    chk("%s stops when that import fails" % _bat,
        "goto :import_failed" in _txt and "\n:import_failed" in _txt)
    _i = _txt.find('python -c "import lock_hunter"')
    _j = _txt.lower().find("pyinstaller --onefile")
    if _j < 0:
        _j = _txt.lower().find("pyinstaller %pkg_opt%")
    chk("…and it does so BEFORE pyinstaller runs", 0 <= _i < _j,
        "import at %d, pyinstaller at %d" % (_i, _j))

print("== the version literal package_release.bat scrapes ==")
starts = [l for l in VSRC.splitlines() if l.startswith("VERSION = ")]
chk("exactly one line of lockhunter/version.py begins 'VERSION = '",
    len(starts) == 1, str(starts))
chk("lock_hunter.py no longer states a version of its own",
    not [l for l in SRC.splitlines() if l.startswith("VERSION = ")])
bat = io.open(os.path.join(_paths.REPO_ROOT, "package_release.bat"),
              encoding="utf-8", errors="replace").read()
chk("package_release.bat scrapes the file the version actually lives in",
    "findstr /b /c:\"VERSION = \" lockhunter\\version.py" in bat)
chk("…and it parses as x.y.z", bool(re.fullmatch(r"\d+\.\d+\.\d+", VERSION)), VERSION)

print("== --write-version-file ==")
tmp = tempfile.mkdtemp(prefix="lh-entry-")
out = os.path.join(tmp, "version_info.txt")
r = run_entry(["--write-version-file", out])
chk("exits 0", r.returncode == 0, r.stderr[-300:])
chk("writes the file", os.path.isfile(out))
got = io.open(out, encoding="ascii").read() if os.path.isfile(out) else ""
parts = (VERSION.split(".") + ["0", "0", "0"])[:3]
tup = "({0}, {1}, {2}, 0)".format(*(int(x or 0) for x in parts))
want = (io.open(os.path.join(GOLDEN, "version_info.template.txt"), encoding="ascii")
        .read().replace("{TUPLE}", tup).replace("{VERSION}", VERSION))
chk("byte-identical to the golden template rendered at this version",
    got == want, "%d bytes vs %d" % (len(got), len(want)))
chk("carries the version PyInstaller will stamp on the exe",
    ("'FileVersion', '%s'" % VERSION) in got)

print("== --extract-icon ==")
ico = os.path.join(tmp, "out.ico")
r = run_entry(["--extract-icon", ico])
chk("exits 0", r.returncode == 0, r.stderr[-300:])
chk("writes the file", os.path.isfile(ico))
if os.path.isfile(ico):
    data = open(ico, "rb").read()
    want_ico = open(os.path.join(GOLDEN, "extracted_icon.expected.ico"), "rb").read()
    chk("byte-identical to the golden icon",
        hashlib.md5(data).hexdigest() == hashlib.md5(want_ico).hexdigest(),
        "%s vs %s" % (hashlib.md5(data).hexdigest()[:12],
                      hashlib.md5(want_ico).hexdigest()[:12]))
    chk("is a real Windows .ico (magic 00 00 01 00)", data[:4] == b"\x00\x00\x01\x00")
    chk("holds more than one resolution", len(data) > 20000, str(len(data)))

print("== --extract-icon no longer reads its own source ==")
# Ask the parser, not the text — the explanatory comment mentions the old
# pattern by name, and a substring check trips over its own documentation.
import ast as _ast
_assigned = set()
for _n in _ast.parse(SRC).body:
    if isinstance(_n, _ast.Assign):
        for _t in _n.targets:
            if isinstance(_t, _ast.Name):
                _assigned.add(_t.id)
chk("lock_hunter.py no longer defines the icon blobs itself",
    not ({"_ICO_B64", "_PNG256_B64"} & _assigned), str(sorted(_assigned & {"_ICO_B64", "_PNG256_B64"})))
chk("…and the source-scraping regex is gone from the handler",
    'search(r"_ICO_B64' not in SRC and "re.search(r\"_ICO_B64" not in SRC)
chk("…and it asks the module that owns the data instead",
    "from lockhunter.assets import asset_bytes" in SRC)
# A byte ceiling of 1,000,000 on a 493KB file could not fail for what it
# names: pasting the whole 68KB icon payload back in under a different name
# left it green. Look for the payload itself — a long run of base64 in a
# string literal is what a re-inlined blob looks like, whatever it is called.
_blobs = []
for _n in ast.walk(ast.parse(SRC)):
    if isinstance(_n, ast.Constant) and isinstance(_n.value, str):
        _v = "".join(_n.value.split())
        if len(_v) > 4096 and re.fullmatch(r"[A-Za-z0-9+/=]+", _v):
            _blobs.append("line %d, %d chars" % (_n.lineno, len(_v)))
    elif isinstance(_n, (ast.Tuple, ast.List)):
        _j = "".join("".join(str(e.value).split()) for e in _n.elts
                     if isinstance(e, ast.Constant) and isinstance(e.value, str))
        if len(_j) > 4096 and re.fullmatch(r"[A-Za-z0-9+/=]+", _j or "x"):
            _blobs.append("line %d, %d chars (joined)" % (_n.lineno, len(_j)))
chk("no base64 blob of any name is inlined in lock_hunter.py", not _blobs,
    str(_blobs[:3]))

print("== both helpers run with NO GUI toolkit available ==")
# Shadow tkinter with a module that raises, then check the helpers still work.
# This is the property that matters: they must not import the GUI to answer.
shadow = os.path.join(tmp, "shadow")
os.makedirs(shadow, exist_ok=True)
io.open(os.path.join(shadow, "tkinter.py"), "w").write(
    "raise ImportError('tkinter deliberately unavailable in this test')\n")
env = {"PYTHONPATH": shadow}
r1 = run_entry(["--write-version-file", os.path.join(tmp, "v2.txt")], env=env)
chk("--write-version-file works without tkinter", r1.returncode == 0, r1.stderr[-200:])
r2 = run_entry(["--extract-icon", os.path.join(tmp, "i2.ico")], env=env)
chk("--extract-icon works without tkinter", r2.returncode == 0, r2.stderr[-200:])
if r2.returncode == 0:
    chk("…and the icon is still byte-identical",
        open(os.path.join(tmp, "i2.ico"), "rb").read() ==
        open(os.path.join(GOLDEN, "extracted_icon.expected.ico"), "rb").read())
# and prove the shadow really would have bitten
r3 = subprocess.run([sys.executable, "-c", "import tkinter"],
                    capture_output=True, env=dict(os.environ, PYTHONPATH=shadow))
chk("(control) the shadow does block a real tkinter import", r3.returncode != 0)

print("== both helpers run with NO third-party package installed at all ==")
# The property this pins is stronger than "no Tk", and it is the one that
# actually broke: the build .bat runs these two helpers BEFORE the .exe
# exists, on whatever interpreter is on PATH. A refactor that moved the wide
# `import lockhunter.<everything>` block above the argv fast paths made both
# of them import requests/curl_cffi/PIL, so a machine with none of them
# installed got "missing a required library" and exit 2 — from a helper whose
# whole job is to write a text file. Nothing in the estate noticed, because
# every machine that runs the estate HAS the dependencies.
#
# The shadow list is derived from requirements.txt, so adding a dependency
# without thinking about the build helpers fails here rather than on a user's
# build machine.
_DIST_TO_IMPORT = {"requests": "requests", "pillow": "PIL",
                   "openpyxl": "openpyxl", "curl_cffi": "curl_cffi",
                   "pystray": "pystray"}
_reqs = []
for _ln in io.open(os.path.join(_paths.REPO_ROOT, "requirements.txt"),
                   encoding="utf-8"):
    _ln = _ln.split("#")[0].strip()
    if _ln:
        _reqs.append(re.split(r"[<>=!\[]", _ln)[0].strip().lower())
_unmapped = sorted(d for d in _reqs if d not in _DIST_TO_IMPORT)
chk("every requirements.txt entry is in the shadow map", not _unmapped,
    "unmapped: %s — add it to _DIST_TO_IMPORT" % _unmapped)

nodeps = os.path.join(tmp, "nodeps")
os.makedirs(nodeps, exist_ok=True)
_shadowed = sorted({_DIST_TO_IMPORT[d] for d in _reqs if d in _DIST_TO_IMPORT}
                   | {"tkinter"})
for _mod in _shadowed:
    io.open(os.path.join(nodeps, _mod + ".py"), "w").write(
        "raise ImportError('%s deliberately unavailable in this test')\n" % _mod)
env2 = {"PYTHONPATH": nodeps}
chk("shadowing %d modules" % len(_shadowed), bool(_shadowed), str(_shadowed))

r4 = run_entry(["--write-version-file", os.path.join(tmp, "v3.txt")], env=env2)
chk("--write-version-file works with no third-party packages",
    r4.returncode == 0, "exit %s: %s" % (r4.returncode, (r4.stdout + r4.stderr)[-300:]))
if r4.returncode == 0:
    chk("…and the version file is still byte-identical",
        io.open(os.path.join(tmp, "v3.txt"), "rb").read() ==
        io.open(os.path.join(tmp, "v2.txt"), "rb").read())

r5 = run_entry(["--extract-icon", os.path.join(tmp, "i3.ico")], env=env2)
chk("--extract-icon works with no third-party packages",
    r5.returncode == 0, "exit %s: %s" % (r5.returncode, (r5.stdout + r5.stderr)[-300:]))
if r5.returncode == 0:
    chk("…and the icon is still byte-identical",
        io.open(os.path.join(tmp, "i3.ico"), "rb").read() ==
        io.open(os.path.join(GOLDEN, "extracted_icon.expected.ico"), "rb").read())

# and prove each shadow really would have bitten
_bit = []
for _mod in _shadowed:
    _r = subprocess.run([sys.executable, "-c", "import " + _mod],
                        capture_output=True,
                        env=dict(os.environ, PYTHONPATH=nodeps))
    if _r.returncode == 0:
        _bit.append(_mod)
chk("(control) every shadow blocks its real module", not _bit,
    "these imported anyway: %s" % _bit)

print("== the project's GitHub identity is stated once and consistently ==")
# GITHUB_REPO drives the daily update check, the Help links and the issues
# link. The same slug is ALSO hard-coded a second time, inside the
# --write-version-file writer's LegalCopyright string, and repeated in three
# documents. Nothing tied them together, so repointing the repo silently left
# the .exe's embedded copyright pointing at the old one.
repo = re.search(r'^GITHUB_REPO = "([^"]+)"', ALL_SRC, re.M).group(1)
chk("GITHUB_REPO is set", bool(repo) and "/" in repo, repo)
chk("the version resource's LegalCopyright names the same repo",
    ("github.com/%s" % repo) in got, repo)
for doc in ("README.txt", "README.md", "HOW-TO-INSTALL.md"):
    text = io.open(os.path.join(_paths.REPO_ROOT, doc), encoding="utf-8").read()
    stale = re.findall(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", text)
    def _norm(m):
        m = m.rstrip(".")
        return m[:-4] if m.endswith(".git") else m       # clone URLs carry .git
    wrong = sorted({_norm(m) for m in stale if _norm(m).lower() != repo.lower()})
    chk("%s points only at %s" % (doc, repo), not wrong, str(wrong))

print("== they run from another working directory ==")
elsewhere = tempfile.mkdtemp(prefix="lh-cwd-")
r = run_entry(["--extract-icon", os.path.join(elsewhere, "x.ico")], cwd=elsewhere)
chk("--extract-icon does not depend on the current directory",
    r.returncode == 0 and os.path.isfile(os.path.join(elsewhere, "x.ico")),
    r.stderr[-200:])

shutil.rmtree(tmp, ignore_errors=True)
shutil.rmtree(elsewhere, ignore_errors=True)
print()
print("RESULT:", "ALL PASS" if not FAILS else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
