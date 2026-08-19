"""Static checks on the Windows .bat files.

They cannot be executed here, and one class of bug in them is invisible on
reading: inside a parenthesised `if ( ... )` block, cmd.exe ends the block at
the first unescaped `)` — even one inside an `echo` — so every line after it
runs unconditionally. That is what made the onefile build print the folder-
build message and `exit /b 0` before creating the Desktop shortcut.

Also verifies that every `goto :label` has a matching label, since a missing
one aborts the script mid-build with "The system cannot find the batch label".
"""
import glob
import os
import re
import sys

FAILS = []


def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond:
        FAILS.append(name)


HERE = os.path.dirname(os.path.abspath(__file__))
# The .bat files ship at the repo root; `tests/` is checked too so a stray
# helper script beside the suites is still linted.
REPO_ROOT = os.path.dirname(HERE)
ROOTS = [REPO_ROOT, HERE]
bats = []
_by_name = {}
for root in ROOTS:
    bats += sorted(glob.glob(os.path.join(root, "*.bat")))
for _p in bats:
    _by_name[os.path.basename(_p)] = open(_p, encoding="utf-8", errors="replace").read()
chk("found the batch files", bool(bats), str(ROOTS))


def strip_quoted(line):
    """Blank out double-quoted runs; parens inside quotes are safe."""
    return re.sub(r'"[^"]*"', lambda m: " " * len(m.group(0)), line)


for path in bats:
    name = os.path.basename(path)
    with open(path, encoding="utf-8", errors="surrogateescape") as f:
        raw = f.read()
    lines = raw.splitlines()

    # ---- 1. unescaped parentheses inside a parenthesised block
    depth = 0
    offenders = []
    for i, line in enumerate(lines, 1):
        body = strip_quoted(line)
        stripped = body.strip()
        low = stripped.lower()
        if low.startswith("rem ") or low == "rem" or stripped.startswith("::"):
            continue
        if depth > 0 and re.match(r"(?i)^\s*(echo|>>[^ ]+ echo)\b", stripped):
            # inside a block: any ( or ) in an echo must be escaped with ^
            for m in re.finditer(r"[()]", body):
                if m.start() == 0 or body[m.start() - 1] != "^":
                    offenders.append(f"{name}:{i}: {line.strip()[:70]}")
                    break
            continue
        # crude depth tracking on non-echo lines
        opens = len(re.findall(r"(?<!\^)\(", body))
        closes = len(re.findall(r"(?<!\^)\)", body))
        depth = max(0, depth + opens - closes)
    chk(f"{name}: no bare parens in an echo inside a block",
        not offenders, "; ".join(offenders[:3]))

    # ---- 2. every goto has a label
    labels = {m.group(1).lower()
              for m in re.finditer(r"(?im)^\s*:([a-z_][a-z0-9_]*)", raw)}
    labels.add("eof")
    gotos = {m.group(1).lower()
             for m in re.finditer(r"(?i)\bgoto\s+:?([a-z_][a-z0-9_]*)", raw)}
    missing = sorted(gotos - labels)
    chk(f"{name}: every goto has a label", not missing, str(missing))

    # ---- 3. labels are unique (cmd jumps to the FIRST, silently)
    seen, dupes = set(), []
    for m in re.finditer(r"(?im)^\s*:([a-z_][a-z0-9_]*)", raw):
        lab = m.group(1).lower()
        if lab in seen:
            dupes.append(lab)
        seen.add(lab)
    chk(f"{name}: no duplicate labels", not dupes, str(dupes))

    # ---- 4. parens balance overall. A bare "(" or ")" in an echo at depth 0
    # is harmless (cmd only counts them inside a block), so skip those.
    depth, bad = 0, False
    for line in lines:
        body = strip_quoted(line)
        st = body.strip()
        if st.lower().startswith("rem") or st.startswith("::"):
            continue
        if depth == 0 and re.match(r"(?i)^\s*(echo|>>[^ ]+ echo)\b", st):
            continue
        depth += len(re.findall(r"(?<!\^)\(", body))
        depth -= len(re.findall(r"(?<!\^)\)", body))
        if depth < 0:
            bad = True
            break
    chk(f"{name}: parentheses balance", not bad and depth == 0, f"depth={depth}")

