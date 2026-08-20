"""Where Lock Hunter keeps things, and how it finds what it ships with.

Everything in the application that touches a file goes through here, so this
module has to import cleanly with no GUI, no network and no database — the
two build helpers (--write-version-file, --extract-icon) run on machines with
no Tk and reach this code.

Two kinds of path live here and they are not the same thing:

  * The USER's directory, ~/.lockhunter — the database, the log, the config,
    the thumbnail cache, the crash report. Always writable, always the same
    place, on every install.
  * The path to something the app SHIPS with (an icon). That one depends on
    how the app was started: from source, frozen by PyInstaller into a
    onefile exe that unpacks to a temp dir, or as an exe sitting next to its
    assets folder. resource_path() tries them in order.
"""
import os
import sys

# ------------------------------------------------------------- user's files
APP_DIR = os.path.join(os.path.expanduser("~"), ".lockhunter")
DB_PATH = os.path.join(APP_DIR, "lockhunter.db")
LOG_PATH = os.path.join(APP_DIR, "lockhunter.log")
CFG_PATH = os.path.join(APP_DIR, "config.json")
IMG_DIR = os.path.join(APP_DIR, "images")
CRASH_LOG_PATH = os.path.join(APP_DIR, "crash_log.txt")


def ensure_dirs():
    os.makedirs(APP_DIR, exist_ok=True)
    os.makedirs(IMG_DIR, exist_ok=True)


# ---------------------------------------------------------- shipped assets
# The directory this module sits in is lockhunter/; the application root is
# its PARENT, which is where lock_hunter.py and assets/ live. This distinction
# did not exist while resource_path was in the monolith — there,
# dirname(__file__) WAS the application root. Getting it wrong here would not
# raise: resource_path would simply never find assets/lpu_icon.ico from
# source and would fall back to the embedded copy every time, so the icon
# would still appear and nothing would look broken. tests/test_kernel.py pins
# it for that reason.
_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(_PKG_DIR)


def _materialize_embedded_asset(*parts):
    """If the requested asset is one we carry embedded (base64+zlib in
    lockhunter/assets.py), write it once into ~/.lockhunter/assets/ and return
    its path. Returns None for assets we don't embed.

    The import is deferred: assets.py is 89KB of base64 and the build helpers
    that import this module have no reason to pay for it unless an asset is
    actually asked for."""
    if not parts:
        return None
    name = parts[-1]
    try:
        from lockhunter.assets import EMBEDDED_ASSETS
    except Exception:
        return None
    blob = EMBEDDED_ASSETS.get(name)
    if not blob:
        return None
    try:
        import base64
        import zlib
        # The literal home path, NOT APP_DIR. Baseline wrote here, and two
        # other places still hard-code it: _refresh_stable_icons() in
        # lockhunter/runtime.py and the icon refresh in lock_hunter.py.
        # Using APP_DIR here made the three disagree the moment a test
        # redirected APP_DIR — this one followed the redirect and the
        # other two did not, so the icon was written to one place and
        # read from another.
        out_dir = os.path.join(os.path.expanduser("~"), ".lockhunter",
                               "assets")
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, name)
        if not os.path.exists(out) or os.path.getsize(out) == 0:
            data = zlib.decompress(base64.b64decode(blob))
            with open(out, "wb") as f:
                f.write(data)
        return out
    except Exception:
        return None


def resource_path(*parts):
    """Path to a bundled resource. Tries several locations so it works whether
    the app is run from source, frozen by PyInstaller (--onefile unpacks data
    to sys._MEIPASS), or the assets sit next to the .exe / script:
      1. sys._MEIPASS         (PyInstaller onefile temp-extract dir)
      2. dir of the .exe      (sys.executable, when frozen)
      3. the application root (the folder holding lock_hunter.py and assets/)
      4. current working dir
      5. ~/.lockhunter/assets  (materialized from embedded data — always works)

    Base 3 is what the pre-refactor file reached as
    os.path.dirname(os.path.abspath(__file__)) — the same folder, because
    lock_hunter.py sits at the application root. This package's OWN folder is
    deliberately NOT a base: adding it made resource_path("assets.py") and
    resource_path("gui", "dialogs.py") start resolving to source files that
    the baseline never found.
    Returns the first path that exists; if none do, returns the best guess so
    callers' os.path.exists() checks still behave sensibly."""
    bases = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bases.append(meipass)
    if getattr(sys, "frozen", False):
        bases.append(os.path.dirname(os.path.abspath(sys.executable)))
    bases.append(APP_ROOT)
    bases.append(os.getcwd())
    tried = []
    for base in bases:
        cand = os.path.join(base, *parts)
        tried.append(cand)
        if os.path.exists(cand):
            return cand
    # Last resort: materialize the icon from data embedded in the package, so
    # the window/header icon works even with NO assets folder present anywhere.
    embedded = _materialize_embedded_asset(*parts)
    if embedded and os.path.exists(embedded):
        return embedded
    # nothing existed — return the first candidate (stable default)
    return tried[0] if tried else os.path.join(*parts)
