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
    chk("%s is CRLF, as Windows needs" % _bat,
        b"\r\n" in io.open(os.path.join(_paths.REPO_ROOT, _bat), "rb").read())

# and every sub-package must be reachable through the import guard, so a
# missing one produces the message rather than a traceback
_guard = SRC[:SRC.index("except Exception as _e:")]
chk("the guard catches more than ImportError",
    "except Exception as _e:" in SRC and "except ImportError as _e:" not in SRC)
for _sub in _subpkgs:
    chk("the import guard covers lockhunter.%s" % _sub,
        ("import lockhunter.%s." % _sub) in _guard,
        "nothing under lockhunter.%s is imported inside the guard" % _sub)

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
chk("the icon data is not in lock_hunter.py at all",
    len(SRC) < 1_000_000, "%d bytes" % len(SRC))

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
