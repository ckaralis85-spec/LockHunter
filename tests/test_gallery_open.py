"""v8.0.3: "Open gallery" opens again, and a refused open stops eating finds.

Ferf, 2026-08-25: "Open gallery is not opening when the photo scrubber is
running. Is that supposed to happen? It used to open and show you the current
finds." It was not supposed to happen, and it was not scrub-specific — it
failed every time, he just only ever clicks it during a run.

His lockhunter.log named it outright, seventeen times:

    Refused to open a non-web link: 'file:///C:/Users/ckara/.lockhunter/scrub_gallery.html'

v8.0.2 gave open_url a scheme guard so a hostile string from a marketplace
page could not reach ShellExecute. Right call for a listing URL. But the scrub
gallery is a file:// link to a page this app had just written, open_url
returns False rather than raising, and _open_scrub_gallery ignored the return
value — so the click produced no browser, no dialog, nothing but a log line.

Worse, it then wrote cfg["scrub_opened_at"] anyway. Per the storage rule the
next scrub wipes rows and thumbnails once the gallery has been "viewed", so
every failed click quietly marked a night's finds disposable.

Run: python tests/test_gallery_open.py
"""
import ast
import io
import os
import sys
import tempfile
import types

import _bootstrap                      # noqa: F401  (stub tkinter + sys.path)
import _paths
import lock_hunter as lh
import lockhunter.runtime as rt

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % (detail,)))
    if not cond:
        FAILS.append(name)


THE_LOG_LINE = "file:///C:/Users/ckara/.lockhunter/scrub_gallery.html"

print("== the guard that broke it is still guarding ==")
# The v8.0.2 fix must NOT be loosened: open_url is what a listing URL reaches.
chk("open_url still refuses the exact file: URL from Ferf's log",
    lh.open_url(THE_LOG_LINE) is False)
for hostile in ("javascript:alert(1)", "vbscript:x", "data:text/html,x",
                "\\\\evil\\share\\run.exe", "ms-msdt:/id", "file:///etc/passwd"):
    chk("open_url still refuses %s" % hostile[:28],
        lh.open_url(hostile) is False)

print()
print("== open_local_file is the separate, narrower door ==")
opened = []
_real_start = getattr(rt.os, "startfile", None)
rt.os.startfile = lambda p: opened.append(p)
try:
    tmp = tempfile.mkdtemp()
    real = os.path.join(tmp, "scrub_gallery.html")
    io.open(real, "w", encoding="utf-8").write("<html>hi</html>")

    chk("a real file this app wrote opens", lh.open_local_file(real) is True)
    chk("...and it went to the OS file association", opened == [real], opened)

    opened[:] = []
    chk("a file that does not exist is refused",
        lh.open_local_file(os.path.join(tmp, "gone.html")) is False)
    chk("a DIRECTORY is refused", lh.open_local_file(tmp) is False)
    chk("an empty path is refused", lh.open_local_file("") is False)
    chk("None is refused", lh.open_local_file(None) is False)
    chk("a UNC path is refused — the one local-looking string that reaches "
        "the network", lh.open_local_file(r"\\server\share\x.html") is False)
    chk("...and its posix spelling too",
        lh.open_local_file("//server/share/x.html") is False)
    chk("a URL is refused, it is not a file",
        lh.open_local_file(THE_LOG_LINE) is False)
    chk("nothing reached the opener on any refusal", opened == [], opened)
finally:
    if _real_start is None:
        del rt.os.startfile
    else:
        rt.os.startfile = _real_start

print()
print("== the estate's rule still holds: one browser opener ==")
# On the AST, not on the text: a docstring that merely NAMES the rule would
# otherwise fail its own check.
import ast                              # noqa: E402
RT = os.path.join(_paths.REPO_ROOT, "lockhunter", "runtime.py")
src = io.open(RT, encoding="utf-8").read()
fn = next(n for n in ast.parse(src).body
          if isinstance(n, ast.FunctionDef) and n.name == "open_local_file")
body = [n for n in fn.body if not (isinstance(n, ast.Expr)
                                   and isinstance(n.value, ast.Constant))]
code = "\n".join(ast.unparse(n) for n in body)
chk("open_local_file never launches a browser", "webbrowser" not in code)
chk("...it uses the file association instead",
    "startfile" in code and "xdg-open" in code)

print()
print("== the click opens the gallery, and only then marks it viewed ==")
LH_SRC = io.open(_paths.LOCK_HUNTER, encoding="utf-8").read()
chk("the four export 'Open the file now?' paths use open_local_file",
    LH_SRC.count("open_local_file(path)") >= 4,
    LH_SRC.count("open_local_file(path)"))

# ---------------------------------------------------------------------------
# v8.0.3, after "Open log" was found broken by the same guard: the check that
# WOULD have caught it. The first version of this file grepped for the text
# `open_url("file:` — and "Open log" reads `open_url(LOG_PATH)`, which has no
# "file:" in it anywhere, so the grep was blind to it. Walk the CALL SITES
# instead and ask what each one is handed.
import _source                          # noqa: E402
SRC_FILES = _source.sources()


