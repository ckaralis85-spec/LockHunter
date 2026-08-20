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
    # No RESULT line, and a non-zero exit. Printing "RESULT: ALL PASS" here
    # meant a machine where the import failed reported this suite green while
    # contributing zero of its ten checks — and the runner's own tkinter probe
    # runs in a different environment from the suite, so the two can disagree.
    # ui_test already skips this way and is correctly reported as a failure.
    print("  SKIP: no tkinter available (%s)" % ex)
    sys.exit(1)

import lock_hunter as lh                 # noqa: E402

lh.APP_DIR = TMP
lh.DB_PATH = os.path.join(TMP, "lh.db")
lh.LOG_PATH = os.path.join(TMP, "lh.log")
lh.CFG_PATH = os.path.join(TMP, "cfg.json")
lh.IMG_DIR = os.path.join(TMP, "img")
lh.init_db()
# Same reason as ui_test: constructing the app arms a catalog sync, and the
# update() calls below would pump it. A smoke test must not reach the network.
lh.sync_lpu_catalog = lambda cb=None, *a, **k: (0, "")
lh._scrape_get = lambda *a, **k: (0, "")
lh.find_latest_version = lambda cb: (None, (0, 0, 0), "error")
lh.LockHunter._start_sync = lambda self, *a, **k: None
lh.LockHunter._auto_profile_refresh = lambda self, *a, **k: None
lh.LockHunter._auto_update_check = lambda self, *a, **k: None
lh.LockHunter._first_run_setup = lambda self, *a, **k: None
lh.LockHunter._prompt_profile = lambda self, *a, **k: None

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
