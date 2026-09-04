# -*- coding: utf-8 -*-
"""WAKE-FOR-SCRUB.bat - execution, simulation and mutation tests.

batfile_test.py already lints every .bat in the repo for the structural traps
(parens inside blocks, missing labels, REM after a caret). This suite covers
what is specific to this one script, which is unusual in two ways:

  * it GENERATES four PowerShell documents by echo-redirect, so a stray
    unescaped `|` or `>` is executed by cmd instead of written to the file, and
    the damage only shows up at 02:30 on the user's machine;
  * it is interactive, so its real behaviour is a function of what gets typed.

So rather than reading it and hoping, this does four passes:

  1. LINT        file shape, CRLF, and a metacharacter scan of every echo.
  2. SIMULATION  reproduces cmd.exe's echo-redirect semantics to rebuild the
                 four PowerShell documents, then checks each for balanced
                 quotes and braces and for the behaviour that matters
                 (WakeToRun present, the power request released in a finally,
                 the task pointed at the .ps1 launcher, and so on).
  3. EXECUTION   a small cmd.exe interpreter RUNS the .bat through every menu
                 path and every input, valid and invalid.
  4. MUTATION    breaks a COPY of the .bat fifteen ways. Every break must be
                 caught by passes 1-3.

Pass 4 exists because of this repo's own history: three silent failures this
month, two of them introduced by a fix. A check that cannot fail is not a
check, and the only way to know the difference is to break the thing on
purpose and watch the suite go red.

There is no Windows here, so what this CANNOT test is Task Scheduler,
powercfg and Add-Type actually working. Those need a real machine; see the
"Verify it on your machine" section of PHOTO-SCRUB.md.
"""
import io
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
BAT = os.path.join(REPO, "WAKE-FOR-SCRUB.bat")

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           ("  " + str(detail)) if not cond else ""))
    if not cond:
        FAILS.append(name)