print("\n=== the build script's two exit paths ===")
build = [p for p in bats if "Build EXE" in os.path.basename(p)]
chk("the build script is present", bool(build))
if build:
    with open(build[0], encoding="utf-8", errors="surrogateescape") as f:
        s = f.read()
    chk("the onedir branch is a goto, not an inline block",
        re.search(r'(?i)if\s+/I\s+"%~1"=="onedir"\s+goto\s+:onedir_success', s)
        is not None)
    chk("…and its target exists", re.search(r"(?im)^:onedir_success", s) is not None)
    # the DEFAULT path must still reach the shortcut code
    # split on the LABEL (line-anchored), not the goto that jumps to it
    head = re.split(r"(?m)^:onedir_success", s)[0]
    after = head.split('if not exist "dist\\LockHunter.exe" goto :build_failed')[-1]
    chk("the default build still creates the Desktop shortcut",
        "CreateShortcut" in after)
    chk("…and still opens the dist folder", 'start "" "%~dp0dist"' in after)
    chk("the default build is onefile",
        'set "PKG_OPT=--onefile"' in s and 'pyinstaller %PKG_OPT%' in s)

# v7.0.3: lock_hunter.py is no longer self-contained — it imports the
# lockhunter\ package beside it. If that folder is missing PyInstaller still
# exits 0 (a missing module is only a warning in build\...\warn-*.txt, which
# no script reads), the installer prints SUCCESS, and the .exe dies on launch
# with no icon and no version resource. Both build scripts must check for it.
# A `REM` inside a caret-continued command is NOT a comment: cmd.exe joins
# the lines first, so "REM ..." becomes arguments to whatever is being run.
# Caught after it was written into the pyinstaller invocation by hand.
for _bp in bats:
    _bs = open(_bp, encoding="utf-8", errors="replace").read()
    _lines = _bs.splitlines()
    _bad = []
    for _i in range(1, len(_lines)):
        _prev = _lines[_i - 1].rstrip()
        if _prev.endswith("^") and _lines[_i].strip().lower().startswith("rem "):
            _bad.append("%s:%d" % (os.path.basename(_bp), _i + 1))
    chk("%s: no REM inside a ^-continued command" % os.path.basename(_bp),
        not _bad, str(_bad))

_BUILDERS = ("install lockhunter.bat", "developer only - build exe.bat")
for _want in _BUILDERS:
    _src = {k.lower(): v for k, v in _by_name.items()}.get(_want)
    # A rename must not make the requirement vanish silently — assert the
    # script EXISTS before asserting what it contains.
    chk("%s is present" % _want, _src is not None, str(sorted(_by_name)))
    if not _src:
        continue
    for _need in ("lockhunter\\version.py", "lockhunter\\assets.py"):
        # Look for a real `if not exist ... <path>` guard, not merely the
        # path appearing somewhere: a comment mentioning it used to pass.
        _guard = re.search(
            r'(?im)^\s*if\s+not\s+exist\s+"[^"]*' + re.escape(_need) + r'"',
            _src)
        chk("%s refuses to build without %s" % (_want, _need),
            _guard is not None, "no `if not exist` guard for it")
    # and the guard has to come before the build actually starts
    _first_guard = min([m.start() for m in re.finditer(
        r'(?im)^\s*if\s+not\s+exist\s+"[^"]*lockhunter\\', _src)] or [10 ** 9])
    # the real invocation, not the word in a header comment
    _cmd = re.search(r'(?im)^\s*(?!REM\b)(?:%\w+%\s+-m\s+)?pyinstaller\s', _src)
    _build_at = _cmd.start() if _cmd else -1
    # …and verifies AFTER the build that it was actually bundled. PyInstaller
    # exits 0 for a missing module; without this a broken .exe ships as a
    # success. This is the check that would have caught the real one.
    chk("%s fails the build if lockhunter was not bundled" % _want,
        "missing module named lockhunter" in _src
        and "warn-LockHunter.txt" in _src,
        "no post-build check of PyInstaller's missing-module report")
    chk("%s checks for the package BEFORE building" % _want,
        _build_at < 0 or _first_guard < _build_at,
        "guard at %d, pyinstaller at %d" % (_first_guard, _build_at))


print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
