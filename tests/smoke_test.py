"""Start the real application, look at it, close it.

The rest of the estate exercises functions, widgets and protocols. Nothing
else simply launches the window — which is the one thing every user does and
the first thing a bad refactor breaks. It is fast (about a second) so it runs
in --quick too, unlike ui_test.py.

It runs against a throwaway HOME so it can never touch a real ~/.lockhunter.

Run: python tests/smoke_test.py
"""
import os
import sys
import tempfile

import _paths

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


# lock_hunter.py's argv fast paths fire at import time and exit the process
sys.argv = ["lock_hunter.py"]
sys.path.insert(0, _paths.REPO_ROOT)

TMP = tempfile.mkdtemp(prefix="lh-smoke-")
os.environ["HOME"] = TMP
os.environ.setdefault("DISPLAY", ":99")

try:
    import tkinter                       # noqa: F401
except Exception as ex:
    print("  SKIP: no tkinter available (%s)" % ex)
    print("\nRESULT: ALL PASS")
    sys.exit(0)

import lock_hunter as lh                 # noqa: E402

lh.APP_DIR = TMP
lh.DB_PATH = os.path.join(TMP, "lh.db")
lh.LOG_PATH = os.path.join(TMP, "lh.log")
lh.CFG_PATH = os.path.join(TMP, "cfg.json")
lh.IMG_DIR = os.path.join(TMP, "img")
lh.init_db()

try:
    app = lh.LockHunter()
except Exception as ex:
    print("  [FAIL] the window opens  %s: %s" % (type(ex).__name__, ex))
    print("\nRESULT: 1 FAILURES: ['the window opens']")
    sys.exit(1)

app.update()
chk("the window opens", True)
chk("the title carries the version", lh.VERSION in app.title(), app.title())
chk("all four tabs were built",
    set(getattr(app, "_tabs", {})) >= {"Search", "Locks", "Collection", "Compare"},
    str(sorted(getattr(app, "_tabs", {}))))
for tab in ("Search", "Locks", "Collection", "Compare"):
    try:
        app._show_tab(tab)
        app.update()
        ok, why = True, ""
    except Exception as ex:
        ok, why = False, "%s: %s" % (type(ex).__name__, ex)
    chk("the %s tab displays" % tab, ok, why)
chk("the app icon resolves", bool(lh.resource_path("lpu_icon.ico")))
chk("the database was created", os.path.isfile(lh.DB_PATH))

try:
    app.destroy()
    closed = True
except Exception:
    closed = False
chk("it closes cleanly", closed)

print()
print("RESULT:", "ALL PASS" if not FAILS else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