# ===========================================================================
# a cmd.exe good enough to execute this one script
# ===========================================================================
class Cmd(object):
    """Implements exactly the constructs WAKE-FOR-SCRUB.bat uses, with the
    semantics that actually bite:

      * `set /p` leaves the variable UNCHANGED on empty input - which is why
        the script clears it first, and why "just press enter" must still
        yield the documented default;
      * an undefined %VAR% expands to nothing inside a batch file;
      * `if errorlevel N` is errorlevel >= N;
      * echo eats exactly one delimiter after the word `echo`;
      * `^` escapes the next character before echo ever sees the text.
    """

    def __init__(self, path, inputs, files, dp0, ps_rc=0, temp="C:\\Temp"):
        raw = io.open(path, "rb").read().decode("ascii")
        self.lines = raw.replace("\r\n", "\n").split("\n")
        while self.lines and self.lines[-1] == "":
            self.lines.pop()
        self.inputs = list(inputs)
        self.disk = dict(files)
        self.live = {}
        self.docs = []                    # every document written, in order
        self.exists = set(files)
        self.cwd, self.dp0, self.ps_rc = dp0.rstrip("\\"), dp0, ps_rc
        self.vars = {"TEMP": temp, "CD": dp0.rstrip("\\"),
                     "SystemRoot": "C:\\Windows"}
        self.err = 0
        self.out = []
        self.stack = []
        self.ran = []

    def expand(self, s):
        s = s.replace("%~dp0", self.dp0)
        return re.sub(r"%(\w+)%", lambda m: self.vars.get(
            m.group(1), str(self.err) if m.group(1).upper() == "ERRORLEVEL" else ""), s)

    @staticmethod
    def unescape(s):
        o, i = [], 0
        while i < len(s):
            if s[i] == "^" and i + 1 < len(s):
                o.append(s[i + 1]); i += 2
            else:
                o.append(s[i]); i += 1
        return "".join(o)

    def label_line(self, name):
        n = name.lower().lstrip(":")
        for i, l in enumerate(self.lines):
            t = l.strip()
            if t.startswith(":") and not t.startswith("::") and len(t) > 1:
                if t[1:].split()[0].lower() == n:
                    return i
        return None

    def run(self, max_steps=5000):
        i, steps = 0, 0
        while i < len(self.lines):
            steps += 1
            if steps > max_steps:
                raise RuntimeError("infinite loop: over %d steps" % max_steps)
            i = self.exec_line(self.lines[i], i)
            if i is None:
                return self
            i += 1
        return self

    def exec_line(self, line, i):
        s = line.strip()
        if not s or s.startswith("::") or s.upper() == "REM" or s.upper().startswith("REM "):
            return i
        if s.startswith("@"):
            s = s[1:]
        if s.startswith(":"):
            return i
        low = s.lower()

        m = re.match(r'^(>>?)\s*"([^"]+)"\s+echo(\.|\s)(.*)$', s)
        if m:
            mode, fn, sep, txt = m.groups()
            fn = self.expand(fn)
            body = "" if sep == "." else self.unescape(self.expand(txt))
            if mode == ">" or fn not in self.live:
                self.docs.append((fn, []))
                self.live[fn] = self.docs[-1][1]
            self.live[fn].append(body)
            self.disk[fn] = self.live[fn]
            self.exists.add(fn)
            return i

        if low.startswith("if "):
            return self.do_if(s[3:].strip(), i)
        if low.startswith("goto"):
            tgt = s.split(None, 1)[1].strip()
            if tgt.lower() in (":eof", "eof"):
                return self.stack.pop() if self.stack else None
            j = self.label_line(tgt)
            if j is None:
                raise RuntimeError("goto to missing label %r" % tgt)
            return j
        if low.startswith("call :"):
            tgt = s.split(None, 1)[1].strip()
            j = self.label_line(tgt)
            if j is None:
                raise RuntimeError("call to missing label %r" % tgt)
            self.stack.append(i)
            return j
        if low.startswith("exit /b"):
            rest = s[7:].strip()
            if rest:
                self.err = int(self.expand(rest) or 0)
            return self.stack.pop() if self.stack else None

        if low.startswith("set /p "):
            body = s[7:].strip().strip('"')
            name, _, _prompt = body.partition("=")
            val = self.inputs.pop(0) if self.inputs else ""
            if val != "":                  # empty input leaves it alone
                self.vars[name] = val
            return i
        if low.startswith("set /a "):
            name, _, expr = s[7:].strip().partition("=")
            self.vars[name.strip()] = str(int(eval(
                self.expand(expr), {"__builtins__": {}}, {})))
            return i
        if low.startswith("set "):
            body = s[4:].strip()
            if body.startswith('"') and body.endswith('"'):
                body = body[1:-1]
            name, eq, val = body.partition("=")
            if not eq:
                return i
            val = self.expand(val)
            if val == "":
                self.vars.pop(name, None)
            else:
                self.vars[name] = val
            return i

        if low.startswith("echo.") or low == "echo.":
            self.out.append(self.expand(s[5:])); return i
        if low.startswith("echo ") and "|" in s:
            left, _, right = s.partition("|")
            # NO rstrip on the echoed text: a trailing space before the pipe
            # would break the ^...$ anchors in the findstr regex, and that is
            # exactly the bug this models.
            self.run_pipe(self.expand(left[5:]), right.strip())
            return i
        if low.startswith("echo "):
            self.out.append(self.expand(s[5:])); return i
        if low == "echo":
            self.out.append("ECHO is on."); return i

        if low.startswith("powershell"):
            self.ran.append(self.expand(s)); self.err = self.ps_rc; return i
        if low.startswith("del "):
            for fn in re.findall(r'"([^"]+)"', s):
                fn = self.expand(fn)
                self.exists.discard(fn)
                self.disk.pop(fn, None)
                self.live.pop(fn, None)    # a later > starts a fresh document
            self.err = 0; return i
        if low.startswith("cd /d") or low.startswith("setlocal") or low == "pause":
            return i
        if low == "endlocal":
            return None
        raise RuntimeError("unhandled command: %r" % s)

    def run_pipe(self, text, cmd):
        if not cmd.lower().startswith("findstr"):
            raise RuntimeError("unhandled pipe target: %r" % cmd)
        args = cmd.split()
        pat = re.findall(r'/c:"([^"]*)"', cmd)
        if not pat:
            pat = re.findall(r'"([^"]*)"', cmd[len("findstr"):])
        pat = pat[0] if pat else ""
        hit = (re.search(pat, text) is not None) if "/r" in args else (pat in text)
        self.err = 0 if hit else 1

    def do_if(self, cond, i):
        neg = False
        if cond.lower().startswith("not "):
            neg, cond = True, cond[4:].strip()
        truth, rest = None, None
        for rx, fn in (
            (r'^exist\s+"([^"]+)"\s+(.*)$', lambda g: self.expand(g[0]) in self.exists),
            (r'^errorlevel\s+(\d+)\s+(.*)$', lambda g: self.err >= int(g[0])),
            (r'^defined\s+(\w+)\s+(.*)$',    lambda g: g[0] in self.vars),
        ):
            m = re.match(rx, cond, re.I)
            if m:
                truth, rest = fn(m.groups()), m.group(2)
                break
        if truth is None:
            m = re.match(r'^(".*?"|\S+)\s*==\s*(".*?"|\S+)\s+(.*)$', cond)
            if m:
                truth = self.expand(m.group(1)) == self.expand(m.group(2))
                rest = m.group(3)
        if truth is None:
            m = re.match(r'^(\S+)\s+(LSS|LEQ|EQU|NEQ|GEQ|GTR)\s+(\S+)\s+(.*)$',
                         cond, re.I)
            if m:
                a, op, b = self.expand(m.group(1)), m.group(2).upper(), self.expand(m.group(3))
                try:
                    a, b = int(a), int(b)
                except ValueError:
                    pass
                truth = {"LSS": a < b, "LEQ": a <= b, "EQU": a == b,
                         "NEQ": a != b, "GEQ": a >= b, "GTR": a > b}[op]
                rest = m.group(4)
        if truth is None:
            raise RuntimeError("unparsed if: %r" % cond)
        return self.exec_line(rest, i) if (truth != neg) else i