def _arg_looks_like_a_path(txt):
    low = txt.lower()
    return ("file:" in low or low.endswith("_path") or low == "path"
            or low.endswith("_file") or "os.path.join" in low
            or "pathname2url" in low)


paths_to_open_url = []
for _f in SRC_FILES:
    _t = ast.parse(io.open(_f, encoding="utf-8").read())
    for _n in ast.walk(_t):
        if (isinstance(_n, ast.Call) and isinstance(_n.func, ast.Name)
                and _n.func.id == "open_url" and _n.args):
            _txt = ast.unparse(_n.args[0])
            if _arg_looks_like_a_path(_txt):
                paths_to_open_url.append("%s:%d  open_url(%s)"
                                         % (os.path.basename(_f), _n.lineno, _txt))
chk("no open_url call site is handed a filesystem path",
    not paths_to_open_url,
    "%d: %s — these want open_local_file" % (len(paths_to_open_url),
                                             paths_to_open_url[:4]))

# ---------------------------------------------------------------------------
# The wider shape behind all three regressions: a helper that reports refusal
# by RETURNING False, called somewhere that throws the answer away. Every one
# still on this list has been read and judged harmless; a NEW one is a bug
# until someone says otherwise, and belongs in the allowlist with a reason.
ALLOWED_DISCARDS = {
    # every one of these is handed a real http(s) URL (checked above), so the
    # scheme guard never fires; only a webbrowser crash fails, and it logs.
    "open_url": 7,
    # caches and snapshots: a failed write means "recompute next time".
    "_write_json_atomic": 4,
    # a log that could not be rotated is still a usable log.
    "_rotate_log": 1,
}
_guards = {}
_trees = {}
for _f in SRC_FILES:
    _trees[_f] = ast.parse(io.open(_f, encoding="utf-8").read())
    for _n in ast.walk(_trees[_f]):
        if not isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        _r = [x for x in ast.walk(_n) if isinstance(x, ast.Return)]
        if (any(isinstance(x.value, ast.Constant) and x.value.value is False
                for x in _r)
                and any(isinstance(x.value, ast.Constant) and x.value.value is True
                        for x in _r)):
            _guards.setdefault(_n.name, os.path.basename(_f))
_discards = {}
for _f, _t in _trees.items():
    for _n in ast.walk(_t):
        if (isinstance(_n, ast.Expr) and isinstance(_n.value, ast.Call)
                and isinstance(_n.value.func, ast.Name)
                and _n.value.func.id in _guards):
            _discards.setdefault(_n.value.func.id, []).append(
                "%s:%d" % (os.path.basename(_f), _n.lineno))
_surprise = sorted(n for n in _discards if n not in ALLOWED_DISCARDS)
chk("no NEW helper has its refusal thrown away", not _surprise,
    "%s — read each, then allowlist it with a reason" % _surprise[:5])
for _n, _allowed in sorted(ALLOWED_DISCARDS.items()):
    _got = len(_discards.get(_n, []))
    chk("...%s: %d discarded call site(s), as recorded" % (_n, _allowed),
        _got == _allowed, "found %d: %s" % (_got, _discards.get(_n, [])[:4]))


def drive(open_ok):
    """Run the REAL _open_scrub_gallery with the opener stubbed."""
    warned = []
    saved = []
    ui = types.SimpleNamespace(cfg={})
    ui._open_scrub_gallery = types.MethodType(
        lh.LockHunter._open_scrub_gallery, ui)
    _wg, _ol, _sc, _mb = (lh.write_scrub_gallery, lh.open_local_file,
                          lh.save_cfg, lh.messagebox)
    lh.write_scrub_gallery = lambda *a, **k: r"C:\Users\x\.lockhunter\scrub_gallery.html"
    lh.open_local_file = lambda p: open_ok
    lh.save_cfg = lambda c: saved.append(dict(c))
    lh.messagebox = types.SimpleNamespace(
        showwarning=lambda *a, **k: warned.append(a),
        showinfo=lambda *a, **k: None, showerror=lambda *a, **k: None)
    try:
        ui._open_scrub_gallery()
    finally:
        (lh.write_scrub_gallery, lh.open_local_file,
         lh.save_cfg, lh.messagebox) = _wg, _ol, _sc, _mb
    return ui.cfg, warned, saved


cfg, warned, saved = drive(True)
chk("a successful open marks the gallery viewed",
    "scrub_opened_at" in cfg, cfg)
chk("...and says nothing, because it worked", warned == [], warned)
chk("...and the flag is persisted", len(saved) == 1, saved)

cfg, warned, saved = drive(False)
chk("a REFUSED open does NOT mark the gallery viewed — the finds survive",
    "scrub_opened_at" not in cfg, cfg)
chk("...it tells the user instead of failing silently", len(warned) == 1, warned)
chk("...and names the file so they can open it by hand",
    any("scrub_gallery.html" in str(a) for a in (warned[0] if warned else ())),
    warned)
chk("...and writes nothing to the config", saved == [], saved)

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
