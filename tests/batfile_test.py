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
for _name, _src in _by_name.items():
    if _name.lower() in ("install lockhunter.bat", "developer only - build exe.bat"):
        chk("%s refuses to build without the lockhunter package" % _name,
            "lockhunter\\version.py" in _src,
            "no check for lockhunter\\version.py")


print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