# ===========================================================================
# pass 1 + 2: lint the file, and rebuild the PowerShell it writes
# ===========================================================================
VARS = {"HOLDSEC": "14400", "HOLDMIN": "240", "LIMMIN": "270",
        "SCRUBTIME": "02:30", "HERE": "C:\\Lock Hunter\\",
        "PS1": "C:\\Temp\\lockhunter_wake.ps1"}
RED = re.compile(r'^\s*(>>?)\s*"([^"]+)"\s+echo(\.|\s)(.*)$')
# a plain echo may legitimately pipe into findstr; a GENERATED line may not
PIPELINE = re.compile(r'^echo [^|]*\| findstr [^>]*>nul$')


def documents(lines):
    """Rebuild every file the .bat writes, the way cmd.exe would."""
    docs, live = [], {}
    for l in lines:
        m = RED.match(l)
        if not m:
            continue
        mode, fn, sep, txt = m.groups()
        fn = re.sub(r"%(\w+)%", lambda k: VARS.get(k.group(1), "?"), fn)
        body = "" if sep == "." else re.sub(
            r"%(\w+)%", lambda k: VARS.get(k.group(1), ""), txt)
        if mode == ">" or fn not in live:
            docs.append((fn, []))
            live[fn] = docs[-1][1]
        live[fn].append(Cmd.unescape(body))
    return docs


def ps_balance(txt):
    """Balanced braces and parens, ignoring comments and quoted strings."""
    d, pair, i, n = {"{": 0, "(": 0}, {"}": "{", ")": "("}, 0, len(txt)
    while i < n:
        c = txt[i]
        if c == "#":
            while i < n and txt[i] != "\n":
                i += 1
            continue
        if c in "'\"":
            q = c; i += 1
            while i < n and txt[i] != q:
                i += 1
            i += 1; continue
        if c in "{(":
            d[c] += 1
        elif c in "})":
            d[pair[c]] -= 1
            if d[pair[c]] < 0:
                return "stray '%s'" % c
        i += 1
    bad = ["%d unclosed '%s'" % (v, k) for k, v in d.items() if v]
    return "; ".join(bad)


