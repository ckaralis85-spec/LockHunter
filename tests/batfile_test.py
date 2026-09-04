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

    # ---- 0. CRLF. cmd.exe is documented for CRLF and mishandles LF-only
    # batch files around labels and block ends; the four original scripts here
    # are CRLF and two later additions were not. Cheap to keep uniform.
    _rb = open(path, "rb").read()
    chk(f"{name}: CRLF line endings",
        _rb.count(b"\r\n") == _rb.count(b"\n"),
        "LF-only; cmd.exe can mis-jump labels in such a file")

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

# %~dp0 expands WITH a trailing backslash, so an argument written
# "%~dp0" ends ...LockHunter\" - and Windows argv parsing treats that
# backslash as escaping the closing quote. Everything after it is swallowed
# into the same argument. Passing --paths "%~dp0" to pyinstaller therefore ate
# the script name and the build died with "the following arguments are
# required: scriptname". `cd`, `if exist` and friends are cmd builtins and
# cope; anything handed to an external program does not.
def _win_argv(cmdline):
    """Split a command line the way Windows' CommandLineToArgvW does.

    Backslashes are literal EXCEPT before a quote: 2n backslashes + quote ->
    n backslashes and the quote toggles quoting; 2n+1 -> n backslashes and a
    LITERAL quote. That last rule is why an argument written "%~dp0" (which
    expands with a trailing backslash) escapes its own closing quote and
    swallows everything after it.
    """
    args, cur, in_q, i, started = [], [], False, 0, False
    while i < len(cmdline):
        c = cmdline[i]
        if c == "\\":
            n = 0
            while i < len(cmdline) and cmdline[i] == "\\":
                n += 1
                i += 1
            if i < len(cmdline) and cmdline[i] == '"':
                cur.append("\\" * (n // 2))
                if n % 2:
                    cur.append('"')          # escaped, stays literal
                    i += 1
                else:
                    in_q = not in_q
                    i += 1
                started = True
            else:
                cur.append("\\" * n)
                started = True
            continue
        if c == '"':
            in_q = not in_q
            started = True
            i += 1
            continue
        if c in " \t" and not in_q:
            if started:
                args.append("".join(cur))
                cur, started = [], False
            i += 1
            continue
        cur.append(c)
        started = True
        i += 1
    if started:
        args.append("".join(cur))
    return args


# Reconstruct the real pyinstaller command from each build script, expanding
# the variables the way cmd.exe would, and check the script name survives.
# This is the check that would have caught --paths "%~dp0" eating lock_hunter.py
# and failing with 'the following arguments are required: scriptname'.
_VARS = {
    "%~dp0": "C:\\Users\\me\\Downloads\\LockHunter\\",   # NOTE the trailing backslash
    "%PKG_OPT%": "--onefile",
    "%VER_OPT%": '--version-file "version_info.txt"',
    "%ICON_OPT%": '--icon "assets\\lpu_icon.ico"',
    "%DATA_OPT%": '--add-data "assets;assets" --add-data "lockhunter_phone.html;."',
    "%CURL_OPT%": "--hidden-import curl_cffi",
    "%LOG%": "build_exe_log.txt",
}
for _bp in bats:
    _bs = open(_bp, encoding="utf-8", errors="replace").read()
    # walk the lines: start at the pyinstaller command, keep joining while
    # the line ends with the ^ continuation character
    _blines = _bs.splitlines()
    _start = None
    for _i2, _l in enumerate(_blines):
        if re.match(r"(?i)^\s*(?!REM\b)(?:%\w+%\s+-m\s+)?pyinstaller\s", _l):
            _start = _i2
            break
    if _start is None:
        continue
    _parts, _i2 = [], _start
    while _i2 < len(_blines):
        _l = _blines[_i2].rstrip()
        if _l.endswith("^"):
            _parts.append(_l[:-1].strip())
            _i2 += 1
            continue
        _parts.append(_l.strip())
        break
    _joined = " ".join(x for x in _parts if x).split(">>")[0].strip()
    for _k, _v in _VARS.items():
        _joined = _joined.replace(_k, _v)
    _argv = _win_argv(_joined)
    _name = os.path.basename(_bp)
    chk("%s: the pyinstaller command still ends with the script" % _name,
        _argv and _argv[-1] == "lock_hunter.py", str(_argv[-3:]))
    chk("%s: no argument swallowed the rest of the line" % _name,
        not any(len(a) > 120 for a in _argv),
        str([a[:60] for a in _argv if len(a) > 120]))
    if "--paths" in _argv:
        _pv = _argv[_argv.index("--paths") + 1]
        chk("%s: --paths got a single sane directory" % _name,
            "lock_hunter.py" not in _pv and len(_pv) < 120, _pv[:90])

_BUILTIN_OK = ("cd ", "pushd ", "if exist", "if not exist", "set ")
for _bp in bats:
    _bs = open(_bp, encoding="utf-8", errors="replace").read()
    _bad = []
    for _i, _line in enumerate(_bs.splitlines(), 1):
        if '"%~dp0"' not in _line:
            continue
        _stripped = _line.strip().lower()
        if any(_stripped.startswith(_b) for _b in _BUILTIN_OK):
            continue
        _bad.append("%s:%d" % (os.path.basename(_bp), _i))
    chk("%s: no bare \"%%~dp0\" passed to an external command"
        % os.path.basename(_bp), not _bad, str(_bad))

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
