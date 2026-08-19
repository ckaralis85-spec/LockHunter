"""Make every suite runnable from the `tests/` folder.

Before the repo existed, all the test files sat in the same directory as
`lock_hunter.py`, so `import lock_hunter` worked purely because Python puts
the script's own directory on `sys.path`. Nothing ever added the module's
directory explicitly. Moving the suites into `tests/` breaks that, silently
and identically in every file.

Importing this module first fixes it, from anywhere:

    import _bootstrap        # noqa: F401  (must precede `import lock_hunter`)

It puts two directories on `sys.path`:

  * the repo root, so `import lock_hunter` resolves;
  * `tests/stubs`, the fake tkinter/PIL package that lets the GUI module be
    imported with no display and no Tk build. The suites that want the REAL
    Tk (ui_test, bridge_test) simply do not import this module... except that
    they now need the repo root too, so they import it and then remove the
    stubs entry themselves via `use_real_tk()`.

It deliberately does NOT touch sys.argv, os.environ or the working
directory. `lock_hunter.py` has two argv fast paths that fire at import time
(--write-version-file, --extract-icon) and exit the process; a suite that
needs to defend against those sets `sys.argv` itself, visibly.
"""
import os
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
STUBS_DIR = os.path.join(TESTS_DIR, "stubs")


def _prepend(path):
    if path not in sys.path:
        sys.path.insert(0, path)


_prepend(REPO_ROOT)     # second, so it ends up AFTER stubs in sys.path
_prepend(STUBS_DIR)     # first, so the stub tkinter wins over a real one


def use_real_tk():
    """Drop the stub directory so the genuine tkinter/PIL are imported.

    For ui_test.py and bridge_test.py, which drive a real window. Safe to
    call before or after `import lock_hunter` has been attempted, as long as
    the module has not been imported yet.
    """
    while STUBS_DIR in sys.path:
        sys.path.remove(STUBS_DIR)
    for mod in [m for m in sys.modules
                if m == "tkinter" or m.startswith("tkinter.")
                or m == "PIL" or m.startswith("PIL.")]:
        del sys.modules[mod]
    return REPO_ROOT