def lint(path, out):
    """out(name, cond, detail) -> None. Returns nothing; reports via out()."""
    raw = io.open(path, "rb").read().decode("ascii", "replace")
    out("CRLF throughout", raw.count("\r\n") == raw.count("\n"),
        "mixed line endings; cmd.exe mishandles LF-only .bat around labels")
    out("no tabs", "\t" not in raw)
    out("pure ASCII", all(ord(c) < 128 for c in raw),
        "a non-ASCII byte breaks on a cp437 console")
    lines = raw.split("\r\n")
    if lines and lines[-1] == "":
        lines.pop()
    out("starts with @echo off", lines[0] == "@echo off")
    out("uses setlocal", any(l.strip() == "setlocal EnableExtensions" for l in lines))
    out("ends with endlocal", lines[-1].strip() == "endlocal")
    out("no trailing whitespace",
        all(l == l.rstrip() for l in lines),
        [i for i, l in enumerate(lines, 1) if l != l.rstrip()][:5])

    # a subroutine reached by CALL must end in exit /b or it falls through
    sub = next((i for i, l in enumerate(lines) if l.strip().lower() == ":checkwake"), None)
    out(":checkwake returns with exit /b", sub is not None and any(
        l.strip().lower().startswith("exit /b")
        for l in lines[sub:sub + 40]), "a CALLed label without exit /b falls through")

    # metacharacters: unescaped, cmd EXECUTES them instead of echoing them
    bad = []
    for n, l in enumerate(lines, 1):
        t = l.strip()
        if "echo" not in t.lower():
            continue
        m = re.match(r'^>>?\s*"[^"]+"\s+echo(?:\.|\s)(.*)$', t)
        if m:
            tail, where = m.group(1), "generated"
        else:
            if not t.lower().startswith("echo") or PIPELINE.match(t):
                continue
            tail, where = t[4:], "console"
        k, inq = 0, False
        while k < len(tail):
            c = tail[k]
            if c == "^":
                k += 2; continue
            if c == '"':
                inq = not inq
            elif c in "|&<>" and not inq:
                bad.append("line %d (%s): '%s'" % (n, where, c))
            k += 1
        if inq:
            bad.append("line %d (%s): unbalanced quote" % (n, where))
    out("no unescaped cmd metacharacter in any echo", not bad, bad[:4])

    docs = documents(lines)
    names = [n for n, _ in docs]

    def find(tok):
        for _n, v in docs:
            t = "\n".join(v)
            if tok in t:
                return t
        return ""

    launch = find("SetThreadExecutionState")
    reg = find("Register-ScheduledTask")
    rem = find("Unregister-ScheduledTask")
    sta = find("Get-ScheduledTaskInfo")
    wak = find("powercfg")
    for nm, t in (("launcher", launch), ("register", reg), ("remove", rem),
                  ("status", sta), ("wake-timer check", wak)):
        out("generates the %s script" % nm, bool(t))
        if t:
            out("%s script: quotes and braces balance" % nm, not ps_balance(t), ps_balance(t))

    out("no longer writes the old .bat launcher", "_wake_launch.bat" not in names)
    out("launcher sets ES_CONTINUOUS|ES_SYSTEM_REQUIRED",
        "0x80000000 -bor 0x00000001" in launch)
    out("launcher sleeps for the chosen hold", "Start-Sleep -Seconds 14400" in launch)
    out("launcher checks the exe is not already running",
        "Get-Process -Name 'LockHunter'" in launch)
    out("launcher checks the python process too", "lock_hunter.py" in launch)

    acq = launch.find("[void]$pwr::SetThreadExecutionState(0x80000000 -bor")
    fin = launch.find("finally", acq if acq >= 0 else 0)
    rel = launch.find("[void]$pwr::SetThreadExecutionState(0x80000000)",
                      fin if fin >= 0 else 0)
    out("power request is acquired, then released in a finally",
        acq != -1 and fin > acq and rel > fin,
        "acquire=%d finally=%d release=%d" % (acq, fin, rel))

    # -1 from a missing token would satisfy a bare "<", so require BOTH
    # present and EVERY Start-Process to precede Add-Type.
    sp = [i for i in range(len(launch)) if launch.startswith("Start-Process", i)]
    at = launch.find("Add-Type")
    out("app is launched BEFORE Add-Type", len(sp) == 4 and at != -1 and max(sp) < at,
        "a locked-down PC where Add-Type fails must still get the app started; "
        "found %d Start-Process (expected 4: dist exe, top-level exe, venv, "
        "bare pythonw), Add-Type at %d" % (len(sp), at))

    out("the task runs the .ps1 launcher", "_wake_launch.ps1" in reg)
    out("the task executes powershell.exe", "powershell.exe" in reg)
    out("-WakeToRun is present", "-WakeToRun" in reg)
    out("ExecutionTimeLimit is the hold plus 30 min",
        "New-TimeSpan -Minutes 270" in reg)
    out("trigger is given a DateTime, not a locale-parsed string",
        "-At $wt" in reg, "-At on a string is re-parsed under the machine locale")
    out("regex findstr uses /r alone", 'findstr /r "' in raw,
        "/r with /c: together is ambiguous - /c: is documented as literal")
    out("both input guards exist", ":bad_hold" in raw and ":bad_path" in raw)


# ===========================================================================
# pass 3: actually run the thing
# ===========================================================================
HOME = "C:\\Lock Hunter\\"
APP = {"lock_hunter.py": ""}


def go(path, inputs, files=None, dp0=HOME, ps_rc=0):
    return Cmd(path, inputs, APP if files is None else files, dp0, ps_rc).run()


def doc_with(c, token):
    """%PS1% is reused for four different scripts, so select by content."""
    for _n, v in c.docs:
        t = "\n".join(v)
        if token in t:
            return t
    return ""


def last_doc(c, fn):
    hits = [v for n, v in c.docs if n == fn]
    return "\n".join(hits[-1]) if hits else ""


def scenarios(path, out):
    # --- install, all defaults -------------------------------------------
    c = go(path, ["1", "02:30", ""])
    reg, lp = doc_with(c, "Register-ScheduledTask"), last_doc(c, "_wake_launch.ps1")
    out("blank hold input falls back to the documented 240", "$hold  = 240" in reg,
        "set /p leaves the variable alone on empty input; the default must survive")
    out("240 minutes becomes a 14400s sleep", "Start-Sleep -Seconds 14400" in lp)
    out("ExecutionTimeLimit tracks the hold", "New-TimeSpan -Minutes 270" in reg)
    out("the scrub time reaches the register script", "$scrub = '02:30'" in reg)
    out("powershell is invoked twice (register, then wake-timer check)",
        len(c.ran) == 2, len(c.ran))
    out("the launcher is left on disk", "_wake_launch.ps1" in c.exists)
    out("the temp script is cleaned up",
        "C:\\Temp\\lockhunter_wake.ps1" not in c.exists)
    out("prints the schtasks command to test with",
        any("schtasks /run" in o for o in c.out))

    # --- hold values that must be REFUSED ---------------------------------
    for bad, why in [("0", "zero"), ("4", "below the floor"), ("601", "above the ceiling"),
                     ("abc", "not a number"), ("-5", "negative"), ("12.5", "decimal"),
                     ("012", "leading zero"), ("9999999", "absurd")]:
        c = go(path, ["1", "02:30", bad])
        out("refuses a hold of %-8s (%s)" % (bad, why),
            "must be a whole number of minutes" in "\n".join(c.out)
            and not c.disk.get("_wake_launch.ps1"))

    # --- hold values that must be ACCEPTED --------------------------------
    for good, secs, lim in [("5", 300, 35), ("240", 14400, 270),
                            ("600", 36000, 630), ("90", 5400, 120)]:
        c = go(path, ["1", "02:30", good])
        out("accepts a hold of %-4s -> %ds, limit %dm" % (good, secs, lim),
            "Start-Sleep -Seconds %d" % secs in last_doc(c, "_wake_launch.ps1")
            and "New-TimeSpan -Minutes %d" % lim in doc_with(c, "Register-ScheduledTask"))

    # --- the other menu paths ---------------------------------------------
    c = go(path, ["2"])
    out("option 2 writes the unregister script",
        "Unregister-ScheduledTask" in doc_with(c, "Unregister-ScheduledTask"))
    c = go(path, ["2"], files={"lock_hunter.py": "", "_wake_launch.ps1": "x",
                               "_wake_launch.bat": "y"})
    out("option 2 removes BOTH launchers, including the superseded .bat",
        "_wake_launch.ps1" not in c.exists and "_wake_launch.bat" not in c.exists)
    c = go(path, ["3"], files={"lock_hunter.py": "", "_wake_launch.ps1": "x"})
    out("status reports the launcher present",
        any("_wake_launch.ps1 present" in o for o in c.out))
    c = go(path, ["3"])
    out("status reports the launcher missing",
        any("MISSING - re-run option 1" in o for o in c.out))
    for pick, label in [("4", "option 4"), ("", "an empty choice"), ("banana", "garbage")]:
        go(path, [pick])
        out("%s quits cleanly" % label, True)

    # --- guards -------------------------------------------------------------
    c = go(path, ["1", "02:30", "240"], files={})
    out("run from the wrong folder, it stops",
        any("Run this from the Lock Hunter folder" in o for o in c.out)
        and not c.disk.get("_wake_launch.ps1"))
    c = go(path, ["1", "02:30", "240"], files={"dist\\LockHunter.exe": ""})
    out("a built-from-source install (dist\\LockHunter.exe, no .py) is allowed",
        bool(c.disk.get("_wake_launch.ps1")))
    c = go(path, ["1", "02:30", "240"], files={"LockHunter.exe": ""})
    out("an extracted release zip (LockHunter.exe at the top level) is allowed",
        bool(c.disk.get("_wake_launch.ps1")),
        "package_release.bat puts the exe at the top level, not under dist\\")
    c = go(path, ["1", "02:30", "240"], dp0="C:\\Chris's Locks\\")
    out("an apostrophe in the folder path is refused up front",
        any("contains an apostrophe" in o for o in c.out)
        and not c.disk.get("_wake_launch.ps1"),
        "the generated PowerShell quotes that path with apostrophes")
    c = go(path, ["1", ""])
    out("a blank scrub time aborts before writing anything",
        not c.disk.get("_wake_launch.ps1"))
    c = go(path, ["1", "02:30", "240"], ps_rc=1)
    out("a failed registration is reported, not swallowed",
        any("Windows refused to register" in o for o in c.out))
    out("...and the success text is NOT printed after a failure",
        not any("schtasks /run" in o for o in c.out))

    # --- no error path may fall through into the next one -------------------
    for label, ins, kw in [
        ("bad_hold",   ["1", "02:30", "0"],   {}),
        ("bad_path",   ["1", "02:30", "240"], {"dp0": "C:\\Chris's Locks\\"}),
        ("not_here",   ["1"],                 {"files": {}}),
        ("reg_failed", ["1", "02:30", "240"], {"ps_rc": 1}),
    ]:
        c = go(path, ins, **kw)
        txt = "\n".join(c.out)
        n = sum(x in txt for x in ("must be a whole number", "contains an apostrophe",
                                   "Run this from the Lock Hunter folder",
                                   "Windows refused to register"))
        out(":%s prints exactly one error block" % label, n == 1,
            "printed %d - a label is falling through into the next" % n)


# ===========================================================================
# pass 4: break it on purpose
# ===========================================================================
MUTATIONS = [
    ("drops the ^ escape before | Out-Null",
     b"-Force ^| Out-Null", b"-Force | Out-Null"),
    ("releases the power request in catch, not finally",
     b"  } finally {", b"  } catch {"),
    ("never releases the power request",
     b"echo     [void]$pwr::SetThreadExecutionState^(0x80000000^)",
     b"echo     $null = 1"),
    ("points the task back at the old .bat launcher",
     b"'_wake_launch.ps1') + '\"'", b"'_wake_launch.bat') + '\"'"),
    ("hands -At a locale-parsed string again",
     b"-Daily -At $wt", b"-Daily -At $wake"),
    ("renames Start-Process so the ordering check could go vacuous",
     b"echo Start-Process 'pythonw'", b"echo Start-Proc 'pythonw'"),
    ("moves Add-Type above the app launch", "REORDER", None),
    ("removes the lower bound on the hold",
     b"if %HOLDMIN% LSS 5 goto :bad_hold", b"REM no lower bound"),
    ("removes the upper bound on the hold",
     b"if %HOLDMIN% GTR 600 goto :bad_hold", b"REM no upper bound"),
    ("skips numeric validation entirely",
     b'echo %HOLDMIN%| findstr /r "^[1-9][0-9]*$" >nul', b"REM no validation"),
    ("drops the apostrophe guard",
     b'echo "%HERE%"| findstr /c:"\'" >nul', b"REM no path guard"),
    ("forgets to delete the old .bat launcher on remove",
     b'if exist "_wake_launch.bat" del /f /q "_wake_launch.bat" >nul 2>&1',
     b"REM leak"),
    ("lets ExecutionTimeLimit stop tracking the hold",
     b"-Minutes %LIMMIN%", b"-Minutes 60"),
    ("loses -WakeToRun, the entire point",
     b"-WakeToRun -StartWhenAvailable", b"-StartWhenAvailable"),
    ("prints the success text even when registration failed",
     b'if not "%RC%"=="0" goto :reg_failed', b"REM ignore rc"),
]


def reorder(src):
    """Hoist the Add-Type block above the app launch, for real - a comment
    edit would not exercise the ordering check."""
    txt = src.decode("ascii")
    blk = re.search(
        r'(>>"_wake_launch\.ps1" echo \$sig = .*?\r\n'
        r'>>"_wake_launch\.ps1" echo \$pwr = \$null\r\n'
        r'>>"_wake_launch\.ps1" echo try \{ \$pwr = Add-Type.*?\r\n'
        r'>>"_wake_launch\.ps1" echo catch \{ \$pwr = \$null \}\r\n)', txt, re.S)
    assert blk, "reorder anchor not found"
    b = blk.group(1)
    txt = txt.replace(b, "")
    anchor = '>>"_wake_launch.ps1" echo $running = $false\r\n'
    assert txt.count(anchor) == 1
    return txt.replace(anchor, b + anchor).encode("ascii")


def silent(path):
    """Run passes 1-3 against `path`, printing nothing. True == all clean."""
    bad = []

    def out(name, cond, detail=""):
        if not cond:
            bad.append(name)
    try:
        lint(path, out)
        scenarios(path, out)
    except Exception:
        return False           # a mutant that crashes the suite is caught too
    return not bad


def mutation_pass(out):
    good = io.open(BAT, "rb").read()
    tmp = tempfile.mkdtemp(prefix="wakebat_")
    try:
        # Mutate a COPY. The real .bat is never touched, so a crash here
        # cannot leave a mutant in the repo - which is exactly what happened
        # while this suite was being written.
        mp = os.path.join(tmp, "WAKE-FOR-SCRUB.bat")
        out("the suite is clean before mutating", silent(BAT))
        for name, old, new in MUTATIONS:
            if old == "REORDER":
                io.open(mp, "wb").write(reorder(good))
            else:
                if good.count(old) != 1:
                    out("mutation anchor is unique: %s" % name, False,
                        "found %d occurrences - the mutation is not testing what it claims"
                        % good.count(old))
                    continue
                io.open(mp, "wb").write(good.replace(old, new))
            out("caught: a version that %s" % name, not silent(mp),
                "the suite passed a file that %s - the check is vacuous" % name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        # belt and braces: prove the real file was never modified
        out("the repo's .bat is untouched by the mutation pass",
            io.open(BAT, "rb").read() == good)


# ===========================================================================
def main():
    if not os.path.exists(BAT):
        print("  [FAIL] WAKE-FOR-SCRUB.bat is missing from the repo root")
        print("\nRESULT: 1 FAILURES: ['WAKE-FOR-SCRUB.bat missing']")
        return 1

    print("=== 1-2. lint the .bat and the PowerShell it generates ===")
    lint(BAT, chk)
    print("\n=== 3. run it: every menu path, every input ===")
    scenarios(BAT, chk)
    print("\n=== 4. break it on purpose - every break must be caught ===")
    mutation_pass(chk)

    print()
    print("RESULT:", "ALL PASS" if not FAILS
          else "%d FAILURES: %s" % (len(FAILS), FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
