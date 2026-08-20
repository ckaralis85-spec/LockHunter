"""
Lock Hunter — AI-powered lock sourcing desktop app
- Live marketplace searches via Claude API (web search tool)
- Full LPU Belt Explorer catalog (~900 locks) synced from lpubelts.com
- Lock thumbnails pulled from each lock's LPU page (Flickr CC media)
- SQLite database, search log, new/used + shipping filters
- Two tabs: Search and Locks (browse by owned / wishlist / all + belt)

Install: "Install LockHunter.bat"  ->  dist/LockHunter.exe (+ Desktop shortcut)
Dev run: python lock_hunter.py
"""

# Version scheme (MAJOR.MINOR.PATCH): each update bumps PATCH by 1, but PATCH
# and MINOR only run 1-9. So the sequence rolls over like this:
#   ... 3.1.8 -> 3.1.9 -> 3.2.1 -> 3.2.2 ... 3.9.9 -> 4.1.1 -> 4.1.2 ...
# i.e. after x.N.9 go to x.(N+1).1, and after x.9.9 go to (x+1).1.1.
# (v7.0.1, 2026-08-17: Ferf chose 7.0.1 for the switch to LPU's profile
# service with Lock Hunter's own token — no more per-member key.
#  v7.0.2, 2026-08-18: bug update from the v7 deep-dive review — A1 A2 A3 A4
#  A6 A7 B6 B11 B19 B22 B26; phone page 1.8.2.)
#
# v7.0.3: the number itself now lives in lockhunter/version.py so there is
# exactly one of it. package_release.bat reads it from there.
import os as _os
import sys as _sys

# Make the package importable however this file is reached: run as a script,
# loaded by path with importlib, or unpacked by PyInstaller. Absolute imports
# only — a module loaded by spec_from_file_location has no package context, so
# a relative import here would raise before anything else could run.
_here = _os.path.dirname(_os.path.abspath(__file__))
if _here not in _sys.path:
    # Only once. Running as a script this is already sys.path[0] and the
    # insert is a no-op; the guard matters when the module is loaded by path
    # repeatedly (the test estate does this), where an unguarded insert would
    # grow sys.path on every load.
    _sys.path.insert(0, _here)

try:
    from lockhunter.version import VERSION
except ImportError as _e:                       # pragma: no cover - see below
    # v7.0.3: lock_hunter.py is no longer self-contained. If the lockhunter\
    # folder is not beside it, say so in words. The bare ModuleNotFoundError
    # this replaces reached a real user as a PyInstaller crash dialog reading
    # "No module named 'lockhunter'" over a traceback, from an .exe that had
    # been built and reported as a success. Both build scripts now refuse to
    # start without the folder; this is the last line of defence, and it also
    # covers a frozen exe that was built without it.
    _msg = (
        "Lock Hunter is missing part of itself.\n\n"
        "The 'lockhunter' folder must sit next to lock_hunter.py:\n\n"
        "    lock_hunter.py\n"
        "    lockhunter\\version.py\n"
        "    lockhunter\\assets.py\n\n"
        "If you unzipped the download, extract ALL of it, not just the .py\n"
        "file. If you are building the .exe, run the build from the folder\n"
        "that contains both - a build without it produces an .exe that\n"
        "cannot start and carries no version information.\n\n"
        "(python: %s)" % _e
    )
    try:
        import tkinter as _tk_err
        from tkinter import messagebox as _mb_err
        _r = _tk_err.Tk()
        _r.withdraw()
        _mb_err.showerror("Lock Hunter - incomplete installation", _msg)
        _r.destroy()
    except Exception:
        pass
    _sys.stderr.write(_msg + "\n")
    raise SystemExit(2)




# ---------------------------------------------------------------------------
# Update check (GitHub Releases).
#   >>> Set GITHUB_REPO to "<owner>/<repo>" for your published repository,
#   >>> e.g. "ferf/lock-hunter".
# Once a day the app asks the GitHub API for the latest release; if its tag
# (e.g. "v4.7.1") is newer than this build, it offers to open the releases
# page so the user can download the new LockHunter.exe. Until GITHUB_REPO is
# filled in, the update check is silently inert (no errors, no false alerts).
GITHUB_REPO = "ckaralis85-spec/LockHunter"
GITHUB_RELEASES_PAGE = "https://github.com/%s/releases/latest" % GITHUB_REPO
GITHUB_LATEST_API = "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO
GITHUB_ISSUES_URL = "https://github.com/%s/issues" % GITHUB_REPO
# The LPU locks leaderboard — every listed collector in one place. The
# Compare tab's "LPU profile search" button opens it so the user can find a
# collector and copy their profile link to paste into the Compare box.
LPU_LEADERBOARD_URL = "https://lpubelts.com/#/leaderboard/locks"

_BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
               "AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/124.0 Safari/537.36")

# Marketplace-probe timeout as a (connect, read) pair. The 12s connect makes
# a dead/black-holed host release its pool worker in 12s instead of squatting
# on it for the old flat 30s; the read timeout stays at the full 30s, so any
# site that actually responds gets exactly as much time to answer as before —
# a pure tail-killer with NO quality trade. Applies ONLY to the ~45 no-key
# marketplace probes and the direct eBay page scrape — infrastructure calls
# (LPU catalog sync, LPU profile service, Bazaar feed, eBay API, the Claude
# call, update check) keep their own timeouts.
PROBE_TIMEOUT = (12, 30)

import json
import os
import platform
import re
import shutil
import socket
import sqlite3
import sys
import threading
import time
import traceback
import queue
import datetime
import webbrowser
import urllib.parse
import concurrent.futures

# Headless build helper: `python lock_hunter.py --write-version-file [out.txt]`
# emits a PyInstaller VSVersionInfo file so the built .exe carries proper
# Windows version metadata (CompanyName / ProductName / FileVersion). Bare
# PyInstaller onefile exes with NO version resource are a classic antivirus /
# Safe-Browsing heuristic trigger; embedding real metadata (plus code signing)
# is one of the main mitigations.
if __name__ == "__main__" and len(sys.argv) > 1 \
        and sys.argv[1] == "--write-version-file":
    _out = sys.argv[2] if len(sys.argv) > 2 else "version_info.txt"
    _p = (VERSION.split(".") + ["0", "0", "0"])[:3]
    _t = "({0}, {1}, {2}, 0)".format(*(int(x or 0) for x in _p))
    _vi = (
        "VSVersionInfo(\n"
        "  ffi=FixedFileInfo(\n"
        "    filevers=" + _t + ", prodvers=" + _t + ",\n"
        "    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,\n"
        "    subtype=0x0, date=(0, 0)),\n"
        "  kids=[\n"
        "    StringFileInfo([StringTable('040904B0', [\n"
        "      StringStruct('CompanyName', 'Lock Hunter (open source)'),\n"
        "      StringStruct('FileDescription',\n"
        "                   'Lock Hunter - LPU lock marketplace search'),\n"
        "      StringStruct('FileVersion', '" + VERSION + "'),\n"
        "      StringStruct('InternalName', 'LockHunter'),\n"
        "      StringStruct('OriginalFilename', 'LockHunter.exe'),\n"
        "      StringStruct('ProductName', 'Lock Hunter'),\n"
        "      StringStruct('ProductVersion', '" + VERSION + "'),\n"
        "      StringStruct('LegalCopyright',\n"
        "                   'MIT License - "
        "github.com/ckaralis85-spec/LockHunter')])]),\n"
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n")
    with open(_out, "w", encoding="ascii") as _f:
        _f.write(_vi)
    sys.exit(0)

# Headless build helper: `python lock_hunter.py --extract-icon [out.ico]` writes
# the embedded LPU icon to a file and exits, WITHOUT importing tkinter or
# starting the GUI. "Install LockHunter.bat" uses this so the built .exe gets the
# proper file icon even when no external assets folder is present.
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--extract-icon":
    # v7.0.3: ask the module that owns the data. This used to open its OWN
    # source file and regex-scrape `_ICO_B64 = (...)` out of it, which meant
    # that moving the constant anywhere broke the build SILENTLY: the regex
    # matched nothing, this handler exited 1, and "Install LockHunter.bat"
    # carried on and produced an .exe with no icon. tests/test_entrypoints.py
    # now compares the output against a golden file byte for byte.
    _out = sys.argv[2] if len(sys.argv) > 2 else "_built_icon.ico"
    try:
        from lockhunter.assets import asset_bytes as _asset_bytes
        _data = _asset_bytes("lpu_icon.ico")
        if not _data:
            raise RuntimeError("no embedded lpu_icon.ico")
        with open(_out, "wb") as _f:
            _f.write(_data)
        sys.exit(0)
    except Exception as _ex:
        sys.stderr.write(f"icon extract failed: {_ex}\n")
        sys.exit(1)

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
    from tkinter import font as tkfont
except ImportError:
    # The shipped .exe always bundles Tk; this only helps someone running from
    # source on a Python built without it (some minimal Linux installs).
    raise SystemExit(
        "Missing Tk GUI toolkit. On most systems it ships with Python; on "
        "Debian/Ubuntu install it with:  sudo apt install python3-tk")

try:
    import requests
except ImportError:
    raise SystemExit("Missing dependency: pip install requests")

try:
    from PIL import Image, ImageTk
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False   # app still works, just no thumbnails

def _version_tuple(v):
    """'3.2.6' -> (3,2,6) for comparison; tolerant of stray text and of
    2-part versions like '4.5' (-> (4,5,0)) so the kill-switch min_version
    can be written either way."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", str(v))
    if m:
        return tuple(int(x) for x in m.groups())
    m = re.search(r"(\d+)\.(\d+)", str(v))
    if m:
        return (int(m.group(1)), int(m.group(2)), 0)
    m = re.search(r"(\d+)", str(v))
    return (int(m.group(1)), 0, 0) if m else (0, 0, 0)

def _latest_from_text(text):
    """Find every 'LockHunter V#.#.#' (or a bare x.y.z) in a blob of text and
    return (version_str, tuple) of the newest, or (None, None). Handles
    \\u0020-style escaping so it also works on embedded JSON."""
    cleaned = (text.replace("\\u0020", " ").replace("\\/", "/")
                   .replace("\\u002e", ".").replace("&nbsp;", " "))
    found = re.findall(r"[Ll]ock\s*[Hh]unter[\s_%20]*[Vv]?\.?\s*(\d+\.\d+\.\d+)",
                       cleaned)
    if not found:
        # a version file may just contain the bare number / JSON
        found = re.findall(r"\b(\d+\.\d+\.\d+)\b", cleaned)
    if not found:
        return None, None
    best = max(found, key=_version_tuple)
    return best, _version_tuple(best)

def find_latest_version(status_cb=lambda s: None):
    """Return (version_str, tuple, status) for the newest published GitHub
    release. status is one of:
      "ok"    - a release was found (version_str/tuple are set)
      "none"  - GitHub was reached but there's no release yet, or GITHUB_REPO
                isn't configured (treat as: user already has the latest)
      "error" - couldn't reach GitHub at all (network problem)

    Reads the latest release's tag (e.g. "v4.7.1") from the GitHub API and
    parses the version out of it."""
    if not GITHUB_REPO or GITHUB_REPO.startswith("OWNER/"):
        return None, None, "none"   # repo not filled in yet -> stay silent
    try:
        status_cb("Checking for updates…")
        r = requests.get(GITHUB_LATEST_API, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "LockHunter",
            "X-GitHub-Api-Version": "2022-11-28",
        }, timeout=30)
        if r.status_code == 200:
            tag = str((r.json() or {}).get("tag_name") or "").strip()
            # Tags look like "v4.7.1" — the version is glued to the leading
            # "v", so match without a word boundary (unlike _latest_from_text,
            # which is for scraping free text).
            m = re.search(r"(\d+\.\d+\.\d+)", tag)
            if m:
                return m.group(1), _version_tuple(m.group(1)), "ok"
            return None, None, "none"
        if r.status_code == 404:
            # repo reached but no releases published yet
            return None, None, "none"
        return None, None, "error"
    except Exception as ex:
        status_cb(f"Update check: {ex}")
        return None, None, "error"

def bump_version(v):
    """Return the next version string following the 1-9 rollover scheme above."""
    major, minor, patch = (int(x) for x in v.split("."))
    patch += 1
    if patch > 9:
        patch = 1
        minor += 1
        if minor > 9:
            minor = 1
            major += 1
    return f"{major}.{minor}.{patch}"

def _leave_bundle_dir():
    """Step out of the PyInstaller one-file unpack directory.

    A --onefile exe extracts itself to %TEMP%\\_MEIxxxxxx and the child process
    runs with that as its working directory. Windows will not delete a
    directory that any process is sitting in, or that any process it launched
    inherited — and Lock Hunter launches the browser (a listing, an LPU page,
    the Bazaar) and the mail client. Those outlive the app, so on exit the
    bootloader cannot clean up and shows

        Failed to remove temporary directory: C:\\...\\Temp\\_MEIxxxxxx

    Moving out of that folder before anything else runs is the fix. Only ever
    moves when the working directory really is inside the bundle, so running
    from source is untouched."""
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return
    try:
        here = os.path.abspath(os.getcwd())
        bundle = os.path.abspath(meipass)
        if here == bundle or here.startswith(bundle + os.sep):
            safe = os.path.expanduser("~")
            if not os.path.isdir(safe):
                safe = os.path.abspath(os.sep)
            os.chdir(safe)
    except Exception:
        pass


def _sweep_stale_bundle_dirs(keep_days=1):
    """Delete _MEIxxxxxx folders left behind by earlier runs.

    Every failed cleanup leaves a full copy of the app (tens of MB) in %TEMP%.
    Never touches this run's own folder.

    v7.0.2: called ONLY once this process has won the single-instance lock
    (see __main__) — a "knock and exit" relaunch used to sweep while another
    Lock Hunter had been running for a day, and rmtree(ignore_errors=True)
    happily deleted every UNLOCKED file inside that running copy's folder
    (certifi's cacert.pem, the tcl/tk scripts, the phone page, the icons):
    from then on every HTTPS call in the running copy failed until a restart.
    A folder is now considered in use unless it can be RENAMED first —
    Windows refuses to rename a directory tree that any process has a file
    open or mapped in — and only the renamed folder is deleted."""
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return 0
    removed = 0
    try:
        parent = os.path.dirname(os.path.abspath(meipass))
        mine = os.path.abspath(meipass)
        cutoff = time.time() - keep_days * 86400
        for name in os.listdir(parent):
            if not name.startswith("_MEI"):
                continue
            path = os.path.join(parent, name)
            if os.path.abspath(path) == mine or not os.path.isdir(path):
                continue
            try:
                if os.path.getmtime(path) > cutoff:
                    continue            # could be another copy running now
                if name.endswith(".stale"):
                    stale = path        # a previous sweep renamed but died
                else:
                    stale = path + ".stale"
                    os.rename(path, stale)   # fails while ANY file is in use
                shutil.rmtree(stale, ignore_errors=True)
                if not os.path.exists(stale):
                    removed += 1
            except OSError:
                pass                    # in use — leave it alone
    except Exception:
        pass
    if removed:
        try:
            log(f"Cleaned up {removed} leftover temporary folder(s) from "
                f"earlier runs.")
        except Exception:
            pass
    return removed


# Cap on how many listings the results-table "Open Listings" action opens at
# once (checkbox multi-select). 15 tabs is plenty; more risks a browser-tab
# stampede the user didn't intend.
_OPEN_LISTINGS_MAX = 15

def open_url(url):
    """Open a link WITHOUT handing the browser our working directory.

    Belt and braces for _leave_bundle_dir: a launched browser inherits the
    launcher's current directory and holds it open for as long as it runs, so
    never launch one from inside the one-file unpack folder."""
    try:
        _leave_bundle_dir()
    except Exception:
        pass
    try:
        webbrowser.open(url)
        return True
    except Exception as e:
        log(f"Could not open {url}: {e}")
        return False


def resource_path(*parts):
    """Path to a bundled resource. Tries several locations so it works whether
    the app is run from source, frozen by PyInstaller (--onefile unpacks data
    to sys._MEIPASS), or the assets sit next to the .exe / script:
      1. sys._MEIPASS         (PyInstaller onefile temp-extract dir)
      2. dir of the .exe      (sys.executable, when frozen)
      3. dir of this .py file (running from source)
      4. current working dir
      5. ~/.lockhunter/assets  (materialized from embedded data — always works)
    Returns the first path that exists; if none do, returns the best guess so
    callers' os.path.exists() checks still behave sensibly."""
    bases = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bases.append(meipass)
    if getattr(sys, "frozen", False):
        bases.append(os.path.dirname(os.path.abspath(sys.executable)))
    bases.append(os.path.dirname(os.path.abspath(__file__)))
    bases.append(os.getcwd())
    tried = []
    for base in bases:
        cand = os.path.join(base, *parts)
        tried.append(cand)
        if os.path.exists(cand):
            return cand
    # Last resort: materialize the icon from data embedded in this file, so the
    # window/header icon works even with NO assets folder present anywhere.
    embedded = _materialize_embedded_asset(*parts)
    if embedded and os.path.exists(embedded):
        return embedded
    # nothing existed — return the first candidate (stable default)
    return tried[0] if tried else os.path.join(*parts)

def _materialize_embedded_asset(*parts):
    """If the requested asset is one we carry embedded (base64+zlib at the end
    of this file), write it once into ~/.lockhunter/assets/ and return its path.
    Returns None for assets we don't embed."""
    if not parts:
        return None
    name = parts[-1]
    blob = _EMBEDDED_ASSETS.get(name)
    if not blob:
        return None
    try:
        import base64, zlib
        out_dir = os.path.join(os.path.expanduser("~"), ".lockhunter", "assets")
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, name)
        if not os.path.exists(out) or os.path.getsize(out) == 0:
            data = zlib.decompress(base64.b64decode(blob))
            with open(out, "wb") as f:
                f.write(data)
        return out
    except Exception:
        return None

def _refresh_stable_icons():
    """Keep the STABLE icon copies under ~/.lockhunter/assets in sync with the
    icons this build ships, and maintain a CONTENT-HASHED copy of the .ico
    (icon_<md5-8>.ico). Desktop shortcuts point their IconLocation at the
    hashed name because Windows caches shortcut icons by PATH: rewriting the
    same old path keeps showing the stale cached image no matter how many
    times the bytes change, while a path that changes with the icon's content
    has no cache entry and always renders fresh. The legacy lpu_icon.ico path
    is refreshed too, for old shortcuts that still aim at it. (Re-pointing
    existing desktop shortcuts at runtime was REMOVED — the app no longer
    spawns PowerShell/ie4uinit; shortcut creation is the installer's job.)
    Never raises. Returns True if any file was rewritten."""
    changed = False
    try:
        import base64, hashlib, zlib
        out_dir = os.path.join(os.path.expanduser("~"), ".lockhunter", "assets")
        os.makedirs(out_dir, exist_ok=True)

        def _shipped(name):
            """Bytes of the icon THIS build carries (assets folder / PyInstaller
            bundle first, embedded blob as fallback). Never the stable copy
            itself — that's the thing being refreshed."""
            src = resource_path("assets", name)
            if os.path.abspath(src) != os.path.abspath(
                    os.path.join(out_dir, name)):
                try:
                    if os.path.exists(src):
                        with open(src, "rb") as f:
                            return f.read()
                except Exception:
                    pass
            blob = _EMBEDDED_ASSETS.get(name)
            if blob:
                try:
                    return zlib.decompress(base64.b64decode(blob))
                except Exception:
                    pass
            return None

        ico_data = _shipped("lpu_icon.ico")
        for name, data in (("lpu_icon.ico", ico_data),
                           ("lpu_icon_256.png", _shipped("lpu_icon_256.png"))):
            if not data:
                continue
            dst = os.path.join(out_dir, name)
            try:
                cur = None
                if os.path.exists(dst):
                    with open(dst, "rb") as f:
                        cur = f.read()
                if cur != data:
                    with open(dst, "wb") as f:
                        f.write(data)
                    changed = True
            except OSError:
                pass

        hashed_path = None
        if ico_data:
            h = hashlib.md5(ico_data).hexdigest()[:8]
            hashed_path = os.path.join(out_dir, "icon_%s.ico" % h)
            try:
                if not os.path.exists(hashed_path):
                    with open(hashed_path, "wb") as f:
                        f.write(ico_data)
                    changed = True
                for fn in os.listdir(out_dir):
                    if (fn.startswith("icon_") and fn.endswith(".ico")
                            and fn != os.path.basename(hashed_path)):
                        try:
                            os.remove(os.path.join(out_dir, fn))
                        except OSError:
                            pass
            except OSError:
                pass

        # NOTE: earlier versions nudged Windows here with `ie4uinit.exe -show`
        # and re-pointed existing desktop shortcuts by spawning PowerShell.
        # Both were REMOVED on purpose: a frozen (PyInstaller) exe launching
        # ie4uinit and non-interactive PowerShell at startup is a textbook
        # antivirus / Microsoft-Defender-ML behavioural trigger (it was the
        # cause of the "Trojan:Win32/Wacatac" false positive). Keeping the
        # icon FILES in sync above is enough; shortcut creation/refresh is the
        # installer's and build script's job, and Windows refreshes a
        # content-hashed icon path on its own. The app no longer spawns any
        # child process at runtime.
        _ = hashed_path  # retained for the file-sync above; intentionally unused
    except Exception:
        pass
    return changed

def _refresh_desktop_shortcuts(icon_path=None):
    """Intentionally a no-op.

    Older builds re-pointed existing "Lock Hunter.lnk" desktop shortcuts by
    spawning a non-interactive PowerShell process (WScript.Shell COM) from the
    running exe. A frozen PyInstaller exe launching PowerShell at startup is a
    well-known antivirus / Microsoft-Defender-ML behavioural trigger and was
    the direct cause of the "Trojan:Win32/Wacatac" false positive on download.

    Shortcut creation and icon assignment are handled by the installer
    ("Install LockHunter.bat") and the developer build script, which run once
    with the user's consent — not by the app on every launch. This function is
    kept as a harmless stub so any residual caller stays safe."""
    return

APP_DIR = os.path.join(os.path.expanduser("~"), ".lockhunter")
DB_PATH = os.path.join(APP_DIR, "lockhunter.db")
LOG_PATH = os.path.join(APP_DIR, "lockhunter.log")
CFG_PATH = os.path.join(APP_DIR, "config.json")
IMG_DIR = os.path.join(APP_DIR, "images")

API_URL = "https://api.anthropic.com/v1/messages"

API_VERSION = "2023-06-01"
MODEL = "claude-sonnet-4-6"
SECONDHAND_SITES = (
    "the LPU Lock Bazaar (https://lpulocks.com/#/lockbazaar — community "
    "marketplace, all listings are member-sold used locks), "
    "eBay, DBA.dk, Tradera, Blocket, Lauritz, Catawiki, Facebook Marketplace, "
    "Gumtree, Leboncoin, Marktplaats, Finn.no, Kleinanzeigen, ShopGoodwill, "
    "Etsy (vintage), LiveAuctioneers, Invaluable, Delcampe, Ricardo.ch, Todocoleccion"
)

# Lock brands mapped to their country of origin / primary market. Used to steer
# searches toward the marketplaces and language where a given lock is most
# likely to appear secondhand. Keys are lowercase brand tokens matched against
# the start of the lock name. This is guidance for the AI, not a hard filter.
BRAND_ORIGINS = {
    "abloy": "Finland", "sento": "Finland",
    "assa": "Sweden", "ruko": "Denmark/Sweden", "trioving": "Norway",
    "assa abloy": "Sweden",
    "bks": "Germany", "dom": "Germany", "abus": "Germany", "burg": "Germany",
    "burg-wächter": "Germany", "ces": "Germany", "evva": "Austria",
    "winkhaus": "Germany", "wilka": "Germany", "zeiss": "Germany",
    "cawi": "Germany", "wittkopp": "Germany", "carl wittkopp": "Germany",
    "mauer": "Germany", "kromer safe": "Germany",
    "ikon": "Germany", "kaba": "Switzerland/Germany", "dorma kaba": "Switzerland/Germany",
    "gege": "Austria", "kromer": "Germany", "zi ikon": "Germany",
    "mottura": "Italy", "cisa": "Italy", "iseo": "Italy", "securemme": "Italy",
    "viro": "Italy", "mia": "Italy", "potent": "Italy",
    "fichet": "France", "bricard": "France", "vachette": "France",
    "pollux": "France", "heracles": "France", "muel": "France",
    "mul-t-lock": "Israel", "multlock": "Israel", "rav bariah": "Israel",
    "lips": "Netherlands", "nemef": "Netherlands", "oxloc": "Netherlands",
    "lockwood": "Australia", "gainsborough": "Australia", "brava": "Australia",
    "whitco": "Australia",
    "medeco": "USA", "sargent": "USA", "corbin": "USA", "russwin": "USA",
    "corbin russwin": "USA", "schlage": "USA", "kwikset": "USA",
    "american lock": "USA", "master lock": "USA", "best": "USA", "arrow": "USA",
    "s&g": "USA", "sargent and greenleaf": "USA", "yale": "USA/UK",
    "chubb": "UK", "union": "UK", "era": "UK", "squire": "UK", "ingersoll": "UK",
    "banham": "UK", "asec": "UK",
    "goal": "Japan", "miwa": "Japan", "west": "Japan", "showa": "Japan",
    "guli": "China", "wafangdian": "China",
    "border": "Russia", "kerberos": "Russia", "guardian": "Russia",
    "titan": "Russia/Ukraine",
    "robur": "Sweden", "rosengrens": "Sweden",
    "tesa": "Spain", "azbe": "Spain", "fac": "Spain", "ucem": "Spain",
    "lince": "Spain",
    "lob": "Poland", "lobix": "Poland", "gerda": "Poland", "bordo": "Poland",
    "metalplast": "Poland", "zamki": "Poland",
    "abus pl": "Poland",
    "portugal": "Portugal", "jma": "Spain", "stv": "Portugal",
    "kale": "Turkey", "kale kilit": "Turkey", "srannaz": "Turkey",
    "rostex": "Czechia", "tokoz": "Czechia", "fab": "Czechia",
    "hefele": "Slovakia",
    "vagner": "Croatia",
}

# Country -> (native-language marketplaces + language hint) for localized search.
COUNTRY_MARKETS = {
    "Finland": "Finnish sites Tori.fi, Huuto.net (search in Finnish, e.g. 'lukko')",
    "Sweden": "Swedish sites Tradera, Blocket, Marketplace (search in Swedish, 'lås')",
    "Norway": "Norwegian site Finn.no (search in Norwegian, 'lås')",
    "Denmark": "Danish sites DBA.dk, Lauritz (search in Danish, 'lås')",
    "Denmark/Sweden": "DBA.dk, Tradera, Blocket (Danish/Swedish, 'lås')",
    "Germany": "German sites eBay.de, Kleinanzeigen.de (search in German, 'Schloss', 'Zylinder', 'Schließzylinder')",
    "Austria": "eBay.at, willhaben.at, Kleinanzeigen.de (German, 'Schloss', 'Zylinder')",
    "Switzerland/Germany": "Ricardo.ch, tutti.ch, eBay.de, Kleinanzeigen.de (German/French)",
    "Italy": "Italian sites eBay.it, Subito.it (search in Italian, 'serratura', 'cilindro')",
    "France": "French sites Leboncoin, eBay.fr (search in French, 'serrure', 'cylindre', 'barillet')",
    "Netherlands": "Dutch site Marktplaats.nl (search in Dutch, 'slot', 'cilinder')",
    "Australia": "Australian Gumtree, eBay.com.au, Facebook Marketplace (English)",
    "USA": "eBay.com, US Facebook Marketplace, ShopGoodwill, Craigslist, LiveAuctioneers (English)",
    "USA/UK": "eBay.com and eBay.co.uk (English)",
    "UK": "UK sites eBay.co.uk, Gumtree (English)",
    "Japan": "Japanese sites Yahoo! Auctions Japan (auctions.yahoo.co.jp), Mercari (search in Japanese, '錠' / 'ロック' / brand in katakana)",
    "China": "AliExpress, Taobao (Chinese)",
    "Russia": "Avito.ru, Meshok.net (search in Russian, 'замок', 'цилиндр')",
    "Russia/Ukraine": "Avito.ru, OLX.ua (Russian/Ukrainian, 'замок')",
    "Israel": "Yad2 (yad2.co.il), eBay (search in Hebrew, 'מנעול')",
    "Spain": "Spanish sites Wallapop, Milanuncios, eBay.es (search in Spanish, 'cerradura', 'cilindro', 'bombín')",
    "Poland": "Polish sites OLX.pl, Allegro (search in Polish, 'wkładka', 'zamek', 'bębenkowa')",
    "Portugal": "Portuguese sites OLX.pt, CustoJusto (search in Portuguese, 'canhão', 'fechadura')",
}

def _split_catalog_names(name):
    """LPU catalog entries sometimes list several distinct locks in one entry,
    separated by '/' (e.g. 'Anbo X18u / Lex X18 / GLK X18 / Apec XS'). These
    are separate locks and must be searched individually — no seller lists all
    of them in one title. Returns the component names (deduped, order
    preserved); a normal single-name entry returns just [name].

    Splits on slashes used as name separators, but not on dimensions like
    '30/30' or '30/10': a purely numeric fragment is reattached to the
    previous name.

    Whenever a split actually happens, the UNTOUCHED full name is kept as the
    FIRST search as well. The splitter can't always tell a separator slash
    from a model slash (real catalog cases: 'ABUS 74/40 LOTO' is ONE lock
    whose size has a suffix word, and '(UCF/UCH/UCS)' lists variants inside
    parentheses), so searching the full name too guarantees the entry is
    always hunted exactly as written, with the split parts as extras."""
    if not name or "/" not in name:
        return [name]
    rough = re.split(r"\s*/\s*", name)
    parts = [seg.strip() for seg in rough if seg.strip()]
    cleaned = []
    for p in parts:
        # A fragment that STARTS with a bare number is a size, not a lock
        # name: "ABUS 74/40 LOTO" is one lock, and splitting it produced the
        # nonsense query "40 LOTO" which was then fired at all ~46 sites and
        # filed whatever it found under the parent lock. Real component names
        # always start with a brand/model word.
        if cleaned and re.match(r"^\d+(\s|$)", p):
            cleaned[-1] = cleaned[-1] + "/" + p
        else:
            cleaned.append(p)
    seen, out = set(), []
    for p in cleaned:
        k = p.lower()
        if p and k not in seen:
            seen.add(k)
            out.append(p)
    # keep the full original name as the first search whenever it differs
    # from what the split produced (i.e. an actual split happened)
    full = re.sub(r"\s+", " ", name.strip())
    if full and full.lower() not in {o.lower() for o in out}:
        out.insert(0, full)
    return out or [name]


def _broaden_lock_name(name):
    """A broader form of a lock name with descriptive qualifiers stripped, so
    an over-specific catalog entry also gets searched by its core brand+model.
    Removes:
      - pin-count descriptors: '7 pin', '6-pin', '5 pins', '5 pin lock',
        '7 pin cylinder'  (the count word, plus an optional trailing
        'lock'/'cylinder')
      - parenthetical NUMERIC codes such as '(70091)'

    Examples:
      'Dejo 7 pin'               -> 'Dejo'
      'Mauer Variator A (70091)' -> 'Mauer Variator A'

    Returns '' when nothing containing a letter is left, so a bare code or a
    lone '7 pin' never becomes a junk query."""
    s = name or ""
    # parenthetical codes: only parens whose contents include a digit, so a
    # numeric code '(70091)' is dropped but a word note '(euro profile)' isn't
    s = re.sub(r"\(\s*[^)]*\d[^)]*\)", " ", s)
    # pin-count descriptors, with an optional trailing 'lock'/'cylinder'
    s = re.sub(r"\b\d+\s*-?\s*pins?\b(?:\s+(?:locks?|cylinders?|cyl))?",
               " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -/,")
    if not re.search(r"[A-Za-z]", s):
        return ""
    return s


# Layer-2 catalog overrides (from Ferf's reviewed spreadsheet). LPU packs
# several distinct locks into one entry in inconsistent ways; these are the
# entries where the correct search terms can't be derived automatically, so
# they're specified by hand. Keyed by the FOLDED catalog name (the app builds
# names identically, so this matches). Value = list of search terms, or None
# to skip the entry entirely (unsearchable placeholders).
_CATALOG_OVERRIDES = {
    'abus mylock / t65al': ['ABUS MyLock', 'ABUS T65AL'],
    'assa 500 / assa flexcore/flexcore plus': ['ASSA 500', 'ASSA Flexcore', 'ASSA Flexcore Plus'],
    'avocet abs / era professional cylinder / federal lock u-systems (ucf/uch/ucs/uus)-3100 / thirard federal s / thirard federal 2': ['Avocet ABS', 'ERA Professional Cylinder', 'Federal Lock U-systems 3100', 'Thirard Federal S', 'Thirard Federal 2'],
    'bison/hyt/lays/qlsy chain key lock': ['Bison Chain Key Lock', 'HYT Chain Key Lock', 'Lays Chain Key Lock', 'Qlsy Chain Key Lock'],
    'ccl sesamee 900 series': ['CCL Sesamee 900'],
    'eagle "supr-security" (with shutter)': ['Eagle "Supr-Security"',
                                             'Eagle Supr-Security'],
    'eclipse (any model)': ['Eclipse'],
    'evva gpi/als': ['EVVA GPI', 'EVVA ALS'],
    'generic/unknown 1 or 2 lever cabinet lock': ['1 Lever Cabinet lock', '2 lever cabinet lock'],
    'generic/unknown 3 lever cabinet lock': ['3 Lever Cabinet lock'],
    'generic/unknown 3 lever mortice lock': ['3 Lever mortice lock'],
    'generic/unknown 4 lever curtained lock': ['4 lever curtained lock', '4 lever lock'],
    'generic/unknown 4 lever uncurtained lock': ['4 lever uncurtained lock', '4 lever lock'],
    'generic/unknown 6 or 7 lever lock': ['6 Lever lock', '7 lever lock'],
    'generic/unranked lock cylinder': None,
    'kasp 160 series diskus': ['Kasp 160 Diskus'],
    'kawaha (any) / magmaus (any)': ['Kawaha', 'Magmaus'],
    'lips keso (door cylinder) / lips octro': ['LIPS Keso', 'LIPS Octro'],
    'master lock pro series': ['Master Lock Pro'],
    'miwa/anker 3800': ['MIWA 3800', 'Anker 3800'],
    's&g 4544 / s&g 4440 series': ['S&G 4544', 'S&G 4440'],
    'schlage original commercial/residential': ['Schlage Original Commercial', 'Schlage Original Residential'],
    'wilka pr100 series / wilka th6 / wilka si6': ['Wilka PR100', 'Wilka TH6', 'Wilka SI6'],
    'yale y110 series brass padlock': ['Yale Y110'],
    'yale y120 series brass padlock': ['Yale Y120'],
    'yuema 750 series / forte enigma': ['Yuema 750', 'Forte Enigma'],
    # ---- Ferf's slash-name review (decision spreadsheet, 2026-08-04) ----
    # Boda 428/429 is TWO sibling models, not a size: the automatic splitter
    # keeps number/number pairs whole (right for ABUS 83/45), so sellers
    # listing a single "Boda 428" were invisible. Search all three forms.
    'boda 428/429': ['Boda 428/429', 'Boda 428', 'Boda 429'],
    # The parenthetical made the as-written query unmatchable (every word,
    # including "(Lock Out Tag Out)", had to appear). Ferf's chosen term:
    'abus brady 71/40 loto (lock out tag out)': ['ABUS Brady 71/40'],
    # ---- Ferf's custom-term review, round 2 (2026-08-05) — his exact
    # search terms per catalog entry. Note S32: the catalog joins Master
    # Lock LOTO 406 into the same entry, so the 406 terms are kept
    # alongside his S32 pair (flagged to him; trim if unwanted).
    'brinks r60 disk lock / brinks r70 disk lock / brinks r80 disk lock':
        ['Brinks R60', 'Brinks R70', 'Brinks R80'],
    'garrison 40mm brass padlock': ['Garrison padlock'],
    'mailboss "12" wafer mailbox camlock': ['Mailboss mailbox lock'],
    'master lock 1921d "100 anniversary" padlock': ['Master Lock 1921D'],
    'schlage original f-series kik with collapsible bible':
        ['Schlage F-series'],
    'trelock euro cylinder': ['Trelock Cylinder'],
    'bks 51 (livius) / bks 51-sl (livius)':
        ['BKS 51', 'BKS 51-SL', 'BKS 51 Livius'],
    'chateau c970 disk padlock': ['Chateau C970'],
    'master lock 410 loto (lockout tagout)':
        ['Master Lock 410', 'Master Lock 410 LOTO'],
    'master lock s32 loto (lockout tagout) / master lock loto 406':
        ['Master Lock S32', 'Master Lock S32 LOTO',
         'Master Lock 406', 'Master Lock 406 LOTO'],
    'solon super-lock company nix pix':
        ['Solon Super-Lock Company Nix Pix', 'Nix Pix'],
    'alpha z cam lock': ['Alpha Z lock', 'Alpha Z cam lock'],
    'fab 3* profi / fab 4* profi':
        ['FAB 3* Pro', 'FAB 3 Pro', 'FAB 4 Pro', 'FAB 4* Pro'],
    'gege pextra / alfa "pextra"': ['Gege pExtra', 'Gege Alfa pExtra'],
    'kwikset smartkey (gen iii)': ['Kwikset Smartkey'],
    'kwikset smartkey (gens i & ii)': ['Kwikset Smartkey'],
    'liquidonics miracle magnetic':
        ['Liquidonics Miracle Magnetic', 'Miracle Magnetic'],
    'australian lock co. galaxy':
        ['Australian Lock Co. Galaxy', 'Galaxy lock'],
    'eagle "supr-security"': ['Eagle "Supr-Security"', 'Eagle Supr-Security'],
    'fichet-bauche monopole': ['Fichet-Bauche Monopole', 'Fichet Monopole'],
    'ikon tk5 sperwellenprofil': ['IKON tk5 sperwellenprofil', 'IKON TK5'],
    'robur 2391 safe deposit lock':
        ['Robur 2391 Safe Deposit Lock', 'Robur 2391'],
    'ikon sk6 sperrwelleprofil': ['IKON SK6 Sperrwelleprofil', 'IKON SK6'],
    'fichet-bauche m2b / fichet-bauche m3b':
        ['Fichet-Bauche M2B', 'Fichet-Bauche M3B',
         'Fichet Bauche M2B', 'Fichet Bauche M3B'],
    'urbanalps stealth key sk1':
        ['UrbanAlps Stealth Key SK1', 'UrbanAlps Stealth Key'],
    'a.s.i. inc. royal guardian':
        ['A.S.I. Inc. Royal Guardian', 'Royal Guardian'],
}


def _search_terms(name):
    """Every query to run for one catalog lock name:
      1. the name AS WRITTEN — plus, for slash entries, each individual lock
         (see _split_catalog_names); and
      2. a BROADENED variant of each individual lock, with pin-count
         descriptors and numeric parenthetical codes removed (see
         _broaden_lock_name) — e.g. 'Dejo 7 pin' also searches 'Dejo', and
         'Mauer Variator A (70091)' also searches 'Mauer Variator A'.

    Deduped, order preserved, with the exact/original terms first so precise
    matches lead and the broader ones follow.

    A hand-curated override (from the reviewed spreadsheet) wins outright for the
    handful of catalog entries LPU labels ambiguously: it returns the exact
    search terms, or [] to skip an unsearchable placeholder entirely."""
    _ov = _CATALOG_OVERRIDES.get(_fold(name))
    if _ov is not None:
        return list(_ov)
    if _ov is None and _fold(name) in _CATALOG_OVERRIDES:
        return []      # explicit skip (value was None)
    parts = _split_catalog_names(name)
    out, seen = [], set()

    def add(t):
        t = re.sub(r"\s+", " ", (t or "").strip())
        k = t.lower()
        if t and k not in seen:
            seen.add(k)
            out.append(t)

    for p in parts:                       # originals, exactly as written
        add(p)
    # broaden the INDIVIDUAL locks only — never the joined full slash-name,
    # which _split_catalog_names keeps at parts[0] when a split happened.
    comps = parts[1:] if len(parts) > 1 else parts
    for p in comps:
        b = _broaden_lock_name(p)
        if b and b.lower() != p.lower():
            add(b)
    return out


def _origin_for_lock(lock_name):
    """Best-guess country of origin for a lock name, matched by brand prefix.
    Returns a country string (a key of COUNTRY_MARKETS) or ''. Longer brand
    keys are tried first so 'assa abloy' beats 'assa', 'dorma kaba' beats 'kaba'."""
    n = (lock_name or "").strip().lower()
    for brand in sorted(BRAND_ORIGINS, key=len, reverse=True):
        if n.startswith(brand):
            return BRAND_ORIGINS[brand]
    # also allow the brand to appear as a standalone word anywhere in the name
    tokens = set(re.split(r"[^a-z0-9&]+", n))
    for brand in sorted(BRAND_ORIGINS, key=len, reverse=True):
        if " " not in brand and brand in tokens:
            return BRAND_ORIGINS[brand]
    return ""


# ------------------------------------------------- direct marketplace search
# General web search barely indexes live marketplace listings (short-lived
# auctions rarely make it into the index before they end). So rather than only
# *searching about* the marketplaces, we hit their own on-site search URLs:
#  - these templates are handed to the AI to FETCH directly (web_fetch tool)
#  - and the app itself probes eBay's regional search pages deterministically.
MARKET_SEARCH_URLS = {
    "Finland": ["https://www.tori.fi/koko_suomi?q={q}",
                "https://www.huuto.net/haku?words={q}"],
    "Sweden": ["https://www.tradera.com/search?q={q}",
               "https://www.blocket.se/annonser/hela_sverige?q={q}"],
    "Norway": ["https://www.finn.no/bap/forsale/search.html?q={q}"],
    "Denmark": ["https://www.dba.dk/soeg/?soeg={q}"],
    "Denmark/Sweden": ["https://www.dba.dk/soeg/?soeg={q}",
                       "https://www.tradera.com/search?q={q}"],
    "Germany": ["https://www.kleinanzeigen.de/s-suchanfrage.html?keywords={q}",
                "https://www.ebay.de/sch/i.html?_nkw={q}"],
    "Austria": ["https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword={q}",
                "https://www.ebay.de/sch/i.html?_nkw={q}"],
    "Switzerland/Germany": ["https://www.ricardo.ch/de/s/{q}",
                            "https://www.ebay.de/sch/i.html?_nkw={q}"],
    "Italy": ["https://www.subito.it/annunci-italia/vendita/usato/?q={q}",
              "https://www.ebay.it/sch/i.html?_nkw={q}"],
    "France": ["https://www.leboncoin.fr/recherche?text={q}",
               "https://www.ebay.fr/sch/i.html?_nkw={q}"],
    "Netherlands": ["https://www.marktplaats.nl/q/{q}/"],
    "UK": ["https://www.ebay.co.uk/sch/i.html?_nkw={q}",
           "https://www.gumtree.com/search?search_category=all&q={q}"],
    "USA": ["https://www.ebay.com/sch/i.html?_nkw={q}",
            "https://shopgoodwill.com/categories/listing?st={q}"],
    "USA/UK": ["https://www.ebay.com/sch/i.html?_nkw={q}",
               "https://www.ebay.co.uk/sch/i.html?_nkw={q}"],
    "Australia": ["https://www.ebay.com.au/sch/i.html?_nkw={q}"],
    "Japan": ["https://auctions.yahoo.co.jp/search/search?p={q}",
              "https://jp.mercari.com/search?keyword={q}"],
    "Spain": ["https://es.wallapop.com/app/search?keywords={q}",
              "https://www.ebay.es/sch/i.html?_nkw={q}"],
    "Russia": ["https://www.avito.ru/all?q={q}"],
    "Israel": ["https://www.ebay.com/sch/i.html?_nkw={q}"],
}
GLOBAL_MARKET_URLS = [
    "https://www.ebay.com/sch/i.html?_nkw={q}",
    "https://www.ebay.co.uk/sch/i.html?_nkw={q}",
    "https://www.catawiki.com/en/s?q={q}",
    "https://www.delcampe.net/en_US/collectibles/search?term={q}",
    "https://shopgoodwill.com/categories/listing?st={q}",
]

def _market_urls(lock_name, origin, deep=False):
    """Ready-to-fetch marketplace search URLs for this lock: the origin
    country's venues first, then the global secondhand tier. Never filtered
    to auction-format only — fixed-price (Buy It Now) secondhand listings are
    a huge share of rare-lock sales and must always be visible."""
    q = urllib.parse.quote_plus(lock_name.strip())
    urls = []
    for t in MARKET_SEARCH_URLS.get(origin, []):
        u = t.format(q=q)
        if u not in urls:
            urls.append(u)
    for t in GLOBAL_MARKET_URLS:
        u = t.format(q=q)
        if u not in urls:
            urls.append(u)
    return urls[:12 if deep else 7]

# eBay regional domain that matches a lock's origin country (probed first).
ORIGIN_EBAY = {
    "Germany": "www.ebay.de", "Austria": "www.ebay.at",
    "Switzerland/Germany": "www.ebay.ch", "Italy": "www.ebay.it",
    "France": "www.ebay.fr", "Spain": "www.ebay.es",
    "Netherlands": "www.ebay.nl", "UK": "www.ebay.co.uk",
    "USA": "www.ebay.com", "USA/UK": "www.ebay.com",
    "Australia": "www.ebay.com.au",
}
_EBAY_GLOBAL = ["www.ebay.com", "www.ebay.co.uk", "www.ebay.de"]

# eBay's zero-result pages are NOT empty. When a query matches nothing, the
# page comes back as a full grid of SUBSTITUTES under a "0 results found" /
# "Results matching fewer words" banner, and every substitute carries a real
# /itm/ link — so the parser happily reads 120 of them. A live batch hunt
# logged parsed=120 for 'Elzett X11', 'Hori Trident', 'JPM Quartz UP' and
# 'Mindy AF 8-50 smiley dimple padlock', none of which eBay had at all. For a
# distinctive name the token filter absorbs it; for a short or dictionary-word
# lock name ('Bond', 'Eclipse', 'Segal', 'Norman') enough of the substitute
# grid survives the filter to bury the real finds — this is where the hundreds
# of junk rows on those searches came from.
#
# eBay marks the boundary with a CSS CLASS, not with prose, so both checks
# below are locale-proof: the same markers appear on .com, .de, .co.uk, .fr.
# Both fail SAFE — an unrecognised layout simply means no cut and the old
# behaviour, never a lost real listing.
_EBAY_REWRITE_MARKERS = ("REWRITE_START", "srp-save-null-search",
                         "NULL_SEARCH")
# "0 results" in the count heading. The negative lookahead keeps a real count
# that merely starts with a zero-ish run ("0" is only a zero when nothing
# numeric follows it) from being read as none.
_EBAY_ZERO_COUNT_RE = re.compile(
    r'srp-controls__count-heading[^>]*>(?:\s|&nbsp;|&#160;|<[^>]+>)*'
    r'0(?![\d.,\u00a0])', re.I)


def _ebay_zero_results(html):
    """True when eBay's own count heading says this search found nothing.
    Everything with an /itm/ link on such a page is a substitute."""
    return bool(_EBAY_ZERO_COUNT_RE.search(html or ""))


def _ebay_cut_rewrite(html):
    """(html, marker) truncated at eBay's substitute-grid marker.

    Real results sit ABOVE the marker and are kept, which is what makes this
    safe on a page that found two genuine hits and then padded the rest —
    those two still parse. `marker` is "" when nothing was cut."""
    text = html or ""
    best, hit = None, ""
    for mark in _EBAY_REWRITE_MARKERS:
        i = text.find(mark)
        if i != -1 and (best is None or i < best):
            best, hit = i, mark
    if best is None:
        return text, ""
    return text[:best], hit


def _parse_ebay_search_diag(html):
    """_parse_ebay_search plus a short reason string for the saved log.

    Reason is "" on a normal page, "zero-results" when eBay said it found
    nothing, or "cut@<marker>" when the substitute grid was trimmed off."""
    if _ebay_zero_results(html):
        return [], "zero-results"
    text, marker = _ebay_cut_rewrite(html)
    items = _parse_ebay_search_strict(text)
    if not items:
        items = _parse_ebay_search_loose(text)
    return items, ("cut@" + marker if marker else "")


def _parse_ebay_search(html):
    """Extract (title, price, item_url) tuples from an eBay search-results
    page. Tries the classic 's-item' card markup first; if that yields
    nothing (eBay ships newer layouts too), falls back to a looser pass that
    keys off /itm/ links directly.

    eBay's no-result substitute grid is dropped before either parser runs —
    see _ebay_cut_rewrite."""
    return _parse_ebay_search_diag(html)[0]

def _parse_ebay_search_loose(html):
    """Layout-robust fallback. eBay ships several search-result card designs
    (classic 's-item', newer 's-card'/'su-card', mobile), and the /itm/ anchor
    wraps a large block of nested markup — so instead of reading the anchor's
    own text we find every /itm/<id> link and pull a title + price from the
    card markup around it. TITLE comes from a window near the link (heading
    span, s-item__title, the newer su-styled-text primary line, image alt,
    aria-label — in that order). PRICE is searched across the WHOLE card —
    from this card's link up to the NEXT card's link — because in the s-card
    layout the price element sits thousands of characters after the anchor
    (past the srcset image block), beyond any fixed-size window. Card
    boundaries also stop a neighbour's price from bleeding in. Item ids are
    global, so the link is rebuilt canonically from the id."""
    out = []
    title_pats = (
        r'role="heading"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{3,180})',
        r's-item__title[^"]*"[^>]*>\s*(?:<span[^>]*>\s*)*([^<]{3,180})',
        r'su-styled-text[^"]*(?:primary|bold)[^"]*"[^>]*>\s*([^<]{3,180})',
        r'<img[^>]+alt="([^"]{3,180})"',
        r'aria-label="([^"]{3,180})"',
    )
    _CUR = r'(?:US\s*\$|C\s*\$|AU\s*\$|EUR|GBP|£|€|\$)'
    price_pats = (
        # eBay's own price element (new + classic class names)
        r'(?:s-card__price|s-item__price)[^>]*>\s*(?:<[^>]+>\s*)*'
        r'([^<]{1,60}\d[^<]{0,40})',
        # any styled-text span whose text starts with a currency
        r'su-styled-text[^"]*"[^>]*>\s*(' + _CUR + r'\s?\d[\d.,]*)',
        # bare currency-prefixed amount ($12.34, EUR 12,34, US $5.00)
        r'(?<![A-Za-z])(' + _CUR + r'\s?\d[\d.,]*)',
        # European suffix style (12,34 €)
        r'(\d[\d.,]*\s?(?:€|EUR))',
    )
    # first occurrence of each distinct item id, in page order — the gap
    # between one id's first link and the next id's first link IS the card
    firsts, seen = [], set()
    for m in re.finditer(r'/itm/(?:[^"/?\s]+/)?(\d{9,})', html):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            firsts.append((m.start(), m.group(1)))
    for k, (pos, iid) in enumerate(firsts):
        card_end = firsts[k + 1][0] if k + 1 < len(firsts) else pos + 9000
        card = html[pos: min(card_end, pos + 9000)]
        window = html[max(0, pos - 600): pos + 2600]
        # Title: search THIS card first (forward from its link) so a
        # neighbouring card's trailing spans can't be mistaken for it; the
        # pre-link window is only a fallback. A candidate that is just a
        # price ("$26.99") is skipped — some layouts style the price with the
        # same su-styled-text classes as the title.
        _pricey = re.compile(r"^(?:US\s*\$|C\s*\$|AU\s*\$|EUR|GBP|£|€|\$)"
                             r"\s?\d[\d.,]*$")
        title = ""
        for scope in (card, window):
            for pat in title_pats:
                for tm in re.finditer(pat, scope, re.I | re.S):
                    cand = re.sub(r"\s+", " ", tm.group(1)).strip()
                    if cand and not _pricey.match(cand):
                        title = cand
                        break
                if title:
                    break
            if title:
                break
        title = re.sub(r"\s+", " ", title).strip()
        title = re.sub(r"^New Listing\s*", "", title, flags=re.I)
        title = title.replace("&amp;", "&").replace("&nbsp;", " ").strip()
        low = title.lower()
        if not title or low in ("shop on ebay", "new listing") \
                or low.startswith("opens in a"):
            continue
        price = ""
        for pat in price_pats:
            pm = re.search(pat, card, re.S)
            if pm:
                cand = re.sub(r"<[^>]+>", " ", pm.group(1))
                cand = cand.replace("&nbsp;", " ").replace("&amp;", "&")
                cand = re.sub(r"\s+", " ", cand).strip()
                if re.search(r"\d", cand):
                    price = cand
                    break
        img = _first_image_url(card) or _first_image_url(window)
        out.append((title, price, f"https://www.ebay.com/itm/{iid}", img))
        if len(out) >= 120:
            break
    return out

_EBAY_ITM_RE = re.compile(r"^https?://[^/]*\bebay\.[a-z.]+/itm/(?:[^/?]+/)?(\d+)",
                          re.I)


def _canon_ebay_url(url):
    """One canonical URL per eBay item id.

    The Browse API returns the marketplace host (www.ebay.de/itm/335284991123)
    while the page scrape always writes www.ebay.com — so the SAME listing was
    stored twice whenever API credentials were set, and counted twice in the
    price history that drives the deal median. `listings.url` is UNIQUE, so
    agreeing on one form is all it takes."""
    m = _EBAY_ITM_RE.match(str(url or ""))
    if m:
        return f"https://www.ebay.com/itm/{m.group(1)}"
    return str(url or "").split("?")[0]


_TRACKING_PARAMS = re.compile(
    r"^(utm_.*|gclid|fbclid|msclkid|srsltid|ref|referrer|source|src|from|"
    r"campaign|sort|order|page|pos|position|_trksid|_trkparms|hash|epid|"
    r"var|mkevt|mkcid|mkrid|campid|customid|toolid|spm|scm|pvid|impression|"
    r"tracking|trk|share|sharer|utm|si|s_kwcid)$", re.I)


def _canon_listing_url(url):
    """One stable URL per listing, so `listings.url` (UNIQUE) really does
    dedupe. Two shapes broke it: eBay's API and page scrape disagreed on the
    host, and sites whose listing id lives in the query string (Finn's
    ?finnkode=, Taobao's ?id=) came back with different tracking parameters
    on every run, so the same lock was stored — and price-histor-counted —
    again and again. Tracking junk is dropped; real parameters are kept and
    ordered, so the link still opens the right page."""
    u = str(url or "").strip()
    if not u:
        return u
    if re.search(r"\bebay\.[a-z.]+/itm/", u, re.I):
        return _canon_ebay_url(u)
    base, _, query = u.partition("?")
    if not query:
        return base
    keep = []
    for part in query.split("&"):
        if not part:
            continue
        name = part.split("=", 1)[0]
        if not _TRACKING_PARAMS.match(name):
            keep.append(part)
    return base + ("?" + "&".join(sorted(keep)) if keep else "")


def _parse_ebay_search_strict(html):
    """Classic 's-item' card markup: per-item chunks so fields can't bleed
    across listings; skips the 'Shop on eBay' placeholder card."""
    out = []
    for chunk in re.split(r'<li[^>]*class="[^"]*s-item', html)[1:]:
        lm = re.search(r'href="(?:(?:https?:)?//www\.ebay\.[a-z.]+)?'
                       r'/itm/(?:[^"/?]+/)?(\d+)[^"]*"', chunk)
        tm = re.search(r's-item__title[^>]*>(.{0,500}?)</(?:div|h3)>', chunk,
                       re.S)
        pm = re.search(r's-item__price[^>]*>(.{0,160}?)</span>', chunk, re.S)
        if not (lm and tm):
            continue
        def _txt(frag):
            return re.sub(r"\s+", " ",
                          re.sub(r"<[^>]+>", " ", frag or "")).strip()
        title = re.sub(r"^New Listing\s*", "", _txt(tm.group(1)), flags=re.I)
        if not title or title.lower() == "shop on ebay":
            continue
        url = f"https://www.ebay.com/itm/{lm.group(1)}"
        price = _txt(pm.group(1)).replace("&nbsp;", " ").strip() if pm else ""
        img = _first_image_url(chunk)
        out.append((title.replace("&amp;", "&"), price, url, img))
    return out

def _fold(s):
    """Accent- and case-insensitive text for MATCHING only ('Sémag' ->
    'semag'). Display always keeps the real accented name. Letters that do NOT
    decompose to ASCII under NFKD (ø, æ, ł, ß, ...) are mapped explicitly
    first — otherwise NFKD+ascii would strip them entirely and Scandinavian /
    Polish words like 'nøkkel' or 'kłódka' would fold to 'nkkel' / 'kodka' and
    never match."""
    s = str(s or "")
    for a, b in (("ø", "o"), ("Ø", "o"), ("æ", "ae"), ("Æ", "ae"),
                 ("œ", "oe"), ("Œ", "oe"), ("ß", "ss"), ("ł", "l"),
                 ("Ł", "l"), ("đ", "d"), ("Đ", "d"), ("ð", "d"), ("Ð", "d"),
                 ("þ", "th"), ("Þ", "th"), ("ı", "i")):
        if a in s:
            s = s.replace(a, b)
    import unicodedata
    s = unicodedata.normalize("NFKD", s)
    # Combining accents are DROPPED (é -> e, so 'Sémag' stays one word), but
    # whole non-Latin characters become a SPACE rather than vanishing:
    # deleting them glued neighbouring words together, so "ALPHA、南京錠、
    # No.1000" folded into a single run and word-boundary matching failed on
    # every CJK / Cyrillic / Greek title.
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = "".join(c if ord(c) < 128 else " " for c in s)
    # C0 controls become spaces too (v7.0.2): a marketplace title can carry
    # one, and \x01 is the size-seam marker _match_tokens works with.
    s = re.sub(r"[\x00-\x1f]", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()

def _pkey(s):
    """Identity key for a lock NAME, safe for every script.

    _fold() exists for fuzzy MATCHING of listing titles, so it flattens
    everything to ASCII — which turns '南京錠' and 'МЕДЕКО' into the empty
    string and collides 'アブロイ 341' with 'Аблой 341'. That is fine for
    title matching and useless as an identity, so names are keyed on a plain
    case-folded, whitespace-collapsed form instead."""
    return " ".join(str(s or "").casefold().split())


def _log_diag(msg):
    """Persist a scrape diagnostic to the saved log (lockhunter.log) so a
    zero-result eBay/marketplace probe can be diagnosed after the fact —
    per-probe status_cb messages only reach the live status bar, not the file."""
    try:
        log(msg)
    except Exception:
        pass


def _ebay_session():
    """A persistent session for eBay scraping. curl_cffi (real Chrome TLS
    fingerprint) when bundled — plain-requests TLS is a big reason eBay 403s —
    else a requests session carrying browser headers. Cookies persist across
    calls on the returned session, which is what the homepage warm-up needs."""
    try:
        from curl_cffi import requests as _cffi
        return _cffi.Session(impersonate="chrome"), True
    except Exception:
        s = requests.Session()
        s.headers.update(_SCRAPE_HEADERS)
        return s, False


def _ebay_get(sess, url, dom):
    """Fetch an eBay search URL on a warmed session, with headers that look
    like a same-site navigation from the homepage (Referer + Sec-Fetch), which
    matters to eBay's bot check. Returns (status, text)."""
    hdrs = {
        "Referer": f"https://{dom}/",
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "image/avif,image/webp,*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9,de;q=0.7,fr;q=0.6",
        "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin", "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
    }
    # The contract is (status, text), never raise — the retry below was
    # already guarded; guard the FIRST request too so a first-call network
    # drop returns (0, "") like any other miss instead of propagating.
    try:
        r = sess.get(url, headers=hdrs, timeout=_FB_TIMEOUT)
        st = getattr(r, "status_code", 0) or 0
        try:
            text = r.text or ""
        except Exception:
            text = ""
    except Exception:
        return 0, ""
    # N2 (Roadmap v6): eBay's bot wall throws the occasional one-off 503/429
    # (measured: 6 in 9,834 pages over 3.5 days). ONE polite retry after a
    # short pause recovers those without hammering a genuinely angry wall —
    # a second refusal is accepted as final.
    if st in (503, 429):
        _log_diag(f"eBay {dom}: HTTP {st} — retrying once after a pause")
        time.sleep(2.5)
        try:
            r = sess.get(url, headers=hdrs, timeout=_FB_TIMEOUT)
            st = getattr(r, "status_code", 0) or 0
            try:
                text = r.text or ""
            except Exception:
                text = ""
        except Exception:
            pass          # keep the first response's verdict
    return st, text


def search_ebay_direct(lock_name, status_cb, deep=False, origin=""):
    """Probe eBay's own search pages directly (origin-country domain first,
    then global ones) and return listing dicts whose titles match every word
    of the lock name. Deterministic — doesn't depend on the AI or on search
    engines having indexed the listing. Failures degrade to []."""
    domains = []
    od = ORIGIN_EBAY.get(origin)
    if od:
        domains.append(od)
    for d in _EBAY_GLOBAL:
        if d not in domains:
            domains.append(d)
    domains = domains[:5 if deep else 3]
    # Query variants (brand aliases like CAWI->Wittkopp, size forms, a native
    # lock word) fire on the FIRST/origin domain — the one most likely to hold
    # the listing — while the other domains get the exact term only, so recall
    # goes up without multiplying requests across every country.
    variants = _query_variants(lock_name, origin, deep)
    plan = []          # (domain, query_string, is_variant)
    for i, dom in enumerate(domains):
        if i == 0:
            for v in variants:
                plan.append((dom, v, v != lock_name))
        else:
            plan.append((dom, lock_name, False))
    tokens = _lock_tokens(lock_name)
    out, seen = [], set()
    # eBay 403s a cold /sch/ request that carries no session cookies. A real
    # browser gets those cookies by loading eBay first, so we do the same:
    # ONE persistent session (browser-TLS via curl_cffi when available), warmed
    # up on each domain's homepage before its first search. Cookies from the
    # warm-up ride along on the search requests.
    sess, _tls = _ebay_session()
    warmed = set()
    import time as _time
    for dom, qstr, is_var in plan:
        q = urllib.parse.quote_plus(qstr.strip())
        url = (f"https://{dom}/sch/i.html?_nkw={q}"
               f"&_ipg={240 if deep else 120}")
        try:
            status_cb(f"Probing {dom} directly"
                      + (f" ({qstr})…" if is_var else "…"))
            if dom not in warmed:
                warmed.add(dom)
                try:
                    sess.get(f"https://{dom}/", timeout=_FB_TIMEOUT)
                    _time.sleep(0.4)
                except Exception:
                    pass
            st, text = _ebay_get(sess, url, dom)
            # Persistent diagnostic so a zero-result eBay is DEBUGGABLE from the
            # saved log: status, page size, whether the HTML even carries /itm/
            # links (if not, it's a wall or a JS-only shell, not a parser bug),
            # and whether it looks bot-walled.
            kb = len(text) // 1024
            has_itm = "/itm/" in text
            blocked = _looks_blocked(st, text)
            diag = (f"eBay diag {dom} '{qstr}': HTTP {st or 'none'}, {kb}KB, "
                    f"itm_links={'yes' if has_itm else 'NO'}, "
                    f"blocked={'yes' if blocked else 'no'}")
            if st != 200:
                _log_diag(diag)
                status_cb(f"  {dom}: HTTP {st or 'no response'} "
                          "on search page")
                continue
            items, why = _parse_ebay_search_diag(text)
            n_img = sum(1 for it in items if len(it) > 3 and it[3])
            n_price = sum(1 for it in items if it[1])
            _log_diag(diag + f", parsed={len(items)}, imgs={n_img}"
                             f", prices={n_price}"
                           + (f", {why}" if why else ""))
            # If eBay served listings (itm_links=yes) but the parser got no
            # titles — OR got titles but no photos — dump a cleaned sample of
            # the card markup around the first /itm/ link so the exact
            # structure (and image tag) is visible in the saved log.
            # `why` means the emptiness is already explained (eBay found
            # nothing and padded the page with substitutes), so no sample:
            # otherwise every no-result query would dump 1.6KB of eBay's
            # fallback grid into the log, which is most queries.
            if has_itm and not why and (not items or n_img == 0):
                _im = re.search(r'/itm/\d{9,}', text)
                if _im:
                    _s = text[max(0, _im.start() - 200): _im.start() + 1700]
                    _s = re.sub(r"\s+", " ", _s.replace("<", " <"))
                    _log_diag("eBay markup sample: " + _s[:1600])
            matched = 0
            for row in items:
                title, price, link = row[0], row[1], row[2]
                img = row[3] if len(row) > 3 else ""
                if tokens and not _match_tokens(title, tokens):
                    continue
                # (Lock-context filtering moved to display time — see
                # _refresh_table. Everything matching the tokens is stored so
                # the "Lock results only" box can be toggled after a scan.)
                if link in seen:
                    continue
                seen.add(link)
                matched += 1
                out.append({
                    "title": title, "price": price, "currency": "",
                    "condition": "used",
                    "site": "eBay" if dom == "www.ebay.com"
                            else "eBay (" + dom.replace("www.ebay.", "") + ")",
                    "url": link, "location": "",
                    "shipping": "unknown",
                    "notes": "found via direct eBay search",
                    "image": img, "preverified": True,
                })
            status_cb(f"  {dom}: {len(items)} result(s) parsed, "
                      f"{matched} matched")
        except Exception as ex:
            status_cb(f"  {dom}: probe error {ex}")
            continue
    return out


# ============================================================================
# eBay Browse API (official, no scraping) — one keyset covers all marketplaces
# ----------------------------------------------------------------------------
# Far more reliable than parsing HTML: no bot-walls, structured fields, and a
# single OAuth app credential (Client ID + Secret) queries EVERY eBay country
# via the X-EBAY-C-MARKETPLACE-ID header. Credentials come from the environment
# (EBAY_CLIENT_ID / EBAY_CLIENT_SECRET); if unset, this module is simply
# inert and the app falls back to the scrape probe. Nothing is hardcoded.
EBAY_OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"
EBAY_BROWSE_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
EBAY_SCOPE = "https://api.ebay.com/oauth/api_scope"

# origin country -> eBay marketplace id (the API's equivalent of the domain).
ORIGIN_EBAY_MKT = {
    "Germany": "EBAY_DE", "Austria": "EBAY_AT", "Switzerland/Germany": "EBAY_CH",
    "Italy": "EBAY_IT", "France": "EBAY_FR", "Spain": "EBAY_ES",
    "Netherlands": "EBAY_NL", "UK": "EBAY_GB", "USA": "EBAY_US",
    "USA/UK": "EBAY_US", "Australia": "EBAY_AU", "Ireland": "EBAY_IE",
    "Belgium": "EBAY_BE", "Poland": "EBAY_PL",
}
_EBAY_MKT_GLOBAL = ["EBAY_US", "EBAY_GB", "EBAY_DE"]
# marketplace id -> currency + a human suffix for the site label
_EBAY_MKT_META = {
    "EBAY_US": ("USD", ""), "EBAY_GB": ("GBP", "co.uk"), "EBAY_DE": ("EUR", "de"),
    "EBAY_FR": ("EUR", "fr"), "EBAY_IT": ("EUR", "it"), "EBAY_ES": ("EUR", "es"),
    "EBAY_AT": ("EUR", "at"), "EBAY_CH": ("CHF", "ch"), "EBAY_NL": ("EUR", "nl"),
    "EBAY_AU": ("AUD", "com.au"), "EBAY_IE": ("EUR", "ie"),
    "EBAY_BE": ("EUR", "be"), "EBAY_PL": ("PLN", "pl"),
}

_ebay_token_cache = {"token": None, "exp": 0}

def _ebay_credentials():
    cid = os.environ.get("EBAY_CLIENT_ID", "").strip()
    secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    return (cid, secret) if (cid and secret) else (None, None)

def ebay_api_enabled():
    return _ebay_credentials()[0] is not None

def _ebay_token(status_cb=lambda s: None):
    """Fetch/cache an application OAuth token (client-credentials grant).
    Cached until ~1 min before expiry. Returns None if creds missing or the
    token call fails (caller then just skips the API)."""
    import time as _t
    cid, secret = _ebay_credentials()
    if not cid:
        return None
    now = _t.time()
    if _ebay_token_cache["token"] and now < _ebay_token_cache["exp"] - 60:
        return _ebay_token_cache["token"]
    try:
        import base64
        basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
        r = requests.post(
            EBAY_OAUTH_URL,
            headers={"Authorization": f"Basic {basic}",
                     "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "client_credentials", "scope": EBAY_SCOPE},
            timeout=30)
        if r.status_code != 200:
            status_cb(f"  eBay API auth failed: HTTP {r.status_code}")
            return None
        j = r.json()
        tok = j.get("access_token")
        if not tok:
            return None
        _ebay_token_cache["token"] = tok
        _ebay_token_cache["exp"] = now + int(j.get("expires_in", 7200))
        return tok
    except Exception as ex:
        status_cb(f"  eBay API auth error: {ex}")
        return None

def _parse_ebay_api_items(payload, marketplace):
    """Turn a Browse API item_summary/search JSON response into listing tuples
    (title, price_str, url, condition, location)."""
    out = []
    if not isinstance(payload, dict):
        return out          # defensive: eBay 200s are JSON objects, but a
        #                     malformed body must degrade, not raise
    for it in payload.get("itemSummaries", []) or []:
        title = (it.get("title") or "").strip()
        url = it.get("itemWebUrl") or it.get("itemHref") or ""
        price = ""
        pr = it.get("price") or {}
        if pr.get("value"):
            cur = pr.get("currency") or _EBAY_MKT_META.get(marketplace, ("", ""))[0]
            price = f"{pr['value']} {cur}".strip()
        cond = (it.get("condition") or "").strip().lower() or "used"
        loc = ""
        il = it.get("itemLocation") or {}
        loc = il.get("country") or ""
        img = (it.get("image") or {}).get("imageUrl") or ""
        if not img:
            ti = it.get("thumbnailImages") or []
            if ti:
                img = (ti[0] or {}).get("imageUrl") or ""
        if title and url:
            out.append((title, price, _canon_ebay_url(url), cond, loc, img))
    return out

def _ebay_api_params(lock_name, limit):
    """Browse-API query params. When the user's country is set, filter to
    listings that actually DELIVER there (deliveryCountry) — free precision
    the scrape path can't match."""
    p = {"q": lock_name.strip(), "limit": str(limit)}
    if _SHIPTO["iso2"]:
        p["filter"] = "deliveryCountry:" + _SHIPTO["iso2"]
    return p


def search_ebay_api(lock_name, status_cb, deep=False, origin=""):
    """Search eBay via the official Browse API across the origin marketplace
    first, then the global ones. Returns listing dicts shaped exactly like the
    scrape probe (so results merge/dedupe cleanly). Inert if no credentials."""
    tok = _ebay_token(status_cb)
    if not tok:
        return []
    markets = []
    om = ORIGIN_EBAY_MKT.get(origin)
    if om:
        markets.append(om)
    for m in _EBAY_MKT_GLOBAL:
        if m not in markets:
            markets.append(m)
    markets = markets[:5 if deep else 3]
    tokens = _lock_tokens(lock_name)
    limit = 100 if deep else 50
    out, seen = [], set()
    for mkt in markets:
        try:
            status_cb(f"eBay API: searching {mkt}…")
            r = requests.get(
                EBAY_BROWSE_URL,
                headers={"Authorization": f"Bearer {tok}",
                         "X-EBAY-C-MARKETPLACE-ID": mkt,
                         "Content-Type": "application/json"},
                params=_ebay_api_params(lock_name, limit),
                timeout=30)
            if r.status_code == 401:
                # token expired mid-run — refresh once and retry this market
                _ebay_token_cache["token"] = None
                tok = _ebay_token(status_cb)
                if not tok:
                    break
                r = requests.get(
                    EBAY_BROWSE_URL,
                    headers={"Authorization": f"Bearer {tok}",
                             "X-EBAY-C-MARKETPLACE-ID": mkt,
                             "Content-Type": "application/json"},
                    params=_ebay_api_params(lock_name, limit),
                    timeout=30)
            if r.status_code != 200:
                status_cb(f"  {mkt}: HTTP {r.status_code}")
                continue
            items = _parse_ebay_api_items(r.json(), mkt)
            suffix = _EBAY_MKT_META.get(mkt, ("", ""))[1]
            matched = 0
            for title, price, url, cond, loc, img in items:
                if tokens and not _match_tokens(title, tokens):
                    continue
                # (Lock-context filtering moved to display time — see
                # _refresh_table.)
                if url in seen:
                    continue
                seen.add(url)
                matched += 1
                out.append({
                    "title": title, "price": price, "currency": "",
                    "condition": cond,
                    "site": "eBay" if not suffix else f"eBay ({suffix})",
                    "url": url, "location": loc, "shipping": "unknown",
                    "notes": "found via eBay API", "image": img,
                    "preverified": True,
                })
            status_cb(f"  {mkt}: {len(items)} item(s), {matched} matched")
        except Exception as ex:
            status_cb(f"  {mkt}: eBay API error {ex}")
            continue
    return out


# ============================================================================
# Additional no-API-key marketplace probes (Catawiki, Leboncoin, Kleinanzeigen)
# ----------------------------------------------------------------------------
# Same idea as the eBay probe: fetch the site's own search-results page and
# parse listings ourselves — zero API credits. These sites are JS-heavy and
# defended, so each parser is best-effort: it prefers structured data embedded
# in the page (JSON-LD, __NEXT_DATA__, itemprop microdata), falls back to
# listing-anchor scraping, and ALWAYS degrades to [] on trouble. They may need
# maintenance when a site changes its markup.
_SCRAPE_HEADERS = {
    "User-Agent": _BROWSER_UA,
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "en-US,en;q=0.9,de;q=0.7,fr;q=0.7,*;q=0.5",
    "Referer": "https://www.google.com/",
    "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "cross-site", "Upgrade-Insecure-Requests": "1",
}

_BLOCK_PHRASES = (
    "pardon our interruption", "are you a human", "are you a robot",
    "captcha", "just a moment", "attention required", "access denied",
    "unusual traffic", "request blocked", "px-captcha",
    "challenge-platform", "enable javascript and cookies",
    "checking your browser",
)

def _looks_blocked(status, text):
    """Heuristic: is this response a bot-wall/challenge rather than results?
    Challenge pages are small; real search pages are big — so the phrase test
    only applies to short responses, which keeps the word 'captcha' in the
    footer of a real 100 KB results page from false-positiving."""
    if status in (403, 407, 429, 503, 509):
        return True
    t = text or ""
    if len(t) < 25000:
        low = t[:8000].lower()
        return any(p in low for p in _BLOCK_PHRASES)
    return False

def _curl_cffi_active():
    """True when the curl_cffi browser-TLS transport is importable — logged
    at startup so a log can tell WHICH transport a bot-walled site saw."""
    try:
        import curl_cffi  # noqa: F401
        return True
    except Exception:
        return False


def _scrape_transports():
    """Ordered fetch transports for scraping: browser-TLS (curl_cffi,
    impersonating Chrome's TLS fingerprint) first when bundled — many
    marketplaces bot-wall plain-requests TLS no matter how good the headers
    are — then standard requests. Without curl_cffi, a second plain slot
    still gives transient failures one retry."""
    out = []
    try:
        from curl_cffi import requests as _cffi

        def _tls_get(url, headers, timeout, _c=_cffi):
            t = timeout[-1] if isinstance(timeout, (tuple, list)) else timeout
            s = _c.Session(impersonate="chrome")
            try:
                return s.get(url, headers=headers, timeout=t or 30)
            finally:
                try:
                    s.close()
                except Exception:
                    pass
        out.append(("browser-TLS", _tls_get))
    except Exception:
        pass

    def _std_get(url, headers, timeout):
        r = requests.get(url, headers=headers, timeout=timeout,
                         allow_redirects=True)
        try:
            ct = (r.headers.get("content-type") or "").lower()
            if "charset" not in ct and \
                    (r.encoding or "").lower() in ("", "iso-8859-1"):
                r.encoding = r.apparent_encoding or "utf-8"
        except Exception:
            pass
        return r
    out.append(("standard", _std_get))
    if len(out) == 1:
        out.append(("standard retry", _std_get))
    return out

def _scrape_get(url, status_cb=lambda s: None, label="", timeout=None,
                headers=None, attempts=2):
    """Hardened GET used by every scraping probe. Browser-TLS transport when
    available, realistic headers, bot-wall detection, and one retry on the
    alternate transport with a short jittered pause. Returns (status, text);
    (0, "") only when every attempt errored. A blocked-everywhere fetch still
    returns the last (status, text) so callers keep their own keep/drop
    policy (the verifier treats walls as keep-unverified, for instance)."""
    import time as _time
    import random as _random
    hdrs = dict(_SCRAPE_HEADERS)
    if headers:
        hdrs.update(headers)
    to = timeout if timeout is not None else PROBE_TIMEOUT
    transports = _scrape_transports()[:max(1, attempts)]
    last = (0, "")
    for i, (tname, getter) in enumerate(transports):
        if i:
            _time.sleep(0.5 + _random.random() * 0.7)
        try:
            r = getter(url, hdrs, to)
        except Exception as ex:
            status_cb(f"  {label or url[:40]}: {tname} fetch error {ex}")
            continue
        st = getattr(r, "status_code", 0) or 0
        try:
            text = r.text or ""
        except Exception:
            text = ""
        last = (st, text)
        if not _looks_blocked(st, text):
            return last
        if i + 1 < len(transports):
            status_cb(f"  {label or url[:40]}: bot-wall via {tname} "
                      f"(HTTP {st}) — retrying with {transports[i+1][0]}…")
            continue
        status_cb(f"  {label or url[:40]}: bot-wall on every transport "
                  f"(HTTP {st})")
    return last

_MP_UA = {
    "User-Agent": _BROWSER_UA,
    "Accept-Language": "en;q=0.9,fr;q=0.8,de;q=0.8,*;q=0.5",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Currencies of every marketplace Lock Hunter probes. PRE = tokens that come
# BEFORE the amount ("CHF 45", "US $12", "₪120"); SUF = tokens that come AFTER
# ("249 kr", "12 000 Ft", "3400円"). Codes cover eBay/JSON-LD style prices
# ("SEK 249"); symbols cover on-page prices.
_MP_CUR_PRE = (r"US\s*\$|AU\s*\$|CA\s*\$|C\s*\$|NZ\s*\$|HK\s*\$|R\$|"
               r"€|£|\$|¥|₪|₽|₺|₴|Kč|zł|Ft|лв|руб|грн|"
               r"EUR|GBP|USD|CHF|SEK|NOK|DKK|ISK|PLN|CZK|HUF|RON|RSD|BGN|"
               r"TRY|ILS|RUB|UAH|JPY|CNY|CAD|AUD|NZD|BRL|BYN")
_MP_CUR_SUF = (r"€|£|\$|¥|₪|₽|₺|₴|kr\.?|Kč|zł|Ft|лв|дин|din|lei|руб|Br|円|元|"
               r"EUR|GBP|USD|CHF|SEK|NOK|DKK|ISK|PLN|CZK|HUF|RON|RSD|BGN|"
               r"TRY|TL|ILS|RUB|UAH|JPY|CNY")
# amount: 12 / 12.34 / 1,234.56 / 1 234,56 (space or nbsp thousands) plus the
# Swiss "45.–" ending
_MP_AMT = r"\d(?:[\d., ]{0,12}\d)?(?:[.,]\s?[–—-])?"

def _mp_price_near(text, idx, window=240):
    """Find a price-looking token near a position in text. Knows the currency
    of every site the app probes — €/£/$ plus kr (SEK/NOK/DKK/ISK), Kč, zł,
    Ft, CHF, ₪, ₽, ₺/TL, лв, din, lei, ¥/円 … — in both prefix ("CHF 45.–")
    and suffix ("12 000 Ft", "249 kr") positions, plus the Swedish "249:-"
    shorthand. Space/nbsp thousands are handled."""
    return _mp_price_scan(text[idx:idx + window])


def _mp_price_scan(seg, last=False, with_gap=False):
    """The price-token regexes, run over one already-sliced segment. `last`
    picks the final match instead of the first — used when scanning BACKWARDS
    from a title anchor, where the nearest price is the one just before it.
    With `with_gap`, returns (price, characters between the price and the end
    of the segment (last=True) or its start (last=False))."""
    seg = (str(seg or "").replace("&nbsp;", " ").replace("&#160;", " ")
              .replace("\u00a0", " ").replace("\u202f", " ")
              .replace("\xa0", " "))
    pats = (r"(?<![A-Za-z])((?:" + _MP_CUR_PRE + r")\s?" + _MP_AMT + r")",
            r"(" + _MP_AMT + r"\s?(?:" + _MP_CUR_SUF + r"))(?![A-Za-z])",
            r"(\d[\d ]{0,9}\d\s?:[-–—]|\d\s?:[-–—])")
    for pat in pats:
        found = list(re.finditer(pat, seg))
        if found:
            m = found[-1] if last else found[0]
            txt = re.sub(r"\s+", " ", m.group(1)).strip()
            if with_gap:
                return txt, (len(seg) - m.end() if last else m.start())
            return txt
    return ("", 10 ** 9) if with_gap else ""

def _find_listing_link_pos(html, url):
    """Position of a listing's REAL anchor in the page markup. The same path
    usually also appears inside a head-of-page JSON-LD blob, so a naive find()
    would land there and read a neighbouring card's price — anchor-context
    (href=) is required, with a last-resort of the LAST occurrence (markup
    follows the head)."""
    path = url.split("://")[-1].split("?")[0]
    path = path[path.find("/"):] if "/" in path else "/" + path
    for probe in (f'href="{path}', f"href='{path}"):
        i = html.find(probe)
        if i != -1:
            return i
    keys = []
    tail = path.rstrip("/").split("/")[-1]
    if len(tail) >= 4:          # 1-3 char tails match all over the page
        keys.append(tail)
    m = re.search(r"\d{6,}", path)
    if m and m.group(0) not in keys:
        keys.append(m.group(0))
    for k in keys:
        for mm in re.finditer(re.escape(k), html):
            if "href=" in html[max(0, mm.start() - 160):mm.start()]:
                return mm.start()
    for k in keys:
        i = html.rfind(k)
        if i != -1:
            return i
    return -1


def _enrich_prices_from_html(items, html):
    """For (title, price, url[, ...]) tuples whose price is EMPTY — typical
    when a site's JSON-LD ItemList names products but carries no offers
    (Tradera does this) — find each listing's own link in the page markup and
    read the price token next to it. Entries that already have a price are
    untouched."""
    fixed = []
    for t in items:
        title, price, url = t[0], t[1], t[2]
        if not price and url:
            i = _find_listing_link_pos(html, url)
            if i != -1:
                price = _mp_price_near(html, i, 700)
        fixed.append((title, price) + tuple(t[2:]))
    return fixed


def _jsonld_products(html):
    """Yield product-ish dicts from any <script type=ld+json> blocks."""
    out = []
    for m in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html, re.S | re.I):
        raw = m.group(1).strip()
        try:
            data = json.loads(raw)
        except Exception:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                t = node.get("@type", "")
                t = " ".join(t) if isinstance(t, list) else str(t)
                if "Product" in t or "Offer" in t or "Vehicle" in t:
                    out.append(node)
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
    return out

_IMG_JUNK = ("sprite", "icon", "logo", "placeholder", "blank", "spacer",
             "1x1", "pixel", "/svg", ".svg", "loading", "no-image",
             "noimage", "default", "avatar")


def _clean_img_url(u):
    u = (u or "").strip().replace("&amp;", "&")
    if u.startswith("//"):
        u = "https:" + u
    return u


# Matches an HTML attribute value that may be double-quoted, single-quoted, or
# UNQUOTED — eBay now ships minified search markup where href/src/etc. have no
# quotes (href=https://... , src=https://...). Group 1/2/3 = the three forms.
_ATTR_VAL = r'''(?:"([^"]+)"|'([^']+)'|([^\s"'>]+))'''


def _attr_val(m):
    return _clean_img_url(m.group(1) or m.group(2) or m.group(3) or "")


def _first_image_url(window):
    """Pick the best real photo URL from a chunk of card HTML. Tolerant of
    eBay's minified markup where attribute values are UNQUOTED. Prefers
    lazy-load attributes (data-src / srcset — their value is the real URL, the
    plain src is often a 1x1 or base64 placeholder), then plain src, then JSON
    image fields; filters out sprites, icons, logos and placeholders."""
    cands = []
    # lazy-load / data-* image attributes first (most reliable real URL)
    for attr in ("data-src", "data-imgsrc", "data-original", "data-lazy",
                 "data-image", "data-thumb", "data-defersrc", "data-img"):
        for m in re.finditer(attr + r'\s*=\s*' + _ATTR_VAL, window, re.I):
            cands.append(_attr_val(m))
    # srcset: take the first URL of the candidate list
    for m in re.finditer(r'\bsrcset\s*=\s*' + _ATTR_VAL, window, re.I):
        v = (m.group(1) or m.group(2) or m.group(3) or "")
        cands.append(_clean_img_url(v.split(",")[0].strip().split(" ")[0]))
    # plain src, but NOT the 'src' inside data-src / xlink:src etc.
    for m in re.finditer(r'(?<![-\w:])src\s*=\s*' + _ATTR_VAL, window, re.I):
        cands.append(_attr_val(m))
    # JSON-ish image fields
    for m in re.finditer(
            r'"(?:image|imageUrl|thumbnailUrl|img|thumbnail)"\s*:\s*"([^"]+)"',
            window, re.I):
        cands.append(_clean_img_url(m.group(1)))
    for u in cands:
        ul = u.lower()
        if not ul.startswith("http") or u.startswith("data:"):
            continue
        if any(b in ul for b in _IMG_JUNK):
            continue
        if re.search(r"\.(?:jpe?g|png|webp|avif)(?:[?#]|$)", ul) or \
                any(w in ul for w in ("/img", "image", "media", "photo",
                                      "thumb", "/i/", "ebayimg", "static")):
            return u
    return ""


def _img_near_link(html, link):
    """Best-effort thumbnail for a listing whose parser didn't supply one: find
    the listing's href in the page and take the nearest photo in that card.
    Marketplaces render the image right next to the link, so a tight window
    around the href position catches the card's own photo without modifying
    each of the ~46 site parsers."""
    try:
        path = re.sub(r"^https?://[^/]+", "", link or "").split("?")[0]
        idx = -1
        if len(path) >= 5:
            idx = html.find(path)
        if idx < 0:
            seg = path.rstrip("/").split("/")[-1]
            if len(seg) >= 5:
                idx = html.find(seg)
        if idx < 0:
            return ""
        return _first_image_url(html[max(0, idx - 700): idx + 1400])
    except Exception:
        return ""


def _offer_image(node):
    """Image URL from a JSON-LD product/offer node (string, list, or an
    ImageObject dict)."""
    img = node.get("image") or node.get("thumbnailUrl") or ""
    if isinstance(img, list) and img:
        img = img[0]
    if isinstance(img, dict):
        img = img.get("url") or img.get("contentUrl") or ""
    return _clean_img_url(img) if isinstance(img, str) else ""


def _offer_price(node):
    off = node.get("offers")
    if isinstance(off, list) and off:
        off = off[0]
    if isinstance(off, dict):
        p = off.get("price") or off.get("lowPrice") or ""
        cur = off.get("priceCurrency") or ""
        if p:
            return f"{p} {cur}".strip()
    return ""

# A size delimiter that _norm_sizes removed. Kept ONLY in the matching copy
# of a title (_match_tokens) so the boundary rules in _token_occurs can tell a
# real digit neighbour ("6000" around "600") from two numbers that gluing
# pushed together ("45/30 x 2" -> "45302"): v7.0.2, review finding 1.
_SIZE_SEAM = "\x01"
_SIZE_DELIM_RE = re.compile(r'(?<=\d)\s*[/xX\u00d7\u2715-]\s*(?=\d)')


def _norm_sizes(s, seam=""):
    """Collapse the many ways sellers write a lock size to ONE canonical form
    so matching and querying line up: 83/45, 83-45, 83x45 and 8345 all become
    '8345'. Runs on FOLDED text. Only joins across a single size delimiter
    that has a digit on each side, so words and spaced-out numbers are not
    fused ('83 45' and '83//45' stay as they are).

    `seam` (v7.0.2, internal): what to leave behind where a delimiter was
    removed — "" for the canonical form everything else uses, _SIZE_SEAM for
    the matching copy (see _token_occurs)."""
    return _SIZE_DELIM_RE.sub(seam, s)

# Brand aliases: every set is a group of names that mean the SAME maker/line.
# Used two ways — at match time (any alias in the title satisfies that brand
# token) and at query time (each alias becomes an extra search variant). Keep
# entries FOLDED (lowercase, no accents) since that's how they're compared.
_BRAND_ALIASES = [
    {"mul-t-lock", "mult-lock", "multlock", "mtl", "mul t lock"},
    {"cawi", "wittkopp", "carl wittkopp"},
    {"s&g", "s & g", "s and g", "sargent & greenleaf",
     "sargent and greenleaf", "sargent greenleaf", "sng"},
    {"burg-wachter", "burg wachter", "burgwachter", "burg-waechter",
     "burg waechter", "burgwaechter", "burg"},
    {"zeiss ikon", "zi ikon", "zeiss", "zi"},
    {"assa abloy", "assaabloy", "assa"},
    {"dorma kaba", "dormakaba", "kaba"},
    {"corbin russwin", "corbin", "russwin"},
    {"abloy protec", "abloy protec2", "protec2", "protec 2"},
    {"emhart", "emha"},
]
_ALIAS_INDEX = {}
for _grp in _BRAND_ALIASES:
    for _a in _grp:
        _ALIAS_INDEX.setdefault(_a, set()).update(_grp)


def _alias_variants(term):
    """Yield query variants of a term where a recognized brand alias is
    swapped for its siblings (e.g. 'Mul-T-Lock C10' -> 'MTL C10'). The longest
    matching alias phrase wins so multi-word brands substitute cleanly. Capped
    to keep request counts sane.

    BOUNDARY-GUARDED, exactly like _canon_aliases: an alias only counts when
    it stands alone as a word. Until v7.0.4 this matched bare substrings, so
    'kaba' fired inside 'Dekaba Guard' and the app really did search for
    'dedormakaba guard'; the two-letter 'zi' (Zeiss Ikon) matched inside any
    name containing those letters, turning 'Zieher 5' into 'zeisseher 5'.
    Both were seen in a live batch hunt.

    Deterministic: aliases are ranked longest-first with an alphabetical tie
    break, and siblings are substituted in sorted order, so the capped list
    is the SAME in every process. _ALIAS_INDEX is built from sets, whose
    iteration order is not stable across runs — the same reason _ALIAS_CANON
    sorts. Without this the s&g (6) and burg (7) groups overflow the cap of 4
    and a different subset got searched each launch.

    Siblings are ordered LONGEST FIRST because that is also the better search:
    the expanded spellings ('sargent greenleaf') are what sellers type and are
    distinctive, while the short ones ('sng', 'zi', 'burg') are the initialisms
    that drag in unrelated listings. When a group overflows the cap it is the
    junk-generating end that gets dropped."""
    low = _fold(term)
    out = []
    for alias in sorted(_ALIAS_INDEX, key=lambda a: (-len(a), a)):
        if not alias:
            continue
        pat = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        if not re.search(pat, low):
            continue
        for sib in sorted(_ALIAS_INDEX[alias], key=lambda s: (-len(s), s)):
            if sib == alias:
                continue
            # replacement via a lambda so a sibling containing \ or & is
            # never read as a backreference
            variant = re.sub(pat, lambda _m, _s=sib: _s, low, count=1)
            variant = re.sub(r"\s+", " ", variant).strip()
            if variant and variant not in out:
                out.append(variant)
        break
    return out[:4]


_ALIAS_CANON = []      # (alias_phrase, canonical_single_token), longest first
for _grp in _BRAND_ALIASES:
    _alnum = [a for a in _grp if a.isalnum()]
    _canon = min(_alnum or _grp, key=len)
    _canon = re.sub(r"[^a-z0-9]+", "", _canon) or "x"
    for _al in _grp:
        _ALIAS_CANON.append((_al, _canon))
# longest alias first; ties broken alphabetically so the order is the SAME in
# every process (the list is built from sets — v7.0.2) and matches the phone
# page's hardcoded copy
_ALIAS_CANON.sort(key=lambda p: (-len(p[0]), p[0]))


def _canon_aliases(folded):
    """Replace any brand-alias spelling with one canonical token so multi-word
    brands (Mul-T-Lock -> mtl, Sargent and Greenleaf -> sng) survive being
    split into tokens. Boundary-guarded so a short canon can't match inside an
    unrelated word."""
    for alias, canon in _ALIAS_CANON:
        folded = re.sub(r'(?<![a-z0-9])' + re.escape(alias) + r'(?![a-z0-9])',
                        canon, folded)
    return folded


def _lock_tokens(name):
    """Canonical match tokens for a lock name: accent-folded, brand-aliases
    canonicalized, sizes glued (83/45 -> 8345), split on non-alphanumerics.
    Single-character MODEL designators are kept — digits always ('Kaba 8'),
    letters only when UPPERCASE in the original name ('GOAL Z' keeps z) —
    while single lowercase words ('a padlock') are dropped as noise. Dropping
    them all used to make 'Kaba 8' match every Kaba and 'GOAL Z' every GOAL.
    The one place token lists are made, so every probe matches identically."""
    prepared = _norm_sizes(_canon_aliases(_fold(name)))
    keep_singles = {t.lower() for t in re.split(r"[^0-9A-Za-z]+", str(name or ""))
                    if len(t) == 1 and (t.isdigit() or t.isupper())}
    toks = [t for t in re.split(r"[^a-z0-9]+", prepared)
            if len(t) > 1 or t in keep_singles]
    # _fold() maps every non-ASCII character to a space, so the Japanese,
    # Cyrillic or Chinese part of a name vanishes here — and for a name with
    # NO Latin part the token list came back empty, which switches the "does
    # this title match?" guard off entirely in every probe (the sweep then
    # accepted whatever the site returned: jeans, games, other people's
    # padlocks). Carry the non-Latin words through as tokens of their own —
    # but ONLY the words that folding erases (CJK, Cyrillic, Greek…). An
    # accented Latin word ('Wächter', 'Sémag', 'Dény') already sits in `toks`
    # in its folded form ('wachter'); carrying it as a mandatory literal token
    # too (v6.x–v7.0.1) meant those 19 catalog names matched nothing but the
    # exact precomposed spelling and could never match the folded Bazaar feed.
    toks += [t for t in re.split(r"[^\w]+", str(name or "").casefold())
             if len(t) > 1 and not t.isascii() and not _fold(t)]
    return toks


def _match_tokens(title, tokens):
    """True if EVERY search token appears in the title, size-tolerant and
    alias-aware: the title is put through the same fold -> canon-alias ->
    size-glue pipeline as the tokens, so '8345' matches '83/45' and a title
    saying 'MTL' satisfies a 'Mul-T-Lock' token. Exact-model discipline holds —
    each token must still be accounted for. SHORT tokens (1-2 chars — model
    designators like '8', 'Z', 'N1') must stand alone on word boundaries,
    otherwise '8' would match inside '1980' and 'z' inside 'zylinder'."""
    if not title or not tokens:
        return False
    tl_raw = _canon_aliases(_fold(title))
    tl = _norm_sizes(tl_raw)
    # same string with the removed size delimiters marked (v7.0.2) — equal to
    # `tl` when the title had none, which is the usual case
    tl_seam = _norm_sizes(tl_raw, _SIZE_SEAM) if len(tl) != len(tl_raw) else tl
    # _fold() erases non-Latin scripts, so a Japanese/Cyrillic token can only
    # be found in the title as the user actually typed it.
    tl_native = None
    for tok in tokens:
        if not tok.isascii():
            if tl_native is None:
                tl_native = str(title).casefold()
            if tok in tl_native:
                continue
            return False
        tk = _norm_sizes(_canon_aliases(tok))
        if len(tok) <= 2:
            # check the size-glued, the raw AND the seam-marked title: gluing
            # can fuse a short model number into a size ("Kaba 8 x 22mm" ->
            # "kaba 822mm", "Mul-T-Lock 7X7 x 2" -> "772"), which would
            # wrongly hide a genuine match. In the seam copy the join is
            # still marked, so the boundary holds (v7.0.2).
            pat = r"(?<![a-z0-9])" + re.escape(tok) + r"(?![a-z0-9])"
            if re.search(pat, tl) or re.search(pat, tl_raw):
                continue
            if tl_seam is not tl and any(
                    _SIZE_SEAM in tl_seam[a:b]
                    for a, b in _seam_bounded_spans(tok, tl_seam)):
                continue
            if tk != tok and tk in tl:
                continue
            return False
        if _token_occurs(tok, tk, tl, tokens, tl_seam):
            # …but a purely alphabetic token that appears ONLY as the head of
            # a long part number is not that lock: searching "FUG" must not
            # match "FUG500010", a Land Rover tailgate actuator. A genuine
            # listing writes the name as its own word somewhere.
            if tok.isalpha() and tok not in _title_words(tl) \
                    and _only_in_part_number(tok, tl, tokens):
                return False
            continue
        return False
    return True


def _title_words(tl):
    return set(re.split(r"[^a-z0-9]+", tl))


# Generic lock nouns and filler words that occur in catalog names ("Master
# Lock 150", "Any Cutaway Lock", "Chubb 3G114 5 lever", "ABUS Series 83") and
# legitimately live INSIDE compounds and plurals in listing titles
# ("Masterlock", "padlocks", "levers", "keys"). They carry no model
# discrimination, so they keep the anywhere-in-the-title rule of v7.0.1 and
# earlier; brand and model tokens do not (see _token_occurs).
_LOOSE_TOKENS = frozenset({
    "lock", "locks", "padlock", "padlocks", "key", "keys", "lever", "levers",
    "cylinder", "cylinders", "pin", "pins", "disc", "disk", "camlock",
    "cabinet", "door", "rim", "safe", "mortice", "mortise", "deadbolt",
    "tubular", "dimple", "wafer", "chain", "shackle", "laminated", "brass",
    "steel", "metal", "combination", "cutaway", "tool", "any", "with", "and",
    "from", "non", "out", "otherwise", "unless", "known", "specified",
    "formerly", "model", "brand", "company", "corporation", "inc", "tbd",
    "unranked", "generic", "unknown", "series", "serie", "system", "systems",
    "clone", "look", "double", "dual", "five", "six", "nine", "round",
    "level", "code", "magnetic", "security", "professional", "commercial",
    "residential", "marine", "home", "house", "profile", "profil",
})
# Lock NOUNS (English + every language the sweep sees), FOLDED. Used only by
# _compact_spelling, to recognise a title word that glues the brand to its
# noun ("Yalelock", "Abusschloss", "Diskusschloss", "Assalas") as this lock
# written compactly. Deliberately NOT the whole of _LOOSE_TOKENS: name
# fillers ("any", "with", "series", "model"…) are not compound parts.
_COMPACT_FILLER = sorted({
    "lock", "locks", "padlock", "padlocks", "key", "keys", "lever", "levers",
    "cylinder", "cylinders", "camlock", "deadbolt", "mortice", "mortise",
    "rim", "cabinet", "door", "safe", "chain", "shackle", "disc", "disk",
    "tubular", "dimple", "wafer", "pin", "pins",
    "schloss", "schlosser", "schlossern", "vorhangeschloss", "hangeschloss",
    "zylinder", "las", "lasen", "laset", "hanglas", "hengelas", "haengelas",
    "hangelas", "lukko", "lukot", "riippulukko", "lukk", "lukud", "tabalukk",
    "slot", "sloten", "slotje", "hangslot", "cilinder", "serrure", "serrures",
    "cadenas", "cylindre", "candado", "candados", "cilindro", "lucchetto",
    "lucchetti", "zamek", "zamki", "klodka", "klodki", "kladka", "kilit",
    "kilidi", "lakat", "zar", "cle", "cles", "clef", "chiave", "chiavi",
    "llave", "llaves", "nyckel", "nycklar", "nokkel", "nogle", "avain",
    "avaimet", "klucz", "klic", "kluc", "voti", "votmed", "schlussel",
}, key=lambda t: (-len(t), t))
_COMPACT_FILLER_SET = frozenset(_COMPACT_FILLER)
_COMPACT_LENS = sorted({len(t) for t in _COMPACT_FILLER}, reverse=True)
_COMPACT_MAX_WORD = 64        # longer than any real lock name: never compact
_COMPACT_MEMO = {}


def _compact_spelling(word, tokens):
    """True when a title WORD that glues letters onto a token is just this lock
    written compactly ('masterlock' = master + lock, 'abloypl330' = abloy +
    pl330, 'yalelock' = yale + a lock noun, 'diskusschloss') or an English
    plural of it ('levers', 'classics').

    Implemented as a segmentation test (v7.0.2): can the word be tiled end to
    end by this search's tokens, lock nouns and digit runs, allowing a
    trailing 's'/'es'? Stripping the pieces one after another (the first
    v7.0.2 attempt) depended on the order and shredded 52 catalog tokens that
    happen to CONTAIN a lock noun — 'classic' holds the Swedish 'las', so
    'classics' stopped matching."""
    if not word or len(word) > _COMPACT_MAX_WORD:
        return False
    key = (word, tokens if isinstance(tokens, tuple) else tuple(tokens))
    hit = _COMPACT_MEMO.get(key)
    if hit is not None:
        return hit
    pieces = {t for t in key[1] if t and t.isascii()}
    lens = sorted({len(t) for t in pieces} | set(_COMPACT_LENS), reverse=True)
    n = len(word)
    reach = [False] * (n + 1)
    reach[0] = True
    for i in range(n):
        if not reach[i]:
            continue
        j = i
        while j < n and word[j].isdigit():   # a digit run is always allowed
            j += 1
        if j > i:
            reach[j] = True
        for L in lens:
            if i + L > n:
                continue
            part = word[i:i + L]
            if part in pieces or part in _COMPACT_FILLER_SET:
                reach[i + L] = True
    out = reach[n] or any(word.endswith(t) and reach[n - len(t)]
                          for t in ("es", "s"))
    if len(_COMPACT_MEMO) > 20000:
        _COMPACT_MEMO.clear()
    _COMPACT_MEMO[key] = out
    return out


_SEAM_PAT_MEMO = {}


def _seam_pattern(tok):
    """Compiled pattern matching `tok` in a seam-marked title, tolerating a
    removed size delimiter between any two characters (seams only ever sit
    between digits, so this can never match anything else)."""
    pat = _SEAM_PAT_MEMO.get(tok)
    if pat is None:
        if len(_SEAM_PAT_MEMO) > 4000:
            _SEAM_PAT_MEMO.clear()
        pat = re.compile((_SIZE_SEAM + "?").join(re.escape(c) for c in tok))
        _SEAM_PAT_MEMO[tok] = pat
    return pat


_SEAM_BOUND_MEMO = {}


def _seam_bounded(tok):
    """`tok` on word boundaries in a seam-marked title, tolerating a removed
    size delimiter between characters (used for 1-2 character model
    designators; a seam is not alphanumeric, so it IS a boundary)."""
    pat = _SEAM_BOUND_MEMO.get(tok)
    if pat is None:
        if len(_SEAM_BOUND_MEMO) > 4000:
            _SEAM_BOUND_MEMO.clear()
        # The lookBEHIND also refuses a seam: a token that sits AFTER a glue
        # join is the second operand of a size/quantity ("Master Lock 150x2"
        # -> "150\x012"), not the model — v7.0.2 review rv-2. On the right a
        # seam IS a boundary ("Kaba 8 x 22mm" -> "8\x0122mm" still matches).
        pat = re.compile(r"(?<![a-z0-9" + _SIZE_SEAM + r"])"
                         + (_SIZE_SEAM + "?").join(re.escape(c) for c in tok)
                         + r"(?![a-z0-9])")
        _SEAM_BOUND_MEMO[tok] = pat
    return pat


def _seam_bounded_spans(tok, hay):
    """(start, end) of every word-bounded occurrence of `tok` in a seam-marked
    title, overlapping (step 1). Only a span that CONTAINS a seam tells the
    caller anything new: a plain occurrence was already judged against the
    glued and the raw title (v7.0.2 review rv-2 — "Master Lock 150x2" must
    not satisfy the model token "2", while "Mul-T-Lock 7X7 x 2" must still
    satisfy "77", whose two digits sit either side of a join)."""
    pat = _seam_bounded(tok)
    i = 0
    while i <= len(hay) - len(tok):
        m = pat.search(hay, i)
        if m is None:
            return
        yield m.start(), m.end()
        i = m.start() + 1


def _token_occurs(tok, tk, tl, tokens, tl_seam=None):
    """Boundary-aware presence test for a token of 3+ characters (v7.0.2).

    Plain substring containment (v4-v7.0.1) let "ASSA 600" match "ASSA Twin
    6000", "Yale 500" match "Yale 5000", "ABUS 65/40" match "ABUS 165/40",
    "Titan" match "Titanium", "Union" match "Reunion" and "DOM" match
    "random" - and every such row was stored, fed the price medians and lit
    the Bazaar hint. Now a token has to stand on its own inside the title
    word that holds it:
      * a digit boundary is never crossed - a token that starts/ends with a
        digit may not have another digit glued to that end ("600" is not in
        "6000", "6540" not in "16540"), while letters glued to a model number
        are fine ("abus8345", "ruko600", "8345mm", "114e", "mtl400");
      * a token that starts/ends with a LETTER may have letters glued to that
        end only when the whole word is a compact spelling of this very lock
        or its plural (_compact_spelling: "masterlock", "abloypl330",
        "yalelock", "levers") - so "titan" is not "titanium" and "era" is
        not "camera";
      * the generic words in _LOOSE_TOKENS keep the old anywhere rule.
    A digit that only became a neighbour because _norm_sizes glued a size
    together ("ABUS 45/30 x 2" -> "45302") is NOT a real neighbour: the
    search runs on `tl_seam`, where those joins are still marked, so the
    listing still matches (v7.0.2 finding 1). `tk` is the size-glued /
    alias-canonical form of `tok` (usually identical); either spelling
    counts, exactly as before."""
    cands = [c for c in dict.fromkeys((tok, tk)) if c]
    if not cands:
        return False
    if any(c in _LOOSE_TOKENS for c in cands):
        return any(c in tl for c in cands)
    if not any(c in tl for c in cands):
        return False                     # cheap reject on the glued title
    hay = tl if tl_seam is None else tl_seam
    seamed = hay is not tl and len(hay) != len(tl)
    for c in cands:
        head_digit, tail_digit = c[0].isdigit(), c[-1].isdigit()
        head_alpha, tail_alpha = c[0].isalpha(), c[-1].isalpha()
        # OVERLAPPING occurrences, in both paths: a seam-tolerant match eats
        # the seam, so a plain finditer would skip a genuine occurrence that
        # starts inside the previous one ("101" in "abus 10\x01101") — and the
        # phone page's port scans with step 1 (v7.0.2 review rv-3).
        spans = (_seam_finditer(c, hay) if seamed else _plain_finditer(c, hay))
        last_i = last_j = None
        last_ok = False
        for a, b in spans:
            left = hay[a - 1] if a else ""
            right = hay[b] if b < len(hay) else ""
            ok = not ((head_digit and left.isdigit())
                      or (tail_digit and right.isdigit()))
            if ok and ((head_alpha and left.isalpha())
                       or (tail_alpha and right.isalpha())):
                # letters glued on: only a compact spelling of this lock.
                # Every span inside the same word gets ONE verdict — a long
                # unbroken word would otherwise be re-scanned per span.
                if last_i is None or not (last_i <= a and b <= last_j):
                    i, j = a, b
                    while i > 0 and (hay[i - 1].isalnum()
                                     or hay[i - 1] == _SIZE_SEAM):
                        i -= 1
                    while j < len(hay) and (hay[j].isalnum()
                                            or hay[j] == _SIZE_SEAM):
                        j += 1
                    last_i, last_j = i, j
                    last_ok = _compact_spelling(
                        hay[i:j].replace(_SIZE_SEAM, ""), tokens)
                if not last_ok:
                    ok = False
            if ok:
                return True
    return False


def _seam_finditer(c, hay):
    """(start, end) of every occurrence of `c` in a seam-marked title,
    OVERLAPPING (step 1) — see _token_occurs."""
    pat = _seam_pattern(c)
    i = 0
    while i <= len(hay) - len(c):
        m = pat.search(hay, i)
        if m is None:
            return
        yield m.start(), m.end()
        i = m.start() + 1


def _plain_finditer(c, hay):
    """(start, end) of every occurrence of `c` in `hay` — the no-seam fast
    path of _token_occurs (str.find, no regex)."""
    i = hay.find(c)
    while i >= 0:
        yield i, i + len(c)
        i = hay.find(c, i + 1)


def _only_in_part_number(tok, tl, tokens=()):
    """True when every occurrence of `tok` in the title sits at the head of a
    longer part number (FUG500010) rather than standing as a word.

    A tail that begins with ANOTHER token of the same search doesn't count:
    that's just the lock written compactly. "MTL400" really is the
    Mul-T-Lock 400 — tokens 'mtl' + '400' — whereas "MTL104510" is Motul
    motor oil and "FUG500010" is a Land Rover actuator."""
    others = [t for t in tokens if t != tok and t]
    found = False
    for w in _title_words(tl):
        if tok not in w:
            continue
        tail = w[len(tok):]
        if not (w.startswith(tok) and len(tail) >= 3 and tail[:3].isdigit()):
            return False            # an ordinary occurrence — not a part no.
        if any(tail.startswith(o) for o in others):
            return False            # compact spelling of this very lock
        # A SHORT numeric tail is a model number, not a part number:
        # "RUKO600", "ABUS85" are how sellers write the lock. Real part
        # numbers that caused this rule ("FUG500010", "MTL104510") are long.
        if len(tail) <= 4 and tail.isdigit():
            return False
        found = True
    return found


def _query_variants(term, origin="", deep=False):
    """The set of search strings to actually fire for one component: the term
    as written, brand-alias swaps, and (on origin-native sites) a native-
    language 'brand + lock word' form so German/French/etc. sellers' titles
    surface. Deduped (case-insensitively) and capped. The exact term is always
    first so precise matches lead."""
    variants = [term]
    seen = {_fold(term)}
    for v in _alias_variants(term):
        if v not in seen:
            variants.append(v)
            seen.add(v)
    # size-glued form: 'ABUS 83/45' also searches 'abus 8345' (eBay treats the
    # slash form and the glued form as different queries, so both are needed).
    ns = _norm_sizes(_fold(term))
    if ns != _fold(term) and ns not in seen:
        variants.append(ns)
        seen.add(ns)
    native = _NATIVE_LOCK_WORD.get(origin)
    if native:
        brand = term.split()[0] if term.split() else term
        cand = f"{brand} {native}"
        if _fold(cand) not in seen:
            variants.append(cand)
            seen.add(_fold(cand))
    cap = 5 if deep else 4
    return variants[:cap]


# One representative native lock word per origin, for query variants on that
# origin's own marketplaces (sellers there rarely write English "lock").
_NATIVE_LOCK_WORD = {
    "Germany": "schloss", "Austria": "schloss",
    "Switzerland/Germany": "schloss",
    "France": "serrure", "Italy": "serratura", "Spain": "cerradura",
    "Netherlands": "slot", "Poland": "zamek",
    "Sweden": "las", "Denmark/Sweden": "las", "Norway": "las",
    "Finland": "lukko",
}

# Lock-context words across the languages of the marketplaces we probe. A
# listing whose title contains at least one of these is very likely an actual
# lock/key item — used to filter out same-name non-lock junk (e.g. a "Sol"
# lock model vs. "Sol" sunglasses). Folded (accent/case-stripped) for matching.
_LOCK_CONTEXT_WORDS = {
    # English
    "lock", "locks", "padlock", "padlocks", "cylinder", "cylinders", "deadbolt",
    "latch", "key", "keys", "keyed", "keyway", "lockset", "mortise", "mortice",
    "rim lock", "cam lock", "keycard", "locking", "locksmith", "safe",
    # written as one word by plenty of sellers. NOT a blanket "ends in lock"
    # rule — that would swallow block / clock / flock / warlock.
    "camlock", "camlocks", "keylock", "doorlock", "gunlock", "padlocked",
    # French
    "serrure", "serrures", "cadenas", "cle", "cles", "clef", "clefs", "verrou",
    "barillet", "cylindre", "gache", "goupille",
    # German
    "schloss", "schloesser", "vorhangeschloss", "vorhangschloss", "zylinder",
    "schluessel", "schliesszylinder", "riegel", "schliessanlage",
    # Spanish / Portuguese
    "cerradura", "cerraduras", "candado", "candados", "llave", "llaves",
    "bombin", "bombillo", "cilindro", "cadeado", "fechadura", "chave", "canhao",
    "trinco",
    # Italian
    "serratura", "lucchetto", "chiave", "chiavi", "cilindro", "catenaccio",
    # Dutch
    "slot", "sloten", "hangslot", "cilinder", "sleutel", "grendel",
    # Nordic
    "las", "hanglas", "nyckel", "nokkel", "sylinter", "lukko", "avain",
    "sylinteri", "cylinder",
    # Nordic additions: Danish/Norwegian key + padlock forms (as they fold),
    # Finnish padlock, Danish "security lock/cylinder"
    "nogle", "haengelas", "hengelas", "hanglaas", "riippulukko",
    "sikkerhedslas", "sikkerhedscylinder", "hengelaas", "kombinasjonslas",
    # Polish / Czech / Slovak / others
    "zamek", "klodka", "klucz", "wkladka", "wkladki", "bebenkowa", "zamok",
    "kljuc", "brava", "lokot", "kilit", "anahtar", "zamki", "cilindar",
    # Turkish
    "kilidi", "silindir",
    # Hungarian (Jófogás) — short words like "zar" match on word boundaries
    "lakat", "kulcs", "zarbetet", "hevederzar", "zar",
    # Lithuanian / Estonian / Latvian (Skelbiu, Osta, SS.com)
    "spyna", "raktas", "lukk", "tabalukk", "sledzene", "atslega",
    "piekarama atslega", "voti",
    # Romanian (OLX.ro)
    "lacat", "cheie", "broasca",
    # Icelandic (Bland.is)
    "hengilas", "lykill",
    # Serbian / Croatian (KupujemProdajem, Njuškalo)
    "katanac",
    # v7.0.2 (B19): compounds and inflections real listings use that the
    # boundary rules above could not see (each verified against titles for
    # catalog brands — ASSA/Ruko/TrioVing/Nemef/LIPS/FAB/Gerda/Abloy):
    # Swedish / Norwegian / Danish lock compounds (folded spellings)
    "dorrlas", "dorlas", "lashus", "laskista", "laskasse", "lasekasse",
    "tillhallarlas", "kodlas", "cykellas", "cylinderlas", "sylinderlas",
    "lassylinder", "laset", "lasen", "nycklar", "nokler", "nogler",
    # Dutch lock compounds
    "deurslot", "insteekslot", "cilinderslot", "kastslot", "meubelslot",
    "oplegslot", "kistslot", "bijzetslot", "veiligheidsslot", "fietsslot",
    # Czech / Slovak declensions (a bare "vlozka" is also an insole/insert,
    # so only the lock phrases count for it)
    "zamky", "zamku", "zamkem", "zamkov", "klic", "klice", "kluc", "kluce",
    "bezpecnostni vlozka", "cylindricka vlozka", "visaci zamek",
    # Polish / Finnish / Estonian / Hungarian plurals
    "klodki", "lukot", "lukon", "avaimet", "avaimia", "lukud", "votmed",
    "zarak",
}
# a few short ones need word-boundary care to avoid matching inside other words
# Lock words in scripts that _fold() would strip to nothing (Cyrillic, Hebrew,
# Greek, Japanese, Chinese) — matched against the RAW lowercased title instead.
# Helps listings that pair a Latin brand ("Ruko") with a native description,
# and whole-script titles on Yad2 / Buyee / Yahoo JP / Mercari / Taobao /
# Bazaraki / Kufar / Avito.
_LOCK_WORDS_CYRILLIC = (
    "ключалка", "катинар", "цилиндър", "цилиндр", "секрет", "брава",
    "замок", "замка", "патрон", "заключв", "ключ",
    # Serbian
    "катанац", "кључ",
    # Hebrew (Yad2)
    "מנעול", "מנעולים", "צילינדר", "מפתח",
    # Greek (Bazaraki)
    "κλειδαριά", "λουκέτο", "κλειδί", "κύλινδρος",
    # Japanese (Buyee / Yahoo / Mercari)
    "南京錠", "錠前", "鍵", "カギ", "シリンダー",
    # Chinese (Taobao)
    "挂锁", "锁芯", "钥匙", "门锁", "锁具", "锁",
)

# Words that legitimately match INSIDE longer words: compound-building
# languages (German/Dutch/Nordic/Finnish — "Türschloss", "munalukko",
# "nycklar") and Romance plurals/inflections. Everything NOT in this set
# matches on word boundaries only — substring matching is what let "lock"
# match inside "Blocking"/"Messerblock"/"klocki" and "lakat" (HU padlock)
# inside "filmplakat" (film poster).
_LOCK_COMPOUND_STEMS = (
    "schloss", "zylinder", "schluessel", "schlussel", "sleutel", "cilinder",
    "hangslot", "hanglas", "haengelas", "hengelas", "hanglaas", "hengelaas",
    "lukko", "avain", "nyckel", "sylinter", "klodka", "wkladk",
    "lucchett", "serratur", "cerradur", "candado", "cadeado", "fechadur",
    "padlock", "deadbolt", "cylinder", "cylindre", "cilindro",
    # v7.0.2: the Polish kłódk- stem (kłódka, kłódki, kłódkę, kłódką).
    # (Norwegian "sylinder" is deliberately NOT a stem — bremsesylinder is a
    # brake part; the lock compounds are listed as whole words above.)
    "klodk",
)

# 'safe' counts as a lock word ONLY in these real safe/vault phrases — bare
# "safe" is the most common ad-copy adjective there is ("Color-Safe",
# "Aquarium Safe", "100% SAFE" on eclipse glasses). Matched on word
# boundaries, so "Monkey safe" or "pole vault" can't sneak through.
_SAFE_LOCK_PHRASES = (
    "key safe", "gun safe", "wall safe", "fire safe", "fireproof safe",
    "floor safe", "home safe", "money safe", "digital safe", "safe lock",
    "safe box", "safe deposit", "safety deposit", "bank vault", "vault door",
    "vault lock",
)

# Inflection-friendly PREFIX stems: tokens beginning with these count
# (Hungarian/Polish/Romanian/etc. decline heavily — "lakatok", "kulcsokkal",
# "lacate", "verrous", "latches" must still read as lock words).
_LOCK_PREFIX_STEMS = (
    "kulcs", "klucz", "kljuc", "lacat", "chei", "broas", "verrou",
    "latch", "lockset", "keyway", "locksmith", "spyn",
    # v7.0.2: Turkish kilit-/anahtar- inflections (kilitler, anahtarlar…)
    "kilit", "anahtar",
)

# Key ACCESSORIES: a title whose only lock-ish evidence is "key(s)" plus one
# of these sells jewellery/merch for keys, not a lock (Cartier keyrings,
# keychain pendants, Schlüsselanhänger…).
_KEY_ACCESSORY_PHRASES = (
    "keyring", "key ring", "keychain", "key chain", "key fob", "key pouch",
    "key wallet", "key organizer", "key organiser", "schlusseletui",
    "sleuteletui", "porte-cles", "porte cles",
    "portachiavi", "llavero", "chaveiro", "sleutelhanger", "schlusselanhanger",
    "nyckelring", "brelok", "breloczek",
)

# Hardware/merch phrases where "lock/locking/key" is incidental: a title whose
# only evidence is a generic lock/key word AND one of these is junk
# ("Hex Lock Locking Nut", "Guitar Strap Locks", "Self Locking Zip Ties").
_LOCK_JUNK_PHRASES = (
    "locking nut", "lock nut", "locknut", "lock washer", "strap lock",
    "zip tie", "zip ties", "cable tie", "cable ties", "self locking",
    "self-locking", "rfid blocking", "toothpaste", "hair dye",
    "thread locker", "threadlocker", "loctite",
)

# The generic English words the two vetoes above apply to; every OTHER match
# (padlock, cylinder, serrure, Türschloss…) is specific enough to stand alone.
_LOCK_GENERIC_WORDS = {"lock", "locks", "locking", "key", "keys", "keyed"}

# Swedish/Norwegian "lås" folds to "las" — which is also the Spanish article
# ("Dejo LAS medidas") and half of "LAS Vegas". On its own it means nothing,
# so it only counts when the title carries some other Nordic marker.
# NB: no "for", "med", "av", "st" or "vintage" here — each is an ordinary
# English word, and together they made "LAS VEGAS neon sign for man cave" and
# "Las Palmas travel poster, av 1970" read as Swedish "lås" listings.
_NORDIC_MARKERS = frozenset((
    "och", "utan", "till", "nyckel", "nycklar",
    "nokkel", "nokler", "gammalt", "gammal", "gamla", "gammel", "aldre",
    "saljes", "salges", "begagnad", "brukt", "brugt", "massing", "gjutjarn",
    "stort", "litet", "antikt", "skick", "lasbart", "hanglas", "cylinderlas",
))


# Titles that belong to a DIFFERENT product world. These are checked before
# any lock word is looked for, because the problem they solve is listings that
# genuinely contain a lock word while being nothing to do with locks:
# firearms rail accessories ("M-LOK", "3-Slot Picatinny Rail"), car parts
# (German "…zylinder" compounds are brake/clutch cylinders; "keyless remote",
# "central locking"), DVD cases with an "M-LOCK hub", locking NUTS, and prints
# of a Königs-SCHLOSS (German "Schloss" is both a lock and a castle).
# Matched on word boundaries so "cogwheel cylinder" — a real Mul-T-Lock — is
# not mistaken for an automotive "wheel cylinder".
_WRONG_CATEGORY_TERMS = (
    # firearms / airsoft rail accessories
    "picatinny", "m lok", "mlok", "keymod", "key mod", "handguard",
    "hand guard", "rail section", "rail cover",
    "slot rail", "barrel nut", "qd swivel", "airsoft",
    "optic mount", "t nut",
    # vehicle parts, keys and remotes
    "dichtungssatz", "land rover", "lock actuator", "door lock actuator",
    "tailgate", "liftgate", "funkschlussel", "funk schlussel",
    "ignition barrel", "keyless remote",
    "remote fob", "fob entry", "key remote",
    "centralna brava",
    "wheel cylinder", "slave cylinder", "brake cylinder",
    "hovedcylinder", "pneumatik cylinder", "pneumatic cylinder",
    "hydraulic cylinder",     # media, cards, packaging
    "dvd case", "cd case", "blu ray", "trading card", "weiss schwarz",
    "booster box", "booster pack", "treble clef",
    "45 rpm", "33 rpm", "vinyl record", "vinyl lp", "hinged mint",
    "key value", "scv",
    "postkarte",
    # fasteners
    "flange nut", "stover nut", "nyloc",
    # prints and pictures of castles (Schloss = lock AND castle)
    "kupferstich", "stadtansicht", "radierung", "lithographie",
    "ansichtskarte",
    "schlossbrucke", "schlosskirche", "schlossgarten", "schlosspark",
    "schlossplatz", "schlosshotel", "schlossruine",
    # door-closer / appliance hardware
    "turschliesser", "food processor",
    "kitchenaid",
    # Unmistakably-not-a-lock product nouns. A catalogue name like "Sol 2500"
    # or "Viro Panther" collides with ordinary consumer goods, and those
    # titles carry no lock word to reject them by — so name the goods.
    # Everything here is a word a genuine lock listing essentially never uses.
    "necklace", "pendant", "jewelry", "jewellery", "earrings", "bracelet",
    "charm bracelet", "keepsake",
    "sunglasses", "sunglass", "eyeglasses", "spectacles",
    "perfume", "cologne", "eau de toilette", "mascara", "lipstick",
    "shampoo", "conditioner",
    "jersey", "sneakers", "trainers", "hoodie", "t shirt", "tee shirt",
    "leggings", "swimsuit", "handbag", "wallet purse",
    "poster print", "wall art", "canvas print",
    "headphones", "earbuds", "smartphone", "tablet pc", "laptop",
    "power inverter", "inverter", "power bank",
    "guitar", "ukulele", "drone", "jigsaw puzzle", "lego", "plush toy",
    "action figure", "bike helmet", "bicycle helmet", "cycling helmet",
)

# Compound words that can only be one thing, so they're matched as substrings
# (German glues them together: RADbremsZYLINDER, ZylinderKOPFhaube). They are
# long and unambiguous enough that a substring match is safe.
_WRONG_CATEGORY_STEMS = (
    "bremszylinder", "geberzylinder", "nehmerzylinder", "zylinderkopf",
    "radzylinder", "hauptzylinder", "kupplungszylinder", "arbeitszylinder",
)


def _wrong_product_category(title):
    """True when a title is plainly a different kind of product. Checked
    first, so a lock word appearing inside it can't rescue it. Phrases match
    on word boundaries (so a Mul-T-Lock "cogwheel cylinder" isn't read as an
    automotive "wheel cylinder") with an optional plural s ("DVD cases",
    "flange nuts"); the compound stems match anywhere."""
    folded = _fold(title)
    for st in _WRONG_CATEGORY_STEMS:
        if st in folded:
            return True
    tl = " " + re.sub(r"[^a-z0-9]+", " ", folded) + " "
    for t in _WRONG_CATEGORY_TERMS:
        if f" {t} " in tl or f" {t}s " in tl:
            return True
    return False


def _has_lock_context(title):
    """True if the title looks like an actual lock/key listing (contains a
    lock-context word in any supported language). Precision rules:
    - compound stems match inside words (Germanic/Nordic/Finnish compounds);
    - every other word must stand alone on word boundaries;
    - bare 'safe' never counts — only real safe/vault phrases do;
    - a title whose ONLY evidence is generic 'lock/key' words is rejected
      when it also carries key-accessory (keyring/keychain) or hardware-junk
      (locking nut / zip tie / strap lock) vocabulary;
    - Hungarian 'lakat' (padlock) matches standalone or as a compound suffix
      ('fuggolakat') but never inside '…plakat' (poster)."""
    raw = str(title or "").lower()
    # Non-Latin lock words first: _fold() strips these scripts entirely, so
    # the category veto below can only see a title's Latin fragment — and a
    # Russian or Japanese listing that plainly says "padlock" must not be
    # thrown away because an English word elsewhere in it looks industrial.
    for w in _LOCK_WORDS_CYRILLIC:
        if w in raw:
            return True
    if _wrong_product_category(title):
        return False                    # a different product entirely
    tl = _fold(title)
    if not tl:
        return False
    # Neutralize key-ACCESSORY vocabulary FIRST (keyring / Schlüsselanhänger /
    # porte-clés…): matching then runs on what remains, so an accessory-only
    # title has no lock evidence left in ANY language, while a real "padlock
    # with keyring" still passes via its own words.
    tl = tl.replace("-", " ")
    had_accessory = False
    for p in _KEY_ACCESSORY_PHRASES:
        pp = p.replace("-", " ")
        if pp in tl:
            tl = tl.replace(pp, " ")
            had_accessory = True
    tls = " " + re.sub(r"[^a-z0-9]+", " ", tl) + " "
    if any(" " + p + " " in tls for p in _SAFE_LOCK_PHRASES):
        return True
    words = set(re.split(r"[^a-z0-9]+", tl))
    generic_hit = False
    for w in _LOCK_CONTEXT_WORDS:
        if w == "safe":
            continue                    # phrases-only (checked above)
        if " " in w or "-" in w:
            if w.replace("-", " ") in tl:
                return True
        elif w == "lakat":
            if any((t.startswith("lakat")
                    or (t.endswith("lakat") and not t.endswith("plakat")))
                   for t in words):
                return True
        elif w == "las":
            # Swedish "lås" only — needs a second Nordic word to be believed
            if w in words and (words & _NORDIC_MARKERS):
                return True
        elif w in _LOCK_GENERIC_WORDS:
            if w in words:
                generic_hit = True      # decided after the loop (junk veto)
        elif w in _LOCK_COMPOUND_STEMS:
            if w in tl:
                return True
        elif w in words:                # word boundary for everything else
            return True
    for stem in _LOCK_COMPOUND_STEMS:   # stems not in the word list proper
        if stem in tl:
            return True
    for tok in words:                   # declined forms: lakatok, kulcsokkal,
        for p in _LOCK_PREFIX_STEMS:    # lacate, verrous, latches…
            if tok.startswith(p):
                return True
    if generic_hit:
        # A title that carried key-ACCESSORY vocabulary and whose only
        # remaining evidence is a generic "key"/"keys" is an accessory: "key
        # pouch for car keys" left "for car keys" behind and passed.
        if had_accessory:
            return False
        return not any(p in tl for p in _LOCK_JUNK_PHRASES)
    return False

# Whether the lock-context filter is active. On by default; the UI can toggle
# it (a checkbox) so the user can loosen filtering if a terse-titled real
# listing gets dropped.
_LOCK_CONTEXT_FILTER = True

# ---------------------------------------------------------------------------
# "Blank key" junk: listings selling a KEY BLANK / uncut key / key-cutting
# service FOR a lock. They match the lock's name and contain a key word, so
# they slip past the lock-context filter — but the PRODUCT is a key, not the
# lock. We match only UNAMBIGUOUS multilingual key-blank vocabulary — phrasing
# a listing for the actual lock essentially never uses — so hiding these does
# not drop real locks (a lock sold "with a key" / "2 keys included" contains
# none of these phrases). Folded (ASCII) terms are tested against _fold(title);
# the raw list covers scripts _fold() would strip (Cyrillic / CJK).
_KEYBLANK_TERMS = (
    # English
    "blank key", "key blank", "keyblank", "blank keys", "key blanks",
    "uncut key", "uncut keys", "uncut blank", "cut to code", "cut to card",
    "key cutting", "keys cut", "cut your own key", "key cut to code",
    # German — Schlüsselrohling / Rohling
    "schlusselrohling", "schluesselrohling", "schlusselrohlinge", "rohling",
    # French — clé/clef vierge, ébauche de clé
    "cle vierge", "clef vierge", "cles vierges", "clefs vierges",
    "ebauche de cle", "ebauche de clef", "ebauche",
    # Spanish — llave virgen / en bruto / sin cortar
    "llave virgen", "llaves virgenes", "llave en bruto", "llave sin cortar",
    "llave bruta",
    # Portuguese — chave virgem / bruta
    "chave virgem", "chave bruta",
    # Italian — chiave grezza / vergine
    "chiave grezza", "chiavi grezze", "chiave vergine",
    # Dutch — blanco/blank sleutel, ongesneden
    "blanco sleutel", "sleutel blanco", "sleutel blank", "sleutelblank",
    "ongesneden sleutel",
    # Nordic — nyckelämne / nøkkelemne / nøgleemne
    "nyckelamne", "nyckelamnen", "nokkelemne", "nogleemne",
    # Finnish — avainaihio
    "avainaihio",
    # Polish — klucz surowy / półsurówka
    "klucz surowy", "polsurowka", "surowka klucza",
    # Czech / Slovak — polotovar klíče
    "polotovar klice", "klic polotovar", "polotovar kluca",
    # Turkish — anahtar taslağı
    "anahtar taslagi",
)
_KEYBLANK_RAW = (
    # Russian / Ukrainian / Bulgarian — заготовка (ключа), болванка
    "заготовка ключа", "ключ заготовка", "заготовка", "болванка",
    "заготівка ключа",
    # Japanese — ブランクキー / キーブランク / 鍵ブランク
    "ブランクキー", "キーブランク", "鍵ブランク",
    # Chinese — 钥匙胚 / 毛坯钥匙 / 钥匙坯 / 鑰匙胚
    "钥匙胚", "毛坯钥匙", "钥匙坯", "鑰匙胚",
)

# Inclusion markers: when a key term is preceded/attached by one of these, the
# key is an ACCESSORY of a lock that's also in the title ("padlock WITH 2 keys",
# "lock, keys included", "mit Schlüssel", "avec clé", "con llave", "med nøgle"),
# so the listing IS the lock — keep it. A KEY-PRODUCT title instead reads
# "blank key FOR <lock>" and carries no such marker.
_KEY_INCL_PADDED = (" with ", " w/ ", " avec ", " mit ", " con ", " met ",
                    " med ", " comes with ", " incl ", " inkl ")
_KEY_INCL_SUB = ("included", "includes", "including", "inclusive", "inklusive",
                 "inklusiv", "inclus", "incluye", "incluida", "incluido",
                 "compreso", "compresa", "complete with", "e chiave",
                 "und schlussel", "en sleutel", "og nogle", "och nyckel")
_KEY_INCL_RAW = ("付き", "付属", "込み", "с ключом", "с ключами", "в комплекте")

# ---------------------------------------------------------------------------
# "Parts only" junk: loose pins, wafers, springs and pinning kits. They carry
# the lock's exact name (a bag of Medeco Biaxial bottom pins really is for a
# Medeco Biaxial) and read as a lock listing in every other way, but the
# PRODUCT is a handful of components, not a lock.
#
# The vocabulary below is deliberately narrow: every entry names a specific
# component or kit. Pin COUNTS — the way locks are normally described — are
# untouched, so "6-Pin Cal Royal cylinder", "Biaxial (≥ 5 pins)" and
# "6 pin with 4 key pins" all still read as locks. Generic words like "pin",
# "pins", "wafer" and "spring" are never matched on their own.
_PARTS_ONLY_TERMS = (
    # loose pins, by the names only a parts listing uses
    "bottom pin", "bottom pins", "top pin", "top pins",
    "master pin", "master pins", "driver pin", "driver pins",
    "spool pin", "spool pins", "serrated pin", "serrated pins",
    "mushroom pin", "mushroom pins", "master wafer", "master wafers",
    # springs
    "top spring", "top springs", "driver spring", "driver springs",
    # kits and bench kit
    "pinning kit", "pin kit", "rekey kit", "rekeying kit",
    "repin kit", "repinning kit", "pinning tray", "pin tray",
    "pinning mat", "plug follower", "pinning block",
    # German / Dutch parts vocabulary
    "kernstifte", "gehausestifte", "steuerstifte", "stiftpaket",
    "kernstift", "gehausestift",
)

# …unless the listing is plainly a LOCK that happens to mention parts
# ("cylinder with spare bottom pins", "deadbolt + pinning kit"). Same idea as
# the key-blank filter's "keys included" escape hatch.
_PARTS_WITH_LOCK = (
    "cylinder", "deadbolt", "padlock", "mortise", "rim cyl", "knob",
    "lever set", "door lock", "cam lock", "camlock", "lockset",
)


def _is_parts_only(title):
    """True when the listing is selling lock COMPONENTS rather than a lock.

    Kept deliberately conservative: it needs one of the specific component
    phrases above, and it stands down when the title also names an actual
    lock body — so a cylinder sold with a bag of spare pins survives, while
    '10 Medeco Security Locks TP-F53-5Q … Broached Bottom Pins' does not."""
    folded = _fold(title)
    if not folded:
        return False
    norm = " " + re.sub(r"[^a-z0-9]+", " ", folded).strip() + " "
    if not any(f" {t} " in norm for t in _PARTS_ONLY_TERMS):
        return False
    # names an actual lock body too -> it's a lock, keep it
    return not any(f" {w} " in norm or w in folded
                   for w in _PARTS_WITH_LOCK)


def _is_key_blank(title):
    """True if the title is selling a KEY BLANK / uncut key / key-cutting
    service (it matches the lock's name but is NOT the lock). Uses unambiguous
    multilingual key-blank vocabulary, and KEEPS a listing when the key is
    presented as an included accessory of a lock ('padlock with 2 uncut keys',
    'keys included') — so real locks that ship with blank keys aren't dropped."""
    raw = str(title or "").lower()
    has_term = any(t in raw for t in _KEYBLANK_RAW)
    folded = _fold(title)
    if not has_term and folded:
        has_term = any(t in folded for t in _KEYBLANK_TERMS)
    if not has_term:
        return False
    # The key is an included accessory of a lock -> real lock, keep it.
    norm = " " + re.sub(r"[^a-z0-9/]+", " ", folded).strip() + " "
    if any(m in norm for m in _KEY_INCL_PADDED):
        return False
    if any(m in norm for m in _KEY_INCL_SUB):
        return False
    if any(m in raw for m in _KEY_INCL_RAW):
        return False
    return True


# ---------------------------------------------------------------------------
# Foreign-title glossary: annotate common non-English lock/condition words with
# a short English gloss FOR DISPLAY ONLY. It never changes the stored title or
# any filter — the filters read the raw title before this runs. English titles
# get nothing (the glossary holds only non-English terms). Single-word keys are
# matched whole-word (so "ny"=new can't fire inside "funny"); multi-word keys
# are matched as substrings of the folded title; the raw map covers Cyrillic
# that _fold() would strip.
_TITLE_GLOSSARY = {
    # lock/key nouns & key phrases (put phrases first so they win)
    "mit schlussel": "with key", "ohne schlussel": "no key",
    "avec cle": "with key", "sans cle": "no key",
    "con llave": "with key", "sin llave": "no key",
    "con chiave": "with key", "senza chiave": "no key",
    "met sleutel": "with key", "zonder sleutel": "no key",
    "med nyckel": "with key", "med nokkel": "with key", "med nogle": "with key",
    "z kluczem": "with key", "bez klucza": "no key",
    "vorhangeschloss": "padlock", "vorhangschloss": "padlock",
    "hangeschloss": "padlock", "hangschloss": "padlock",
    "schloss": "lock", "schlussel": "key", "schlussels": "keys",
    "zylinder": "cylinder", "schliesszylinder": "cylinder",
    # German compound cylinder vocabulary (very common on eBay.de listings)
    "profilzylinder": "profile cylinder", "doppelzylinder": "double cylinder",
    "kurzzylinder": "short cylinder", "halbzylinder": "half cylinder",
    "turzylinder": "door cylinder", "knaufzylinder": "knob cylinder",
    "turschloss": "door lock", "sicherheitsschloss": "security lock",
    "schliessanlage": "locking system", "mehrschlussel": "extra keys",
    "zusatzschlussel": "extra keys", "stiftig": "pins", "messing": "brass",
    "gleichschliessend": "keyed alike", "verschieden": "various",
    "konvolut": "lot", "sammlung": "collection", "ovp": "orig. packaging",
    "cadenas": "padlock", "serrure": "lock", "cle": "key", "clef": "key",
    "cles": "keys", "clefs": "keys", "cylindre": "cylinder",
    "verrou": "bolt lock", "laiton": "brass",
    "candado": "padlock", "cerradura": "lock", "llave": "key", "llaves": "keys",
    "bombin": "cylinder", "cilindro": "cylinder", "cerrojo": "bolt lock",
    "laton": "brass", "coleccion": "collection",
    "lucchetto": "padlock", "serratura": "lock", "chiave": "key",
    "chiavi": "keys", "ottone": "brass", "lotto": "lot",
    "collezione": "collection",
    # Portuguese (Mercado Libre Brazil)
    "cadeado": "padlock", "fechadura": "lock", "chave": "key",
    "chaves": "keys", "latao": "brass",
    "hangslot": "padlock", "slot": "lock", "sleutel": "key",
    "sleutels": "keys", "cilinder": "cylinder", "cilinderslot": "cylinder lock",
    "deurslot": "door lock", "verzameling": "collection",
    "hanglas": "padlock", "hengelas": "padlock", "hangelas": "padlock",
    "riippulukko": "padlock", "lukko": "lock", "nyckel": "key",
    "nycklar": "keys", "nokkel": "key", "nogle": "key",
    "avain": "key", "avaimet": "keys", "klodka": "padlock", "zamek": "lock",
    "klucz": "key", "klucze": "keys", "wkladka": "cylinder",
    "mosiadz": "brass", "kolekcja": "collection",
    # condition
    "gebraucht": "used", "neuwertig": "like new", "neu": "new",
    "gebrauchsspuren": "wear", "selten": "rare", "defekt": "faulty",
    "occasion": "used", "neuf": "new", "ancien": "old", "ancienne": "old",
    "casse": "broken",
    "usado": "used", "nuevo": "new", "antiguo": "old", "antigua": "old",
    "raro": "rare", "novo": "new", "antigo": "old",
    "usato": "used", "nuovo": "new", "funzionante": "working",
    "antico": "old", "antica": "old",
    "gebruikt": "used", "nieuw": "new", "zeldzaam": "rare", "oud": "old",
    "begagnad": "used", "brukt": "used", "brugt": "used", "sallsynt": "rare",
    "gammal": "old", "gammel": "old",
    "kaytetty": "used", "uusi": "new", "vanha": "old",
    "uzywany": "used", "nowy": "new", "rzadki": "rare", "stary": "old",
    "zabytkowy": "antique",
}
_TITLE_GLOSSARY_RAW = {
    # Cyrillic (substring match, so stems cover the case endings)
    "навесной замок": "padlock", "входная дверь": "front door",
    "б/у": "used", "бу": "used",
    "новый": "new", "редкий": "rare", "рабочий": "working",
    "старинный": "antique", "замок": "lock", "ключи": "keys", "ключ": "key",
    "цилиндр": "cylinder", "латунь": "brass",
    "врезной": "mortise", "сувальдн": "lever lock", "защёлк": "latch",
    "защелк": "latch", "дверн": "door", "дверь": "door",
    "гаражн": "garage", "универсал": "universal",
    # Japanese (Yahoo Auctions / Mercari / Buyee)
    "南京錠": "padlock", "錠前": "lock", "鍵": "key", "中古": "used",
    "新品": "new", "未使用": "unused", "真鍮": "brass",
    # Chinese (Taobao) — longer phrases first so "挂锁" wins before "锁"
    "挂锁": "padlock", "钥匙": "key", "全新": "new", "二手": "used",
    "黄铜": "brass", "锁": "lock",
}

def _glossed_title(title):
    """Title with a compact English gloss of foreign lock/condition terms
    appended, for DISPLAY ONLY (does not change the stored title or filters).
    e.g. 'Vorhängeschloss gebraucht mit Schlüssel' ->
    '… · [with key, padlock, used]'. Returns the title unchanged if nothing
    foreign is recognized."""
    t = str(title or "")
    if not t.strip():
        return t
    raw = t.lower()
    folded = _fold(t)
    words = set(re.split(r"[^a-z0-9]+", folded))
    glosses, seen = [], set()

    def add(g):
        if g not in seen:
            seen.add(g)
            glosses.append(g)

    for key, g in _TITLE_GLOSSARY_RAW.items():
        if key in raw:
            add(g)
    for key, g in _TITLE_GLOSSARY.items():
        if len(glosses) >= 5:
            break
        if " " in key:
            if key in folded:
                add(g)
        elif key in words:
            add(g)
    # "key" is redundant once "with key" / "no key" is shown.
    if ("with key" in seen or "no key" in seen) and "key" in glosses:
        glosses.remove("key")
    # likewise "lock" is redundant next to "padlock", and "key" next to "keys"
    # (e.g. Chinese "挂锁" also contains "锁"; Cyrillic "ключи" contains "ключ")
    if "padlock" in seen and "lock" in glosses:
        glosses.remove("lock")
    if "keys" in seen and "key" in glosses:
        glosses.remove("key")
    if "front door" in seen and "door" in glosses:
        glosses.remove("door")
    if not glosses:
        return t
    return t + "   ·  [" + ", ".join(glosses[:5]) + "]"


# ---------------------------------------------------------------- free title translation
# Full-title translation via the free Google Translate web endpoint (the same
# one the translate.google.com page uses). No API key, no cost. Best-effort in
# the same spirit as the marketplace probes: when the endpoint is unreachable
# or blocked it returns nothing and the display quietly falls back to the
# built-in glossary. Display-only — stored titles, filters and exports always
# use the original text.
_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"

# Foreign listing titles are translated INTO the user's country's primary
# language (Google 'tl' code), not always English — so a French collector
# reads French, a German reads German. Default 'en' until a country is set.
# Keys match _COUNTRY_META's country names.
_COUNTRY_LANG = {
    "United States": "en", "United Kingdom": "en", "Ireland": "en",
    "Canada": "en", "Australia": "en", "New Zealand": "en", "Malta": "en",
    "Germany": "de", "Austria": "de", "Switzerland": "de",
    "France": "fr", "Netherlands": "nl", "Belgium": "nl",
    "Sweden": "sv", "Denmark": "da", "Norway": "no", "Finland": "fi",
    "Iceland": "is", "Italy": "it", "Spain": "es", "Portugal": "pt",
    "Poland": "pl", "Czechia": "cs", "Slovakia": "sk", "Hungary": "hu",
    "Romania": "ro", "Croatia": "hr", "Serbia": "sr", "Greece": "el",
    "Cyprus": "el", "Estonia": "et", "Latvia": "lv", "Lithuania": "lt",
    "Türkiye": "tr", "Israel": "iw", "Japan": "ja",
}
_TRANSLATE_TARGET = {"lang": "en"}

def _set_translate_target(country_name):
    """Point title translation at a country's primary language ('' / unknown
    -> English). When the target language actually CHANGES, drop the session
    translation caches so already-seen titles re-translate into the NEW
    language instead of showing the previous one (the cache is keyed by title
    only, so it would otherwise serve stale-language text after a country
    switch)."""
    lang = _COUNTRY_LANG.get((country_name or "").strip(), "en")
    if lang != _TRANSLATE_TARGET.get("lang"):
        _TRANSLATE_CACHE.clear()
        _TRANSLATE_FAILED.clear()
    _TRANSLATE_TARGET["lang"] = lang
_TRANSLATE_CACHE = {}      # original title -> translation, in the current
                           # target language (per session; dropped when the
                           # target language changes — see _set_translate_target)
_TRANSLATE_FAILED = set()  # titles a fetch failed for — skipped on later table
                           # refreshes (prevents a retry loop hammering the
                           # endpoint); cleared when the target language changes

def _needs_translation(title):
    """True for titles worth machine-translating: any non-ASCII letters
    (Cyrillic, CJK, accented Latin), or a title the glossary recognizes as
    foreign. Plain-English titles return False."""
    t = str(title or "")
    if not t.strip():
        return False
    if any(ord(c) > 127 and c.isalpha() for c in t):
        return True
    return _glossed_title(t) != t

def _extract_gtx(data):
    """Pull the translated text out of a gtx response payload."""
    segs = data[0] if isinstance(data, list) and data else []
    out = "".join(s[0] for s in segs
                  if isinstance(s, list) and s and isinstance(s[0], str))
    return out or None

def _translate_batch_request(text):
    """One request to the gtx endpoint; returns the translated text (segments
    joined) or None on any failure. Never raises. Tries a plain request
    first, then falls back to the hardened scraping transport (browser TLS
    fingerprint) — the endpoint sometimes 429s/blocks plain clients while
    still serving browser-shaped ones."""
    params = {"client": "gtx", "sl": "auto",
              "tl": _TRANSLATE_TARGET.get("lang", "en"), "dt": "t", "q": text}
    try:
        r = requests.get(_TRANSLATE_URL, params=params,
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code == 200:
            out = _extract_gtx(r.json())
            if out:
                return out
    except Exception:
        pass
    try:                        # fallback: browser-fingerprint transport
        url = _TRANSLATE_URL + "?" + urllib.parse.urlencode(params)
        st, txt = _scrape_get(url, lambda s: None, label="translate",
                              timeout=15, attempts=1)
        if st == 200 and txt:
            return _extract_gtx(json.loads(txt))
    except Exception:
        pass
    return None

def translate_titles_free(titles):
    """Translate a list of titles into the current target language (see
    _TRANSLATE_TARGET; English unless the user's country sets otherwise).
    Batches ~15 titles per request
    joined by newlines (titles are whitespace-collapsed first, so an embedded
    newline inside a stored title can never shift the alignment); if a batch
    comes back misaligned anyway (translator segment drift), falls back to one
    request per title for that batch. A request FAILURE is treated as the
    endpoint being down — no per-title retry storm, and two failed batches in
    a row abort the whole run. Returns {original: translation} for everything
    that succeeded — callers treat a missing key as 'show the original'."""
    out = {}
    todo = [t for t in titles if t and t.strip()]
    down = 0
    for i in range(0, len(todo), 15):
        if i:
            time.sleep(1.0)     # pace the free endpoint between batches
        batch = todo[i:i + 15]
        cleaned = [re.sub(r"\s+", " ", _strip_css_junk(t)).strip() or t.strip()
                   for t in batch]
        joined = _translate_batch_request("\n".join(cleaned))
        if joined is None:              # endpoint down / blocked — no retries
            down += 1
            if down >= 2:
                break
            continue
        down = 0
        lines = joined.split("\n")
        if len(lines) == len(batch):
            for orig, tr in zip(batch, lines):
                tr = tr.strip()
                if tr:
                    out[orig] = tr
            continue
        for orig, cl in zip(batch, cleaned):   # drift -> per-title fallback
            tr = _translate_batch_request(cl)
            if tr and tr.strip():
                out[orig] = tr.strip()
    return out


def _median(vals):
    """Median of a non-empty list of numbers."""
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return None
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0


def _parse_price_bound(s):
    """Parse a user-typed price bound to a float, or None if blank/invalid.
    Tolerant of a leading currency symbol, thousands commas, and spaces
    ('$50', '1,234', '20.5')."""
    s = str(s or "").strip()
    if not s:
        return None
    s = re.sub(r"[^\d.]", "", s.replace(",", ""))
    if not s or s.count(".") > 1:
        return None
    try:
        return float(s)
    except ValueError:
        return None


# Deal score: a listing is a "good price" when its USD-estimated price is at or
# below _DEAL_FACTOR × the median USD price seen for that lock across
# listing_history — but only once there are at least _DEAL_MIN_POINTS prices to
# form a meaningful median (else there's no basis and nothing is flagged).
_DEAL_FACTOR = 0.80
_DEAL_MIN_POINTS = 4


def _search_has_lock_word(lock_name):
    """If the user's own search term already includes a lock word (e.g. they
    typed 'Abloy padlock'), the token match already constrains to locks, so we
    skip the extra context filter to avoid over-dropping."""
    return _has_lock_context(lock_name)

def _strip_css_junk(title):
    """Remove leaked stylesheet fragments from a scraped title. Some sites
    (Jófogás notably) inline emotion-style CSS next to the listing text, so
    the captured anchor text arrives as '.css-1dr3k5d{display:-webkit-box;…}
    Real title'. Strips every `.css-xxx{...}` blob plus any stray leading
    `{...}` block, then collapses whitespace."""
    t = str(title or "")
    if ".css-" in t:
        t = re.sub(r"\.css-[A-Za-z0-9_-]+\s*\{[^}]*\}?", " ", t)
        t = re.sub(r"\{[^}]*(?:\}|$)", " ", t)
        # brace-less remnants (a capture truncated before its "{") and any
        # stray braces from nested @media blocks
        t = re.sub(r"\.css-[A-Za-z0-9_-]+", " ", t)
        t = re.sub(r"[{}]", " ", t)
        t = re.sub(r"\s+", " ", t)
    return t.strip()

def _unescape_entities(t):
    """HTML entities -> the characters they stand for (v7.0.2, C13).

    The anchor-text parsers strip tags but not entities, so "Lås &amp;
    nycklar" reached the results table, the export and the scrub gallery
    with the entity still in it — and the gallery/phone re-escape for HTML,
    so the user saw "&amp;" literally. Matching benefits too ("&#039;" and
    "&quot;" become real punctuation). Every HTML sink escapes on the way
    out, so decoding here cannot inject markup."""
    t = str(t or "")
    if "&" not in t:
        return t
    import html as _htmlmod
    return _htmlmod.unescape(t)


def _sanitize_title(title):
    """Guard against an embedded JSON/ad payload leaking into a listing title
    (some marketplaces stash a data blob where the visible title should be,
    e.g. {"creditText":"Kleinanzeigen","title":"..."}). If the 'title' is
    actually JSON, pull its human 'title' field; if there isn't one, drop it so
    a garbage row never reaches the results table. Also strips leaked CSS
    fragments (see _strip_css_junk) — a title that is ONLY css comes back
    empty, so the probe drops the row."""
    t = (title or "").strip()
    # Only treat this as an embedded payload if it really looks like one: a
    # braces/brackets wrapper, or a quoted KEY immediately followed by a
    # colon. The old test fired on any quote-colon-quote sequence, so an
    # ordinary title like 'Vintage "Yale" : "Rare" brass padlock' was
    # silently discarded.
    looks_json = (t.startswith("{") or t.startswith("[")
                  or re.search(r'"[A-Za-z_][A-Za-z0-9_]*":["\[{]', t))
    if looks_json and ".css-" not in t:
        jt = re.search(r'"title"\s*:\s*"([^"]{2,})"', t)
        return _unescape_entities(jt.group(1).strip()) if jt else ""
    # Marktplaats favourite-button text leaks into anchor titles (seen in
    # Ferf's real gallery, v6.9.1): strip the UI prefix, keep the listing.
    t = re.sub(r"^Bewaren in Mijn Favorieten\s*", "", t, flags=re.I)
    return _strip_css_junk(_unescape_entities(t))


# Per-sweep probe statistics (parsed/matched/HTTP per site), so a search's
# saved log can answer "why did site X show nothing" after the fact: a
# bot-walled site (HTTP 403) reads differently from a parser that found rows
# the token filter then rejected (N parsed / 0 matched) or a site with simply
# nothing to offer. Reset at the start of each sweep; guarded by a lock since
# the ~48 probes run concurrently. One search at a time (one-writer rule), so
# a single module-level dict is safe.
_PROBE_STATS_LOCK = threading.Lock()
_PROBE_STATS = {}

def _probe_stats_reset():
    with _PROBE_STATS_LOCK:
        _PROBE_STATS.clear()

def _probe_stats_note(site, http=None, parsed=0, matched=0, error="",
                      add=False):
    """Record one probe outcome. add=True SUMS parsed/matched into the
    site's existing entry (multi-page probes like Leboncoin call once per
    page); a 200 from any page keeps the site marked reachable."""
    with _PROBE_STATS_LOCK:
        if add and site in _PROBE_STATS:
            prev = _PROBE_STATS[site]
            _PROBE_STATS[site] = {
                "http": 200 if (prev.get("http") == 200 or http == 200)
                        else (http if http is not None else prev.get("http")),
                "parsed": int(prev.get("parsed") or 0) + int(parsed),
                "matched": int(prev.get("matched") or 0) + int(matched),
                "error": prev.get("error") or error,
            }
        else:
            _PROBE_STATS[site] = {"http": http, "parsed": int(parsed),
                                  "matched": int(matched), "error": error}

def _probe_summary_lines(order, results_by_name):
    """Compact per-sweep log lines. Line 1: sites that produced candidates.
    Line 2 (only when there is something to say): the NOTABLE zeros —
    HTTP failures / errors, and sites whose parser found rows that the token
    filter then rejected — plus a count of the boring nothing-parsed rest."""
    with _PROBE_STATS_LOCK:
        stats = dict(_PROBE_STATS)
    hits, filtered, httpbad, boring = [], [], [], 0
    for name in order:
        n = len(results_by_name.get(name) or [])
        st = stats.get(name)
        if n:
            hits.append(f"{name}={n}")
            continue
        if st is None:                     # probe with its own plumbing (OLX)
            boring += 1
            continue
        if st.get("error"):
            httpbad.append(f"{name}({st['error']})")
        elif st.get("http") not in (200, None):
            httpbad.append(f"{name}(HTTP {st['http']})")
        elif st.get("parsed"):
            filtered.append(f"{name}({st['parsed']} parsed/0 matched)")
        else:
            boring += 1
    lines = [f"Probe summary: {len(hits)} of {len(order)} sites returned "
             f"candidates" + (" — " + ", ".join(hits) if hits else "")]
    bits = []
    if httpbad:
        bits.append("blocked/error: " + ", ".join(httpbad))
    if filtered:
        bits.append("parsed but all filtered: " + ", ".join(filtered))
    if boring:
        bits.append(f"nothing parsed: {boring} site(s)")
    if bits:
        lines.append("Probe zeros — " + "; ".join(bits))
    return lines


def _generic_probe(site_name, url, parse_fn, lock_name, status_cb, note,
                   fetch=None, stats_add=False):
    """Fetch one search URL, run its parser, token-filter, shape into listing
    dicts. Best-effort; returns [] on any failure.

    Matching (Ferf 6.1.x): every token must appear in the TITLE — or, when
    the parser captured a DESCRIPTION (row[4]), in title+description
    combined. Description-matched rows get a "matched in description" note,
    so looser matches stay visible (real case: Leboncoin "Serrure FICHET
    Canon + Clefs" / "787 mono", where the model number lives only in the
    description and title-only matching missed both)."""
    tokens = _lock_tokens(lock_name)
    out, seen = [], set()
    try:
        status_cb(f"Probing {site_name} directly…")
        if fetch is not None:
            # site-specific transport (e.g. Leboncoin's warmed persistent
            # session) — falls back to the standard hardened GET on failure
            st, text = fetch(url, status_cb)
            if st != 200:
                st, text = _scrape_get(url, status_cb, label=site_name,
                                       headers=_MP_UA)
        else:
            st, text = _scrape_get(url, status_cb, label=site_name,
                                   headers=_MP_UA)
        if st != 200:
            status_cb(f"  {site_name}: HTTP {st or 'no response'} "
                      "on search page")
            _probe_stats_note(site_name, http=st, add=stats_add)
            return []
        items = parse_fn(text) or []
        matched = 0
        for row in items:
            title, price, link = row[0], row[1], row[2]
            img = row[3] if len(row) > 3 else ""
            desc = str(row[4]) if len(row) > 4 and row[4] else ""
            posted = row[5] if len(row) > 5 and row[5] else ""
            title = _sanitize_title(title)
            if not title:
                continue
            if not link or link in seen:
                continue
            via_desc = False
            if tokens and not _match_tokens(title, tokens):
                if desc and _match_tokens(title + " " + desc, tokens):
                    via_desc = True   # tokens split across title+description
                else:
                    continue
            # Lock-context filtering (drop same-name non-lock items, e.g. a
            # "Sol" lock model vs. "Sol" sunglasses) now happens at DISPLAY time
            # in _refresh_table, so the "Lock results only" box is a reversible
            # post-scan toggle. Everything matching the tokens is stored here.
            seen.add(link)
            matched += 1
            # Thumbnail: use the parser's image if it captured one, else find
            # the listing's own photo in the card markup around its link.
            if not img:
                img = _img_near_link(text, link)
            out.append({
                "title": title.strip(), "price": price, "currency": "",
                "condition": "used", "site": site_name, "url": link,
                "location": "", "shipping": "unknown",
                "notes": note + ("  ·  matched in description" if via_desc
                                 else ""),
                "image": img, "preverified": True,
                "posted_at": _norm_posted_at(posted),
            })
        status_cb(f"  {site_name}: {len(items)} parsed, {matched} matched")
        _probe_stats_note(site_name, http=200, parsed=len(items),
                          matched=matched, add=stats_add)
    except Exception as ex:
        status_cb(f"  {site_name}: probe error {ex}")
        _probe_stats_note(site_name, error=type(ex).__name__, add=stats_add)
        return []
    return out

# ---- Catawiki (auctions; global) ------------------------------------------
def _parse_catawiki(html):
    out = []
    # Catawiki renders lots as <a href="/en/l/12345-...">; titles in the anchor
    # or an adjacent heading. Prefer JSON-LD when present.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node), urlp if urlp.startswith("http")
                        else "https://www.catawiki.com" + urlp))
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/[a-z]{2}/l/(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        # aria-label usually holds the real lot title; prefer it when the
        # visible anchor text is empty or too short to be a title.
        am = re.search(r'aria-label="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        price = _mp_price_near(html, m.end())
        out.append((title, price, "https://www.catawiki.com" + href))
        if len(out) >= 50:
            break
    return out

def search_catawiki_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.catawiki.com/en/s?q={q}"
    return _generic_probe("Catawiki", url, _parse_catawiki, lock_name,
                          status_cb, "found via direct Catawiki search")

# ---- Leboncoin (France) ---------------------------------------------------
def _parse_leboncoin(html):
    out = []
    # Leboncoin is a Next.js app; listings live in __NEXT_DATA__ as JSON with
    # list_id + subject + price. Fall back to /<id>.htm anchors.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack = [data]
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    if node.get("list_id") and (node.get("subject") or node.get("subject_text")):
                        lid = node["list_id"]
                        title = node.get("subject") or node.get("subject_text") or ""
                        price = ""
                        pv = node.get("price")
                        if isinstance(pv, list) and pv:
                            price = f"{pv[0]} EUR"
                        elif isinstance(pv, (int, float, str)) and pv:
                            price = f"{pv} EUR"
                        url = node.get("url") or f"https://www.leboncoin.fr/ad/{lid}"
                        if not url.startswith("http"):
                            url = "https://www.leboncoin.fr" + url
                        # Leboncoin's ad objects carry the listing text as
                        # `body` — captured so the token filter can match
                        # model numbers sellers only put in the description
                        # ("Serrure vertibar 787"). Absent field = "" and
                        # behavior is exactly as before.
                        desc = node.get("body") or node.get("body_text") or ""
                        # ...and the posted date (`first_publication_date`,
                        # verified live in the ad JSON) → row[5], for the
                        # "hide older than 6 months" filter.
                        posted = (node.get("first_publication_date")
                                  or node.get("index_date") or "")
                        out.append((title, price, url, "",
                                    desc if isinstance(desc, str) else "",
                                    posted if isinstance(posted, str) else ""))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        # de-dupe by url
        seen, uniq = set(), []
        for t in out:
            if t[2] not in seen:
                seen.add(t[2]); uniq.append(t)
        return uniq
    for m in re.finditer(r'<a[^>]+href="(https://www\.leboncoin\.fr/(?:ad|[a-z_]+)/(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        if title:
            out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

# Leboncoin sits behind DataDome. Verified live (2026-08-11, real browser on
# the exact probe URL): the search page serves a parser-compatible
# __NEXT_DATA__ payload (35 title-matching ads for 'Fichet 787' on page 1 of
# 4; descriptions present as a `body` key but EMPTY on search pages), while
# cold cookie-less fetches get the challenge wall. DataDome issues its cookie
# on the first clean page, so the probe uses ONE persistent browser-TLS
# session, warmed on the homepage — the exact pattern that beats eBay's wall
# (see _ebay_session) — and reads up to _LBC_MAX_PAGES result pages.
_LBC_MAX_PAGES = 4
_LBC_PAGE_PAUSE = 0.6
_LBC_SESS = {"sess": None, "warmed": False}

def _lbc_reset_session():
    """Drop the cached Leboncoin session (tests; and a fresh start if a
    session ever goes stale mid-run)."""
    s = _LBC_SESS.get("sess")
    _LBC_SESS["sess"] = None
    _LBC_SESS["warmed"] = False
    try:
        if s is not None:
            s.close()
    except Exception:
        pass

def _warm_session_fetch(state, home_url, label, url, status_cb):
    """Shared engine for gated sites: ONE persistent browser-TLS session per
    site (curl_cffi when installed, plain requests otherwise), warmed on the
    site's homepage so cookie-issuing gates see a returning visitor — the
    pattern that beats eBay's wall. Returns (status, text); (0, "") on
    transport failure, after which the caller falls back to the standard
    hardened GET, so this can never be WORSE than the old behavior."""
    try:
        if state["sess"] is None:
            try:
                from curl_cffi import requests as _cffi
                state["sess"] = _cffi.Session(impersonate="chrome")
            except Exception:
                s = requests.Session()
                s.headers.update(_SCRAPE_HEADERS)
                state["sess"] = s
        sess = state["sess"]
        to = PROBE_TIMEOUT[-1] if isinstance(PROBE_TIMEOUT, (tuple, list)) \
            else PROBE_TIMEOUT
        if not state["warmed"]:
            try:
                sess.get(home_url, timeout=to)
            except Exception:
                pass   # warm-up is best-effort; the real GET decides
            state["warmed"] = True
        r = sess.get(url, headers=_SCRAPE_HEADERS, timeout=to)
        st = getattr(r, "status_code", 0) or 0
        try:
            text = r.text or ""
        except Exception:
            text = ""
        if _looks_blocked(st, text):
            status_cb(f"  {label}: bot-wall on warmed session (HTTP {st})")
            # v7.0.2 (B19): a wall that comes back as HTTP 200 (a challenge
            # page) used to be handed to the caller as a success, so no
            # transport fallback ran and the "page" parsed to nothing; and
            # the flagged session was kept, so every later probe paid a
            # doomed warmed request first. Report it as a failure (the
            # caller then tries the standard hardened GET) and drop the
            # session so the next probe re-warms with fresh cookies.
            # drop the reference only — another thread (a phone search, the
            # nightly scrub) may still be reading from this session object
            state["sess"] = None
            state["warmed"] = False
            return (st if st != 200 else 0), ""
        return st, text
    except Exception as ex:
        status_cb(f"  {label}: session fetch error {type(ex).__name__}")
        return 0, ""

def _lbc_fetch(url, status_cb):
    return _warm_session_fetch(_LBC_SESS, "https://www.leboncoin.fr/",
                               "Leboncoin", url, status_cb)

# Yahoo Auctions JP serves its 404 to non-browser clients (verified live
# 2026-08-11: the SAME search URL returns HTTP 200 with 94 item links in a
# real browser and HTTP 404 to the app) — a gate, not a moved page. It gets
# the same warmed-session treatment as Leboncoin.
_YJP_SESS = {"sess": None, "warmed": False}

def _yjp_fetch(url, status_cb):
    return _warm_session_fetch(_YJP_SESS, "https://auctions.yahoo.co.jp/",
                               "Yahoo Auctions JP", url, status_cb)

def search_leboncoin_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    base = f"https://www.leboncoin.fr/recherche?text={q}"
    pages = _LBC_MAX_PAGES if deep else 1
    out, seen = [], []
    for p in range(1, pages + 1):
        url = base if p == 1 else f"{base}&page={p}"
        with _PROBE_STATS_LOCK:
            before = int((_PROBE_STATS.get("Leboncoin") or {}).get("parsed")
                         or 0)
        rows = _generic_probe("Leboncoin", url, _parse_leboncoin, lock_name,
                              status_cb, "found via direct Leboncoin search",
                              fetch=_lbc_fetch, stats_add=True)
        with _PROBE_STATS_LOCK:
            after = int((_PROBE_STATS.get("Leboncoin") or {}).get("parsed")
                        or 0)
        for it in rows:
            u = it.get("url")
            if u and u not in seen:
                seen.append(u)
                out.append(it)
        # a page that PARSED nothing means the results ran out (or the wall
        # came down) — deeper pages won't help; stop politely.
        if after - before <= 0:
            break
        if p < pages:
            time.sleep(_LBC_PAGE_PAUSE)
    return out

# ---- Kleinanzeigen (Germany) ----------------------------------------------
def _parse_kleinanzeigen(html):
    out = []
    # Kleinanzeigen server-renders article cards: <article ... data-href="/s-anzeige/..">
    # with an <h2> title and a price <p class="aditem-main--middle--price...">.
    for m in re.finditer(r'<article[^>]*\bdata-href="(/s-anzeige/[^"]+)"(.*?)</article>',
                         html, re.S | re.I):
        href, inner = m.group(1), m.group(2)
        tm = re.search(r'<h2[^>]*>(.*?)</h2>', inner, re.S)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tm.group(1))).strip() if tm else ""
        am = re.search(r'aria-label="([^"]{5,200})"', inner)
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        # v7.0.2 (B19): the price <p> sits INSIDE a wrapper whose class also
        # says "price" (…--price-shipping > …--price-shipping--price), so the
        # first "price…>" hit used to be the wrapper and its immediate text
        # was whitespace — every row came back price-less, with no fallback.
        # Take the first "price…>" text that actually carries a digit, then
        # fall back to the generic price scan over the card.
        price = ""
        for pm in re.finditer(r'price[^>]*>(.*?)<', inner, re.S | re.I):
            cand = re.sub(r"\s+", " ",
                          re.sub(r"<[^>]+>", " ", pm.group(1))).strip()
            if re.search(r"\d", cand):
                price = cand
                break
        if not price:
            price = _mp_price_scan(re.sub(r"<[^>]+>", " ", inner))
        url = "https://www.kleinanzeigen.de" + href.split("?")[0]
        out.append((title, price, url))
        if len(out) >= 50:
            break
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/s-anzeige/[^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        href, inner = m.group(1), m.group(2)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        if title:
            out.append((title, _mp_price_near(html, m.end()),
                        "https://www.kleinanzeigen.de" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_kleinanzeigen_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.kleinanzeigen.de/s-suchanfrage.html?keywords={q}"
    return _generic_probe("Kleinanzeigen", url, _parse_kleinanzeigen, lock_name,
                          status_cb, "found via direct Kleinanzeigen search")

# Which extra probes to run for a given origin. Catawiki is global; Leboncoin
# is France-centric; Kleinanzeigen is Germany/Austria/Switzerland-centric —
# but all three run regardless (rare locks travel), origin just affects order.
# ---- Delcampe (collectibles; global) --------------------------------------
def _parse_delcampe(html):
    out = []
    # Delcampe item links look like /en_US/collectibles/.../<id>.html ; titles
    # in the anchor or its img alt, price in an adjacent .price/.item-price.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http")
                        else "https://www.delcampe.net" + urlp))
    if out:
        return out
    for m in re.finditer(
            r'<a[^>]+href="(https://www\.delcampe\.net/[^"]*?/(\d+)\.html)"[^>]*>(.*?)</a>',
            html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_delcampe_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.delcampe.net/en_US/collectibles/search?term={q}"
    return _generic_probe("Delcampe", url, _parse_delcampe, lock_name,
                          status_cb, "found via direct Delcampe search")

# ---- Ricardo (Switzerland) ------------------------------------------------
def _parse_ricardo(html):
    out = []
    # Ricardo is a Next.js app: articles in __NEXT_DATA__ with id/title/
    # buyNowPrice, and item URLs like /de/a/<slug>-<id>/.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack, seen = [data], set()
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    aid = node.get("id") or node.get("articleId")
                    title = node.get("title") or node.get("name") or ""
                    if aid and title and isinstance(title, str):
                        price = ""
                        for key in ("buyNowPrice", "startPrice", "price",
                                    "currentBidPrice"):
                            pv = node.get(key)
                            if isinstance(pv, dict):
                                pv = pv.get("amount") or pv.get("value")
                            if pv:
                                price = f"{pv} CHF"; break
                        slug = re.sub(r"[^a-z0-9]+", "-", _fold(title)).strip("-")[:60]
                        url = f"https://www.ricardo.ch/de/a/{slug}-{aid}/"
                        if url not in seen:
                            seen.add(url)
                            out.append((title, price, url))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/[a-z]{2}/a/[^"]*?-(\d+)/?)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.ricardo.ch" + href))
        if len(out) >= 50:
            break
    return out

def search_ricardo_direct(lock_name, status_cb, deep=False):
    # Path segment (not a ?query): spaces must be %20, not '+' — quote(), not
    # quote_plus(), or a multi-word term searches for the literal '+'.
    # safe="" (v7.0.2, B19): quote() keeps "/" by default, so a size term
    # like "ABUS 83/45" became TWO path segments (…/s/ABUS%2083/45) — the
    # site saw a truncated query. Percent-encoded (%2F) it stays one segment.
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://www.ricardo.ch/de/s/{q}"
    return _generic_probe("Ricardo", url, _parse_ricardo, lock_name,
                          status_cb, "found via direct Ricardo search")

# ---- Marktplaats (Netherlands) --------------------------------------------
def _script_json_blobs(html, marker):
    """Yield the JSON object embedded in each <script> block that contains
    `marker`, one script at a time.

    v7.0.2 (B19): the old regex `<script[^>]*>(.*?"itemId".*?)</script>` with
    re.S let the lazy `.*?` run ACROSS script boundaries, so the match began
    at the page's FIRST <script> (analytics/config in <head>) and ended at
    the first </script> after the marker; the JSON parse of that mixture
    always failed and finditer resumed AFTER the real data script — the
    structured (title / price / vipUrl) path was dead and the anchor fallback
    quietly ran instead. Now every script body is looked at on its own and
    the first JSON value in it is decoded (raw_decode tolerates a trailing
    ';' or other junk after the object)."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"<script\b[^>]*>(.*?)</script>", html, re.S | re.I):
        body = m.group(1)
        if marker not in body:
            continue
        i = body.find("{")
        while i >= 0:
            try:
                data, end = dec.raw_decode(body, i)
            except ValueError:
                i = body.find("{", i + 1)
                continue
            # keep looking when THIS object isn't the one holding the marker:
            # a bootstrap script often assigns a config object first
            # (window.__CONFIG__ = {...}; window.__STATE__ = {…"itemId"…}).
            if marker in body[i:end] and isinstance(data, (dict, list)):
                yield data
                break
            i = body.find("{", end)


def _parse_marktplaats(html):
    out = []
    # Marktplaats embeds results in a __NEXT_DATA__-like JSON and also renders
    # <a href="/v/.../m<id>-..."> anchors with a title span + price.
    for data in _script_json_blobs(html, '"itemId"'):
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                iid = node.get("itemId") or node.get("id")
                title = node.get("title") or ""
                if iid and title and isinstance(title, str):
                    price = ""
                    pv = node.get("priceInfo") or node.get("price")
                    if isinstance(pv, dict):
                        cents = pv.get("priceCents") or pv.get("amount")
                        if isinstance(cents, (int, float)):
                            price = f"{cents/100:.2f} EUR"
                    url = node.get("vipUrl") or node.get("url") or ""
                    if url and not url.startswith("http"):
                        url = "https://www.marktplaats.nl" + url
                    if url:
                        out.append((title, price, url))
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
        if out:
            break
    if out:
        seen, uniq = set(), []
        for t in out:
            if t[2] not in seen:
                seen.add(t[2]); uniq.append(t)
        return uniq
    for m in re.finditer(r'<a[^>]+href="(/v/[^"]*?/m?(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.marktplaats.nl" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_marktplaats_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.marktplaats.nl/q/{q}/"
    return _generic_probe("Marktplaats", url, _parse_marktplaats, lock_name,
                          status_cb, "found via direct Marktplaats search")

# ---- Tradera (Sweden) -----------------------------------------------------
def _parse_tradera(html):
    out = []
    # Tradera exposes JSON-LD ItemList and renders /item/<cat>/<id>/<slug>.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http")
                        else "https://www.tradera.com" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    for m in re.finditer(r'<a[^>]+href="(/item/\d+/(\d+)/[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.tradera.com" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_tradera_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.tradera.com/search?q={q}"
    return _generic_probe("Tradera", url, _parse_tradera, lock_name,
                          status_cb, "found via direct Tradera search")

# ---- Subito (Italy) -------------------------------------------------------
def _parse_subito(html):
    out = []
    # Subito renders <a href=".../<slug>-<id>.htm"> cards; titles in an <h2>,
    # price in a span[class*=price]. JSON-LD sometimes present.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and urlp.startswith("http"):
            out.append((name, _offer_price(node), urlp))
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(https://www\.subito\.it/[^"]*?-(\d+)\.htm)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        tm = re.search(r'<h2[^>]*>(.*?)</h2>', inner, re.S)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ",
                       tm.group(1) if tm else inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        pm = re.search(r'price[^>]*>(.*?)<', inner, re.S | re.I)
        price = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pm.group(1))).strip() if pm else ""
        if not price:
            price = _mp_price_near(html, m.end())
        out.append((title, price, href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_subito_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.subito.it/annunci-italia/vendita/usato/?q={q}"
    return _generic_probe("Subito", url, _parse_subito, lock_name,
                          status_cb, "found via direct Subito search")

# ---- Blocket (Sweden) -----------------------------------------------------
def _parse_blocket(html):
    out = []
    # Blocket is a Next.js app; ads carry an id + subject + price, and item
    # URLs look like /annons/.../<id>. Try JSON blobs then anchors.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack, seen = [data], set()
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    aid = node.get("ad_id") or node.get("id")
                    subj = node.get("subject") or node.get("heading") or ""
                    if aid and subj and isinstance(subj, str):
                        price = ""
                        pv = node.get("price")
                        if isinstance(pv, dict):
                            pv = pv.get("value") or pv.get("amount")
                        if pv:
                            price = f"{pv} SEK"
                        url = node.get("share_url") or node.get("url") or \
                            f"https://www.blocket.se/annons/{aid}"
                        if not url.startswith("http"):
                            url = "https://www.blocket.se" + url
                        if url not in seen:
                            seen.add(url)
                            out.append((subj, price, url))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(https://www\.blocket\.se/annons/[^"]*?(\d+))"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_blocket_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # Blocket moved onto the Schibsted 'recommerce' platform (verified from
    # a real saved search page, 2026-08-13 — same <article> markup as
    # Finn/Tori/DBA). Old __NEXT_DATA__ parser kept as fallback.
    url = f"https://www.blocket.se/recommerce/forsale/search?q={q}"
    return _generic_probe(
        "Blocket", url,
        lambda h: _parse_recommerce(h) or _parse_blocket(h),
        lock_name, status_cb, "found via direct Blocket search")

# ---- Willhaben (Austria) --------------------------------------------------
def _parse_willhaben(html):
    out = []
    # Willhaben embeds results in a __NEXT_DATA__ blob with heading + price +
    # a seo url; item pages end in -<id>/.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack, seen = [data], set()
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    # willhaben stores attributes as a list of {name,values}
                    attrs = node.get("attributes")
                    if isinstance(attrs, dict):
                        attrs = attrs.get("attribute")
                    if isinstance(attrs, list) and node.get("id"):
                        amap = {}
                        for a in attrs:
                            if isinstance(a, dict) and a.get("name"):
                                vals = a.get("values") or a.get("value")
                                if isinstance(vals, list) and vals:
                                    amap[a["name"]] = vals[0]
                                elif vals:
                                    amap[a["name"]] = vals
                        title = amap.get("HEADING") or ""
                        seo = amap.get("SEO_URL") or ""
                        price = amap.get("PRICE_FOR_DISPLAY") or amap.get("PRICE") or ""
                        if price and not re.search(r"[€A-Za-z]", str(price)):
                            price = f"{price} EUR"
                        if title and seo:
                            url = seo if seo.startswith("http") else \
                                "https://www.willhaben.at/iad/" + seo.lstrip("/")
                            if url not in seen:
                                seen.add(url)
                                out.append((title, str(price), url))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/iad/[^"]*?-(\d+)/?)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.willhaben.at" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_willhaben_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword={q}"
    return _generic_probe("Willhaben", url, _parse_willhaben, lock_name,
                          status_cb, "found via direct Willhaben search")

# ---- Etsy (vintage/handmade; global) --------------------------------------
def _parse_etsy(html):
    out = []
    # Etsy exposes JSON-LD ItemList of products, and renders /listing/<id>/slug
    # anchors otherwise.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and "/listing/" in urlp:
            out.append((name, _offer_price(node), urlp.split("?")[0]))
    if out:
        return out
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(https://www\.etsy\.com/listing/(\d+)/[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, lid, inner = m.group(1), m.group(2), m.group(3)
        if lid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(lid)
        out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_etsy_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # bias toward vintage/collectible where old locks live
    url = f"https://www.etsy.com/search?q={q}"
    return _generic_probe("Etsy", url, _parse_etsy, lock_name,
                          status_cb, "found via direct Etsy search")

# ---- 2dehands (Belgium) — same platform family as Marktplaats -------------
def _parse_2dehands(html):
    out = []
    for data in _script_json_blobs(html, '"itemId"'):
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                iid = node.get("itemId") or node.get("id")
                title = node.get("title") or ""
                if iid and title and isinstance(title, str):
                    price = ""
                    pv = node.get("priceInfo") or node.get("price")
                    if isinstance(pv, dict):
                        cents = pv.get("priceCents") or pv.get("amount")
                        if isinstance(cents, (int, float)):
                            price = f"{cents/100:.2f} EUR"
                    url = node.get("vipUrl") or node.get("url") or ""
                    if url and not url.startswith("http"):
                        url = "https://www.2dehands.be" + url
                    if url:
                        out.append((title, price, url))
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
        if out:
            break
    if out:
        seen, uniq = set(), []
        for t in out:
            if t[2] not in seen:
                seen.add(t[2]); uniq.append(t)
        return uniq
    for m in re.finditer(r'<a[^>]+href="(/v/[^"]*?/m?(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.2dehands.be" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_2dehands_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.2dehands.be/q/{q}/"
    return _generic_probe("2dehands", url, _parse_2dehands, lock_name,
                          status_cb, "found via direct 2dehands search")

# ---- Buyee (proxy for Yahoo Auctions Japan + Mercari; English) ------------
# Buyee is an international proxy that resells Japanese listings in English —
# easier to search AND buy than the native JP sites, so we probe it directly.
def _parse_buyee(html):
    out = []
    # Buyee item links look like /item/yahoo/auction/<id> or /item/mercari/...
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http")
                        else "https://buyee.jp" + urlp))
    if out:
        return out
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(/item/[a-z]+/[a-z0-9]+/([A-Za-z0-9]+))"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        price = _mp_price_near(html, m.end())
        if not price:
            pm = re.search(r'(¥|JPY|\$|US\s*\$)\s?[\d,]+', html[m.end():m.end()+300])
            price = pm.group(0).strip() if pm else ""
        out.append((title, price, "https://buyee.jp" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_buyee_direct(lock_name, status_cb, deep=False):
    # Path segment (not a ?query): spaces must be %20, not '+'; safe="" keeps
    # a "/" inside the term as %2F (one segment) — see search_ricardo_direct.
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://buyee.jp/item/search/query/{q}"
    return _generic_probe("Buyee (JP)", url, _parse_buyee, lock_name,
                          status_cb, "found via direct Buyee search")

# ---- Yahoo Auctions Japan (native) ----------------------------------------
def _parse_yahoo_jp(html):
    out = []
    # Auction item URLs: auctions.yahoo.co.jp/jp/auction/<id>. Titles in the
    # anchor; prices shown with ¥. Many listings are Japanese-only, so token
    # matching will naturally drop non-Latin ones — that's expected.
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(https://(?:page\.)?auctions\.yahoo\.co\.jp/jp/auction/([a-z0-9]+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        pm = re.search(r'¥\s?[\d,]+', html[m.end():m.end()+300])
        price = pm.group(0).strip() if pm else ""
        out.append((title, price, href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_yahoo_jp_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://auctions.yahoo.co.jp/search/search?p={q}"
    # warmed-session fetch: Yahoo 404s non-browser clients (see _yjp_fetch)
    return _generic_probe("Yahoo Auctions JP", url, _parse_yahoo_jp, lock_name,
                          status_cb, "found via direct Yahoo Auctions JP search",
                          fetch=_yjp_fetch)

# ---- Mercari Japan (native) -----------------------------------------------
def _parse_mercari_jp(html):
    out = []
    # Mercari JP item URLs: jp.mercari.com/item/<id>. Heavily JS-rendered; try
    # JSON-LD and item anchors. Japanese-only titles will be filtered by tokens.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and "/item/" in urlp:
            out.append((name, _offer_price(node), urlp.split("?")[0]))
    if out:
        return out
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(/item/(m?\d+))"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        pm = re.search(r'(¥|JPY)\s?[\d,]+', html[m.end():m.end()+300])
        price = pm.group(0).strip() if pm else ""
        out.append((title, price, "https://jp.mercari.com" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_mercari_jp_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://jp.mercari.com/search?keyword={q}"
    return _generic_probe("Mercari JP", url, _parse_mercari_jp, lock_name,
                          status_cb, "found via direct Mercari JP search")

# ---- OLX (Poland, Portugal, Ukraine, …) -----------------------------------
# OLX runs the same platform across countries on separate domains. It
# server-renders listing cards with a data-cy="l-card" wrapper, a title in an
# <h6>/<h4>, a price element, and item links like /d/oferta/<slug>-ID<id>.html.
_OLX_DOMAINS = {
    "Poland": "www.olx.pl", "Portugal": "www.olx.pt", "Ukraine": "www.olx.ua",
    "Russia/Ukraine": "www.olx.ua",
    "Romania": "www.olx.ro", "Bulgaria": "www.olx.bg",
    "Kazakhstan": "www.olx.kz", "Uzbekistan": "www.olx.uz",
}
_OLX_CUR = {"www.olx.pl": "PLN", "www.olx.pt": "EUR", "www.olx.ua": "UAH",
            "www.olx.ro": "RON", "www.olx.bg": "BGN", "www.olx.kz": "KZT",
            "www.olx.uz": "UZS"}

def _parse_olx(html, domain):
    out, seen = [], set()
    cur = _OLX_CUR.get(domain, "")
    # Preferred: per-card blocks so title & price can't bleed across listings.
    for cm in re.finditer(r'<div[^>]+data-cy="l-card"[^>]*>(.*?)</div>\s*</div>\s*</div>',
                          html, re.S | re.I):
        card = cm.group(1)
        lm = re.search(r'href="(/d/oferta/[^"]*?-ID([A-Za-z0-9]+)\.html[^"]*)"', card)
        if not lm:
            continue
        iid = lm.group(2)
        if iid in seen:
            continue
        tm = re.search(r'<h[46][^>]*>(.*?)</h[46]>', card, re.S)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tm.group(1))).strip() if tm else ""
        if not title:
            am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', card)
            title = am.group(1).strip() if am else ""
        if not title:
            continue
        pm = re.search(r'data-testid="ad-price"[^>]*>(.*?)<', card, re.S | re.I)
        if not pm:
            pm = re.search(r'([\d\s.,]+\s*(?:zł|€|₴|PLN|EUR|грн))', card)
        price = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pm.group(1))).strip() if pm else ""
        if price and cur and not re.search(r"[a-zA-Zł€₴]", price):
            price = f"{price} {cur}"
        seen.add(iid)
        url = lm.group(1)
        out.append((title, price, f"https://{domain}" + url.split("?")[0]))
        if len(out) >= 50:
            break
    if out:
        return out
    # Fallback: bare offer anchors anywhere on the page.
    for m in re.finditer(r'<a[^>]+href="(/d/oferta/[^"]*?-ID([A-Za-z0-9]+)\.html[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        price = _mp_price_near(html, m.end())
        if price and cur and not re.search(r"[a-zA-Zł€₴]", price):
            price = f"{price} {cur}"
        out.append((title, price, f"https://{domain}" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_olx_direct(lock_name, status_cb, deep=False, origin=""):
    """Search OLX on the origin country's domain when known (olx.pl for Polish
    brands, olx.pt for Portuguese, olx.ua for Ukrainian). For other origins,
    default to olx.pl since that's where most collectible European lock
    listings on OLX appear."""
    domain = _OLX_DOMAINS.get(origin, "www.olx.pl")
    # Path segment (not a ?query): spaces must be %20, not '+'; safe="" keeps
    # a "/" inside the term as %2F (one segment) — see search_ricardo_direct.
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://{domain}/oferty/q-{q}/"
    return _generic_probe(f"OLX ({domain.replace('www.olx.', '')})", url,
                          lambda h: _parse_olx(h, domain), lock_name,
                          status_cb, "found via direct OLX search")

# ---- helpers reused by the parsers below -----------------------------------
def _anchor_scan(html, href_re, base, note_price_window=400, keep_query=False):
    """Generic anchor-based scan: find listing links matching href_re, take the
    anchor text or aria-label as the title, and a nearby price token. Returns
    (title, price, absolute_url) tuples. Defensive; used as a fallback.

    By default the query string is stripped (most sites carry tracking junk
    there). Pass keep_query=True for sites whose listing ID lives in the query
    (e.g. Finn's ?finnkode=, Taobao's ?id=) so links stay clickable."""
    out, seen = [], set()
    # Card fences. Scanning blindly forward from a title anchor reads the NEXT
    # listing's price whenever the markup puts the price above the title
    # (image → price → title is a very common card order), so every row got
    # its neighbour's price. Bound the forward scan at the next anchor, and
    # when nothing is found there, look BACKWARDS within this card instead.
    marks = list(re.finditer(href_re, html, re.S | re.I))
    for i, m in enumerate(marks):
        href = m.group(1)
        key = m.group(2) if m.lastindex and m.lastindex >= 2 else href
        if key in seen:
            continue
        inner = m.group(m.lastindex) if m.lastindex else ""
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(key)
        url = href if href.startswith("http") else base + href
        if not keep_query:
            url = url.split("?")[0]
        nxt = marks[i + 1].start() if i + 1 < len(marks) else len(html)
        hi = min(m.end() + note_price_window, max(m.end(), nxt))
        fwd, fwd_gap = _mp_price_scan(html[m.end():hi], with_gap=True)
        lo = max(marks[i - 1].end() if i else 0,
                 m.start() - note_price_window)
        back, back_gap = _mp_price_scan(html[lo:m.start()], last=True,
                                        with_gap=True)
        # whichever price sits CLOSER to this title wins: the one after it in
        # an "image → title → price" card, the one before it in the equally
        # common "image → price → title" card
        price = back if back and back_gap < fwd_gap else fwd
        out.append((title, price, url))
        if len(out) >= 50:
            break
    return out

# ---- Tori.fi (Finland) — home of Abloy stock ------------------------------
def _parse_recommerce(html):
    """Schibsted 'recommerce' search results — tori.fi AND finn.no since
    their redesigns (markup verified LIVE 2026-08-11 on both): <article>
    cards; an overlay <a href=".../recommerce/forsale/item/<id>"> whose text
    is EMPTY (so anchor-text scans see nothing); the title in
    <h2 id="search-ad-<id>-...">; the price a bare <span>320 €</span> /
    <span>45 000 kr</span>; images on img.tori.net / finn CDNs."""
    out, seen = [], set()
    for chunk in re.split(r"<article\b", html)[1:]:
        lm = re.search(
            r'href="(https://www\.[a-z0-9.]+/recommerce/forsale/item/(\d+))"',
            chunk)
        if not lm:
            continue
        url, iid = lm.group(1), lm.group(2)
        if iid in seen:
            continue
        tm = re.search(r'<h2[^>]*id="search-ad-' + re.escape(iid) +
                       r'[^"]*"[^>]*>(.*?)</h2>', chunk, re.S)
        if not tm:
            tm = re.search(r"<h2[^>]*>(.*?)</h2>", chunk, re.S)
        if not tm:
            continue
        title = re.sub(r"\s+", " ",
                       re.sub(r"<[^>]+>", " ", tm.group(1))).strip()
        if not title:
            continue
        # v7.0.2 (B19): "kr" may carry the Danish/Norwegian full stop
        # ("1.200 kr." on dba.dk) — the old (?:€|kr) demanded "<" right after
        # "kr" and left every such row price-less; and a card whose price
        # sits in other markup now gets the generic card-wide price scan
        # instead of nothing (the recommerce rows never went through
        # _enrich_prices_from_html).
        pm = re.search(r">\s*([\d][\d\s\u00a0.,]*\s*(?:€|kr\.?))\s*<", chunk)
        price = re.sub(r"\s+", " ", pm.group(1)).strip() if pm else ""
        if not price:
            price = _mp_price_scan(re.sub(r"<[^>]+>", " ", chunk))
        im = re.search(r'<img[^>]+src="(https://[^"]+)"', chunk)
        seen.add(iid)
        out.append((title, price, url, im.group(1) if im else ""))
        if len(out) >= 60:
            break
    return out

def _parse_tori(html):
    out = _parse_recommerce(html)
    if out:
        return out
    # legacy fallbacks, kept in case the markup flips again
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://www.tori.fi" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(https://www\.tori\.fi/[^"]*?/(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.tori.fi")

def search_tori_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # old /koko_suomi search is a hard 404 since the redesign (verified live)
    url = f"https://www.tori.fi/recommerce/forsale/search?q={q}"
    return _generic_probe("Tori.fi (FI)", url, _parse_tori, lock_name,
                          status_cb, "found via direct Tori.fi search")

# ---- Huuto.net (Finland auctions) -----------------------------------------
def _parse_huuto(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/kohde/[^"]*?/(\d+))"[^>]*>(.*?)</a>',
        "https://www.huuto.net")

def search_huuto_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.huuto.net/haku?words={q}"
    return _generic_probe("Huuto.net (FI)", url, _parse_huuto, lock_name,
                          status_cb, "found via direct Huuto.net search")

# ---- Gumtree (UK and AU share the platform) -------------------------------
def _parse_gumtree(html, domain):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else f"https://{domain}" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(/p/[^"]*?/(\d+))"[^>]*>(.*?)</a>',
        f"https://{domain}")

def search_gumtree_uk_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.gumtree.com/search?search_scope=false&q={q}"
    return _generic_probe("Gumtree (UK)", url,
                          lambda h: _parse_gumtree(h, "www.gumtree.com"),
                          lock_name, status_cb,
                          "found via direct Gumtree UK search")

def search_gumtree_au_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.gumtree.com.au/s-search?keyword={q}"
    return _generic_probe("Gumtree (AU)", url,
                          lambda h: _parse_gumtree(h, "www.gumtree.com.au"),
                          lock_name, status_cb,
                          "found via direct Gumtree AU search")

# ---- Wallapop (Spain) -----------------------------------------------------
def _parse_wallapop(html):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and "/item/" in urlp:
            out.append((name, _offer_price(node), urlp.split("?")[0]))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(https://(?:es\.)?wallapop\.com/item/([a-z0-9-]+))"[^>]*>(.*?)</a>',
        "https://es.wallapop.com")

def search_wallapop_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://es.wallapop.com/app/search?keywords={q}"
    return _generic_probe("Wallapop (ES)", url, _parse_wallapop, lock_name,
                          status_cb, "found via direct Wallapop search")

# ---- Milanuncios (Spain) --------------------------------------------------
def _parse_milanuncios(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/[a-z-]+/[^"]*?-(\d+)\.htm)"[^>]*>(.*?)</a>',
        "https://www.milanuncios.com")

def search_milanuncios_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.milanuncios.com/anuncios/?s={q}"
    return _generic_probe("Milanuncios (ES)", url, _parse_milanuncios,
                          lock_name, status_cb,
                          "found via direct Milanuncios search")

# ---- Finn.no (Norway) -----------------------------------------------------
def _parse_finn(html):
    out = _parse_recommerce(html)
    if out:
        return out
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://www.finn.no" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(https://www\.finn\.no/[^"]*?finnkode=(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.finn.no", keep_query=True)

def search_finn_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # old /bap/forsale/search.html is gone since FINN's redesign (verified)
    url = f"https://www.finn.no/recommerce/forsale/search?q={q}"
    return _generic_probe("Finn.no (NO)", url, _parse_finn, lock_name,
                          status_cb, "found via direct Finn.no search")

# ---- ShopGoodwill (USA auctions) ------------------------------------------
def _parse_shopgoodwill(html):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://shopgoodwill.com" + urlp))
    if out:
        return out
    return _anchor_scan(
        html, r'<a[^>]+href="(/item/(\d+))"[^>]*>(.*?)</a>',
        "https://shopgoodwill.com")

def search_shopgoodwill_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://shopgoodwill.com/categories/listing?st={q}"
    return _generic_probe("ShopGoodwill (US)", url, _parse_shopgoodwill,
                          lock_name, status_cb,
                          "found via direct ShopGoodwill search")

# ---- GovDeals (USA government surplus auctions) ----------------------------
def _parse_govdeals(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/[^"]*?asset[^"]*?/(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.govdeals.com")

def search_govdeals_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.govdeals.com/index.cfm?fa=Main.AdvSearchResults&kWord={q}"
    return _generic_probe("GovDeals (US)", url, _parse_govdeals, lock_name,
                          status_cb, "found via direct GovDeals search")

# ---- LiveAuctioneers (global specialty/estate auctions) --------------------
def _parse_liveauctioneers(html):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://www.liveauctioneers.com" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(/item/(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.liveauctioneers.com")

def search_liveauctioneers_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.liveauctioneers.com/search/?keyword={q}"
    return _generic_probe("LiveAuctioneers", url, _parse_liveauctioneers,
                          lock_name, status_cb,
                          "found via direct LiveAuctioneers search")

# ---- Yad2 (Israel) — Hebrew, best-effort (cross-script matching limited) ---
def _parse_yad2(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/item/([a-z0-9]+))"[^>]*>(.*?)</a>',
        "https://www.yad2.co.il")

def search_yad2_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.yad2.co.il/products/search?query={q}"
    return _generic_probe("Yad2 (IL)", url, _parse_yad2, lock_name,
                          status_cb, "found via direct Yad2 search")

# ---- Avito (Russia) — Cyrillic, best-effort, heavily bot-defended ----------
def _parse_avito(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/[^"]*?_(\d{6,})[^"]*)"[^>]*>(.*?)</a>',
        "https://www.avito.ru")

def search_avito_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.avito.ru/all?q={q}"
    return _generic_probe("Avito (RU)", url, _parse_avito, lock_name,
                          status_cb, "found via direct Avito search")

# ---- Taobao/Xianyu (China) — best-effort, very hostile to automation -------
def _parse_taobao(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(//item\.taobao\.com/[^"]*?id=(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https:", keep_query=True)

def search_taobao_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://s.taobao.com/search?q={q}"
    return _generic_probe("Taobao (CN)", url, _parse_taobao, lock_name,
                          status_cb, "found via direct Taobao search")

# ---- A batch of national marketplaces (mostly Latin-script). Each follows
#      the same pattern: try JSON-LD, then an anchor scan; degrade to []. ----
def _ld_or_anchor(html, base, href_re):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else base + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(html, href_re, base)

# ---- Bland.is (Iceland) ---------------------------------------------------
def search_bland_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://bland.is/leit/?q={q}"
    return _generic_probe(
        "Bland.is (IS)", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/[^"]*?/(\d{4,})[^"]*)"[^>]*>(.*?)</a>',
                               "https://bland.is"),
        lock_name, status_cb, "found via direct Bland.is search")

# ---- DoneDeal (Ireland) ---------------------------------------------------
def search_donedeal_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.donedeal.ie/all?words={q}"
    return _generic_probe(
        "DoneDeal (IE)", url,
        lambda h: _ld_or_anchor(h, "https://www.donedeal.ie",
                                r'<a[^>]+href="(/[a-z0-9-]+/[^"]*?/(\d{5,}))"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct DoneDeal search")

# ---- DBA.dk (Denmark) -----------------------------------------------------
def search_dba_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # DBA moved onto the Schibsted 'recommerce' platform (verified live
    # 2026-08-13: /soeg redirects there; same <article> markup as Finn and
    # Tori, so the shared parser reads it). Old id- anchor kept as fallback.
    url = f"https://www.dba.dk/recommerce/forsale/search?q={q}"
    return _generic_probe(
        "DBA.dk (DK)", url,
        lambda h: _parse_recommerce(h) or _ld_or_anchor(
            h, "https://www.dba.dk",
            r'<a[^>]+href="(https://www\.dba\.dk/[^"]*?id-(\d+)[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct DBA.dk search")

# ---- Osta.ee (Estonia) ----------------------------------------------------
def search_osta_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # /otsi is a hard 404; the live search form (verified 2026-08-11) is a
    # GET to /?fuseaction=search.search with the query in q[q]
    url = (f"https://www.osta.ee/?fuseaction=search.search&q%5Bq%5D={q}"
           f"&q%5Bshow_items%5D=1")
    return _generic_probe(
        "Osta.ee (EE)", url,
        lambda h: _ld_or_anchor(h, "https://www.osta.ee",
                                r'<a[^>]+href="(/[^"]*?-(\d{5,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Osta.ee search")

# ---- SS.com (Latvia) ------------------------------------------------------
def search_sscom_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.ss.com/en/search/?q={q}"
    return _generic_probe(
        "SS.com (LV)", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/en/[^"]*?/[a-z0-9]+/([a-z0-9]+)\.html)"[^>]*>(.*?)</a>',
                               "https://www.ss.com"),
        lock_name, status_cb, "found via direct SS.com search")

# ---- Skelbiu (Lithuania) --------------------------------------------------
def search_skelbiu_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.skelbiu.lt/skelbimai/?keywords={q}"
    return _generic_probe(
        "Skelbiu (LT)", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/skelbimai/[^"]*?-(\d{5,})\.html)"[^>]*>(.*?)</a>',
                               "https://www.skelbiu.lt"),
        lock_name, status_cb, "found via direct Skelbiu search")

# ---- Kufar (Belarus) ------------------------------------------------------
def search_kufar_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.kufar.by/l?query={q}"
    return _generic_probe(
        "Kufar (BY)", url,
        lambda h: _ld_or_anchor(h, "https://www.kufar.by",
                                r'<a[^>]+href="(https://www\.kufar\.by/[^"]*?/(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Kufar search")

# ---- Bazoš (Czech .cz + Slovak .sk) ---------------------------------------
def _search_bazos(lock_name, status_cb, tld):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.bazos.{tld}/search.php?hledat={q}"
    base = f"https://www.bazos.{tld}"
    return _generic_probe(
        f"Bazoš ({tld.upper()})", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/inzerat/(\d+)/[^"]*)"[^>]*>(.*?)</a>', base),
        lock_name, status_cb, f"found via direct Bazoš.{tld} search")

def search_bazos_cz_direct(lock_name, status_cb, deep=False):
    return _search_bazos(lock_name, status_cb, "cz")

def search_bazos_sk_direct(lock_name, status_cb, deep=False):
    return _search_bazos(lock_name, status_cb, "sk")

# ---- Jófogás (Hungary) ----------------------------------------------------
def search_jofogas_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.jofogas.hu/magyarorszag?q={q}"
    return _generic_probe(
        "Jófogás (HU)", url,
        lambda h: _ld_or_anchor(h, "https://www.jofogas.hu",
                                r'<a[^>]+href="(https://www\.jofogas\.hu/[^"]*?(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Jófogás search")

# ---- Njuškalo (Croatia/Slovenia) ------------------------------------------
def search_njuskalo_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.njuskalo.hr/?trazi={q}"
    return _generic_probe(
        "Njuškalo (HR)", url,
        lambda h: _ld_or_anchor(h, "https://www.njuskalo.hr",
                                r'<a[^>]+href="(/[^"]*?-oglas-(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Njuškalo search")

# ---- KupujemProdajem (Serbia) ---------------------------------------------
def search_kupujem_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.kupujemprodajem.com/pretraga?keywords={q}"
    return _generic_probe(
        "KupujemProdajem (RS)", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/[^"]*?/oglas/(\d{6,})[^"]*)"[^>]*>(.*?)</a>',
                               "https://www.kupujemprodajem.com"),
        lock_name, status_cb, "found via direct KupujemProdajem search")

# ---- Maltapark (Malta) — ad id lives in the query string, keep it ---------
def _parse_maltapark(html):
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="([^"]*?adid=(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, aid, inner = m.group(1), m.group(2), m.group(3)
        if aid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(aid)
        # keep the FULL href incl. query (that's where adid lives); only drop
        # a trailing tracking fragment after '#'
        url = href.split("#")[0]
        if not url.startswith("http"):
            url = "https://www.maltapark.com" + (url if url.startswith("/") else "/" + url)
        out.append((title, _mp_price_near(html, m.end()), url))
        if len(out) >= 50:
            break
    return out

def search_maltapark_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.maltapark.com/searchresult.asp?keyword={q}"
    return _generic_probe("Maltapark (MT)", url, _parse_maltapark,
                          lock_name, status_cb,
                          "found via direct Maltapark search")

# ---- Sahibinden (Turkey) — Turkish is Latin, so matching works ------------
def search_sahibinden_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.sahibinden.com/kelime-ile-arama?query_text={q}"
    return _generic_probe(
        "Sahibinden (TR)", url,
        lambda h: _ld_or_anchor(h, "https://www.sahibinden.com",
                                r'<a[^>]+href="(/ilan/[^"]*?-(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Sahibinden search")

# ---- Bazaraki (Cyprus) ----------------------------------------------------
def search_bazaraki_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.bazaraki.com/search/?q={q}"
    return _generic_probe(
        "Bazaraki (CY)", url,
        lambda h: _ld_or_anchor(h, "https://www.bazaraki.com",
                                r'<a[^>]+href="(/adv/(\d+)_[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Bazaraki search")

# ---- Allegro (Poland) — biggest PL marketplace; OLX.pl is separate ---------
# Akamai-protected and JS-heavy, so this is best-effort: JSON-LD first, then a
# scan for /oferta/<slug>-<id> anchors. Degrades to [] when bot-walled.
def search_allegro_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://allegro.pl/listing?string={q}"
    return _generic_probe(
        "Allegro (PL)", url,
        lambda h: _ld_or_anchor(
            h, "https://allegro.pl",
            r'<a[^>]+href="((?:https://allegro\.pl)?/oferta/[^"]*?-(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Allegro search")

# ---- Mercado Libre (Latin America) — defaults to the Mexico site -----------
# Region-limited to .com.mx by default (each ML country is a separate domain).
# ML emits rich JSON-LD, so that path is primary; anchor fallback matches
# absolute articulo/www.mercadolibre.com.mx item links.
def search_mercadolibre_direct(lock_name, status_cb, deep=False):
    # path segment; safe="" keeps a "/" inside the term as %2F (one segment)
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://listado.mercadolibre.com.mx/{q}"
    return _generic_probe(
        "Mercado Libre (MX)", url,
        lambda h: _ld_or_anchor(
            h, "https://www.mercadolibre.com.mx",
            r'<a[^>]+href="(https://(?:articulo|www)\.mercadolibre\.com\.mx/[^"]*?(ML[A-Z]-?\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Mercado Libre search")

# ---- Vinted (EU) — SPA/API-driven, hostile to plain HTTP; best-effort ------
# The logged-out catalog page is mostly a JS shell, so this often returns [].
# JSON-LD first, then a scan for /items/<id> anchors.
def search_vinted_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.vinted.com/catalog?search_text={q}"
    return _generic_probe(
        "Vinted", url,
        lambda h: _ld_or_anchor(
            h, "https://www.vinted.com",
            r'<a[^>]+href="((?:https://www\.vinted\.com)?/items/(\d{5,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Vinted search")

# ---- Trade Me (New Zealand) — the eBay of NZ -------------------------------
def search_trademe_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.trademe.co.nz/a/marketplace/search?search_string={q}"
    return _generic_probe(
        "Trade Me (NZ)", url,
        lambda h: _ld_or_anchor(
            h, "https://www.trademe.co.nz",
            r'<a[^>]+href="((?:https://www\.trademe\.co\.nz)?/a/[^"]*?listing/(\d{4,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Trade Me search")

# Origin country -> the native marketplace(s) most likely to carry the lock,
# run first (ordering only; all probes still run — rare locks travel).
_ORIGIN_NATIVE = {
    "France": ["Leboncoin"],
    "Germany": ["Kleinanzeigen"], "Austria": ["Willhaben", "Kleinanzeigen"],
    "Switzerland/Germany": ["Ricardo", "Kleinanzeigen"],
    "Italy": ["Subito"],
    "Netherlands": ["Marktplaats"],
    "Belgium": ["2dehands", "Marktplaats"],
    "Sweden": ["Tradera", "Blocket"],
    "Denmark/Sweden": ["Tradera", "Blocket"],
    "Japan": ["Buyee (JP)", "Yahoo Auctions JP", "Mercari JP"],
    "Poland": ["OLX (pl)", "Allegro (PL)"],
    "Portugal": ["OLX (pt)"],
    "Russia/Ukraine": ["OLX (ua)"],
    "Finland": ["Tori.fi (FI)", "Huuto.net (FI)"],
    "Norway": ["Finn.no (NO)"],
    "Spain": ["Wallapop (ES)", "Milanuncios (ES)"],
    "UK": ["Gumtree (UK)"],
    "USA": ["ShopGoodwill (US)", "GovDeals (US)", "LiveAuctioneers"],
    "USA/UK": ["ShopGoodwill (US)", "Gumtree (UK)"],
    "Australia": ["Gumtree (AU)"],
    "Israel": ["Yad2 (IL)"],
    "Russia": ["Avito (RU)"],
    "China": ["Taobao (CN)"],
    "Iceland": ["Bland.is (IS)"],
    "Ireland": ["DoneDeal (IE)"],
    "Denmark": ["DBA.dk (DK)"],
    "Estonia": ["Osta.ee (EE)"],
    "Latvia": ["SS.com (LV)"],
    "Lithuania": ["Skelbiu (LT)"],
    "Belarus": ["Kufar (BY)"],
    "Czechia": ["Bazoš (CZ)"],
    "Slovakia": ["Bazoš (SK)"],
    "Hungary": ["Jófogás (HU)"],
    "Croatia": ["Njuškalo (HR)"],
    "Slovenia": ["Njuškalo (HR)"],
    "Serbia": ["KupujemProdajem (RS)"],
    "Malta": ["Maltapark (MT)"],
    "Turkey": ["Sahibinden (TR)"],
    "Cyprus": ["Bazaraki (CY)"],
    "Romania": ["OLX (ro)"],
    "Bulgaria": ["OLX (bg)"],
}

# ---- Facebook Marketplace (opt-in, single-lock searches only) -------------
# Facebook has NO public API, but it EMBEDS public Marketplace listing data as
# JSON inside <script type="application/json"> blobs that it serves to
# logged-out requests. So we can read it with a plain GET — no login, no
# browser engine, nothing stored — and walk that JSON for listing nodes.
# Two hard rules keep this from getting an IP rate-limited by Facebook:
#   * it runs SEQUENTIALLY and THROTTLED (never in the parallel probe pool), and
#   * it runs for SINGLE-LOCK searches only (never the Hunt-Wishlist batch).
# It is best-effort: Facebook rotates its page shape from time to time, so if a
# parse yields nothing the probe just returns [] like any other site would.
# Marketplace is location-scoped, so we sweep a short list of major-city
# markets. Edit _FB_MARKETS to taste — fewer markets = faster + smaller
# footprint. (City slugs are Facebook's own; adjust if a market stops
# resolving.)
_FB_MARKETS = [
    ("USA", "nyc"), ("Germany", "berlin"), ("France", "paris"),
    ("Netherlands", "amsterdam"), ("Poland", "warsaw"),
    ("Sweden", "stockholm"), ("Denmark", "copenhagen"),
    ("Bulgaria", "sofia"), ("UK", "london"), ("Italy", "milan"),
    ("Finland", "helsinki"), ("Switzerland", "zurich"),
]

# Origin-aware market selection: instead of hitting all markets every time,
# pick the lock's likely-origin market (+ neighbours) plus a small always-on
# core. Fewer, more relevant markets = better coverage of the RIGHT places AND
# fewer requests per search (lighter on Facebook's rate limit). Keys are the
# country strings _origin_for_lock returns; values are _FB_MARKETS labels.
_FB_ORIGIN_PREF = {
    "Finland": ["Finland", "Sweden", "Denmark"],
    "Sweden": ["Sweden", "Denmark", "Finland"],
    "Norway": ["Denmark", "Sweden"],
    "Denmark": ["Denmark", "Sweden", "Germany"],
    "Germany": ["Germany", "Netherlands", "Poland"],
    "Austria": ["Germany", "Switzerland", "Italy"],
    "Switzerland": ["Switzerland", "Germany", "France", "Italy"],
    "Italy": ["Italy", "Switzerland", "France"],
    "France": ["France", "Netherlands", "Switzerland"],
    "Netherlands": ["Netherlands", "Germany", "France"],
    "Poland": ["Poland", "Germany"],
    "Spain": ["France", "Italy"],
    "Portugal": ["France", "Italy"],
    "UK": ["UK", "France", "Netherlands"],
    "USA": ["USA", "UK"],
    "Israel": ["Germany", "France", "UK"],
    "Russia": ["Poland", "Bulgaria"],
    "Ukraine": ["Poland", "Bulgaria"],
    "Czechia": ["Poland", "Germany"],
    "Slovakia": ["Poland", "Germany"],
    "Croatia": ["Italy", "Germany"],
    "Turkey": ["Bulgaria", "Germany"],
    "Australia": ["UK", "USA"],
    "Japan": ["USA", "UK"],
    "China": ["USA", "UK"],
}
_FB_CORE = ["USA", "Germany", "UK"]   # huge markets — anything can surface here
_FB_MAX_MARKETS = 6


def _fb_markets_for(lock_name):
    """Origin-aware pick of Facebook markets for a lock: its likely-origin
    market (+ neighbours) plus the always-on core, capped at _FB_MAX_MARKETS.
    Unknown origin falls back to the busiest general markets. Returns a list of
    (country_label, city_slug) from _FB_MARKETS."""
    origin = _origin_for_lock(lock_name)
    labels = []
    for part in re.split(r"[/,]", origin or ""):
        for lbl in _FB_ORIGIN_PREF.get(part.strip(), []):
            if lbl not in labels:
                labels.append(lbl)
    if not labels:   # unknown brand/origin -> busiest general markets
        labels = ["USA", "Germany", "UK", "France", "Italy", "Netherlands"]
    for lbl in _FB_CORE:
        if lbl not in labels:
            labels.append(lbl)
    labels = labels[:_FB_MAX_MARKETS]
    bylabel = {c: (c, s) for c, s in _FB_MARKETS}
    return [bylabel[l] for l in labels if l in bylabel]
_FB_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0.0.0 Safari/537.36"),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none", "Upgrade-Insecure-Requests": "1",
}
_FB_TIMEOUT = 30
# Most-recent hover thumbnails to keep decoded in memory (Tcl PhotoImages).
# Caps the per-session memory of the results-table hover preview.
_THUMB_CACHE_MAX = 250


def _lru_put(cache, key, value, cap):
    """Insert value at key, then evict oldest entries until len <= cap.
    Relies on dict insertion order (re-inserting an existing key does NOT
    refresh its age, which is fine here — thumbnails are immutable per URL).
    Pure and testable so the hover cache can't silently grow unbounded."""
    cache[key] = value
    while len(cache) > cap:
        oldest = next(iter(cache))
        if oldest == key:      # never evict the entry we just added
            break
        del cache[oldest]
    return cache
# Self-imposed rate limit for the Facebook probe. Facebook's no-login ceiling
# is ~30-60 requests/hour per IP. With origin-aware market selection a sweep is
# now ~6 markets + a warm-up (~7 requests), so 3 sweeps/hour (~21 requests)
# stays comfortably under. Rolling 60-minute window, persisted so restarting
# the app can't reset it.
_FB_MAX_PER_HOUR = 3
_FB_WINDOW_MIN = 60


def _fb_session():
    """Return (session, using_curl_cffi). Facebook frequently serves a login
    wall to plain-`requests` traffic because urllib3's TLS fingerprint is
    recognizably not-a-browser — perfect headers don't fix that. curl_cffi
    impersonates a real Chrome TLS fingerprint, which is how the no-login
    scrapers actually get the public SSR JSON back. If curl_cffi isn't
    installed we fall back to requests (the probe then simply tends to return
    nothing rather than erroring)."""
    try:
        from curl_cffi import requests as _cffi
        return _cffi.Session(impersonate="chrome"), True
    except Exception:
        s = requests.Session()
        s.headers.update(_FB_HEADERS)
        return s, False


def _fb_walk_listings(node, out):
    """Recursively collect Marketplace listing nodes from Facebook's embedded
    JSON. A listing is any dict carrying a 'marketplace_listing_title' plus an
    'id'. Keying on that field (rather than a fixed path) is what lets this
    survive Facebook reshuffling the surrounding structure."""
    if isinstance(node, dict):
        if node.get("marketplace_listing_title") and node.get("id"):
            out.append(node)
        for v in node.values():
            _fb_walk_listings(v, out)
    elif isinstance(node, list):
        for v in node:
            _fb_walk_listings(v, out)


def _fb_photo(n):
    """Best-effort primary photo URL from a Facebook listing JSON node."""
    for k in ("primary_listing_photo", "primaryListingPhoto"):
        img = ((n.get(k) or {}).get("image") or {}).get("uri")
        if img:
            return img
    for k in ("listing_photos", "listingPhotos"):
        lp = n.get(k) or []
        if isinstance(lp, list) and lp:
            img = ((lp[0] or {}).get("image") or {}).get("uri")
            if img:
                return img
    return ""


def _fb_extract(html):
    """Pull (title, price, url) tuples out of the JSON blobs embedded in a
    logged-out Facebook Marketplace search page. Best-effort / defensive."""
    found = {}
    for m in re.finditer(
            r'<script[^>]+type="application/json"[^>]*>(.*?)</script>',
            html, re.S):
        blob = m.group(1)
        if "marketplace_listing_title" not in blob:
            continue
        try:
            data = json.loads(blob)
        except Exception:
            continue
        nodes = []
        _fb_walk_listings(data, nodes)
        for n in nodes:
            lid = str(n.get("id") or "").strip()
            if not lid or lid in found:
                continue
            title = str(n.get("marketplace_listing_title") or "").strip()
            if not title:
                continue
            price = ""
            lp = n.get("listing_price") or {}
            if isinstance(lp, dict):
                price = (lp.get("formatted_amount")
                         or lp.get("formatted_amount_zeros_stripped") or "")
                if not price and lp.get("amount"):
                    price = (f"{lp.get('amount')} "
                             f"{lp.get('currency', '')}").strip()
            found[lid] = (title, price,
                          f"https://www.facebook.com/marketplace/item/{lid}/",
                          _fb_photo(n))
    return list(found.values())


def search_facebook_marketplace(lock_name, status_cb, throttle=2.5):
    """Opt-in, single-lock-only Facebook Marketplace probe. Sweeps a short list
    of major-city markets SEQUENTIALLY with a delay between each (Facebook rate-
    limits bursts from one IP). No login or credentials — it reads the public
    JSON embedded in the logged-out search page. Best-effort; returns [] on
    trouble. Result dicts match the other marketplace probes."""
    import time
    tokens = _lock_tokens(lock_name)
    q = urllib.parse.quote_plus(lock_name.strip())
    out, seen = [], set()
    try:
        sess, tls_ok = _fb_session()
        if not tls_ok:
            status_cb("  Facebook: curl_cffi not installed — Facebook may "
                      "return no results (see note in requirements.txt)")
        # Warm-up: visit /marketplace/ once so Facebook sees a browser that
        # browsed first, and so the session picks up any cookies.
        try:
            sess.get("https://www.facebook.com/marketplace/",
                     timeout=_FB_TIMEOUT)
        except Exception:
            pass
        markets = _fb_markets_for(lock_name)
        for i, (country, city) in enumerate(markets):
            if i:
                time.sleep(throttle)   # space requests to stay under FB's limit
            url = (f"https://www.facebook.com/marketplace/{city}/search/"
                   f"?query={q}")
            try:
                status_cb(f"Probing Facebook Marketplace ({country})…")
                r = sess.get(url, timeout=_FB_TIMEOUT)
                if r.status_code != 200:
                    status_cb(f"  FB {country}: HTTP {r.status_code}")
                    continue
                items = _fb_extract(r.text)
                if not items:
                    _low = (r.text or "")[:4000].lower()
                    if "login" in _low or _looks_blocked(r.status_code,
                                                         r.text):
                        status_cb(f"  FB {country}: got a login/anti-bot "
                                  "page instead of listings")
                matched = 0
                for title, price, link, img in items:
                    if link in seen:
                        continue
                    if tokens and not _match_tokens(title, tokens):
                        continue
                    # (Lock-context filtering moved to display time — see
                    # _refresh_table.)
                    seen.add(link)
                    matched += 1
                    out.append({
                        "title": title, "price": price, "currency": "",
                        "condition": "used",
                        "site": f"Facebook Marketplace ({country})",
                        "url": link, "location": country,
                        "shipping": "unknown",
                        "notes": "found via direct Facebook Marketplace search",
                        "image": img, "preverified": True,
                    })
                status_cb(
                    f"  FB {country}: {len(items)} parsed, {matched} matched")
            except Exception as ex:
                status_cb(f"  FB {country}: {ex}")
                continue
    except Exception as ex:
        status_cb(f"  Facebook Marketplace: {ex}")
    return out


def run_extra_marketplace_probes(lock_name, status_cb, origin="", deep=False,
                                 probed=None, attempts=None):
    """Run every no-API-key marketplace probe and merge the results, de-duped
    by url. Origin-native sites go first (cosmetic). Any individual site
    failing never affects the others — each degrades to [].

    Pass a dict as `probed` to learn what each site returned: it is filled
    with {site_label: listings_found}, INCLUDING the zeros. That's the raw
    material for site-health tracking (see record_site_health) — without it
    a site that has quietly stopped parsing is indistinguishable from a site
    that simply had nothing to offer, because both contribute no rows."""
    by_name = {
        "Catawiki": search_catawiki_direct,
        "Leboncoin": search_leboncoin_direct,
        "Kleinanzeigen": search_kleinanzeigen_direct,
        "Delcampe": search_delcampe_direct,
        "Ricardo": search_ricardo_direct,
        "Marktplaats": search_marktplaats_direct,
        "Tradera": search_tradera_direct,
        "Subito": search_subito_direct,
        "Blocket": search_blocket_direct,
        "Willhaben": search_willhaben_direct,
        "Etsy": search_etsy_direct,
        "2dehands": search_2dehands_direct,
        "Buyee (JP)": search_buyee_direct,
        "Yahoo Auctions JP": search_yahoo_jp_direct,
        "Mercari JP": search_mercari_jp_direct,
        "Tori.fi (FI)": search_tori_direct,
        "Huuto.net (FI)": search_huuto_direct,
        "Gumtree (UK)": search_gumtree_uk_direct,
        "Gumtree (AU)": search_gumtree_au_direct,
        "Wallapop (ES)": search_wallapop_direct,
        "Milanuncios (ES)": search_milanuncios_direct,
        "Finn.no (NO)": search_finn_direct,
        "ShopGoodwill (US)": search_shopgoodwill_direct,
        "GovDeals (US)": search_govdeals_direct,
        "LiveAuctioneers": search_liveauctioneers_direct,
        "Yad2 (IL)": search_yad2_direct,
        "Avito (RU)": search_avito_direct,
        "Taobao (CN)": search_taobao_direct,
        "Bland.is (IS)": search_bland_direct,
        "DoneDeal (IE)": search_donedeal_direct,
        "DBA.dk (DK)": search_dba_direct,
        "Osta.ee (EE)": search_osta_direct,
        "SS.com (LV)": search_sscom_direct,
        "Skelbiu (LT)": search_skelbiu_direct,
        "Kufar (BY)": search_kufar_direct,
        "Bazoš (CZ)": search_bazos_cz_direct,
        "Bazoš (SK)": search_bazos_sk_direct,
        "Jófogás (HU)": search_jofogas_direct,
        "Njuškalo (HR)": search_njuskalo_direct,
        "KupujemProdajem (RS)": search_kupujem_direct,
        "Maltapark (MT)": search_maltapark_direct,
        "Sahibinden (TR)": search_sahibinden_direct,
        "Bazaraki (CY)": search_bazaraki_direct,
        "Allegro (PL)": search_allegro_direct,
        "Mercado Libre (MX)": search_mercadolibre_direct,
        "Vinted": search_vinted_direct,
        "Trade Me (NZ)": search_trademe_direct,
    }
    # OLX needs the origin to pick its country domain; give it a canonical
    # label so origin-native ordering can reference it regardless of domain.
    olx_label = "OLX (" + _OLX_DOMAINS.get(origin, "www.olx.pl").replace(
        "www.olx.", "") + ")"

    def _run(name):
        if name.startswith("OLX"):
            return search_olx_direct(lock_name, status_cb, deep=deep,
                                     origin=origin)
        fn = by_name.get(name)
        return fn(lock_name, status_cb, deep=deep) if fn else []

    native = _ORIGIN_NATIVE.get(origin, [])
    # normalize any origin-native OLX entry to this run's actual label
    native = [olx_label if n.startswith("OLX") else n for n in native]
    order = native + [n for n in by_name if n not in native]
    if olx_label not in order:
        order.append(olx_label)   # always probe OLX (defaults to .pl)
    # Every probe is an independent network fetch, so run them CONCURRENTLY
    # instead of one-after-another: wall-clock drops from the SUM of ~45
    # sites' fetch times to roughly the slowest single site. Each site is a
    # DIFFERENT domain and gets exactly ONE logical probe, so we size the pool
    # to the whole site list — one wave, not two — which nearly halves the
    # sweep time with identical results (no timeout/retry changes, so nothing
    # is dropped). Results are still merged origin-native-first, de-duped by
    # url, and any single site failing degrades to [] without affecting others.
    results_by_name = {}
    _probe_stats_reset()
    _sweep_workers = max(24, len(order))   # one wave for the full site list
    with concurrent.futures.ThreadPoolExecutor(max_workers=_sweep_workers) as pool:
        futures = {name: pool.submit(_run, name) for name in order}
        for name in order:
            try:
                results_by_name[name] = futures[name].result() or []
            except Exception:
                results_by_name[name] = []
    # Per-site outcome to the SAVED log (status_cb lines only reach the live
    # status bar) — "why did site X show nothing" becomes answerable later.
    try:
        for _line in _probe_summary_lines(order, results_by_name):
            _log_diag(_line)
    except Exception:
        pass
    if probed is not None:      # accumulate across locks within one session
        for name in order:
            probed[name] = probed.get(name, 0) + len(results_by_name[name])
            if attempts is not None:
                attempts[name] = attempts.get(name, 0) + 1
    out, seen = [], set()
    for name in order:
        for it in results_by_name[name]:
            u = it.get("url")
            if u and u not in seen:
                seen.add(u)
                out.append(it)
    return out


# ---------------------------------------------------------- currency → USD
# Optional "Show USD estimate" feature: parse a listing's price + currency and
# convert to US dollars using live rates (open.er-api.com, free, no key),
# cached for 12 hours. If rates can't be fetched, estimates simply don't show.
RATES_URL = "https://open.er-api.com/v6/latest/USD"
_rates_cache = {"rates": None, "at": None}

_CUR_CODES = {"USD", "EUR", "GBP", "JPY", "SEK", "DKK", "NOK", "CHF", "PLN",
              "CZK", "AUD", "CAD", "NZD", "ILS", "RUB", "CNY", "HKD", "HUF",
              "RON", "BRL", "INR", "MXN", "SGD", "ZAR", "UAH", "ISK", "BGN",
              "RSD", "TRY", "BYN", "KZT", "UZS"}
_CUR_SYMBOLS = [  # longest first so "US $" wins over "$"
    ("US $", "USD"), ("AU $", "AUD"), ("CA $", "CAD"), ("C $", "CAD"),
    ("A$", "AUD"), ("NZ$", "NZD"), ("HK$", "HKD"), ("R$", "BRL"),
    ("zł", "PLN"), ("Kč", "CZK"), ("грн", "UAH"), ("₴", "UAH"),
    ("Ft", "HUF"), ("₺", "TRY"), ("TL", "TRY"), ("лв", "BGN"),
    ("lei", "RON"), ("дин", "RSD"), ("din", "RSD"), ("руб", "RUB"),
    ("Fr.", "CHF"), ("円", "JPY"), ("元", "CNY"),
    ("€", "EUR"), ("£", "GBP"), ("¥", "JPY"),
    ("₪", "ILS"), ("₽", "RUB"), ("₹", "INR"), ("$", "USD"),
]

def _parse_price(price, currency=""):
    """Extract (amount, currency_code) from listing price/currency strings.
    Handles '€ 10.00', 'US $40', '1.234,56 EUR', '1,234.56', '10,50'.
    Returns (None, code) when no number found; code may be None if unknown
    (e.g. bare 'kr', which is ambiguous across SEK/DKK/NOK)."""
    text = f"{currency or ''} {price or ''}".strip()
    cur = None
    up = " " + text.upper() + " "
    for code in _CUR_CODES:
        if re.search(r"(?<![A-Z])" + code + r"(?![A-Z])", up):
            cur = code
            break
    if not cur:
        for sym, code in _CUR_SYMBOLS:
            if sym in text:
                cur = code
                break
    m = re.search(r"\d[\d\s\u00a0.,]*", str(price or "")) or \
        re.search(r"\d[\d\s\u00a0.,]*", text)
    if not m:
        return None, cur
    num = m.group(0).replace(" ", "").replace("\u00a0", "").rstrip(".,")
    if "," in num and "." in num:
        dec = "," if num.rfind(",") > num.rfind(".") else "."
        other = "." if dec == "," else ","
        num = num.replace(other, "").replace(dec, ".")
    elif "," in num:
        tail = num.rsplit(",", 1)[-1]
        # A trailing group of 1 or 2 digits after the ONLY comma is a decimal
        # ("8,5" -> 8.5, "10,50" -> 10.50); thousands groups are always 3
        # digits, so a 3-digit tail with more commas/digits means grouping.
        num = (num.replace(",", ".")
               if (len(tail) in (1, 2) and num.count(",") == 1)
               else num.replace(",", ""))
    elif "." in num:
        parts = num.split(".")
        if len(parts[-1]) == 3 and all(len(p) <= 3 for p in parts):
            num = num.replace(".", "")   # 1.234 / 1.234.567 -> thousands
    try:
        return float(num), cur
    except ValueError:
        return None, cur

def _usd_rates(force=False):
    """Live 'units per 1 USD' rate table, cached 12h. Returns dict or None."""
    now = datetime.datetime.now()
    c = _rates_cache
    if not force and c["rates"] and c["at"] and \
            (now - c["at"]).total_seconds() < 12 * 3600:
        return c["rates"]
    try:
        r = requests.get(RATES_URL, timeout=20,
                         headers={"User-Agent": _BROWSER_UA})
        if r.status_code == 200:
            rates = (r.json() or {}).get("rates") or {}
            if rates.get("EUR"):
                c.update(rates=rates, at=now)
                return rates
    except Exception:
        pass
    return c["rates"]

def _usd_estimate(price, currency, rates):
    """USD value for a listing price, or None if unparseable/unconvertible."""
    amt, cur = _parse_price(price, currency)
    if amt is None or not cur:
        return None
    if cur == "USD":
        return amt
    try:
        rate = float((rates or {}).get(cur) or 0)
        return amt / rate if rate > 0 else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


# --------------------------------------------------- per-site currency
# Symbols that do NOT identify a currency on their own: "$" is used by the
# US, Australia, New Zealand, Canada, Mexico, Hong Kong and Singapore; "kr"
# by Sweden, Denmark, Norway and Iceland. A bare one used to be read as USD
# (or as unknown for "kr"), so an AU$45 Gumtree lock was valued as US$45 —
# roughly 50% too high — which then skewed the USD column, the price-range
# filter and the deal-score median (false "✓ deal" flags).
# "¥" and the fullwidth "￥" are shared by the Japanese yen and the Chinese
# yuan — 20x apart. Reading a Taobao ¥1200 lock as ¥1200 JPY valued it at $8
# instead of $167, which guaranteed a false "✓ deal" and let it slip through
# price bands. Treated as ambiguous so the marketplace's own currency decides.
_AMBIGUOUS_CUR_SYMBOLS = ("$", "kr", "\u00a5", "\uffe5")

# The currency each marketplace actually prices in. Only consulted when the
# listing's own text is ambiguous (above) — an explicit ISO code or a
# qualified symbol ("US $", "NZ$", "€") always wins.
_SITE_CURRENCY = {
    "Gumtree (AU)": "AUD", "Trade Me (NZ)": "NZD", "Ricardo": "CHF",
    "Mercado Libre (MX)": "MXN", "Gumtree (UK)": "GBP",
    "Blocket": "SEK", "Tradera": "SEK", "DBA.dk (DK)": "DKK",
    "Finn.no (NO)": "NOK", "Bland.is (IS)": "ISK",
    "Allegro (PL)": "PLN", "Avito (RU)": "RUB", "Buyee (JP)": "JPY",
    "Mercari JP": "JPY", "Yahoo Auctions JP": "JPY", "Taobao (CN)": "CNY",
    "Jófogás (HU)": "HUF", "Sahibinden (TR)": "TRY",
    "KupujemProdajem (RS)": "RSD", "Yad2 (IL)": "ILS",
    "GovDeals (US)": "USD", "ShopGoodwill (US)": "USD",
    "LiveAuctioneers": "USD",
    # Deliberately NOT mapped, because sellers there routinely quote in a
    # currency other than the country's own (a bare "$" usually means USD):
    # Kufar (BY), Delcampe, Etsy, Vinted, and the LPU Lock Bazaar.
    # euro-zone marketplaces
    "Catawiki": "EUR", "Kleinanzeigen": "EUR", "Leboncoin": "EUR",
    "Marktplaats": "EUR", "2dehands": "EUR", "Subito": "EUR",
    "Willhaben": "EUR", "Milanuncios (ES)": "EUR",
    "Wallapop (ES)": "EUR", "Tori.fi (FI)": "EUR", "Huuto.net (FI)": "EUR",
    "Osta.ee (EE)": "EUR", "SS.com (LV)": "EUR", "Skelbiu (LT)": "EUR",
    "DoneDeal (IE)": "EUR", "Maltapark (MT)": "EUR", "Bazaraki (CY)": "EUR",
    "Njuškalo (HR)": "EUR", "Bazoš (SK)": "EUR", "Bazoš (CZ)": "CZK",
}
# Parametrised site labels: "eBay (com.au)", "OLX (ro)" etc. carry their
# market in the suffix, so they're resolved by suffix instead of by name.
_EBAY_TLD_CURRENCY = {
    "": "USD", "co.uk": "GBP", "com.au": "AUD", "ca": "CAD", "ch": "CHF",
    "pl": "PLN", "de": "EUR", "fr": "EUR", "it": "EUR", "es": "EUR",
    "at": "EUR", "nl": "EUR", "ie": "EUR", "be": "EUR",
}
_OLX_TLD_CURRENCY = {
    "pl": "PLN", "ro": "RON", "bg": "BGN", "ua": "UAH", "pt": "EUR",
    "kz": "KZT", "uz": "UZS",
}

def _site_currency(site):
    """The currency a marketplace prices in, or "" when it's mixed/unknown
    (e.g. the LPU Lock Bazaar, where each seller sets their own)."""
    s = str(site or "").strip()
    if not s:
        return ""
    if s in _SITE_CURRENCY:
        return _SITE_CURRENCY[s]
    m = re.match(r"^eBay(?:\s*\(([^)]*)\))?$", s)
    if m:
        return _EBAY_TLD_CURRENCY.get((m.group(1) or "").lower(), "")
    m = re.match(r"^OLX\s*\(([^)]*)\)$", s)
    if m:
        return _OLX_TLD_CURRENCY.get(m.group(1).lower(), "")
    return ""

def _resolve_currency(price, currency, site):
    """The currency code to STORE for a listing. Trusts the listing's own
    text whenever it is unambiguous (an ISO code, or a qualified symbol like
    "US $" / "NZ$" / "€"), and only falls back to the marketplace's own
    currency when the text carries a bare "$"/"kr" or no currency at all.
    Returns the original `currency` unchanged when nothing better is known,
    so this can never make a listing's currency *less* accurate."""
    if not re.search(r"\d", str(price or "")):
        return currency or ""     # no price at all -> no currency to assign
                                  # (otherwise the results table would print a
                                  # bare "DKK" where it should say "unknown")
    text = f"{currency or ''} {price or ''}"
    up = " " + text.upper() + " "
    for code in _CUR_CODES:                       # explicit ISO code wins
        if re.search(r"(?<![A-Z])" + code + r"(?![A-Z])", up):
            return currency or ""
    for sym, _code in _CUR_SYMBOLS:               # qualified symbol wins
        if sym in text and sym not in _AMBIGUOUS_CUR_SYMBOLS:
            return currency or ""
    return _site_currency(site) or (currency or "")

# LPU Lock Bazaar (lpulocks.com) — community marketplace
BAZAAR_URL = "https://lpulocks.com/#/lockbazaar"
BAZAAR_DATA_URLS = [
    # Confirmed live feed (captured from the site's Network tab). This is a
    # dedicated data subdomain that serves plain JSON, so a normal HTTP client
    # can fetch it directly. This is the one the bazaar itself loads.
    "https://data.lpulocks.com/lockbazaar/lockBazaarData.json",
    # older/fallback guesses, kept in case the path ever changes
    "https://lpulocks.com/data/lockBazaarData.json",
    "https://raw.githubusercontent.com/Lockpickers-United/lock-trackers/main/src/data/lockBazaarData.json",
    "https://raw.githubusercontent.com/Lockpickers-United/lock-trackers/main/public/data/lockBazaarData.json",
]

# LPU DATA RULE (v7.0.1): Lock Hunter does not talk to lpubelts.com's database
# backend at all — LPU asked third-party tools to stop reading it, and every
# reader that once did (single-document, batch, query, collection listing,
# anonymous sign-in, config discovery) was removed from this file in v7.0.1.
# Member collections come ONLY from LPU's profile service (LPU_PROFILE_API +
# LPU_APP_TOKEN, further down). Please keep it that way.

# ---------------------------------------------------------------- storage

def ensure_dirs():
    os.makedirs(APP_DIR, exist_ok=True)
    os.makedirs(IMG_DIR, exist_ok=True)

def db():
    """Open a connection with the concurrency pragmas set. Schema creation and
    migration happen once via init_db() (called at startup), so this stays
    lightweight for the many times it's called during normal use."""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    # WAL + busy timeout let the background sync/import threads and the UI
    # touch the database concurrently without "database is locked" errors.
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.Error:
        pass
    return conn

def hide_listings(urls, conn=None):
    """'Never show again' for SPECIFIC listings: persist their canonical URLs
    so the results view and the export skip them from now on — including when
    a future scan finds the very same listing again (same canonical URL ->
    same row, still filtered). Only the exact listings given are hidden;
    other listings of the same lock are untouched. Returns how many were
    recorded. Undone only by clear_hidden() ("Clear all", Locks tab)."""
    urls = [_canon_listing_url(u) for u in urls if str(u or "").strip()]
    urls = [u for u in urls if u]
    if not urls:
        return 0
    own = conn is None
    if own:
        conn = db()
    try:
        now = datetime.datetime.now().isoformat(timespec="seconds")
        rows = []
        for u in urls:
            r = conn.execute(
                "SELECT lock_name,title,site FROM listings WHERE url=?",
                (u,)).fetchone()
            rows.append((u, (r[0] if r else "") or "", (r[1] if r else "") or "",
                         (r[2] if r else "") or "", now))
        conn.executemany(
            "INSERT OR REPLACE INTO hidden_listings"
            "(url,lock_name,title,site,hidden_at) VALUES(?,?,?,?,?)", rows)
        if own:
            conn.commit()
        return len(rows)
    finally:
        if own:
            conn.close()


def hidden_count(conn=None):
    """How many listings are currently 'Never show again'."""
    own = conn is None
    if own:
        conn = db()
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM hidden_listings").fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        if own:
            conn.close()


def clear_hidden(conn=None):
    """'Clear all' (Locks tab): forget every 'Never show again' so those
    listings appear in the results view and export again. Returns how many
    were cleared."""
    own = conn is None
    if own:
        conn = db()
    try:
        n = conn.execute("SELECT COUNT(*) FROM hidden_listings").fetchone()[0]
        conn.execute("DELETE FROM hidden_listings")
        if own:
            conn.commit()
        return n
    finally:
        if own:
            conn.close()


def init_db():
    """Create tables if missing and run one-time migrations. Safe to call more
    than once, but intended to run just once at startup."""
    conn = db()
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS listings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lock_name TEXT, title TEXT, price TEXT, currency TEXT,
            condition TEXT, site TEXT, url TEXT UNIQUE, location TEXT,
            shipping TEXT, notes TEXT, found_at TEXT)""")
        # Append-only history of every listing ever found. Unlike `listings`
        # (the CURRENT results table, wiped at the start of each search), this
        # never gets cleared by searches — it keeps first-seen rows for future
        # features, pruned only by size.
        conn.execute("""CREATE TABLE IF NOT EXISTS listing_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lock_name TEXT, title TEXT, price TEXT, currency TEXT,
            condition TEXT, site TEXT, url TEXT UNIQUE, location TEXT,
            shipping TEXT, notes TEXT, found_at TEXT)""")
        # 4.5.9: listings carry the seller's username where the source knows
        # it (currently only LPU Lock Bazaar rows) — used by the Excel export.
        for _tbl in ("listings", "listing_history"):
            _lcols = [r[1] for r in conn.execute(f"PRAGMA table_info({_tbl})")]
            if "seller" not in _lcols:
                conn.execute(f"ALTER TABLE {_tbl} ADD COLUMN seller TEXT")
        # 4.7.3: listings carry the listing's own image URL where the source
        # exposes it (Facebook, eBay) — used for result thumbnails on hover.
        for _tbl in ("listings", "listing_history"):
            _lcols = [r[1] for r in conn.execute(f"PRAGMA table_info({_tbl})")]
            if "image_url" not in _lcols:
                conn.execute(f"ALTER TABLE {_tbl} ADD COLUMN image_url TEXT")
        # 6.1.x: the listing's OWN posted date (ISO 'YYYY-MM-DD...') where the
        # source exposes it — powers the "Hide listings older than 6 months"
        # display filter. '' when the source doesn't publish a date (most do
        # not — notably eBay), in which case the row is always SHOWN.
        for _tbl in ("listings", "listing_history"):
            _lcols = [r[1] for r in conn.execute(f"PRAGMA table_info({_tbl})")]
            if "posted_at" not in _lcols:
                conn.execute(f"ALTER TABLE {_tbl} ADD COLUMN posted_at TEXT")
        # 5.0.2: per-listing ship-to verdict for the "ships to me" display
        # filter. '' = not checked yet, 'yes'/'no'/'unknown' after probing the
        # eBay listing page. Stored (not applied destructively) so the filter
        # can be toggled on/off after a scan without re-searching.
        _lcols = [r[1] for r in conn.execute("PRAGMA table_info(listings)")]
        if "shipto" not in _lcols:
            conn.execute("ALTER TABLE listings ADD COLUMN shipto TEXT")
        # 5.1.3: "Never show again" — specific listings the user permanently
        # dismissed (right-click in results). The listing itself stays in
        # `listings`/`listing_history`, so re-finds still dedupe and history
        # stays honest; it is only FILTERED from the results view and the
        # export, until "Clear all" on the Locks tab empties this table.
        conn.execute("""CREATE TABLE IF NOT EXISTS hidden_listings(
            url TEXT PRIMARY KEY, lock_name TEXT, title TEXT, site TEXT,
            hidden_at TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS searches(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lock_name TEXT, condition TEXT, exclude_pickup INTEGER,
            results INTEGER, started_at TEXT, finished_at TEXT, status TEXT)""")
        # Per-marketplace health, accumulated from ordinary searches. A site
        # whose HTML changes stops parsing silently — the sweep still
        # "succeeds" and the other sites still return hits — so this tracks
        # which sites keep coming back empty while the rest deliver.
        conn.execute("""CREATE TABLE IF NOT EXISTS site_health(
            site TEXT PRIMARY KEY, ok_count INTEGER DEFAULT 0,
            zero_streak INTEGER DEFAULT 0, last_ok_at TEXT,
            last_seen_at TEXT, notified INTEGER DEFAULT 0,
            sessions INTEGER DEFAULT 0)""")
        try:      # added after the table shipped
            _sh = [r[1] for r in conn.execute("PRAGMA table_info(site_health)")]
            if "sessions" not in _sh:
                conn.execute("ALTER TABLE site_health ADD COLUMN"
                             " sessions INTEGER DEFAULT 0")
        except sqlite3.Error:
            pass
        conn.execute("""CREATE TABLE IF NOT EXISTS locks(
            id TEXT PRIMARY KEY, name TEXT, belt TEXT,
            image_url TEXT, page_url TEXT, source TEXT, belt_full TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS my_collection(
            lock_id TEXT PRIMARY KEY, status TEXT)""")
        # Locks you're actively chasing. Deliberately a SEPARATE table rather
        # than another my_collection status, because priority is orthogonal —
        # a lock can be owned, wishlisted, neither, and still be a priority.
        conn.execute("""CREATE TABLE IF NOT EXISTS priority_locks(
            lock_id TEXT PRIMARY KEY, added_at TEXT)""")
        # Locks that aren't in the LPU catalog at all, typed in by hand on the
        # Locks tab. They exist ONLY as priorities — deliberately kept out of
        # the `locks` table so they can never skew "% of the catalog owned",
        # the belt counts, or the Search tab's lock list. Keyed on the FOLDED
        # name so "abloy 341" and "Abloy 341" are the same entry.
        conn.execute("""CREATE TABLE IF NOT EXISTS custom_locks(
            key TEXT PRIMARY KEY, name TEXT, added_at TEXT)""")
        # Every "how often have I seen this lock, and for how much?" query
        # filters listing_history by lock_name, and the Collection tab runs
        # one per wishlist lock — 250 full scans of ~25k rows on the UI
        # thread, ~410ms. With this index the whole pass is ~8ms.
        for ddl in (
                "CREATE INDEX IF NOT EXISTS ix_hist_lock"
                " ON listing_history(lock_name)",
                "CREATE INDEX IF NOT EXISTS ix_listings_lock"
                " ON listings(lock_name)",
                "CREATE INDEX IF NOT EXISTS ix_coll_status"
                " ON my_collection(status)",
                "CREATE INDEX IF NOT EXISTS ix_locks_name"
                " ON locks(name)"):
            try:
                conn.execute(ddl)
            except sqlite3.Error:
                pass
        # --- migration: older versions declared locks.name UNIQUE, which breaks
        # the LPU sync (the catalog legitimately repeats a name across belts).
        # If we detect that old schema, rebuild the table without the constraint.
        try:
            ddl = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='locks'"
            ).fetchone()
            # Match the constraint, not the word: a future column literally
            # named e.g. "unique_key" must not re-arm this rebuild.
            if ddl and re.search(r"\bUNIQUE\b", ddl[0] or "", re.I) \
                    and "PRIMARY KEY" in (ddl[0] or "").upper() \
                    and re.search(r"name\s+TEXT\s+UNIQUE", ddl[0] or "", re.I):
                have = [r[1] for r in conn.execute("PRAGMA table_info(locks)")]
                # Carry over EVERY column the old table had. Hard-coding six
                # of them silently reset belt_full (Black sub-tiers) and
                # owner_count (rarity stars) to NULL for the whole catalog.
                carry = [c for c in ("id", "name", "belt", "image_url",
                                     "page_url", "source", "belt_full",
                                     "owner_count") if c in have]
                types = {"owner_count": "INTEGER"}
                defs = ", ".join(
                    ("id TEXT PRIMARY KEY" if c == "id"
                     else f"{c} {types.get(c, 'TEXT')}") for c in carry)
                cols = ", ".join(carry)
                conn.executescript(f"""
                    PRAGMA foreign_keys=off;
                    BEGIN;
                    CREATE TABLE locks_new({defs});
                    INSERT OR IGNORE INTO locks_new({cols})
                        SELECT {cols} FROM locks;
                    DROP TABLE locks;
                    ALTER TABLE locks_new RENAME TO locks;
                    COMMIT;
                    PRAGMA foreign_keys=on;
                """)
                log("Migrated the locks table off the old UNIQUE(name) "
                    f"constraint, carrying {len(carry)} column(s).")
        except sqlite3.Error as e:
            log(f"locks-table migration skipped: {e}")
        # Add belt_full (full belt incl. Black sub-tier like "Black 3") if the
        # column doesn't exist yet. `belt` stays canonical ("Black") for
        # filters/colors; belt_full is populated on the next catalog sync.
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(locks)")]
            if "belt_full" not in cols:
                conn.execute("ALTER TABLE locks ADD COLUMN belt_full TEXT")
            # How many LPU collectors own this lock (from the belt explorer's
            # collectionStatsById dataset) — the "rarity" number. Filled on
            # catalog sync; NULL until then.
            if "owner_count" not in cols:
                conn.execute("ALTER TABLE locks ADD COLUMN owner_count INTEGER")
        except sqlite3.Error:
            pass
        conn.commit()
    finally:
        conn.close()

def log(msg):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    # Never let logging raise — many callers do self.q.put(("status", log(...)))
    # so a transient Windows file lock (antivirus/backup) or a missing dir must
    # not take down a worker or a status update. Best-effort write.
    try:
        ensure_dirs()
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    return line

_SEARCH_LOCKWORD_MEMO = {}      # lock_name -> bool; the answer is the same for
                                # every row of a lock, and this runs per row

_MODEL_NAME_RE = re.compile(r"\d")


def _title_is_the_named_lock(lock_name, title):
    """True when the title is, in substance, just this lock's catalogue name.

    Most real listings for a specific lock are terse — "Abloy Protec2 CY322",
    "Medeco Biaxial Original", "EVVA 3KS" — and say no lock word anywhere.
    Requiring one threw away the majority of genuine hits for any lock whose
    own name doesn't contain "lock"/"padlock"/"cylinder".

    Two conditions keep this from letting junk back in:
      * the name must be DISTINCTIVE — at least two words, with a model-number
        word among them (a digit) or a word long enough not to be a coincidence.
        A one-word catalogue name like "Bond" never qualifies.
      * the name must appear as a contiguous phrase, with at most three other
        words in the title. "Sol 2500 solar eclipse sunglasses" is stopped by
        the wrong-category veto, which runs before this is ever consulted.
    """
    nf, tf = _fold(lock_name), _fold(title)
    if not nf or not tf:
        return False
    parts = nf.split()
    if len(parts) < 2:
        return False
    if not any(_MODEL_NAME_RE.search(p) or len(p) >= 6 for p in parts):
        return False
    if f" {nf} " not in f" {tf} ":
        return False
    return len(tf.split()) - len(parts) <= 3


def _looks_like_lock_listing(lock_name, title, site):
    """The same test the 'Lock results only' display filter applies — the two
    are kept character-for-character equivalent (raw title to _is_key_blank,
    CSS-stripped title to _has_lock_context) so history and the screen can
    never disagree. Used to decide what earns a place in the PERMANENT price
    history (see _insert_listing_row)."""
    if str(site or "") == "LPU Lock Bazaar":
        return True                        # curated: always a real lock
    t = str(title or "")
    if _is_key_blank(t) or _is_parts_only(t):
        return False
    key = str(lock_name or "")
    has_word = _SEARCH_LOCKWORD_MEMO.get(key)
    if has_word is None:
        if len(_SEARCH_LOCKWORD_MEMO) > 4000:
            _SEARCH_LOCKWORD_MEMO.clear()
        has_word = _SEARCH_LOCKWORD_MEMO[key] = _search_has_lock_word(key)
    if has_word:
        return True
    clean = _strip_css_junk(t)
    if _has_lock_context(clean):
        return True
    # last chance: the title IS the lock's name (see above). Never reached for
    # a title the category veto has already rejected.
    return (not _wrong_product_category(clean)
            and _title_is_the_named_lock(key, clean))

# ------------------------------------------------- default listing location
# Most single-country marketplaces never print a location on their search
# cards, so the Location column sat empty for the bulk of results. For sites
# whose country is unambiguous, an empty location now falls back to the
# marketplace's home country. Fallback ONLY: a location the site actually
# provided is never overwritten (matters on eBay, where cross-border items
# state "from X" — an eBay card with NO location is a domestic listing, which
# is exactly what these defaults say). Keys are the EXACT `site` labels the
# probes emit; country names follow _COUNTRY_META's canonical spellings.
# Deliberately unmapped (sellers everywhere, no honest default): Catawiki,
# Delcampe, Etsy, Vinted, LiveAuctioneers. Facebook Marketplace and the LPU
# Lock Bazaar already carry real locations and never reach the fallback.
_SITE_DEFAULT_LOCATION = {
    # eBay: regional domain = that country; bare "eBay" is www.ebay.com,
    # where a card without a "from X" line is a United States listing.
    "eBay": "United States",
    "eBay (co.uk)": "United Kingdom", "eBay (de)": "Germany",
    "eBay (at)": "Austria", "eBay (ch)": "Switzerland",
    "eBay (it)": "Italy", "eBay (fr)": "France", "eBay (es)": "Spain",
    "eBay (nl)": "Netherlands", "eBay (com.au)": "Australia",
    # single-country marketplaces (labels verified against by_name /
    # _generic_probe call sites)
    "Leboncoin": "France", "Kleinanzeigen": "Germany",
    "Ricardo": "Switzerland", "Marktplaats": "Netherlands",
    "Tradera": "Sweden", "Blocket": "Sweden", "Subito": "Italy",
    "Willhaben": "Austria", "2dehands": "Belgium",
    "Buyee (JP)": "Japan", "Yahoo Auctions JP": "Japan", "Mercari JP": "Japan",
    "Tori.fi (FI)": "Finland", "Huuto.net (FI)": "Finland",
    "Gumtree (UK)": "United Kingdom", "Gumtree (AU)": "Australia",
    "Wallapop (ES)": "Spain", "Milanuncios (ES)": "Spain",
    "Finn.no (NO)": "Norway", "DBA.dk (DK)": "Denmark",
    "Bland.is (IS)": "Iceland", "DoneDeal (IE)": "Ireland",
    "ShopGoodwill (US)": "United States", "GovDeals (US)": "United States",
    "Yad2 (IL)": "Israel", "Avito (RU)": "Russia", "Taobao (CN)": "China",
    "Osta.ee (EE)": "Estonia", "SS.com (LV)": "Latvia",
    "Skelbiu (LT)": "Lithuania", "Kufar (BY)": "Belarus",
    "Bazoš (CZ)": "Czechia", "Bazoš (SK)": "Slovakia",
    "Jófogás (HU)": "Hungary", "Njuškalo (HR)": "Croatia",
    "KupujemProdajem (RS)": "Serbia", "Maltapark (MT)": "Malta",
    "Sahibinden (TR)": "Türkiye", "Bazaraki (CY)": "Cyprus",
    "Allegro (PL)": "Poland", "Mercado Libre (MX)": "Mexico",
    "Trade Me (NZ)": "New Zealand",
    # OLX: per-domain labels built in search_olx_direct
    "OLX (pl)": "Poland", "OLX (pt)": "Portugal", "OLX (ua)": "Ukraine",
    "OLX (ro)": "Romania", "OLX (bg)": "Bulgaria",
    "OLX (kz)": "Kazakhstan", "OLX (uz)": "Uzbekistan",
}

def _default_location(site, location):
    """The location to store for a listing: the one the site provided when
    present, else the marketplace's home country for unambiguous
    single-country sites, else ''."""
    loc = str(location or "").strip()
    if loc:
        return loc
    return _SITE_DEFAULT_LOCATION.get(str(site or "").strip(), "")


_POSTED_MONTHS = 6           # "older than 6 months" cutoff for the filter

def _norm_posted_at(val):
    """Normalize a source-supplied posted date to an ISO 'YYYY-MM-DD' prefix
    (string-comparable), or '' when there's nothing usable. Accepts ISO
    strings ('2025-08-18T23:50:00', '2025-08-18 23:50'), a bare date, or a
    unix epoch (int/float/numeric string). Anything unrecognised -> '' so the
    row is treated as unknown-age and always shown."""
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        try:
            return datetime.datetime.utcfromtimestamp(
                val / 1000 if val > 1e11 else val).date().isoformat()
        except Exception:
            return ""
    s = str(val).strip()
    if not s:
        return ""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:                 # reject impossible dates (e.g. "2025-13-45")
            datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return ""        # unparseable age -> treated as unknown -> shown
        return m.group(0)
    if re.fullmatch(r"\d{10,13}", s):            # epoch seconds or millis
        try:
            n = int(s)
            return datetime.datetime.utcfromtimestamp(
                n / 1000 if len(s) >= 13 else n).date().isoformat()
        except Exception:
            return ""
    return ""

def _posted_cutoff_iso(now=None):
    """The ISO date 6 months before `now`. Listings whose posted_at is a real
    date EARLIER than this are 'older than 6 months'."""
    now = now or datetime.datetime.now()
    month = now.month - _POSTED_MONTHS
    year = now.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    day = min(now.day, 28)       # clamp so Feb/short months never overflow
    return datetime.date(year, month, day).isoformat()

def _row_is_old(posted_at, cutoff_iso):
    """True only when we KNOW the listing's date AND it predates the cutoff.
    Unknown/'' posted_at -> False (always shown), per the display rule."""
    p = _norm_posted_at(posted_at)
    return bool(p) and p < cutoff_iso


def _insert_listing_row(conn, lock_name, it):
    """Insert one found listing into the current-results table (`listings`,
    wiped per search) and — only when it actually looks like a lock — into
    the append-only `listing_history` (never wiped by searches; keeps the
    first-seen row per url). Returns True if the row was NEW in `listings`
    (i.e. not an already-present url).

    Why history is filtered but `listings` is not: the results table's "Lock
    results only" box is a REVERSIBLE display toggle, so every candidate must
    stay in `listings` for the user to un-hide. History is different — it is
    permanent and it feeds the deal-score median, "Times seen" and "Typical
    price". Letting non-lock noise in there is what made a generic catalog
    name like "Bond" report 663 sightings and a meaningless typical price."""
    site = it.get("site", "")
    price = str(it.get("price", ""))
    ship = str(it.get("shipping", "unknown")).lower()
    # Resolve a bare "$"/"kr" against the marketplace's own currency before
    # storing, so every downstream consumer (USD column, price filter, deal
    # median, export) sees the right one.
    cur = _resolve_currency(price, it.get("currency", ""), site)
    vals = (lock_name, it.get("title", ""), price,
            cur, str(it.get("condition", "")).lower(),
            site, _canon_listing_url(it.get("url", "")),
            _default_location(site, it.get("location")),
            ship, it.get("notes", ""), str(it.get("seller", "") or ""),
            str(it.get("image", "") or ""),
            datetime.datetime.now().isoformat(timespec="seconds"),
            _norm_posted_at(it.get("posted_at", "")))
    before = conn.total_changes
    conn.execute(
        "INSERT OR IGNORE INTO listings(lock_name,title,price,currency,"
        "condition,site,url,location,shipping,notes,seller,image_url,found_at,"
        "posted_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
    is_new = conn.total_changes > before
    if _looks_like_lock_listing(lock_name, it.get("title", ""), site):
        try:
            conn.execute(
                "INSERT OR IGNORE INTO listing_history(lock_name,title,price,"
                "currency,condition,site,url,location,shipping,notes,seller,"
                "image_url,found_at,posted_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
        except sqlite3.Error:
            pass   # history is best-effort; never break live results for it
    return is_new

# --------------------------------------------------------- site health
# A marketplace parser reads HTML somebody else controls. When a site
# redesigns, the parser quietly returns nothing: the sweep still succeeds,
# other sites still deliver, and the only symptom is fewer results than there
# should be. These counters turn that silence into something visible, using
# the searches you already run instead of a separate check.
#
# The judgement is deliberately conservative — a site returning nothing is
# usually just "this lock isn't listed there":
#   * health is recorded ONCE PER SEARCH (a wishlist hunt over 255 locks
#     counts as one session, and a working site will surface something across
#     255 locks), never once per lock;
#   * a blank is only held against a site when the session was PRODUCTIVE —
#     at least _HEALTH_MIN_SITES other sites delivered — so a sweep for an
#     obscure lock that finds almost nothing anywhere blames nobody;
#   * a site must have delivered before (_HEALTH_MIN_OK) to be judged at all,
#     so a site that is simply never stocked is never flagged;
#   * one good result clears the streak instantly.
_HEALTH_MIN_OK = 4        # must have delivered this often historically
_HEALTH_ZERO_STREAK = 5   # …then come back empty this many big sweeps running
_HEALTH_MIN_SITES = 3     # a sweep only counts if this many sites delivered…
_HEALTH_MIN_FRAC = 0.35   # …and that's at least this share of the sites tried
_HEALTH_MIN_LOCKS = 20    # …and only a sweep of at least this many locks may
#                           hold a blank against a site (see below)
_HEALTH_MIN_RATE = 0.5    # a site is only judged if it normally delivers —
#                           it must have produced something in at least this
#                           share of the sweeps where it was judged


def record_site_health(probed, attempts=None, locks_searched=1, conn=None):
    """Fold one search session into the health counters. `probed` maps every
    site ATTEMPTED to how many listings it returned (0 included — that's the
    whole point); `attempts` maps it to how many locks it was actually asked
    about.

    A win always counts. A BLANK is only ever held against a site when all
    three of these hold, because "this lock isn't listed there" is by far the
    likeliest reason a site returns nothing:
      * the session swept at least _HEALTH_MIN_LOCKS locks — one search for
        one lock says nothing about the ~45 sites that didn't stock it, and
        this is what stops an ordinary search (or a cancelled hunt that got
        two locks in) from condemning the whole marketplace list;
      * the session was PRODUCTIVE — _HEALTH_MIN_SITES other sites delivered,
        so the sweep itself clearly worked;
      * the site was asked about enough locks itself — origin-specific probes
        like OLX (pt) only run for the handful of locks from that country, so
        they are never judged on that tiny sample.

    `sessions` counts the sweeps a site was judged in, and only a site that
    normally delivers (ok_count >= _HEALTH_MIN_RATE of them, see
    broken_sites) can ever be flagged. Without that, a small marketplace that
    genuinely stocks one of your locks perhaps once in six sweeps would be
    condemned within a month purely for being niche.
    Best-effort; never raises."""
    if not probed:
        return
    attempts = attempts or {}
    # "Productive" has to scale with how many sites were tried. A flat count
    # of 3 meant that during a partial network outage — where only eBay and a
    # couple of others got through — the sweep still looked productive and
    # every one of the other ~45 sites took a strike.
    hits = sum(1 for n in probed.values() if n > 0)
    productive = (hits >= _HEALTH_MIN_SITES
                  and hits >= _HEALTH_MIN_FRAC * len(probed))
    broad = locks_searched >= _HEALTH_MIN_LOCKS
    now = datetime.datetime.now().isoformat(timespec="seconds")
    own = conn is None
    try:
        if own:
            conn = db()
        for site, n in probed.items():
            if not site:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO site_health(site) VALUES(?)", (site,))
            if n > 0:
                # a win clears the streak AND re-arms the warning, so if this
                # site breaks again months from now you're told again
                conn.execute(
                    "UPDATE site_health SET ok_count=ok_count+1, zero_streak=0,"
                    " sessions=sessions+1, last_ok_at=?, last_seen_at=?,"
                    " notified=0 WHERE site=?", (now, now, site))
            elif (broad and productive
                    and attempts.get(site, 0) >= _HEALTH_MIN_LOCKS):
                conn.execute(
                    "UPDATE site_health SET zero_streak=zero_streak+1,"
                    " sessions=sessions+1, last_seen_at=? WHERE site=?",
                    (now, site))
            else:
                conn.execute(
                    "UPDATE site_health SET last_seen_at=? WHERE site=?",
                    (now, site))
        conn.commit()
    except sqlite3.Error:
        pass
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def broken_sites(conn=None):
    """Sites that used to deliver and have now come back empty for
    _HEALTH_ZERO_STREAK productive searches running. Returns {site: streak}."""
    own = conn is None
    try:
        if own:
            conn = db()
        return {r[0]: r[1] for r in conn.execute(
            "SELECT site, zero_streak FROM site_health"
            " WHERE ok_count>=? AND zero_streak>=?"
            " AND ok_count >= ? * MAX(sessions,1) ORDER BY site",
            (_HEALTH_MIN_OK, _HEALTH_ZERO_STREAK, _HEALTH_MIN_RATE))}
    except sqlite3.Error:
        return {}
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def take_newly_broken_sites():
    """Sites that have JUST crossed the threshold and haven't been reported
    yet. Marks them reported, so the warning appears once per breakage —
    not after every search."""
    try:
        conn = db()
    except sqlite3.Error:
        return []
    try:
        fresh = [r[0] for r in conn.execute(
            "SELECT site FROM site_health WHERE ok_count>=? AND zero_streak>=?"
            " AND ok_count >= ? * MAX(sessions,1)"
            " AND COALESCE(notified,0)=0 ORDER BY site",
            (_HEALTH_MIN_OK, _HEALTH_ZERO_STREAK, _HEALTH_MIN_RATE))]
        if fresh:
            conn.executemany("UPDATE site_health SET notified=1 WHERE site=?",
                             [(s,) for s in fresh])
            conn.commit()
        return fresh
    except sqlite3.Error:
        return []
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass


CUSTOM_ID_PREFIX = "custom:"


def custom_lock_rows(conn=None):
    """Hand-added locks as [(fold, name)], sorted by name. These are not in
    the LPU catalog and exist only on the priority list."""
    own = conn is None
    try:
        if own:
            conn = db()
        return [(r[0], r[1]) for r in conn.execute(
            "SELECT key, name FROM custom_locks ORDER BY name COLLATE NOCASE")
            if r[0] and r[1]]
    except sqlite3.Error as e:
        log(f"custom_lock_rows failed: {e}")
        return []
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def add_custom_lock(name):
    """Add a hand-typed lock to the priority list.

    Returns (outcome, detail):
      ("added", name)        — stored as a new custom priority
      ("exists", name)       — already on the custom list
      ("catalog", real_name) — the name IS in the LPU catalog, so the caller
                               should prioritise the real lock(s) instead of
                               inventing a duplicate; detail is the catalog
                               spelling and the caller gets the ids from
                               catalog_ids_for_name()
      ("empty", "")          — nothing usable was typed
      (None, "")             — the database refused the write
    """
    name = " ".join((name or "").split())[:120]
    # must contain something searchable — "!!!" or "---" is not a lock name.
    # str.isalnum() is Unicode-aware, so 南京錠 and МЕДЕКО pass.
    if not name or not any(ch.isalnum() for ch in name):
        return ("empty", "")
    key = _pkey(name)
    fold = _fold(name)
    try:
        conn = db()
    except sqlite3.Error as e:
        log(f"add_custom_lock could not open the database: {e}")
        return (None, "")
    try:
        # a name that IS in the catalog should prioritise the real lock
        for r in conn.execute("SELECT name FROM locks"):
            if r[0] and (_pkey(r[0]) == key or (fold and _fold(r[0]) == fold)):
                return ("catalog", r[0])
        row = conn.execute("SELECT name FROM custom_locks WHERE key=?",
                           (key,)).fetchone()
        if row:
            return ("exists", row[0])
        conn.execute(
            "INSERT INTO custom_locks(key, name, added_at) VALUES(?,?,?)",
            (key, name,
             datetime.datetime.now().isoformat(timespec="seconds")))
        conn.commit()
        return ("added", name)
    except sqlite3.Error as e:
        log(f"add_custom_lock failed: {e}")
        return (None, "")
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass


def reconcile_custom_locks(conn):
    """A hand-added lock that LPU has since catalogued stops being custom.

    Without this the two surfaces disagree forever: the Locks tab stars the
    real catalog row by id (so: no star) while the results table colours by
    name (so: blue). Worse, "not on LPU *yet*" is the whole point of the
    feature, and on a fresh install — before the first catalog sync — every
    typed name becomes a custom entry that would never heal.

    Called after a successful catalog write. Returns how many were promoted.
    """
    try:
        rows = list(conn.execute("SELECT key, name FROM custom_locks"))
        if not rows:
            return 0
        catalog = [(r[0], r[1]) for r in conn.execute(
            "SELECT id, name FROM locks") if r[0] and r[1]]
        by_key = {}
        for lid, nm in catalog:
            by_key.setdefault(_pkey(nm), []).append(lid)
            f = _fold(nm)
            if f:
                by_key.setdefault(f, []).append(lid)
        now = datetime.datetime.now().isoformat(timespec="seconds")
        promoted = 0
        for key, nm in rows:
            ids = by_key.get(key) or by_key.get(_fold(nm) or "\0") or []
            if not ids:
                continue
            conn.executemany(
                "INSERT OR IGNORE INTO priority_locks(lock_id, added_at)"
                " VALUES(?,?)", [(i, now) for i in ids])
            conn.execute("DELETE FROM custom_locks WHERE key=?", (key,))
            promoted += 1
        if promoted:
            conn.commit()
            log(f"{promoted} of your own lock entries are now in the LPU "
                f"catalog — promoted to real priority locks.")
        return promoted
    except sqlite3.Error as e:
        log(f"reconcile_custom_locks failed: {e}")
        return 0


def catalog_ids_for_name(name, conn=None):
    """Every catalog lock id whose name matches `name`. Returns None if the
    database could not be read, so callers can tell that apart from "no such
    lock" — they are very different things to report to the user."""
    key = _pkey(name)
    fold = _fold(name or "")
    own = conn is None
    try:
        if own:
            conn = db()
        return [r[0] for r in conn.execute("SELECT id, name FROM locks")
                if r[0] and r[1]
                and (_pkey(r[1]) == key or (fold and _fold(r[1]) == fold))]
    except sqlite3.Error as e:
        log(f"catalog_ids_for_name failed: {e}")
        return None
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def remove_custom_locks(keys, conn=None):
    """Delete hand-added locks outright. Un-prioritising one IS deleting it —
    a custom lock has no other purpose. Returns rows removed, None on error.
    Pass an open connection to make this part of a larger transaction."""
    keys = [k for k in keys if k]
    if not keys:
        return 0
    own = conn is None
    if own:
        try:
            conn = db()
        except sqlite3.Error as e:
            log(f"remove_custom_locks could not open the database: {e}")
            return None
    try:
        before = conn.total_changes
        conn.executemany("DELETE FROM custom_locks WHERE key=?",
                         [(k,) for k in keys])
        if own:
            conn.commit()
        return conn.total_changes - before
    except sqlite3.Error as e:
        log(f"remove_custom_locks failed: {e}")
        return None
    finally:
        if own:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def priority_lock_ids(conn=None):
    """The set of lock ids marked as a priority. Hand-added custom locks are
    included as synthetic 'custom:<folded name>' ids, so the Locks table, the
    right-click menu and the star all treat them like any other priority."""
    own = conn is None
    try:
        if own:
            conn = db()
        ids = {r[0] for r in conn.execute(
            "SELECT lock_id FROM priority_locks")}
        ids |= {CUSTOM_ID_PREFIX + f for f, _n in custom_lock_rows(conn)}
        return ids
    except sqlite3.Error:
        return set()
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def priority_lock_names(conn=None):
    """Priority locks as FOLDED names — results rows carry a lock_name, not an
    id, so highlighting and ordering match on the name. Returns None (not an
    empty set) if the database can't be read, so callers can tell "you have no
    priorities" apart from "I couldn't look" and avoid caching a failure."""
    own = conn is None
    try:
        if own:
            conn = db()
        raw = [r[0] for r in conn.execute(
            "SELECT l.name FROM priority_locks p"
            " JOIN locks l ON l.id = p.lock_id") if r[0]]
        raw += [n for _k, n in custom_lock_rows(conn)]
        # BOTH forms: _fold() for the accent-blind title matching the results
        # table has always used, and _pkey() so names that fold to nothing
        # (CJK, Cyrillic) still highlight. Empty folds are dropped — they
        # would match every other non-Latin lock.
        names = {_pkey(n) for n in raw}
        names |= {f for f in (_fold(n) for n in raw) if f}
        return names
    except sqlite3.Error as e:
        log(f"priority_lock_names failed: {e}")
        return None
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def _same_name_lock_ids(conn, ids):
    """Every catalog id that shares a NAME with one of `ids`.

    The LPU catalog legitimately repeats a name across belts, and stored
    listings carry a lock NAME, not an id — so marking one of a pair of
    same-named locks and not the other would make the Locks tab (which shows
    the star by id) and the results table (which colours by name) disagree.
    Marking by name keeps both surfaces telling the same story."""
    batch = list(ids)
    out = set(batch)
    try:
        # chunked: SQLite caps host parameters (999 on builds before 3.32)
        for i in range(0, len(batch), 400):
            part = batch[i:i + 400]
            qs = ",".join("?" * len(part))
            for r in conn.execute(
                    f"SELECT id FROM locks WHERE name IN"
                    f" (SELECT name FROM locks WHERE id IN ({qs}))", part):
                if r[0]:
                    out.add(r[0])
    except sqlite3.Error:
        pass          # fall back to exactly the ids we were handed
    return out


def set_priority_locks(lock_ids, on):
    """Mark (on=True) or unmark a batch of lock ids. Returns how many rows
    actually changed, or None if the write failed (which is NOT the same as
    "nothing needed changing").

    Synthetic 'custom:<fold>' ids are hand-added locks: they are always
    priorities, so marking one is a no-op and unmarking DELETES it."""
    ids = [i for i in lock_ids if i]
    if not ids:
        return 0
    customs = [i[len(CUSTOM_ID_PREFIX):] for i in ids
               if i.startswith(CUSTOM_ID_PREFIX)]
    ids = [i for i in ids if not i.startswith(CUSTOM_ID_PREFIX)]
    now = datetime.datetime.now().isoformat(timespec="seconds")
    try:
        conn = db()
    except sqlite3.Error as e:
        log(f"set_priority_locks could not open the database: {e}")
        return None
    try:
        # ONE transaction for both kinds. Deleting the custom locks first and
        # committing separately would destroy them and then report failure if
        # the second write went wrong.
        before = conn.total_changes
        if customs and not on:
            if remove_custom_locks(customs, conn) is None:
                return None
        if ids:
            ids = sorted(_same_name_lock_ids(conn, ids))
            if on:
                conn.executemany(
                    "INSERT OR IGNORE INTO priority_locks(lock_id, added_at)"
                    " VALUES(?,?)", [(i, now) for i in ids])
            else:
                conn.executemany("DELETE FROM priority_locks WHERE lock_id=?",
                                 [(i,) for i in ids])
        conn.commit()
        return conn.total_changes - before
    except sqlite3.Error as e:
        log(f"set_priority_locks failed: {e}")
        try:
            conn.rollback()   # nothing half-applied: custom deletes revert too
        except sqlite3.Error:
            pass
        return None
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass


def purge_junk_price_history(conn):
    """One-time cleanup of price history collected BEFORE non-lock listings
    were kept out of it. Without this, an upgrading user keeps seeing the old
    nonsense — a generic catalog name like "Bond" reporting 663 sightings and
    a typical price built from hair products and film posters — because the
    new filter only gates fresh inserts. Returns how many rows were removed."""
    try:
        rows = list(conn.execute(
            "SELECT id, lock_name, title, site FROM listing_history"))
    except sqlite3.Error:
        return 0
    junk = [(r[0],) for r in rows
            if not _looks_like_lock_listing(r[1], r[2], r[3])]
    if not junk:
        return 0
    try:
        conn.executemany("DELETE FROM listing_history WHERE id=?", junk)
        conn.commit()
    except sqlite3.Error:
        return 0
    return len(junk)

def _prune_listing_history(conn, keep=20000):
    """Cap the append-only history at `keep` newest rows (best-effort)."""
    try:
        conn.execute(
            "DELETE FROM listing_history WHERE id NOT IN"
            " (SELECT id FROM listing_history ORDER BY id DESC LIMIT ?)",
            (keep,))
    except sqlite3.Error:
        pass

CRASH_LOG_PATH = os.path.join(APP_DIR, "crash_log.txt")

def write_crash_log(exc_type, exc_value, exc_tb, where=""):
    """Append a full, copy-pasteable crash report to ~/.lockhunter/crash_log.txt
    and return its path. Best-effort: never raises. This matters because the
    built .exe runs with no console, so an unhandled error would otherwise
    vanish silently with nothing for the user to send back."""
    try:
        ensure_dirs()
        with open(CRASH_LOG_PATH, "a", encoding="utf-8") as f:
            f.write("=" * 64 + "\n")
            f.write("Lock Hunter crash report\n")
            f.write("Time:     "
                    + datetime.datetime.now().isoformat(timespec="seconds") + "\n")
            f.write(f"Version:  {VERSION}\n")
            try:
                f.write(f"Platform: {platform.platform()}\n")
                f.write(f"Python:   {platform.python_version()}\n")
            except Exception:
                pass
            if where:
                f.write(f"Where:    {where}\n")
            f.write("-" * 64 + "\n")
            traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
            f.write("\n")
        return CRASH_LOG_PATH
    except Exception:
        return None

def load_cfg():
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        # Do NOT quietly start from {} — the next save would overwrite a file
        # that still holds the user's API key and profile link with defaults.
        # Keep the damaged file so it can be recovered by hand, and say so.
        try:
            bad = CFG_PATH + ".corrupt"
            if os.path.exists(CFG_PATH) and not os.path.exists(bad):
                shutil.copyfile(CFG_PATH, bad)
                log(f"config.json is unreadable ({e}). A copy was kept as "
                    f"{os.path.basename(bad)}; starting from defaults.")
            else:
                log(f"config.json is unreadable ({e}); starting from defaults.")
        except Exception:
            pass
        return {}

_CFG_LOCK = threading.Lock()


def _write_json_atomic(path, payload):
    """Write JSON so a kill mid-write can never leave a half file.

    The app exits with os._exit(0), which kills daemon threads without
    unwinding — a plain open(path, "w") truncates first, so the side-files
    (wishlist baseline, owners cache, bazaar snapshot) could be found empty on
    the next launch and silently reset. Temp file + os.replace makes the swap
    atomic. Returns True on success."""
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp, path)
        return True
    except Exception as e:
        log(f"Could not save {os.path.basename(path)}: {e}")
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False

def save_cfg(cfg):
    # Atomic (temp file + os.replace) AND serialized. Config is written from
    # the UI thread on every toggle/sort/window-move and from the sync and
    # profile worker threads, so a shared temp path let two writers interleave
    # — one os.replace'd a file the other had already renamed away
    # (FileNotFoundError straight into a crash dialog), and json.dump could
    # walk a dict another thread was mutating.
    ensure_dirs()
    with _CFG_LOCK:
        snapshot = dict(cfg)
        tmp = f"{CFG_PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snapshot, f)
            os.replace(tmp, CFG_PATH)
        except OSError as e:
            log(f"Could not save settings: {e}")
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass

def _rotate_log(max_bytes=2_000_000, keep_bytes=1_000_000):
    """Cap the app log. lockhunter.log is append-only during a run; once at
    startup, if it has grown past `max_bytes`, keep only the newest
    `keep_bytes` (trimmed to a whole line) and drop the rest. The rewrite is
    atomic (temp file + os.replace), so a crash mid-rotation leaves the old
    log intact rather than a truncated one."""
    try:
        if os.path.getsize(LOG_PATH) <= max_bytes:
            return False
    except OSError:
        return False               # no log yet — nothing to rotate
    try:
        with open(LOG_PATH, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - keep_bytes))
            tail = f.read()
        nl = tail.find(b"\n")      # start at a whole line, not mid-line
        if nl != -1:
            tail = tail[nl + 1:]
        tmp = LOG_PATH + ".tmp"
        with open(tmp, "wb") as f:
            f.write(b"[log rotated \xe2\x80\x94 older entries trimmed]\n")
            f.write(tail)
        os.replace(tmp, LOG_PATH)
        return True
    except OSError:
        return False               # a locked/unreadable log is never fatal

def _prune_image_cache(max_bytes=200_000_000, min_age_s=3600):
    """Cap the thumbnail cache. The images/ folder only ever grows (every
    thumbnail previewed is cached forever), so once at startup delete the
    OLDEST files until the folder is back under `max_bytes`. Files newer than
    `min_age_s` are never deleted — that also protects any download in
    progress. Returns how many files were removed."""
    try:
        entries = list(os.scandir(IMG_DIR))
    except OSError:
        return 0                   # cache dir missing — nothing to prune
    now = time.time()
    total = 0
    deletable = []                 # (mtime, size, path) — old files only
    for e in entries:
        try:
            if not e.is_file(follow_symlinks=False):
                continue
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        total += st.st_size
        if now - st.st_mtime > min_age_s:
            deletable.append((st.st_mtime, st.st_size, e.path))
    if total <= max_bytes:
        return 0
    deletable.sort()               # oldest first
    removed = 0
    for mt, sz, path in deletable:
        if total <= max_bytes:
            break
        try:
            # Re-stat right before deleting: if the file was re-downloaded
            # since the scan (fresh mtime), it's in use — leave it alone.
            st2 = os.stat(path)
            if st2.st_mtime != mt or time.time() - st2.st_mtime <= min_age_s:
                continue
            os.remove(path)
            total -= sz
            removed += 1
        except OSError:
            pass                   # a file in use just stays; try next time
    return removed

# ---------------------------------------------------------------- LPU sync

CANONICAL_BELTS = ["White", "Yellow", "Orange", "Green", "Blue", "Purple",
                   "Brown", "Red", "Black", "Unranked"]

# Rank for sorting by belt colour: White, Yellow, Orange, Green, Blue, Purple,
# Brown, Red, Black, then Unranked/unknown last.
BELT_RANK = {b: i for i, b in enumerate(CANONICAL_BELTS)}

# Authoritative LPU belt colours, copied verbatim from the belt-explorer source
# (lpu-belt-explorer/src/data/belts.js) so the Collection dashboard matches
# lpubelts.com exactly. `line` is the accent LPU draws on the black/unranked
# belts. Used for the belt swatches and progress bars.
_BELT_COLORS = {
    "White":  "#eeeeee", "Yellow": "#dcdc1f", "Orange": "#e16936",
    "Green":  "#34732f", "Blue":   "#3e71bd", "Purple": "#9f21e5",
    "Brown":  "#9d6837", "Red":    "#c52323", "Black":  "#000000",
    "Unranked": "#000000",
}
_UNRANKED_GREY = "#8b939b"

def _belt_swatch_color(belt):
    """Fill colour for a belt swatch (the true LPU belt colour). Unranked has
    no belt colour of its own — grey, so it can't be mistaken for Black."""
    if belt == "Unranked":
        return _UNRANKED_GREY
    return _BELT_COLORS.get(belt, "#555a60")

def _belt_bar_color(belt):
    """Fill colour for a belt's progress bar. Black stays TRUE black — the bar
    painter overlays a white-dot pattern so it reads on the dark UI (see
    _build_belt_row). Unranked is grey."""
    if belt == "Unranked":
        return _UNRANKED_GREY
    return _BELT_COLORS.get(belt, "#555a60")

def _belt_rank(belt):
    """Sort rank for a belt label. Handles Black sub-tiers ('Black 3' -> Black)
    and unknown/blank belts (sorted last)."""
    if not belt:
        return 99
    first = belt.split()[0]            # "Black 3" -> "Black"
    return BELT_RANK.get(first, BELT_RANK.get(belt, 99))

def _canonical_belt(raw):
    """Map a raw belt header from lpubelts.com to one of the ten canonical
    belt colors. 'Black 1'..'Black 5' all fold into 'Black'; Project / Tier /
    Dan / Hall of Fame tiers (which sit past Black) fold into 'Unranked'."""
    raw = (raw or "").strip()
    low = raw.lower()
    if low.startswith("black"):
        return "Black"
    for b in CANONICAL_BELTS:
        if low == b.lower():
            return b
    # Project/Tier/Dan/Dan Points/Hall of Fame and anything else -> Unranked
    return "Unranked"

def _disp_belt(belt, belt_full):
    """Belt label for DISPLAYING a lock: the specific Black sub-tier
    ('Black 3') when we have it, otherwise the plain canonical belt. Belt
    FILTERS still use the canonical belt ('Black' matches Black 1..5); this is
    only for what the user sees when locks are listed."""
    return belt_full if (belt == "Black" and belt_full) else (belt or "")

def _rarity_stars(owner_count):
    """Rarity as stars, over 'how many LPU collectors own it' (user-defined
    bands): 5 stars = Extremely Rare (0-5 owners), 4 = Very Rare (6-15),
    3 = Rare (16-25), 2 = Common (26-35), 1 star = Very Common (36+).
    Locks absent from the stats dataset count as 0 owners."""
    n = 0 if owner_count is None else int(owner_count)
    if n <= 5:
        stars = 5
    elif n <= 15:
        stars = 4
    elif n <= 25:
        stars = 3
    elif n <= 35:
        stars = 2
    else:
        stars = 1
    return "\u2605" * stars


def _compare_display_row(lid, info, side):
    """One Compare-tab row (name, belt, page_url, side), or None to HIDE it.

    `info` maps catalog id -> (name, belt, belt_full, page_url). When the id
    ISN'T in the local catalog — a lock LPU has retired, or a track this build
    doesn't sync (safe/challenge locks) — we can't name it, so per Ferf's
    request such rows are DROPPED entirely (returns None) rather than shown as
    a bare "(not in your catalog · <id>)" line. The group counts, the trade
    summary and the export all follow, because they're all derived from the
    surviving rows."""
    hit = info.get(lid)
    if not hit:
        return None
    name, belt, belt_full, page = hit
    return (name or lid, _disp_belt(belt, belt_full) or "—",
            page or "", side)


def _lock_id_from_page(url):
    """Pull the LPU lock id (hex) out of a .../locks/<id>.html page URL."""
    m = re.search(r"/locks/([0-9a-fA-F]{6,10})\.html", url or "")
    return m.group(1) if m else None

# The LPU Belt Explorer's own machine-readable dataset (the exact data the
# site is built from): one JSON entry per lock with id, belt (incl. "Black 1"
# sub-tiers), structured make/model pairs, and photo URLs. Richer and far less
# brittle than parsing the rendered all-locks HTML page.
LPU_DATASET_URLS = [
    "https://raw.githubusercontent.com/Lockpickers-United/lpu-belt-explorer/main/src/data/data.json",
    "https://raw.githubusercontent.com/Lockpickers-United/lpu-belt-explorer/master/src/data/data.json",
]
# {lock id: number of LPU collectors who own it} — the "rarity" numbers.
LPU_OWNERCOUNT_URLS = [
    "https://raw.githubusercontent.com/Lockpickers-United/lpu-belt-explorer/main/src/data/collectionStatsById.json",
    "https://raw.githubusercontent.com/Lockpickers-United/lpu-belt-explorer/master/src/data/collectionStatsById.json",
]

def _lpu_slug(text):
    """Rebuild lpubelts.com's ?name= URL slug from a lock's first make+model.
    Verified against the live all-locks page: ASCII letters/digits are kept,
    spaces and '/' become '_', and EVERYTHING else (hyphens, '+', quotes,
    parens, accents like u-umlaut) is dropped. E.g. 'Mul-T-Lock MT5+' ->
    'MulTLock_MT5', 'ABUS 45/30' -> 'ABUS_45_30', 'American Lock 1100 /
    A1100' -> 'American_Lock_1100___A1100'."""
    out = []
    for ch in text or "":
        if ch.isascii() and ch.isalnum():
            out.append(ch)
        elif ch in (" ", "/"):
            out.append("_")
        # anything else: dropped
    return "".join(out)

# Below this many rows in an authoritative sync, DON'T prune — a valid-JSON-
# but-truncated response must never be able to wipe the catalog. The real
# catalog has been 900+ for a long time; 500 is a safe floor well under it.
_CATALOG_PRUNE_FLOOR = 500


def _upsert_catalog_rows(rows, prune=False):
    """Write catalog rows into the locks table. Each row is
    (id, name, belt, belt_full, page_url, image_url, owner_count); image_url
    and owner_count may be None, in which case any existing value is KEPT
    (COALESCE) so the HTML fallback can't wipe dataset-provided extras.

    prune=True (only the authoritative dataset sync passes it): after writing,
    REMOVE any source='lpu' lock whose id is no longer in the dataset — so
    locks LPU has retired don't linger forever and inflate the catalog count
    / the "% owned" denominator. Guarded by _CATALOG_PRUNE_FLOOR so a
    truncated fetch can't delete a healthy catalog. Custom locks live in a
    separate table and are never touched."""
    conn = db()
    n = 0
    new_ids = []
    try:
        conn.execute("BEGIN")
        for lid, name, belt, belt_full, page, img, cnt in rows:
            conn.execute(
                "INSERT INTO locks(id,name,belt,belt_full,image_url,page_url,"
                "source,owner_count) VALUES(?,?,?,?,?,?,?,?)"
                " ON CONFLICT(id) DO UPDATE SET"
                " name=excluded.name, belt=excluded.belt,"
                " belt_full=excluded.belt_full, page_url=excluded.page_url,"
                " image_url=COALESCE(excluded.image_url, locks.image_url),"
                " owner_count=COALESCE(excluded.owner_count, locks.owner_count)",
                (lid, name, belt, belt_full, img, page, "lpu", cnt))
            new_ids.append(lid)
            n += 1
        conn.commit()
        # Prune retired LPU locks (authoritative sync only, above the floor).
        # Uses a temp table rather than a giant NOT IN (...) so it can't hit
        # SQLite's bound-parameter limit at 900+ ids. The floor is checked on
        # DISTINCT ids so even a degenerate feed full of duplicate ids can't
        # slip under it and over-prune.
        if prune and len(set(new_ids)) >= _CATALOG_PRUNE_FLOOR:
            try:
                conn.execute("CREATE TEMP TABLE IF NOT EXISTS _sync_ids"
                             "(id TEXT PRIMARY KEY)")
                conn.execute("DELETE FROM _sync_ids")
                conn.executemany("INSERT OR IGNORE INTO _sync_ids(id) VALUES(?)",
                                 [(i,) for i in new_ids])
                cur = conn.execute(
                    "DELETE FROM locks WHERE source='lpu' AND id NOT IN"
                    " (SELECT id FROM _sync_ids)")
                removed = cur.rowcount if cur.rowcount is not None else 0
                conn.execute("DROP TABLE IF EXISTS _sync_ids")
                conn.commit()
                if removed:
                    log(f"Catalog sync: pruned {removed} lock(s) LPU has "
                        f"retired (kept {n}).")
            except sqlite3.Error as e:
                log(f"Catalog prune skipped (non-fatal): {e}")
        # Drop priority flags whose catalog lock no longer exists (now also
        # catches any just-pruned ghosts). Only safe AFTER a catalog write that
        # loaded rows — on an empty locks table this would wipe every priority.
        if n:
            try:
                conn.execute("DELETE FROM priority_locks WHERE lock_id NOT IN"
                             " (SELECT id FROM locks)")
                conn.commit()
            except sqlite3.Error:
                pass
            reconcile_custom_locks(conn)
    finally:
        conn.close()
    return n

def _sync_from_lpu_dataset(status_cb):
    """PRIMARY catalog source: the belt explorer's data.json. Returns
    (count, source_url); raises on any failure so the caller can fall back to
    the all-locks HTML page."""
    status_cb("Downloading the LPU catalog (belt-explorer dataset)...")
    data, used = None, None
    last_err = None
    for u in LPU_DATASET_URLS:
        try:
            r = requests.get(u, timeout=60,
                             headers={"User-Agent": "LockHunter/1.0"})
            if r.status_code == 200:
                data = r.json()
                used = u
                break
            last_err = f"HTTP {r.status_code}"
        except Exception as ex:
            last_err = str(ex)
    if not isinstance(data, list) or len(data) < 100:
        raise RuntimeError(last_err or "dataset empty/unexpected")
    # rarity numbers are a nice-to-have: never fail the sync over them
    counts = {}
    for u in LPU_OWNERCOUNT_URLS:
        try:
            r = requests.get(u, timeout=30,
                             headers={"User-Agent": "LockHunter/1.0"})
            if r.status_code == 200 and isinstance(r.json(), dict):
                counts = {str(k): int(v) for k, v in r.json().items()
                          if isinstance(v, (int, float))}
                break
        except Exception:
            pass
    rows = []
    for e in data:
        if not isinstance(e, dict):
            continue
        lid = str(e.get("id") or "").strip()
        mms = e.get("makeModels") or []
        parts = []
        for mm in mms:
            if isinstance(mm, dict):
                t = f'{(mm.get("make") or "").strip()} ' \
                    f'{(mm.get("model") or "").strip()}'.strip()
                if t:
                    parts.append(re.sub(r"\s+", " ", t))
        name = " / ".join(parts)
        if not lid or not name:
            continue
        raw_belt = str(e.get("belt") or "").strip()
        belt = _canonical_belt(raw_belt)
        belt_full = raw_belt if belt == "Black" else belt
        page = (f"https://lpubelts.com/locks/{lid}.html"
                f"?name={_lpu_slug(parts[0])}")
        img = None
        media = e.get("media") or []
        if media and isinstance(media[0], dict):
            img = (media[0].get("thumbnailUrl")
                   or media[0].get("fullSizeUrl") or None)
            if img and not str(img).startswith("http"):
                img = None
        rows.append((lid, name, belt, belt_full, page, img, counts.get(lid)))
    if len(rows) < 100:
        raise RuntimeError("dataset parsed but yielded too few locks")
    # This is the authoritative full list — prune locks LPU has retired so
    # the catalog count can't drift upward forever.
    n = _upsert_catalog_rows(rows, prune=True)
    status_cb(f"Catalog dataset loaded: {n} locks "
              f"({sum(1 for r in rows if r[6] is not None)} with collector "
              f"counts).")
    return n, used

def sync_lpu_catalog(status_cb):
    """Refresh the lock catalog. Tries the belt explorer's own JSON dataset
    first (richer: exact Black sub-tiers, photos, collector counts); if that
    can't be fetched or parsed, falls back to scraping the all-locks HTML
    page exactly as before. Returns (count, source_url)."""
    try:
        return _sync_from_lpu_dataset(status_cb)
    except Exception as ex:
        status_cb(f"Belt-explorer dataset unavailable ({ex}) — falling back "
                  f"to the all-locks page...")
        return _sync_from_alllocks_html(status_cb)

def _sync_from_alllocks_html(status_cb):
    """FALLBACK catalog source: parse the LPU Belt Explorer 'all locks' page —
    a stable, public HTML index listing every lock grouped by belt, with name
    + page URL. Used when the richer belt-explorer dataset (see
    sync_lpu_catalog) can't be fetched. Belt page URLs also yield the lock id,
    and each lock's photo is loaded lazily later from its own page.
    Returns (count, source_url)."""
    url = "https://lpubelts.com/locks/all-locks.html"
    status_cb("Downloading LPU catalog (all-locks index)...")
    r = requests.get(url, timeout=60, headers={"User-Agent": "LockHunter/1.0"})
    if r.status_code != 200:
        raise RuntimeError(f"LPU sync failed: all-locks.html -> HTTP {r.status_code}")
    # Decode the raw bytes as UTF-8 ourselves: if the server omits a charset
    # header, the HTTP library falls back to Latin-1 and mangles accents
    # (é -> Ã©). errors="replace" keeps parsing alive on any stray byte.
    text = r.content.decode("utf-8", errors="replace")
    # Current belt as we walk down the page; headers look like "## Purple Belt"
    # or in raw HTML <h2>Purple Belt</h2>. Lock lines are links to
    # /locks/<id>.html?name=<Name>.
    belt = ""
    belt_full = ""
    rows = []
    # Real belt section headers are exactly like "## White Belt", "## Black 5
    # Belt", "## Unranked Belt" — the belt word is the LAST word on the line.
    # We must NOT match the page title "# LPU Belt Explorer - All Locks"
    # (which contains the word "Belt" mid-line). So we anchor on end-of-line
    # and restrict to the known belt vocabulary.
    belt_words = (r"White|Yellow|Orange|Green|Blue|Purple|Brown|Red|Black|"
                  r"Unranked|Project|Tier|Dan|Dan Points|Hall of Fame")
    header_re = re.compile(
        r"^\s*#{1,6}\s*((?:" + belt_words + r")(?:\s+\d+)?(?:\s+Points\s+\d+)?)"
        r"\s+Belt\s*$"
        r"|<h[1-6][^>]*>\s*((?:" + belt_words + r")(?:\s+\d+)?)\s+Belt\s*</h[1-6]>")
    link_re = re.compile(
        r'https?://lpubelts\.com/locks/([0-9a-fA-F]{6,10})\.html\?name=([^\s"\')<]+)')
    for line in re.split(r"[\r\n]+", text):
        hm = header_re.search(line)
        if hm:
            raw_belt = (hm.group(1) or hm.group(2) or "").strip()
            belt = _canonical_belt(raw_belt)
            # keep the full belt (incl. "Black 1".."Black 5") for display;
            # for non-black belts this equals the canonical belt.
            belt_full = raw_belt if belt == "Black" else belt
            continue
        for lm in link_re.finditer(line):
            lid, raw_name = lm.group(1), lm.group(2)
            # Prefer the human link text: markdown [Name](url) first, then
            # HTML anchor text >Name</a>. Only fall back to the URL slug —
            # percent-DEcoded, so S%C3%A9mag comes back as Sémag, not junk.
            disp = re.search(r'\[([^\]]+)\]\(\s*' + re.escape(lm.group(0)), line)
            if not disp:
                disp = re.search(re.escape(lm.group(0)) +
                                 r'[^>]*>\s*([^<]+?)\s*</a>', line)
            if disp:
                name = disp.group(1)
            else:
                name = urllib.parse.unquote(raw_name).replace("_", " ")
            import html as _htmlmod
            name = _htmlmod.unescape(name)   # &eacute; / &#233; -> é
            name = re.sub(r"\s+", " ", name).strip()
            page = lm.group(0)
            rows.append((lid, name, belt, belt_full, page))
    if not rows:
        raise RuntimeError("LPU sync failed: no locks parsed from all-locks.html")
    # image_url / owner_count stay untouched (COALESCE) — the HTML page has
    # neither, and we must not wipe values a dataset sync already stored.
    n = _upsert_catalog_rows(
        [(lid, name, belt, belt_full, page, None, None)
         for lid, name, belt, belt_full, page in rows])
    return n, url

def fetch_lock_image(page_url, status_cb=lambda s: None):
    """Pull a lock's photo URL from its own LPU page (og:image / Flickr),
    cache it into the locks table, and return it. Called lazily on select."""
    try:
        r = requests.get(page_url, timeout=30, headers={"User-Agent": "LockHunter/1.0"})
        if r.status_code != 200:
            return None
        html = r.text
        m = (re.search(r'og:image["\']?\s*content=["\']([^"\']+)', html)
             or re.search(r'content=["\']([^"\']+)["\'][^>]*og:image', html)
             or re.search(r'(https://live\.staticflickr\.com/[^\s"\')<]+)', html))
        if not m:
            return None
        img = m.group(1)
        if "LPU-f691d3fe" in img or "/assets/" in img:
            return None  # site logo, not a lock photo
        conn = db()
        try:
            conn.execute("UPDATE locks SET image_url=? WHERE page_url=?", (img, page_url))
            conn.commit()
        finally:
            conn.close()
        return img
    except Exception as ex:
        status_cb(f"Image fetch failed: {ex}")
        return None

# ---------------------------------------------------------------- Lock Bazaar

_bazaar_cache = {"data": None, "at": None, "url": None}

def _discover_bazaar_feed():
    """Find the Lock Bazaar data file URL by scraping lpulocks.com's built JS
    for a bazaar/*.json (or similar) reference. Returns a list of candidate
    URLs. Uses a browser User-Agent since the site blocks non-browser agents."""
    found = []
    ua = {"User-Agent": _BROWSER_UA,
          "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    try:
        html = requests.get("https://lpulocks.com", headers=ua, timeout=30).text
        # Vite build references its JS as /assets/*.js and often src=/src/*.jsx
        js = re.findall(r'(?:src|href)=[\'"]([^\'"]+\.js)[\'"]', html)
        js += re.findall(r'[\'"](/assets/[^\'"]+\.js)[\'"]', html)
        seen = set()
        for ju in js[:20]:
            full = ju if ju.startswith("http") else "https://lpulocks.com/" + ju.lstrip("/")
            if full in seen:
                continue
            seen.add(full)
            try:
                txt = requests.get(full, headers=ua, timeout=30).text
            except Exception:
                continue
            # any .json path that looks like bazaar/listing data
            for m in re.finditer(
                    r'["\']([^"\']*(?:bazaar|listing|marketplace|forsale|data)[^"\']*\.json)["\']',
                    txt, re.I):
                path = m.group(1)
                url = path if path.startswith("http") else "https://lpulocks.com/" + path.lstrip("/")
                if url not in found:
                    found.append(url)
    except Exception:
        pass
    return found

def _bazaar_dataset(status_cb):
    """Download (and briefly cache) the Lock Bazaar dataset. Returns list|None.
    Tries the known URLs first, then any URL discovered from the live site."""
    now = datetime.datetime.now()
    if _bazaar_cache["data"] is not None and _bazaar_cache["at"] and (
            (now - _bazaar_cache["at"]).total_seconds() < 600):
        return _bazaar_cache["data"]
    ua = {"User-Agent": _BROWSER_UA, "Accept": "application/json,*/*;q=0.8"}

    def _try(urls):
        for url in urls:
            data = _bazaar_fetch_one(url, ua, status_cb, now)
            if data is not None:
                return data
        return None

    # Known URLs FIRST — the confirmed data.lpulocks.com feed is normally a
    # single instant request. Only if every known URL fails do we fall back to
    # _discover_bazaar_feed(), which scrapes the site's JS bundles (~20 extra
    # HTTP requests). Running discovery eagerly was the reason "Top Bazaar
    # sellers" felt slow even when the known feed was up.
    data = _try(BAZAAR_DATA_URLS)
    if data is not None:
        return data
    status_cb("Known Bazaar feed URLs didn't respond — discovering from the site…")
    return _try(_discover_bazaar_feed())


def _bazaar_fetch_one(url, ua, status_cb, now):
    """Fetch + parse a single Bazaar feed URL. Returns the listing list on
    success (and fills the module cache), else None. Never raises."""
    try:
        status_cb(f"Checking Lock Bazaar feed: {url}")
        r = requests.get(url, headers=ua, timeout=45)
        if r.status_code != 200:
            return None
        data = r.json()
        if isinstance(data, dict):
            # Field names VERIFIED against the lock-trackers generator
            # (lpulocks-node/src/getLockbazaarListings.js):
            #   validListings = FLAT per-listing rows carrying
            #     name (= seller username), sellerId (= LPU profile id),
            #     make, model, belt, price, url, available, listingType…
            #   allEntries    = per-LOCK groups whose seller rows sit in a
            #     nested `listings` list keyed sellerName.
            # Prefer validListings — it is exactly the flat shape every
            # matcher here expects. (The old order looked for a
            # non-existent `listings` key and then flattened allEntries
            # WITHOUT descending into its nested seller rows, which is
            # why ★ for-sale sellers never showed up.)
            if isinstance(data.get("validListings"), list) and data["validListings"]:
                data = data["validListings"]
            elif isinstance(data.get("listings"), list) and data["listings"]:
                data = data["listings"]
            elif isinstance(data.get("allEntries"), list) and data["allEntries"]:
                data = _flatten_bazaar_entries(data["allEntries"])
            else:
                for k in ("entries", "data", "locks", "lots", "items"):
                    if isinstance(data.get(k), list):
                        data = data[k]
                        break
        if isinstance(data, list):
            # non-lock listings (tools, gift certificates) must not be
            # token-matched against lock names
            data = [e for e in data
                    if not (isinstance(e, dict) and
                            str(e.get("listingType") or "").strip()
                            in ("Tools", "Gift Certificate"))]
        if isinstance(data, list) and data:
            _bazaar_cache.update(data=data, at=now, url=url)
            try:
                k0 = sorted((data[0] or {}).keys())[:8]
                log(f"Bazaar feed loaded: {len(data)} listings from "
                    f"{url} (row keys: {', '.join(map(str, k0))}...)")
            except Exception:
                pass
            return data
        return None
    except Exception:
        return None

def _flatten_bazaar_entries(entries):
    """Flatten `allEntries` (per-LOCK groups) into flat per-seller rows.
    VERIFIED shape: each entry has `belt`, a `makeModels` list, and a nested
    `listings` list whose rows carry the seller as `sellerName` plus
    price/url/condition. Older/simpler shapes (seller at entry level) are
    kept as a fallback."""
    out = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        belt = e.get("belt", "")
        mms = e.get("makeModels") if isinstance(e.get("makeModels"), list) else []
        nested = e.get("listings")
        if isinstance(nested, list) and nested:
            for L in nested:
                if not isinstance(L, dict):
                    continue
                base = {"belt": L.get("belt") or belt,
                        # carry the lock id so id-based matching
                        # (bazaar_entries_for_lock_id / _bz_lock_id) still works
                        # on this fallback feed shape, not just validListings.
                        "id": L.get("id") or e.get("id", ""),
                        "lpubeltsName": (L.get("lpubeltsName")
                                         or e.get("lpubeltsName", "")),
                        "name": (L.get("sellerName") or L.get("name") or ""),
                        "sellerId": L.get("sellerId", ""),
                        "price": L.get("price", ""),
                        "url": L.get("url", ""),
                        "condition": L.get("condition", ""),
                        "country": L.get("country", ""),
                        "available": L.get("available", ""),
                        "listingType": L.get("listingType", ""),
                        "rowNum": L.get("rowNum", "")}
                if L.get("make") or L.get("model"):
                    out.append(dict(base, make=L.get("make", ""),
                                    model=L.get("model", "")))
                elif mms:
                    for mm in mms:
                        if isinstance(mm, dict):
                            out.append(dict(base, make=mm.get("make", ""),
                                            model=mm.get("model", "")))
                else:
                    out.append(dict(base, make=e.get("make", ""),
                                    model=e.get("model", "")))
            continue
        if mms:
            for mm in mms:
                if isinstance(mm, dict):
                    out.append({"make": mm.get("make", ""),
                                "model": mm.get("model", ""),
                                "belt": belt,
                                "id": e.get("id", ""),
                                "lpubeltsName": e.get("lpubeltsName", ""),
                                "url": e.get("url", ""),
                                "price": e.get("price", ""),
                                "condition": e.get("condition", ""),
                                "country": e.get("country", ""),
                                "sellerId": e.get("sellerId", ""),
                                "name": (e.get("sellerName")
                                         or e.get("name", ""))})
        else:
            out.append(e)
    return out

def search_bazaar_direct(lock_name, status_cb, belt=""):
    """Match a lock against the live LPU Lock Bazaar feed. Returns a list of
    listing dicts (in the same shape as the AI results), or None if the feed
    is unreachable.

    Production feed rows (validListings) carry the lock as sheetMake +
    sheetModel plus the canonical lpubeltsName, the seller as sellerName, the
    belt as lockBelt, and the LPU lock id inside `id` - all read through the
    _bz_* helpers.
    """
    data = _bazaar_dataset(status_cb)
    if data is None:
        return None
    # tokens from the searched lock name (drop 1-2 char noise)
    tokens = _lock_tokens(lock_name)
    belt_l = (belt or "").strip().lower()
    out = []
    for e in data:
        if not isinstance(e, dict):
            continue
        make = _bz_make(e)
        model = _bz_model(e)
        lock_text = _fold(f"{make} {model} {_bz_lockname(e)}")
        # every search token must appear in the make+model text
        if tokens and not _match_tokens(lock_text, tokens):
            continue
        # optional belt filter (e.g. "Brown", "Black 2" -> match on "black")
        if belt_l:
            entry_belt = _bz_belt(e).lower()
            base_belt = belt_l.split()[0] if belt_l else belt_l
            if base_belt and base_belt not in entry_belt:
                continue
        title = _bz_lockname(e) or f"{make} {model}".strip() or lock_name
        price = str(e.get("price") or "").strip()
        seller = _bz_seller(e)   # validListings: `name`; nested rows: `sellerName`
        ships = e.get("shipsTo")
        ships_txt = ", ".join(ships) if isinstance(ships, list) else str(ships or "")
        cond = str(e.get("condition") or "").strip().lower()
        cond = "new" if "new" in cond else "used"
        fmt = str(e.get("format") or "").strip()
        note_bits = [b for b in (
            f"seller: {seller}" if seller else "",
            f"format: {fmt}" if fmt else "",
            str(e.get("notes") or "").strip(),
        ) if b]
        out.append({
            "title": title,
            "price": price,
            "currency": "",   # price string already includes the symbol
            "condition": cond,
            "site": "LPU Lock Bazaar",
            "url": _bz_url(e),
            "location": str(e.get("country") or ""),
            "shipping": "yes" if ships_txt else "unknown",
            "notes": "  ·  ".join(note_bits),
            "seller": seller,
        })
    return out

def bazaar_entries_for_lock(lock_name, dbelt, data):
    """All Lock Bazaar entries that match a CATALOG lock. Uses the same
    every-token rule as search_bazaar_direct, but runs it over each
    slash-separated component of multi-name catalog entries (so a bazaar
    'Fichet 450' listing matches the catalog's 'Fichet 450 / Fichet 484').
    Narrowed by the lock's canonical belt word when the entry states one."""
    base_belt = (dbelt or "").split()[0].lower()
    comp_tokens = []
    for comp in _split_catalog_names(lock_name):
        toks = _lock_tokens(comp)
        if toks:
            comp_tokens.append(toks)
    out = []
    for e in (data or []):
        if not isinstance(e, dict):
            continue
        lock_text = _fold(f"{_bz_make(e)} {_bz_model(e)} {_bz_lockname(e)}")
        if not lock_text.strip():
            continue
        if not any(_match_tokens(lock_text, toks) for toks in comp_tokens):
            continue
        if base_belt:
            eb = _bz_belt(e).lower()
            if eb and base_belt not in eb:
                continue
        out.append(e)
    return out

def _bz_seller(e):
    """Seller username of a Bazaar row. The LIVE feed's validListings rows
    carry it as `sellerName` (verified from the production data file); older
    shapes used `name`."""
    return str(e.get("sellerName") or e.get("name") or "").strip()

def _bz_make(e):
    return str(e.get("make") or e.get("sheetMake") or "").strip()

def _bz_model(e):
    return str(e.get("model") or e.get("sheetModel") or "").strip()

def _bz_belt(e):
    return str(e.get("belt") or e.get("lockBelt") or "").strip()

def _bz_lockname(e):
    """The canonical LPU catalog name the listing was matched to
    (`lpubeltsName` in the production feed)."""
    return str(e.get("lpubeltsName") or "").strip()

def _bz_lock_id(e):
    """The LPU lock id embedded in a listing's `id` ('cba41cb7-2' ->
    'cba41cb7'). '' when absent."""
    s = str(e.get("id") or "").strip()
    return s.split("-")[0] if s else ""

def _bz_price(e):
    return str(e.get("price") or "").strip()

def _bz_url(e):
    """A clickable link for the listing: its own share url when present, else
    the Bazaar deep-link for the lock.

    The deep-link format and its query-param rules are verified against the
    live site source (lock-trackers: src/context/FilterContext.jsx and
    src/lockbazaarContext/DataProviderLB.jsx). The Lock Bazaar view turns every
    query key into a strict field-equality filter EXCEPT a fixed exempt set it
    destructures out first: search, id, tab, name, sellerId, sort, image,
    profileUpdated, add. `id` opens the lock's detail; `name` is cosmetic.

    A `seller=` param is NOT exempt, so the site matches it against a `seller`
    field the listing rows don't have (their seller lives in `sellerName`) and
    hides EVERY listing -- "No matching listings were found". That was the bug:
    an earlier build appended `&seller=<name>` for row-uniqueness on the wrong
    assumption that the site ignores it.

    `sellerId` IS exempt (destructured out, never used to filter, redirect, or
    render -- only `viewSeller`/`sellerName` drive seller UI). So we carry the
    per-seller uniqueness token under `sellerId`: it keeps each seller's row
    distinct under the listings.url UNIQUE constraint (two sellers of one lock
    would otherwise build an identical deep-link and INSERT OR IGNORE would
    silently drop all but the first) while the link still opens the right lock.
    """
    u = str(e.get("url") or "").strip()
    if u:
        return u
    lid = _bz_lock_id(e)
    base = "https://lpulocks.com/#/lockbazaar"
    if lid:
        nm = urllib.parse.quote(_bz_lockname(e)
                                or f"{_bz_make(e)} {_bz_model(e)}".strip())
        base = f"{base}?id={lid}&name={nm}"
    # Uniqueness discriminator under the exempt `sellerId` key -- NEVER the
    # filtering `seller=`. Prefer the real sellerId (present on every live feed
    # row); fall back to the seller name only so a row without a sellerId still
    # stays distinct. Either value is inert on the site (sellerId never filters).
    disc = str(e.get("sellerId") or "").strip() or _bz_seller(e)
    if disc:
        sep = "&" if "?" in base else "?"
        base = f"{base}{sep}sellerId={urllib.parse.quote(disc)}"
    return base

def bazaar_entries_for_lock_id(lock_id, data):
    """All Bazaar listings for an exact LPU lock id — the precise match,
    since production rows embed the lock id they were validated against."""
    if not lock_id:
        return []
    return [e for e in (data or [])
            if isinstance(e, dict) and _bz_lock_id(e) == lock_id]

def _bz_profile_url(e, display=None):
    """LPU profile link for a Bazaar row's seller, built from the feed's
    sellerId (their LPU profile id). '' when absent."""
    sid = str(e.get("sellerId") or "").strip()
    if not sid:
        return ""
    # v7.0.3: percent-encode. A display name is member-controlled text, and
    # unencoded it can carry "&id=<someone-else>" into a URL that
    # extract_profile_uid then reads back - Compare would open the wrong
    # member's collection under this seller's name.
    safe = urllib.parse.quote((display or _bz_seller(e)).replace(" ", "_"), safe="")
    return f"https://lpubelts.com/#/profile/{sid}?name={safe}&collection=Own"

_BZ_SNAP_VER = 2   # bump when _bazaar_entry_key's format changes, so an old
                   # snapshot is re-baselined silently instead of mis-diffed.

def _bazaar_entry_key(e):
    """Stable identity for a Bazaar listing across feed refreshes.

    Preference order:
      1. the share `url` when present (already unique + stable), else
      2. a normalized CONTENT signature: seller + canonical lock + price,
         with the price reduced to its digits so '€15' and '€ 15' don't
         diverge.

    Deliberately does NOT use `rowNum` (or the trailing index on `id`): those
    encode the listing's POSITION in the aggregated feed, which shifts
    whenever any other seller's listing is added or removed above it. Keying
    on position made unchanged listings reappear as 'new' on every launch —
    identity must come from what the listing IS, not where it happens to sit
    in this refresh."""
    u = str(e.get("url") or "").strip()
    if u:
        return "u:" + u
    seller = _bz_seller(e).lower()
    lock = (_bz_lockname(e) or f"{_bz_make(e)} {_bz_model(e)}").strip().lower()
    lock = re.sub(r"\s+", " ", lock)
    price_digits = re.sub(r"[^0-9]", "", _bz_price(e))
    return "c:" + "|".join([seller, lock, price_digits])


_WL_SEEN_VER = 1


def _wl_seen_path():
    return os.path.join(APP_DIR, "wishlist_seen.json")


def _wl_load_seen():
    """URLs found by the PREVIOUS wishlist search — the baseline the
    'only new listings' scope diffs against."""
    try:
        with open(_wl_seen_path(), encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and d.get("v") == _WL_SEEN_VER:
            return set(d.get("urls") or [])
    except Exception:
        pass
    return set()


def _wl_save_seen(urls):
    """Record this run's full findings as the new baseline for next time."""
    _write_json_atomic(_wl_seen_path(),
                       {"v": _WL_SEEN_VER,
                        "urls": sorted(u for u in urls if u),
                        "ts": datetime.datetime.now().isoformat(
                            timespec="seconds")})


def _wl_has_baseline():
    return bool(_wl_load_seen())


def _wl_record_run(old_baseline, found_urls, cancelled):
    """What to save as the baseline after a wishlist hunt. Returns the set to
    write, or None to leave the stored baseline untouched.

    - Completed run: REPLACE with this run's findings (stale, delisted urls age
      out) — but never wipe an existing baseline with an empty result (that
      only happens when every site failed).
    - Cancelled run: MERGE what was seen so far into the existing baseline. A
      partial baseline is strictly better than none: it's what makes "New
      Wishlist Search" usable at all for big wishlists, where hunts are
      routinely cancelled part-way."""
    found = {u for u in (found_urls or set()) if u}
    old = {u for u in (old_baseline or set()) if u}
    if cancelled:
        merged = old | found
        return merged if merged else None
    return found if found else None

# ------------------------------------------------------- LPU profile import

# The ONE whitespace set both sides strip. Python's str.strip() and
# JavaScript's String.trim() do NOT agree, and the gap is invisible on
# screen: Python strips \x1c-\x1f and \x85 but leaves a BOM; JavaScript
# strips a BOM but leaves those. A member copying an id out of a BOM'd
# document was accepted on the phone and refused on the desktop with
# nothing to see. Both sides now strip exactly this string - keep them
# character for character identical.
_PROFILE_TRIM = (" \t\n\x0b\f\r\x1c\x1d\x1e\x1f\x85\xa0\u1680"
                 "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
                 "\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")

# Case-insensitivity is spelled out per character instead of with a flag.
# re.IGNORECASE would also fold the CHARACTER CLASS - Python matches U+017F
# and U+212A inside [A-Za-z0-9_-] where JavaScript's /i refuses to - so the
# twins returned DIFFERENT ids for the same paste. Keep these literal.
_RE_PROFILE_PATH = re.compile(r"[Pp][Rr][Oo][Ff][Ii][Ll][Ee]/([A-Za-z0-9_-]{10,})")
_RE_ID_PARAM = re.compile(r"[?&][Ii][Dd]=([A-Za-z0-9_-]{10,})")
# A BARE id arrives with no context to prove it is one, so it has to LOOK
# like one: an LPU member id is 28 alphanumeric characters.
# Unbounded, this branch accepted any 10+ characters of [A-Za-z0-9_-] -
# which meant an API key, a password, or this app's own phone pairing token
# pasted into the wrong box was forwarded to a service whose published
# notice says every request is logged. Forms 1 and 2 keep the looser rule:
# arriving inside a profile URL is proof enough of what they are.
_RE_BARE_UID = re.compile(r"[A-Za-z0-9]{24,36}")


def extract_profile_uid(profile_url):
    """Pull the LPU member id out of whatever was pasted.

    v7.0.3 (Ferf, 2026-08-19): THREE forms are accepted, not one.
      1. the lpubelts.com profile link ... /#/profile/<id>[?name=...]
      2. the profile service URL itself ... /API/profile/?token=<t>&id=<id>
      3. the bare member id            ... <id>

    Form 2 used to be REJECTED. The old pattern wanted the id to follow
    "profile/" immediately, and in the service URL what follows "profile/"
    is "?token=" - so pasting the very URL this app builds came back "that
    doesn't look like an LPU profile link". Form 3 is here because an id
    copied out of a link is the obvious next thing to try.

    The path id wins when a string carries both: it is the canonical place.
    Form 2 is anchored to a [?&] parameter boundary so it can never read
    "userid=" as the id, and form 3 is anchored end to end so a URL that
    carries no id at all can never fall through and be mistaken for one.

    Returns None when there is no id to find - callers treat that as "not a
    profile link" and say so. Keep in step with LHC.extractUid on the phone
    page; /tmp/parity_uid.py fails the build if they drift."""
    s = str(profile_url or "").strip(_PROFILE_TRIM)
    if not s:
        return None
    m = _RE_PROFILE_PATH.search(s)
    if m:
        return m.group(1)
    m = _RE_ID_PARAM.search(s)
    if m:
        return m.group(1)
    if _RE_BARE_UID.fullmatch(s):
        return s
    return None


def canonical_profile_url(profile_url):
    """The link Lock Hunter SAVES for a member.

    v7.0.3 accepts three ways of writing a profile but only one shape is
    worth storing - and two of the three are not links at all. A link that
    already spells the path the canonical way is kept EXACTLY as pasted, so
    the member's own ?name= and collection view survive; anything else
    carrying an id (the service URL, a bare id, or a link spelling it
    "/Profile/") is rewritten. Returns "" when there is no id.

    This is not tidiness. _lpu_connect appends "?collection=Any" to whatever
    it is handed, and a BARE id with a query string glued onto it no longer
    parses as an id at all - the member would have connected successfully
    and then been told, by the very next screen, that no profile was saved.
    Rewriting an odd spelling matters for the same reason: callers that test
    for the literal "profile/" would reject what this had just accepted."""
    uid = extract_profile_uid(profile_url)
    if not uid:
        return ""
    s = str(profile_url or "").strip(_PROFILE_TRIM)
    # Keep the member's own link verbatim only when the WHOLE string is a
    # link spelling the path the canonical way. "my link https://.../profile/x
    # thanks" was stored whole, shown in Settings, and pushed to the phone,
    # where it then failed the ^https?:// test that gates "open profile".
    if (re.match(r"(?i)https?://", s) and " " not in s
            and "profile/" in s and _RE_PROFILE_PATH.search(s)):
        return s
    return "https://lpubelts.com/#/profile/" + uid


# ------------------------------------------------ LPU profile API (v6.2.7+)
# LPU serves a member's collection (own / safelocksOwn / wishlist) from
# their profile service; that service is the ONLY place Lock Hunter reads
# collections from (see the LPU DATA RULE further up).
#
# v7.0.1 (Ferf, 2026-08-17): the service token is LOCK HUNTER'S OWN — LPU
# issued it to the app ("Token Holder: LockHunter"). Members no longer fetch
# a personal key: you paste your lpubelts.com profile link, the app pulls
# the member id out of it and asks the service with the app token. The SAME
# call reads ANOTHER member's collection for Compare (from the link you
# paste). There is no fallback: if the service is down or not live yet,
# imports and Compare say so and your saved collection stays. (The token
# sits in this public source on purpose; if LPU ever rotates it, this one
# line changes.)
#
# Their response format (from the sample they published):
#   [ ["…proprietary notice…", "…privacy policy…", "Token: …",
#      "Token Holder: …", "All requests are logged and monitored."],
#     {"status": "200 OK",
#      "collections": {"own": [...], "safelocksOwn": [...], "wishlist": [...]},
#      "userId": "<uid>"} ]
#
# The payload is located BY SHAPE, never by array index, so if they add a
# third element (or reorder) this keeps working.
LPU_PROFILE_API = "https://explore.lpubelts.com/API/profile/"
LPU_APP_TOKEN = "cdfac03d"     # Lock Hunter's own service token (issued by LPU)


class ProfileApiError(RuntimeError):
    """A profile read through LPU's profile service failed with a message
    fit to show. Callers surface it; there is no fallback path."""


class ProfileKeyRejected(ProfileApiError):
    """LPU's profile service refused the token (HTTP 401/403, or the same
    status inside its JSON). v7.0.1: the token is Lock Hunter's own, so this
    means LPU revoked/rotated the app's access — nothing the member can type
    fixes it. Its own type so the silent startup refresh can say so ONCE per
    session instead of only in the status bar, which the catalog sync
    overwrites within seconds."""


def _lpu_api_payload(data):
    """Pick the payload object out of their response, whatever its position."""
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        for el in data:
            if isinstance(el, dict) and ("collections" in el or "status" in el):
                return el
    return None


def _lpu_api_ids(collections, *keys):
    out = set()
    for k in keys:
        v = (collections or {}).get(k)
        if isinstance(v, list):
            out.update(str(x) for x in v if isinstance(x, (str, int)) and str(x))
    return out


def fetch_profile_via_api(uid, token, status_cb=lambda s: None, timeout=30):
    """Read a member's collection through LPU's profile service (v7.0.1: any
    member — yours for the import, another's for Compare — with Lock
    Hunter's own token). Returns (own, wish) as sets of lock ids. Raises
    ProfileApiError for anything unusable (no fallback — the caller shows
    the message).

    Safety rule: if the service answers with a DIFFERENT userId than we asked
    for, we refuse the result. Otherwise the import could silently save
    one member's collection under another member's name."""
    try:
        r = requests.get(LPU_PROFILE_API, params={"token": token, "id": uid},
                         headers={"User-Agent": f"LockHunter/{VERSION}"},
                         timeout=timeout)
    except Exception as ex:
        raise ProfileApiError(f"couldn't reach the LPU profile service ({ex})")
    if r.status_code in (401, 403):
        raise ProfileKeyRejected(
            f"LPU's profile service refused this request (HTTP "
            f"{r.status_code}). If it happens for every profile, Lock "
            f"Hunter's access to the service has changed — please check for "
            f"a newer Lock Hunter (status bar → Check for updates); if only "
            f"for this one profile, that member's collection isn't available "
            f"through the service.")
    if r.status_code == 429:
        raise ProfileApiError("LPU's profile service is rate-limiting us "
                              "(HTTP 429). Try again shortly.")
    if r.status_code != 200:
        raise ProfileApiError(f"LPU profile service returned HTTP "
                              f"{r.status_code}")
    try:
        data = r.json()
    except Exception:
        raise ProfileApiError("LPU profile service didn't return JSON")
    payload = _lpu_api_payload(data)
    if payload is None:
        raise ProfileApiError("unexpected response shape from the profile "
                              "service")
    st = str(payload.get("status") or "")
    if st and not st.startswith("200"):
        # LPU's service answers with HTTP-style status strings inside the
        # JSON ("418 No Such User", "401 Unauthorized" — seen in their own
        # lpulocks.com import page). Say it in plain words.
        if st.startswith("418"):
            raise ProfileApiError("LPU has no profile with that id — check "
                                  "the profile link")
        if st.startswith("401") or st.startswith("403"):
            raise ProfileKeyRejected(
                f"LPU's profile service refused this request ({st}). If it "
                f"happens for every profile, Lock Hunter's access to the "
                f"service has changed — please check for a newer Lock Hunter "
                f"(status bar → Check for updates); if only for this one "
                f"profile, that member's collection isn't available through "
                f"the service.")
        raise ProfileApiError(f"profile service said: {st}")
    got = str(payload.get("userId") or "")
    if got and got != uid:
        raise ProfileApiError(
            f"the profile service returned a different member ({got}) than "
            f"the one requested ({uid}) — not using it")
    cols = payload.get("collections") or {}
    own = _lpu_api_ids(cols, "own", "safelocksOwn")
    wish = _lpu_api_ids(cols, "wishlist")
    # v6.2.11 (review B1): an EMPTY collection is a valid answer, not an
    # error. Through v6.2.10 this raised "returned an empty collection" — a
    # guard left over from the days it triggered a database fallback. With
    # no fallback that meant a brand-new member could never connect, and a
    # member who emptied their LPU lists kept stale local data forever. Now
    # the empty sets are returned; each caller decides what to do (manual
    # import saves them and says so; the silent startup refresh keeps the
    # saved lists rather than wiping them on a maybe).
    status_cb(f"Loaded profile from LPU's API: {len(own)} own, "
              f"{len(wish)} wish")
    return own, wish


def import_lpu_profile(profile_url, status_cb, other=False):
    """Fetch an LPU profile's Own + Wishlist lists from the link. Returns
    (own_ids, wish_ids, uid).

    v7.0.1 (per Ferf): ONE path for everyone — the member id is pulled out
    of the pasted lpubelts.com link and LPU'S PROFILE SERVICE is asked with
    Lock Hunter's own token (LPU_APP_TOKEN). No per-member key, and no
    database read for anyone (all such code was removed in v7.0.1).
    `other=True` marks a read of ANOTHER member (the Compare tab, the
    phone's Compare): same call, but served from a ten-minute cache on
    repeats and never allowed to touch the member's own saved collection.

    Failures raise ProfileApiError (a RuntimeError) — ProfileKeyRejected
    when LPU refuses the app's token — with a message fit to show."""
    uid = extract_profile_uid(profile_url)
    if not uid:
        raise ValueError("Could not find a profile ID in that. Expected "
                         ".../#/profile/<id>, the profile service URL with "
                         "&id=<id>, or the bare id.")
    if other:
        own, wish = fetch_other_profile(uid, status_cb)
        return own, wish, uid
    own, wish = fetch_profile_via_api(uid, LPU_APP_TOKEN, status_cb)
    return own, wish, uid


# v6.2.11 (review C8 / F4): a short per-member cache for the Compare read, so
# re-running a compare (a re-sort on the phone, a second tap, the desktop and
# the phone comparing the same member) doesn't cost LPU another profile-service
# request each time. In-memory only, other members' lists only, ten minutes.
_OTHER_PROFILE_CACHE = {}            # uid -> (monotonic time, own set, wish set)
_OTHER_PROFILE_CACHE_TTL = 600.0     # seconds
_OTHER_PROFILE_CACHE_LOCK = threading.Lock()


def _other_profile_cached(uid):
    """(age_seconds, own, wish) for a fresh cache entry, else None."""
    with _OTHER_PROFILE_CACHE_LOCK:
        hit = _OTHER_PROFILE_CACHE.get(uid)
    if not hit:
        return None
    age = time.monotonic() - hit[0]
    if age >= _OTHER_PROFILE_CACHE_TTL:
        return None
    return age, set(hit[1]), set(hit[2])


def fetch_other_profile(uid, status_cb=lambda s: None, fresh=False):
    """Read ANOTHER member's collection for Compare (v7.0.1): LPU's profile
    service with Lock Hunter's own token — the same call as your own import,
    just for the id in the link you pasted. A successful non-empty read is
    remembered for ten minutes per member (see _OTHER_PROFILE_CACHE) so a
    re-sort, a second tap, or the desktop and the phone comparing the same
    member don't cost LPU another request; errors and empty answers are
    never cached. Returns (own, wish) as sets of lock ids; raises
    ProfileApiError with a message fit to show.

    fresh=True skips the cache (it still refreshes it). The phone uses this
    for the member's OWN collection, where a ten-minute-old answer is wrong:
    someone who has just added a lock on lpubelts.com and tapped "Update
    profile" must not be told "Synced" and shown the old list."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}", str(uid or "")):
        raise ProfileApiError("that doesn't look like an LPU profile id")
    hit = None if fresh else _other_profile_cached(uid)
    if hit is not None:
        age, own, wish = hit
        mins = int(age // 60)
        status_cb(f"Using their collection read {mins} min ago "
                  f"({len(own)} own, {len(wish)} wish) — re-read from LPU "
                  f"after 10 min")
        return own, wish
    status_cb("Asking LPU's profile service for their collection…")
    own, wish = fetch_profile_via_api(uid, LPU_APP_TOKEN, status_cb)
    with _OTHER_PROFILE_CACHE_LOCK:
        if own or wish:
            _OTHER_PROFILE_CACHE[uid] = (time.monotonic(), set(own), set(wish))
        else:
            # An EMPTY answer is not remembered (it usually means a wrong link
            # or a member about to add locks — let the next try re-read), but
            # it MUST drop anything remembered: a member who has just emptied
            # their LPU lists would otherwise have the old ones handed back to
            # the next cached read for ten minutes. (phone page v1.8.5)
            _OTHER_PROFILE_CACHE.pop(uid, None)
    return own, wish


def save_profile(uid, own, wish):
    conn = db()
    try:
        conn.execute("BEGIN")
        conn.execute("DELETE FROM my_collection")
        for i in own:
            conn.execute("INSERT OR REPLACE INTO my_collection(lock_id,status)"
                         " VALUES(?, 'own')", (i,))
        for i in wish:
            # wishlist wins the label if a lock is somehow in both
            conn.execute("INSERT OR REPLACE INTO my_collection(lock_id,status)"
                         " VALUES(?, 'wishlist')", (i,))
        conn.commit()
    finally:
        conn.close()

# ------------------------------------------------------- ship-to country
# The user's country: applied automatically as an eBay Browse-API
# deliveryCountry filter whenever set, and used by the optional per-listing
# "ships to me" page check. Aliases are lowercase forms that appear in eBay's
# shipping section across its language sites.
_COUNTRY_META = {
    "United States": ("US", ("united states", "usa", "u.s.", "vereinigte staaten",
                             "états-unis", "etats-unis", "estados unidos",
                             "stati uniti", "verenigde staten")),
    "United Kingdom": ("GB", ("united kingdom", "great britain", "vereinigtes königreich",
                              "royaume-uni", "reino unido", "regno unito")),
    "Germany": ("DE", ("germany", "deutschland", "allemagne", "alemania", "germania")),
    "France": ("FR", ("france", "frankreich", "francia")),
    "Netherlands": ("NL", ("netherlands", "niederlande", "pays-bas", "países bajos",
                           "paesi bassi", "nederland")),
    "Belgium": ("BE", ("belgium", "belgien", "belgique", "bélgica", "belgio", "belgië")),
    "Austria": ("AT", ("austria", "österreich", "autriche")),
    "Switzerland": ("CH", ("switzerland", "schweiz", "suisse", "suiza", "svizzera")),
    "Sweden": ("SE", ("sweden", "schweden", "suède", "suecia", "svezia", "sverige")),
    "Denmark": ("DK", ("denmark", "dänemark", "danemark", "dinamarca", "danimarca",
                       "danmark")),
    "Norway": ("NO", ("norway", "norwegen", "norvège", "noruega", "norvegia", "norge")),
    "Finland": ("FI", ("finland", "finnland", "finlande", "finlandia", "suomi")),
    "Iceland": ("IS", ("iceland", "island", "islande", "islandia", "ísland")),
    "Ireland": ("IE", ("ireland", "irland", "irlande", "irlanda")),
    "Italy": ("IT", ("italy", "italien", "italie", "italia")),
    "Spain": ("ES", ("spain", "spanien", "espagne", "españa", "spagna")),
    "Portugal": ("PT", ("portugal", "portogallo",)),
    "Poland": ("PL", ("poland", "polen", "pologne", "polonia", "polska")),
    "Czechia": ("CZ", ("czechia", "czech republic", "tschechien", "tchéquie",
                       "chequia", "cechia")),
    "Slovakia": ("SK", ("slovakia", "slowakei", "slovaquie")),
    "Hungary": ("HU", ("hungary", "ungarn", "hongrie", "hungría", "ungheria",
                       "magyarország")),
    "Romania": ("RO", ("romania", "rumänien", "roumanie", "românia")),
    "Croatia": ("HR", ("croatia", "kroatien", "croatie", "hrvatska")),
    "Serbia": ("RS", ("serbia", "serbien", "serbie", "srbija")),
    "Greece": ("GR", ("greece", "griechenland", "grèce", "grecia")),
    "Cyprus": ("CY", ("cyprus", "zypern", "chypre", "chipre")),
    "Malta": ("MT", ("malta", "malte",)),
    "Estonia": ("EE", ("estonia", "estland", "estonie")),
    "Latvia": ("LV", ("latvia", "lettland", "lettonie", "letonia")),
    "Lithuania": ("LT", ("lithuania", "litauen", "lituanie", "lituania")),
    "Türkiye": ("TR", ("türkiye", "turkey", "türkei", "turquie", "turquía")),
    "Israel": ("IL", ("israel", "israël", "israele")),
    "Canada": ("CA", ("canada", "kanada",)),
    "Australia": ("AU", ("australia", "australien", "australie")),
    "New Zealand": ("NZ", ("new zealand", "neuseeland", "nouvelle-zélande")),
    "Japan": ("JP", ("japan", "japon", "japón", "giappone")),
}
_SHIPTO = {"name": "", "iso2": "", "aliases": ()}


def _set_shipto_country(name):
    meta = _COUNTRY_META.get((name or "").strip())
    if meta:
        _SHIPTO.update(name=name.strip(), iso2=meta[0], aliases=meta[1])
    else:
        _SHIPTO.update(name="", iso2="", aliases=())
    # translation follows the same country → its primary language
    _set_translate_target(name)


# Canonical country name per 2-letter ISO code (from _COUNTRY_META), so eBay's
# item-location codes ("US", "DE", …) render as full names — with the United
# States shown as "USA" (Ferf's preference) rather than "United States".
_ISO2_DISPLAY = {iso2: name for name, (iso2, _al) in _COUNTRY_META.items()
                 if iso2}
# every spelled-out / coded form the US arrives in (eBay code, the domestic
# fallback, hand-typed variants), folded to one comparison key
_US_LOCATION_FORMS = {"us", "usa", "united states",
                      "united states of america", "america"}
# The UK is stored several ways too: eBay renders "United Kingdom", Facebook
# markets emit the bare label "UK" (its ISO code is GB, not UK, so the generic
# 2-letter path below never catches it). Fold them all to one display form so
# a UK eBay row and a UK Facebook row don't read differently in the same table.
_UK_LOCATION_FORMS = {"uk", "gb", "united kingdom", "great britain",
                      "u k", "g b"}

def _display_location(loc):
    """Normalize the results-table Location cell so one country always reads
    the same way. The United States — stored variously as eBay's 'US' code or
    the 'United States' domestic fallback — always shows 'USA'; any other bare
    2-letter ISO country code shows its full country name. Full names, and
    names that carry city detail ('France (WASSY)'), pass through unchanged."""
    s = str(loc or "").strip()
    if not s:
        return s
    key = s.lower().replace(".", "").replace(",", "").strip()
    if key in _US_LOCATION_FORMS:
        return "USA"
    if key in _UK_LOCATION_FORMS:
        return "United Kingdom"
    if len(s) == 2 and s.upper() in _ISO2_DISPLAY:
        return _ISO2_DISPLAY[s.upper()]
    return s


def _ebay_ships_to(page_text):
    """Read an eBay LISTING page and decide whether it ships to the user's
    country. True = yes, False = explicitly no, None = can't tell (callers
    must KEEP None — never hide a listing on doubt)."""
    if not _SHIPTO["name"]:
        return None
    low = re.sub(r"\s+", " ", (page_text or "").replace("&nbsp;", " ")).lower()
    # English markers with WORD BOUNDARIES ("relationships to" must not
    # anchor the parser); localized markers are multi-word and safe as
    # substrings. The EARLIEST marker on the page wins — that's the real
    # shipping module.
    m = re.search(r"\b(?:ships|shipping)\s+to\b", low)
    pos = m.start() if m else -1
    for mk in ("versand nach", "lieferung nach", "livraison vers",
               "spedizione verso", "envío hacia", "envio hacia",
               "verzenden naar"):
        i = low.find(mk)
        if i != -1 and (pos == -1 or i < pos):
            pos = i
    if pos == -1:
        return None
    win = low[pos:pos + 3500]
    aliases = _SHIPTO["aliases"]
    for ex in ("does not ship to", "doesn't ship to", "no shipping to",
               "excludes:", "excluded:", "ausgeschlossen",
               "liefert nicht nach", "versendet nicht nach",
               "kein versand nach", "n'expédie pas", "no envía a",
               "non spedisce"):
        i = win.find(ex)
        if i != -1 and any(a in win[i:i + 600] for a in aliases):
            return False
    for wt in ("worldwide", "weltweit", "monde entier", "tutto il mondo",
               "todo el mundo", "wereldwijd", "hela världen"):
        if wt in win:
            return True
    if any(a in win for a in aliases):
        return True
    if "see details" in win or "siehe details" in win:
        return None
    # A NEGATIVE verdict is only safe when the marker is an explicit list
    # ("Ships to: <countries>"). Prose like "fast shipping to you" anchors
    # here too, and concluding False from it would wrongly hide listings.
    if ":" not in win[:30]:
        return None
    listed = win.split(":", 1)[1].strip()
    return False if len(listed) >= 3 else None


# ------------------------------------------------- LPU leaderboard / owners
# The public LPU leaderboard is a precomputed stats file (per-user OWNED counts,
# display names, privacy flags) — NOT the actual owned lock ids. The (hidden)
# Owners tab used it to list collectors; the per-collector collection reads
# that completed the picture came from LPU's database and were removed in
# v7.0.1 (see load_top_owners). fetch_leaderboard is kept: it is a plain LPU
# static file, and a future Owners revival would start from it.
LEADERBOARD_URL = "https://explore.lpubelts.com/data/leaderboardData.json"


def _is_no_display_name(name):
    """True if an owner's display name is missing or a known placeholder
    ('no display name', '(unknown)', empty). Such owners are hidden from the
    Owners results."""
    n = (name or "").strip().lower()
    return n in ("", "(unknown)", "unknown", "no display name",
                 "no displayname", "no name")


def fetch_leaderboard(status_cb=lambda s: None):
    """Fetch the public LPU leaderboard. Returns a list of per-user dicts with
    (at least) id/displayName/own(count)/privacy flags. Raises on failure."""
    status_cb("Fetching the LPU leaderboard…")
    r = requests.get(LEADERBOARD_URL, headers=_MP_UA, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"Leaderboard fetch failed (HTTP {r.status_code}).")
    data = r.json()
    if isinstance(data, dict):
        for k in ("leaders", "data", "leaderboard", "entries", "rows", "results"):
            if isinstance(data.get(k), list):
                data = data[k]
                break
    if not isinstance(data, list):
        raise RuntimeError("Leaderboard data was not in the expected format.")
    return data



def load_top_owners(limit=None, status_cb=lambda s: None):
    """RETIRED in v7.0.1. This loaded EVERY leaderboard collector's owned lock
    ids for the (hidden) Owners tab by bulk-reading LPU's database — the
    enumeration LPU asked tools to stop. That code was removed in v7.0.1, so
    there is no data source for it any more; the Owners screen code stays
    hidden and inert. Raises a clear message if anything ever calls it (the
    worker turns that into a dialog)."""
    raise RuntimeError(
        "The Owners lookup was retired: it read every collector's record "
        "from LPU's database, which LPU asked tools to stop doing, and that "
        "code was removed in v7.0.1.")


def _owners_cache_path():
    return os.path.join(APP_DIR, "owners_cache.json")


def save_owners_cache(owners):
    """Persist the loaded collections to disk so the next session's first
    owner search doesn't have to re-download everything (minutes)."""
    try:
        payload = {
            "at": datetime.datetime.now().isoformat(timespec="seconds"),
            "owners": [{"uid": o.get("uid", ""), "name": o.get("name", ""),
                        "anon": bool(o.get("anon")),
                        "own_count": o.get("own_count", 0),
                        "read_failed": bool(o.get("read_failed")),
                        "owned": sorted(o.get("owned") or [])}
                       for o in owners],
        }
        _write_json_atomic(_owners_cache_path(), payload)
    except Exception:
        pass   # cache is best-effort


def load_owners_cache(max_age_hours=24):
    """Return (owners, loaded_at) from the on-disk cache if it exists, parses,
    and is younger than max_age_hours — else (None, None). `owned` comes back
    as a set, matching what load_top_owners produces."""
    try:
        with open(_owners_cache_path(), "r", encoding="utf-8") as f:
            payload = json.load(f)
        at = datetime.datetime.fromisoformat(payload["at"])
        age = (datetime.datetime.now() - at).total_seconds()
        if age < 0 or age > max_age_hours * 3600:
            return None, None
        owners = []
        for o in payload.get("owners", []):
            owners.append({"uid": str(o.get("uid", "")),
                           "name": str(o.get("name", "")),
                           "anon": bool(o.get("anon")),
                           "own_count": int(o.get("own_count", 0)),
                           "read_failed": bool(o.get("read_failed")),
                           "owned": set(o.get("owned") or [])})
        if not owners:
            return None, None
        return owners, at
    except Exception:
        return None, None










def build_help_report():
    """Compose the Help email. Returns (subject, body, full_report_path).
    The BODY stays compact — mailto links get truncated by mail clients
    around ~1800 characters — and NEVER contains secrets (the API key is
    reported only as present/absent). The COMPLETE diagnostics (full recent
    log + crash log) are written to a file the user can attach."""
    diag = [f"Lock Hunter v{VERSION}"]
    try:
        diag.append(f"System: {platform.platform()} | "
                    f"Python {platform.python_version()}")
    except Exception:
        pass
    try:
        conn = db()
        n_locks = conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
        n_tier = conn.execute(
            "SELECT COUNT(*) FROM locks WHERE belt='Black' AND belt_full"
            " LIKE 'Black %'").fetchone()[0]
        own = conn.execute("SELECT COUNT(*) FROM my_collection WHERE"
                           " status='own'").fetchone()[0]
        wsh = conn.execute("SELECT COUNT(*) FROM my_collection WHERE"
                           " status='wishlist'").fetchone()[0]
        conn.close()
        diag.append(f"Catalog: {n_locks} locks ({n_tier} Black-tiered) | "
                    f"Owned {own} - Wishlist {wsh}")
    except Exception as ex:
        diag.append(f"Catalog: unavailable ({ex})")
    try:
        cfg = load_cfg()
        diag.append("API key saved: %s" % ("yes" if cfg.get("api_key")
                                           else "no"))
    except Exception:
        pass

    def _tail(path, n):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return [ln.rstrip()[:110] for ln in f.readlines()[-n:]]
        except Exception:
            return []

    log_tail = _tail(LOG_PATH, 12)
    crash_tail = _tail(CRASH_LOG_PATH, 5)
    # complete report on disk (attachable) — mailto can't attach files
    full_path = os.path.join(APP_DIR, "help_report.txt")
    try:
        ensure_dirs()
        with open(full_path, "w", encoding="utf-8") as f:
            f.write("\n".join(diag) + "\n\n=== recent activity log ===\n")
            f.write("\n".join(_tail(LOG_PATH, 200)) or "(empty)")
            f.write("\n\n=== crash log (tail) ===\n")
            f.write("\n".join(_tail(CRASH_LOG_PATH, 60)) or "(none)")
            f.write("\n")
    except Exception:
        full_path = LOG_PATH   # fall back to pointing at the raw log
    def _compose(logs):
        parts = ["Hi Ferf,", "", "(Please describe the problem here.)",
                 "__REPORT_BANNER__", "", "----- diagnostics -----"] + diag
        if logs:
            parts += ["Recent activity:"] + logs
        if crash_tail:
            parts += ["Last crash:"] + crash_tail
        parts += ["----- end -----", "Full report saved at:", full_path]
        return "\n".join(parts)

    body = _compose(log_tail)
    # hard cap for mailto: drop oldest log lines first
    while len(body) > 1700 and log_tail:
        log_tail.pop(0)
        body = _compose(log_tail)
    return "Lockhunter help", body[:1900], full_path

# ---------------------------------------------------------------- Claude

def build_prompt(lock_name, condition, exclude_pickup, include_bazaar=False,
                 deep=False, auction=False, sales=None):
    # 'sales' picks the VENUE type:
    #   "Auction"  -> auction & member-to-member secondhand marketplaces only
    #   "Website"  -> retail website sales only (shops, dealers, manufacturers)
    #   "Both"     -> search both venue types in the same pass
    # 'condition' is the ITEM condition: New / Used / Both — independent of
    # venue, so e.g. New + Auction finds new-old-stock on eBay. The legacy
    # boolean 'auction' maps to sales="Auction" for backward compatibility.
    if sales is None:
        sales = "Auction" if auction else "Both"
    if sales not in ("Auction", "Website", "Both"):
        sales = "Both"

    venue_rules = {
        "Auction": (
            "Search ONLY auction and secondhand marketplaces such as: "
            + SECONDHAND_SITES + ". Include BOTH auction-format listings AND "
            "fixed-price (Buy It Now) secondhand listings from private "
            "sellers. Do NOT return retail shops, manufacturer stores, or "
            "price-comparison sites."),
        "Website": (
            "Search ONLY retailers selling through their own website "
            "(manufacturer stores, locksmith shops, hardware retailers, "
            "specialist lock dealers). Exclude auction sites and "
            "member-to-member secondhand marketplaces."),
        "Both": (
            "Search BOTH venue types in this one pass: (a) auction and "
            "secondhand marketplaces such as: " + SECONDHAND_SITES + ", AND "
            "(b) retail websites (manufacturer stores, locksmith shops, "
            "hardware retailers). Cover both — do not skip either kind."),
    }
    cond_rules = {
        "New": ("Only include items in NEW condition — including "
                "new-old-stock (NOS) and new-in-box listings on secondhand "
                "sites. Mark each result's condition as 'new'."),
        "Used": ("Only include USED / vintage / pre-owned items. Mark each "
                 "result's condition as 'used'."),
        "Both": ("Include both new and used items and label each result's "
                 "condition accurately."),
    }
    cond_text = (venue_rules[sales] + "\n"
                 + cond_rules.get(condition, cond_rules["Both"]))
    pickup_rule = (
        "For each listing, determine whether it can be SHIPPED or is "
        "pickup/meetup only. Set the 'shipping' field to 'yes', 'no', or "
        "'unknown'."
    )
    if exclude_pickup:
        pickup_rule += " Prefer listings that ship; still report shipping status honestly."
    bazaar_rule = ""
    if include_bazaar:
        bazaar_rule = (
            "\nADDITIONALLY: check the LPU Lock Bazaar, the Lockpickers United "
            "community marketplace at https://lpulocks.com/#/lockbazaar (searchable "
            "listing browser for the #lock-bazaar Discord channel). Search for this "
            "lock there (e.g. web search: site or query 'lpulocks lock bazaar "
            f"{lock_name}'). Bazaar listings are member-sold used locks; report any "
            "matches with site='LPU Lock Bazaar' and condition='used'."
        )

    # Accuracy rules applied to every search.
    accuracy_rules = (
        "ACCURACY REQUIREMENTS (critical):\n"
        f"1. EXACT MODEL MATCH. The listing must be for the SAME lock: "
        f"\"{lock_name}\". Match brand AND model/variant precisely. Do NOT "
        "return a different model, a similar-looking lock, a different size, "
        "a key blank, parts, a keyed-alike variant, or an accessory. If the "
        "title's model number/name differs, discard it.\n"
        "2. LIVE LISTINGS ONLY — NO ENDED AUCTIONS. Only include listings that "
        "are currently available to buy or bid on RIGHT NOW. This is critical "
        "for eBay and other auction sites: EXCLUDE any listing that has ENDED, "
        "SOLD, or EXPIRED. Signs a listing is over and must be excluded: it "
        "shows 'Sold', 'Ended', 'This listing was ended', 'bidding has ended', "
        "a past end date, a URL like ebay.com/itm that returns a sold/ended "
        "state, or a completed/sold search result. If you cannot confirm the "
        "listing is still active, DO NOT include it. Also exclude "
        "search-result/category pages, forum threads, blog posts, and review "
        "pages — each url must be a single, currently-active listing page.\n"
        "3. REAL, VERIFIED DATA. Only report a listing you actually saw in "
        "search results with a real URL. Never invent, guess, or extrapolate "
        "a URL, price, or seller. If you are not confident the URL is a real "
        "live listing for this exact lock, leave it out.\n"
        "4. PRICE + CURRENCY as shown on the listing (e.g. price '129.99', "
        "currency 'USD'/'EUR'/'GBP'). For an active auction use the current "
        "bid and note it (e.g. notes 'auction, current bid'). If a price isn't "
        "visible, use '' and explain in notes.\n"
        "5. Set 'condition' to 'new' or 'used' based on the listing itself, "
        "not on the site type.\n"
        "6. De-duplicate: one entry per unique listing URL."
    )

    if deep:
        depth_rules = (
            "SEARCH DEPTH: EXTENDED / THOROUGH. Do many searches (aim for "
            "12-20) and be exhaustive. Try: the exact model; common brand+model "
            "spelling variants and abbreviations; the manufacturer's own part "
            "number; and localized terms for the relevant markets in their own "
            "language. Check multiple marketplaces rather than stopping at the "
            "first hit. Prioritize precision over volume — a wrong-model match "
            "is worse than fewer results."
        )
    else:
        depth_rules = (
            "SEARCH DEPTH: STANDARD. Do a focused set of searches (about "
            "5-9) across the most likely marketplaces for this lock, leading "
            "with its country of origin. Favor precise matches over quantity."
        )

    # Origin-first strategy: a lock is most likely to appear secondhand in its
    # country of origin, listed in that country's language. Steer the search
    # there first before falling back to global/English marketplaces.
    origin = _origin_for_lock(lock_name)
    if origin:
        market = COUNTRY_MARKETS.get(origin, "")
        origin_rule = (
            "ORIGIN-FIRST SEARCH STRATEGY (very important):\n"
            f"- This lock's brand originates from / is primarily sold in: {origin}.\n"
            f"- Secondhand examples are most likely to appear there, listed in "
            f"the local language. Search THAT country's marketplaces FIRST and "
            f"HARDEST, using native-language search terms.\n"
        )
        if market:
            origin_rule += f"- Prioritize: {market}.\n"
        origin_rule += (
            "- Translate the generic word 'lock'/'cylinder'/'padlock' into the "
            "local language and combine it with the brand+model (the brand name "
            "usually stays in Latin letters). Run separate queries in the local "
            "language AND in English.\n"
            "- THEN broaden to international sites (eBay.com/.co.uk, Catawiki, "
            "Delcampe, Facebook Marketplace) and the LPU Lock Bazaar.\n"
            "- A US-based collector is the buyer, so for each result note in "
            "'shipping' whether the seller ships internationally when you can "
            "tell, and put the seller's country in 'location'.\n"
        )
    else:
        origin_rule = (
            "SEARCH STRATEGY: Determine the lock brand's country of origin, then "
            "search that country's marketplaces in its own language first "
            "(translate 'lock'/'padlock'/'cylinder' into the local language and "
            "pair it with the brand+model), before broadening to international "
            "and English-language sites and the LPU Lock Bazaar.\n"
        )

    wants_secondhand = sales in ("Auction", "Both")

    # Direct marketplace fetching — the decisive step for rare locks. Their
    # listings live on secondhand/auction venues and are short-lived, so
    # search engines rarely index them in time; a plain web search misses
    # them. Hand the model ready-made on-site search URLs to OPEN directly.
    market_block = ""
    if wants_secondhand:
        origin_urls = _market_urls(lock_name, origin, deep=deep)
        market_block = (
            "FETCH THE MARKETPLACES DIRECTLY (critical for rare locks):\n"
            "Rare collectible locks are usually sold ONLY on secondhand/"
            "auction marketplaces, and those listings are short-lived and "
            "poorly indexed — plain web search misses them. Do NOT rely on "
            "web_search alone:\n"
            "- Use the web_fetch tool to OPEN each of these marketplace "
            "search URLs and read the live results on the page itself:\n"
            + "".join(f"    {u}\n" for u in origin_urls) +
            "- From those results pages, open the matching ITEM pages "
            "(web_fetch again) and cite the item page URL, never the search "
            "URL.\n"
            "- If a search URL errors or redirects, adapt the path or use "
            "the site's own search from its homepage.\n"
            "- THEN supplement with general web_search queries for venues "
            "not listed above.\n")

    # Explicit per-site secondhand query technique. Naming sites in a list isn't
    # enough — instruct concrete `site:` searches against the highest-yield
    # secondhand marketplaces, plus query-construction tactics that surface used
    # locks (this is what made the earlier sourcing sheet effective).
    secondhand_technique = ""
    if wants_secondhand:
        secondhand_technique = (
            "SECONDHAND QUERY TECHNIQUE (do this, don't just name sites):\n"
            "- Run EXPLICIT per-site searches with the site: operator against the "
            "top secondhand marketplaces, one query per site, e.g.:\n"
            f"    site:ebay.com \"{lock_name}\"\n"
            f"    site:ebay.co.uk \"{lock_name}\"\n"
            f"    site:catawiki.com {lock_name}\n"
            f"    site:delcampe.net {lock_name}\n"
            f"    site:etsy.com {lock_name} vintage\n"
            f"    site:shopgoodwill.com {lock_name}\n"
            f"    site:facebook.com/marketplace {lock_name}\n"
            "  and the origin-country sites named above (e.g. site:tori.fi, "
            "site:subito.it, site:kleinanzeigen.de, site:tradera.com, "
            "site:leboncoin.fr, site:marktplaats.nl, site:avito.ru, "
            "site:auctions.yahoo.co.jp) using the local-language term.\n"
            "- Also try queries WITHOUT site: but WITH secondhand cue words: "
            "'for sale', 'used', 'vintage', 'NOS', 'lot', 'collection', "
            "'estate', plus the local-language equivalents.\n"
            "- Vary the model text: full name, brand+number only, with and "
            "without spaces/hyphens, and any common abbreviation or part number.\n"
            "- Prefer individual listing pages over search/category pages. When a "
            "marketplace search page shows a matching item, open it and cite the "
            "item's own URL, not the search URL.\n"
        )

    return f"""You are a meticulous sourcing agent for a serious lock collector.
Find CURRENT, live, for-sale listings for this EXACT lock: "{lock_name}".

{origin_rule}
{market_block}
{secondhand_technique}
{cond_text}
{pickup_rule}{bazaar_rule}

{depth_rules}

{accuracy_rules}

Use the web_search tool (multiple queries as needed). Read the actual listing
pages you cite; do not rely on snippets alone when deciding if the model
matches and the listing is live.

Respond with ONLY a JSON array, no markdown fences, no commentary. Each
element must be exactly:
{{"title": str, "price": str, "currency": str,
"condition": "new"|"used", "site": str, "url": str, "location": str,
"shipping": "yes"|"no"|"unknown", "notes": str}}
Order the array best-match-first. Only include listings you actually found at
real, live URLs for this exact lock. If nothing qualifies, return []."""

def _looks_like_claude_key(key):
    """Anthropic API keys start with 'sk-ant-'. Used only to CONFIRM an odd
    paste (v7.0.2, B22) — never to refuse one."""
    return str(key or "").strip().startswith("sk-ant-")


def call_claude(api_key, prompt, status_cb, deep=False):
    headers = {
        "x-api-key": api_key,
        "anthropic-version": API_VERSION,
        "content-type": "application/json",
        # enables the web_fetch tool: the model can OPEN marketplace search
        # pages directly instead of relying on search-engine indexing.
        "anthropic-beta": "web-fetch-2025-09-10",
    }
    body = {
        "model": MODEL,
        # Extended search gets more room to reason and more web searches.
        "max_tokens": 8000 if deep else 4000,
        "tools": [{"type": "web_search_20250305", "name": "web_search",
                   "max_uses": 20 if deep else 8},
                  {"type": "web_fetch_20250910", "name": "web_fetch",
                   "max_uses": 20 if deep else 10}],
        "messages": [{"role": "user", "content": prompt}],
    }
    status_cb("Calling Claude API (extended web search)..." if deep
              else "Calling Claude API (live web search)...")
    r = requests.post(API_URL, headers=headers, json=body,
                      timeout=600 if deep else 300)
    if r.status_code == 400 and "web_fetch" in (r.text or ""):
        # API key/tier without the fetch tool — retry search-only so the
        # search still completes rather than failing outright.
        status_cb("web_fetch unavailable on this API key — using search only.")
        headers.pop("anthropic-beta", None)
        body["tools"] = [t for t in body["tools"]
                         if t.get("name") != "web_fetch"]
        r = requests.post(API_URL, headers=headers, json=body,
                          timeout=600 if deep else 300)
    if r.status_code != 200:
        raise RuntimeError(f"API error {r.status_code}: {r.text[:300]}")
    data = r.json()
    text = "\n".join(
        blk.get("text", "") for blk in data.get("content", [])
        if blk.get("type") == "text"
    )
    return _parse_listings_json(text)

def _parse_listings_json(text):
    """Extract the JSON array of listings from the model's text response,
    tolerant of markdown fences and surrounding prose."""
    cleaned = text.replace("```json", "").replace("```", "")
    # Single string-aware pass collecting only TOP-LEVEL [...] spans. A '[' or
    # ']' inside a JSON string value (e.g. "notes":"n/a []") is skipped because
    # we're `in_str` there, so it can neither open a span nor be chosen as a
    # start — the previous version scanned from the LAST '[' regardless of
    # whether it sat inside a string, which made `"notes":"no image []"` return
    # an empty list and drop every real listing.
    spans = []          # (start, end) of each balanced top-level array
    depth = 0
    start = None
    in_str = False
    esc = False
    for i, c in enumerate(cleaned):
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "[":
            if depth == 0:
                start = i
            depth += 1
        elif c == "]":
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    spans.append((start, i + 1))
                    start = None
    # v7.0.2 (A7): only an array OF OBJECTS counts. The last top-level
    # array used to win no matter what it held, so a trailing "Sources:
    # [1] ebay.com [2] …" parsed to [2] and a reply like ["no listings"] to
    # a list of strings — verify_listings then called .get() on an int/str
    # and the WHOLE search failed, marketplace results included. Now the
    # last array whose elements are objects wins and non-object elements
    # inside it are dropped.
    for s, e in reversed(spans):        # prefer the LAST top-level array
        try:
            out = json.loads(cleaned[s:e])
        except json.JSONDecodeError:
            continue
        if not isinstance(out, list):
            continue
        objs = [x for x in out if isinstance(x, dict)]
        if objs or not out:
            return objs
    return []

# Signs (in page text) that an auction/listing has ended or is otherwise gone.
_ENDED_MARKERS = (
    "this listing was ended", "this listing has ended", "bidding has ended",
    "this listing sold", "the listing sold", "item sold", "sold for",
    "listing ended", "auction has ended", "auction ended", "no longer available",
    "this item is out of stock", "out of stock", "currently out of stock",
    "ended on", "sale has ended", "this offer has ended",
    "this listing is no longer available", "we looked everywhere",
    "this item is not available", "esta subasta ha finalizado",
    "objet n'est plus disponible",
    # origin-country languages (Finnish, Swedish, Danish, German, Italian,
    # Dutch, Japanese, Russian, Spanish) — common "sold/ended/removed" phrases
    "myyty", "päättynyt",                       # Finnish: sold / ended
    "såld", "avslutad", "auktionen har avslutats",  # Swedish
    "solgt", "afsluttet",                       # Danish/Norwegian
    # German: NOT bare "verkauft" — live multi-quantity eBay.de listings show
    # a sold-counter like "126 verkauft"; only the full ended phrases are safe.
    "wurde verkauft", "bereits verkauft", "beendet", "nicht mehr verfügbar",
    "venduto", "asta terminata", "annuncio non", "scaduto",  # Italian
    "verkocht", "verlopen", "niet meer beschikbaar",  # Dutch
    "落札", "終了", "売り切れ",                    # Japanese: won/ended/sold-out
    "продано", "продан", "снято с продажи", "объявление снято",  # Russian
    # Spanish: NOT bare "vendido" — live eBay.es listings show "34 vendidos";
    # "se ha vendido" / "vendió" (accented, as in "Se vendió el 15 jul.") only
    # appear once a listing has actually ended.
    "se ha vendido", "vendió", "finalizada", "anuncio no disponible",
)
# Words that indicate a page is an error / access wall rather than a listing.
_DEAD_MARKERS = (
    "page not found", "404 not found", "403 forbidden", "access denied",
    "the page you requested", "sorry, we can", "this page isn",
    "no results found", "your access to this site has been limited",
)

# Purchase/bid affordances that appear on LIVE eBay item pages (per language).
# Checked FIRST for eBay URLs: any one of these proves the listing is live, so
# the ended/sold markers above can never falsely kill it — live multi-quantity
# listings legitimately contain sold-counter text like "126 verkauft" /
# "34 vendidos" that would otherwise read as an ended state.
_EBAY_LIVE_SIGNALS = (
    "add to cart", "buy it now", "place bid", "add to watchlist",
    "time left", "watchlisted", "add to basket", "make offer",
    # German
    "sofort-kaufen", "sofort kaufen", "gebot abgeben",
    "in den warenkorb", "auf die beobachtungsliste",
    "preis vorschlagen", "restzeit",
    # French
    "achat immédiat", "achat immediat", "enchérir",
    "ajouter au panier", "ajouter à la liste", "temps restant",
    "faire une offre",
    # Italian
    "compralo subito", "fai un'offerta", "aggiungi al carrello",
    "tempo rimasto",
    # Spanish
    "cómpralo ya", "comprar ahora", "pujar", "añadir a la cesta",
    "tiempo restante", "hacer una oferta",
    # Dutch (eBay.nl also shows a "verkocht" sold-counter on live listings)
    "nu kopen", "doe een bod", "toevoegen aan winkelwagen",
    "resterende tijd",
    # Polish
    "kup teraz",
)

def _verify_listing(it, status_cb):
    """Decide whether to KEEP a listing. Policy: innocent until proven dead.
    Only EVIDENCE of death drops a listing: HTTP 404/410, an explicit
    ended/sold state, or a genuine not-found page. Bot walls, 403s, consent
    pages and other automated-fetch blocks are NOT death — marketplaces serve
    those to programs while the listing is perfectly alive in a browser — so
    those are kept and tagged 'could not verify' instead of dropped."""
    url = str(it.get("url") or "").strip()
    if not url.startswith("http"):
        return False  # no usable URL
    is_ebay = "ebay." in url.lower()

    def _tag_unverified():
        note = str(it.get("notes") or "").strip()
        tag = "could not verify (site blocked automated check)"
        if tag not in note:
            it["notes"] = (note + "; " + tag).strip("; ").strip()

    code, _vbody = _scrape_get(url, lambda _s: None, label="verify",
                               timeout=25, attempts=1)
    if code == 0:
        status_cb(f"  (couldn't verify {url[:60]}; keeping)")
        _tag_unverified()
        return True  # network hiccup — don't punish the listing
    if code in (404, 410):
        status_cb(f"  dropped (gone, HTTP {code}): {url[:70]}")
        return False
    body = (_vbody or "").lower()
    # LIVE-SIGNAL FIRST for eBay: a purchase/bid affordance on the page proves
    # the listing is live RIGHT NOW, so it must be kept before the ended/sold
    # markers get a say — live multi-quantity listings carry sold-counters
    # ("126 verkauft", "34 vendidos") that would otherwise match as ended.
    if is_ebay and body and any(s in body for s in _EBAY_LIVE_SIGNALS):
        return True
    # Explicit ended / sold state -> genuinely dead, drop (any status code).
    if body and any(m in body for m in _ENDED_MARKERS):
        status_cb(f"  dropped (ended/sold): {url[:70]}")
        return False
    # Bot walls / access blocks: the LISTING may be fine; the FETCH was
    # refused. Keep, tagged.
    _WALL_MARKERS = (
        "pardon our interruption", "checking your browser",
        "verify you are a human", "are you a human", "unusual traffic",
        "access denied", "403 forbidden",
        "your access to this site has been limited", "captcha",
        "please enable javascript", "attention required",
    )
    if code != 200 or (body and any(m in body for m in _WALL_MARKERS)):
        status_cb(f"  kept unverified (blocked: HTTP {code}): {url[:70]}")
        _tag_unverified()
        return True
    # Genuine not-found pages disguised as 200.
    _GONE_MARKERS = ("page not found", "404 not found",
                     "the page you requested", "this page isn",
                     "no results found")
    if body and any(m in body for m in _GONE_MARKERS):
        status_cb(f"  dropped (not-found page): {url[:70]}")
        return False
    if is_ebay and body:
        # No purchase/bid affordance was found (the live-signal check above
        # would have returned already). Absence is NOT death — modern eBay
        # pages are often JS-rendered shells — so absence only tags.
        status_cb(f"  kept unverified (no live signal): {url[:70]}")
        _tag_unverified()
    return True

def verify_listings(items, status_cb, max_workers=6):
    """Verify a list of listing dicts in parallel; return only the live ones.
    LPU Lock Bazaar entries are trusted (not fetched) since they come from the
    community feed, not an external marketplace."""
    keep = []
    to_check = []
    for it in items:
        if not isinstance(it, dict):
            continue          # v7.0.2: never let a stray value abort the run
        if (str(it.get("site") or "").strip().lower() == "lpu lock bazaar"
                or it.get("preverified")):
            # Bazaar entries and direct-probe results parsed straight off a
            # marketplace's own LIVE search page are already proof-of-life;
            # re-fetching them just invites bot walls.
            keep.append(it)
        else:
            to_check.append(it)
    if not to_check:
        return keep
    status_cb(f"Verifying {len(to_check)} listing link(s)…")
    _cf = concurrent.futures
    results = {}
    with _cf.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_verify_listing, it, status_cb): i
                for i, it in enumerate(to_check)}
        for fut in _cf.as_completed(futs):
            i = futs[fut]
            try:
                results[i] = fut.result()
            except Exception:
                results[i] = True  # keep on unexpected error
    for i, it in enumerate(to_check):
        if results.get(i, True):
            keep.append(it)
    return keep

# ---------------------------------------------------------------- GUI

class FlatButton(tk.Frame):
    """A modern flat button drawn with a tk.Label so we fully control the
    look (rounded feel via padding, hover/press states, disabled styling).
    ttk buttons can't be styled this cleanly across platforms."""
    def __init__(self, master, text, command=None, kind="primary", **kw):
        # Resolve the palette. Normally the enclosing toplevel is the main
        # LockHunter window (which carries the C_* colors). But when a button
        # is placed inside a secondary Toplevel dialog, that toplevel does NOT
        # have the C_* attributes — so fall back to the LockHunter class, which
        # defines them. This is what makes buttons render inside dialogs.
        colors = master.winfo_toplevel()
        if not hasattr(colors, "C_ACCENT"):
            colors = LockHunter
        self._top = colors
        self._c = {
            "primary": (colors.C_ACCENT, "#20140a", colors.C_ACCENT2),
            "ghost":   (colors.C_PANEL2, colors.C_TEXT, colors.C_LINE),
            "subtle":  (colors.C_PANEL2, colors.C_TEXT, colors.C_LINE),
            # outline: transparent-ish body with amber text — used for the
            # action buttons that toggle enabled/disabled, so the enabled
            # state reads clearly as "active" (amber) vs greyed when off.
            "outline": (colors.C_PANEL2, colors.C_ACCENT, colors.C_LINE),
        }[kind]
        bg, fg, hover = self._c
        super().__init__(master, bg=bg, highlightthickness=1,
                         highlightbackground=colors.C_LINE,
                         highlightcolor=colors.C_LINE, bd=0, **kw)
        self._bg, self._fg, self._hover = bg, fg, hover
        self._kind = kind
        self._enabled = True
        self.command = command
        self.lbl = tk.Label(self, text=text, bg=bg, fg=fg,
                            font=("Segoe UI Semibold", 10), padx=16, pady=7,
                            cursor="hand2")
        self.lbl.pack(fill="both", expand=True)
        for w in (self, self.lbl):
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
            w.bind("<Button-1>", self._on_press)
            w.bind("<ButtonRelease-1>", self._on_release)

    def _on_enter(self, _=None):
        if self._enabled:
            self.configure(bg=self._hover); self.lbl.configure(bg=self._hover)
    def _on_leave(self, _=None):
        if self._enabled:
            self.configure(bg=self._bg); self.lbl.configure(bg=self._bg)
    def _on_press(self, _=None):
        if self._enabled:
            self._pressed = True
            self.lbl.configure(padx=16, pady=8)
    def _on_release(self, evt=None):
        was = getattr(self, "_pressed", False)
        self._pressed = False
        if not (self._enabled and self.command and was):
            return          # stray release, or the press happened elsewhere
        self.lbl.configure(padx=16, pady=7)
        # Dragging off a button before letting go is how every real button is
        # cancelled. Tk's implicit grab still delivers the release here, with
        # coordinates outside the widget — so check them.
        try:
            w, h = self.winfo_width(), self.winfo_height()
            x, y = evt.x, evt.y
            if evt.widget is self.lbl:
                x += self.lbl.winfo_x()
                y += self.lbl.winfo_y()
            if not (0 <= x < w and 0 <= y < h):
                return
        except Exception:
            pass
        self.command()

    def set_enabled(self, on):
        self._enabled = bool(on)
        top = self._top
        if self._enabled:
            self.configure(bg=self._bg, highlightbackground=top.C_ACCENT
                           if self._kind == "outline" else top.C_LINE)
            self.lbl.configure(bg=self._bg, fg=self._fg, cursor="hand2")
        else:
            # dimmer than the panel so it clearly reads as inactive
            self.configure(bg=top.C_PANEL, highlightbackground=top.C_LINE)
            self.lbl.configure(bg=top.C_PANEL, fg=top.C_MUTE, cursor="arrow")

    def set_highlight(self, color):
        """Enable the button and colour its text/border with `color`
        (e.g. light blue when a Lock Bazaar match is found)."""
        self._enabled = True
        self._fg = color
        self.configure(bg=self._bg, highlightbackground=color)
        self.lbl.configure(bg=self._bg, fg=color, cursor="hand2")
    # ttk-compatible shims so existing enable/disable calls keep working
    def config(self, **kw):
        if "state" in kw:
            self.set_enabled(kw.pop("state") != "disabled")
        if "text" in kw:
            self.lbl.configure(text=kw.pop("text"))
        if kw:
            super().configure(**kw)
    configure = config
    def __setitem__(self, k, v): self.config(**{k: v})
    def __getitem__(self, k):
        if k == "state":
            return "normal" if self._enabled else "disabled"
        return super().__getitem__(k)


class Tooltip:
    """A lightweight hover tooltip: a borderless Toplevel that appears after a
    short delay when the pointer enters a widget and hides when it leaves.

    It binds with add="+" so it never clobbers a widget's own <Enter>/<Leave>
    handlers, and it deliberately works on DISABLED widgets too — a greyed-out
    FlatButton still receives the crossing events, which is the whole point:
    several of these explain a button precisely while it is greyed out. Because
    a FlatButton is a frame with a child label, the enter/leave handlers are
    bound across the whole widget subtree and the hide is debounced, so moving
    between the frame and its label doesn't make the tip flicker."""
    def __init__(self, widget, text, wraplength=360, delay=450):
        self.widget = widget
        self.text = text
        self.wraplength = wraplength
        self.delay = delay
        self._show_after = None
        self._hide_after = None
        self._tip = None
        self._bind(widget)

    def _bind(self, w):
        w.bind("<Enter>", self._on_enter, add="+")
        w.bind("<Leave>", self._on_leave, add="+")
        # dismiss on any click. <Button-1> is bound explicitly as well as the
        # generic <ButtonPress> because a FlatButton binds its own <Button-1>,
        # and Tk's most-specific-match rule would otherwise let that shadow the
        # generic one — so a left-click on a button wouldn't hide the tip.
        w.bind("<ButtonPress>", self._force_hide, add="+")
        w.bind("<Button-1>", self._force_hide, add="+")
        for ch in w.winfo_children():
            self._bind(ch)

    def set_text(self, text):
        """Update the tip text (e.g. when a button's meaning changes)."""
        self.text = text

    def _on_enter(self, _e=None):
        # cancel a pending hide first — this is what makes crossing from the
        # frame onto its child label (or back) not flicker the tip
        if self._hide_after is not None:
            try:
                self.widget.after_cancel(self._hide_after)
            except Exception:
                pass
            self._hide_after = None
        if self._tip is None and self._show_after is None:
            self._show_after = self.widget.after(self.delay, self._show)

    def _on_leave(self, _e=None):
        if self._show_after is not None:
            try:
                self.widget.after_cancel(self._show_after)
            except Exception:
                pass
            self._show_after = None
        # small grace period so a crossing into a child widget doesn't hide it
        if self._hide_after is None:
            self._hide_after = self.widget.after(120, self._force_hide)

    def _force_hide(self, _e=None):
        for attr in ("_show_after", "_hide_after"):
            v = getattr(self, attr)
            if v is not None:
                try:
                    self.widget.after_cancel(v)
                except Exception:
                    pass
                setattr(self, attr, None)
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None

    def _show(self):
        self._show_after = None
        if self._tip is not None or not self.text:
            return
        try:
            if not self.widget.winfo_ismapped():
                return
            x = self.widget.winfo_rootx() + 14
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except Exception:
            return
        colors = self.widget.winfo_toplevel()
        bg = getattr(colors, "C_PANEL2", "#272e35")
        fg = getattr(colors, "C_TEXT", "#eceef0")
        line = getattr(colors, "C_LINE", "#3a444d")
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.configure(bg=line)          # 1px border = the line colour showing through
        try:
            tip.wm_attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(tip, text=self.text, bg=bg, fg=fg, font=("Segoe UI", 9),
                 justify="left", wraplength=self.wraplength,
                 padx=10, pady=7).pack(padx=1, pady=1)
        tip.wm_geometry(f"+{x}+{y}")
        self._tip = tip


# ==================== Walled-sites companion bridge (Option 2) ==============
# Six marketplaces sit behind DataDome-class walls that refuse Lock Hunter's
# own network code — proven live: a real browser NAVIGATION passes, but a
# background fetch carrying the very same cookie still returns HTTP 403. The
# optional companion Chrome extension rides the user's real browser to
# navigate those searches, read the rendered listings, and post them back here
# through a loopback-only (127.0.0.1) bridge, where they merge into the results
# table like any other source. It is FULLY OPT-IN and additive: with the
# extension off or not connected, this code never runs and the app behaves
# exactly as before (the walled sites' own probes just 403 fast, as today).
_WALLED_SEARCHES = {
    # site label (as shown in the results table) -> search-URL template ({q})
    "Leboncoin":    "https://www.leboncoin.fr/recherche?text={q}",
    "Etsy":         "https://www.etsy.com/search?q={q}",
    "Allegro":      "https://allegro.pl/listing?string={q}",
    "DoneDeal":     "https://www.donedeal.ie/all?words={q}",
    "Gumtree (AU)": "https://www.gumtree.com.au/s-search?keyword={q}",
    "Skelbiu":      "https://www.skelbiu.lt/skelbimai/?keywords={q}",
}
# A real browser navigates one page at a time, so a 255-lock wishlist across
# six walled sites would be an endless marathon — cap how many locks a single
# hunt hands to the extension (single searches are always the one lock).
_WALLED_HUNT_CAP = 25


def _walled_targets(lock_name):
    """The walled-site {lock, site, url} search targets for one lock name."""
    q = urllib.parse.quote_plus((lock_name or "").strip())
    return [{"lock": lock_name, "site": site, "url": tmpl.format(q=q)}
            for site, tmpl in _WALLED_SEARCHES.items()]


class _WalledBridge:
    """A loopback-ONLY HTTP server the companion browser extension talks to.

    Security model (matches the design doc): binds 127.0.0.1 only (never
    reachable off the machine); every request must carry the shared token,
    compared in constant time; the token is a long random secret the user
    pairs once (shown as a pairing code). Endpoints, all token-gated:
        GET  /hello    -> {ok, app, version, sites}   (connection check)
        GET  /jobs     -> long-poll (~25s); {jobs:[job]} or {jobs:[]}
        POST /results  -> {ok, accepted}              (extension posts listings)
        POST /captcha  -> {ok}                         (extension reports a wall)
    A request touching the server updates last_poll, so "connected" == a poll
    within the last ~35s (the extension re-polls immediately after each cycle).
    """
    PORTS = (8756, 8757, 8758, 8759, 8760)

    def __init__(self, token, on_results, on_captcha=None, version=""):
        self._token = str(token)
        self._on_results = on_results
        self._on_captcha = on_captcha
        self._version = version
        self._jobs = queue.Queue()
        self._srv = None
        self.port = None
        self.last_poll = 0.0

    def start(self):
        import http.server
        import socketserver
        if self._srv is not None:
            return True
        bridge = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass    # never spam stdout

            def _authed(self, params):
                import hmac
                supplied = (params.get("token", [""])[0]
                            or self.headers.get("X-LH-Token", ""))
                # compare on BYTES: hmac.compare_digest raises on non-ASCII
                # str, and a hostile caller could put non-ASCII in the token to
                # trigger that in the (unauthenticated) auth path
                try:
                    return hmac.compare_digest(str(supplied).encode("utf-8"),
                                               bridge._token.encode("utf-8"))
                except Exception:
                    return False

            def _reply(self, code, obj):
                body = json.dumps(obj).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Headers",
                                     "Content-Type, X-LH-Token")
                    self.send_header("Access-Control-Allow-Methods",
                                     "GET, POST, OPTIONS")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def do_OPTIONS(self):
                self._reply(200, {"ok": True})

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                if not self._authed(params):
                    self._reply(401, {"ok": False, "error": "bad token"})
                    return
                bridge.last_poll = time.time()
                if u.path == "/hello":
                    self._reply(200, {"ok": True, "app": "lockhunter",
                                      "version": bridge._version,
                                      "sites": list(_WALLED_SEARCHES)})
                elif u.path == "/jobs":
                    try:
                        job = bridge._jobs.get(timeout=25)
                    except queue.Empty:
                        job = None
                    self._reply(200, {"jobs": [job] if job else []})
                else:
                    self._reply(404, {"ok": False})

            def do_POST(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                if not self._authed(params):
                    self._reply(401, {"ok": False, "error": "bad token"})
                    return
                bridge.last_poll = time.time()
                try:
                    n = int(self.headers.get("Content-Length", 0) or 0)
                    raw = self.rfile.read(n) if n else b""
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except Exception:
                    payload = {}
                # v7.0.3: valid JSON is not necessarily an OBJECT. A body of
                # `null`, `[]` or `"x"` parses without raising, so the except
                # above never fires, and the first payload.get() below dies
                # with AttributeError - dropping the connection and printing a
                # traceback. Reproduced against a live server on the LAN.
                if not isinstance(payload, dict):
                    payload = {}
                if u.path == "/results":
                    accepted = 0
                    try:
                        accepted = bridge._on_results(payload) or 0
                    except Exception:
                        accepted = 0
                    self._reply(200, {"ok": True, "accepted": accepted})
                elif u.path == "/captcha":
                    if bridge._on_captcha:
                        try:
                            bridge._on_captcha(payload)
                        except Exception:
                            pass
                    self._reply(200, {"ok": True})
                else:
                    self._reply(404, {"ok": False})

        class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        last_err = None
        for p in self.PORTS:
            try:
                self._srv = _Server(("127.0.0.1", p), Handler)
                self.port = p
                break
            except OSError as ex:
                last_err = ex
                self._srv = None
        if self._srv is None:
            raise last_err or OSError("no free loopback port")
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return True

    def stop(self):
        srv, self._srv, self.port = self._srv, None, None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass

    def enqueue(self, job):
        self._jobs.put(job)

    def connected(self, within=35.0):
        return self.last_poll > 0 and (time.time() - self.last_poll) < within


# ============================================================================
# Phone companion LAN server (Option: home-Wi-Fi live search) — v6.2.0
# ----------------------------------------------------------------------------
# ADDITIVE. Nothing here touches the existing loopback extension bridge
# (_WalledBridge, 127.0.0.1) or any existing search path. This is a SECOND
# server, bound to the LAN, that (a) serves the phone companion page and
# (b) runs the desktop's own free-search pipeline (eBay + top marketplaces,
# no AI, no Facebook) on behalf of the phone. Token-gated on every /api/*.
#
# This block is developed and tested standalone, then spliced verbatim into
# lock_hunter.py. In lock_hunter.py the names it calls (_search_terms,
# search_bazaar_direct, search_ebay_api, ebay_api_enabled, search_ebay_direct,
# run_extra_marketplace_probes, _origin_for_lock, _canon_listing_url, log)
# are module-level and already defined above it.
# ============================================================================

def _lan_ip():
    """Best-effort primary LAN IPv4 of this machine, as a string ('' if
    unknown). Uses the standard UDP-connect trick: no packet is actually sent
    (UDP connect just sets the socket's default peer), it just makes the OS
    pick the source interface it WOULD use to reach an off-link address. The
    target 192.0.2.1 is TEST-NET-1 (RFC 5737) — guaranteed non-routable, so
    this never touches the network. Falls back to the hostname's A record."""
    import socket
    ip = ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("192.0.2.1", 9))
            ip = s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        ip = ""
    if not ip or ip.startswith("127."):
        try:
            cand = socket.gethostbyname(socket.gethostname())
            if cand and not cand.startswith("127."):
                ip = cand
        except Exception:
            pass
    return ip or ""


def _phone_medians(names):
    """Deal-score medians for the phone (v6.2.5): the SAME listing_history
    query, USD normalization, and >=_DEAL_MIN_POINTS threshold the desktop's
    _refresh_table uses — so '✓ deal' means the identical thing on both."""
    out = {}
    try:
        rates = _usd_rates() or {}
        names = list({str(n) for n in (names or []) if n})
        if not rates or not names:
            return out
        hist = {}
        conn = db()
        try:
            for cs in range(0, len(names), 400):
                chunk = names[cs:cs + 400]
                qm = ",".join("?" * len(chunk))
                for ln, pr, curc in conn.execute(
                        "SELECT lock_name, price, currency FROM "
                        f"listing_history WHERE lock_name IN ({qm})",
                        tuple(chunk)):
                    u = _usd_estimate(pr, curc, rates)
                    if u is not None:
                        hist.setdefault(_fold(ln or ""), []).append(u)
        finally:
            try:
                conn.close()
            except Exception:
                pass
        for fk, vals in hist.items():
            if len(vals) >= _DEAL_MIN_POINTS:
                out[fk] = _median(vals)
    except Exception as e:
        log(f"phone medians failed: {e}")
    return out


def _phone_rarity(names):
    """Rarity stars per searched lock name (v6.2.5) — same MIN(owner_count)
    per name + star bands as the desktop's Rarity column."""
    out = {}
    try:
        folds = {_fold(str(n)) for n in (names or []) if n}
        folds.discard("")
        if not folds:
            return out
        conn = db()
        try:
            for nm, cnt in conn.execute(
                    "SELECT name, MIN(owner_count) FROM locks"
                    " WHERE owner_count IS NOT NULL GROUP BY name"):
                fk = _fold(nm or "")
                if fk in folds:
                    out[fk] = _rarity_stars(cnt)
        finally:
            try:
                conn.close()
            except Exception:
                pass
    except Exception as e:
        log(f"phone rarity failed: {e}")
    return out


def _phone_record_results(kind, lock_name, rows):
    """Phone searches feed the SAME permanent listing_history the desktop's
    do (v6.2.5) — deal medians, "times seen" and typical prices learn from
    phone hunts too — same row shape, same _looks_like_lock_listing gate,
    same prune. The LIVE `listings` table is deliberately NOT touched: that
    is the desktop's current-results view, and a phone search must never
    clobber what's on the PC screen. Each phone search also lands in the
    `searches` log with a "(phone)" status."""
    try:
        conn = db()
        try:
            now = datetime.datetime.now().isoformat(timespec="seconds")
            for it in (rows or []):
                if not isinstance(it, dict):
                    continue
                site = it.get("site", "")
                if not _looks_like_lock_listing(
                        lock_name, it.get("title", ""), site):
                    continue
                price = str(it.get("price", ""))
                cur = _resolve_currency(price, it.get("currency", ""), site)
                vals = (lock_name, it.get("title", ""), price, cur,
                        str(it.get("condition", "")).lower(), site,
                        _canon_listing_url(it.get("url", "")),
                        _default_location(site, it.get("location")),
                        str(it.get("shipping", "unknown")).lower(),
                        it.get("notes", ""),
                        str(it.get("seller", "") or ""),
                        str(it.get("image", "") or ""), now,
                        _norm_posted_at(it.get("posted_at", "")))
                try:
                    conn.execute(
                        "INSERT OR IGNORE INTO listing_history(lock_name,"
                        "title,price,currency,condition,site,url,location,"
                        "shipping,notes,seller,image_url,found_at,posted_at)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
                except sqlite3.Error:
                    pass
            conn.execute(
                "INSERT INTO searches(lock_name,condition,exclude_pickup,"
                "results,started_at,finished_at,status)"
                " VALUES(?,?,?,?,?,?,?)",
                (lock_name, "Both", 0, len(rows or []), now, now,
                 f"ok ({kind})"))
            _prune_listing_history(conn)
            conn.commit()
        finally:
            try:
                conn.close()
            except Exception:
                pass
    except Exception as e:
        log(f"phone history record failed: {e}")


def _phone_hide_url(url):
    """'Never show again' FROM the phone (v6.2.5): same hide_listings()
    store the desktop right-click uses, so the dismissal is shared."""
    try:
        return hide_listings([url])
    except Exception as e:
        log(f"phone hide failed: {e}")
        return 0


def _phone_collection():
    """The PC's saved own/wishlist for the phone's Collection tab (v6.2.8).
    Read fresh from my_collection on every request, so a profile refresh on
    the desktop shows on the phone's next sync. Local database only.

    v6.2.11 (review C18): a failed database read used to come back as an
    EMPTY collection, and the phone then told the user to import their
    profile first. Now it answers {"ok": False, "error": ...} so the phone
    server can say what actually happened."""
    own, wish = [], []
    try:
        conn = db()
        try:
            for lid, st in conn.execute(
                    "SELECT lock_id, status FROM my_collection"):
                if st == "own":
                    own.append(str(lid))
                elif st == "wishlist":
                    wish.append(str(lid))
        finally:
            conn.close()
    except Exception as e:
        log(f"phone collection read failed: {e}")
        return {"ok": False,
                "error": f"the PC couldn't read its saved collection ({e})"}
    cfg = load_cfg() or {}
    return {"ok": True, "own": sorted(own), "wish": sorted(wish),
            "url": str(cfg.get("profile_url") or ""),
            "synced": str(cfg.get("profile_synced") or "")}


def _phone_fetch_profile(uid, fresh=False):
    """Read a member's collection for the phone — the PC asks LPU's profile
    service with the app token (fetch_other_profile, v7.0.1; cached ten
    minutes per member unless fresh). Used by the Compare tab and, since
    phone page v1.8.5, for the phone's OWN collection: a browser cannot call
    LPU's service cross-origin, so the PC does that read for it. Raises
    ProfileApiError with a message fit to show."""
    return fetch_other_profile(uid, fresh=fresh)


def _phone_hidden_urls():
    """The desktop's 'Never show again' listing URLs (canonical form), for
    the phone server (v6.2.4, per Ferf): a listing dismissed on the PC must
    never resurface in a phone search or batch hunt. Fresh DB read per job."""
    try:
        conn = db()
        try:
            return {r[0] for r in conn.execute(
                "SELECT url FROM hidden_listings") if r[0]}
        finally:
            try:
                conn.close()
            except Exception:
                pass
    except Exception as e:
        log(f"phone hidden-urls read failed: {e}")
        return set()


def _phone_wishlist_list():
    """The PC's wishlist, shaped for the phone's batch hunt (v6.2.3):
    [{name, belt}], name-sorted, fresh DB read per call."""
    out = []
    try:
        conn = db()
        try:
            for name, belt in conn.execute(
                    "SELECT l.name, COALESCE(l.belt, '')"
                    " FROM my_collection m JOIN locks l ON l.id = m.lock_id"
                    " WHERE m.status = 'wishlist'"
                    " AND COALESCE(l.name, '') != ''"
                    " ORDER BY l.name COLLATE NOCASE"):
                out.append({"name": name, "belt": belt or ""})
        finally:
            try:
                conn.close()
            except Exception:
                pass
    except Exception as e:
        log(f"phone wishlist list failed: {e}")
        return []
    return out


def _phone_priority_list():
    """The PC's priority list, shaped for the phone companion (v6.2.2, per
    Ferf: "why can't it show me my computer priority list?"): catalog
    priorities (name + belt) then hand-added customs, name-sorted. Fresh DB
    read per call — star/unstar on the PC shows up on the phone's next
    refresh. Returns [] on any problem (the phone hides the card)."""
    out = []
    try:
        conn = db()
        try:
            for name, belt in conn.execute(
                    "SELECT l.name, COALESCE(l.belt, '')"
                    " FROM priority_locks p JOIN locks l ON l.id = p.lock_id"
                    " WHERE COALESCE(l.name, '') != ''"
                    " ORDER BY l.name COLLATE NOCASE"):
                out.append({"name": name, "belt": belt or ""})
            for _k, n in custom_lock_rows(conn):
                out.append({"name": n, "belt": ""})
        finally:
            try:
                conn.close()
            except Exception:
                pass
    except Exception as e:
        log(f"phone priority list failed: {e}")
        return []
    return out


def _run_phone_search(lock_name, belt, status_cb, deep=False):
    """Headless port of the desktop's FREE search path (_worker's no-key,
    no-AI, no-Facebook assembly): the Lock Bazaar direct feed + eBay (API when
    credentials are set, plus the direct page probe) + the ~34 no-key
    marketplace probes, run over each expanded query component. Returns a flat
    list of result dicts (same shape the GUI/DB use: title, price, currency,
    condition, site, url), de-duped by canonical URL. Every site failing
    degrades to nothing; a status string is sent to status_cb for progress.
    Runs synchronously on the caller's (server worker) thread."""
    rows, seen = [], set()

    def add(items):
        for it in (items or []):
            if not isinstance(it, dict):
                continue
            u = str(it.get("url") or "").strip()
            key = _canon_listing_url(u) if u else (
                str(it.get("title", "")) + "|" + str(it.get("site", "")))
            if key in seen:
                continue
            seen.add(key)
            rows.append(it)

    components = _search_terms(lock_name)
    if len(components) > 1:
        status_cb(f"Searching {len(components)} names: {', '.join(components)}")

    # Lock Bazaar direct feed for the whole name (matches _worker).
    try:
        bz = search_bazaar_direct(lock_name, status_cb, belt=belt)
        if bz:
            add(bz)
            status_cb(f"Lock Bazaar: {len(bz)} match(es)")
    except Exception as ex:
        status_cb(f"Lock Bazaar error: {ex}")

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=8)
    try:
        futs = []
        for comp in components:
            origin = _origin_for_lock(comp)
            if ebay_api_enabled():
                futs.append(("eBay API", comp, pool.submit(
                    search_ebay_api, comp, status_cb, deep, origin)))
            futs.append(("Direct eBay probe", comp, pool.submit(
                search_ebay_direct, comp, status_cb, deep, origin)))
        # No-key marketplace sweep on this thread, overlapping the eBay futures.
        for comp in components:
            origin = _origin_for_lock(comp)
            try:
                extra = run_extra_marketplace_probes(
                    comp, status_cb, origin=origin, deep=deep)
                if extra:
                    add(extra)
                    status_cb(f"Marketplaces [{comp}]: {len(extra)} candidate(s)")
            except Exception as ex:
                status_cb(f"marketplace probe error: {ex}")
        for label, comp, fut in futs:
            try:
                got = fut.result()
                if got:
                    add(got)
                    status_cb(f"{label} [{comp}]: {len(got)} candidate(s)")
            except Exception as ex:
                status_cb(f"{label} error: {ex}")
    finally:
        pool.shutdown(wait=False)
    return rows


class _PhoneServer:
    """A LAN-facing HTTP server for the phone companion. Distinct from the
    loopback _WalledBridge: this one binds the LAN (0.0.0.0) so a phone on the
    same Wi-Fi can reach it, serves the companion page, and runs searches.

    Security model: binds 0.0.0.0 on a fixed port range. The page itself
    (GET /, /index.html) is served un-gated (a static page is not sensitive,
    and you must load it before you can hold the token). EVERY /api/* endpoint
    requires the shared token (a 128-bit secret, constant-time compared),
    supplied as ?token= or the X-LH-Token header. Only ONE search runs at a
    time (mirrors the desktop's one-writer rule); a new search supersedes any
    finished job but is refused while one is still running.

        GET  /               -> the companion page (text/html)
        GET  /index.html     -> same
        GET  /api/hello       -> {ok, app, version, profile:{url,uid}} (gated)
        GET  /api/priority    -> {ok, locks:[{name,belt}]}             (gated)
        GET  /api/wishlist    -> {ok, locks:[{name,belt}]}             (gated)
        POST /api/batch       -> {ok, job, total}; body {list}          (gated)
        POST /api/cancel      -> {ok}; body {job} (stops between locks) (gated)
        POST /api/hide        -> {ok}; body {url} — shared Never-show-again (gated)

    Results honor the PC's "Never show again" list (v6.2.4): dismissed
    listings are dropped server-side before rows ever reach the phone.
        POST /api/search      -> {ok, job} ; body {lock, belt}          (gated)
        GET  /api/status?job= -> {state, progress[], results[], count}  (gated)
    """
    PORTS = (8761, 8762, 8763, 8764, 8765)
    MAX_PROGRESS = 200

    def __init__(self, token, page_bytes=b"", version="", profile=None,
                 run_search=None, bind_host="0.0.0.0", get_priority=None,
                 get_wishlist=None, get_hidden=None, get_medians=None,
                 get_rarity=None, get_baseline=None, record_results=None,
                 hide_url=None, get_collection=None, fetch_profile=None):
        self._token = str(token)
        self._page = page_bytes or b""
        self._version = version
        self._profile = dict(profile or {})   # {"url":..., "uid":...}
        # injectable for tests; defaults to the module-level runner
        self._run_search = run_search or _run_phone_search
        # v6.2.2/v6.2.3: live PC lists for the phone (called fresh per
        # request; None -> the endpoint answers with an empty list)
        self._get_priority = get_priority
        self._get_wishlist = get_wishlist
        # v6.2.4: the PC's "Never show again" URLs — dismissed listings are
        # dropped from phone results server-side (single AND batch)
        self._get_hidden = get_hidden
        # v6.2.5 parity sweep: deal medians, rarity stars, wishlist "only
        # new" baseline (read-only), history recording, hide-from-phone
        self._get_medians = get_medians
        self._get_rarity = get_rarity
        self._get_baseline = get_baseline
        self._record_results = record_results
        self._hide_url_fn = hide_url
        # v6.2.8: the phone no longer reads LPU's database itself. Its
        # Collection tab takes the PC's saved own/wishlist (get_collection ->
        # {"own": [...], "wish": [...]}) and its Compare tab asks the PC to
        # read the other member THROUGH LPU's profile service (fetch_profile
        # (uid) -> (own, wish), raising ProfileApiError on failure).
        self._get_collection = get_collection
        self._fetch_profile = fetch_profile
        # v6.2.11 (review C8): at most ONE compare read in flight on the PC
        # at a time — a second /api/compare while one is running gets 409
        # instead of a second live LPU read.
        self._compare_lock = threading.Lock()
        self._bind_host = bind_host
        self._srv = None
        self.port = None
        self.last_poll = 0.0
        self._jobs = {}          # id -> {state, progress[], results[], count, at}
        self._job_seq = 0
        self._active = None      # id of the currently-running job, or None
        self._lock = threading.Lock()

    # ---- job lifecycle ----------------------------------------------------
    def _new_job(self, lock_name, belt):
        with self._lock:
            if self._active is not None:
                return None, self._active     # refuse: one already running
            self._job_seq += 1
            jid = f"s{self._job_seq}"
            self._jobs[jid] = {"state": "running", "progress": [],
                               "results": [], "count": 0, "lock": lock_name}
            # keep only the few most recent jobs — order by the numeric seq, not
            # lexically (else s10 < s2 would evict newer jobs).
            if len(self._jobs) > 6:
                def _seq(k):
                    try:
                        return int(k[1:])
                    except Exception:
                        return -1
                for old in sorted(self._jobs, key=_seq)[:-6]:
                    if old != jid:
                        self._jobs.pop(old, None)
            self._active = jid
        try:
            threading.Thread(target=self._job_worker,
                             args=(jid, lock_name, belt), daemon=True).start()
        except Exception:
            # the worker never ran, so nothing will clear _active — undo it here
            # or every future search is stuck on 409.
            with self._lock:
                if self._active == jid:
                    self._active = None
                self._jobs.pop(jid, None)
            return None, None
        return jid, None

    def _job_worker(self, jid, lock_name, belt):
        def status_cb(msg):
            try:
                s = str(msg)
            except Exception:
                return
            with self._lock:
                j = self._jobs.get(jid)
                if j is None:
                    return
                j["progress"].append(s)
                if len(j["progress"]) > self.MAX_PROGRESS:
                    del j["progress"][:-self.MAX_PROGRESS]
        try:
            # Per Ferf (v6.2.1): phone searches ALWAYS run deep — there is
            # no checkbox on the phone, and the server forces it so even an
            # older companion page gets the deep sweep.
            results = self._run_search(lock_name, belt, status_cb,
                                       deep=True) or []
            # v6.2.4: dismissed-on-PC listings never reach the phone
            results = self._drop_hidden(results, self._hidden_set())
            # v6.2.5: full desktop-parity tags (deal/rarity/loc + the
            # v6.2.1 lockish/USD), then feed the PC's permanent history
            med = self._call_safe(self._get_medians, [lock_name],
                                  default={}) or {}
            rar = self._call_safe(self._get_rarity, [lock_name],
                                  default={}) or {}
            self._enrich(lock_name, results, med, rar, None)
            self._call_safe(self._record_results, "phone", lock_name,
                            results)
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["results"] = results
                    j["count"] = len(results)
                    j["state"] = "done"
        except Exception as ex:
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["state"] = "error"
                    j["progress"].append(f"search failed: {ex}")
        finally:
            with self._lock:
                if self._active == jid:
                    self._active = None

    def _job_snapshot(self, jid, since=None):
        """State + results for one job.

        v7.0.2 (C2): with `since` the reply carries only the rows added AFTER
        that many (results are append-only), plus `since` echoed back so the
        phone knows the answer is a delta and `count` for the running total.
        A poll used to resend the WHOLE result list every second — megabytes
        per second over Wi-Fi on a long batch hunt. Without `since` (an older
        phone page) the full list is returned exactly as before."""
        with self._lock:
            j = self._jobs.get(jid)
            if j is None:
                return None
            rows = j["results"]
            snap = {"state": j["state"], "progress": list(j["progress"]),
                    "count": j["count"]}
            if since is None:
                snap["results"] = list(rows)
            else:
                start = max(0, min(int(since), len(rows)))
                snap["results"] = list(rows[start:])
                snap["since"] = start          # the phone's new base
            if "batch" in j:                       # batch hunts (v6.2.3)
                snap["batch"] = j["batch"]
                snap["total"] = j.get("total", 0)
                snap["done_locks"] = j.get("done_locks", 0)
            return snap

    def _hidden_set(self):
        """The PC's 'Never show again' canonical URLs, read fresh at job
        start (v6.2.4). Empty on any failure — filtering is best-effort,
        never a reason for a search to fail."""
        try:
            return set(self._get_hidden() or []) if self._get_hidden \
                else set()
        except Exception:
            return set()

    @staticmethod
    def _drop_hidden(rows, hidden):
        """Remove rows whose URL (raw or canonical) the PC has dismissed.
        Mirrors the desktop results view's hard filter — these never reach
        the phone at all, in single searches and batch hunts alike."""
        if not hidden:
            return rows
        out = []
        for r in rows or []:
            if not isinstance(r, dict):
                continue
            u = str(r.get("url") or "")
            try:
                cu = _canon_listing_url(u) if u else ""
            except Exception:
                cu = ""
            if u and (u in hidden or (cu and cu in hidden)):
                continue
            out.append(r)
        return out

    @staticmethod
    def _call_safe(fn, *a, default=None):
        try:
            return fn(*a) if fn else default
        except Exception:
            return default

    @staticmethod
    def _enrich(lock_name, rows, medians=None, rarity=None, baseline=None):
        """Per-row tags for the phone — every display verdict the desktop
        computes, computed the same way (v6.2.1 … v6.2.5): lock-context
        flag, USD estimate, '✓ deal' vs the history median, rarity stars,
        display location (site home-country fallback included), and — for
        wishlist batches — NEW-since-the-last-desktop-hunt. Flags, not
        filters: the phone shows/hides reversibly."""
        try:
            fx = _usd_rates() or {}
            fk = _fold(str(lock_name or ""))
            med = (medians or {}).get(fk)
            stars = (rarity or {}).get(fk, "")
            for r in rows:
                if not isinstance(r, dict):
                    continue
                # PER-ROW guard: one odd row (weird location, hostile URL)
                # must never strip the tags off every row after it
                try:
                    r["lockish"] = bool(_looks_like_lock_listing(
                        lock_name, str(r.get("title") or ""),
                        str(r.get("site") or "")))
                    # v7.0.2 (B6): resolve the currency by SITE exactly as
                    # _insert_listing_row does for the desktop — a bare "$"
                    # on Gumtree AU is AUD, "¥" on Taobao is CNY, "kr" on
                    # Tradera is SEK. The raw probe rows carry currency ""
                    # for every scrape probe, so until v7.0.1 the phone's
                    # USD estimate, price filter and ✓ deal used the wrong
                    # currency (or none). The resolved code rides along so
                    # the page can decide whether to show a USD line.
                    cur = _resolve_currency(str(r.get("price") or ""),
                                            str(r.get("currency") or ""),
                                            str(r.get("site") or ""))
                    if cur:
                        r["currency"] = cur
                    _amt, code = _parse_price(r.get("price"), cur)
                    if code:
                        r["cur"] = code       # the code the price resolves to
                    u = _usd_estimate(r.get("price"), cur, fx)
                    if u is not None:
                        r["usd"] = round(u, 2)
                    loc = _display_location(_default_location(
                        str(r.get("site") or ""), r.get("location")))
                    if loc:
                        r["loc"] = loc
                    if stars:
                        r["rarity"] = stars
                    if (med is not None and u is not None
                            and u <= _DEAL_FACTOR * med):
                        r["deal"] = True
                    if baseline is not None:
                        ru = str(r.get("url") or "")
                        try:
                            cu = _canon_listing_url(ru) if ru else ""
                        except Exception:
                            cu = ""
                        if ru and ru not in baseline and \
                                (not cu or cu not in baseline):
                            r["new_since"] = True
                except Exception:
                    continue
        except Exception:
            pass

    def _new_batch_job(self, kind, locks):
        """Start a BATCH hunt (v6.2.3, per Ferf: batch hunting from the
        phone): one job that sweeps every lock on the PC's priority list or
        wishlist, sequentially, deep. Same one-at-a-time rule as single
        searches; cancellable between locks."""
        with self._lock:
            if self._active is not None:
                return None, self._active
            self._job_seq += 1
            jid = f"s{self._job_seq}"
            self._jobs[jid] = {"state": "running", "progress": [],
                               "results": [], "count": 0,
                               "lock": f"batch:{kind}", "batch": kind,
                               "total": len(locks), "done_locks": 0,
                               "cancel": False}
            if len(self._jobs) > 6:
                def _seq(k):
                    try:
                        return int(k[1:])
                    except Exception:
                        return -1
                for old in sorted(self._jobs, key=_seq)[:-6]:
                    if old != jid:
                        self._jobs.pop(old, None)
            self._active = jid
        try:
            threading.Thread(target=self._batch_worker,
                             args=(jid, list(locks)), daemon=True).start()
        except Exception:
            with self._lock:
                if self._active == jid:
                    self._active = None
                self._jobs.pop(jid, None)
            return None, None
        return jid, None

    def _batch_worker(self, jid, locks):
        def status_cb(msg):
            try:
                s = str(msg)
            except Exception:
                return
            with self._lock:
                j = self._jobs.get(jid)
                if j is None:
                    return
                j["progress"].append(s)
                if len(j["progress"]) > self.MAX_PROGRESS:
                    del j["progress"][:-self.MAX_PROGRESS]
        seen = set()
        hidden = self._hidden_set()          # v6.2.4: once per batch
        # v6.2.5: one context fetch for the whole batch
        names = [str((it or {}).get("name") or "") for it in locks]
        medians = self._call_safe(self._get_medians, names, default={}) or {}
        rarity = self._call_safe(self._get_rarity, names, default={}) or {}
        with self._lock:
            _kind = (self._jobs.get(jid) or {}).get("batch")
        baseline = (self._call_safe(self._get_baseline, default=None)
                    if _kind == "wishlist" else None)
        try:
            total = len(locks)
            for i, itm in enumerate(locks):
                # cancel check: NEVER call status_cb while holding the lock
                # (it takes the same non-reentrant lock — instant deadlock;
                # caught by the e2e cancel test)
                with self._lock:
                    j = self._jobs.get(jid)
                    cancelled = (j is None or j.get("cancel"))
                if cancelled:
                    status_cb(f"Batch cancelled after {i}/{total} lock(s).")
                    break
                name = str((itm or {}).get("name") or "").strip()
                belt = str((itm or {}).get("belt") or "").strip()
                if not name:
                    continue
                status_cb(f"[{i + 1}/{total}] {name}…")
                try:
                    rows = self._run_search(name, belt, status_cb,
                                            deep=True) or []
                except Exception as ex:
                    status_cb(f"[{i + 1}/{total}] {name} failed: {ex}")
                    rows = []
                rows = self._drop_hidden(rows, hidden)
                self._enrich(name, rows, medians, rarity, baseline)
                self._call_safe(self._record_results,
                                f"phone batch {_kind}", name, rows)
                fresh = []
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    key = str(r.get("url") or "") or (
                        str(r.get("title", "")) + "|"
                        + str(r.get("site", "")))
                    if key in seen:
                        continue          # same listing matched 2 locks
                    seen.add(key)
                    r["lock"] = name      # group results per lock on phone
                    fresh.append(r)
                with self._lock:
                    j = self._jobs.get(jid)
                    if j is None:
                        break
                    j["results"].extend(fresh)
                    j["count"] = len(j["results"])
                    j["done_locks"] = i + 1
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["state"] = "done"
        except Exception as ex:
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["state"] = "error"
                    j["progress"].append(f"batch failed: {ex}")
        finally:
            with self._lock:
                if self._active == jid:
                    self._active = None

    # ---- server -----------------------------------------------------------
    def start(self):
        import http.server
        import socketserver
        if self._srv is not None:
            return True
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            # bound the read so a stalled/slowloris LAN client can't hold a
            # worker thread forever (this server is on 0.0.0.0, unlike the
            # loopback bridge). BaseHTTPRequestHandler applies this to the
            # connection socket in setup().
            timeout = 12

            def log_message(self, *a):
                pass

            def _authed(self, params):
                import hmac
                if not server._token:          # fail CLOSED on a missing secret
                    return False
                supplied = (params.get("token", [""])[0]
                            or self.headers.get("X-LH-Token", ""))
                try:
                    return hmac.compare_digest(str(supplied).encode("utf-8"),
                                               server._token.encode("utf-8"))
                except Exception:
                    return False

            def _json(self, code, obj):
                # NO CORS headers: the real phone page is served BY this server,
                # so every /api call is same-origin (which never needs CORS and
                # never preflights). Omitting them means a cross-origin page in a
                # browser cannot read these responses even if it guessed the
                # token — free hardening on a LAN-facing listener.
                body = json.dumps(obj).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def _html(self, code, body, ctype="text/html; charset=utf-8"):
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def do_OPTIONS(self):
                self._json(200, {"ok": True})

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                path = u.path
                if path in ("/", "/index.html", "/index.htm"):
                    if server._page:
                        self._html(200, server._page)
                    else:
                        self._html(503, b"Phone page not found on this PC.",
                                   "text/plain; charset=utf-8")
                    return
                if path == "/favicon.ico":
                    self._html(404, b"", "text/plain")
                    return
                if not path.startswith("/api/"):
                    self._html(404, b"Not found", "text/plain; charset=utf-8")
                    return
                if not self._authed(params):
                    self._json(401, {"ok": False, "error": "bad token"})
                    return
                server.last_poll = time.time()
                if path == "/api/hello":
                    self._json(200, {"ok": True, "app": "lockhunter",
                                     "version": server._version,
                                     "profile": server._profile})
                elif path == "/api/priority":
                    # the PC's live priority list (v6.2.2) — read fresh so
                    # a star/unstar on the desktop shows on the next tap
                    try:
                        locks = (server._get_priority() or []
                                 ) if server._get_priority else []
                    except Exception:
                        locks = []
                    self._json(200, {"ok": True, "locks": locks})
                elif path == "/api/wishlist":
                    # the PC's live wishlist (v6.2.3) — for batch hunts
                    try:
                        locks = (server._get_wishlist() or []
                                 ) if server._get_wishlist else []
                    except Exception:
                        locks = []
                    self._json(200, {"ok": True, "locks": locks})
                elif path == "/api/collection":
                    # v6.2.8: the PC's saved own/wishlist for the phone's
                    # Collection tab — the phone no longer reads LPU's
                    # database itself.
                    # v6.2.11 (review C18): a failed PC-side read answers
                    # 500 + the reason instead of an empty collection.
                    try:
                        col = (server._get_collection() or {}
                               ) if server._get_collection else {}
                    except Exception as ex:
                        col = {"ok": False, "error":
                               f"the PC couldn't read its saved collection "
                               f"({ex})"}
                    if col.get("ok") is False:
                        self._json(500, {"ok": False,
                                         "error": str(col.get("error") or
                                                      "collection read failed")})
                    else:
                        self._json(200, {"ok": True,
                                         "own": list(col.get("own") or []),
                                         "wish": list(col.get("wish") or []),
                                         "url": str(col.get("url") or ""),
                                         "synced": str(col.get("synced") or "")})
                elif path == "/api/compare":
                    # v6.2.8: read ANOTHER member's collection for the phone's
                    # Compare tab — the PC does the read (v7.0.1: LPU's
                    # profile service with the app token, fetch_other_profile),
                    # the phone never touches LPU. Errors come back as text
                    # the phone can show. v6.2.11: one compare at a time (409
                    # while one is running); a repeat inside ten minutes is
                    # served from the PC's cache.
                    ouid = str(params.get("uid", [""])[0] or "").strip()
                    # ?fresh=1 skips the ten-minute compare cache (phone page
                    # v1.8.5: the phone's OWN collection must not come back
                    # stale after the member edited it on lpubelts.com)
                    fresh = str(params.get("fresh", [""])[0] or "") in ("1", "true", "yes")
                    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}", ouid):
                        self._json(400, {"ok": False, "kind": "answered",
                                         "error": "bad profile id"})
                    elif not server._fetch_profile:
                        self._json(503, {"ok": False, "kind": "unreachable",
                                         "error":
                                         "the PC can't read profiles yet"})
                    elif not server._compare_lock.acquire(blocking=False):
                        self._json(409, {"ok": False, "kind": "busy", "error":
                                         "the PC is already running a compare "
                                         "— try again in a moment"})
                    else:
                        try:
                            own, wish = server._fetch_profile(ouid, fresh=fresh)
                            self._json(200, {"ok": True,
                                             "own": sorted(own or []),
                                             "wish": sorted(wish or [])})
                        except ProfileApiError as ex:
                            # v1.8.5: SAY whether LPU answered or was never
                            # reached. They are both ProfileApiError, but the
                            # phone must retry/fall back on one and never on
                            # the other — and a connection error's text is a
                            # wall of Python internals (with the token and the
                            # member id in it), unfit for a phone screen.
                            unreachable = str(ex).startswith(
                                "couldn't reach the LPU profile service")
                            self._json(502, {
                                "ok": False,
                                "kind": "unreachable" if unreachable else "answered",
                                "error": ("this PC couldn't reach LPU's profile "
                                          "service — check the PC is online")
                                         if unreachable else str(ex)})
                        except Exception as ex:
                            self._json(502, {"ok": False, "kind": "unreachable",
                                             "error": f"profile read failed "
                                                      f"({ex})"})
                        finally:
                            server._compare_lock.release()
                elif path == "/api/status":
                    jid = params.get("job", [""])[0]
                    # ?since=N -> send only the rows after the first N
                    # (v7.0.2, C2). Anything unparseable means "send all".
                    try:
                        since = int(params.get("since", [""])[0])
                    except (TypeError, ValueError):
                        since = None
                    snap = server._job_snapshot(jid, since)
                    if snap is None:
                        self._json(404, {"ok": False, "error": "no such job"})
                    else:
                        snap["ok"] = True
                        self._json(200, snap)
                else:
                    self._json(404, {"ok": False, "error": "unknown endpoint"})

            def do_POST(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                if not self._authed(params):
                    self._json(401, {"ok": False, "error": "bad token"})
                    return
                server.last_poll = time.time()
                try:
                    n = int(self.headers.get("Content-Length", 0) or 0)
                    # cap the body so a hostile LAN device can't OOM us
                    raw = self.rfile.read(min(n, 65536)) if n else b""
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except Exception:
                    payload = {}
                # v7.0.3: see the walled bridge above - `null`, `[]` and `"x"`
                # are valid JSON but not dicts, and every handler below calls
                # payload.get().
                if not isinstance(payload, dict):
                    payload = {}
                if u.path == "/api/search":
                    lock_name = str(payload.get("lock") or "").strip()[:200]
                    belt = str(payload.get("belt") or "").strip()[:40]
                    if not lock_name:
                        self._json(400, {"ok": False, "error": "no lock name"})
                        return
                    jid, busy = server._new_job(lock_name, belt)
                    if jid is None and busy:
                        self._json(409, {"ok": False, "busy": True,
                                         "job": busy,
                                         "error": "a search is already running"})
                    elif jid is None:
                        self._json(500, {"ok": False,
                                         "error": "couldn't start the search"})
                    else:
                        self._json(200, {"ok": True, "job": jid})
                elif u.path == "/api/batch":
                    # batch hunt over a PC list (v6.2.3)
                    kind = str(payload.get("list") or "").strip()
                    getter = {"priority": server._get_priority,
                              "wishlist": server._get_wishlist}.get(kind)
                    if getter is None:
                        self._json(400, {"ok": False,
                                         "error": "list must be 'priority'"
                                                  " or 'wishlist'"})
                        return
                    try:
                        locks = getter() or []
                    except Exception:
                        locks = []
                    if not locks:
                        self._json(400, {"ok": False,
                                         "error": f"the {kind} list is "
                                                  "empty on the PC"})
                        return
                    jid, busy = server._new_batch_job(kind, locks)
                    if jid is None and busy:
                        self._json(409, {"ok": False, "busy": True,
                                         "job": busy,
                                         "error": "a search is already running"})
                    elif jid is None:
                        self._json(500, {"ok": False,
                                         "error": "couldn't start the batch"})
                    else:
                        self._json(200, {"ok": True, "job": jid,
                                         "total": len(locks)})
                elif u.path == "/api/hide":
                    # "Never show again" from the phone (v6.2.5): shared
                    # store with the desktop right-click
                    hu = str(payload.get("url") or "").strip()[:2000]
                    if not hu.startswith("http"):
                        self._json(400, {"ok": False, "error": "bad url"})
                        return
                    server._call_safe(server._hide_url_fn, hu)
                    self._json(200, {"ok": True})
                elif u.path == "/api/cancel":
                    # stop a batch after its current lock (v6.2.3)
                    jid = str(payload.get("job") or "")
                    with server._lock:
                        j = server._jobs.get(jid)
                        if j is None:
                            self._json(404, {"ok": False,
                                             "error": "no such job"})
                            return
                        j["cancel"] = True
                    self._json(200, {"ok": True})
                else:
                    self._json(404, {"ok": False, "error": "unknown endpoint"})

        class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        last_err = None
        for p in self.PORTS:
            try:
                self._srv = _Server((self._bind_host, p), Handler)
                self.port = p
                break
            except OSError as ex:
                last_err = ex
                self._srv = None
        if self._srv is None:
            raise last_err or OSError("no free LAN port")
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return True

    def stop(self):
        srv, self._srv, self.port = self._srv, None, None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass

    def set_profile(self, profile):
        self._profile = dict(profile or {})

    def connected(self, within=35.0):
        return self.last_poll > 0 and (time.time() - self.last_poll) < within


# ---- minimal mDNS (Bonjour) responder: advertise ONE A record for a .local
# name so the phone can use http://lockhunter.local:<port> instead of the IP.
# Best-effort and fully guarded — if multicast can't be joined (locked-down
# network, another responder, no permission) it silently does nothing and the
# numeric IP path is unaffected. Pure build/parse functions are unit-tested.

def _dns_encode_name(name):
    out = b""
    for part in str(name).rstrip(".").split("."):
        b = part.encode("utf-8")[:63]
        out += bytes([len(b)]) + b
    return out + b"\x00"


def _dns_decode_name(data, offset):
    labels = []
    while offset < len(data):
        ln = data[offset]
        if ln == 0:
            offset += 1
            break
        if ln & 0xC0 == 0xC0:          # compression pointer — stop (we don't follow)
            offset += 2
            break
        offset += 1
        labels.append(data[offset:offset + ln].decode("utf-8", "replace"))
        offset += ln
    return ".".join(labels), offset


def _mdns_build_response(name, ip, ttl=120):
    import struct
    header = struct.pack(">HHHHHH", 0, 0x8400, 0, 1, 0, 0)   # QR=1, AA=1, ancount=1
    ans = _dns_encode_name(name)
    ans += struct.pack(">HHIH", 1, 0x8001, ttl, 4)           # A, IN|cache-flush, ttl, rdlen=4
    ans += bytes(int(x) & 0xFF for x in str(ip).split("."))
    return header + ans


def _mdns_query_names(data):
    """List of (qname_lower, qtype) asked in a packet — [] if it's a response
    or malformed."""
    import struct
    if len(data) < 12:
        return []
    tid, flags, qd, an, ns, ar = struct.unpack(">HHHHHH", data[:12])
    if flags & 0x8000:                 # QR=1 -> a response, ignore
        return []
    out, off = [], 12
    for _ in range(qd):
        nm, off = _dns_decode_name(data, off)
        if off + 4 > len(data):
            break
        qtype, qclass = struct.unpack(">HH", data[off:off + 4])
        off += 4
        out.append((nm.lower(), qtype))
    return out


class _MDNSResponder:
    GROUP = "224.0.0.251"
    PORT = 5353

    def __init__(self, name, ip):
        n = str(name).lower().rstrip(".")
        self.name = n if n.endswith(".local") else n + ".local"
        self.ip = ip
        self._sock = None
        self._stop = False

    def start(self):
        import socket
        import struct
        import threading
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            for opt in ("SO_REUSEADDR", "SO_REUSEPORT"):
                try:
                    s.setsockopt(socket.SOL_SOCKET, getattr(socket, opt), 1)
                except Exception:
                    pass
            s.bind(("", self.PORT))
            mreq = struct.pack("4s4s", socket.inet_aton(self.GROUP),
                               socket.inet_aton("0.0.0.0"))
            s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            self._sock = s
        except Exception:
            self._sock = None
            return False
        threading.Thread(target=self._loop, daemon=True).start()
        return True

    def _loop(self):
        resp = _mdns_build_response(self.name, self.ip)
        while not self._stop and self._sock is not None:
            try:
                data, addr = self._sock.recvfrom(9000)
            except Exception:
                break
            try:
                for qname, qtype in _mdns_query_names(data):
                    if qname == self.name and qtype in (1, 255):   # A or ANY
                        self._sock.sendto(resp, (self.GROUP, self.PORT))
                        break
            except Exception:
                pass

    def stop(self):
        self._stop = True
        s = self._sock
        self._sock = None
        if s is not None:
            try:
                s.close()
            except Exception:
                pass


# ============================================================================
# Photo scrub (v6.4.0) — nightly/manual GENERIC sweep of Tradera + Vinted +
# Leboncoin
# ----------------------------------------------------------------------------
# ADDITIVE. Searches a generic translated term ("hänglås", "lås") instead of a
# lock name, so listings with NO recognizable name — where the underpriced
# rarities hide — get collected as a browsable photo wall: thumbnail, USD
# price underneath, click-through to the listing. Results live in their own
# scrub_listings table (never touches the search-results `listings` table),
# thumbnails in their own capped cache folder, output is a self-contained
# HTML gallery.
#
# Reuses the app's proven machinery: _scrape_get transport, _parse_tradera /
# _ld_or_anchor parsers, _img_near_link thumbnail finder, _sanitize_title,
# _canon_listing_url dedupe keys, and _usd_rates/_usd_estimate conversion.
# Every network-ish dependency is injectable so the whole engine is testable
# offline (fetch=, sleep=, rates=, db_path=, thumbs_dir=, img_get=).
#
# Politeness is a design rule, not an option: one page every PACE seconds
# (jittered), a hard page cap per query, and an immediate stop for the whole
# site on any bot-wall status (403/429/503). Pagination is SELF-VALIDATING:
# candidate page parameters are tried and confirmed by content change — a
# page that repeats the previous page's listings ends the walk instead of
# looping on a wrong guess.
# ============================================================================

_SCRUB_QUERIES = ["hänglås", "lås"]        # fallback when a site lists none
_SCRUB_PAGE_CAP = 20                       # pages per query per site
_SCRUB_EXPIRE_DAYS = 21                    # rows unseen this long get pruned
_SCRUB_THUMB_CAP = 12000                   # max cached thumbnails — sized
                                           # for the 12-site roster (the old
                                           # 4000 stripped photos from half
                                           # of Ferf's 8.5k-card gallery)
_SCRUB_STOP_STATUSES = (403, 429, 503)     # bot-wall -> stop the whole site

_SCRUB_SITES = [
    {
        "site": "Tradera",
        "base": "https://www.tradera.com/search?q={q}",
        # `paging` VERIFIED from the live site's own page-2 URL
        # (…/search?q=Assa&paging=2 — supplied by Ferf, 2026-08-13). The
        # self-validating walk still guards it: a repeated page ends the walk.
        "page_params": ["&paging={p}"],
        "parser": "tradera",
        "currency": "SEK",
        "queries": ["hänglås", "lås"],         # Swedish: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Vinted",
        "base": "https://www.vinted.se/catalog?search_text={q}",
        # `page` LIVE-VERIFIED (page 2 returns a different result set).
        "page_params": ["&page={p}"],
        "parser": "vinted_se",
        "currency": "SEK",
        # v6.9.0: "lås" dropped here — measured on Ferf's real gallery,
        # Vinted's fuzzy search made that query 75% handbags and clothes
        # (676 of 898 Vinted cards had no lock word at all).
        "queries": ["hänglås"],
        "pace": (8.0, 12.0),
    },
    {
        "site": "Leboncoin",
        "base": "https://www.leboncoin.fr/recherche?text={q}",
        # `page` comes from the app's own shipped Leboncoin probe
        # (search_leboncoin_direct walks …&page={p}) — proven code, not a
        # guess. The site is DataDome-walled: the warmed-session transport
        # below beats it some of the time; a 403 night just stops this site
        # cleanly and the others carry on.
        "page_params": ["&page={p}"],
        "parser": "leboncoin",
        "currency": "EUR",
        "queries": ["cadenas", "serrure"],     # French: padlock, lock
        "fetch": "lbc",                        # warmed-session transport
        "pace": (8.0, 12.0),
    },
    # ---- v6.6.0 (per Ferf): the northern-Europe roster ---------------------
    {
        "site": "Finn.no",
        "base": "https://www.finn.no/recommerce/forsale/search?q={q}",
        # `page` LIVE-VERIFIED 2026-08-13: the site's own pagination link is
        # /recommerce/forsale/search?page=2&q=… and returns a fresh set.
        "page_params": ["&page={p}"],
        "parser": "finn",
        "currency": "NOK",
        "queries": ["hengelås", "lås"],        # Norwegian: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "DBA.dk",
        # DBA now runs the same Schibsted 'recommerce' platform as Finn/Tori
        # (LIVE 2026-08-13: /soeg redirects there; its own page-2 link is
        # /recommerce/forsale/search?page=2&q=…).
        "base": "https://www.dba.dk/recommerce/forsale/search?q={q}",
        "page_params": ["&page={p}"],
        "parser": "recommerce",
        "currency": "DKK",
        "queries": ["hængelås", "lås"],        # Danish: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Tori.fi",
        "base": "https://www.tori.fi/recommerce/forsale/search?q={q}",
        # `page` LIVE-VERIFIED 2026-08-13 (site's own page-2 link).
        "page_params": ["&page={p}"],
        "parser": "tori",
        "currency": "EUR",
        "queries": ["riippulukko", "lukko"],   # Finnish: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Huuto.net",
        # Huuto publishes a PUBLIC JSON API — the most stable source there
        # is. Shape LIVE-VERIFIED 2026-08-13: totalCount, items[].title,
        # currentPrice/buyNowPrice, links.alternative (listing URL),
        # images[].links.medium; pagination &page=N in the API's own links.
        "base": "https://api.huuto.net/1.1/items?words={q}",
        "page_params": ["&page={p}"],
        "parser": "huuto_api",
        "currency": "EUR",
        "queries": ["riippulukko", "lukko"],
        "pace": (6.0, 9.0),
    },
    {
        "site": "Osta.ee",
        # The live search form's GET target (verified 2026-08-11 for the name
        # probe; re-verified 2026-08-13, 60 rows/page). NO URL pagination
        # exists — q[start] and q[page] were probed live and do NOT change
        # the page — so each query is a single 60-listing page, by design.
        "base": ("https://www.osta.ee/?fuseaction=search.search"
                 "&q%5Bq%5D={q}&q%5Bshow_items%5D=1"),
        "page_params": [],
        "parser": "osta",
        "currency": "EUR",
        "queries": ["tabalukk", "lukk"],       # Estonian: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Kleinanzeigen",
        # SEO-style URLs, LIVE-VERIFIED 2026-08-13: page 1 is /s-{q}/k0 and
        # page N is /s-seite:{p}/{q}/k0 ("26 - 50 von 1.939 Ergebnissen"
        # confirmed on page 2). ASCII query on purpose — it is the site's
        # own canonical spelling ("vorhaengeschloss").
        "base": "https://www.kleinanzeigen.de/s-{q}/k0",
        "page_url": "https://www.kleinanzeigen.de/s-seite:{p}/{q}/k0",
        "parser": "kleinanzeigen",
        "currency": "EUR",
        "queries": ["vorhaengeschloss"],       # German: padlock. "Schloss"
        "pace": (8.0, 12.0),                   # alone floods with castles.
    },
    {
        "site": "Marktplaats",
        # /q/{q}/ LIVE-VERIFIED 2026-08-13. /p/{p}/ is the site's page-URL
        # form; the mostly-new gate validates it at runtime and simply stops
        # after page 1 if the server ignores it.
        "base": "https://www.marktplaats.nl/q/{q}/",
        "page_url": "https://www.marktplaats.nl/q/{q}/p/{p}/",
        "parser": "marktplaats",
        "currency": "EUR",
        "queries": ["hangslot"],               # Dutch: padlock. "slot" alone
        "pace": (8.0, 12.0),                   # floods with castles/doors.
    },
    # ---- v6.7.0: built from Ferf's SAVED search pages (real markup) --------
    {
        "site": "Blocket",
        # Blocket ALSO moved to the Schibsted recommerce platform — Ferf's
        # saved page (2026-08-13): canonical /recommerce/forsale/search?q=,
        # ?page=N links on the page itself, the exact <article> markup the
        # shared parser reads (54/54 cards parsed with price + photo).
        "base": "https://www.blocket.se/recommerce/forsale/search?q={q}",
        "page_params": ["&page={p}"],
        "parser": "recommerce",
        "currency": "SEK",
        "queries": ["hänglås", "lås"],
        "pace": (6.0, 9.0),
    },
    {
        "site": "Skelbiu",
        # From Ferf's saved page (2026-08-13): ads /skelbimai/<slug>-<id>
        # .html, whole card inside the anchor, pagination in the PATH —
        # /skelbimai/2?keywords=… (page-1 form has no number).
        "base": "https://www.skelbiu.lt/skelbimai/?keywords={q}",
        "page_url": "https://www.skelbiu.lt/skelbimai/{p}?keywords={q}",
        "parser": "skelbiu",
        "currency": "EUR",
        "queries": ["spyna"],                  # Lithuanian: lock/padlock
        "pace": (6.0, 9.0),
    },
]


_SCRUB_PAD_RE = re.compile(
    # explicit padlock words per roster language, incl. antique padlock
    # families (munlås, bultlås) and combination padlocks. schl[öo]ss also
    # matches the German PLURAL (Vorhängeschlösser — measured 2026-08-14).
    r"hängl[åa]s|hengelås|hængelås|riippulukko|tabalukk|padlock|"
    r"vorh[äa]nge?schl[öo]ss|hangschl[öo]ss|hangslot|cadenas|"
    r"munlås|bultlås|pakabinama|kombinations?lås|kombilås|"
    r"kahlelukko|smideslås|"
    # split/spaced Finnish padlock words, measured 2026-08-14:
    # "RIIPPU/MUNA LUKKO", "munalukko" (antique egg padlock)
    r"riippu(?:\s*/\s*muna)?\s*lukko|muna\s?lukko", re.I)

_SCRUB_JUNK_RE = re.compile(
    # KNOWN non-lock families, all observed in Ferf's real 9.5k-card
    # gallery (2026-08-13). Kept deliberately UNambiguous — when in doubt a
    # title stays (tier "other"), it is never junked on a hunch.
    r"rauman[ -]?lukko|jääkiek|fanipaita|"                # hockey club merch
    r"blixtlås|dragkedj|lynlås|glidelås|vetoketju|tõmblukk|zipper|"
    r"cykellås|sykkellås|kædelås|kettinglås|fietsslot|beugelslot|"
    r"kettingslot|insteekslot|rattlås|styrlås|skivbromslås|bremselås|"
    r"motorlås|mc-lås|wirelås|vaijerilukko|spirallås|bygellås|"
    r"tanklås|tanklokk|tanklock(?![a-z])|"
    r"dörr[s]?lås|dørlås|deurslot|door\s?lock|låskista|låskolv|"
    r"cylinderlås|låscylind|sylinderlås|lås\s?cylinder|"
    r"oven\s?lukko|ukselukk|"
    r"durų spyn|fönsterlås|vindus\s?lås|vindue[st]?lås|smæklås|"
    r"smeklås|patentlås|barnlås|bälteslås|beltelås|turvavyö|"
    r"säkerhetsbälte|sikkerhedssele|låsbar[ta]?\b|lukittava|"
    r"aflåselig|avlåsbar|"
    # round 2 (v6.9.1), all measured in Ferf's gallery:
    r"(?<![a-z])cardset|(?<![a-z])hockey|"               # hockey card sets
    r"takaluuk|virtalukko|konepel|tavaratilan|"          # car-part locks
    r"(?:l[åa]s|lock|lukko|slot)\s*(?:till?|för|for|voor)\s*"
    r"(?:sykkel|cykel|polkupyör|fiets|moped|mc\b|båt|bil\b)|"
    r"(?:sykkel|cykel|polkupyör[äa]n?|fiets)\s?-?\s?"
    r"(?:l[åa]s|lock|lukko|slot)|"                       # spaced bike locks
    r"låsolja|låsspray|låsefedt|lock\s?oil|lukkoöljy|"
    # round 3 (v6.2.6), all measured in Ferf's real 3,977-card strict
    # gallery (2026-08-14). Padlock words still WIN over these (an
    # "Aisalukko + riippulukko" bundle with a real padlock stays):
    r"trailerlås|trailerilukko|tilhengerlås|släpvagnslås|aisalukko|"
    r"kulkopplings?lås|kulekobling|winterhoff|vetokouku|"  # trailer hitches
    r"husvagnsl[åa]s|husbil|(?<![a-z])bobil|asuntovaun|campingvogn|"
    r"kaarilukko|runkolukko|sankalukko|(?<![a-z])u-lukko|lukitusketju|"
    r"kjedelås|batterilås|(?<![a-z])ringlås|kabel[- ]?l[åa]s|"
    r"cykeltillbehör|hybridcykel|bycykel|stadscykel|tankvesk|"
    r"sparkesykkel|iscooter|skive\s?l[åa]s|pyörän\s+lukko|mopon\b|"
    r"kypärä|moottorikelk|"                              # bike/moto gear
    r"perämoottor|påhengsmotor|påhængsmotor|"            # outboard motors
    r"(?:lukko|l[åa]s)\s+(?:moottoripyör|mopo(?![a-z]))|"
    r"båttillbehör|båtutstyr|låsbygel|snowboard|"
    r"lukkoklipsi|sata[- ]?kaapeli|"                     # SATA cable clips
    r"laptop\s?-?l[åa]s|(?<![a-z])pc[- ]?l[åa]s|kensingston|"
    r"sikkerhetsvaier|l[åa]s-?vaier|"                    # laptop cable locks
    r"usb\s?(?:port)?-?\s?l[åa]s|"                       # USB port blockers
    r"bakluke|takaovi|virta\s?lukko|fronthjelm|bagklap|"  # car-part locks
    r"takakont|etuov\w*\s+lukko|lukkolaite|takaistui|"
    r"[cs]entral\s?-?\s?l[åa]s|"                         # car central locking
    r"startspærre|håndbremse|sikkerhetsbelte|"
    r"barns[äe]kerhets?lås|skapsd[øö]r|"                 # child cabinet locks
    r"låshus|låse?kasse|sylinder\s?l[åa]s|l[åa]s\s+sylinder|"
    r"d[øö]rr?(?:håndtak|handtag|greb|vrider|beslag|plåt|blad)|"
    r"d[øö]rr?\s+l[åa]se?(?![a-z])|skyvel[åa]s|"
    r"vindus?vrider|vindues?\s?greb|vindus?krok|paskvil|"
    r"l[åa]svred|l[åa]ssp[äe]rr|"                        # thumbturns/catches
    r"slutbleck|l[åa]se?beslag|solenoidl[åa]s|danalock|"
    r"ulko-?ovi|ovilukk|ovi\s+lukko|wc[- ]?l(?:ås|ukko)|vindu\s?l[åa]s|"
    r"(?:veske|taske)\s?-?\s?l[åa]s|herm[èe]s|picotin|"  # purse clasps/bags
    r"louis\s?vuitton|"
    r"parkering|automatsikring|vesilukk|tarra(?![a-z])|"  # barriers/plumbing
    r"(?<![a-z])liiga|(?<![a-z])khl(?![a-z])|tappara|mallasjuoma|"
    r"ex-?\s?lukko|korttej|"                             # hockey, round 3
    r"(?:l[åa]s\w{0,4}|lock|lukko|slot)\s*(?:till?|för|for|voor|av)\s*"
    r"(?:tilhenger|släpvagn|trailer|släp\b|peräkärry|perävaunu|husvagn|"
    r"campingvogn|bunad\w*|laptop|b[æe]rbar|(?<![a-z])pc(?![a-z])|"
    r"mac(?:book)?|"
    r"datamaskin|dator\b|computer|d[øö]rr?\b|vindu\w*|f[öø]nster\w*|"
    r"ikkuna\w*|altand[öø]rr?\w*|glasd[öø]rr?\w*|balkongd[øö]r\w*|"
    r"ytterd[øö]r\w*|automatsikring\w*)|"
    r"(?:tilhenger|trailer|släpvagn|husvagn|campingvogn|f[öø]nster|"
    r"vindu)\s?-?\s?l[åa]se?(?![a-z])", re.I)

_SCRUB_LOCKISH_RE = re.compile(
    # anything else lock-flavored (compounds welcome — mässingslås,
    # järnlås…) plus keys, which travel with old locks in job lots.
    # Guards: lås(?!ter) keeps "plåster" (band-aid) out; boundary guards
    # keep "Sherlock", "klocka" (watch!), "turkey", "lukket" (closed) out.
    r"lås(?!ter)|lukko|lukk(?!e)|spyn|schl[oö]ss|schlüssel|sleutel|"
    r"(?<![a-z])locks?(?![a-z])|lockpick|låssmed|"
    r"(?<![a-z])slot(?![a-z])|atslēg|slēdzen|serrure|verrou|"
    r"nyckel|nøkkel|nøgle|avaim|avain|võti|võtme|raktas|raktai|"
    r"(?<![a-z])keys?(?![a-z])|(?<![a-z])hasps?(?![a-z])", re.I)

# Jewelry with lock words — a padlock CHARM is jewelry, not a padlock, and
# Nordic clasps are literally called "lås" (hjertelås, klolås, karbinlås).
# Round 2 (v6.9.1), measured on Ferf's real gallery. Beats the pad tier.
# Round 3 (v6.2.6) adds pearl strands sold by their silver clasp
# (helminauha/hopealukko) and the Kensington laptop-lock brand — Kensington
# never sells padlocks, so it must beat even a "Kombinationslås" title.
# karat only counts as jewelry with a NUMBER in front ("21 karat guld",
# "14 Karat Vergoldung") — Burg-Wächter's "Karat 217" PADLOCK line must
# survive. Hermès lives in _SCRUB_JUNK_RE instead, not here: their bags
# (Picotin Lock) are junk but their brass Vorhängeschloss is a REAL padlock
# and the pad tier must win over the brand name.
_SCRUB_JEWELRY_RE = re.compile(
    r"armb[åa]nd|halsb[åa]nd|halskæde|halskjede|smykke|smycke|kaulakoru|"
    r"korvakoru|korurasia|riipus|berlock|(?<![a-z])charms?(?![a-z])|"
    r"bedel(?![a-z])|øredobb|"
    r"örhäng|klo\s?l[åa]s|kara?bin\s?l[åa]s|hjerte\s?l[åa]s|"
    r"gullbelagt|forgyldt|helminauha|hopealukko|kensington|"
    r"lyngg?aard|perlekjede|stenkjede|rannekoru|korujen|"
    r"koru\s+lukko|koru\s?paketti|\d{1,2}\s*karat", re.I)

# "X med lås" — the item is furniture/a diary/a bag that merely COMES WITH
# a lock. Detected as: the FIRST lock word in the title is preceded by a
# with-preposition (within a few words). Quantity words guard lock LOTS
# ("Stort parti med hänglås" stays a padlock lot).
_SCRUB_LOCKANY_RE = re.compile(
    r"hängl[åa]s|hængelås|hengelås|riippulukko|tabalukk|padlock|"
    r"vorh[äa]nge?schloss|hangslot|cadenas|lås(?!ter)|lukko|lukk(?!e)|"
    r"schl[oö]ss|(?<![a-z])locks?(?![a-z])|(?<![a-z])slot(?![a-z])|spyn",
    re.I)
# NOTE (v6.2.6, measured): "+" is deliberately NOT a with-marker here —
# marketplace "X + hänglås" titles are LOTS of separate items where the
# padlock is really for sale ("ANTIKE SCHLÜSSEL + VORHÄNGESCHLOSS",
# "KJETTING+ HENGELÅS", "Nycklar + ett litet lås"), unlike "X med hänglås"
# where the lock is built into the diary/cabinet being sold.
_SCRUB_WITH_RE = re.compile(
    r"(?:\bmed|\bm\.|\bmit|\bwith|\bavec|\bmet|\bincl\.?|\binkl\.?|"
    r"\bink\.|\bsis[äa]lt[äa][äa])\s+(?:\S+\s+){0,3}$", re.I)
_SCRUB_QTY_RE = re.compile(
    r"parti|(?<![a-z])lot|sæt|sett(?![a-z])|(?<![a-z])set(?![a-z])|"
    r"paket|pakke|samling|kokoelma|komplekt|erä(?![a-z])|bunt|"
    r"massa|gäng|blandade|mixade", re.I)


def _scrub_is_accompaniment(t):
    """True when the title's FIRST lock word only tags along after a
    with-marker ('Dagbok med hänglås', 'Metallschrank mit Vorhängeschloss',
    'Arkku riippulukolla', 'matkalaukku + lukko', 'Bunadsveske M/lås') —
    the listing is the diary / cabinet / chest / suitcase, not the lock.
    Lock LOTS are guarded ('Stort parti med hänglås')."""
    if re.search(r"lukolla|lukuga(?![a-z])", t, re.I):
        return True                      # Finnish/Estonian "with lock" case
    m = _SCRUB_LOCKANY_RE.search(t)
    if not m:
        return False
    # back up to the start of the WORD containing the match, so compound
    # suffixes count too ("…med kodelås" — the lock word starts mid-word)
    ws = m.start()
    while ws > 0 and not t[ws - 1].isspace():
        ws -= 1
    prefix = t[:ws]
    # attached with-markers INSIDE the word ("M/lås", "+lukko"), measured
    # 2026-08-14: the marker glues straight onto the lock word.
    if re.match(r"(?:m/|\+)", t[ws:m.start()], re.I):
        return not _SCRUB_QTY_RE.search(prefix)
    if not _SCRUB_WITH_RE.search(prefix):
        return False
    return not _SCRUB_QTY_RE.search(prefix)


def _scrub_classify(title):
    """Tier a scrub row by TITLE (v6.9.0/v6.9.1, round 3 v6.2.6 — per
    Ferf: 'A lot of non locks' — every family below was measured in his
    real galleries):
    'pad'  — padlock-titled (the good stuff, shown first);
    'junk' — a KNOWN non-lock family (hockey merch + card sets + player
             cards, zippers, jewelry with lock charms/clasps + pearl-strand
             clasps + designer-bag brands, bike/e-bike/moto/trailer/
             caravan/boat-motor locks, laptop cable locks + USB/SATA
             accessories, car-part locks, door/window installation
             hardware incl. mortise cases + cylinders + handles, purse
             clasps, seat belts, child cabinet locks, parking barriers,
             'lockable' furniture, lock oil) → dropped at collection time,
             never thumbnailed, retro-cleaned from old rows at prune time;
    'lock' — some other lock word (mässingslås, old locks, keys, lots)
             → shown by default next to the padlocks;
    'other'— no lock word at all (fuzzy strays AND the no-name gems this
             feature exists for), plus 'X med lås' items that merely COME
             WITH a lock → kept, behind the 'Everything' button.
    Precedence: jewelry beats pad (a hänglås CHARM is jewelry); an
    accompaniment demotes before pad ('Dagbok med hänglås' is a diary); a
    LEADING padlock word beats the junk families (a padlock lot that
    mentions a bike lock stays)."""
    t = str(title or "")
    if _SCRUB_JEWELRY_RE.search(t):
        return "junk"
    acc = _scrub_is_accompaniment(t)
    if not acc and _SCRUB_PAD_RE.search(t):
        return "pad"
    if _SCRUB_JUNK_RE.search(t):
        return "junk"
    if acc:
        return "other"
    if _SCRUB_LOCKISH_RE.search(t):
        return "lock"
    return "other"


def _parse_skelbiu(html):
    """Skelbiu.lt search results (markup from Ferf's SAVED page,
    2026-08-13): the WHOLE card lives inside the ad anchor —
    <a href="/skelbimai/<slug>-<id>.html" class="… standard-list-item">
    with <div class="title">…</div>, <div class="price">240 000 &euro;</div>
    (HTML entity, not the € character) and the photo on skelbiu-img.dgn.lt.
    Collapsed + extended views repeat the same title/price inside one
    anchor; the first match of each wins."""
    out, seen = [], set()
    for m in re.finditer(
            r'<a[^>]+href="(/skelbimai/[^"]*?-(\d{6,})\.html)[^"]*"'
            r'[^>]*>(.*?)</a>', html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        tm = re.search(r'class="title"[^>]*>(.*?)</div>', inner, re.S)
        title = re.sub(r"\s+", " ", re.sub(
            r"<[^>]+>", " ", tm.group(1) if tm else "")).strip()
        if not title:
            continue
        pm = re.search(r'class="price"[^>]*>(.*?)</div>', inner, re.S)
        price = ""
        if pm:
            price = re.sub(r"\s+", " ", re.sub(
                r"<[^>]+>", " ",
                pm.group(1).replace("&euro;", "€"))).strip()
        im = re.search(r'<img[^>]+src="(https://[^"]+)"', inner)
        seen.add(iid)
        out.append((title, price,
                    "https://www.skelbiu.lt" + href.split("?")[0],
                    im.group(1) if im else ""))
        if len(out) >= 60:
            break
    return out


def _parse_huuto_api(text):
    """Huuto.net's PUBLIC JSON API (api.huuto.net/1.1/items?words=…&page=N;
    shape LIVE-VERIFIED 2026-08-13): items[] with title, currentPrice /
    buyNowPrice (numbers, EUR), links.alternative = the human listing URL,
    images[].links.medium/.thumbnail. Emits (title, price, url, img) tuples
    exactly like the HTML parsers, so the scrub pipeline treats the API page
    as just another site page."""
    out = []
    try:
        data = json.loads(text or "{}")
    except Exception:
        return out
    # v7.0.3: valid JSON is not necessarily an OBJECT. json.loads("null")
    # returns None and json.loads("[]") returns a list; both then blew up on
    # .get() with an AttributeError that the try above does not cover, because
    # it only wraps the parse. Every other parser here answers [] for input it
    # cannot use, and the harness asserts exactly that ("parser robustness
    # sweep ... no crashes") - this one was the sole exception.
    if not isinstance(data, dict):
        return out
    for it in (data.get("items") or []):
        try:
            title = str(it.get("title") or "").strip()
            links = it.get("links") or {}
            url = str(links.get("alternative") or "").strip()
            if not title or not url.startswith("http"):
                continue
            pv = it.get("currentPrice")
            if pv in (None, "") and it.get("buyNowPrice") is not None:
                pv = it.get("buyNowPrice")
            price = f"{pv} €" if pv not in (None, "") else ""
            img = ""
            for im in (it.get("images") or []):
                il = (im or {}).get("links") or {}
                img = str(il.get("medium") or il.get("thumbnail") or "")
                if img:
                    break
            out.append((title, price, url, img))
            if len(out) >= 60:
                break
        except Exception:
            continue
    return out


def _scrub_parse(kind, html):
    """Parser rows for a scrub page: reuses the app's own site parsers."""
    if kind == "tradera":
        return _parse_tradera(html) or []
    if kind == "vinted_se":
        return _ld_or_anchor(
            html, "https://www.vinted.se",
            r'<a[^>]+href="((?:https://www\.vinted\.se)?/items/(\d{5,})[^"]*)"[^>]*>(.*?)</a>') or []
    if kind == "leboncoin":
        return _parse_leboncoin(html) or []
    if kind == "finn":                     # recommerce-first + finn fallbacks
        return _parse_finn(html) or []
    if kind == "tori":                     # recommerce-first + tori fallbacks
        return _parse_tori(html) or []
    if kind == "recommerce":               # DBA.dk (same Schibsted platform)
        return _parse_recommerce(html) or []
    if kind == "huuto_api":
        return _parse_huuto_api(html) or []
    if kind == "osta":
        return _ld_or_anchor(
            html, "https://www.osta.ee",
            r'<a[^>]+href="((?:https://www\.osta\.ee)?/[^"]*?-(\d{5,})\.html)"[^>]*>(.*?)</a>') or []
    if kind == "kleinanzeigen":
        return _parse_kleinanzeigen(html) or []
    if kind == "marktplaats":
        return _parse_marktplaats(html) or []
    if kind == "skelbiu":
        return _parse_skelbiu(html) or []
    return []


def _scrub_img_for_link(html_cards, link):
    """The card's own photo for one listing link. Tries a FORWARD-only window
    from the href first (marketplace cards put the <img> inside the anchor,
    i.e. after the href attribute) — the app's wider _img_near_link window
    scans backwards too, which in a dense grid can grab the PREVIOUS card's
    photo; in a photo gallery a neighbour's image is worse than none. Falls
    back to the wide window only when the forward window finds nothing."""
    try:
        path = re.sub(r"^https?://[^/]+", "", link or "").split("?")[0]
        idx = -1
        if len(path) >= 5:
            idx = html_cards.find(path)
        if idx < 0:
            seg = path.rstrip("/").split("/")[-1]
            if len(seg) >= 5:
                idx = html_cards.find(seg)
        if idx >= 0:
            img = _first_image_url(html_cards[idx: idx + 1400])
            if img:
                return img
    except Exception:
        pass
    return _img_near_link(html_cards, link) or ""


def _scrub_price_for_link(html_cards, link, fence=None):
    """Second-chance price for a listing whose parser found none: read the
    price token near the link in the SCRIPT-STRIPPED page.

    v6.7.0, measured on Ferf's SAVED Tradera search page (real markup): a
    card's link appears TWICE (image anchor, then title anchor) and the
    price span sits ~1.9k chars after the FIRST occurrence — far outside
    the old 700-char forward window — while the PREVIOUS card's price sits
    only ~950 chars BEHIND it, so a naive wider/backward window would steal
    the neighbour's price. The fix is a CARD-FENCED forward scan: try each
    occurrence of this link (LAST first — the title anchor is nearest the
    price) and scan forward only as far as the next listing link (`fence` =
    sorted positions of every card link on the page, built once by
    _scrub_rows), capped at 2000 chars. A price can never leak across the
    fence, and a genuinely price-less card stays price-less."""
    try:
        path = re.sub(r"^https?://[^/]+", "", link or "").split("?")[0]
        needle = path if len(path) >= 5 else ""
        occs = ([m.start() for m in re.finditer(re.escape(needle),
                                                html_cards)]
                if needle else [])
        if not occs:
            seg = path.rstrip("/").split("/")[-1]
            if len(seg) >= 5:
                needle = seg
                occs = [m.start() for m in
                        re.finditer(re.escape(seg), html_cards)]
        if not occs:
            return ""
        import bisect
        fence = fence or []
        for occ in reversed(occs):       # title anchor first: nearest price
            start = occ + len(needle)
            j = bisect.bisect_right(fence, start)
            bound = fence[j] if j < len(fence) else start + 2000
            end = min(start + 2000, max(bound, start))
            p = _mp_price_scan(html_cards[start:end])
            if p:
                return p
    except Exception:
        pass
    return ""


def _scrub_rows(kind, html):
    """Normalize parser output into scrub dicts: title, price, url, img.
    The parsers return (title, price, url[, img...]) tuples; when no image was
    captured, the card's own photo is pulled from the page HTML (forward-first
    window; see _scrub_img_for_link)."""
    out, seen = [], set()
    # For the image pass, search a copy with <script> blocks removed: sites
    # embed the SAME listing URLs inside JSON-LD/state scripts, and when that
    # occurrence comes first, the photo-window search lands in the script (no
    # <img> there) instead of on the real card.
    html_cards = re.sub(r"<script\b.*?</script>", " ", html,
                        flags=re.S | re.I)
    try:
        parsed = _scrub_parse(kind, html)
    except Exception as ex:
        # v7.0.2 (B11): the shared JSON-LD parsers raise on odd-but-legal
        # input (a schema.org `url` that is a list, say); the name-search
        # probe wraps them (_generic_probe "probe error"), so does the scrub
        # now — a bad page is a page with no rows, not the end of the night.
        log(f"Photo scrub: {kind} parser error — {type(ex).__name__}: {ex}")
        parsed = []
    # Card fence for the price scan (see _scrub_price_for_link): the sorted
    # positions of EVERY listing link on the page, built once. A card's
    # price search may never cross the next card's link.
    fence = []
    for row in parsed:
        try:
            lp = re.sub(r"^https?://[^/]+", "",
                        str(row[2] or "")).split("?")[0]
            if len(lp) >= 5:
                fence.extend(m.start() for m in
                             re.finditer(re.escape(lp), html_cards))
        except Exception:
            continue
    fence = sorted(set(fence))
    for row in parsed:
        try:
            title, price, link = row[0], row[1], row[2]
        except Exception:
            continue
        title = _sanitize_title(str(title or ""))
        link = str(link or "").strip()
        if not title or not link.startswith("http"):
            continue
        key = _canon_listing_url(link)
        if key in seen:
            continue
        seen.add(key)
        img = str(row[3]).strip() if len(row) > 3 and row[3] else ""
        if not img:
            img = _scrub_img_for_link(html_cards, link)
        price = str(price or "").strip()
        if not price:
            price = _scrub_price_for_link(html_cards, link, fence)
        out.append({"title": title, "price": price,
                    "url": link, "key": key, "img": img})
    return out


def _scrub_conn(db_path=None):
    conn = sqlite3.connect(db_path or DB_PATH, timeout=30)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
    except sqlite3.Error:
        pass
    conn.execute(
        "CREATE TABLE IF NOT EXISTS scrub_listings("
        " url TEXT PRIMARY KEY,"        # canonical listing url (dedupe key)
        " link TEXT,"                    # clickable original url
        " site TEXT, title TEXT, price TEXT, usd REAL,"
        " img_url TEXT, img_file TEXT, query TEXT,"
        " first_seen TEXT, last_seen TEXT)")
    conn.commit()
    return conn


def _scrub_thumb_name(key):
    import hashlib
    return hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:24] + ".jpg"


def _looks_like_image(data):
    """Magic-byte sniff: only store bytes that really are a photo. A CDN
    error/consent page served with HTTP 200 must become a placeholder tile,
    not a broken-image card that lives in the gallery for three weeks."""
    if not data or len(data) < 200:
        return False
    return (data[:2] == b"\xff\xd8"                      # JPEG
            or data[:8] == b"\x89PNG\r\n\x1a\n"          # PNG
            or data[:6] in (b"GIF87a", b"GIF89a")        # GIF
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"))


def _scrub_save_thumb(img_url, dest_path, img_get=None):
    """Download one listing photo and store a small JPEG thumbnail. Best
    effort: any failure returns False and the gallery shows a placeholder
    tile. Chunked, size- AND wall-clock-capped read; magic-byte checked; PIL
    shrink when available, raw image bytes otherwise."""
    try:
        truncated = False
        if img_get is not None:
            data = img_get(img_url)
        else:
            r = requests.get(img_url, timeout=(10, 15), stream=True,
                             headers={"User-Agent": _MP_UA.get(
                                 "User-Agent", "Mozilla/5.0")})
            try:
                if r.status_code != 200:
                    return False
                chunks, total, t0 = [], 0, time.time()
                for chunk in r.iter_content(65536):
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= 400_000 or time.time() - t0 > 25:
                        truncated = True    # the read hit the size/time cap
                        break
                data = b"".join(chunks)
            finally:
                try:
                    r.close()
                except Exception:
                    pass
        if not _looks_like_image(data):
            return False
        try:
            import io
            from PIL import Image as _PILImage
        except ImportError:
            _PILImage = None
        if _PILImage is not None:
            try:
                im = _PILImage.open(io.BytesIO(data))
                im = im.convert("RGB")
                im.thumbnail((320, 320))
                im.save(dest_path, "JPEG", quality=80)
            except Exception:
                # v7.0.2 (B11): a photo that did not decode is NOT stored.
                # Until v7.0.1 the raw (often cap-TRUNCATED, ~450 KB) bytes
                # were written instead and the gallery showed a broken
                # half-image for three weeks; now the row keeps img_file
                # empty, the gallery falls back to the remote URL, and the
                # next sighting retries the download (thumb repair).
                try:
                    if os.path.exists(dest_path):
                        os.remove(dest_path)
                except OSError:
                    pass
                return False
        else:
            if truncated:
                return False               # never keep a half image
            with open(dest_path, "wb") as f:   # no PIL: raw IMAGE bytes
                f.write(data)
        return os.path.exists(dest_path) and os.path.getsize(dest_path) > 0
    except Exception:
        return False


def _scrub_prune(conn, thumbs_dir, now_iso, expire_days=_SCRUB_EXPIRE_DAYS,
                 thumb_cap=_SCRUB_THUMB_CAP):
    """Age out rows not seen for `expire_days` (delete their thumbs too) and
    enforce the thumbnail-count cap, oldest last_seen first."""
    try:
        cutoff = (datetime.datetime.fromisoformat(now_iso)
                  - datetime.timedelta(days=expire_days)).isoformat(
                      timespec="seconds")
        dead = conn.execute(
            "SELECT url, img_file FROM scrub_listings WHERE last_seen < ?",
            (cutoff,)).fetchall()
        for _u, f in dead:
            if f:
                try:
                    os.remove(os.path.join(thumbs_dir, f))
                except OSError:
                    pass
        conn.execute("DELETE FROM scrub_listings WHERE last_seen < ?",
                     (cutoff,))
        conn.commit()
        # v6.9.0/v6.10.0 retro-clean: rows collected before the filters
        # existed leave with their thumbs — junk families AND anything
        # without a lock word (strict mode, per Ferf).
        junk = [(u, f) for u, t, f in conn.execute(
                    "SELECT url, title, img_file FROM scrub_listings")
                if _scrub_classify(str(t or "")) not in ("pad", "lock")]
        for u, f in junk:
            if f:
                try:
                    os.remove(os.path.join(thumbs_dir, f))
                except OSError:
                    pass
            conn.execute("DELETE FROM scrub_listings WHERE url=?", (u,))
        if junk:
            conn.commit()
        # Over the cap, strip 'other'-tier thumbs FIRST (hidden by default
        # anyway), then oldest — so the padlock/lock tiers keep their
        # photos even on a huge gallery (v6.9.1). Two stable sorts: newest
        # first, then pad/lock tiers bubbled to the front; everything past
        # the cap loses its thumbnail (the gallery falls back to the remote
        # photo URL, and a later sweep may re-download).
        rows = conn.execute(
            "SELECT url, img_file, title, last_seen FROM scrub_listings"
            " WHERE img_file != ''").fetchall()
        rows.sort(key=lambda r: str(r[3] or ""), reverse=True)
        rows.sort(key=lambda r: _scrub_classify(str(r[2] or "")) == "other")
        rows = [(r[0], r[1]) for r in rows]
        for _u, f in rows[thumb_cap:]:
            removed = False
            try:
                os.remove(os.path.join(thumbs_dir, f))
                removed = True
            except FileNotFoundError:
                removed = True                 # already gone counts as gone
            except OSError:
                pass                           # locked: retry next prune
            if removed:
                conn.execute(
                    "UPDATE scrub_listings SET img_file='' WHERE url=?",
                    (_u,))
        conn.commit()
        # Orphan sweep: thumbnails on disk that no row references (failed
        # removes from past runs, rows killed mid-write) never count toward
        # the cap, so sweep them against the DB.
        try:
            referenced = {f for (f,) in conn.execute(
                "SELECT img_file FROM scrub_listings WHERE img_file != ''")}
            for fn in os.listdir(thumbs_dir):
                if fn not in referenced:
                    try:
                        os.remove(os.path.join(thumbs_dir, fn))
                    except OSError:
                        pass
        except Exception:
            pass
    except Exception:
        pass


def _scrub_purge_all(db_path=None, thumbs_dir=None):
    """Wipe ALL collected scrub listings and their thumbnails — used when the
    previous gallery has already been VIEWED, so the next run starts fresh
    instead of accumulating forever. Returns (rows_deleted, files_deleted)."""
    rows = files = 0
    try:
        conn = _scrub_conn(db_path)
        try:
            rows = conn.execute(
                "SELECT COUNT(*) FROM scrub_listings").fetchone()[0]
            conn.execute("DELETE FROM scrub_listings")
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    try:
        tdir = thumbs_dir or os.path.join(APP_DIR, "scrub_thumbs")
        if os.path.isdir(tdir):
            for fn in os.listdir(tdir):
                try:
                    os.remove(os.path.join(tdir, fn))
                    files += 1
                except OSError:
                    pass
    except Exception:
        pass
    return rows, files


def _scrub_should_purge(cfg):
    """True when the last finished scrub's gallery has been opened SINCE that
    scrub finished — per Ferf's rule: viewed results are disposable, unviewed
    results are kept. ISO timestamps compare as strings. Pure."""
    try:
        fin = str(cfg.get("scrub_finished_at") or "")
        opened = str(cfg.get("scrub_opened_at") or "")
        return bool(fin) and bool(opened) and opened >= fin
    except Exception:
        return False


def run_photo_scrub(status_cb=lambda s: None, pages_per_query=None,
                    fetch=None, sleep=None, rates=None, db_path=None,
                    thumbs_dir=None, img_get=None, now=None,
                    sites=None, queries=None, purge_first=False):
    """The scrub engine. Walks each site × query up to `pages_per_query`
    pages, politely paced, collecting title/price/url/photo for EVERY listing
    (no name filtering — that is the point), dedupes into scrub_listings,
    downloads thumbnails for NEW rows, converts prices to USD, and prunes
    old rows (the GUI wrapper rewrites the gallery when the run finishes).
    Returns a summary dict. Injectable
    everything, so tests run it entirely offline."""
    import random
    do_sleep = sleep if sleep is not None else time.sleep
    fx = rates if rates is not None else (_usd_rates() or {})
    tdir = thumbs_dir or os.path.join(APP_DIR, "scrub_thumbs")
    os.makedirs(tdir, exist_ok=True)
    now_iso = now or datetime.datetime.now().isoformat(timespec="seconds")
    cap = int(pages_per_query or _SCRUB_PAGE_CAP)
    # Progress-% on every status line (per Ferf, v6.7.1). The total page
    # count is unknowable up front (walks end early when results run out;
    # a blocked site skips its remaining queries), so the honest unit is a
    # (site × query) WALK: percent = walks finished + pages-done/cap inside
    # the current walk, over total walks. Monotonic by construction — an
    # early-ending walk snaps FORWARD to its unit boundary, and a blocked
    # site completes all its remaining units at once.
    _site_list = list(sites or _SCRUB_SITES)
    _prog = {"done": 0.0, "page": 0,
             "total": max(1, sum(len(queries or c.get("queries")
                                     or _SCRUB_QUERIES)
                                 for c in _site_list))}
    _raw_cb = status_cb

    def status_cb(msg, _p=_prog, _cb=_raw_cb):
        pct = int(100 * min(1.0, (_p["done"]
                                  + min(1.0, _p["page"] / max(1, cap)))
                            / _p["total"]))
        _cb(f"{msg} · {pct}%")
    if purge_first:
        pr, pf = _scrub_purge_all(db_path, tdir)
        status_cb(f"Previous gallery was viewed — cleared {pr} old "
                  f"listing(s) and {pf} thumbnail(s); starting fresh.")
    conn = _scrub_conn(db_path)
    summary = {"pages": 0, "seen": 0, "new": 0, "thumbs": 0, "junk": 0,
               "blocked": [], "sites": {}}
    try:
        for cfg in _site_list:
            site = str(cfg.get("site") or "?")
            site_new = 0
            site_priced = 0            # new rows that also got a USD price
            site_blocked = False
            _site_base = _prog["done"]
            _site_units = len(queries or cfg.get("queries")
                              or _SCRUB_QUERIES)
            try:
                # Transport: the injected `fetch` (tests) always wins; otherwise a
                # per-site fetcher — Leboncoin goes through the app's warmed
                # browser-TLS session first (the shipped anti-DataDome pattern),
                # falling back to the standard hardened GET, exactly like the
                # name-search probe does.
                if fetch is not None:
                    site_fetch = fetch
                elif cfg.get("fetch") == "lbc":
                    def site_fetch(u, cb, label):
                        st, txt = _lbc_fetch(u, cb)
                        if st != 200:
                            st, txt = _scrape_get(u, cb, label=label,
                                                  headers=_MP_UA)
                        return st, txt
                else:
                    def site_fetch(u, cb, label):
                        return _scrape_get(u, cb, label=label, headers=_MP_UA)
                # Politeness: pace BEFORE every fetch after the site's first, so
                # candidate probes and query/page transitions are paced too —
                # never two back-to-back hits on the same site.
                _lo, _hi = cfg.get("pace", (6.0, 9.0))
                _nfetch = [0]

                def paced_fetch(u, _lo=_lo, _hi=_hi, _n=_nfetch, _s=site,
                                _f=site_fetch):
                    if _n[0]:
                        do_sleep(_lo + (_hi - _lo) * random.random())
                    _n[0] += 1
                    return _f(u, status_cb, _s)

                for query in (queries or cfg.get("queries") or _SCRUB_QUERIES):
                    if site_blocked:
                        break
                    q = urllib.parse.quote_plus(query)
                    prev_keys = None
                    page_param = None          # locked in once validated on page 2
                    for p in range(1, cap + 1):
                        if p == 1:
                            url = cfg["base"].format(q=q)
                        else:
                            # Page-URL candidates, normalized to FULL templates:
                            # a site-specific whole-URL form (path-embedded pages
                            # like Kleinanzeigen's /s-seite:2/…) or base + an
                            # appended parameter. An EMPTY list (Osta.ee) means
                            # the site has exactly one page per query — the walk
                            # ends cleanly with no candidate fetches at all.
                            if page_param:
                                tmpls = [page_param]
                            elif cfg.get("page_url"):
                                tmpls = [cfg["page_url"]]
                            else:
                                tmpls = [cfg["base"] + pp
                                         for pp in cfg.get("page_params", [])]
                            url = None
                            rows = []
                            for cand in tmpls:
                                u2 = cand.format(q=q, p=p)
                                st2, html2 = paced_fetch(u2)
                                summary["pages"] += 1
                                if st2 in _SCRUB_STOP_STATUSES:
                                    status_cb(f"  {site}: HTTP {st2} — backing "
                                              "off, stopping this site tonight")
                                    summary["blocked"].append(site)
                                    site_blocked = True
                                    break
                                if st2 != 200:
                                    continue
                                rows2 = _scrub_rows(cfg["parser"], html2)
                                keys2 = {r["key"] for r in rows2}
                                # Accept only a MOSTLY-new page: live pages churn,
                                # so "any difference" would lock in a parameter
                                # the server actually ignored (page 1 again with
                                # one new listing). At least half fresh = real
                                # next page; promoted repeats are tolerated.
                                fresh = keys2 - (prev_keys or set())
                                if rows2 and len(fresh) >= max(1, len(keys2) // 2):
                                    page_param, url, rows = cand, u2, rows2
                                    break
                            if site_blocked:
                                break
                            if url is None:
                                # Either the results genuinely ended (an empty or
                                # repeated next page) or no pagination parameter
                                # works — both mean the walk is done.
                                status_cb(f"  {site}: “{query}” ended after "
                                          f"page {p-1}")
                                break
                        if p == 1:
                            st, html = paced_fetch(url)
                            summary["pages"] += 1
                            if st in _SCRUB_STOP_STATUSES:
                                status_cb(f"  {site}: HTTP {st} — backing off, "
                                          "stopping this site tonight")
                                summary["blocked"].append(site)
                                site_blocked = True
                                break
                            if st != 200:
                                status_cb(f"  {site}: HTTP {st} on “{query}” — "
                                          "skipping this query")
                                break
                            rows = _scrub_rows(cfg["parser"], html)
                        if not rows:
                            break
                        keys = {r["key"] for r in rows}
                        if prev_keys is not None and keys == prev_keys:
                            break              # same content again: walk is done
                        prev_keys = keys
                        summary["seen"] += len(rows)
                        # v7.0.2 (A6): TWO passes per page. Pass 1 decides and
                        # downloads thumbnails with NO transaction open; pass 2
                        # writes every row in ONE short transaction. Until
                        # v7.0.1 the first INSERT opened the write transaction
                        # and every later row's thumbnail download (network,
                        # up to 25 s each) ran while it was held — a search
                        # storing its results, "Never show again", a hunt or a
                        # phone job then waited busy_timeout (30 s) and failed
                        # with "database is locked".
                        pending = []          # (kind, params) for pass 2
                        for r in rows:
                            # v6.10.0 (per Ferf: "not even have an option or
                            # save non-locks"): ONLY lock-worded listings are
                            # kept. Junk families AND titles with no lock word
                            # at all never enter the DB, never cost a
                            # thumbnail download.
                            if _scrub_classify(r["title"]) not in ("pad",
                                                                   "lock"):
                                summary["junk"] += 1
                                continue
                            usd = _usd_estimate(r["price"], cfg["currency"], fx)
                            cur = conn.execute(
                                "SELECT img_file FROM scrub_listings WHERE url=?",
                                (r["key"],)).fetchone()
                            if cur is None:
                                img_file = ""
                                if r["img"]:
                                    fn = _scrub_thumb_name(r["key"])
                                    if _scrub_save_thumb(
                                            r["img"], os.path.join(tdir, fn),
                                            img_get=img_get):
                                        img_file = fn
                                        summary["thumbs"] += 1
                                pending.append(("new", (
                                    r["key"], r["url"], site, r["title"],
                                    r["price"], usd, r["img"], img_file, query,
                                    now_iso, now_iso)))
                                summary["new"] += 1
                                site_new += 1
                                if usd is not None:
                                    site_priced += 1
                            else:
                                # v6.9.1 thumb repair: a row seen again whose
                                # thumbnail was cap-stripped (or failed last
                                # time) gets one fresh download attempt.
                                fix = ""
                                if not (cur[0] or "") and r["img"]:
                                    fn = _scrub_thumb_name(r["key"])
                                    if _scrub_save_thumb(
                                            r["img"], os.path.join(tdir, fn),
                                            img_get=img_get):
                                        fix = fn
                                        summary["thumbs"] += 1
                                if fix:
                                    pending.append(("fix", (
                                        now_iso, r["price"], usd, r["img"],
                                        fix, r["key"])))
                                else:
                                    pending.append(("seen", (
                                        now_iso, r["price"], usd, r["key"])))
                        # pass 2: one short write transaction for the whole page
                        for kind, params in pending:
                            if kind == "new":
                                conn.execute(
                                    "INSERT OR REPLACE INTO scrub_listings"
                                    " (url, link, site, title, price, usd,"
                                    "  img_url, img_file, query, first_seen,"
                                    "  last_seen)"
                                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)", params)
                            elif kind == "fix":
                                conn.execute(
                                    "UPDATE scrub_listings SET last_seen=?,"
                                    " price=?, usd=?, img_url=?, img_file=?"
                                    " WHERE url=?", params)
                            else:
                                conn.execute(
                                    "UPDATE scrub_listings SET last_seen=?,"
                                    " price=?, usd=? WHERE url=?", params)
                        conn.commit()
                        _prog["page"] = p
                        status_cb(f"  {site} “{query}” page {p}: {len(rows)} "
                                  f"listings ({summary['new']} new so far)")
                    # one (site × query) walk finished — snap to its boundary
                    _prog["done"] = min(_prog["done"] + 1,
                                        _site_base + _site_units)
                    _prog["page"] = 0
                # site over (or blocked): its remaining walks count done too
                _prog["done"] = _site_base + _site_units
                _prog["page"] = 0
                # per-site health record: new rows + how many of them carried a
                # convertible price — the done-message prints this so a parser
                # that stops finding prices is VISIBLE, not silent (canary rule)
                summary["sites"][site] = {"new": site_new, "priced": site_priced}
            except Exception as ex:
                # v7.0.2 (B11): one site's parser or page blowing up must not
                # end the whole sweep (it used to: the remaining sites were
                # skipped, no prune, no gallery rewrite, and the night still
                # counted as done). Record it and move on to the next site.
                try:
                    status_cb(f"  {site}: stopped — {type(ex).__name__}: {ex}")
                except Exception:
                    pass
                summary["sites"][site] = {"new": site_new, "priced": site_priced,
                                          "error": f"{type(ex).__name__}: {ex}"}
                try:
                    conn.rollback()
                except Exception:
                    pass
                _prog["done"] = _site_base + _site_units
                _prog["page"] = 0
    finally:
        # prune ALWAYS runs (v7.0.2) — even after an unexpected error above
        # the expired rows/thumbnails and orphans are still cleaned up
        try:
            _scrub_prune(conn, tdir, now_iso)
        except Exception as ex:
            try:
                status_cb(f"  prune skipped — {type(ex).__name__}: {ex}")
            except Exception:
                pass
        try:
            conn.close()
        except Exception:
            pass
    return summary


def write_scrub_gallery(db_path=None, out_path=None, now=None,
                        expire_days=_SCRUB_EXPIRE_DAYS):
    """Rewrite the self-contained HTML photo gallery from scrub_listings.
    Grid of thumbnail cards — USD price under each, site + age badges, click
    anywhere on a card to open the listing. 'New in the last 24h' section
    first. Hiding a card is per-browser (localStorage), guarded so file://
    quirks can never break the page. Returns the path written."""
    now_dt = (datetime.datetime.fromisoformat(now) if now
              else datetime.datetime.now())
    path = out_path or os.path.join(APP_DIR, "scrub_gallery.html")
    conn = _scrub_conn(db_path)
    try:
        rows = conn.execute(
            "SELECT url, link, site, title, price, usd, img_file, first_seen,"
            " last_seen, img_url FROM scrub_listings"
            " ORDER BY first_seen DESC"
        ).fetchall()
    finally:
        try:
            conn.close()
        except Exception:
            pass

    def esc(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    def age_days(iso):
        try:
            return (now_dt - datetime.datetime.fromisoformat(iso)).days
        except Exception:
            return 0

    fresh_cut = (now_dt - datetime.timedelta(hours=24)).isoformat(
        timespec="seconds")
    live = [r for r in rows if age_days(r[8]) <= expire_days]
    # v6.10.0 strict mode (per Ferf): ONLY lock-worded listings exist here.
    # Anything else that predates the collection-time filter is not
    # rendered at all (the next prune deletes it for real).
    tier = {r[0]: _scrub_classify(str(r[3] or "")) for r in live}
    live = [r for r in live if tier[r[0]] in ("pad", "lock")]
    n_pad = sum(1 for r in live if tier[r[0]] == "pad")
    n_lock = sum(1 for r in live if tier[r[0]] == "lock")
    new_rows = [r for r in live if str(r[7] or "") >= fresh_cut]
    old_rows = [r for r in live if str(r[7] or "") < fresh_cut]

    def card(r):
        url, link, site, title, price, usd, img_file, first_seen, _ls, \
            img_url = r
        # NULL-tolerant: rows only ever come from our own inserts (always
        # strings), but a foreign INSERT into the shared DB must degrade to
        # blanks, not a "None" caption or a crashed gallery.
        link, site = str(link or ""), str(site or "")
        title, price = str(title or ""), str(price or "")
        img_file, first_seen = str(img_file or ""), str(first_seen or "")
        img_url = str(img_url or "")
        usd_txt = f"${usd:,.2f}" if isinstance(usd, (int, float)) else "?"
        # v6.9.1: no local thumbnail (cap-stripped, or the download failed)
        # but the listing's own photo URL is known → show it straight from
        # the site's CDN, so a card is never blank while a photo exists.
        if img_file:
            img_html = (f'<img loading="lazy" '
                        f'src="scrub_thumbs/{esc(img_file)}" alt="">')
        elif img_url.startswith("http"):
            img_html = f'<img loading="lazy" src="{esc(img_url)}" alt="">'
        else:
            img_html = '<div class="noimg">🔒</div>'
        days = age_days(first_seen)
        age = "today" if days <= 0 else (f"{days}d ago")
        cls = tier.get(url) or _scrub_classify(title)
        return (f'<a class="card c-{cls}" data-k="{esc(url)}" '
                f'href="{esc(link)}" '
                f'target="_blank" rel="noopener">{img_html}'
                f'<div class="p">{usd_txt}<span class="raw"> · '
                f'{esc(price) or "no price"}</span></div>'
                f'<div class="t" title="{esc(title)}">{esc(title)}</div>'
                f'<div class="m">{esc(site)} · {age}'
                f'<button class="hide" title="Hide this listing">✕</button>'
                f'</div></a>')

    def section(title, rs):
        if not rs:
            return ""
        return (f'<h2>{esc(title)} ({len(rs)})</h2><div class="grid">'
                + "".join(card(r) for r in rs) + "</div>")

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lock Hunter — Photo Scrub</title>
<style>
:root{{--bg:#161a1e;--panel:#1e2429;--text:#eceef0;--mute:#969ea6;
--accent:#e0a231;--line:#39424b;--deal:#3fb950}}
body{{margin:0;padding:18px;background:var(--bg);color:var(--text);
font:14px/1.4 "Segoe UI",system-ui,sans-serif}}
h1{{font-size:19px;margin:0 0 2px}} h1 span{{color:var(--accent)}}
.sub{{color:var(--mute);font-size:12px;margin-bottom:14px}}
h2{{font-size:14px;color:var(--accent);margin:18px 0 8px;
border-bottom:1px solid var(--line);padding-bottom:5px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));
gap:10px}}
.card{{display:block;background:var(--panel);border:1px solid var(--line);
border-radius:10px;overflow:hidden;text-decoration:none;color:var(--text)}}
.card:hover{{border-color:var(--accent)}}
.card img,.noimg{{width:100%;height:150px;object-fit:cover;display:block;
background:#0f1317}}
.noimg{{display:flex;align-items:center;justify-content:center;font-size:40px;
opacity:.35}}
.p{{padding:7px 9px 0;font-weight:650;color:var(--deal);font-size:14px}}
.p .raw{{color:var(--mute);font-weight:400;font-size:11px}}
.t{{padding:2px 9px 0;font-size:12px;color:var(--text);white-space:nowrap;
overflow:hidden;text-overflow:ellipsis}}
.m{{padding:3px 9px 8px;font-size:11px;color:var(--mute);display:flex;
align-items:center;justify-content:space-between}}
.hide{{background:none;border:none;color:var(--mute);cursor:pointer;
font-size:12px;padding:0 2px}} .hide:hover{{color:#f2545b}}
.hidden-card{{display:none}}
.showhid .hidden-card{{display:block;opacity:.45}}
#bar{{display:flex;gap:14px;align-items:center;margin-bottom:4px}}
#tog{{background:var(--panel);color:var(--mute);border:1px solid var(--line);
border-radius:7px;padding:4px 10px;cursor:pointer;font-size:12px}}
#tiers{{display:flex;gap:8px;margin:0 0 12px;flex-wrap:wrap}}
.tbtn{{background:var(--panel);color:var(--mute);border:1px solid
 var(--line);border-radius:7px;padding:5px 12px;cursor:pointer;
font-size:12px}}
.tbtn.on{{color:var(--accent);border-color:var(--accent);font-weight:600}}
body.mode-pad .card:not(.c-pad){{display:none}}
body.mode-lock .card.c-other{{display:none}}
</style></head><body class="mode-lock">
<div id="bar"><h1>Lock <span>Hunter</span> — photo scrub</h1>
<button id="tog">Show hidden (<span id="hn">0</span>)</button></div>
<div class="sub">{len(live)} listings · generated
 {esc(now_dt.isoformat(timespec="minutes"))} · click a photo to open the
 listing · ✕ hides a card (this browser only)</div>
<div id="tiers">
<button class="tbtn" data-m="pad">Padlocks only ({n_pad})</button>
<button class="tbtn on" data-m="lock">All locks ({n_pad + n_lock})</button>
</div>
{section("New in the last 24 hours", new_rows)}
{section("Everything else", old_rows)}
<script>
(function(){{
  var KEY="lh_scrub_hidden", hid={{}};
  try{{hid=JSON.parse(localStorage.getItem(KEY)||"{{}}")||{{}};}}catch(e){{}}
  function save(){{try{{localStorage.setItem(KEY,JSON.stringify(hid));}}
    catch(e){{}}}}
  function apply(){{
    var n=0;
    document.querySelectorAll(".card").forEach(function(c){{
      var h=!!hid[c.dataset.k];
      c.classList.toggle("hidden-card",h); if(h)n++;
    }});
    var e=document.getElementById("hn"); if(e)e.textContent=n;
  }}
  document.body.addEventListener("click",function(ev){{
    var b=ev.target.closest(".hide"); if(!b)return;
    ev.preventDefault(); ev.stopPropagation();
    var c=b.closest(".card"); if(!c)return;
    if(hid[c.dataset.k])delete hid[c.dataset.k]; else hid[c.dataset.k]=1;
    save(); apply();
  }});
  var t=document.getElementById("tog");
  if(t)t.onclick=function(){{document.body.classList.toggle("showhid");}};
  document.querySelectorAll(".tbtn").forEach(function(b){{
    b.onclick=function(){{
      document.body.classList.remove("mode-pad","mode-lock","mode-all");
      document.body.classList.add("mode-"+b.dataset.m);
      document.querySelectorAll(".tbtn").forEach(function(x){{
        x.classList.toggle("on",x===b);
      }});
    }};
  }});
  apply();
}})();
</script></body></html>"""
    # Atomic write (temp + os.replace), matching the app's file discipline:
    # the browser must never see a torn half-gallery, and the app's hard
    # os._exit shutdown must never leave one.
    # pid + thread id (v7.0.2): the scrub worker's end-of-run rewrite and a
    # click on "Open gallery" (UI thread) can run at the same moment
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(html)
        os.replace(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
    return path


def _valid_scrub_time(s):
    """True for a valid 24h 'HH:MM'."""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(s or "").strip())
    return m is not None


def scrub_due(now_dt, cfg):
    """True when the nightly scrub should fire: enabled, a valid HH:MM, the
    current time is within TEN MINUTES after it (a modal dialog left open, or
    any UI stall spanning the exact minute, must delay the run — not skip the
    whole night), and it hasn't already run today. Pure — trivially
    testable."""
    try:
        if not cfg.get("scrub_nightly"):
            return False
        t = str(cfg.get("scrub_time") or "").strip()
        if not _valid_scrub_time(t):
            return False
        hh, mm = t.split(":")
        sched = now_dt.replace(hour=int(hh), minute=int(mm),
                               second=0, microsecond=0)
        # v7.0.2 (B11): on the spring-forward night the scheduled wall time
        # may not exist (02:30 when the clock jumps 02:00 -> 03:00): the
        # 10-minute window was never entered and the night was skipped.
        # Round-trip through the epoch — the platform normalises a missing
        # local time to the one that does exist (03:30) — and use that.
        try:
            real = datetime.datetime.fromtimestamp(sched.timestamp())
            if real.tzinfo is None and real != sched:
                sched = real
        except (OverflowError, OSError, ValueError):
            pass
        if not (sched <= now_dt < sched + datetime.timedelta(minutes=10)):
            return False
        return str(cfg.get("scrub_last_date") or "") != \
            now_dt.date().isoformat()
    except Exception:
        return False


class LockHunter(tk.Tk):
    # LPU Belt Explorer palette (deep slate + warm belt-buckle amber)
    C_BG = "#161a1e"      # app background (deeper for contrast with cards)
    C_PANEL = "#1e2429"   # cards / raised surfaces
    C_PANEL2 = "#272e35"  # card header / hover
    C_FIELD = "#0f1317"   # inputs / table body
    C_TEXT = "#eceef0"    # primary text
    # secondary text. Lightened from #8b939b, which measured 4.41:1 on the
    # C_PANEL2 header/status-bar surface — under the 4.5:1 WCAG AA floor for
    # text this small. #969ea6 clears it on every surface the app uses.
    C_MUTE = "#969ea6"    # secondary text
    C_ACCENT = "#e0a231"  # belt-buckle amber
    C_ACCENT2 = "#f0b445" # accent hover (brighter)
    C_LINE = "#333b43"    # borders / separators
    C_SEL = "#2f3841"     # selection
    C_BAZAAR = "#5cc8ff"  # light blue — Lock Bazaar "found" highlight
    C_DEAL = "#3fb950"    # green — "good price" (deal) row highlight
    C_BAD = "#f2545b"     # red — a marketplace that has stopped responding
    C_PRIORITY = "#5cc8ff"  # blue — locks you flagged as a priority

    def report_callback_exception(self, exc_type, exc_value, exc_tb):
        """Tk calls this when an exception escapes an event callback (a button
        click, a menu item, etc.). Instead of failing silently — the built .exe
        has no console — write a copy-pasteable crash log and tell the user
        where it is, then keep the app running."""
        path = write_crash_log(exc_type, exc_value, exc_tb, where="event callback")
        try:
            msg = "Something went wrong during that action.\n\n"
            if path:
                msg += ("A crash log was saved so it can be sent for a fix:\n"
                        f"{path}\n\n"
                        "Please open that file, copy everything in it, and send "
                        "it over.")
            else:
                msg += "Sorry — the details couldn't be saved this time."
            messagebox.showerror("Lock Hunter — unexpected error", msg)
        except Exception:
            pass

    def __init__(self):
        super().__init__()
        # On Windows, give the app its own taskbar identity so the taskbar
        # shows OUR icon (not the generic Python/host icon). Must be set before
        # the window is shown. Harmless / ignored on other platforms.
        try:
            if sys.platform.startswith("win"):
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "LockHunter.App")
        except Exception:
            pass
        self.title(f"Lock Hunter v{VERSION} — AI lock sourcing")
        # One startup line that settles "which transport did a walled site
        # see?" — without it, a 403/404 in the probe summary can't be told
        # apart between browser-TLS-refused and plain-requests-refused.
        try:
            log("Transport: curl_cffi "
                + ("ACTIVE (browser-TLS fingerprint)" if _curl_cffi_active()
                   else "NOT installed — plain-requests TLS only (bot walls "
                        "more likely; the installer normally adds it)"))
        except Exception:
            pass
        # Pick a window size that shows the whole UI, but never taller/wider
        # than the screen (leave room for the taskbar + title bar), then centre
        # it. This stops the bottom of the window (status bar, buttons) from
        # being pushed off the bottom of smaller screens, e.g. 1366x768 laptops.
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
        except Exception:
            sw, sh = 1280, 800
        want_w, want_h = 1200, 820
        w = min(want_w, max(900, sw - 60))
        h = min(want_h, max(560, sh - 96))   # keep clear of taskbar/title bar
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h - 48) // 2)        # bias slightly above dead-centre
        self.geometry(f"{w}x{h}+{x}+{y}")
        # Allow shrinking on small screens; keep a floor so it stays usable.
        self.minsize(900, min(560, max(480, sh - 120)))
        self._set_window_icon()
        ensure_dirs()
        _rotate_log()      # cap the log once per launch (atomic, best-effort)
        # cap the thumbnail cache in the background so startup stays snappy
        threading.Thread(target=_prune_image_cache, daemon=True).start()
        # A corrupt lockhunter.db used to raise straight out of __init__ and
        # show a generic "fatal error" dialog on EVERY launch, with no hint of
        # what was wrong. Name the problem and offer to move the bad file
        # aside so the app can start (collection re-imports in seconds).
        try:
            init_db()      # create tables + run migrations once
        except sqlite3.DatabaseError as e:
            self._recover_broken_db(e)
        self.cfg = load_cfg()
        # v7.0.1: the per-member LPU API key (v6.2.7 – v6.2.11) is not used
        # any more — Lock Hunter's own service token does the reading — so a
        # saved one is forgotten (it was the member's personal secret).
        if any(k in self.cfg for k in ("lpu_token", "lpu_key_prompted")):
            for k in ("lpu_token", "lpu_key_prompted"):
                self.cfg.pop(k, None)
            save_cfg(self.cfg)
            log("Forgot the saved per-member LPU API key (not used since "
                "v7.0.1)")
        # One-time: scrub non-lock rows collected into the price history by
        # older builds, so "Times seen" / "Typical price" / the deal median
        # start from clean data instead of hair products and film posters.
        if not self.cfg.get("history_purged_v511"):
            try:
                _c = db()
                _n = purge_junk_price_history(_c)
                _c.close()
                if _n:
                    log(f"Price history cleanup: removed {_n:,} non-lock "
                        "row(s) collected by earlier versions.")
            except Exception:
                pass          # never block startup on housekeeping
            self.cfg["history_purged_v511"] = True
            save_cfg(self.cfg)
        self._restore_window_geometry()   # reopen the way it was left
        _set_shipto_country(self.cfg.get("user_country") or "")
        self.q = queue.Queue()
        self._thumb_ref = None
        # One-time cleanup: remove the old 83-lock "sheet" seed that earlier
        # versions inserted, so the picker shows only real LPU catalog locks.
        # Guarded: a second instance holding a write lock past the busy_timeout
        # must not crash startup over a cosmetic cleanup.
        _conn = None
        try:
            _conn = db()
            _conn.execute("DELETE FROM locks WHERE source='sheet'")
            _conn.commit()
        except sqlite3.Error as _e:
            log(f"Startup sheet-seed cleanup skipped: {_e}")
        finally:
            if _conn is not None:
                try:
                    _conn.close()
                except sqlite3.Error:
                    pass
        self._apply_theme()
        self._build_ui()
        self._restore_results_sort()   # _build_ui reset the sort; reapply last
        self._reload_lock_names()
        self._refresh_table()
        self.after(150, self._poll)
        self.after(200, self._reapply_window_icon)   # re-assert icon once mapped
        # remember-the-window: the app exits hard (os._exit) after mainloop,
        # so window state is saved EAGERLY as it changes (debounced), plus one
        # final flush on close — a move made <1s before closing still sticks.
        self._win_save_after = None
        self.bind("<Configure>", self._on_window_configure)
        self.protocol("WM_DELETE_WINDOW", self._on_close_to_tray)
        self.after(700, self._tray_poll)   # tray-menu request consumer
        # v6.2.8: the tray icon is there from launch (Ferf), not only after
        # the first X — the phone link / nightly scrub / second-launch wake-up
        # all have a visible home from the start.
        self.after(900, self._tray_start_at_launch)
        log("App started")
        conn = db()
        lpu_count = conn.execute(
            "SELECT COUNT(*) FROM locks WHERE source='lpu'").fetchone()[0]
        conn.close()
        # First run (or after a failed/empty sync): automatically download the
        # LPU catalog, then walk the user through API key + profile setup.
        if not lpu_count:
            self.status.set("First run — downloading the LPU lock catalog…")
            self.after(300, self._start_sync)
            self.after(500, self._first_run_setup)
        else:
            self.after(400, self._first_run_setup)
            # Returning user (catalog exists): auto-refresh the catalog and
            # profile, staggered so startup stays snappy.
            self._auto_synced = True
            self.after(1500, self._start_sync)
            self.after(2600, self._auto_profile_refresh)
        # quiet background chores, staggered so startup stays snappy:
        self.after(4000, self._auto_update_check)      # once/day, silent
        self.after(6000, self._start_bazaar_watch)     # "new on the Bazaar?"
        # Walled-sites companion (Option 2): if it was left enabled, bring the
        # loopback bridge up so the extension can reconnect; and start the tiny
        # connection-status poll either way (it just shows "(off)" when unused).
        if self.cfg.get("walled_ext_enabled"):
            self.after(900, self._bridge_start)
        self.after(2500, self._walled_status_poll)   # one perpetual poll
        if self.cfg.get("phone_enabled"):
            self.after(1100, self._phone_start)
        self.after(2600, self._phone_status_poll)  # phone-link status
        self.after(3000, self._scrub_timer_poll)  # photo-scrub nightly/status
        # Load exchange rates in the background so the price filter and deal
        # score work from the first view without waiting on a click.
        self.after(3500, self._ensure_rates_async)

    def _first_run_setup(self):
        # The Claude API key is ONLY needed for the optional AI web search, so
        # it isn't requested at startup. It's prompted when the user enables AI
        # web search, or via the "Enter/Change API key" link. Here we only set
        # up the profile.
        self._prompt_profile(force=False)
        # v6.2.11 (review C12): safety net — a tray Exit while the connect
        # dialog was up closes that dialog first and finishes the exit on a
        # later poll, but if the window is ever gone by the time we get here,
        # don't go on to open another dialog on it.
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self._maybe_offer_tier_sync()

    def _maybe_offer_tier_sync(self):
        """If the catalog has Black-belt locks but none carry a sub-tier
        (Black 1..5) — i.e. it was last synced by an older version — offer once
        to update it so the sub-tiers show up. Declining sets a flag so we don't
        nag; a successful update makes the check stop firing on its own."""
        if getattr(self, "_auto_synced", False):
            return   # a full catalog sync is already running automatically
        if self.cfg.get("tier_sync_offered"):
            return
        try:
            conn = db()
            n_black = conn.execute(
                "SELECT COUNT(*) FROM locks WHERE belt='Black'").fetchone()[0]
            n_tiered = conn.execute(
                "SELECT COUNT(*) FROM locks WHERE belt='Black' AND belt_full "
                "IS NOT NULL AND belt_full <> '' AND belt_full <> 'Black'"
            ).fetchone()[0]
            conn.close()
        except Exception:
            return
        if n_black and not n_tiered:
            if messagebox.askyesno(
                    "Update lock catalog?",
                    "Your lock catalog is a little out of date: Black-belt "
                    "locks aren't split into their sub-tiers (Black 1\u20135) "
                    "yet, so they all just show as \u201cBlack\u201d.\n\n"
                    "Update the catalog now to add the sub-tiers? It takes "
                    "about 10\u201320 seconds."):
                self._start_sync()
            else:
                self.cfg["tier_sync_offered"] = True
                save_cfg(self.cfg)

    def _ask_text(self, title, message, initial="", mask=False):
        """A self-contained modal text prompt. Built explicitly (not via
        tkinter.simpledialog) so nothing leaks between dialogs and so we fully
        control masking. Returns the entered string, or None if cancelled.
        When mask=True the entry shows dots (for secrets like the API key)."""
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=self.C_PANEL)
        win.transient(self)
        win.resizable(False, False)
        try:
            win.grab_set()          # modal
        except tk.TclError:
            pass

        tk.Label(win, text=message, bg=self.C_PANEL, fg=self.C_TEXT,
                 justify="left", font=("Segoe UI", 10), wraplength=520
                 ).pack(anchor="w", padx=16, pady=(16, 10))

        var = tk.StringVar(value=initial or "")
        entry = tk.Entry(win, textvariable=var, width=64,
                         bg=self.C_FIELD, fg=self.C_TEXT,
                         insertbackground=self.C_ACCENT, insertwidth=2,
                         relief="flat", font=("Consolas", 10),
                         show="•" if mask else "")
        entry.pack(fill="x", padx=16)
        entry.focus_set()

        result = {"value": None}

        def ok(_=None):
            result["value"] = var.get()
            win.destroy()

        def cancel(_=None):
            result["value"] = None
            win.destroy()

        # a "Show" toggle for the masked (API key) case, so the user can verify
        # what they typed without the value ever leaking into another dialog
        if mask:
            show_var = tk.BooleanVar(value=False)
            def toggle():
                entry.config(show="" if show_var.get() else "•")
            tk.Checkbutton(win, text="Show characters", variable=show_var,
                           command=toggle, bg=self.C_PANEL, fg=self.C_MUTE,
                           selectcolor=self.C_FIELD, activebackground=self.C_PANEL,
                           activeforeground=self.C_TEXT, font=("Segoe UI", 9)
                           ).pack(anchor="w", padx=14, pady=(6, 0))

        # Button row. Use FlatButton for the themed look, but fall back to
        # plain tk.Button if anything goes wrong building them — the dialog must
        # ALWAYS have working OK / Cancel buttons.
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(fill="x", padx=16, pady=(10, 16))
        try:
            FlatButton(btns, "OK", command=ok, kind="primary"
                       ).pack(side="right", padx=(8, 0))
            FlatButton(btns, "Cancel", command=cancel, kind="ghost"
                       ).pack(side="right")
        except Exception:
            tk.Button(btns, text="OK", command=ok, width=10,
                      bg=self.C_ACCENT, fg="#20140a", relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right", padx=(8, 0))
            tk.Button(btns, text="Cancel", command=cancel, width=10,
                      bg=self.C_PANEL2, fg=self.C_TEXT, relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right")

        win.bind("<Return>", ok)
        win.bind("<Escape>", cancel)
        # size + center over the parent, with a sane minimum so the buttons are
        # always on screen even if content is short.
        win.update_idletasks()
        try:
            need_w = max(560, win.winfo_reqwidth())
            need_h = max(230, win.winfo_reqheight())
            px, py = self.winfo_rootx(), self.winfo_rooty()
            pw, ph = self.winfo_width(), self.winfo_height()
            x = px + max(0, (pw - need_w) // 2)
            y = py + max(0, (ph - need_h) // 3)
            win.geometry(f"{need_w}x{need_h}+{x}+{y}")
        except Exception:
            pass
        self.wait_window(win)
        return result["value"]

    def _lpu_connect_dialog(self, url_prefill="", reason=""):
        """v6.2.9 / v7.0.1: the ONE modal that connects Lock Hunter to LPU —
        it asks only for the member's lpubelts.com profile link (the id is
        pulled out of it; the profile service is then asked with Lock
        Hunter's own token — no per-member key any more). Used at first
        run, by “Update profile” when nothing is saved, and by Settings….
        Returns the link (non-empty, containing a profile id) or None if the
        user chose Later/Escape."""
        win = tk.Toplevel(self)
        win.title("Connect Lock Hunter to LPU")
        win.configure(bg=self.C_PANEL)
        win.transient(self)
        win.resizable(False, False)
        try:
            win.grab_set()
        except tk.TclError:
            pass
        F = ("Segoe UI", 10)
        if reason:
            tk.Label(win, text=reason, bg=self.C_PANEL, fg=self.C_ACCENT,
                     justify="left", font=("Segoe UI Semibold", 10),
                     wraplength=560).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(win, bg=self.C_PANEL, fg=self.C_TEXT, justify="left",
                 font=F, wraplength=560, text=(
                     "Lock Hunter loads the locks you own and want from LPU's "
                     "profile service. It needs just one thing, stored only "
                     "on this computer:")
                 ).pack(anchor="w", padx=16, pady=(12 if not reason else 2, 8))
        tk.Label(win, bg=self.C_PANEL, fg=self.C_TEXT, justify="left",
                 font=("Segoe UI Semibold", 10),
                 text="Your LPU profile link").pack(anchor="w", padx=16)
        tk.Label(win, bg=self.C_PANEL, fg=self.C_MUTE, justify="left", font=F,
                 wraplength=560, text=(
                     "On lpubelts.com open your profile and copy the address "
                     "bar — any collection view is fine. It looks like  "
                     "https://lpubelts.com/#/profile/<your-id>\n"
                     "Your member id on its own works too, as does the "
                     "profile service URL.")
                 ).pack(anchor="w", padx=16, pady=(0, 4))
        url_var = tk.StringVar(value=url_prefill or "")
        url_entry = tk.Entry(win, textvariable=url_var, width=70,
                             bg=self.C_FIELD, fg=self.C_TEXT,
                             insertbackground=self.C_ACCENT, insertwidth=2,
                             relief="flat", font=("Consolas", 10))
        url_entry.pack(fill="x", padx=16)
        err = tk.Label(win, text="", bg=self.C_PANEL, fg="#e0705a",
                       justify="left", font=("Segoe UI", 9), wraplength=560)
        err.pack(anchor="w", padx=16, pady=(4, 0))

        result = {"value": None}

        def ok(_=None):
            url = url_var.get().strip()
            # v7.0.3: a bare id is accepted now, and this PC's phone pairing
            # code is the same shape (32 hex characters). Pasted into the
            # wrong box it would be sent to LPU's profile service, whose own
            # notice says every request is logged. Refuse the one value we
            # can actually recognise.
            try:
                tok = str(self._phone_token() or "")
            except Exception:
                tok = ""
            if tok and url.strip(_PROFILE_TRIM) == tok.strip(_PROFILE_TRIM):
                err.config(text="That's your phone pairing code, not your "
                                "profile. Your profile link comes from "
                                "lpubelts.com and has /profile/<id> in it.")
                url_entry.focus_set()
                return
            if not extract_profile_uid(url):
                err.config(text="That doesn't look like an LPU profile. "
                                "Paste your lpubelts.com profile link, the "
                                "profile service URL, or just your member id.")
                url_entry.focus_set()
                return
            result["value"] = url
            win.destroy()

        def later(_=None):
            result["value"] = None
            win.destroy()

        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(fill="x", padx=16, pady=(12, 16))
        try:
            FlatButton(btns, "Connect", command=ok, kind="primary"
                       ).pack(side="right", padx=(8, 0))
            FlatButton(btns, "Later", command=later, kind="ghost"
                       ).pack(side="right")
        except Exception:
            tk.Button(btns, text="Connect", command=ok, width=10,
                      bg=self.C_ACCENT, fg="#20140a", relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right", padx=(8, 0))
            tk.Button(btns, text="Later", command=later, width=10,
                      bg=self.C_PANEL2, fg=self.C_TEXT, relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right")
        win.bind("<Return>", ok)
        win.bind("<Escape>", later)
        url_entry.focus_set()
        win.update_idletasks()
        try:
            need_w = max(600, win.winfo_reqwidth())
            need_h = max(220, win.winfo_reqheight())
            px, py = self.winfo_rootx(), self.winfo_rooty()
            pw, ph = self.winfo_width(), self.winfo_height()
            win.geometry(f"{need_w}x{need_h}+{px + max(0, (pw - need_w) // 2)}"
                         f"+{py + max(0, (ph - need_h) // 3)}")
        except Exception:
            pass
        self.wait_window(win)
        return result["value"]

    def _lpu_connect(self, reason="", run_import=True):
        """Show the connect dialog pre-filled from config; on Connect save the
        link and (optionally) start the import. Returns True when the user
        connected."""
        cur_url = str(self.cfg.get("profile_url") or "")
        url = self._lpu_connect_dialog(cur_url, reason=reason)
        if url is None:
            return False
        # v7.0.3: whatever shape was accepted (link / service URL / bare
        # id), store ONE shape. Must happen BEFORE collection= is glued on -
        # see canonical_profile_url for what that would otherwise do to a
        # bare id.
        url = canonical_profile_url(url) or url
        # normalize the saved link (the import ignores collection=; this
        # only keeps it consistent)
        url = re.sub(r"[?&]collection=[^&]*", "", url)
        url = url + ("&collection=Any" if "?" in url else "?collection=Any")
        self.cfg["profile_url"] = url
        save_cfg(self.cfg)
        try:
            self.profile_var.set(url)
        except Exception:
            pass
        if getattr(self, "_lpu_link_lbl", None) is not None:
            try:
                self._lpu_link_lbl.config(text=self._lpu_link_status())
            except tk.TclError:
                pass
        if run_import:
            self._start_profile_import()
        return True

    def _lpu_link_status(self):
        """Settings… label: which profile is connected (its id) and whether
        its collection has actually been loaded at least once, or none."""
        uid = extract_profile_uid(str(self.cfg.get("profile_url") or ""))
        if not uid:
            return "no profile link saved"
        if self.cfg.get("profile_uid") == uid:
            return f"connected: profile {uid}"
        return f"profile {uid} — not loaded yet"

    def _prompt_profile_link(self):
        """Settings… → LPU profile → Connect/Change…. Same connect dialog,
        pre-filled; a new link loads that collection right away."""
        if self._lpu_connect():
            if getattr(self, "_profile_rerun", False):
                self.status.set("LPU profile link saved — it loads as soon "
                                "as the running import finishes.")
            else:
                self.status.set("LPU profile link saved — loading your "
                                "collection…")
        elif not self.cfg.get("profile_url"):
            self.status.set("No LPU profile link saved.")

    def _prompt_api_key(self, force=False):
        """Ask for the Claude API key. If force=False, skips when one is saved.
        The value is stored in config + key_var. Masked with dots; a 'Show
        characters' toggle lets the user verify it.

        When a key is already saved (startup re-prompt), the field is pre-filled
        (masked) so the user can just press OK to keep it, change it, or clear
        it. Cancelling keeps whatever was already saved."""
        if not force and self.cfg.get("api_key"):
            return
        current = self.cfg.get("api_key", "")
        if current:
            msg = ("Confirm your Claude API key (needed to run live searches).\n\n"
                   "Your saved key is filled in below (hidden). Press OK to keep "
                   "it, type a new one to change it, or clear the box and press "
                   "OK to remove it. Cancel keeps your current key.\n\n"
                   "Keys start with  sk-ant-  and come from console.anthropic.com "
                   "(Settings → API keys). Your key is stored locally only.")
        else:
            msg = ("Enter your Claude API key so Lock Hunter can run live searches.\n\n"
                   "It starts with  sk-ant-  and comes from console.anthropic.com "
                   "(Settings → API keys). Click Cancel to open the setup guide.\n\n"
                   "Your key is stored locally on this computer only.")
        ans = self._ask_text("Claude API key", msg, initial=current, mask=True)
        if ans is None:
            # Cancel: keep whatever was already saved. Only open the setup guide
            # when there's no key at all to keep.
            if not self.cfg.get("api_key"):
                self._show_api_key_help()
            return
        ans = ans.strip()
        if ans:
            # v7.0.2 (B22): a wrong paste (an LPU link, a password…) used to
            # be saved without a word and then failed every AI-ticked search
            # ("API error 401"). Claude keys start with sk-ant-; anything
            # else is confirmed first, never refused.
            if not _looks_like_claude_key(ans) and not messagebox.askyesno(
                    "Claude API key",
                    "That doesn't look like a Claude API key — they start "
                    "with  sk-ant-  (console.anthropic.com → API keys).\n\n"
                    "Save it anyway?", parent=self):
                if hasattr(self, "status"):
                    self.status.set("API key not changed.")
                return
            self.key_var.set(ans)
            self.cfg["api_key"] = ans
            save_cfg(self.cfg)
            if hasattr(self, "status"):
                self.status.set("API key saved.")
            log("API key saved")
        else:
            # Box submitted empty -> user chose to remove the saved key.
            if self.cfg.get("api_key"):
                self.cfg.pop("api_key", None)
                save_cfg(self.cfg)
                self.key_var.set("")
                if hasattr(self, "status"):
                    self.status.set("API key removed.")
                log("API key removed by user")

    def _prompt_profile(self, force=False):
        """First-run / “Update profile with nothing saved” entry point:
        shows the connect dialog (profile link). With force=False it is
        silent when a link is already saved; with NOTHING saved it asks once
        per version (v6.2.11, review C2) — a member who chose Later isn't
        nagged daily; the Locks tab's “Update profile” (while nothing is
        saved) and Settings… → LPU profile (any time) open the same dialog.
        On Connect, the import runs."""
        if not force:
            if self.cfg.get("profile_url"):
                return
            if self.cfg.get("lpu_connect_prompted") == VERSION:
                try:
                    self.status.set(
                        "Not connected to LPU yet — “Update profile” on the "
                        "Locks tab (or Settings…) connects your profile "
                        "whenever you like.")
                except Exception:
                    pass
                return
            self.cfg["lpu_connect_prompted"] = VERSION
            save_cfg(self.cfg)
        self._lpu_connect()

    def _set_window_icon(self):
        """Set the taskbar / title-bar icon. Uses the .ico on Windows and a
        PNG via iconphoto as a cross-platform fallback. Kept on self so the
        PhotoImage isn't garbage-collected. Records what it found so the
        problem is diagnosable from the log if an icon doesn't appear."""
        # First, keep the STABLE icon copies (the ones desktop shortcuts point
        # their icon at) in sync with what THIS build ships — so an icon
        # change reaches every existing shortcut the moment the new build
        # runs once, without re-running any installer.
        _refresh_stable_icons()
        # Prefer the STABLE copies under ~/.lockhunter/assets over the ones in
        # the PyInstaller unpack folder. Tk keeps the icon file open for the
        # life of the window, and a handle inside %TEMP%\\_MEIxxxxxx is exactly
        # what stops the bootloader deleting that folder on exit ("Failed to
        # remove temporary directory"). _refresh_stable_icons has just written
        # this build's icons there, so they are always current.
        stable = os.path.join(os.path.expanduser("~"), ".lockhunter", "assets")
        def _icon(name):
            local = os.path.join(stable, name)
            if os.path.exists(local):
                return local
            return resource_path("assets", name)
        ico = _icon("lpu_icon.ico")
        png = _icon("lpu_icon_256.png")
        self._icon_paths = (ico, png)
        found = []
        # .ico for the Windows title bar / taskbar
        try:
            if os.path.exists(ico):
                self.iconbitmap(default=ico)
                found.append("ico")
        except Exception:
            pass
        # PNG via iconphoto (works on all platforms; on Windows this also feeds
        # the taskbar icon and is more reliable than iconbitmap alone).
        try:
            if os.path.exists(png):
                if HAVE_PIL:
                    with Image.open(png) as _im:      # close the file handle
                        self._app_icon = ImageTk.PhotoImage(_im.copy())
                else:
                    self._app_icon = tk.PhotoImage(file=png)
                self.iconphoto(True, self._app_icon)
                found.append("png")
        except Exception:
            pass
        try:
            if found:
                log(f"Window icon set from: {', '.join(found)}")
            else:
                log(f"Window icon NOT set — assets missing. Looked for: {ico}")
        except Exception:
            pass

    def _reapply_window_icon(self):
        """Re-assert the icon after the window is mapped. Some Windows/Tk
        combinations drop the title-bar icon set during __init__, so we set it
        again once the window actually exists on screen."""
        try:
            ico = resource_path("assets", "lpu_icon.ico")
            if os.path.exists(ico):
                self.iconbitmap(default=ico)
            if getattr(self, "_app_icon", None) is not None:
                self.iconphoto(True, self._app_icon)
        except Exception:
            pass

    def _load_header_logo(self):
        """Return a small PhotoImage of the LPU logo for the header, or None.
        Prefers PIL (clean resize + flatten onto the panel color); falls back
        to Tk's PhotoImage subsample if PIL isn't available."""
        png = resource_path("assets", "lpu_icon_256.png")
        if not os.path.exists(png):
            return None
        target = 36
        if HAVE_PIL:
            try:
                im = Image.open(png).convert("RGBA")
                # flatten onto the header panel color so the black art blends
                bg = Image.new("RGBA", im.size, self._hex_to_rgba(self.C_PANEL2))
                im = Image.alpha_composite(bg, im).convert("RGB")
                im = im.resize((target, target), Image.LANCZOS)
                return ImageTk.PhotoImage(im)
            except Exception:
                pass
        try:
            img = tk.PhotoImage(file=png)
            factor = max(1, img.width() // target)
            return img.subsample(factor, factor)
        except Exception:
            return None

    @staticmethod
    def _hex_to_rgba(h):
        h = h.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)

    def _apply_theme(self):
        self.configure(bg=self.C_BG)
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        f_body = ("Segoe UI", 10)
        style.configure(".", background=self.C_BG, foreground=self.C_TEXT,
                        fieldbackground=self.C_FIELD, bordercolor=self.C_LINE,
                        lightcolor=self.C_LINE, darkcolor=self.C_LINE,
                        troughcolor=self.C_FIELD, focuscolor=self.C_ACCENT,
                        font=f_body)
        style.configure("TFrame", background=self.C_BG)
        style.configure("Card.TFrame", background=self.C_PANEL)
        style.configure("TLabel", background=self.C_BG, foreground=self.C_TEXT, font=f_body)
        style.configure("Card.TLabel", background=self.C_PANEL, foreground=self.C_TEXT)
        style.configure("CardTitle.TLabel", background=self.C_PANEL,
                        foreground=self.C_ACCENT, font=("Segoe UI Semibold", 10))
        style.configure("Muted.TLabel", background=self.C_PANEL, foreground=self.C_MUTE,
                        font=("Segoe UI", 9))
        style.configure("Field.TLabel", background=self.C_PANEL, foreground=self.C_MUTE,
                        font=("Segoe UI", 9))
        style.configure("TCheckbutton", background=self.C_PANEL, foreground=self.C_TEXT,
                        font=f_body, focuscolor=self.C_PANEL)
        style.map("TCheckbutton",
                  background=[("active", self.C_PANEL)],
                  indicatorcolor=[("selected", self.C_ACCENT), ("!selected", self.C_FIELD)],
                  foreground=[("active", self.C_ACCENT)])
        # inputs: flat, padded, subtle border that turns amber on focus
        style.configure("TEntry", fieldbackground=self.C_FIELD, foreground=self.C_TEXT,
                        insertcolor=self.C_ACCENT, insertwidth=2,
                        bordercolor=self.C_LINE,
                        lightcolor=self.C_LINE, darkcolor=self.C_LINE,
                        padding=6, relief="flat")
        style.map("TEntry", bordercolor=[("focus", self.C_ACCENT)],
                  lightcolor=[("focus", self.C_ACCENT)])
        style.configure("TCombobox", fieldbackground=self.C_FIELD, background=self.C_PANEL2,
                        foreground=self.C_TEXT, arrowcolor=self.C_ACCENT,
                        insertcolor=self.C_ACCENT, insertwidth=2,
                        bordercolor=self.C_LINE, lightcolor=self.C_LINE,
                        darkcolor=self.C_LINE, padding=5, relief="flat")
        style.map("TCombobox", fieldbackground=[("readonly", self.C_FIELD)],
                  foreground=[("readonly", self.C_TEXT)],
                  selectbackground=[("readonly", self.C_FIELD),
                                    ("!focus", self.C_FIELD)],
                  selectforeground=[("readonly", self.C_TEXT),
                                    ("!focus", self.C_TEXT)],
                  bordercolor=[("focus", self.C_ACCENT)],
                  arrowcolor=[("active", self.C_ACCENT2)])
        self.option_add("*TCombobox*Listbox.background", self.C_FIELD)
        self.option_add("*TCombobox*Listbox.foreground", self.C_TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", self.C_ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#20140a")
        self.option_add("*TCombobox*Listbox.font", f_body)
        self.option_add("*TCombobox*Listbox.borderWidth", 0)
        # Make the blinking text caret clearly visible on the dark theme in any
        # plain tk widgets too (amber, 2px), matching the ttk styles above.
        self.option_add("*Entry.insertBackground", self.C_ACCENT)
        self.option_add("*Entry.insertWidth", 2)
        self.option_add("*Text.insertBackground", self.C_ACCENT)
        self.option_add("*Text.insertWidth", 2)
        # results table
        style.configure("Treeview", background=self.C_FIELD, fieldbackground=self.C_FIELD,
                        foreground=self.C_TEXT, bordercolor=self.C_LINE,
                        rowheight=26, font=("Segoe UI", 9))
        style.map("Treeview", background=[("selected", self.C_SEL)],
                  foreground=[("selected", self.C_ACCENT)])
        style.configure("Treeview.Heading", background=self.C_PANEL2,
                        foreground=self.C_MUTE, relief="flat",
                        font=("Segoe UI Semibold", 9), padding=6)
        style.map("Treeview.Heading",
                  background=[("active", self.C_LINE)],
                  foreground=[("active", self.C_ACCENT)])
        # Scrollbars must be SEEN on the dark theme: a wide bar with a
        # clearly lighter thumb (amber when hovered/dragged), not the old
        # panel-on-background camouflage that made them invisible.
        style.configure("Vertical.TScrollbar", background=self.C_MUTE,
                        troughcolor=self.C_PANEL, arrowcolor=self.C_TEXT,
                        bordercolor=self.C_PANEL, relief="flat",
                        width=16, arrowsize=16)
        style.map("Vertical.TScrollbar",
                  background=[("active", self.C_ACCENT),
                              ("pressed", self.C_ACCENT)])

    # ---- UI construction
    # ---------- remember-the-window ----------
    # Tk reports geometry as WxH+X+Y where a NEGATIVE coordinate (a window on
    # a monitor left of / above the primary) appears as "+-880" — the "+" is
    # the separator, the "-" belongs to the number. (A bare "-880" would mean
    # "measured from the right screen edge" — different thing entirely.)
    _GEOM_RE = re.compile(r"^(\d{3,5})x(\d{3,5})\+(-?\d+)\+(-?\d+)$")

    def _recover_broken_db(self, err):
        """lockhunter.db could not be opened. Explain it, and offer the one
        repair a user can actually perform: set the damaged file aside and
        start fresh. Everything in it re-downloads (catalog, profile); only
        local price history and priorities are lost, so this is never done
        without asking."""
        log(f"Database unreadable: {err}")
        keep = f"{DB_PATH}.broken-{datetime.datetime.now():%Y%m%d-%H%M%S}"
        if not messagebox.askyesno(
                "Lock Hunter — database problem",
                f"Lock Hunter's database can't be opened:\n\n{err}\n\n"
                "This usually means the file was damaged by a power cut or a "
                "disk problem.\n\nSet the damaged file aside and start with a "
                "fresh one? Your catalog and collection re-download on their "
                "own; locally-stored price history and priority flags would "
                "be lost.\n\nThe old file is kept, not deleted, so it can "
                "still be recovered by hand:\n"
                f"{os.path.basename(keep)}"):
            messagebox.showinfo(
                "Lock Hunter",
                "Leaving the database alone. Lock Hunter can't run until it "
                "is repaired or removed — it lives in:\n\n" + APP_DIR)
            raise SystemExit(1)
        try:
            for suffix in ("", "-wal", "-shm"):
                src = DB_PATH + suffix
                if os.path.exists(src):
                    os.replace(src, keep + suffix)
            init_db()
            log(f"Started a fresh database; the damaged one is at {keep}")
            messagebox.showinfo(
                "Lock Hunter",
                "Started with a fresh database. The damaged one was kept as\n"
                f"{os.path.basename(keep)}\n\nin " + APP_DIR)
        except Exception as e2:
            messagebox.showerror(
                "Lock Hunter",
                f"Couldn't replace the damaged database: {e2}\n\n"
                f"Please delete or rename this file by hand:\n{DB_PATH}")
            raise SystemExit(1)

    def _restore_window_geometry(self):
        """Reapply the last session's window size/position/maximized state
        (saved eagerly by _save_window_state). Off-screen or nonsense values
        are clamped so the window always comes back reachable — e.g. after
        unplugging the monitor it was last on."""
        m = self._GEOM_RE.match(str(self.cfg.get("win_geometry") or ""))
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            x, y = int(m.group(3)), int(m.group(4))
            try:
                sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            except Exception:
                sw, sh = 1280, 800
            w = max(900, min(w, sw))
            h = max(560, min(h, sh - 90))   # keep clear of the taskbar,
            # same reserve as the default first-launch geometry
            # keep enough of the title bar on-screen to grab with the mouse
            x = max(120 - w, min(x, sw - 120))
            y = max(0, min(y, sh - 80))
            # "+{x}" yields "+-880" for negative coords — that IS Tk's valid
            # form for a negative coordinate (see _GEOM_RE note above)
            self.geometry(f"{w}x{h}+{x}+{y}")
        if self.cfg.get("win_zoomed"):
            try:
                self.state("zoomed")       # maximized (Windows)
            except tk.TclError:
                pass                       # not supported on this platform

    def _restore_results_sort(self):
        """Reapply the results table's last sort choice. Runs after _build_ui
        (which resets _sort_col) and before the first _refresh_table."""
        col = self.cfg.get("results_sort_col")
        if col in ("lock", "title", "price", "site", "loc", "rarity"):
            self._sort_col = col
            self._sort_rev = bool(self.cfg.get("results_sort_rev"))
            for c, base in self._res_heads.items():
                mark = ""
                if c == self._sort_col:
                    mark = "  ▼" if self._sort_rev else "  ▲"
                self.tree.heading(c, text=base + mark)

    def _on_window_configure(self, evt=None):
        # A binding on a toplevel fires for its DESCENDANT widgets too — only
        # the window's own moves/resizes matter here.
        if evt is not None and evt.widget is not self:
            return
        if getattr(self, "_win_save_after", None) is not None:
            try:
                self.after_cancel(self._win_save_after)
            except Exception:
                pass
        self._win_save_after = self.after(750, self._save_window_state)

    def _on_close_window(self):
        """The real close (tray → Exit, or the X when no tray icon could be
        shown): flush the (debounced) window state, take every tray icon
        down synchronously (v6.2.11, review B11 — no ghost icons), then
        destroy(). destroy() ends mainloop, after which the existing
        hard-exit path (os._exit) runs unchanged."""
        try:
            self._save_window_state()
        except Exception:
            pass
        try:
            self._tray_shutdown()
        except Exception:
            pass
        self.destroy()

    def _save_window_state(self):
        """Debounced <Configure> target: persist zoomed state and (when not
        maximized) the normal geometry, so the next launch reopens the same."""
        self._win_save_after = None
        try:
            # Never sample from a WITHDRAWN (tray-hidden) or iconic window:
            # state() would read "withdrawn", flipping the saved maximized
            # flag off and clobbering the real geometry (tray Exit, an
            # orphaned debounce timer, or a queued second X-click). The state
            # was already flushed pre-withdraw by the tray hide.
            if self.state() not in ("normal", "zoomed"):
                return
            zoomed = (self.state() == "zoomed")
            geom = self.geometry()
        except Exception:
            return
        changed = False
        if zoomed != bool(self.cfg.get("win_zoomed")):
            self.cfg["win_zoomed"] = zoomed
            changed = True
        # While maximized, keep the last NORMAL geometry saved so
        # un-maximizing next session restores a sensible size.
        if (not zoomed and self._GEOM_RE.match(geom)
                and geom != self.cfg.get("win_geometry")):
            self.cfg["win_geometry"] = geom
            changed = True
        if changed:
            save_cfg(self.cfg)

    def _card(self, parent, title):
        """A raised panel with a title strip — the building block of the UI."""
        outer = tk.Frame(parent, bg=self.C_LINE, bd=0, highlightthickness=0)
        inner = tk.Frame(outer, bg=self.C_PANEL)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        outer.title_bar = None
        if title:
            bar = tk.Frame(inner, bg=self.C_PANEL)
            bar.pack(fill="x", padx=14, pady=(10, 0))
            tk.Frame(bar, bg=self.C_ACCENT, width=3, height=14).pack(side="left", padx=(0, 8))
            tk.Label(bar, text=title, bg=self.C_PANEL, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 10)).pack(side="left")
            # expose the title strip so a caller can drop an extra widget (an
            # (i) help icon, a button) right next to the title text
            outer.title_bar = bar
        body = tk.Frame(inner, bg=self.C_PANEL)
        body.pack(fill="both", expand=True, padx=14, pady=12)
        return outer, body

    def _field_label(self, parent, text):
        return tk.Label(parent, text=text, bg=self.C_PANEL, fg=self.C_MUTE,
                        font=("Segoe UI", 9))

    def _build_ui(self):
        # ---- header bar
        header = tk.Frame(self, bg=self.C_PANEL2, height=52)
        header.pack(fill="x"); header.pack_propagate(False)
        # LPU logo at the top-left (falls back to a lock glyph if unavailable)
        logo = self._load_header_logo()
        if logo is not None:
            self._header_logo = logo
            tk.Label(header, image=logo, bg=self.C_PANEL2).pack(side="left", padx=(16, 8))
            tk.Label(header, text="LOCK HUNTER", bg=self.C_PANEL2, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 15)).pack(side="left")
        else:
            tk.Label(header, text="🔒  LOCK HUNTER", bg=self.C_PANEL2, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 15)).pack(side="left", padx=18)
        self.count_var = tk.StringVar(value="")
        header_right = tk.Frame(header, bg=self.C_PANEL2)
        header_right.pack(side="right", padx=18)
        tk.Label(header_right, textvariable=self.count_var, bg=self.C_PANEL2,
                 fg=self.C_MUTE, font=("Segoe UI", 9),
                 justify="right").pack(side="top", anchor="e")
        # ---- tab bar
        tabbar = tk.Frame(self, bg=self.C_PANEL2)
        tabbar.pack(fill="x")
        self._tabs = {}
        self._tab_name = tk.StringVar(value="Search")
        self._tab_history = []          # for the mouse "back" button
        # Mouse back button → previous tab. Different platforms/mice report the
        # extra buttons differently, so bind the common candidates. (On Windows
        # the wheel is <MouseWheel>, so Button-4/5 don't conflict with scroll.)
        for seq in ("<Button-8>", "<Button-4>"):
            try:
                self.bind_all(seq, self._go_back_tab)
            except tk.TclError:
                pass
        # v6.2.8: the Owners tab is no longer offered. Its page and code are
        # still built below (nothing else in the app changes), but there is
        # no tab for it and _show_tab refuses the name — the feature read
        # every collector's document from LPU's database, which LPU has
        # asked tools to stop doing.
        for name in ("Search", "Locks", "Collection", "Compare"):
            b = tk.Label(tabbar, text=name, bg=self.C_PANEL2, fg=self.C_MUTE,
                         font=("Segoe UI Semibold", 11), padx=22, pady=10,
                         cursor="hand2")
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, n=name: self._show_tab(n))
            self._tabs[name] = b
        tk.Frame(self, bg=self.C_ACCENT, height=2).pack(fill="x")

        # ---- tab body container (pages stack in the same spot)
        # NOTE: packed LAST (below), after the status bar has claimed its strip
        # at the bottom. Pack hands out space in pack order, so if the page
        # area went first it would take the whole window on a short screen and
        # push the status bar (and Export / Help / version) off the display.
        self._pages = tk.Frame(self, bg=self.C_BG)
        self.page_search = tk.Frame(self._pages, bg=self.C_BG)
        self.page_locks = tk.Frame(self._pages, bg=self.C_BG)
        self.page_collection = tk.Frame(self._pages, bg=self.C_BG)
        self.page_compare = tk.Frame(self._pages, bg=self.C_BG)
        self.page_owners = tk.Frame(self._pages, bg=self.C_BG)

        self._build_search_tab(self.page_search)
        self._build_locks_tab(self.page_locks)
        self._build_collection_tab(self.page_collection)
        self._build_compare_tab(self.page_compare)
        self._build_owners_tab(self.page_owners)

        # ---- status bar (with version on the right)
        # Packed to the BOTTOM before the page area, so it is never the thing
        # that gets clipped when the window is short.
        statusbar = tk.Frame(self, bg=self.C_PANEL2)
        statusbar.pack(side="bottom", fill="x")
        tk.Frame(self, bg=self.C_LINE, height=1).pack(side="bottom", fill="x")
        self.status = tk.StringVar(value="Ready — pick a lock and click Search live. Double-click a result to open it.")
        # width=1 and no textvariable: with either, the label REQUESTS as much
        # room as its text needs, so pack hands it the whole bar and a long
        # message runs straight over the Export / Help / updates links. The
        # text is set by _fit_status_text, trimmed to the space left over.
        self.status_label = tk.Label(
            statusbar, text=self.status.get(), bg=self.C_PANEL2, width=1,
            fg=self.C_MUTE, font=("Segoe UI", 9), anchor="w", padx=14, pady=7)
        # Packed LAST (below), after the right-hand links have claimed their
        # space: a long status line — an image-fetch error carries a whole
        # urllib3 repr — used to take the entire bar and push Export, Help,
        # Check for updates and the version number off the window.
        tk.Label(statusbar, text=f"v{VERSION}", bg=self.C_PANEL2, fg=self.C_MUTE,
                 font=("Segoe UI", 9), padx=14, pady=7).pack(side="right")
        upd = tk.Label(statusbar, text="Check for updates", bg=self.C_PANEL2,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2", pady=7)
        upd.pack(side="right")
        upd.bind("<Button-1>", lambda _e: self._check_for_updates())

        # Help: builds a diagnostic report, copies it to the clipboard, and
        # opens a pre-filled GitHub issue page (the report pastes with Ctrl+V;
        # the full report is also saved to a file as a fallback).
        hlp = tk.Label(statusbar, text="Help", bg=self.C_PANEL2,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2", pady=7)
        hlp.pack(side="right", padx=(0, 16))
        hlp.bind("<Button-1>", lambda _e: self._open_help_email())

        # Export the current Search results to an Excel file.
        exp = tk.Label(statusbar, text="Export Lock Search", bg=self.C_PANEL2,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2", pady=7)
        exp.pack(side="right", padx=(0, 16))
        exp.bind("<Button-1>", lambda _e: self._export_search_xlsx())
        # the message gets whatever is left, and is trimmed to fit
        self.status_label.pack(side="left", fill="x", expand=True)
        self.status_label.bind(
            "<Configure>", lambda _e: self._fit_status_text())
        self.status.trace_add("write", lambda *_a: self._fit_status_text())

        # now the pages take whatever height is left over
        self._pages.pack(side="top", fill="both", expand=True)

        self._show_tab("Search")


    def _show_tab(self, name, record=True):
        if name == "Owners":                 # v6.2.8: tab retired (see tabbar)
            name = "Search"
        cur = self._tab_name.get()
        if record and cur and cur != name:
            # remember where we came from for the mouse "back" button
            self._tab_history.append(cur)
        self._tab_name.set(name)
        for n, b in self._tabs.items():
            if n == name:
                b.config(fg=self.C_ACCENT, bg=self.C_PANEL)
            else:
                b.config(fg=self.C_MUTE, bg=self.C_PANEL2)
        self.page_search.pack_forget()
        self.page_locks.pack_forget()
        self.page_collection.pack_forget()
        self.page_compare.pack_forget()
        self.page_owners.pack_forget()
        page = {"Search": self.page_search, "Locks": self.page_locks,
                "Collection": self.page_collection,
                "Compare": self.page_compare,
                "Owners": self.page_owners}.get(name, self.page_search)
        page.pack(fill="both", expand=True)
        if name == "Locks":
            self._refresh_locks_table()
        elif name == "Collection":
            self._refresh_collection_tab()
        # mouse-wheel scrolls the Collection dashboard while it's the visible
        # tab (bound app-wide there because wheel events land on whichever
        # child widget is under the pointer); unbound on every other tab
        if name == "Collection":
            self.bind_all("<MouseWheel>", self._coll_wheel)
        else:
            self.unbind_all("<MouseWheel>")

    def _coll_scroll_sync(self):
        """Keep the Collection dashboard from scrolling past its content.

        Pins the scrollregion to exactly the content height, then compares that
        to the viewport: if everything fits, the scrollbar is removed and the
        view is snapped to the top (nothing to scroll into empty space);
        otherwise the scrollbar is shown. Loop-safe — the dashboard's wrap
        widths are fixed, so hiding/showing the ~16px scrollbar never changes
        the content height, and the shown/hidden flag is only touched when the
        state actually flips."""
        cv = getattr(self, "_coll_canvas", None)
        vs = getattr(self, "_coll_scrollbar", None)
        if cv is None or vs is None:
            return
        bbox = cv.bbox("all")
        if not bbox:
            return
        cv.configure(scrollregion=(0, 0, bbox[2], bbox[3]))
        try:
            view_h = cv.winfo_height()
        except Exception:
            return
        need = bbox[3] > view_h + 1
        if need and self._coll_sb_shown is not True:
            vs.pack(side="right", fill="y")
            self._coll_sb_shown = True
        elif not need and self._coll_sb_shown is not False:
            vs.pack_forget()
            cv.yview_moveto(0)     # everything fits — sit at the top
            self._coll_sb_shown = False

    def _coll_wheel(self, e):
        """Wheel-scroll the Collection dashboard — except over its Treeviews,
        which scroll themselves (avoids double-scrolling), and except when the
        whole dashboard already fits (so the wheel can't drag it into empty
        space)."""
        w = None
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except Exception:
            pass
        while w is not None:
            if isinstance(w, ttk.Treeview):
                return
            w = getattr(w, "master", None)
        cv = getattr(self, "_coll_canvas", None)
        if cv is None:
            return
        bbox = cv.bbox("all")
        # +1 to match the scrollbar-visibility threshold in _coll_scroll_sync,
        # so "bar hidden" and "wheel inert" flip at exactly the same point
        if bbox and bbox[3] <= cv.winfo_height() + 1:
            return          # content fits — nothing to scroll
        try:
            cv.yview_scroll(-1 if e.delta > 0 else 1, "units")
        except Exception:
            pass

    def _go_back_tab(self, _e=None):
        """Mouse 'back' button: return to the previously-viewed tab."""
        hist = getattr(self, "_tab_history", None)
        if hist:
            prev = hist.pop()
            self._show_tab(prev, record=False)
        return "break"

    # ---------- COLLECTION TAB (LPU-belt-styled dashboard) ----------
    def _build_collection_tab(self, wrap):
        """Static structure of the Collection dashboard; data is filled by
        _refresh_collection_tab (on tab show, and after a profile import).
        Styled after lpubelts.com: belts in White→Black order, each in its
        official LPU belt colour, with a completion bar.

        The whole tab is VERTICALLY SCROLLABLE (canvas + inner frame): the
        dashboard is taller than smaller windows, and without this the
        RAREST YOU OWN / RAREST YOU'RE MISSING cards at the bottom were
        simply pushed off-screen."""
        holder = tk.Frame(wrap, bg=self.C_BG)
        holder.pack(fill="both", expand=True)
        cv = tk.Canvas(holder, bg=self.C_BG, highlightthickness=0, bd=0)
        vs = ttk.Scrollbar(holder, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(cv, bg=self.C_BG)
        win = cv.create_window((0, 0), window=inner, anchor="nw")
        self._coll_canvas = cv
        self._coll_scrollbar = vs
        self._coll_sb_shown = None
        # Keep the scrollregion hugging the content, and — the actual fix for
        # "the page still scrolls even though everything fits" — only show the
        # scrollbar (and only let the wheel move) when the content is genuinely
        # taller than the viewport. When it fits, the bar is hidden and the view
        # is pinned to the top, so there is nothing to scroll into empty space.
        inner.bind("<Configure>", lambda e: self._coll_scroll_sync())
        cv.bind("<Configure>",
                lambda e: (cv.itemconfigure(win, width=e.width),
                           self._coll_scroll_sync()))
        pad = tk.Frame(inner, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=(10, 12))

        # Top card: summary + belt-progress bars
        top_card, top = self._card(pad, "MY COLLECTION")
        top_card.pack(fill="x")
        self.coll_summary_var = tk.StringVar(value="")
        tk.Label(top, textvariable=self.coll_summary_var, bg=self.C_PANEL,
                 fg=self.C_TEXT, font=("Segoe UI", 11), justify="left",
                 anchor="w").pack(fill="x", pady=(0, 8))
        tk.Label(top, text="Belt progress", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI Semibold", 9)).pack(anchor="w")
        # Container the belt rows get (re)built into on refresh. The rows are
        # split across TWO side-by-side columns (see _refresh_collection_tab):
        # ten belts in one column left a wide empty gutter and pushed
        # everything below it down the page.
        self.coll_belts = tk.Frame(top, bg=self.C_PANEL)
        self.coll_belts.pack(fill="x", pady=(4, 0))
        self.coll_empty_var = tk.StringVar(value="")
        tk.Label(top, textvariable=self.coll_empty_var, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=("Segoe UI", 10), justify="left",
                 wraplength=900, anchor="w").pack(fill="x")

        # Middle: "Hunt next" ranked wishlist. Custom title bar (same style
        # _card draws) so the "Clear price history" button can sit on the
        # heading line, to the right of the title.
        hn_card, hn = self._card(pad, "")
        hn_card.pack(fill="both", expand=True, pady=(10, 0))
        hn_bar = tk.Frame(hn, bg=self.C_PANEL)
        hn_bar.pack(fill="x", pady=(0, 6))
        tk.Frame(hn_bar, bg=self.C_ACCENT, width=3, height=14).pack(
            side="left", padx=(0, 8))
        tk.Label(hn_bar, text="HUNT NEXT  —  your wishlist, most gettable first",
                 bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 10)).pack(side="left")
        # Wipes listing_history (the data behind ✓ deal, Times seen, Typical
        # price) so it rebuilds from scratch on future searches.
        FlatButton(hn_bar, "Clear price history",
                   command=self._clear_price_history,
                   kind="subtle").pack(side="right")
        tk.Label(hn, text=("Ranked by how often each wishlist lock has actually "
                           "shown up in your searches, then by how common it is. "
                           "“Grab it” = shows up often; “Grail” "
                           "= rarely seen and rare."),
                 bg=self.C_PANEL, fg=self.C_MUTE, font=("Segoe UI", 9),
                 justify="left", wraplength=900, anchor="w").pack(
            fill="x", pady=(0, 6))
        hn_tbl = tk.Frame(hn, bg=self.C_PANEL)
        hn_tbl.pack(fill="both", expand=True)
        hn_cols = ("lock", "belt", "rarity", "seen", "price", "verdict")
        hn_heads = ("Lock", "Belt", "Rarity", "Times seen", "Typical price",
                    "Verdict")
        hn_w = (200, 90, 90, 90, 110, 130)
        # Lock/Belt/Verdict read as text (left); the three DATA columns —
        # rarity, times seen, typical price — are centred, headings included,
        # so each number sits under its own title instead of drifting away
        # from it.
        hn_anchor = ("w", "w", "center", "center", "center", "w")
        self.huntnext_tree = ttk.Treeview(hn_tbl, columns=hn_cols,
                                          show="headings", height=8)
        for c, h, w, a in zip(hn_cols, hn_heads, hn_w, hn_anchor):
            self.huntnext_tree.heading(c, text=h, anchor=a)
            self.huntnext_tree.column(c, width=w, anchor=a)
        hn_vs = ttk.Scrollbar(hn_tbl, orient="vertical",
                              command=self.huntnext_tree.yview)
        self.huntnext_tree.configure(yscrollcommand=hn_vs.set)
        hn_vs.pack(side="right", fill="y")
        self.huntnext_tree.pack(side="left", fill="both", expand=True)
        self.huntnext_tree.tag_configure("odd", background=self.C_PANEL)
        self.huntnext_tree.tag_configure("even", background=self.C_FIELD)
        # Hunt Next rows read in the normal primary text colour (Ferf's
        # request — the green was reserved-looking); the "grab" tag is kept
        # so the row-tagging code path is unchanged, just no longer green.
        self.huntnext_tree.tag_configure("grab", foreground=self.C_TEXT)
        self.huntnext_tree.bind("<Double-1>", self._huntnext_open)
        self._huntnext_names = {}   # iid -> lock name (for double-click search)

        # Bottom: rarest owned | rarest missing, side by side
        rare_row = tk.Frame(pad, bg=self.C_BG)
        rare_row.pack(fill="x", pady=(12, 0))
        own_card, own = self._card(rare_row, "RAREST YOU OWN")
        own_card.pack(side="left", fill="both", expand=True, padx=(0, 7))
        self.rarest_own_tree = self._mk_rarest_tree(own)
        miss_card, miss = self._card(rare_row, "RAREST YOU'RE MISSING")
        miss_card.pack(side="left", fill="both", expand=True, padx=(7, 0))
        self.rarest_miss_tree = self._mk_rarest_tree(miss)

    def _mk_rarest_tree(self, parent):
        holder = tk.Frame(parent, bg=self.C_PANEL)
        holder.pack(fill="both", expand=True)
        cols = ("lock", "belt", "rarity")
        heads = ("Lock", "Belt", "Rarity")
        tree = ttk.Treeview(holder, columns=cols, show="headings", height=7)
        # Rarity centred (heading included) to match the Hunt next table
        for c, h, w, a in zip(cols, heads, (190, 90, 90),
                              ("w", "w", "center")):
            tree.heading(c, text=h, anchor=a)
            tree.column(c, width=w, anchor=a)
        vs = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.tag_configure("odd", background=self.C_PANEL)
        tree.tag_configure("even", background=self.C_FIELD)
        return tree

    def _collection_stats(self):
        """Compute the dashboard's data from LOCAL tables only (no network):
        per-belt owned/total, owned/wishlist totals, rarest owned/missing.
        Returns a dict."""
        conn = db()
        try:
            total_by_belt = {b: 0 for b in CANONICAL_BELTS}
            for belt, n in conn.execute(
                    "SELECT belt, COUNT(*) FROM locks GROUP BY belt"):
                cb = _canonical_belt(belt or "")
                total_by_belt[cb] = total_by_belt.get(cb, 0) + n
            owned_by_belt = {b: 0 for b in CANONICAL_BELTS}
            for belt, n in conn.execute(
                    "SELECT l.belt, COUNT(*) FROM my_collection m"
                    " JOIN locks l ON l.id=m.lock_id"
                    " WHERE m.status='own' GROUP BY l.belt"):
                cb = _canonical_belt(belt or "")
                owned_by_belt[cb] = owned_by_belt.get(cb, 0) + n
            n_own = conn.execute(
                "SELECT COUNT(*) FROM my_collection WHERE status='own'"
            ).fetchone()[0]
            n_wish = conn.execute(
                "SELECT COUNT(*) FROM my_collection WHERE status='wishlist'"
            ).fetchone()[0]
            n_cat = conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
            rarest_own = list(conn.execute(
                "SELECT l.name, l.belt, l.owner_count, l.belt_full"
                " FROM my_collection m"
                " JOIN locks l ON l.id=m.lock_id"
                " WHERE m.status='own' AND l.owner_count IS NOT NULL"
                " ORDER BY l.owner_count ASC, l.name LIMIT 12"))
            rarest_miss = list(conn.execute(
                "SELECT name, belt, MIN(owner_count), belt_full FROM locks"
                " WHERE owner_count IS NOT NULL AND id NOT IN"
                " (SELECT lock_id FROM my_collection WHERE status='own')"
                " GROUP BY name ORDER BY MIN(owner_count) ASC, name LIMIT 12"))
        finally:
            conn.close()
        return {
            "total_by_belt": total_by_belt, "owned_by_belt": owned_by_belt,
            "n_own": n_own, "n_wish": n_wish, "n_cat": n_cat,
            "rarest_own": rarest_own, "rarest_miss": rarest_miss,
        }

    def _refresh_collection_tab(self):
        """Repopulate the whole dashboard from current local data."""
        st = self._collection_stats()
        # summary line
        cat = st["n_cat"] or 0
        owned_cat = sum(st["owned_by_belt"].values())
        pct = (100.0 * owned_cat / cat) if cat else 0.0
        self.coll_summary_var.set(
            f"Owned: {st['n_own']:,}     ·     Wishlist: {st['n_wish']:,}"
            f"     ·     Catalog: {cat:,} locks"
            f"     ·     Overall: {pct:.0f}% of the catalog owned")
        if not cat:
            self.coll_empty_var.set(
                "The lock catalog is empty. Update the LPU catalog on the "
                "Locks tab, then import your profile, and your belt progress "
                "will appear here.")
        elif not st["n_own"] and not st["n_wish"]:
            self.coll_empty_var.set(
                "No collection imported yet. On the Locks tab, click "
                "“Update profile” to load your Owned and Wishlist "
                "locks from lpubelts.com.")
        else:
            self.coll_empty_var.set("")
        # belt progress bars (rebuild) — TWO columns, filled top-to-bottom
        # down the left column then the right, so the card is half as tall
        # and everything below it sits higher up the page.
        for w in self.coll_belts.winfo_children():
            w.destroy()
        belts = [b for b in CANONICAL_BELTS if b != "Unranked"]
        if any(st["total_by_belt"].get(b) for b in CANONICAL_BELTS
               if b == "Unranked"):
            belts.append("Unranked")   # only show Unranked if it has locks
        shown = [b for b in belts
                 if st["total_by_belt"].get(b, 0) or st["owned_by_belt"].get(b, 0)]
        half = (len(shown) + 1) // 2          # left column gets the extra row
        col_l = tk.Frame(self.coll_belts, bg=self.C_PANEL)
        col_l.pack(side="left", anchor="n")
        col_r = tk.Frame(self.coll_belts, bg=self.C_PANEL)
        col_r.pack(side="left", anchor="n", padx=(14, 0))
        for i, belt in enumerate(shown):
            self._build_belt_row(col_l if i < half else col_r, belt,
                                 st["owned_by_belt"].get(belt, 0),
                                 st["total_by_belt"].get(belt, 0))
        # hunt next
        self._refresh_hunt_next()
        # rarest lists
        self._fill_rarest(self.rarest_own_tree, st["rarest_own"])
        self._fill_rarest(self.rarest_miss_tree, st["rarest_miss"])

    def _build_belt_row(self, parent, belt, owned, total):
        """One belt's progress row: swatch + name + LPU-coloured completion bar."""
        row = tk.Frame(parent, bg=self.C_PANEL)
        row.pack(fill="x", pady=1)
        # belt swatch (true LPU colour; light border so black/white both read)
        sw = tk.Frame(row, bg=_belt_swatch_color(belt),
                      width=16, height=18,
                      highlightthickness=1, highlightbackground="#555a60")
        sw.pack(side="left", padx=(0, 6)); sw.pack_propagate(False)
        tk.Label(row, text=belt, bg=self.C_PANEL, fg=self.C_TEXT,
                 font=("Segoe UI", 10), width=8, anchor="w").pack(side="left")
        # Progress bar on a Canvas. Sized so TWO belt columns still fit at the
        # app's 900px minimum window width: per column ≈ 16 swatch + 6 + 56
        # name + 4 + 190 bar + 8 + ~105 count ≈ 385px, ×2 + 14px gutter ≈ 784px
        # against ~826px available inside the card.
        bw, bh = 190, 16
        cv = tk.Canvas(row, width=bw, height=bh, bg=self.C_FIELD,
                       highlightthickness=1, highlightbackground=self.C_LINE)
        cv.pack(side="left", padx=(4, 8))
        frac = (owned / total) if total else 0.0
        frac = max(0.0, min(1.0, frac))
        if frac > 0:
            fw = max(2, int(bw * frac))
            cv.create_rectangle(0, 0, fw, bh,
                                fill=_belt_bar_color(belt), width=0)
            if belt == "Black":
                # true-black bar on a dark UI needs help: overlay a staggered
                # white-dot pattern across the filled part, so the Black belt
                # keeps its real colour AND stays clearly visible. Dots are
                # clipped to the fill (none drawn on the empty track).
                for yy, x0 in ((4, 4), (11, 8)):
                    for xx in range(x0, fw - 3, 9):
                        cv.create_oval(xx, yy, xx + 2, yy + 2,
                                       fill="#ffffff", width=0)
        pct = (100.0 * frac)
        tk.Label(row, text=f"{owned} / {total}  ({pct:.0f}%)",
                 bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9)).pack(side="left")

    def _fill_rarest(self, tree, rows):
        for r in tree.get_children():
            tree.delete(r)
        for i, (name, belt, cnt, belt_full) in enumerate(rows):
            stars = _rarity_stars(cnt)
            tree.insert("", "end",
                        values=(name or "", _disp_belt(belt, belt_full),
                                stars),
                        tags=("even" if i % 2 else "odd",))

    def _refresh_hunt_next(self):
        """Rank the wishlist by 'gettability': how often each lock has appeared
        in listing_history (availability), then by how common it is (owner
        count). Shows the typical USD price when rates are loaded."""
        tree = self.huntnext_tree
        for r in tree.get_children():
            tree.delete(r)
        self._huntnext_names = {}
        conn = db()
        try:
            wish = list(conn.execute(
                "SELECT l.name, l.belt, MIN(l.owner_count), l.belt_full"
                " FROM my_collection m"
                " JOIN locks l ON l.id=m.lock_id"
                " WHERE m.status='wishlist' GROUP BY l.name"))
            rates = _rates_cache.get("rates")
            items = []
            for name, belt, owner_count, belt_full in wish:
                seen, usd_prices = 0, []
                for pr, cur in conn.execute(
                        "SELECT price, currency FROM listing_history"
                        " WHERE lock_name=?", (name,)):
                    seen += 1
                    if rates:
                        u = _usd_estimate(pr, cur, rates)
                        if u is not None:
                            usd_prices.append(u)
                typ = _median(usd_prices) if usd_prices else None
                items.append((name, belt, owner_count, seen, typ, belt_full))
        finally:
            conn.close()
        # sort: most-seen first (most available), then most common (higher
        # owner_count), then name.
        items.sort(key=lambda t: (-t[3], -(t[2] or 0), (t[0] or "").lower()))
        for i, (name, belt, owner_count, seen, typ, belt_full) in enumerate(items):
            stars = _rarity_stars(owner_count)
            price_s = f"~${typ:,.0f}" if typ is not None else "—"
            # verdict
            common = (owner_count or 0) >= 26   # 1-2 stars = common
            rare = (owner_count is not None and owner_count <= 15)  # 4-5 stars
            if seen >= 3:
                verdict = "Grab it" if common else "Shows up often"
            elif seen >= 1:
                verdict = "Keep hunting"
            else:
                verdict = "Grail — pounce" if rare else "Not seen yet"
            tags = ["even" if i % 2 else "odd"]
            if verdict in ("Grab it", "Shows up often"):
                tags.append("grab")
            iid = tree.insert("", "end",
                              values=(name or "", _disp_belt(belt, belt_full),
                                      stars, seen, price_s, verdict),
                              tags=tuple(tags))
            self._huntnext_names[iid] = name or ""
        # the dashboard's height just changed — re-decide whether it needs to
        # scroll (after layout settles), so a now-fitting page loses its bar.
        # Guarded so the headless tests that drive this with a fake `self`
        # (no Tk event loop) skip it cleanly.
        _after_idle = getattr(self, "after_idle", None)
        if _after_idle is not None:
            _after_idle(self._coll_scroll_sync)

    def _huntnext_open(self, _e=None):
        """Double-click a Hunt-next row -> run a search for that lock."""
        sel = self.huntnext_tree.selection()
        if not sel:
            return
        name = self._huntnext_names.get(sel[0], "")
        if name:
            self._show_tab("Search")
            try:
                self.lock_var.set(name)
                self._on_lock_selected()
            except Exception:
                pass

    def _clear_price_history(self):
        """Wipe the stored price history (listing_history) after a confirm.
        This resets everything built from it — ✓ deal flags, Hunt-next
        'Times seen' and 'Typical price' — and it rebuilds naturally as
        future searches run. Collection, wishlist, current results, and the
        wishlist 'only new' baseline are untouched."""
        if not messagebox.askyesno(
                "Clear price history",
                "Delete ALL stored price history?\n\n"
                "This resets the data behind the ✓ deal flags and Hunt "
                "next's “Times seen” / “Typical price” — "
                "they'll rebuild over time as your future searches run.\n\n"
                "Your collection, wishlist, and current results are NOT "
                "affected."):
            return
        try:
            conn = db()
            n = conn.execute(
                "SELECT COUNT(*) FROM listing_history").fetchone()[0]
            conn.execute("DELETE FROM listing_history")
            conn.commit()
            conn.close()
        except sqlite3.Error as ex:
            messagebox.showerror(
                "Lock Hunter", f"Couldn't clear the price history: {ex}")
            return
        self.status.set(log(
            f"Price history cleared ({n:,} rows) — it rebuilds as you "
            "search."))
        if hasattr(self, "coll_belts"):
            self._refresh_collection_tab()   # Times seen/Typical price reset
        self._refresh_table()                # deal flags disappear

    # ---------- COMPARE TAB ----------
    def _build_compare_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        card, body = self._card(pad, "COMPARE COLLECTIONS")
        card.pack(fill="both", expand=True)

        # Description on the left, "LPU profile search" on the right — the
        # helper button lives up HERE because the entry row below is already
        # full at the 900px minimum window width (measured: 833px of 842px
        # used) and packing it there clipped it, exactly like the hunt
        # buttons once clipped on the Locks tab.
        desc = tk.Frame(body, bg=self.C_PANEL)
        desc.pack(fill="x", pady=(0, 10))
        tk.Label(
            desc,
            text=("Enter someone else's LPU profile link to see which locks "
                  "they own that are on your wishlist."),
            bg=self.C_PANEL, fg=self.C_MUTE, font=("Segoe UI", 10),
            justify="left", wraplength=620).pack(side="left", anchor="w")
        # Where to FIND a profile link to paste: the LPU locks leaderboard
        # lists every collector — open it, click a name, copy the URL.
        self.compare_lpu_btn = FlatButton(
            desc, "LPU profile search",
            command=lambda: open_url(LPU_LEADERBOARD_URL), kind="outline")
        self.compare_lpu_btn.pack(side="right")

        LF = ("Segoe UI", 10)
        ctrl = tk.Frame(body, bg=self.C_PANEL)
        ctrl.pack(fill="x", pady=(0, 10))
        tk.Label(ctrl, text="Their LPU profile URL:", bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="left", padx=(0, 6))
        self.compare_url_var = tk.StringVar()
        ce = ttk.Entry(ctrl, textvariable=self.compare_url_var, width=50)
        ce.pack(side="left", padx=(0, 10))
        ce.bind("<Return>", lambda *_: self._start_compare())
        self.compare_btn = FlatButton(ctrl, "Compare",
                                      command=self._start_compare, kind="primary")
        self.compare_btn.pack(side="left")
        self.compare_export_btn = FlatButton(
            ctrl, "Export", command=self._compare_export_choose, kind="outline")
        self.compare_export_btn.pack(side="left", padx=(10, 0))
        self.compare_count_var = tk.StringVar(value="")
        tk.Label(ctrl, textvariable=self.compare_count_var, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="right", padx=(0, 12))

        self.compare_who_var = tk.StringVar(value="")
        tk.Label(body, textvariable=self.compare_who_var, bg=self.C_PANEL,
                 fg=self.C_TEXT, font=("Segoe UI Semibold", 12),
                 anchor="w").pack(fill="x", pady=(0, 6))

        table = tk.Frame(body, bg=self.C_PANEL)
        table.pack(fill="both", expand=True)
        cols = ("name", "belt", "pad")
        heads = ("Lock", "Belt", "")
        style = ttk.Style(self)
        style.configure("Compare.Treeview", font=("Segoe UI", 11), rowheight=26)
        style.configure("Compare.Treeview.Heading", font=("Segoe UI Semibold", 10))
        self.compare_tree = ttk.Treeview(table, columns=cols, show="headings",
                                         style="Compare.Treeview")
        specs = [("name", 380, "w", False), ("belt", 110, "center", False),
                 ("pad", 20, "w", True)]
        self._compare_sort = ("name", False)   # (column, reverse)
        self._compare_total = 0
        for (c, w, anchor, stretch), h in zip(specs, heads):
            if c in ("name", "belt"):
                self.compare_tree.heading(
                    c, text=h, command=lambda col=c: self._sort_compare(col))
            else:
                self.compare_tree.heading(c, text=h)
            self.compare_tree.column(c, width=w, anchor=anchor, stretch=stretch)
        vs = ttk.Scrollbar(table, orient="vertical", command=self.compare_tree.yview)
        self.compare_tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.compare_tree.pack(side="left", fill="both", expand=True)
        self.compare_tree.tag_configure("odd", background=self.C_PANEL)
        self.compare_tree.tag_configure("even", background=self.C_FIELD)
        self.compare_tree.tag_configure(
            "grp", background=self.C_PANEL2, foreground=self.C_ACCENT,
            font=("Segoe UI Semibold", 10))
        self.compare_tree.bind("<Double-1>", self._compare_open_page)
        self.compare_tree.bind("<Button-3>", self._compare_context_menu)
        self._compare_pages = {}
        self._compare_names = {}
        self._compare_ids = {}
        self._compare_rows = []      # last results, for Export
        self._compare_who = ""

        tk.Label(
            body,
            text=("Double-click a match to open its LPU page.  "
                  "Tip: import your own profile first (Locks tab → Update "
                  "profile) so your wishlist is loaded."),
            bg=self.C_PANEL, fg=self.C_MUTE,
            font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))

    def _start_compare(self):
        # Guard against a second run while one is in flight. Disabling the
        # button isn't enough: the URL entry's <Return> binding still fires,
        # which could launch overlapping workers whose results race and
        # overwrite each other (showing URL A's data while the box says B).
        if getattr(self, "_compare_running", False):
            return
        url = self.compare_url_var.get().strip()
        if not url:
            messagebox.showinfo(
                "Compare",
                "Paste someone's LPU profile link first.\n\n"
                "It looks like:\n"
                "   https://lpubelts.com/#/profile/<their-id>?collection=Own")
            return
        # v7.0.3: ask the PARSER, not a substring. The connect dialog now
        # accepts three shapes; testing for the literal "profile/" here
        # rejected two of them and made the app contradict itself.
        if not extract_profile_uid(url):
            messagebox.showwarning(
                "Compare",
                "That doesn't look like an LPU profile.\n\n"
                "Paste their profile link:\n"
                "   https://lpubelts.com/#/profile/<their-id>?collection=Own\n"
                "…or just their member id.")
            return
        # (v6.2.10/v7.0.1: nothing to enter here — the other member's
        # collection is read from the link itself through LPU's profile
        # service; your side comes from your last import)
        # need a wishlist to compare against
        conn = db()
        n_mine = conn.execute(
            "SELECT COUNT(*) FROM my_collection "
            "WHERE status IN ('wishlist','own')").fetchone()[0]
        conn.close()
        if not n_mine:
            messagebox.showinfo(
                "Compare",
                "Your wishlist and owned list are both empty, so there's "
                "nothing to compare against yet.\n\nImport your own LPU "
                "profile first: go to the Locks tab and click "
                "\u201cUpdate profile\u201d.")
            return
        self._compare_running = True
        self.compare_btn.config(state="disabled")
        self.compare_btn.config(text="Comparing\u2026")
        self.compare_who_var.set("")
        for r in self.compare_tree.get_children():
            self.compare_tree.delete(r)
        self.compare_count_var.set("")
        self.status.set("Reading their LPU profile\u2026 this can take a few seconds.")
        threading.Thread(target=self._compare_worker, args=(url,),
                         daemon=True).start()

    def _compare_worker(self, url):
        try:
            # who is this? (name= in the link) — for a friendly header
            m = re.search(r"[?&]name=([^&]+)", url)
            who = urllib.parse.unquote(m.group(1)) if m else "They"
            # import_lpu_profile returns (own, wish, uid) and does NOT write to
            # my_collection, so this never disturbs the user's own wishlist.
            own, wish, uid = import_lpu_profile(
                url, lambda s: self.q.put(("status", s)), other=True)
            if not own and not wish:
                self.q.put(("compare_error",
                            ("Nothing found in that profile",
                             "Couldn't find any locks in that person's Owned "
                             "or Wishlist collections. Double-check the link "
                             "— it should be their profile.")))
                return
            conn = db()
            my_wish = {r[0] for r in conn.execute(
                "SELECT lock_id FROM my_collection WHERE status='wishlist'")}
            my_own = {r[0] for r in conn.execute(
                "SELECT lock_id FROM my_collection WHERE status='own'")}
            they_have = own & my_wish    # their owned locks on MY wishlist
            you_have = my_own & wish     # MY owned locks on THEIR wishlist
            rows = []
            wanted = they_have | you_have
            if wanted:
                qmarks = ",".join("?" * len(wanted))
                info = {r[0]: (r[1], r[2], r[3], r[4]) for r in conn.execute(
                    f"SELECT id, name, belt, belt_full, page_url FROM locks "
                    f"WHERE id IN ({qmarks})", tuple(wanted))}
                for lid in they_have:
                    r = _compare_display_row(lid, info, "they")
                    if r is not None:
                        rows.append(r)
                for lid in you_have:
                    r = _compare_display_row(lid, info, "you")
                    if r is not None:
                        rows.append(r)
            conn.close()
            rows.sort(key=lambda x: (x[3], (x[0] or "").lower()))
            self.q.put(("compare_results",
                        (who, len(own), len(wish), rows)))
        except Exception as ex:
            self.q.put(("compare_error",
                        ("Compare failed",
                         "Couldn't compare that profile:\n\n" + str(ex))))

    def _populate_compare(self, who, their_total, their_wish_total, rows):
        self._compare_who = who
        self._compare_total = their_total
        self._compare_wish_total = their_wish_total
        self._compare_rows = list(rows)     # keep for Export + re-sort
        self._render_compare()

    def _render_compare(self):
        """Draw the Compare results as TWO groups — locks they own that are on
        your wishlist, then locks you own that are on their wishlist — each
        under a header row, honoring the current header sort within groups."""
        rows = list(getattr(self, "_compare_rows", []))
        scol, srev = getattr(self, "_compare_sort", ("name", False))
        if scol == "belt":
            keyf = lambda r: (_belt_rank(r[1]), r[1] or "",
                              (r[0] or "").lower())
        else:
            keyf = lambda r: (r[0] or "").lower()
        for r in self.compare_tree.get_children():
            self.compare_tree.delete(r)
        self._compare_pages = {}
        self._compare_names = {}
        self._compare_ids = {}
        who = self._compare_who
        they_rows = sorted([r for r in rows if r[3] == "they"],
                           key=keyf, reverse=srev)
        you_rows = sorted([r for r in rows if r[3] == "you"],
                          key=keyf, reverse=srev)
        i = 0
        for header, group in (
                (f"{who} HAS \u2014 on your wishlist ({len(they_rows)})",
                 they_rows),
                (f"YOU HAVE \u2014 on {who}'s wishlist ({len(you_rows)})",
                 you_rows)):
            self.compare_tree.insert("", "end", values=(header, "", ""),
                                     tags=("grp",))
            for name, belt, page, _side in group:
                iid = self.compare_tree.insert(
                    "", "end", values=(f"    {name}", belt, ""),
                    tags=("even" if i % 2 else "odd",))
                self._compare_pages[iid] = page
                self._compare_names[iid] = name
                self._compare_ids[iid] = _lock_id_from_page(page)
                i += 1
        total = getattr(self, "_compare_total", 0)
        n1, n2 = len(they_rows), len(you_rows)
        if n1 or n2:
            self.compare_who_var.set(
                f"Trade check with {who}: they have {n1} lock(s) you want "
                f"\u00b7 you have {n2} they want.")
        else:
            self.compare_who_var.set(
                f"No overlap: none of {who}'s {total} owned locks are on "
                f"your wishlist, and nothing you own is on their wishlist.")
        self.compare_count_var.set(f"{n1} + {n2} match(es)")
        self._update_compare_sort_indicator()

    def _sort_compare(self, col):
        cur_col, rev = getattr(self, "_compare_sort", ("name", False))
        rev = (not rev) if cur_col == col else False
        self._compare_sort = (col, rev)
        self._render_compare()

    def _update_compare_sort_indicator(self):
        col, rev = getattr(self, "_compare_sort", ("name", False))
        arrow = " \u25BC" if rev else " \u25B2"
        if hasattr(self, "compare_tree"):
            self.compare_tree.heading(
                "name", text="Lock" + (arrow if col == "name" else ""))
            self.compare_tree.heading(
                "belt", text="Belt" + (arrow if col == "belt" else ""))

    def _compare_open_page(self, _e):
        sel = self.compare_tree.selection()
        if not sel:
            return
        page = self._compare_pages.get(sel[0])
        if page:
            open_url(page)

    def _compare_export_choose(self):
        """Ask how to export the current Compare results: copy to clipboard,
        save as CSV, or save as Excel."""
        rows = getattr(self, "_compare_rows", [])
        who = getattr(self, "_compare_who", "") or "them"
        if not rows:
            messagebox.showinfo(
                "Export",
                "No comparison results to export yet. Paste a profile link and "
                "click Compare first.")
            return
        win = tk.Toplevel(self)
        win.title("Export comparison")
        win.configure(bg=self.C_PANEL)
        win.geometry("400x290")
        win.transient(self)
        try:
            win.grab_set()   # modal
        except Exception:
            pass
        tk.Label(win, text="Export the matching locks", bg=self.C_PANEL,
                 fg=self.C_ACCENT, font=("Segoe UI Semibold", 13)).pack(
                     anchor="w", padx=20, pady=(18, 2))
        tk.Label(win,
                 text=(f"{len(rows)} matching lock(s) between you and "
                       f"{who} (both directions). Choose a format:"),
                 bg=self.C_PANEL, fg=self.C_TEXT, font=("Segoe UI", 10),
                 justify="left", wraplength=360, anchor="w").pack(
                     anchor="w", padx=20)
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(anchor="w", padx=20, pady=(14, 0), fill="x")

        def pick(fn):
            win.destroy()
            fn()
        FlatButton(btns, "Copy to clipboard", kind="primary",
                   command=lambda: pick(self._compare_copy_clipboard)).pack(
                       anchor="w", pady=3)
        FlatButton(btns, "Save as CSV\u2026", kind="outline",
                   command=lambda: pick(self._compare_export_csv)).pack(
                       anchor="w", pady=3)
        FlatButton(btns, "Save as Excel\u2026", kind="outline",
                   command=lambda: pick(self._export_compare_xlsx)).pack(
                       anchor="w", pady=3)
        FlatButton(btns, "Cancel", kind="subtle",
                   command=win.destroy).pack(anchor="w", pady=3)

    def _compare_table_rows(self):
        """(headers, rows) for text export — lock name, belt, and which side
        of the trade has it (no link, per request)."""
        who = getattr(self, "_compare_who", "") or "They"
        headers = ["Lock name", "Belt", "Who has it"]
        out = []
        for name, belt, page, side in getattr(self, "_compare_rows", []):
            out.append([name or "", belt or "",
                        who if side == "they" else "You"])
        return headers, out

    def _compare_copy_clipboard(self):
        """Copy the current Compare results to the clipboard as tab-separated
        text (pastes cleanly into Excel / Google Sheets / any text box)."""
        headers, data = self._compare_table_rows()
        lines = ["\t".join(headers)]
        for row in data:
            lines.append("\t".join(row))
        text = "\n".join(lines)
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()   # keep it on the clipboard after focus moves on
        except Exception as ex:
            messagebox.showerror("Copy", f"Couldn't copy to clipboard: {ex}")
            return
        self.status.set(f"Copied {len(data)} lock(s) to the clipboard.")
        messagebox.showinfo(
            "Copied",
            f"Copied {len(data)} matching lock(s) to the clipboard.\n\n"
            "Paste into Excel, Google Sheets, or any text box.")

    def _compare_export_csv(self):
        """Export the current Compare results to a CSV file."""
        import csv
        rows = getattr(self, "_compare_rows", [])
        who = getattr(self, "_compare_who", "") or "them"
        if not rows:
            messagebox.showinfo(
                "Export", "No comparison results to export yet.")
            return
        safe_who = re.sub(r"[^A-Za-z0-9_-]+", "_", who).strip("_") or "profile"
        default_name = ("lock_compare_" + safe_who + "_" +
                        datetime.datetime.now().strftime("%Y%m%d_%H%M") + ".csv")
        path = filedialog.asksaveasfilename(
            title="Export Comparison (CSV)",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV file", "*.csv")])
        if not path:
            return   # cancelled
        headers, data = self._compare_table_rows()
        try:
            # utf-8-sig so Excel shows accented lock names correctly
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(headers)
                w.writerows(data)
        except Exception as ex:
            messagebox.showerror("Export", f"Couldn't write the file: {ex}")
            return
        if messagebox.askyesno(
                "Export complete",
                f"Exported {len(data)} matching lock(s) between you and "
                f"{who} to:\n{path}\n\nOpen the file now?"):
            try:
                os.startfile(path)   # Windows: open in Excel
            except Exception:
                open_url("file://" + path.replace("\\", "/"))

    def _export_compare_xlsx(self):
        """Export the current Compare results (both trade directions) to an
        Excel file."""
        rows = getattr(self, "_compare_rows", [])
        who = getattr(self, "_compare_who", "") or "them"
        if not rows:
            messagebox.showinfo(
                "Export",
                "No comparison results to export yet. Paste a profile link and "
                "click Compare first.")
            return
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment
        except Exception:
            messagebox.showerror(
                "Export",
                "The Excel export needs the 'openpyxl' library, which isn't "
                "available in this build. Rebuild with the updated "
                "requirements, or let me know and I can switch export to CSV.")
            return
        safe_who = re.sub(r"[^A-Za-z0-9_-]+", "_", who).strip("_") or "profile"
        default_name = ("lock_compare_" + safe_who + "_" +
                        datetime.datetime.now().strftime("%Y%m%d_%H%M") + ".xlsx")
        path = filedialog.asksaveasfilename(
            title="Export Comparison",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel workbook", "*.xlsx")])
        if not path:
            return   # cancelled
        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Compare"
            headers = ["Lock name", "Belt", "Who has it"]
            ws.append(headers)
            hdr_font = Font(bold=True, color="FFFFFF")
            hdr_fill = PatternFill("solid", fgColor="C58A2E")
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=1, column=c)
                cell.font = hdr_font
                cell.fill = hdr_fill
                cell.alignment = Alignment(vertical="center")
            for name, belt, page, side in rows:
                r = ws.max_row + 1
                ws.cell(row=r, column=1, value=name or "")
                ws.cell(row=r, column=2, value=belt or "")
                ws.cell(row=r, column=3,
                        value=(who if side == "they" else "You"))
            for i, w in enumerate([40, 14, 22], 1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
            ws.freeze_panes = "A2"
            wb.save(path)
        except Exception as ex:
            messagebox.showerror("Export", f"Couldn't write the file: {ex}")
            return
        n = len(rows)
        if messagebox.askyesno(
                "Export complete",
                f"Exported {n} matching lock(s) between you and {who} to:\n"
                f"{path}\n\nOpen the file now?"):
            try:
                os.startfile(path)   # Windows: open in Excel
            except Exception:
                open_url("file://" + path.replace("\\", "/"))

    # ---------- OWNERS TAB ----------












    def _bazaar_data_fresh(self):
        """The Lock Bazaar dataset if it was downloaded in the last 10 minutes,
        else None (module-level cache filled by _bazaar_dataset)."""
        d, at = _bazaar_cache.get("data"), _bazaar_cache.get("at")
        if d is not None and at and (
                (datetime.datetime.now() - at).total_seconds() < 600):
            return d
        return None

    def _kick_bazaar_refresh(self, q, lock_id):
        """Download the Lock Bazaar feed in the background, then re-run the
        owner search once so the ★ for-sale marks appear. No-op if a fetch is
        already in flight; the re-run never re-triggers a fetch."""
        if getattr(self, "_bazaar_fetching", False):
            return
        self._bazaar_fetching = True

        def w():
            try:
                _bazaar_dataset(lambda s: self.q.put(("status", s)))
            except Exception:
                pass
            finally:
                self._bazaar_fetching = False
                self.q.put(("owners_rerun", (q, lock_id)))
        threading.Thread(target=w, daemon=True).start()



    def _start_bazaar_watch(self):
        """Startup chore: quietly fetch the Lock Bazaar feed, diff it against
        the snapshot from the previous run, and pop a note if anything NEW
        matches the wishlist. First ever run just saves a baseline."""
        threading.Thread(target=self._bazaar_watch_worker, daemon=True).start()

    def _bazaar_watch_worker(self):
        try:
            data = _bazaar_dataset(lambda s: None)   # silent fetch
            if not data:
                return   # feed unreachable — keep the old snapshot untouched
            entries = [e for e in data if isinstance(e, dict)]
            cur_keys = {_bazaar_entry_key(e) for e in entries}
            snap_path = os.path.join(APP_DIR, "bazaar_seen.json")
            old_keys = set()
            try:
                with open(snap_path, "r", encoding="utf-8") as f:
                    snap = json.load(f)
                # Versioned format {"v":N,"keys":[...]}. A bare list (older
                # builds) or a mismatched version means the key format has
                # changed, so treat this as a fresh baseline: leave old_keys
                # empty -> no diff, no popup, just re-save in the new format.
                if isinstance(snap, dict) and snap.get("v") == _BZ_SNAP_VER:
                    old_keys = set(snap.get("keys") or [])
            except Exception:
                old_keys = set()
            lines = []
            new_entries = []
            if old_keys:                      # not the first ever run
                new_entries = [e for e in entries
                               if _bazaar_entry_key(e) not in old_keys]
                # If MOST of the feed looks "new", the snapshot key format or
                # the feed shape changed — re-baseline silently instead of
                # spamming a huge false alert.
                if len(new_entries) > max(20, len(entries) // 2):
                    new_entries = []
                if new_entries:
                    conn = db()
                    wish = conn.execute(
                        "SELECT l.id, l.name, l.belt, l.belt_full"
                        " FROM my_collection"
                        " m JOIN locks l ON l.id=m.lock_id"
                        " WHERE m.status='wishlist'").fetchall()
                    conn.close()
                    seen = set()
                    for lid, nm, belt, bf in wish:
                        dbelt = _disp_belt(belt, bf)
                        ents = list(bazaar_entries_for_lock_id(lid,
                                                               new_entries))
                        have = {_bazaar_entry_key(x) for x in ents}
                        for x in bazaar_entries_for_lock(nm, dbelt,
                                                         new_entries):
                            if _bazaar_entry_key(x) not in have:
                                ents.append(x)
                        for e in ents:
                            k = (nm, _bazaar_entry_key(e))
                            if k in seen:
                                continue
                            seen.add(k)
                            seller = _bz_seller(e)
                            price = _bz_price(e)
                            bit = nm
                            if seller:
                                bit += f" \u2014 {seller}"
                            if price:
                                bit += f" ({price})"
                            lines.append(bit)
            # Persist a visible line so it's clear the watch ran and what it
            # saw, even when nothing pops up (it only alerts on WISHLIST
            # matches — by design).
            log(f"Bazaar watch: feed has {len(entries)} listing(s); "
                f"{len(new_entries)} new since last login; "
                f"{len(lines)} on your wishlist"
                + ("" if old_keys else " — first run, baseline saved"))
            _write_json_atomic(snap_path,
                               {"v": _BZ_SNAP_VER, "keys": sorted(cur_keys)})
            if lines:
                self.q.put(("bazaar_news", lines))
        except Exception:
            pass   # a startup nicety must never crash or nag






    def _compare_context_menu(self, evt):
        iid = self.compare_tree.identify_row(evt.y)
        if not iid:
            return
        self.compare_tree.selection_set(iid)
        name = getattr(self, "_compare_names", {}).get(iid)
        if not name:
            return
        menu = tk.Menu(self, tearoff=0, bg=self.C_PANEL2, fg=self.C_TEXT,
                       activebackground=self.C_ACCENT, activeforeground="#20140a",
                       bd=0)
        menu.add_command(label="Open LPU page",
                         command=lambda: self._compare_open_page(None))
        try:
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            menu.grab_release()

    def _build_owners_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        card, body = self._card(pad, "WHO OWNS A LOCK")
        card.pack(fill="both", expand=True)

        LF = ("Segoe UI", 10)
        # The full how-it-works text used to sit here as a multi-paragraph
        # block plus a rarity legend — too much noise on the page. It now lives
        # behind a single (i) on the card's title bar (next to "WHO OWNS A
        # LOCK") that reveals it on hover; the rarity legend was dropped
        # entirely (it is not needed on this tab).
        owners_help = (
            "Search a lock by name (or pick a belt) to see which collectors on "
            "the LPU leaderboard own it. The first search loads every listed "
            "collection, which can take a few minutes; after that, searches are "
            "instant until you refresh.\n\n"
            "“Top wishlist owners” — the 10 collectors who own the "
            "most locks on your wishlist (handy for spotting who to approach "
            "for a trade). It reads the loaded collections, so it shares that "
            "same first-time load.\n\n"
            "“Top Bazaar sellers” — the sellers who currently have "
            "the most of your wishlist locks listed for sale on the LPU Lock "
            "Bazaar. This reads the live Bazaar feed rather than collections, "
            "so it’s instant and needs no load.\n\n"
            "A ★ after a lock or seller means it’s for sale on the LPU "
            "Lock Bazaar.\n\n"
            "Double-click an owner to open their LPU profile. Right-click an "
            "owner to compare trades — locks they own on your wishlist, and "
            "locks YOU own on theirs. Anonymous collectors are shown but "
            "can’t be opened.")
        # the (i) sits on the card's title bar, right next to "WHO OWNS A LOCK"
        _info_parent = getattr(card, "title_bar", None) or body
        self.owners_info_icon = tk.Label(
            _info_parent, text="ⓘ", bg=self.C_PANEL, fg=self.C_ACCENT,
            font=("Segoe UI", 12), cursor="hand2")
        self.owners_info_icon.pack(side="left", padx=(8, 0))
        self.owners_info_tip = Tooltip(self.owners_info_icon, owners_help,
                                       wraplength=470)
        # a slim row keeps the results count on the right, where it's always been
        ctrl = tk.Frame(body, bg=self.C_PANEL)
        ctrl.pack(fill="x", pady=(0, 10))
        tk.Label(ctrl, text="Find lock:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.owners_find_var = tk.StringVar()
        self.owners_find_box = ttk.Combobox(
            ctrl, textvariable=self.owners_find_var, width=30)
        self.owners_find_box.pack(side="left", padx=(0, 10))
        self.owners_find_box.bind("<KeyRelease>", self._filter_owner_locks)
        self.owners_find_box.bind("<Return>",
                                  lambda *_: self._start_owner_search())
        self.owners_find_box.bind("<<ComboboxSelected>>",
                                  self._clear_combo_highlight)
        tk.Label(ctrl, text="Belt:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.owners_belt_var = tk.StringVar(value="All belts")
        self.owners_belt_box = ttk.Combobox(
            ctrl, textvariable=self.owners_belt_var, width=11, state="readonly",
            values=["All belts", "White", "Yellow", "Orange", "Green", "Blue",
                    "Purple", "Brown", "Red", "Black", "Unranked"])
        self.owners_belt_box.pack(side="left", padx=(0, 10))
        self.owners_belt_box.bind(
            "<<ComboboxSelected>>", lambda *_: self._on_owners_belt_changed())
        self.owners_btn = FlatButton(ctrl, "Search owners",
                                     command=self._start_owner_search,
                                     kind="primary")
        self.owners_btn.pack(side="left")
        # the results count shares this controls row (it used to sit on its own
        # row above, which only added a gap) — flush right, clipping gracefully
        # on a narrow window
        self.owners_count_var = tk.StringVar(value="")
        tk.Label(ctrl, textvariable=self.owners_count_var, anchor="e",
                 bg=self.C_PANEL, fg=self.C_MUTE, font=LF).pack(
            side="right", fill="x", expand=True, padx=(12, 0))
        # The other four buttons get their OWN row. On one row with the Find
        # box and the belt filter they needed ~1290px, so at the app's default
        # 1200px window "Export CSV" was never drawn at all and "Top Bazaar
        # sellers" was clipped mid-word — three of five features unreachable
        # with no keyboard alternative.
        ctrl2 = tk.Frame(body, bg=self.C_PANEL)
        ctrl2.pack(fill="x", pady=(0, 10))
        self.owners_refresh_btn = FlatButton(ctrl2, "Refresh all",
                                             command=self._refresh_owners,
                                             kind="outline")
        self.owners_refresh_btn.pack(side="left")
        self.wishtop_btn = FlatButton(
            ctrl2, "Top wishlist owners",
            command=self._start_wishlist_top_owners, kind="outline")
        self.wishtop_btn.pack(side="left", padx=(10, 0))
        self.bztop_btn = FlatButton(
            ctrl2, "Top Bazaar sellers",
            command=self._start_bazaar_top_sellers, kind="outline")
        self.bztop_btn.pack(side="left", padx=(10, 0))
        self.owners_export_btn = FlatButton(
            ctrl2, "Export CSV", command=self._export_owners_csv,
            kind="outline")
        self.owners_export_btn.pack(side="left", padx=(10, 0))

        table = tk.Frame(body, bg=self.C_PANEL)
        table.pack(fill="both", expand=True)
        cols = ("lock", "belt", "rarity", "owner", "owned", "pad")
        heads = ("Lock", "Belt", "Rarity", "Owner", "Their collection", "")
        style = ttk.Style(self)
        style.configure("Owners.Treeview", font=("Segoe UI", 11), rowheight=26)
        style.configure("Owners.Treeview.Heading", font=("Segoe UI Semibold", 10))
        self.owners_tree = ttk.Treeview(table, columns=cols, show="headings",
                                        style="Owners.Treeview")
        specs = [("lock", 250, "w", False), ("belt", 78, "w", False),
                 ("rarity", 90, "w", False), ("owner", 200, "w", False),
                 ("owned", 120, "center", False), ("pad", 20, "w", True)]
        for (c, w, anchor, stretch), h in zip(specs, heads):
            self.owners_tree.heading(c, text=h)
            self.owners_tree.column(c, width=w, anchor=anchor, stretch=stretch)
        vs = ttk.Scrollbar(table, orient="vertical", command=self.owners_tree.yview)
        self.owners_tree.configure(yscrollcommand=vs.set)
        self.owners_tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.owners_tree.tag_configure("odd", background=self.C_PANEL)
        self.owners_tree.tag_configure("even", background=self.C_FIELD)
        self.owners_tree.tag_configure("ownergrp", background=self.C_SEL,
                                       foreground=self.C_ACCENT)
        self.owners_tree.bind("<Double-1>", self._owners_open_profile)
        self.owners_tree.bind("<Button-3>", self._owners_context_menu)
        self._owners_profiles = {}

        self._owners_cache = []        # cached list of owner dicts (all listed collectors)
        self._owners_loaded_at = None
        self._pending_owner_lock_id = None
        self._owners_load_mode = "search"   # or "wishtop"
        self._owners_export = None          # (headers, rows) for CSV export
        # v7.0.2 (C16): this page is HIDDEN (the tab was retired in v6.2.8 and
        # its loader raises "retired" since v7.0.1), so building it no longer
        # reads owners_cache.json off the disk or runs the catalog query that
        # filled its autocomplete — that work happened at every launch for a
        # screen nobody can open. Both are done on demand instead, in
        # _run_or_load_owners / _reload_owner_lock_names, so the code still
        # works unchanged if the tab is ever brought back.
        self._owners_warm = False      # has the on-disk cache been read yet?

    def _owners_warm_start(self):
        """Read owners_cache.json (saved after each full load) and fill the
        autocomplete — once, and only when the hidden Owners page is actually
        driven. Was done at startup until v7.0.2."""
        if getattr(self, "_owners_warm", False):
            return
        self._owners_warm = True
        cached, cached_at = load_owners_cache()
        if cached:
            self._owners_cache = cached
            self._owners_loaded_at = cached_at
            age_h = max(0, int((datetime.datetime.now()
                                - cached_at).total_seconds() // 3600))
            self.owners_count_var.set(
                f"{len(cached)} collections ready (cached {age_h}h ago "
                f"\u2014 \u201cRefresh all\u201d for latest)")
        self._reload_owner_lock_names()   # fill the autocomplete suggestions

    def _start_owner_search(self):
        # a manual search (box / Enter / button) is name+belt based, no lock id
        self._run_or_load_owners(self.owners_find_var.get().strip(),
                                 lock_id=None)

    def _run_or_load_owners(self, q, lock_id=None):
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        belt = (self.owners_belt_var.get()
                if hasattr(self, "owners_belt_var") else "All belts")
        if not lock_id and not q and belt in ("", "All belts"):
            messagebox.showinfo(
                "Owners",
                "Type part of a lock name, or pick a belt, to search for.")
            return
        conn = db()
        n = conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
        conn.close()
        if not n:
            messagebox.showinfo(
                "Owners",
                "The lock catalog is empty, so lock names can't be resolved.\n\n"
                "Update the LPU catalog first (Locks tab \u2192 Update LPU "
                "catalog).")
            return
        self._pending_owner_lock_id = lock_id
        # Owners came only from the PUBLIC leaderboard (collectors listed there,
        # with anyone set to Anonymous shown as "Anonymous"); people who kept
        # their profile off the leaderboard were never looked up \u2014 that
        # opt-out is respected. (v7.0.1: the loader itself is retired.)
        if self._owners_cache:
            self._run_owner_search(q, lock_id=lock_id)
            return
        # Guard against a duplicate load: the buttons get disabled below, but
        # the Find box's <Return> binding still fires, which could start a
        # SECOND load in parallel.
        if getattr(self, "_owners_loading", False):
            return
        # need to load all listed collections first
        self._owners_loading = True
        self._owners_load_mode = "search"
        self.owners_btn.config(state="disabled")
        self.owners_btn.config(text="Loading\u2026")
        self.owners_refresh_btn.config(state="disabled")
        self.wishtop_btn.config(state="disabled")
        self.status.set("Loading every listed LPU collection\u2026 this can "
                        "take a few minutes the first time.")
        threading.Thread(target=self._owners_load_worker, args=(q,),
                         daemon=True).start()

    def _owners_load_worker(self, q):
        try:
            owners = load_top_owners(None, lambda s: self.q.put(("status", s)))
            # warm the Lock Bazaar feed too so ★ for-sale marks are ready
            try:
                _bazaar_dataset(lambda s: self.q.put(("status", s)))
            except Exception:
                pass
            self.q.put(("owners_loaded", (owners, q)))
        except Exception as ex:
            self.q.put(("owners_error",
                        ("Couldn't load collections",
                         "Couldn't load the collections:\n\n" + str(ex))))

    def _run_owner_search(self, q, lock_id=None, bazaar_retry=True):
        self._owners_last_query = q
        self._owners_last_lock_id = lock_id
        conn = db()
        rows = conn.execute(
            "SELECT id, name, belt, belt_full, owner_count"
            " FROM locks").fetchall()
        conn.close()
        if lock_id:
            # exact-id search (from a right-clicked row): match ONLY this lock,
            # so same-named entries at other belts don't all pull in and list
            # an owner once per variant.
            by_id = {r[0]: (r[1], _disp_belt(r[2], r[3]), r[4])
                     for r in rows}
            nm, db_belt, cnt0 = by_id.get(lock_id, (q or lock_id, "", None))
            matches = {lock_id: (nm, db_belt, cnt0)}
        else:
            belt = (self.owners_belt_var.get()
                    if hasattr(self, "owners_belt_var") else "All belts")
            ff = _fold(q) if q else ""
            matches = {}
            for lid, lname, lbelt, lbf, lcnt in rows:
                if ff and ff not in _fold(lname or ""):
                    continue
                # canonical "Black" in the filter matches Black 1..5 (all
                # stored canonically as "Black").
                if belt and belt != "All belts" and (lbelt or "") != belt:
                    continue
                matches[lid] = (lname, _disp_belt(lbelt, lbf), lcnt)
        for r in self.owners_tree.get_children():
            self.owners_tree.delete(r)
        self._owners_profiles = {}
        if not matches:
            self.owners_count_var.set("No locks match that name/belt")
            self._owners_export = None
            return
        # ---- Lock Bazaar overlay: locks currently FOR SALE get a ★ and their
        # seller is listed as an owner. Uses the (10-min cached) bazaar feed;
        # if it isn't cached yet, render now and refresh once it arrives.
        bz_data = self._bazaar_data_fresh()
        if bz_data is None and bazaar_retry:
            self._kick_bazaar_refresh(q, lock_id)
        bz_by_key = {}          # (lname, dbelt) -> {folded seller: entry}
        if bz_data:
            for lid, (lname, dbelt, _cnt) in matches.items():
                # exact LPU-id match first (production rows embed the lock
                # id), name-token match as a defensive union
                ents = list(bazaar_entries_for_lock_id(lid, bz_data))
                have = {_bazaar_entry_key(e) for e in ents}
                for e in bazaar_entries_for_lock(lname, dbelt, bz_data):
                    if _bazaar_entry_key(e) not in have:
                        ents.append(e)
                if ents:
                    sellers = bz_by_key.setdefault((lname, dbelt), {})
                    for e in ents:
                        sx = _bz_seller(e)
                        if sx:
                            sellers.setdefault(_fold(sx), e)
        bz_by_key = {k: v for k, v in bz_by_key.items() if v}
        # non-anonymous cached owners by folded display name, to link a bazaar
        # seller back to their LPU profile / collection size when possible.
        by_name = {}
        for o in self._owners_cache:
            eff = self._owner_effective_name(o)
            if not o["anon"] and not _is_no_display_name(eff):
                by_name.setdefault(_fold(eff), o)
        # collect (lock name, belt, owner, star), deduped so one owner never
        # repeats for the same displayed lock name, hiding owners with no real
        # display name. Anonymous owners are never ★-matched by their hidden
        # name (that would de-anonymize them).
        seen = set()
        results = []
        for o in self._owners_cache:
            if not self._owner_listable(o):
                continue
            owned = o["owned"]
            for lid, (lname, dbelt, lcnt) in matches.items():
                if lid in owned:
                    key = (lname, o["uid"])
                    if key in seen:
                        continue
                    seen.add(key)
                    star = (not o["anon"] and
                            _fold(o["name"]) in bz_by_key.get((lname, dbelt), {}))
                    results.append((lname, dbelt, lcnt, o, star))
        # sellers on the Bazaar who aren't already listed above for that lock
        cnt_by_key = {(ln, db_): c for (ln, db_, c) in matches.values()}
        for (lname, dbelt), sellers in bz_by_key.items():
            listed = {_fold(o["name"]) for ln, _b, _c, o, _s in results
                      if ln == lname and not o["anon"]}
            for sf, e in sellers.items():
                if sf in listed:
                    continue
                cached = by_name.get(sf)
                seller_name = cached["name"] if cached else _bz_seller(e)
                # profile link: a cached collections match gives uid (plus
                # their collection size); otherwise the feed's own sellerId
                # IS their LPU profile id, so the link still works.
                uid = (cached["uid"] if cached
                       else str(e.get("sellerId") or "").strip())
                key = (lname, uid or ("bz:" + sf))
                if key in seen:
                    continue
                seen.add(key)
                results.append((lname, dbelt, cnt_by_key.get((lname, dbelt)),
                                {"uid": uid, "name": seller_name, "anon": False,
                                 "own_count": (cached["own_count"] if cached else None),
                                 "bz_price": _bz_price(e)},
                                True))
        results.sort(key=lambda x: (x[0].lower(), (x[3]["name"] or "").lower()))
        capped = results[:3000]     # guard against huge belt-only result sets
        for i, (lname, dbelt, lcnt, o, star) in enumerate(capped):
            owner_disp = self._owner_display_name(o)
            lock_disp = lname + (" \u2605" if star else "")
            rar = _rarity_stars(lcnt)
            if o.get("own_count") is not None:
                coll = f'{o["own_count"]} locks'
            else:
                coll = o.get("bz_price") or "for sale"
            iid = self.owners_tree.insert(
                "", "end",
                values=(lock_disp, dbelt or "\u2014", rar, owner_disp,
                        coll, ""),
                tags=("even" if i % 2 else "odd",))
            if not o["anon"] and o["uid"]:
                # v7.0.3: percent-encode - a display name is member-controlled
                # text going into a URL's query string. Unencoded, an "&" cuts
                # the name short everywhere it is read back, and the tail lands
                # as extra parameters.
                safe = urllib.parse.quote(
                    (self._owner_effective_name(o) or "").replace(" ", "_"), safe="")
                self._owners_profiles[iid] = (
                    f'https://lpubelts.com/#/profile/{o["uid"]}'
                    f'?name={safe}&collection=Own')
        n_owners = len({(o["uid"] or ("bz:" + _fold(o["name"] or "")))
                        for _, _, _c, o, _s in results})
        n_stars = sum(1 for *_x, s in results if s)
        star_txt = f", {n_stars} \u2605 on the Bazaar" if n_stars else ""
        more = " (showing first 3000)" if len(results) > 3000 else ""
        # When searching a single lock, LPU's own aggregate count is usually
        # HIGHER than the number of owners we can list, because many owners
        # keep their profile off the public leaderboard (or their collection
        # can't be read). Show that total so the gap is explained, not
        # mysterious.
        total_txt = ""
        if len(matches) == 1:
            lcnt = next(iter(matches.values()))[2]
            if lcnt is not None and lcnt > n_owners:
                total_txt = (f" \u00b7 LPU counts {lcnt} total (others aren't "
                             f"on the public leaderboard)")
        self.owners_count_var.set(
            f"{n_owners} listed owner(s) across {len(matches)} matching "
            f"lock(s){star_txt}{more}{total_txt}")
        # keep a clean tabular copy for CSV export (one row per lock+owner)
        exp_rows = []
        for (lname, dbelt, lcnt, o, star) in capped:
            if o.get("own_count") is not None:
                coll = o["own_count"]
            else:
                coll = o.get("bz_price") or "For sale on Bazaar"
            exp_rows.append([lname + (" \u2605" if star else ""), dbelt or "",
                             _rarity_stars(lcnt),
                             self._owner_display_name(o),
                             coll])
        self._owners_export = {
            "label": "owner_search",
            "headers": ["Lock", "Belt", "Rarity", "Owner", "Owns (total)"],
            "rows": exp_rows,
        }

    def _refresh_owners(self):
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        q = self.owners_find_var.get().strip() or None
        self._pending_owner_lock_id = None
        self._owners_load_mode = "search"
        self.owners_btn.config(state="disabled")
        self.owners_btn.config(text="Loading\u2026")
        self.owners_refresh_btn.config(state="disabled")
        self.wishtop_btn.config(state="disabled")
        self.status.set("Refreshing every listed LPU collection\u2026")
        threading.Thread(target=self._owners_load_worker, args=(q,),
                         daemon=True).start()

    def _start_wishlist_top_owners(self):
        """Find the 10 collectors who own the most of MY wishlist. Runs
        straight away: collections are disk-cached, so there is no
        minutes-long wait to warn about anymore."""
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        conn = db()
        wish = conn.execute(
            "SELECT COUNT(*) FROM my_collection WHERE status='wishlist'"
        ).fetchone()[0]
        ncat = conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
        conn.close()
        if not wish:
            messagebox.showinfo(
                "Top wishlist owners",
                "Your wishlist is empty, so there's nothing to match.\n\n"
                "Import your LPU profile first (so your wishlist loads), then "
                "try again.")
            return
        if not ncat:
            messagebox.showinfo(
                "Top wishlist owners",
                "The lock catalog is empty, so lock names can't be resolved.\n\n"
                "Update the LPU catalog first (Locks tab \u2192 Update LPU "
                "catalog).")
            return
        if self._owners_cache:
            self._show_wishlist_top_owners()
            return
        # Guard against a duplicate multi-minute leaderboard load already in
        # flight (e.g. started from the Find box) \u2014 same guard as
        # _run_or_load_owners. Without it, two loads could run in parallel.
        if getattr(self, "_owners_loading", False):
            return
        # load every listed collection first, then show the top owners
        self._owners_loading = True
        self._owners_load_mode = "wishtop"
        self.owners_btn.config(state="disabled")
        self.owners_refresh_btn.config(state="disabled")
        self.wishtop_btn.config(state="disabled", text="Loading\u2026")
        self.status.set("Loading every listed LPU collection\u2026 this can "
                        "take a few minutes the first time.")
        threading.Thread(target=self._owners_load_worker, args=(None,),
                         daemon=True).start()

    def _show_wishlist_top_owners(self):
        """Score every cached collector by how many of my wishlist locks they
        own, then list the top 10 grouped by owner with their matching locks."""
        conn = db()
        wish_ids = {r[0] for r in conn.execute(
            "SELECT lock_id FROM my_collection WHERE status='wishlist'")}
        info = {r[0]: (r[1], r[2], r[3], r[4]) for r in conn.execute(
            "SELECT id, name, belt, belt_full, owner_count FROM locks")}
        conn.close()
        for r in self.owners_tree.get_children():
            self.owners_tree.delete(r)
        self._owners_profiles = {}
        if not wish_ids:
            self.owners_count_var.set("Your wishlist is empty")
            self._owners_export = None
            return
        # score each collector by wishlist overlap (skip no-display-name unless
        # anonymous), keep those with at least one match
        scored = []
        for o in self._owners_cache:
            if not self._owner_listable(o):
                continue
            have = wish_ids & o["owned"]
            if have:
                scored.append((len(have), o, have))
        scored.sort(key=lambda x: (-x[0], (x[1]["name"] or "").lower()))
        top = scored[:10]
        if not top:
            self.owners_count_var.set(
                "No listed collector owns any of your wishlist")
            self.status.set("No listed collector owns any of your wishlist "
                            "locks.")
            self._owners_export = None
            return
        row_i = 0
        export_rows = []
        for rank, (cnt, o, have) in enumerate(top, 1):
            owner_disp = self._owner_display_name(o)
            head = self.owners_tree.insert(
                "", "end",
                values=(f"#{rank}   {owner_disp}", "", "", "",
                        f"{cnt} of your wishlist", ""),
                tags=("ownergrp",))
            if not o["anon"] and o["uid"]:
                # v7.0.3: percent-encode - a display name is member-controlled
                # text going into a URL's query string. Unencoded, an "&" cuts
                # the name short everywhere it is read back, and the tail lands
                # as extra parameters.
                safe = urllib.parse.quote(
                    (self._owner_effective_name(o) or "").replace(" ", "_"), safe="")
                self._owners_profiles[head] = (
                    f'https://lpubelts.com/#/profile/{o["uid"]}'
                    f'?name={safe}&collection=Own')
            # CSV: an owner header row (rank + owner), then one row per lock
            # below it with rank/owner blank — mirrors the grouped on-screen view
            export_rows.append([rank, owner_disp, "", "", ""])
            # their matching wishlist locks, deduped by display name + belt
            names = set()
            for lid in have:
                nm, belt, bf, lcnt = info.get(lid, (lid, "", "", None))
                names.add((nm or lid, _disp_belt(belt, bf), lcnt))
            for nm, dbelt, lcnt in sorted(names, key=lambda x: x[0].lower()):
                rar = _rarity_stars(lcnt)
                self.owners_tree.insert(
                    "", "end",
                    values=(f"        \u2022 {nm}", dbelt or "\u2014", rar,
                            "", "", ""),
                    tags=("even" if row_i % 2 else "odd",))
                row_i += 1
                export_rows.append(["", "", nm, dbelt or "", rar])
        self.owners_count_var.set(
            f"Top {len(top)} collector(s) by wishlist overlap")
        # grouped tabular copy for CSV export: owner header row, then its locks
        self._owners_export = {
            "label": "wishlist_top_owners",
            "headers": ["Rank", "Owner", "Lock", "Belt", "Rarity"],
            "rows": export_rows,
        }
        self.status.set(
            f"Top {len(top)} owners for your wishlist ({len(wish_ids)} "
            "wishlist locks). Double-click an owner to open their profile.")

    def _export_owners_csv(self):
        """Export the current Owners results (either an owner search or the
        \u201cTop wishlist owners\u201d list) to a CSV file."""
        import csv
        exp = getattr(self, "_owners_export", None)
        if not exp or not exp.get("rows"):
            messagebox.showinfo(
                "Export CSV",
                "There are no owner results to export yet.\n\n"
                "Run a search, or use \u201cTop wishlist owners\u201d, first.")
            return
        default_name = (exp.get("label", "owners") + "_"
                        + datetime.datetime.now().strftime("%Y%m%d_%H%M")
                        + ".csv")
        path = filedialog.asksaveasfilename(
            title="Export owners (CSV)",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV file", "*.csv")])
        if not path:
            return   # cancelled
        try:
            # utf-8-sig so Excel shows accented lock/owner names correctly
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(exp["headers"])
                w.writerows(exp["rows"])
        except Exception as ex:
            messagebox.showerror("Export CSV",
                                 f"Couldn't write the file:\n{ex}")
            return
        self.status.set(f"Exported {len(exp['rows'])} row(s) to {path}.")
        if messagebox.askyesno(
                "Export complete",
                f"Exported {len(exp['rows'])} row(s) to:\n{path}\n\n"
                "Open the file now?"):
            try:
                os.startfile(path)   # Windows: open in Excel
            except Exception:
                open_url("file://" + path.replace("\\", "/"))

    def _owners_open_profile(self, _e):
        sel = self.owners_tree.selection()
        if not sel:
            return
        url = self._owners_profiles.get(sel[0])
        if url:
            open_url(url)


    @staticmethod
    def _owner_name_from_url(url):
        """Collector display name embedded in a profile link's name= param."""
        m = re.search(r"[?&]name=([^&]+)", url or "")
        if not m:
            return "this collector"
        return urllib.parse.unquote(m.group(1)).replace("_", " ")

    def _owners_context_menu(self, event):
        """Right-click on an Owners row: compare trades with that collector,
        or open their LPU profile. Rows without a public profile (anonymous
        collectors, the indented lock lines, Bazaar sellers without an LPU
        match) get an explanatory disabled entry instead."""
        iid = self.owners_tree.identify_row(event.y)
        if not iid:
            return
        self.owners_tree.selection_set(iid)
        self.owners_tree.focus(iid)
        url = self._owners_profiles.get(iid)
        menu = tk.Menu(self, tearoff=0)
        if url:
            who = self._owner_name_from_url(url)
            menu.add_command(
                label=f"Compare trades with {who}",
                command=lambda i=iid: self._owners_compare_row(i))
            menu.add_separator()
            menu.add_command(
                label=f"Open {who}'s LPU profile",
                command=lambda u=url: open_url(u))
        else:
            menu.add_command(label="No public LPU profile for this row",
                             state="disabled")
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _owners_compare_row(self, iid):
        """Run the Compare tab against this collector's profile — the results
        show BOTH trade directions: locks they own that are on your wishlist,
        and locks YOU own that are on THEIR wishlist."""
        url = self._owners_profiles.get(iid)
        if not url:
            self.status.set("That row has no public LPU profile to compare.")
            return
        self.compare_url_var.set(url)
        self._show_tab("Compare")
        self._start_compare()
    def _reload_owner_lock_names(self):
        """Refill the Owners 'Find lock' autocomplete list from the catalog,
        honoring the Owners belt filter."""
        if not hasattr(self, "owners_find_box"):
            return
        belt = (self.owners_belt_var.get()
                if hasattr(self, "owners_belt_var") else "All belts")
        self.owners_find_box["values"] = self._all_lock_names(belt=belt)

    def _filter_owner_locks(self, evt=None):
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        """Autocomplete for the Owners 'Find lock' box — mirrors the Search
        tab: narrows the dropdown as you type and inline-completes to the first
        match (accent-blind)."""
        keysym = getattr(evt, "keysym", "") if evt is not None else ""
        if keysym in ("Up", "Down", "Return", "Escape", "Left", "Right",
                      "Tab", "Home", "End"):
            return
        typed = self.owners_find_var.get()
        belt = (self.owners_belt_var.get()
                if hasattr(self, "owners_belt_var") else "All belts")
        matches = self._all_lock_names(typed.strip(), belt=belt)
        self.owners_find_box["values"] = matches
        if keysym in ("BackSpace", "Delete") or not typed:
            return
        typed_f = _fold(typed)
        first = next((m for m in matches if _fold(m).startswith(typed_f)), None)
        if first and _fold(first) != typed_f:
            try:
                self.owners_find_var.set(first)
                self.owners_find_box.icursor(len(typed))
                self.owners_find_box.selection_range(len(typed), "end")
            except Exception:
                pass

    def _on_owners_belt_changed(self):
        """Belt dropdown changed on the Owners tab: refresh the autocomplete
        suggestions for that belt, then re-run the search if collections are
        already loaded."""
        self._reload_owner_lock_names()
        if self._owners_cache:
            self._run_owner_search(self.owners_find_var.get().strip())

    def _start_bazaar_top_sellers(self):
        """Button entry point: warn about the brief freeze the FIRST time only,
        then build the list. Once the user has seen the warning and chosen to
        proceed, it's remembered (cfg flag) and never shown again — Ferf: "no
        need to keep prompting after that".
        (The automatic re-render after a feed download calls
        _show_bazaar_top_sellers directly, so it doesn't re-prompt either.)"""
        if not self.cfg.get("bazaar_top_warned"):
            if not messagebox.askokcancel(
                    "Top Bazaar sellers",
                    "Building the Top Bazaar sellers list can take up to about "
                    "15 seconds, and the window may look frozen while it works."
                    "\n\nThis is normal — please DON'T close it. Just wait for "
                    "it to finish.\n\n(You'll only see this warning once.)\n\n"
                    "Start now?"):
                return
            # only remember it once they actually proceed, so a first-time
            # Cancel still gets the heads-up on the next click
            self.cfg["bazaar_top_warned"] = True
            save_cfg(self.cfg)
        self._show_bazaar_top_sellers()

    def _show_bazaar_top_sellers(self, bazaar_retry=True):
        """Rank the Lock Bazaar SELLERS by how many locks from YOUR wishlist
        they currently have listed for sale — like "Top wishlist owners", but
        over ACTIVE Bazaar listings instead of collections. Needs no
        collections download, so it's instant once the feed is cached."""
        conn = db()
        wish = conn.execute(
            "SELECT l.id, l.name, l.belt, l.belt_full, l.owner_count"
            " FROM my_collection m"
            " JOIN locks l ON l.id=m.lock_id WHERE m.status='wishlist'"
        ).fetchall()
        conn.close()
        for r in self.owners_tree.get_children():
            self.owners_tree.delete(r)
        self._owners_profiles = {}
        if not wish:
            self.owners_count_var.set("Your wishlist is empty")
            self._owners_export = None
            return
        data = self._bazaar_data_fresh()
        if data is None:
            self.owners_count_var.set("Downloading the Bazaar feed\u2026")
            if bazaar_retry:
                self._kick_bazaar_top_refresh()
            return
        # group matching ACTIVE listings by seller
        sellers = {}
        pair_seen = set()
        for lid, nm, belt, bf, lcnt in wish:
            dbelt = _disp_belt(belt, bf)
            # exact LPU-id match first, name tokens as a defensive union
            ents = list(bazaar_entries_for_lock_id(lid, data))
            have = {_bazaar_entry_key(e) for e in ents}
            for e in bazaar_entries_for_lock(nm, dbelt, data):
                if _bazaar_entry_key(e) not in have:
                    ents.append(e)
            for e in ents:
                sx = _bz_seller(e)
                if not sx:
                    continue
                pk = (_fold(sx), nm)
                if pk in pair_seen:
                    continue
                pair_seen.add(pk)
                d = sellers.setdefault(_fold(sx), {"name": sx, "sid": "",
                                                   "items": []})
                if not d["sid"] and e.get("sellerId"):
                    d["sid"] = str(e.get("sellerId")).strip()
                d["items"].append((nm, dbelt, lcnt, _bz_price(e)))
        if not sellers:
            self.owners_count_var.set(
                "No active Bazaar listing matches your wishlist")
            self.status.set("No active Lock Bazaar listing matches your "
                            "wishlist right now.")
            self._owners_export = None
            return
        ranked = sorted(sellers.values(),
                        key=lambda d: (-len(d["items"]),
                                       d["name"].lower()))[:10]
        # profile links: cached collections match first (has uid), else the
        # feed's own sellerId IS their LPU profile id.
        by_name = {}
        for o in getattr(self, "_owners_cache", []):
            eff = self._owner_effective_name(o)
            if not o["anon"] and not _is_no_display_name(eff):
                by_name.setdefault(_fold(eff), o)
        export_rows = []
        row_i = 0
        for rank, d in enumerate(ranked, 1):
            cnt = len(d["items"])
            head = self.owners_tree.insert(
                "", "end",
                values=(f"#{rank}   {d['name']} \u2605", "", "", "",
                        f"{cnt} of your wishlist for sale", ""),
                tags=("ownergrp",))
            cached = by_name.get(_fold(d["name"]))
            uid = (cached["uid"] if cached else d["sid"])
            if uid:
                # v7.0.3: percent-encode (see the Owners rows above)
                safe = urllib.parse.quote(str(d["name"]).replace(" ", "_"), safe="")
                self._owners_profiles[head] = (
                    f"https://lpubelts.com/#/profile/{uid}"
                    f"?name={safe}&collection=Own")
            export_rows.append([rank, d["name"], "", "", "", ""])
            for nm, dbelt, lcnt, price in sorted(d["items"],
                                                 key=lambda x: x[0].lower()):
                rar = _rarity_stars(lcnt)
                self.owners_tree.insert(
                    "", "end",
                    values=(f"        \u2022 {nm}", dbelt or "\u2014", rar,
                            "", price or "for sale", ""),
                    tags=("even" if row_i % 2 else "odd",))
                row_i += 1
                export_rows.append(["", "", nm, dbelt or "", rar,
                                    price or ""])
        self.owners_count_var.set(
            f"Top {len(ranked)} Bazaar seller(s) with your wishlist for sale")
        self.status.set(
            f"Top {len(ranked)} Lock Bazaar sellers for your wishlist "
            f"({len(wish)} wishlist locks). Double-click a seller to open "
            "their LPU profile.")
        self._owners_export = {
            "label": "bazaar_top_sellers",
            "headers": ["Rank", "Seller", "Lock", "Belt", "Rarity",
                        "Price"],
            "rows": export_rows,
        }

    def _owner_display_name(self, o):
        """Label for a collector in the Owners tab. Anonymous collectors are
        ALWAYS shown as 'Anonymous' \u2014 this tool never reveals a hidden name."""
        if o.get("anon"):
            return "Anonymous"
        return o.get("name") or "(unknown)"

    def _owner_listable(self, o):
        """Whether a non-anonymous collector has any real name to show. (Anon
        collectors are handled by their own display path and are always
        listable.)"""
        if o.get("anon"):
            return True
        return not _is_no_display_name(self._owner_effective_name(o))

    def _owner_effective_name(self, o):
        """The collector's public display name \u2014 '' for anonymous or unknown."""
        if o.get("anon"):
            return ""
        name = (o.get("name") or "").strip()
        return "" if _is_no_display_name(name) else name

    def _kick_bazaar_top_refresh(self):
        """Fetch the Bazaar feed in the background, then re-run the
        Top-Bazaar-sellers view once. Never loops."""
        if getattr(self, "_bazaar_fetching", False):
            return
        self._bazaar_fetching = True

        def w():
            try:
                _bazaar_dataset(lambda s: self.q.put(("status", s)))
            except Exception:
                pass
            finally:
                self._bazaar_fetching = False
                self.q.put(("bazaar_top_rerun", None))
        threading.Thread(target=w, daemon=True).start()

    # ---------- SEARCH TAB ----------
    def _build_search_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        # Hidden state — the API key and profile URL are collected at startup
        # (and via the Locks tab), so they no longer clutter this screen.
        self.key_var = tk.StringVar(value=self.cfg.get("api_key", ""))
        self.profile_var = tk.StringVar(value=self.cfg.get("profile_url", ""))

        # compact toolbar: catalog + database maintenance, plus a small link to
        # change the saved API key if needed.
        toolbar = tk.Frame(pad, bg=self.C_BG)
        toolbar.pack(fill="x", pady=(0, 10))
        self.sync_btn = FlatButton(toolbar, "Update LPU catalog",
                                   command=self._start_sync, kind="ghost")
        self.sync_btn.pack(side="left")
        FlatButton(toolbar, "Clear all", command=self._clear_all,
                   kind="subtle").pack(side="left", padx=(8, 0))
        settings_link = tk.Label(toolbar, text="Settings\u2026", bg=self.C_BG,
                                 fg=self.C_MUTE,
                                 font=("Segoe UI", 9, "underline"),
                                 cursor="hand2")
        settings_link.pack(side="right")
        settings_link.bind("<Button-1>", lambda _e: self._settings_dialog())

        # search card
        search_card, search = self._card(pad, "SEARCH A LOCK")
        search_card.pack(fill="x")
        self._field_label(search, "Belt").grid(row=0, column=0, sticky="w")
        self._field_label(search, "Lock").grid(row=0, column=1, sticky="w", padx=(8, 0))
        self._field_label(search, "Sales").grid(row=0, column=2, sticky="w", padx=(8, 0))

        self.belt_filter_var = tk.StringVar(value="All belts")
        self.belt_box = ttk.Combobox(search, textvariable=self.belt_filter_var, width=13,
                                     state="readonly", values=["All belts"])
        self.belt_box.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.belt_box.bind("<<ComboboxSelected>>",
                           lambda e: (self._clear_combo_highlight(e),
                                      self._on_belt_filter_changed()))

        self.lock_var = tk.StringVar()
        self.lock_box = ttk.Combobox(search, textvariable=self.lock_var, width=40)
        self.lock_box.grid(row=1, column=1, sticky="we", pady=(2, 0), padx=(8, 0))
        self.lock_box.bind("<KeyRelease>", self._filter_locks)
        self.lock_box.bind("<<ComboboxSelected>>", lambda *_: self._on_lock_selected())
        # Pressing Enter (or leaving the box) commits the typed/auto-filled name
        # so the preview picture and Lock Bazaar check update immediately.
        self.lock_box.bind("<Return>", self._commit_lock_selection)
        self.lock_box.bind("<FocusOut>", lambda *_: self._on_lock_selected())

        # The item-condition (New / Used / Both) selector was removed in
        # 4.5.4: every search now covers BOTH new and used. The free probes
        # could never honor it anyway (they can't know an item's condition up
        # front), so the selector only ever narrowed the AI search while
        # silently doing nothing for the searches everyone actually uses.

        # Sales = venue type: auction/secondhand marketplaces, retail website
        # sales, or both in one pass.
        self.sales_var = tk.StringVar(value="Both")
        ttk.Combobox(search, textvariable=self.sales_var, width=19, state="readonly",
                     values=["Both", "Auction / secondhand", "Website sales"]).grid(
            row=1, column=2, sticky="w", pady=(2, 0), padx=(8, 0))

        self.search_btn = FlatButton(search, "⚲  Search live",
                                     command=self._start_search, kind="primary")
        self.search_btn.grid(row=1, column=3, sticky="w", padx=(12, 0), pady=(2, 0))
        search.columnconfigure(1, weight=1)

        opts = tk.Frame(search, bg=self.C_PANEL)
        opts.grid(row=2, column=0, columnspan=4, sticky="w", pady=(10, 0))
        # "Exclude pickup / meetup-only" var lives here (created before the
        # results strip); the CHECKBOX now sits on the results strip with the
        # other display filters. Off (unchecked) by default.
        self.pickup_var = tk.BooleanVar(
            value=bool(self.cfg.get("exclude_pickup", False)))
        # Optional AI web search (OFF by default). The normal search is
        # FREE — it queries eBay, ~46 marketplaces, and the LPU Lock Bazaar
        # directly. Ticking this ALSO asks an Anthropic (Claude) AI model to
        # web-search for the lock, which can surface listings on sites the
        # built-in probes don't cover. It is NOT free: it uses YOUR Anthropic
        # API key, and a full run costs real credit — measured at several US
        # dollars per search (web search + page fetches on a big model).
        # You'll be asked for a key the first time you enable it.
        self.ai_var = tk.BooleanVar(value=False)
        self.ai_check = ttk.Checkbutton(
            opts, text="Also use AI web search",
            variable=self.ai_var, command=self._toggle_ai_search)
        self.ai_check.pack(side="left", padx=(0, 18))
        # Lock-only filter var lives here (created before the results strip so
        # early code can reference it); the CHECKBOX itself now sits on the
        # results strip next to "Only eBay that ships to me". On by default.
        # Always CHECKED on startup — every launch begins with lock-only
        # filtering on, even if it was unticked in a previous session. You can
        # still untick it for the current session; it just resets to on next
        # launch.
        self.lockonly_var = tk.BooleanVar(value=True)
        # Optional Facebook Marketplace search (OFF by default). Reads only
        # public listings (no login, nothing stored), sweeps ~10 country
        # markets for the single lock being searched, and runs one market at a
        # time so it stays polite — so it's slower, and can occasionally find
        # nothing if Facebook changes their page. Single-lock searches only.
        self.fb_var = tk.BooleanVar(value=False)
        self.fb_check = ttk.Checkbutton(
            opts, text="Also search Facebook Marketplace (public listings, slower)",
            variable=self.fb_var, command=self._toggle_fb_search)
        self.fb_check.pack(side="left", padx=(0, 18))
        # Ship-to country. When set it is ALWAYS applied to the eBay API path
        # (deliveryCountry filter — free precision). The checkbox additionally
        # opens each scraped eBay listing to read its "Ships to" section —
        # accurate but slower, so it's opt-in. Single-lock searches only.
        tk.Label(opts, text="My country:", bg=self.C_PANEL, fg=self.C_MUTE
                 ).pack(side="left", padx=(6, 4))
        self.country_var = tk.StringVar(
            value=self.cfg.get("user_country") or "(not set)")
        self.country_box = ttk.Combobox(
            opts, textvariable=self.country_var, width=15, state="readonly",
            values=("(not set)",) + tuple(_COUNTRY_META))
        self.country_box.pack(side="left", padx=(0, 14))
        self.country_box.bind("<<ComboboxSelected>>", self._on_country_changed)
        # Walled-sites + Phone-link CONTROLS moved into the Settings dialog
        # (v6.4.0, per Ferf — keeps the search card clean). The variables are
        # still created here unconditionally: the toggles, status polls and
        # startup paths all reference them whether or not the dialog is open.
        self._walled_enabled = bool(self.cfg.get("walled_ext_enabled", False))
        self.walled_var = tk.BooleanVar(value=self._walled_enabled)
        self.walled_status_lbl = None
        self.phone_var = tk.BooleanVar(
            value=bool(self.cfg.get("phone_enabled", False)))
        self.phone_status_lbl = None
        opts4 = tk.Frame(search, bg=self.C_PANEL)
        opts4.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        tk.Label(opts4, text="Photo scrub:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        _sbtn = tk.Label(opts4, text="Scrub now", bg=self.C_PANEL,
                         fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                         cursor="hand2")
        _sbtn.pack(side="left", padx=(0, 12))
        _sbtn.bind("<Button-1>", lambda _e: self._scrub_now())
        Tooltip(_sbtn,
                "Sweeps your choice of 12 marketplaces with a GENERIC "
                "padlock search in each site's own language and builds a "
                "photo wall of every listing \u2014 including the no-name locks "
                "a normal search can never find. A chooser pops up first: "
                "pick as many or as few sites as you want (each adds "
                "roughly 8\u201310 minutes). USD price under each photo; click "
                "a photo to open the listing.", wraplength=320)
        self.scrub_var = tk.BooleanVar(
            value=bool(self.cfg.get("scrub_nightly", False)))
        ttk.Checkbutton(opts4, text="nightly at", variable=self.scrub_var,
                        command=self._toggle_scrub_nightly).pack(side="left")
        self.scrub_time_var = tk.StringVar(
            value=str(self.cfg.get("scrub_time", "02:30")))
        _stime = ttk.Entry(opts4, textvariable=self.scrub_time_var, width=6)
        _stime.pack(side="left", padx=(2, 12))
        _stime.bind("<FocusOut>", self._scrub_time_edited)
        _stime.bind("<Return>", self._scrub_time_edited)
        _sgal = tk.Label(opts4, text="Open gallery", bg=self.C_PANEL,
                         fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                         cursor="hand2")
        _sgal.pack(side="left", padx=(0, 10))
        _sgal.bind("<Button-1>", lambda _e: self._open_scrub_gallery())
        self.scrub_status_lbl = tk.Label(opts4, text="", bg=self.C_PANEL,
                                         fg=self.C_MUTE,
                                         font=("Segoe UI", 9))
        self.scrub_status_lbl.pack(side="left")
        # The "ships to me" filter checkbox itself now lives on the RESULTS
        # strip, next to "Show USD estimate" (built in _build_ui below), so it
        # can be toggled while looking at results. The variable is created here
        # so country changes / early code can reference it safely.
        self.shipto_var = tk.BooleanVar(value=bool(self.cfg.get("shipto_only")))
        # LPU Lock Bazaar is always included; kept as hidden state (no checkbox).
        self.bazaar_var = tk.BooleanVar(value=True)
        # Extended search is now ALWAYS ON (no toggle) — deeper pages, more
        # query variants, deeper verification. Kept as always-true hidden state
        # so the rest of the plumbing is unchanged.
        self.deep_var = tk.BooleanVar(value=True)
        # main row: selected lock + results
        mainrow = tk.Frame(pad, bg=self.C_BG)
        mainrow.pack(fill="both", expand=True, pady=(14, 0))

        detail_card, detail = self._card(mainrow, "SELECTED LOCK")
        detail_card.pack(side="left", fill="y", padx=(0, 14))
        # fixed-size image frame so layout doesn't jump when a photo loads
        self.thumb_holder = tk.Frame(detail, bg=self.C_FIELD, width=200, height=200)
        self.thumb_holder.pack(pady=(0, 8))
        self.thumb_holder.pack_propagate(False)
        self.thumb_label = tk.Label(self.thumb_holder, bg=self.C_FIELD, fg=self.C_MUTE,
                                    text="select a lock", font=("Segoe UI", 9))
        self.thumb_label.place(relx=0.5, rely=0.5, anchor="center")
        self.name_var = tk.StringVar(value="")
        tk.Label(detail, textvariable=self.name_var, bg=self.C_PANEL, fg=self.C_TEXT,
                 font=("Segoe UI Semibold", 11), wraplength=190,
                 justify="center").pack(fill="x")
        self.belt_var = tk.StringVar(value="")
        tk.Label(detail, textvariable=self.belt_var, bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9), wraplength=190, justify="center").pack(
            fill="x", pady=(2, 10))
        self.lpu_btn = FlatButton(detail, "Open LPU page", command=self._open_lpu,
                                  kind="outline")
        self.lpu_btn.pack(fill="x", pady=(0, 6)); self.lpu_btn.set_enabled(False)
        self.bazaar_btn = FlatButton(detail, "Open Lock Bazaar",
                                     command=self._open_bazaar_for_lock, kind="outline")
        self.bazaar_btn.pack(fill="x"); self.bazaar_btn.set_enabled(False)

        # Build the RESULTS card WITHOUT the stock title bar so the heading and
        # the Clear results / Open log buttons share ONE line, and the filter
        # row sits directly beneath it — compact, so the table gets more height.
        results_card, results = self._card(mainrow, "")
        results_card.pack(side="left", fill="both", expand=True)
        # Title line: "RESULTS" heading + the FILTER controls (name filter,
        # price range, site) share this line; Clear results / Open log on the
        # right. The checkbox row below then starts at the left edge, directly
        # under the word RESULTS, so every checkbox stays visible.
        titlerow = tk.Frame(results, bg=self.C_PANEL)
        titlerow.pack(fill="x", pady=(0, 6))
        tk.Frame(titlerow, bg=self.C_ACCENT, width=3, height=14).pack(
            side="left", padx=(0, 8))
        tk.Label(titlerow, text="RESULTS", bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 10)).pack(side="left")
        # The live count sits next to the word RESULTS. Packed on the far
        # right of the checkbox strip it was the first thing Tk clipped, so at
        # the default window size the user could not see how many results a
        # sweep had found.
        self.results_count_var = tk.StringVar(value="")
        tk.Label(titlerow, textvariable=self.results_count_var,
                 bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 10)).pack(side="left", padx=(10, 0))
        # NOTE pack order = clipping priority: the FILTER controls are packed
        # before the two utility buttons, so if the window is squeezed narrow
        # it's the buttons that give way — never the filters.
        self._field_label(titlerow, "Filter:").pack(side="left", padx=(14, 6))
        self.filter_var = tk.StringVar()
        fe = ttk.Entry(titlerow, textvariable=self.filter_var, width=13)
        fe.pack(side="left")
        # Debounced: a full table rebuild costs ~0.8s with a hunt's worth of
        # results loaded, so redrawing on every keystroke froze the UI for
        # seconds while typing a lock name.
        fe.bind("<KeyRelease>", lambda *_: self._debounced_refresh_table())
        # Price range (USD). Two small boxes: hide listings whose USD-estimated
        # price falls outside [min, max]. Blank = no bound. Rows whose price
        # can't be parsed/converted are KEPT (never hide on doubt). Needs live
        # rates; typing a bound loads them in the background if not cached.
        self._field_label(titlerow, "  $").pack(side="left", padx=(8, 2))
        self.price_min_var = tk.StringVar()
        pmin = ttk.Entry(titlerow, textvariable=self.price_min_var, width=6)
        pmin.pack(side="left")
        pmin.bind("<KeyRelease>", lambda *_: self._on_price_filter_changed())
        self._field_label(titlerow, "–").pack(side="left", padx=(2, 2))
        self.price_max_var = tk.StringVar()
        pmax = ttk.Entry(titlerow, textvariable=self.price_max_var, width=6)
        pmax.pack(side="left")
        pmax.bind("<KeyRelease>", lambda *_: self._on_price_filter_changed())
        # Site filter. Populated from the sites actually present in the current
        # results (updated on every refresh); "All sites" shows everything.
        self._field_label(titlerow, "  Site:").pack(side="left", padx=(8, 2))
        self.site_filter_var = tk.StringVar(value="All sites")
        # A Menubutton, not a Combobox: ttk comboboxes cannot colour
        # individual entries, and a marketplace that has stopped responding
        # needs to stand out IN THE LIST (see _rebuild_site_menu).
        self.site_filter_btn = tk.Menubutton(
            titlerow, textvariable=self.site_filter_var, width=15,
            bg=self.C_FIELD, fg=self.C_TEXT, activebackground=self.C_PANEL2,
            activeforeground=self.C_TEXT, relief="flat", anchor="w",
            highlightthickness=1, highlightbackground=self.C_LINE,
            font=("Segoe UI", 9), padx=6, indicatoron=True, direction="below")
        self.site_filter_menu = tk.Menu(
            self.site_filter_btn, tearoff=0, bg=self.C_PANEL2,
            fg=self.C_TEXT, activebackground=self.C_ACCENT,
            activeforeground="#20140a", bd=0)
        self.site_filter_btn["menu"] = self.site_filter_menu
        self.site_filter_btn.pack(side="left")
        self._site_menu_state = None      # last (choices, broken) rendered
        # utility buttons LAST (they clip first on very narrow windows)
        FlatButton(titlerow, "Open log",
                   command=lambda: open_url(LOG_PATH),
                   kind="subtle").pack(side="right")
        FlatButton(titlerow, "Clear results", command=self._clear_results,
                   kind="subtle").pack(side="right", padx=(0, 8))
        # Checkbox row: starts at the LEFT edge (right under "RESULTS").
        fstrip = tk.Frame(results, bg=self.C_PANEL)
        fstrip.pack(fill="x", pady=(0, 8))
        # Condition dropdown and "Hide non-shippable results" removed in
        # 4.7.5 — all results always show. Vars kept as inert defaults so any
        # stray references stay harmless.
        self.dbcond_var = tk.StringVar(value="All")
        self.dbship_var = tk.BooleanVar(value=False)
        # Optional USD estimate next to foreign prices (live rates, cached
        # 12h). Remembered between sessions (v7.0.2, C14) like the other
        # display toggles — Exclude pickup, Hide older than 6 months, Only
        # eBay that ships to me.
        self.usd_var = tk.BooleanVar(value=bool(self.cfg.get("show_usd")))
        ttk.Checkbutton(fstrip, text="Show USD estimate", variable=self.usd_var,
                        command=self._usd_toggled).pack(side="left",
                                                        padx=(0, 4))
        # "Lock results only" — reversible display filter: hide token-matching
        # non-lock listings (e.g. "Sol" sunglasses vs the "Sol 2500" lock).
        # Toggle any time, before or after a scan. On by default.
        self.lockonly_check = ttk.Checkbutton(
            fstrip, text="Lock results only",
            variable=self.lockonly_var, command=self._toggle_lock_filter)
        self.lockonly_check.pack(side="left", padx=4)
        # "Ships to me" — reversible display filter (needs a country set on the
        # Search tab). Toggling ON opens each eBay listing to check, then hides
        # only the ones that definitely won't ship here.
        self.shipto_check = ttk.Checkbutton(
            fstrip, text="Only eBay that ships to me",
            variable=self.shipto_var, command=self._toggle_shipto)
        self.shipto_check.pack(side="left", padx=4)
        self._apply_shipto_state()
        # "Exclude pickup / meetup-only" — reversible display filter (hides
        # rows the source marked local-pickup-only). Toggle any time.
        ttk.Checkbutton(fstrip, text="Exclude pickup / meetup-only",
                        variable=self.pickup_var,
                        command=self._toggle_pickup).pack(side="left", padx=4)
        # Title translation is now ALWAYS ON (no checkbox): foreign titles are
        # translated into the user's country's primary language for display
        # (see _set_translate_target / _display_title). Best-effort — when the
        # free endpoint can't be reached, the built-in glossary stands in. The
        # var stays so all the existing translate plumbing is unchanged.
        self.translate_var = tk.BooleanVar(value=True)
        # "Hide listings older than 6 months" — reversible display filter that
        # replaced the translate checkbox. When ticked, rows whose source
        # published a posted date MORE than 6 months ago are hidden. Rows whose
        # age we can't tell (most sources, incl. eBay) are ALWAYS shown. Off by
        # default; toggle any time, before or after a scan.
        self.hide_old_var = tk.BooleanVar(
            value=bool(self.cfg.get("hide_old", False)))
        ttk.Checkbutton(fstrip, text="Hide listings older than 6 months",
                        variable=self.hide_old_var,
                        command=self._toggle_hide_old).pack(side="left", padx=4)
        # Live count so the result set is never a mystery ("N results", and
        # "showing first N of M" only in the extreme case the safety ceiling
        # is hit). Right-aligned, packed LAST so it clips first when narrow.

        table = tk.Frame(results, bg=self.C_PANEL)
        table.pack(fill="both", expand=True)
        # "Ship" column replaced with "Rarity" in 4.5.8; the Cond column and
        # the "Hide non-shippable results" checkbox were removed in 4.7.5 —
        # shipping/condition data is still collected and stored, just not
        # displayed or filtered on.
        # Leftmost "chk" column = a per-row checkbox (☐/☑) that IS the row's
        # highlight: ticking a box selects the row and highlighting a row ticks
        # its box. Select any rows (checkbox, click, Ctrl/Shift-click), then
        # right-click → "Open Listings" opens up to 15 of them in the browser.
        cols = ("chk", "lock", "title", "price", "site", "loc", "rarity")
        # chk header is the checkbox glyph (a select-all/clear toggle), kept
        # consistent so the sort-indicator loop never relabels it.
        heads = ("☐", "Lock", "Title", "Price", "Site", "Location", "Rarity")
        self.tree = ttk.Treeview(table, columns=cols, show="headings")
        widths = (54, 150, 360, 95, 110, 110, 64)
        # click a column header to sort: 1st click ascending, 2nd descending,
        # 3rd back to the default order (Bazaar first, newest first)
        self._res_heads = dict(zip(cols, heads))
        self._sort_col = None
        self._sort_rev = False
        self._checked_rows = set()   # iids ticked via the checkbox column
        for c, h, w in zip(cols, heads, widths):
            if c == "chk":
                # NOT sortable (a sort on it would KeyError the sort map);
                # the header is a select-all / clear-all toggle instead.
                self.tree.heading(c, text="☐",
                                  command=self._toggle_all_checks)
                self.tree.column(c, width=w, anchor="center", stretch=False)
            else:
                self.tree.heading(c, text=h,
                                  command=lambda cc=c: self._sort_by(cc))
                self.tree.column(c, width=w, anchor="w")
        vs = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", self._open_url)
        self.tree.bind("<Button-3>", self._results_context_menu)  # right-click
        # The checkbox column and the row highlight are ONE selection now.
        # A click in the checkbox column toggles that row IN the selection
        # (additive, like a checkbox) and swallows the click so it doesn't
        # collapse the highlight to just that row.
        self.tree.bind("<Button-1>", self._on_results_click)
        # …and whenever the highlight itself changes (plain click, Ctrl/Shift-
        # click, arrow keys), re-draw the ticks to match — so "Open Listings"
        # acts on exactly the rows that are lit, same set Remove/Never-show use.
        self.tree.bind("<<TreeviewSelect>>", self._sync_check_glyphs)
        # Delete/Backspace also removes the selected result row(s).
        self.tree.bind("<Delete>", lambda _e: self._remove_selected_results())
        self.tree.bind("<BackSpace>", lambda _e: self._remove_selected_results())
        # Hover thumbnails: preview the listing's photo (or the LPU catalog
        # image as a fallback) when the cursor rests on a result row.
        self._thumb_win = None
        self._thumb_lbl = None
        self._thumb_img = None
        self._thumb_cache = {}
        self._thumb_row = None
        self._thumb_after = None
        self.tree.bind("<Motion>", self._thumb_motion, add="+")
        self.tree.bind("<Leave>", lambda _e: self._thumb_hide(), add="+")
        self.tree.tag_configure("odd", background=self.C_PANEL)
        self.tree.tag_configure("even", background=self.C_FIELD)
        # "Good price" rows (deal score) get a green foreground, layered on top
        # of the odd/even background stripe.
        self.tree.tag_configure("deal", foreground=self.C_DEAL)
        # Priority locks (Locks tab -> right-click -> Mark as priority) read
        # blue and are floated to the top of the table, so the things you are
        # actively chasing are the first thing you see after a sweep.
        self.tree.tag_configure("priority", foreground=self.C_PRIORITY)
        # "Scan in progress…" overlay, shown centered over the table while a
        # search runs. Created hidden; place()/place_forget() toggles it.
        self._scan_table = table
        self.scan_overlay = tk.Label(table, text="Scan in progress…",
                                     bg=self.C_FIELD, fg=self.C_ACCENT,
                                     font=("Segoe UI Semibold", 14))

    # ---------- LOCKS TAB ----------
    def _build_locks_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        card, body = self._card(pad, "LOCK DATABASE")
        card.pack(fill="both", expand=True)

        # controls: show filter + belt filter + search  (slightly larger fonts
        # on this tab since there's room)
        LF = ("Segoe UI", 10)
        ctrl = tk.Frame(body, bg=self.C_PANEL)
        ctrl.pack(fill="x", pady=(0, 10))
        tk.Label(ctrl, text="Show:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.locks_show_var = tk.StringVar(value="All locks")
        sb = ttk.Combobox(ctrl, textvariable=self.locks_show_var, width=14, state="readonly",
                          values=["All locks", "Locks I own", "My wishlist",
                                  "My priorities"])
        sb.pack(side="left", padx=(0, 12))
        sb.bind("<<ComboboxSelected>>",
                lambda *_: (self._refresh_locks_table(),
                            self._sync_hunt_wishlist_button()))
        tk.Label(ctrl, text="Belt:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.locks_belt_var = tk.StringVar(value="All belts")
        self.locks_belt_box = ttk.Combobox(ctrl, textvariable=self.locks_belt_var, width=13,
                                           state="readonly", values=["All belts"])
        self.locks_belt_box.pack(side="left", padx=(0, 12))
        self.locks_belt_box.bind("<<ComboboxSelected>>", lambda *_: self._refresh_locks_table())
        tk.Label(ctrl, text="Find:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.locks_find_var = tk.StringVar()
        fe = ttk.Entry(ctrl, textvariable=self.locks_find_var, width=22)
        fe.pack(side="left")
        fe.bind("<KeyRelease>", lambda *_: self._refresh_locks_table())
        # Update profile lives here now (top-right of the database screen).
        # It reuses the saved profile URL — no need to paste it again.
        self.profile_btn = FlatButton(ctrl, "Update profile",
                                      command=self._start_profile_import, kind="primary")
        self.profile_btn.pack(side="right")
        # ---- row 2: add a lock that isn't in the LPU catalog at all.
        # Type a name, hit the button, and it joins "Show: My priorities" so it
        # gets hunted with everything else. It is NOT added to the catalog, so
        # it can't skew the belt counts or your collection percentage.
        ctrl_custom = tk.Frame(body, bg=self.C_PANEL)
        ctrl_custom.pack(fill="x", pady=(0, 8))
        tk.Label(ctrl_custom, text="Not on LPU?", bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="left", padx=(0, 6))
        self.custom_lock_var = tk.StringVar()
        ce = ttk.Entry(ctrl_custom, textvariable=self.custom_lock_var, width=30)
        ce.pack(side="left", padx=(0, 8))
        ce.bind("<Return>", lambda *_: self._add_custom_priority())
        self.add_custom_btn = FlatButton(
            ctrl_custom, "Add to priority",
            command=self._add_custom_priority, kind="outline")
        self.add_custom_btn.pack(side="left")
        tk.Label(ctrl_custom,
                 text="type any lock name and it joins your priority hunt",
                 bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9)).pack(side="left", padx=(10, 0))
        # "Clear all" for the right-click "Never show again" hides: lives up
        # here (Ferf's spec) so un-hiding is deliberate, away from the
        # results table where an accidental click could flood old junk back.
        self.clear_hidden_btn = FlatButton(
            ctrl_custom, "Clear all ‘Never show again’ (0)",
            command=self._clear_hidden_listings, kind="outline")
        self.clear_hidden_btn.pack(side="right")
        # Explains the (usually greyed-out) button on hover: how the hidden list
        # gets populated in the first place, and what this button does.
        self.clear_hidden_tip = Tooltip(self.clear_hidden_btn,
                "Right-click any search result and choose “Never show again” to "
                "keep that listing out of every future search and export. This "
                "button brings them all back. It stays greyed out until you’ve "
                "hidden at least one listing.",
                wraplength=320)
        self._sync_hidden_button()

        # The four hunt buttons live on their OWN row. Packed into the filter
        # row they needed ~1500px of window before Tk stopped clipping them —
        # at the default 1200px width the batch-hunt button and its scope
        # label simply weren't on screen.
        ctrl2 = tk.Frame(body, bg=self.C_PANEL)
        ctrl2.pack(fill="x", pady=(0, 10))
        # Batch "hunt my whole wishlist" — available from the "All locks" or
        # "My wishlist" views (it always hunts the WISHLIST regardless of the
        # view, honoring the belt filter). Runs the FREE (no-API-credit) search
        # for every wishlist lock. Can take a while and return a lot.
        # "Only new searches" — the same hunt, but shows only listings that are
        # new since the last wishlist search. Greyed out until a first wishlist
        # search has laid down a baseline to diff against. Packed FIRST so it
        # sits on the RIGHT (swapped with "Search for Wishlist Locks").
        self.hunt_new_btn = FlatButton(
            ctrl2, "Only new searches",
            command=lambda: self._toggle_wishlist_hunt(True), kind="outline")
        self.hunt_new_btn.pack(side="right", padx=(0, 10))
        # Explains the button on hover — especially while it's greyed out.
        self.hunt_new_tip = Tooltip(self.hunt_new_btn,
                "Runs your wishlist hunt but shows only listings that are NEW "
                "since your last wishlist search. Greyed out until a first "
                "wishlist search has run to set the baseline it compares "
                "against, and while the current view isn’t your wishlist.",
                wraplength=320)
        # Full wishlist hunt — now on the LEFT of the pair.
        self.hunt_wishlist_btn = FlatButton(
            ctrl2, "Search for Wishlist Locks",
            command=lambda: self._toggle_wishlist_hunt(False), kind="outline")
        self.hunt_wishlist_btn.pack(side="right", padx=(0, 10))
        # Batch hunt — any set of locks: the selected rows (Ctrl/Shift-click),
        # or the whole filtered view when nothing is selected ("every Purple I
        # don't own" = Belt: Purple + this button). Same FREE engine as the
        # wishlist hunt; never touches the wishlist "only new" baseline.
        self.hunt_batch_btn = FlatButton(
            ctrl2, "Hunt these locks",
            command=self._toggle_batch_hunt, kind="outline")
        self.hunt_batch_btn.pack(side="right", padx=(0, 10))
        # Escape hatch for the above: drop the row picks so "Hunt these locks"
        # goes back to meaning the whole filtered view. Enabled only when
        # something is actually picked.
        self.clear_picks_btn = FlatButton(
            ctrl2, "Clear picks",
            command=self._clear_locks_selection, kind="outline")
        # Hidden until something is actually picked. _sync_batch_hunt_button
        # packs it in (leftmost of the right-hand group, its original spot) the
        # moment a lock is selected and pack_forgets it again when the picks are
        # cleared — cleaner than a permanently-greyed button. Deliberately NOT
        # packed here, so it starts invisible.
        self._sync_hunt_wishlist_button()
        self.locks_count_var = tk.StringVar(value="")
        tk.Label(ctrl2, textvariable=self.locks_count_var, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="left")

        # table on the left, a lock-image preview on the right (fills the
        # empty space). They sit side by side in this row.
        tablerow = tk.Frame(body, bg=self.C_PANEL)
        tablerow.pack(fill="both", expand=True)

        table = tk.Frame(tablerow, bg=self.C_PANEL)
        table.pack(side="left", fill="both", expand=True)
        # "Mine" is now two columns: Owned and Wishlist, each showing a check
        # in the relevant spot (blank otherwise). "Rarity" shows stars derived
        # from how many LPU members own the lock (from the catalog sync); the
        # column still sorts by the underlying count. A trailing "pad" column
        # absorbs the extra width so the real columns group left.
        # Leftmost "chk" column mirrors the row highlight, exactly like the
        # Search tab: tick locks (checkbox or Ctrl/Shift-click) to pick the set
        # "Hunt these locks" searches. Header ☐ is a select-all / clear toggle.
        cols = ("chk", "name", "belt", "coll", "owned", "wishlist", "priority", "pad")
        heads = ("☐", "Lock", "Belt", "Rarity", "Owned", "Wishlist", "Priority", "")
        # slightly larger row + heading fonts on this tab (there's space)
        style = ttk.Style(self)
        style.configure("Locks.Treeview", font=("Segoe UI", 11), rowheight=26)
        style.configure("Locks.Treeview.Heading", font=("Segoe UI Semibold", 10))
        self.locks_tree = ttk.Treeview(table, columns=cols, show="headings",
                                       style="Locks.Treeview")
        col_specs = [("chk", 54, "center", False),
                     ("name", 320, "w", False), ("belt", 88, "center", False),
                     ("coll", 88, "center", False),
                     ("owned", 66, "center", False), ("wishlist", 76, "center", False),
                     ("priority", 72, "center", False),
                     ("pad", 20, "w", True)]
        self._locks_sort = ("name", False)   # (column, reverse)
        for (c, w, anchor, stretch), h in zip(col_specs, heads):
            if c == "chk":
                # NOT sortable (a sort on it would KeyError the sort map); the
                # header ☐ is a select-all / clear-all toggle instead.
                self.locks_tree.heading(c, text="☐",
                                        command=self._toggle_all_locks)
            elif c in ("name", "belt", "coll"):
                self.locks_tree.heading(
                    c, text=h, command=lambda col=c: self._sort_locks(col))
            else:
                self.locks_tree.heading(c, text=h)
            self.locks_tree.column(c, width=w, anchor=anchor, stretch=stretch)
        vs = ttk.Scrollbar(table, orient="vertical", command=self.locks_tree.yview)
        self.locks_tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.locks_tree.pack(side="left", fill="both", expand=True)
        self.locks_tree.tag_configure("odd", background=self.C_PANEL)
        self.locks_tree.tag_configure("even", background=self.C_FIELD)
        # priority locks read blue here and in the results table
        self.locks_tree.tag_configure("pri", foreground=self.C_PRIORITY)
        self.locks_tree.bind("<Double-1>", self._locks_open_page)
        self.locks_tree.bind("<Button-3>", self._locks_context_menu)  # right-click
        # A click in the checkbox column toggles that lock in the selection
        # (additive, like a checkbox) and swallows the click so it doesn't
        # collapse the highlight to just that row.
        self.locks_tree.bind("<Button-1>", self._on_locks_click)
        # selecting a row (single click / arrow keys) loads its image, keeps the
        # batch-hunt button honest, and redraws the ticks to match the highlight
        self.locks_tree.bind("<<TreeviewSelect>>", self._on_locks_selection)
        # Esc drops the row picks — "Hunt these locks" then means the whole view
        self.locks_tree.bind("<Escape>", self._clear_locks_selection)

        # ---- image preview panel (right side) ----
        preview = tk.Frame(tablerow, bg=self.C_PANEL, width=340)
        preview.pack(side="left", fill="y", padx=(14, 0))
        preview.pack_propagate(False)
        self.locks_thumb_holder = tk.Frame(preview, bg=self.C_FIELD,
                                           width=300, height=300)
        self.locks_thumb_holder.pack(pady=(2, 8))
        self.locks_thumb_holder.pack_propagate(False)
        self.locks_thumb_label = tk.Label(
            self.locks_thumb_holder, bg=self.C_FIELD, fg=self.C_MUTE,
            text="select a lock", font=("Segoe UI", 10))
        self.locks_thumb_label.place(relx=0.5, rely=0.5, anchor="center")
        self.locks_thumb_name = tk.StringVar(value="")
        tk.Label(preview, textvariable=self.locks_thumb_name, bg=self.C_PANEL,
                 fg=self.C_TEXT, font=("Segoe UI Semibold", 12),
                 wraplength=300, justify="center").pack(fill="x")
        self.locks_thumb_belt = tk.StringVar(value="")
        tk.Label(preview, textvariable=self.locks_thumb_belt, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=("Segoe UI", 10),
                 wraplength=300, justify="center").pack(fill="x", pady=(2, 0))
        self._locks_thumb_ref = None
        self._locks_thumb_current = ""   # name of the lock the preview shows

        hint = tk.Label(
            body,
            text="Click a lock to preview it  ·  double-click for its LPU "
                 "page  ·  right-click to search it or flag a priority  ·  "
                 "Ctrl/Shift-click picks several (“Clear picks” unpicks).",
            bg=self.C_PANEL, fg=self.C_MUTE, font=("Segoe UI", 9),
            justify="left", anchor="w", wraplength=1100)
        hint.pack(fill="x", anchor="w", pady=(6, 0))
        # wrap instead of running off both edges on a narrow window
        hint.bind("<Configure>",
                  lambda e, w=hint: w.winfo_width() > 40
                  and w.config(wraplength=w.winfo_width() - 8))

    def _clear_locks_selection(self, _evt=None):
        """Drops the row picks, so 'Hunt these locks' goes back to meaning the
        whole view. Reached from the 'Clear picks' button and from Esc while
        the lock list has keyboard focus."""
        if not hasattr(self, "locks_tree"):
            return
        sel = self.locks_tree.selection()
        if sel:
            self.locks_tree.selection_remove(*sel)
        self._sync_locks_check_glyphs()
        self._sync_batch_hunt_button()

    def _refresh_locks_table(self):
        if not hasattr(self, "locks_tree"):
            return
        # Remember which LOCKS were picked so the picks survive a repaint of
        # the same view (marking priorities rebuilds every row). Changing the
        # view itself deliberately drops them — a stale pick left over from
        # another view is exactly how "Hunt these locks" ends up hunting one
        # lock when you meant the whole list.
        sig = (self.locks_show_var.get(), self.locks_belt_var.get(),
               self.locks_find_var.get().strip())
        keep_sel = set()
        if sig == getattr(self, "_locks_view_sig", None):
            idmap = getattr(self, "_locks_ids", {})
            keep_sel = {idmap.get(i) for i in self.locks_tree.selection()}
            keep_sel.discard(None)
        self._locks_view_sig = sig
        # Reset the tick-tracking set before clearing rows (same reasoning as
        # the Search tab): a clean prev keeps the <<TreeviewSelect>> sync from
        # chasing iids that are about to vanish.
        self._locks_checked = set()
        for r in self.locks_tree.get_children():
            self.locks_tree.delete(r)
        self._locks_pages = {}
        mode = self.locks_show_var.get()
        belt = self.locks_belt_var.get()
        find = self.locks_find_var.get().strip()
        q = ("SELECT locks.name, locks.belt, locks.page_url, locks.image_url,"
             " (SELECT status FROM my_collection m WHERE m.lock_id=locks.id),"
             " locks.id, locks.belt_full, locks.owner_count"
             " FROM locks WHERE 1=1")
        params = []
        if mode == "Locks I own":
            q += " AND EXISTS(SELECT 1 FROM my_collection m WHERE m.lock_id=locks.id AND m.status='own')"
        elif mode == "My wishlist":
            q += " AND EXISTS(SELECT 1 FROM my_collection m WHERE m.lock_id=locks.id AND m.status='wishlist')"
        elif mode == "My priorities":
            q += " AND EXISTS(SELECT 1 FROM priority_locks p WHERE p.lock_id=locks.id)"
        if belt and belt != "All belts":
            q += " AND locks.belt=?"; params.append(belt)
        # No SQL LIMIT: the Find box filters in Python (it folds accents and
        # punctuation), so a LIMIT here would hide matches that sort late.
        # The DISPLAY cap is applied below, after filtering.
        q += " ORDER BY locks.name"
        conn = db()
        rows = conn.execute(q, params).fetchall()
        pri_ids = priority_lock_ids(conn)    # same connection, no second open
        # Hand-added locks live outside the catalog, so they are stitched in
        # here — only in the priorities view, and only when no belt filter is
        # on (they have no belt). Same 8-field row shape as the catalog query.
        self._locks_custom_hidden = 0
        if mode == "My priorities":
            customs = custom_lock_rows(conn)
            if belt in ("", "All belts"):
                # FIRST, not appended: the 2000-row display cap truncates the
                # tail, and a hand-added lock must never be the thing dropped.
                rows = [(nm, None, None, None, None,
                         CUSTOM_ID_PREFIX + k, None, None)
                        for k, nm in customs] + list(rows)
            else:
                # they have no belt, so a belt filter excludes them — say so
                self._locks_custom_hidden = len(customs)
        conn.close()
        if find:
            ff = _fold(find)
            rows = [r for r in rows if ff in _fold(r[0])]
        # The table displays at most 2000 rows. Remember whether that cap
        # actually bit — "did it?" cannot be re-derived downstream, because the
        # hunt works on DISTINCT NAMES and the catalog repeats names across
        # belts, so 2000 rows can be fewer than 2000 names.
        self._locks_view_capped = len(rows) > 2000
        rows = rows[:2000]
        # apply the current header sort: rows are
        # (name, belt, page, image, status, id, belt_full, owner_count)
        scol, srev = getattr(self, "_locks_sort", ("name", False))
        if scol == "belt":
            rows.sort(key=lambda r: (_belt_rank(r[1] or ""),
                                     (r[6] or r[1] or "").lower(),
                                     (r[0] or "").lower()),
                      reverse=srev)
        elif scol == "coll":
            # Collectors: ascending = RAREST first; unknown counts sort last
            rows.sort(key=lambda r: (r[7] is None,
                                     r[7] if r[7] is not None else 0,
                                     (r[0] or "").lower()),
                      reverse=srev)
        else:
            rows.sort(key=lambda r: (r[0] or "").lower(), reverse=srev)
        # belt dropdown ALWAYS offers the full canonical belt list
        self.locks_belt_box["values"] = ["All belts"] + self._belt_order()
        self._locks_names = {}
        self._locks_images = {}
        self._locks_belts = {}
        self._locks_ids = {}
        self._locks_owncounts = {}
        restore = []
        shown_names = set()
        for i, (name, belt_v, page, image_url, status, lock_id, belt_full_v,
                own_cnt) in enumerate(rows):
            owned = "\u2714" if status == "own" else ""
            wished = "\u2714" if status == "wishlist" else ""
            # A hand-added lock is filed under NO belt \u2014 not even Unranked \u2014
            # so its Belt cell is left blank like any other unknown value. It
            # lives outside the catalog entirely, so it cannot reach the belt
            # counts, the "% of the catalog owned" bar, or the Owned/Wishlist
            # totals in the top-right corner.
            disp = _disp_belt(belt_v, belt_full_v)
            cnt = _rarity_stars(own_cnt) if own_cnt is not None else ""
            is_pri = lock_id in pri_ids
            iid = self.locks_tree.insert(
                "", "end",
                values=("\u2610", name, disp or "\u2014", cnt, owned, wished,
                        "\u2605" if is_pri else "", ""),
                tags=(("even" if i % 2 else "odd"),) +
                     (("pri",) if is_pri else ()))
            self._locks_pages[iid] = page
            self._locks_names[iid] = name
            self._locks_images[iid] = image_url
            self._locks_belts[iid] = disp
            self._locks_ids[iid] = lock_id
            self._locks_owncounts[iid] = own_cnt
            shown_names.add(name)
            if lock_id in keep_sel:
                restore.append(iid)
        # Exactly what "Hunt these locks" would search with nothing picked.
        # Must mirror _batch_hunt_names EXACTLY: distinct NAMES, and ownership
        # judged by NAME (not by this row's status) — the catalog repeats a
        # name across belts, and you can own one twin and not the other.
        if mode in ("Locks I own", "My priorities"):
            self._locks_huntable_count = len(shown_names)
        else:
            self._locks_huntable_count = len(shown_names
                                             - self._owned_lock_names())
        if restore:
            self.locks_tree.selection_set(*restore)
            self.locks_tree.see(restore[0])
        # Say what the batch button means, not just how many rows there are:
        # "900 locks" next to "Hunt all 500 shown" read as a contradiction.
        n = len(rows)
        hunt = getattr(self, "_locks_huntable_count", n)
        txt = f"{n} lock" + ("" if n == 1 else "s")
        if hunt != n:
            txt += f"  ·  {n - hunt} already owned"
        hidden = getattr(self, "_locks_custom_hidden", 0)
        if hidden:
            txt += f"  ·  {hidden} of your own hidden (no belt)"
        self.locks_count_var.set(txt)
        self._update_locks_sort_indicator()
        self._sync_batch_hunt_button()
        self._sync_locks_check_glyphs()   # redraw ticks for any restored picks

    def _sort_locks(self, col):
        """Header click: sort the lock database. 'Lock' sorts by name (A→Z,
        then Z→A on a second click); 'Belt' sorts by belt colour (White→Black,
        then reversed)."""
        cur_col, rev = getattr(self, "_locks_sort", ("name", False))
        rev = (not rev) if cur_col == col else False
        self._locks_sort = (col, rev)
        self._refresh_locks_table()

    def _update_locks_sort_indicator(self):
        col, rev = getattr(self, "_locks_sort", ("name", False))
        arrow = " \u25BC" if rev else " \u25B2"   # down / up triangle
        if hasattr(self, "locks_tree"):
            self.locks_tree.heading(
                "name", text="Lock" + (arrow if col == "name" else ""))
            self.locks_tree.heading(
                "belt", text="Belt" + (arrow if col == "belt" else ""))
            self.locks_tree.heading(
                "coll", text="Rarity" + (arrow if col == "coll" else ""))

    def _locks_open_page(self, _evt):
        sel = self.locks_tree.selection()
        if sel:
            page = getattr(self, "_locks_pages", {}).get(sel[0])
            if page:
                open_url(page)

    def _on_locks_selection(self, _evt=None):
        """Row picks changed: redraw the checkbox ticks to match, keep the
        batch-hunt button honest about what it would search, then load the
        preview image."""
        self._sync_locks_check_glyphs()
        self._sync_batch_hunt_button()
        self._on_locks_row_selected()

    def _sync_locks_check_glyphs(self, _evt=None):
        """Redraw each Locks row's ☐/☑ glyph to match the current selection —
        the checkbox column and the highlight are one set. Only rows whose tick
        changed are touched (diffed against the last-synced set)."""
        if not hasattr(self, "locks_tree"):
            return
        try:
            sel = set(self.locks_tree.selection())
        except tk.TclError:
            return
        prev = getattr(self, "_locks_checked", set())
        for iid in (prev - sel):
            if self.locks_tree.exists(iid):
                self.locks_tree.set(iid, "chk", "☐")
        for iid in (sel - prev):
            if self.locks_tree.exists(iid):
                self.locks_tree.set(iid, "chk", "☑")
        self._locks_checked = set(sel)

    def _on_locks_click(self, evt):
        """A left-click in the Locks checkbox column toggles that lock in the
        selection (additive, like a checkbox) and swallows the click so it
        doesn't collapse the highlight to just that row. Clicks elsewhere behave
        normally — the <<TreeviewSelect>> sync keeps the ticks honest."""
        if self.locks_tree.identify_region(evt.x, evt.y) != "cell":
            return None
        # the checkbox is the FIRST (leftmost) column
        if self.locks_tree.identify_column(evt.x) != "#1":
            return None
        iid = self.locks_tree.identify_row(evt.y)
        if not iid:
            return None
        if iid in self.locks_tree.selection():
            self.locks_tree.selection_remove(iid)
        else:
            self.locks_tree.selection_add(iid)
        self._sync_locks_check_glyphs()   # reflect now, don't wait for the event
        return "break"

    def _toggle_all_locks(self):
        """Locks checkbox-column header: select-all / deselect-all. Clears the
        whole selection when anything is picked, else picks EVERY lock in the
        view (the batch hunt still warns before searching a big set)."""
        if not hasattr(self, "locks_tree"):
            return
        kids = self.locks_tree.get_children()
        if not kids:
            return
        if self.locks_tree.selection():
            self.locks_tree.selection_remove(*kids)
        else:
            self.locks_tree.selection_set(*kids)
        self._sync_locks_check_glyphs()

    def _on_locks_row_selected(self, _evt=None):
        if not HAVE_PIL:
            return
        sel = self.locks_tree.selection()
        if not sel:
            return
        iid = sel[0]
        name = getattr(self, "_locks_names", {}).get(iid)
        if not name:
            return
        belt_v = getattr(self, "_locks_belts", {}).get(iid) or ""
        own_cnt = getattr(self, "_locks_owncounts", {}).get(iid)
        img_url = getattr(self, "_locks_images", {}).get(iid)
        page_url = getattr(self, "_locks_pages", {}).get(iid)
        # Already showing this exact lock, with the same picture? Don't
        # re-fetch. Keyed on the lock ID (and image URL), NOT the name: the
        # catalog repeats names across belts, and those twins have different
        # belts, rarities and photos.
        key = (getattr(self, "_locks_ids", {}).get(iid), img_url, page_url)
        if (key == getattr(self, "_locks_thumb_key", None)
                and getattr(self, "_locks_thumb_ref", None) is not None):
            return
        self._locks_thumb_key = key
        self._locks_thumb_current = name
        self._locks_thumb_ref = None
        self.locks_thumb_name.set(name)
        if str(key[0] or "").startswith(CUSTOM_ID_PREFIX):
            self.locks_thumb_belt.set("your own entry — not in the LPU catalog")
            self.locks_thumb_label.config(image="", text="no image")
            return
        belt_txt = f"{belt_v} belt" if belt_v else ""
        if own_cnt is not None:
            belt_txt += ("  \u00b7  " if belt_txt else "") \
                        + f"owned by {own_cnt} collector(s)"
        # second line: the rarity as stars (same scale as the Locks tab)
        stars = _rarity_stars(own_cnt) if own_cnt is not None else ""
        if stars:
            belt_txt += f"\nRarity: {stars}"
        self.locks_thumb_belt.set(belt_txt)
        self.locks_thumb_label.config(image="", text="loading…")
        # cached image URL first, else pull from the lock's LPU page
        if img_url:
            threading.Thread(target=self._fetch_locks_thumb,
                             args=(img_url, name), daemon=True).start()
        elif page_url:
            threading.Thread(target=self._lazy_locks_image,
                             args=(page_url, name), daemon=True).start()
        else:
            self.locks_thumb_label.config(image="", text="no image")

    def _lazy_locks_image(self, page_url, name):
        img = fetch_lock_image(page_url, lambda s: self.q.put(("status", s)))
        if img:
            self._fetch_locks_thumb(img, name)
        else:
            self.q.put(("locks_thumb", (name, None)))

    @staticmethod
    def _cached_image_path(url):
        """Return the on-disk cache path for an image URL, downloading it first
        if needed. The download is ATOMIC (temp file + os.replace) so a crash
        or disk-full mid-write can never leave a truncated file that would then
        poison this image forever (Image.open failing on every later view). A
        pre-existing file that won't open is treated as corrupt and re-fetched
        once."""
        fn = os.path.join(IMG_DIR, re.sub(r"[^A-Za-z0-9.]", "_", url)[-80:])

        def _download():
            r = requests.get(url, timeout=30,
                             headers={"User-Agent": "LockHunter/1.0"})
            r.raise_for_status()
            tmp = fn + ".part"
            with open(tmp, "wb") as f:
                f.write(r.content)
            os.replace(tmp, fn)    # atomic: fn is either old, or fully new

        if not os.path.exists(fn):
            _download()
        else:
            # Guard against an already-poisoned (truncated) cache file from an
            # older build: if it won't open, drop it and fetch a clean copy.
            try:
                with Image.open(fn) as _probe:
                    _probe.verify()
            except Exception:
                try:
                    os.remove(fn)
                except OSError:
                    pass
                _download()
        return fn

    def _fetch_locks_thumb(self, url, name):
        try:
            fn = self._cached_image_path(url)
            img = Image.open(fn)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGBA", img.size, (15, 19, 23, 255))  # C_FIELD
                img = Image.alpha_composite(bg, img).convert("RGB")
            else:
                img = img.convert("RGB")
            img.thumbnail((296, 296), Image.LANCZOS)
            self.q.put(("locks_thumb", (name, img)))
        except Exception as ex:
            self.q.put(("locks_thumb", (name, None)))
            self.q.put(("status", f"Thumbnail failed: {ex}"))

    def _locks_context_menu(self, evt):
        # select the row under the cursor, then show a right-click menu.
        # A right-click INSIDE an existing multi-selection keeps it (so
        # "Hunt the selected locks" works on Ctrl/Shift-picked rows); a
        # right-click elsewhere selects just that row, as before.
        iid = self.locks_tree.identify_row(evt.y)
        if not iid:
            return
        if iid not in self.locks_tree.selection():
            # Right-clicking outside the picks collapses them to this one row
            # (standard behaviour) — but say so, because silently turning 43
            # picks into 1 is exactly how a big hunt shrinks to nothing.
            dropped = len(self.locks_tree.selection())
            self.locks_tree.selection_set(iid)
            if dropped > 1:
                self.status.set(
                    f"Dropped your {dropped} picked locks — you right-clicked "
                    f"a row outside them. This menu now applies to this lock "
                    f"only.")
        name = getattr(self, "_locks_names", {}).get(iid)
        if not name:
            return
        menu = tk.Menu(self, tearoff=0, bg=self.C_PANEL2, fg=self.C_TEXT,
                       activebackground=self.C_ACCENT, activeforeground="#20140a",
                       bd=0)
        menu.add_command(label=f"Search for “{name}”",
                         command=lambda: self._search_lock_from_locks_tab(name))
        sel = self.locks_tree.selection()
        n_sel = len(sel)
        if n_sel > 1 and not getattr(self, "_wishlist_hunt_running", False):
            menu.add_command(label=f"Hunt the {n_sel} selected locks",
                             command=self._start_batch_hunt)
        # Priority toggle. Already-all-priority selections offer to remove;
        # anything else offers to mark (which also tidies a mixed selection
        # into all-priority).
        ids = [i for i in (getattr(self, "_locks_ids", {}).get(x) for x in sel)
               if i]
        if ids:
            pri = priority_lock_ids()
            all_pri = all(i in pri for i in ids)
            n_custom = sum(1 for i in ids if i.startswith(CUSTOM_ID_PREFIX))
            what = "lock" if len(ids) == 1 else f"{len(ids)} locks"
            menu.add_separator()
            if all_pri:
                lab = f"★  Remove {what} from priorities"
                if n_custom:
                    # a hand-added lock exists ONLY as a priority, so removing
                    # it deletes it — say so, and say HOW MANY
                    lab += (" (deletes your own entry)" if n_custom == 1
                            else f" (deletes {n_custom} of your own entries)")
                menu.add_command(
                    label=lab,
                    command=lambda v=ids: self._set_priority(v, False))
            else:
                menu.add_command(label=f"★  Mark {what} as priority",
                                 command=lambda v=ids: self._set_priority(v, True))
        # only real catalog locks have an LPU page
        if not all(str(i).startswith(CUSTOM_ID_PREFIX) for i in ids) or not ids:
            menu.add_command(label="Open LPU page",
                             command=lambda: self._locks_open_page(None))
        try:
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            menu.grab_release()

    def _set_priority(self, lock_ids, on):
        """Right-click handler: mark/unmark priority locks, then repaint the
        Locks tab and the results (priority rows are blue and float to the
        top of the results table)."""
        n = set_priority_locks(lock_ids, on)
        self._priority_names = None          # invalidate the results cache
        self._refresh_locks_table()
        self._refresh_table()
        if n is None:
            self.status.set("Couldn't save that — the database didn't accept "
                            "the change. See the log.")
            messagebox.showerror(
                "Lock Hunter",
                "Couldn't update your priority locks — the database refused "
                "the write.\n\nNothing was changed. If Lock Hunter is open in "
                "another window, close it and try again.")
            return
        # Report what CHANGED, with no arithmetic against what was asked for:
        # a mark can expand to a same-named twin, so "asked minus changed" is
        # not "how many were already priorities".
        if n:
            self.status.set(f"{n} lock(s) added to your priorities." if on
                            else f"{n} lock(s) removed from your priorities.")
        else:
            self.status.set("Those were already priorities." if on
                            else "None of those were priorities.")

    def _add_custom_priority(self):
        """'Add to priority' next to the Find box: put a lock that isn't in
        the LPU catalog onto the priority list so it gets hunted too."""
        typed = self.custom_lock_var.get().strip()
        outcome, detail = add_custom_lock(typed)
        if outcome is None:
            messagebox.showerror(
                "Lock Hunter",
                "Couldn't save that lock — the database refused the write.\n\n"
                "Nothing was changed.")
            return
        if outcome == "empty":
            self.status.set("Type a lock name first, then click "
                            "“Add to priority”.")
            return
        if outcome == "catalog":
            # it IS an LPU lock — prioritise the real thing rather than
            # creating a look-alike that would never match its photo or rarity
            ids = catalog_ids_for_name(detail)
            if not ids:
                # NEVER fall through to the "added" message: nothing is stored
                self.status.set(
                    f"Couldn't add “{detail}” — it's in the LPU catalog but "
                    f"the database wouldn't give me its entry. Try again.")
                return
            self.custom_lock_var.set("")
            self._set_priority(ids, True)
            self.status.set(
                f"“{detail}” is in the LPU catalog — added the real lock "
                f"to your priorities.")
            return
        self._priority_names = None
        self.custom_lock_var.set("")
        self._refresh_locks_table()
        self._refresh_table()
        if outcome == "exists":
            self.status.set(f"“{detail}” is already on your priority list.")
        else:
            self.status.set(
                f"Added “{detail}” to your priorities. It isn't in the LPU "
                f"catalog, so it only shows under “Show: My priorities”.")

    def _priority_name_set(self):
        """Folded names of priority locks, cached between refreshes because
        _refresh_table runs on every filter keystroke. A read failure is NOT
        cached — otherwise one hiccup during startup would silently switch the
        blue highlighting off for the rest of the session."""
        names = getattr(self, "_priority_names", None)
        if names is None:
            names = priority_lock_names()
            if names is None:
                return set()          # couldn't read; try again next refresh
            self._priority_names = names
        return names

    def _debounced_refresh_table(self, delay=250):
        """Coalesce rapid refresh requests (typing in the Filter box, a hunt
        posting one 'refresh_table' per lock) into a single redraw."""
        after_id = getattr(self, "_refresh_after", None)
        if after_id:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
        def _go():
            self._refresh_after = None
            self._refresh_table()
        self._refresh_after = self.after(delay, _go)

    def _toggle_lock_filter(self):
        """'Lock results only' is now a reversible DISPLAY filter (like 'ships
        to me'): every token-matching result is stored during a scan, and this
        just hides/shows the non-lock ones. Toggle any time, before or after a
        scan — no re-search.

        NOT remembered between sessions on purpose: every launch starts with
        lock-only filtering ON (see _build_search_tab). Until v7.0.2 this
        wrote cfg["lock_only"], which nothing ever read back — a dead key
        that made the setting look persistent."""
        self._refresh_table()

    def _toggle_pickup(self):
        """'Exclude pickup / meetup-only' is now a reversible DISPLAY filter:
        pickup-only rows are stored during a scan and this hides/shows them.
        Toggle any time, before or after a scan — no re-search."""
        self.cfg["exclude_pickup"] = bool(self.pickup_var.get())
        save_cfg(self.cfg)
        self._refresh_table()

    def _toggle_hide_old(self):
        """'Hide listings older than 6 months' — reversible DISPLAY filter.
        A row is hidden only when its source published a posted date more than
        6 months ago; rows with no known date (most, incl. eBay) always show.
        Toggle any time, before or after a scan — no re-search."""
        self.cfg["hide_old"] = bool(self.hide_old_var.get())
        save_cfg(self.cfg)
        self._refresh_table()

    def _broken_site_cache(self):
        """Sites currently flagged as not responding. Cached for a few
        seconds because _refresh_table runs on every filter keystroke and
        this is a database round-trip."""
        now = time.time()
        cached = getattr(self, "_broken_cache", None)
        if cached and now - cached[0] < 5.0:
            return cached[1]
        try:
            broken = broken_sites()
        except Exception:
            broken = {}
        self._broken_cache = (now, broken)
        return broken

    def _rebuild_site_menu(self, choices, broken):
        """(Re)draw the Site dropdown. Marketplaces that have stopped
        responding are listed in RED with a plain-language suffix, so the
        state is discoverable exactly where you'd go looking for the site."""
        state = (tuple(choices), tuple(sorted(broken)))
        if state == getattr(self, "_site_menu_state", None):
            return                      # nothing changed — don't churn the menu
        self._site_menu_state = state
        m = self.site_filter_menu
        m.delete(0, "end")

        def pick(v):
            self.site_filter_var.set(v)
            self._refresh_table()

        for c in choices:
            if c in broken:
                m.add_command(label=f"{c}  —  not responding",
                              foreground=self.C_BAD,
                              activeforeground=self.C_BAD,
                              command=lambda v=c: pick(v))
            else:
                m.add_command(label=c, command=lambda v=c: pick(v))

    def _warn_broken_sites(self):
        """After a search, tell the user ONCE about any marketplace that has
        stopped returning anything while the others keep delivering — the
        signature of a site changing its page layout. Silent from then on;
        the Site dropdown keeps showing it in red until it recovers."""
        self._broken_cache = None       # health was just written; don't let
        #                                 the 5s cache show stale colours
        try:
            fresh = take_newly_broken_sites()
        except Exception:
            return
        if not fresh:
            return
        self._refresh_table()           # repaint the dropdown BEFORE the
        #                                 dialog claims the site is red
        shown = fresh[:8]
        names = "\n".join(f"    •  {s}" for s in shown)
        if len(fresh) > len(shown):
            names += f"\n    …and {len(fresh) - len(shown)} more"
        plural = "sites have" if len(fresh) > 1 else "site has"
        messagebox.showwarning(
            "Marketplace not responding",
            f"{len(fresh)} {plural} come back empty from the last "
            f"{_HEALTH_ZERO_STREAK} full wishlist sweeps, while the other "
            f"sites kept finding listings:\n\n{names}\n\n"
            "That usually means the site changed its page layout and Lock "
            "Hunter can no longer read its results — not that you did "
            "anything wrong. Every other site is unaffected.\n\n"
            "It stays red in the Site dropdown until it works again, and "
            "clears itself the moment it does. You won't see this message "
            "again unless it recovers and then breaks a second time.")

    def _display_title(self, title):
        """The Title cell for one row: the cached English translation when
        'Translate titles' is on and available, else the glossed original.
        Leaked CSS fragments are stripped either way, so rows stored by older
        builds render their real title instead of stylesheet junk."""
        tv = getattr(self, "translate_var", None)
        if tv is not None and tv.get():
            tr = _TRANSLATE_CACHE.get(title)
            if tr:
                return _strip_css_junk(tr)
        return _glossed_title(_strip_css_junk(title))

    def _maybe_translate_async(self):
        """Fetch translations for the visible untranslated foreign titles, in
        one background thread. Skipped while a scan/hunt is filling the table
        (one batch at the end covers everything) or while a fetch is already
        running. Failures are silent — the glossary display stands in."""
        if not self.translate_var.get():
            return
        if getattr(self, "_translating", False):
            return
        if getattr(self, "_wishlist_hunt_running", False):
            return
        try:
            if self.scan_overlay.winfo_ismapped():
                return               # mid-scan: wait for the final refresh
        except Exception:
            pass
        titles = [t for t in getattr(self, "_visible_titles", [])
                  if t not in _TRANSLATE_CACHE and t not in _TRANSLATE_FAILED
                  and _needs_translation(t)]
        if not titles:
            return
        titles = titles[:80]
        self._translating = True
        gen = getattr(self, "_translate_gen", 0)

        def worker():
            try:
                got = translate_titles_free(titles)
                # Only apply if the target language hasn't changed mid-fetch: a
                # country switch bumps _translate_gen and clears the caches, so
                # results fetched for the OLD language must be discarded (the
                # cache is keyed by title only and would otherwise serve
                # stale-language text). The follow-up refresh re-translates.
                if getattr(self, "_translate_gen", 0) == gen:
                    _TRANSLATE_CACHE.update(got)
                    for t in titles:
                        if t not in got:
                            _TRANSLATE_FAILED.add(t)
                if got:
                    self.q.put(("status", log(
                        f"Translated {len(got)} title(s).")))
                else:
                    self.q.put(("status", log(
                        "Translation service unreachable — showing the "
                        "glossary instead.")))
            finally:
                self._translating = False
                self.q.put(("refresh_table", None))
        try:
            threading.Thread(target=worker, daemon=True).start()
        except Exception:
            self._translating = False   # spawn failed — never wedge the flag

    def _fb_rate_check(self):
        """Rolling-window Facebook rate limit. Returns (allowed, wait_minutes,
        used_this_hour). At most _FB_MAX_PER_HOUR Facebook sweeps per
        _FB_WINDOW_MIN minutes; timestamps live in cfg so the limit survives
        an app restart. Prunes expired entries as a side effect."""
        import time
        now = time.time()
        win = _FB_WINDOW_MIN * 60
        times = [t for t in self.cfg.get("fb_search_times", [])
                 if isinstance(t, (int, float)) and now - t < win]
        if len(times) != len(self.cfg.get("fb_search_times", [])):
            self.cfg["fb_search_times"] = times
            save_cfg(self.cfg)
        if len(times) >= _FB_MAX_PER_HOUR:
            wait = int((min(times) + win - now) // 60) + 1
            return False, max(1, wait), len(times)
        return True, 0, len(times)

    def _fb_rate_record(self):
        """Record that a Facebook sweep is being run now (persisted).
        Returns how many sweeps the rolling window now holds."""
        import time
        now = time.time()
        win = _FB_WINDOW_MIN * 60
        times = [t for t in self.cfg.get("fb_search_times", [])
                 if isinstance(t, (int, float)) and now - t < win]
        times.append(now)
        self.cfg["fb_search_times"] = times
        save_cfg(self.cfg)
        return len(times)

    def _fb_gate_for_search(self):
        """Decide whether THIS search runs the Facebook sweep, enforcing the
        hourly cap. Returns True to include Facebook.

        Ferf's spec (6.1.0 follow-up): once the {_FB_MAX_PER_HOUR}/hour limit
        is reached, the Facebook checkbox unticks ITSELF instead of nagging —
        the search that just used the last slot still runs WITH Facebook, the
        box clears for the next ones, and re-ticking it later is silent (the
        explainer shows once per program run, see _toggle_fb_search).
        A blocked attempt (box re-ticked while still over the limit) says so
        once in a dialog and unticks the box again."""
        if not bool(self.fb_var.get()):
            return False
        allowed, wait, used = self._fb_rate_check()
        if not allowed:
            self.fb_var.set(False)
            messagebox.showinfo(
                "Facebook search limit reached",
                f"To stay within Facebook's limits, Lock Hunter runs at "
                f"most {_FB_MAX_PER_HOUR} Facebook Marketplace searches "
                f"per hour.\n\nYou've used {used}. The next one is "
                f"available in about {wait} minute(s), and the Facebook "
                f"box has been unticked — tick it again then.\n\nThis "
                f"search runs WITHOUT Facebook Marketplace — everything "
                f"else (eBay, marketplaces, Lock Bazaar) runs as normal.")
            return False
        if self._fb_rate_record() >= _FB_MAX_PER_HOUR:
            # this search consumed the last slot of the hour: it still runs
            # WITH Facebook, but the box clears so the next searches don't
            # bump into the wall (status note, no popup).
            self.fb_var.set(False)
            try:
                self.status.set(
                    f"Facebook limit ({_FB_MAX_PER_HOUR}/hour) reached — "
                    "this search includes Facebook, the box is now unticked; "
                    "tick it again when the hour rolls over.")
            except Exception:
                pass
        return True

    def _on_country_changed(self, _event=None):
        name = self.country_var.get()
        if name == "(not set)":
            name = ""
        _set_shipto_country(name)     # also re-points title translation
        # Invalidate any in-flight translation: its results are in the OLD
        # language now, so bump the generation and the worker discards them
        # (the caches were already dropped inside _set_translate_target); the
        # refresh below then re-translates the visible titles into the new one.
        self._translate_gen = getattr(self, "_translate_gen", 0) + 1
        self.cfg["user_country"] = name
        save_cfg(self.cfg)
        self._apply_shipto_state()
        # the target language may have changed (caches were dropped in
        # _set_translate_target): re-render so titles re-translate into it.
        try:
            self._refresh_table()
        except Exception:
            pass
        self.status.set(
            f"Country set to {name}: eBay API results now filter to listings "
            "that deliver there." if name else "Country cleared.")

    def _toggle_shipto(self):
        """The 'ships to me' box is a reversible DISPLAY filter now. Turning it
        ON hides eBay rows already known not to ship here and kicks a
        background probe to classify the rest; turning it OFF just shows
        everything again. Works before OR after a scan, as often as you like."""
        on = bool(self.shipto_var.get())
        self.cfg["shipto_only"] = on
        save_cfg(self.cfg)
        self._refresh_table()          # instant: hide/show what we already know
        if on:
            if not _SHIPTO["name"]:
                self.status.set(
                    "Pick your country (top of the Search tab) first — the "
                    "ship-to filter needs to know where you are.")
            else:
                self._kick_shipto_probe()   # classify the not-yet-checked rows

    def _apply_shipto_state(self):
        """The per-listing check needs a country to check against. With no
        country the filter is disabled and forced off (and any rows it was
        hiding are shown again)."""
        has = bool(_SHIPTO["name"])
        try:
            self.shipto_check.config(state=("normal" if has else "disabled"))
        except Exception:
            pass
        if not has and self.shipto_var.get():
            self.shipto_var.set(False)
            try:
                self._refresh_table()
            except Exception:
                pass

    def _toggle_fb_search(self):
        """Ticking 'Also search Facebook Marketplace' turns on the optional
        Facebook sweep. It's public-listings only (no login, nothing stored),
        but slower and best-effort, so confirm before enabling. The
        explainer pops up only the FIRST time the box is ticked in a program
        run (Ferf's spec) — re-ticking later in the same session is silent.
        Unticking is always fine."""
        if not self.fb_var.get():
            return
        if getattr(self, "_fb_prompt_shown", False):
            return   # already explained this run — no repeat popup
        self._fb_prompt_shown = True
        ok = messagebox.askyesno(
            "Also search Facebook Marketplace?",
            "This also searches Facebook Marketplace across about 10 country "
            "markets for the single lock you search.\n\n"
            "It reads only PUBLIC listings — no Facebook login, and nothing "
            "about your account is used or stored.\n\n"
            "Two things to expect: it's SLOWER (Facebook is queried one "
            "market at a time to stay polite, so it adds up to a minute), and "
            "because Facebook has no real search feature for other apps, it "
            "can occasionally return nothing when Facebook changes their "
            "site.\n\nTo stay within Facebook's limits, this is capped at "
            f"{_FB_MAX_PER_HOUR} Facebook searches per hour (your other "
            "searches are unaffected).\n\nTurn on Facebook Marketplace "
            "search?")
        if not ok:
            self.fb_var.set(False)

    def _toggle_ai_search(self):
        """Ticking 'Also use AI web search' turns on the optional paid AI
        pass. With no key saved, open the key-entry dialog (which explains
        what this is, that it's optional, and that it costs money). With a
        key already saved, just confirm the cost. Unticking is always free
        and needs no confirmation."""
        if not self.ai_var.get():
            return
        if not self.cfg.get("api_key"):
            self._ai_key_dialog()
            return
        ok = messagebox.askyesno(
            "Use AI web search?",
            "AI web search is OPTIONAL — the normal search (eBay, ~46 "
            "marketplaces, Facebook, Lock Bazaar) is free and already runs "
            "without it.\n\n"
            "Turning this on ALSO asks Anthropic's Claude to web-search each "
            "lock. That can surface extra listings the built-in sites miss, "
            "but it spends your own Anthropic API credit — a full search "
            "typically costs SEVERAL US DOLLARS.\n\n"
            "Enable AI web search?")
        if not ok:
            self.ai_var.set(False)

    # ---------- walled-sites companion extension (Option 2) ----------
    def _bridge_token(self):
        """The shared pairing secret, created once and kept in cfg."""
        tok = self.cfg.get("walled_ext_token")
        if not tok:
            tok = os.urandom(16).hex()          # 128-bit
            self.cfg["walled_ext_token"] = tok
            save_cfg(self.cfg)
        return tok

    def _bridge_start(self):
        """Bring up the loopback bridge (idempotent). Returns True on success."""
        if getattr(self, "_bridge", None) is not None:
            return True
        try:
            br = _WalledBridge(self._bridge_token(),
                               on_results=self._bridge_results,
                               on_captcha=self._bridge_captcha,
                               version=VERSION)
            br.start()
            self._bridge = br
            log(f"Walled-sites bridge listening on 127.0.0.1:{br.port}")
            return True
        except Exception as ex:
            self._bridge = None
            log(f"Walled-sites bridge could not start: {ex}")
            return False

    def _bridge_stop(self):
        br = getattr(self, "_bridge", None)
        self._bridge = None
        if br is not None:
            br.stop()

    def _bridge_connected(self):
        br = getattr(self, "_bridge", None)
        return bool(br and br.connected())

    # ---------- phone companion (LAN live-search server) ----------
    def _phone_token(self):
        """Shared pairing secret for the phone link (own key, never the
        extension's). Created once, kept in cfg."""
        tok = self.cfg.get("phone_token")
        if not tok:
            tok = os.urandom(16).hex()
            self.cfg["phone_token"] = tok
            save_cfg(self.cfg)
        return tok

    def _phone_profile(self):
        return {"url": str(self.cfg.get("profile_url") or ""),
                "uid": str(self.cfg.get("profile_uid") or "")}

    def _phone_page_bytes(self):
        """The companion HTML to serve. Looks for lockhunter_phone.html then
        index.html next to the app / in the bundle. Empty if not found (the
        server then serves a helpful 503 rather than a blank page)."""
        for name in ("lockhunter_phone.html", "index.html"):
            try:
                p = resource_path(name)
                if p and os.path.exists(p):
                    with open(p, "rb") as f:
                        return f.read()
            except Exception:
                pass
        return b""

    def _phone_start(self):
        """Bring up the LAN phone server (idempotent). True on success."""
        if getattr(self, "_phone", None) is not None:
            return True
        try:
            srv = _PhoneServer(self._phone_token(),
                               page_bytes=self._phone_page_bytes(),
                               version=VERSION, profile=self._phone_profile(),
                               run_search=_run_phone_search,
                               get_priority=_phone_priority_list,
                               get_wishlist=_phone_wishlist_list,
                               get_hidden=_phone_hidden_urls,
                               get_medians=_phone_medians,
                               get_rarity=_phone_rarity,
                               get_baseline=_wl_load_seen,
                               record_results=_phone_record_results,
                               hide_url=_phone_hide_url,
                               get_collection=_phone_collection,
                               fetch_profile=_phone_fetch_profile)
            srv.start()
            self._phone = srv
            ip = _lan_ip()
            self._phone_ip = ip
            log(f"Phone server listening on {ip or '0.0.0.0'}:{srv.port}")
            # best-effort .local advertisement — numeric IP is the primary path
            self._phone_mdns = None
            try:
                if ip:
                    md = _MDNSResponder("lockhunter", ip)
                    if md.start():
                        self._phone_mdns = md
            except Exception:
                self._phone_mdns = None
            return True
        except Exception as ex:
            self._phone = None
            log(f"Phone server could not start: {ex}")
            return False

    def _phone_stop(self):
        srv = getattr(self, "_phone", None)
        self._phone = None
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                pass
        md = getattr(self, "_phone_mdns", None)
        self._phone_mdns = None
        if md is not None:
            try:
                md.stop()
            except Exception:
                pass

    def _phone_connected(self):
        srv = getattr(self, "_phone", None)
        return bool(srv and srv.connected())

    def _phone_refresh_profile(self):
        """Keep the running server's advertised profile in sync after a
        profile re-sync. No-op when the server isn't running."""
        srv = getattr(self, "_phone", None)
        if srv is not None:
            try:
                srv.set_profile(self._phone_profile())
            except Exception:
                pass

    def _toggle_phone(self):
        on = bool(self.phone_var.get())
        self.cfg["phone_enabled"] = on
        save_cfg(self.cfg)
        if on:
            if not self._phone_start():
                messagebox.showwarning(
                    "Phone link",
                    "Couldn't open the phone connection — every LAN port it "
                    "uses is busy.\n\nClose any other copy of Lock Hunter and "
                    "try again.")
                self.phone_var.set(False)
                self.cfg["phone_enabled"] = False
                save_cfg(self.cfg)
                self._update_phone_status()
                return
            self._phone_setup_dialog(first=True)
        else:
            self._phone_stop()
        self._update_phone_status()

    def _update_phone_status(self):
        lbl = getattr(self, "phone_status_lbl", None)
        if lbl is None:
            return
        try:
            if not self.phone_var.get():
                lbl.config(text="(off)", fg=self.C_MUTE)
            elif self._phone_connected():
                lbl.config(text="\u25cf phone connected", fg=self.C_DEAL)
            else:
                lbl.config(text="\u25cb waiting for phone\u2026", fg=self.C_MUTE)
        except Exception:
            pass

    def _phone_status_poll(self):
        try:
            self._update_phone_status()
        finally:
            self.after(2000, self._phone_status_poll)

    def _phone_selftest(self, set_result):
        """Fetch our own /api/hello over the LAN IP — the exact request the
        phone makes — so a firewall/profile block shows up here as a clear
        failure instead of a silent one on the phone. The blocking fetch runs
        on a worker thread that writes ONLY a plain dict; a main-thread
        self.after poll (armed below on the UI thread, since this is called
        from a button command) reads it and updates the label. No Tk is touched
        off the UI thread, matching the rest of the app."""
        holder = {"done": False, "ok": False, "msg": ""}

        def work():
            srv = getattr(self, "_phone", None)
            if not srv:
                holder.update(done=True, ok=False, msg="server not running")
                return
            ip = getattr(self, "_phone_ip", "") or _lan_ip()
            ok, msg = False, ""
            try:
                import urllib.request
                url = (f"http://{ip or '127.0.0.1'}:{srv.port}"
                       f"/api/hello?token={self._phone_token()}")
                with urllib.request.urlopen(url, timeout=4) as r:
                    ok = (getattr(r, 'status', 200) == 200)
                    msg = (f"reachable at {ip or '127.0.0.1'}:{srv.port}"
                           if ok else f"HTTP {getattr(r, 'status', '?')}")
            except Exception as ex:
                ok, msg = False, str(ex)
            holder.update(done=True, ok=ok, msg=msg)

        threading.Thread(target=work, daemon=True).start()

        def poll():
            if holder["done"]:
                set_result(holder["ok"], holder["msg"])
            else:
                self.after(200, poll)
        self.after(200, poll)

    def _phone_setup_dialog(self, first=False):
        """Setup / pairing window: the address to open on the phone, the
        pairing code, and a one-click reachability self-test."""
        srv = getattr(self, "_phone", None)
        port = srv.port if srv else _PhoneServer.PORTS[0]
        ip = getattr(self, "_phone_ip", "") or _lan_ip() or "<your-PC-IP>"
        token = self._phone_token()
        url_ip = f"http://{ip}:{port}/#t={token}"
        url_local = f"http://lockhunter.local:{port}/#t={token}"
        win = tk.Toplevel(self)
        win.title("Phone link \u2014 live search from your phone")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(frm, text="Search from your phone, over your home Wi-Fi",
                 bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        steps = (
            "Your phone and this PC must be on the SAME Wi-Fi, and Lock Hunter "
            "must be open here.\n\n"
            "1.  On your iPhone, open Safari and go to the address below.\n"
            "2.  Share \u2192 Add to Home Screen (so it opens like an app).\n"
            "3.  If it asks for a pairing code, enter the code below.\n\n"
            "A Search tab appears in the phone app; it runs an eBay + "
            "marketplaces search here and shows the results. The first time, "
            "Windows may ask to allow Lock Hunter on Private networks \u2014 "
            "click Allow.")
        tk.Label(frm, text=steps, bg=self.C_BG, fg=self.C_TEXT,
                 font=("Segoe UI", 10), justify="left", wraplength=560).pack(
            anchor="w", pady=(8, 12))

        def _labeled_copy(parent, caption, value):
            row = tk.Frame(parent, bg=self.C_BG)
            row.pack(fill="x", pady=(2, 4))
            tk.Label(row, text=caption, bg=self.C_BG, fg=self.C_MUTE,
                     width=14, anchor="w", font=("Segoe UI", 9)).pack(side="left")
            ent = tk.Entry(row, width=44, font=("Consolas", 10),
                           readonlybackground=self.C_FIELD, fg=self.C_TEXT,
                           relief="flat")
            ent.insert(0, value)
            ent.config(state="readonly")
            ent.pack(side="left", padx=(6, 6))

            def _copy(v=value):
                try:
                    self.clipboard_clear()
                    self.clipboard_append(v)
                    self.status.set("Copied to the clipboard.")
                except Exception:
                    pass
            FlatButton(row, "Copy", command=_copy, kind="outline").pack(side="left")

        _labeled_copy(frm, "Address:", url_ip)
        _labeled_copy(frm, "or (name):", url_local)
        _labeled_copy(frm, "Pairing code:", token)

        test_row = tk.Frame(frm, bg=self.C_BG)
        test_row.pack(fill="x", pady=(10, 0))
        result_lbl = tk.Label(test_row, text="", bg=self.C_BG, fg=self.C_MUTE,
                              font=("Segoe UI", 9))

        def _set_result(ok, msg):
            try:
                result_lbl.config(
                    text=("\u2713 " if ok else "\u2717 ") + str(msg),
                    fg=(self.C_DEAL if ok else self.C_BAD))
            except Exception:
                pass

        def _do_test():
            result_lbl.config(text="testing\u2026", fg=self.C_MUTE)
            self._phone_selftest(_set_result)
        FlatButton(test_row, "Test connection", command=_do_test,
                   kind="outline").pack(side="left")
        result_lbl.pack(side="left", padx=(10, 0))

        tk.Label(frm,
                 text=(f"Only your Wi-Fi can reach this (port {port}), and the "
                       "pairing code keeps other devices out. Turn the checkbox "
                       "off any time to stop the server."),
                 bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 9),
                 justify="left", wraplength=560).pack(anchor="w", pady=(12, 0))
        FlatButton(frm, "Close", command=win.destroy, kind="primary").pack(
            anchor="e", pady=(14, 0))
        try:
            win.grab_set()
        except Exception:
            pass

    # ---------- photo scrub (generic no-name sweep -> photo gallery) ----------
    def _scrub_saved_sites(self):
        """The remembered site selection (cfg scrub_sites), filtered to the
        current roster; missing or fully-stale cfg means ALL sites."""
        names = [s["site"] for s in _SCRUB_SITES]
        saved = [n for n in (self.cfg.get("scrub_sites") or names)
                 if n in names]
        return saved or names

    def _scrub_site_dialog(self, action="Start scrub"):
        """Modal site picker (v6.8.0, per Ferf: sweeps were too long and too
        full). Every site the scrubber knows, each with a checkbox, plus
        Select all. Returns the chosen site-name list, or None on cancel.
        The saved selection pre-checks the boxes; the OK button greys out
        while nothing is ticked."""
        names = [s["site"] for s in _SCRUB_SITES]
        saved = set(self._scrub_saved_sites())
        win = tk.Toplevel(self)
        win.title("Photo scrub \u2014 choose sites")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=14)
        tk.Label(frm, text="Which sites should this sweep check?",
                 bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(frm, text="Fewer sites = a faster sweep and a smaller "
                 "gallery (each site adds roughly 8\u201310 minutes). Your "
                 "choice is remembered \u2014 the nightly run uses it too.",
                 bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 9),
                 wraplength=440, justify="left").pack(anchor="w",
                                                      pady=(2, 8))
        out = {"sel": None}
        vars_ = {}
        all_var = tk.BooleanVar(master=win)

        def _mk_check(parent, text, var, cmd, fg, bold=False):
            return tk.Checkbutton(
                parent, text=text, variable=var, command=cmd,
                bg=self.C_BG, fg=fg, activebackground=self.C_BG,
                activeforeground=fg, selectcolor=self.C_PANEL,
                highlightthickness=0, anchor="w",
                font=("Segoe UI Semibold" if bold else "Segoe UI", 10))

        def _sync(*_a):
            all_var.set(all(v.get() for v in vars_.values()))
            ok.set_enabled(any(v.get() for v in vars_.values()))

        def _toggle_all():
            val = all_var.get()
            for v in vars_.values():
                v.set(val)
            _sync()

        grid = tk.Frame(frm, bg=self.C_BG)
        grid.pack(anchor="w", fill="x")
        _mk_check(grid, "Select all", all_var, _toggle_all,
                  self.C_ACCENT, bold=True).grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        per_col = 4
        for i, n in enumerate(names):
            v = tk.BooleanVar(master=win, value=(n in saved))
            vars_[n] = v
            _mk_check(grid, n, v, _sync, self.C_TEXT).grid(
                row=1 + i % per_col, column=i // per_col,
                sticky="w", padx=(0, 22))

        def _go():
            sel = [n for n in names if vars_[n].get()]
            if sel:
                out["sel"] = sel
                win.destroy()

        btns = tk.Frame(frm, bg=self.C_BG)
        btns.pack(anchor="e", pady=(12, 0), fill="x")
        FlatButton(btns, "Cancel", command=win.destroy,
                   kind="ghost").pack(side="right", padx=(8, 0))
        ok = FlatButton(btns, action, command=_go, kind="primary")
        ok.pack(side="right")
        _sync()
        try:
            win.grab_set()
        except Exception:
            pass
        win.wait_window()
        return out["sel"]

    def _scrub_now(self, from_timer=False):
        """Start a photo scrub in a worker thread. Guarded to one at a time;
        all UI feedback flows through the status queue + the 3s poll.
        Manual runs pick their sites in the chooser first (v6.8.0); the
        nightly timer NEVER shows a dialog \u2014 nobody is at the PC at
        02:30 \u2014 it uses the remembered selection."""
        if getattr(self, "_scrub_running", False):
            if not from_timer:
                messagebox.showinfo(
                    "Photo scrub", "A photo scrub is already running \u2014 "
                    "watch the status bar for progress.")
            return
        if from_timer:
            chosen = self._scrub_saved_sites()
        else:
            chosen = self._scrub_site_dialog("Start scrub")
            if not chosen:
                return                       # cancelled - no sweep
            self.cfg["scrub_sites"] = chosen
            save_cfg(self.cfg)
            # v7.0.2 (B11): the chooser is modal, but the Tk loop keeps
            # running underneath it - the 3 s timer could have fired the
            # nightly while it was open. Re-check before starting a second
            # worker on top of it.
            if getattr(self, "_scrub_running", False):
                messagebox.showinfo(
                    "Photo scrub", "The nightly photo scrub started while "
                    "the site chooser was open \u2014 watch the status bar "
                    "for its progress.")
                return
        # Set the flag last-resortable: if ANYTHING here raises before the
        # worker exists (a hand-edited config value, thread limits), the flag
        # must not stay stuck on - that would wedge the feature until
        # restart.
        self._scrub_running = True
        try:
            # v7.0.2 (B11): the "ran today" stamp is written when a run
            # STARTS. Stamping it at the finish (v6.x-v7.0.1) meant a
            # nightly set late in the evening whose 2-hour run crossed
            # midnight stamped the NEXT day and was skipped that night -
            # every other night only - and a manual evening run that ended
            # after midnight silently ate that night's nightly.
            self.cfg["scrub_last_date"] = datetime.date.today().isoformat()
            save_cfg(self.cfg)
            try:
                pages = int(self.cfg.get("scrub_pages") or 20) or 20
            except (TypeError, ValueError):
                pages = 20
            self._scrub_sites_run = [s for s in _SCRUB_SITES
                                     if s["site"] in chosen]
            n = len(self._scrub_sites_run)
            self.q.put(("status", log(
                f"Photo scrub started \u2014 {n} site(s), {pages} pages "
                f"per search, gently paced (roughly {max(8, n * 8)}\u2013"
                f"{max(10, n * 10)} minutes; progress shows here).")))
            threading.Thread(target=self._scrub_worker_run,
                             daemon=True).start()
        except Exception as ex:
            self._scrub_running = False
            self.q.put(("status", log(f"Photo scrub couldn't start: {ex}")))

    def _scrub_worker_run(self):
        """Background scrub run. NO Tk here \u2014 status via self.q only."""
        try:
            try:
                pages = int(self.cfg.get("scrub_pages") or 20) or 20
            except (TypeError, ValueError):
                pages = 20
            try:
                summary = run_photo_scrub(
                    status_cb=lambda s: self.q.put(("status", s)),
                    pages_per_query=pages,
                    purge_first=_scrub_should_purge(self.cfg),
                    sites=getattr(self, "_scrub_sites_run", None))
            finally:
                # v7.0.2 (B11): the gallery is rewritten even when the engine
                # raised - whatever WAS collected tonight is browsable
                try:
                    write_scrub_gallery()
                except Exception as ex:
                    self.q.put(("status", log(f"gallery write failed: {ex}")))
            errs = [f"{s} ({d['error']})" for s, d in
                    (summary.get("sites") or {}).items()
                    if isinstance(d, dict) and d.get("error")]
            if errs:
                self.q.put(("status", log(
                    "Scrub site error(s): " + " \u00b7 ".join(errs))))
            blocked = ("  \u00b7 blocked: "
                       + ", ".join(sorted(set(summary.get("blocked", []))))
                       if summary.get("blocked") else "")
            by = summary.get("sites") or {}
            parts = [f"{s} {d.get('new', 0)}"
                     + (f" ({d.get('priced', 0)} priced)"
                        if d.get("new") else "")
                     for s, d in by.items() if isinstance(d, dict)]
            if parts:
                self.q.put(("status", log(
                    "Scrub by site: " + " \u00b7 ".join(parts))))
            junk = summary.get("junk", 0)
            junk_txt = (f" \u00b7 {junk} non-lock(s) filtered out" if junk else "")
            self.q.put(("status", log(
                f"Photo scrub done: {summary.get('new', 0)} new listing(s) "
                f"across {summary.get('pages', 0)} page(s){junk_txt}"
                f"{blocked} \u2014 click \u201cOpen gallery\u201d to browse the photos.")))
        except Exception as ex:
            self.q.put(("status", log(f"Photo scrub failed: {ex}")))
        finally:
            try:
                # finish-stamp for the viewed-gallery purge rule: a gallery
                # open AFTER this moment makes the next run start fresh
                # (scrub_last_date is stamped at START now - see _scrub_now)
                self.cfg["scrub_finished_at"] = \
                    datetime.datetime.now().isoformat(timespec="seconds")
                save_cfg(self.cfg)
            except Exception:
                pass
            self._scrub_running = False

    def _scrub_timer_poll(self):
        """One self-perpetuating 3s poll (armed once at startup): refreshes
        the little status label and fires the nightly run when due. All Tk
        happens here on the UI thread."""
        try:
            lbl = getattr(self, "scrub_status_lbl", None)
            if lbl is not None:
                if getattr(self, "_scrub_running", False):
                    lbl.config(text="\u25cf scrubbing\u2026",
                               fg=self.C_ACCENT)
                elif (self.cfg.get("scrub_last_date")
                        == datetime.date.today().isoformat()):
                    lbl.config(text="ran today", fg=self.C_MUTE)
                else:
                    lbl.config(text="", fg=self.C_MUTE)
            if scrub_due(datetime.datetime.now(), self.cfg) \
                    and not getattr(self, "_scrub_running", False):
                self._scrub_now(from_timer=True)
        except Exception:
            pass
        finally:
            self.after(3000, self._scrub_timer_poll)

    def _toggle_scrub_nightly(self):
        on = bool(self.scrub_var.get())
        t = (self.scrub_time_var.get() or "").strip()
        if on and not _valid_scrub_time(t):
            messagebox.showwarning(
                "Photo scrub", "Enter the nightly time as HH:MM "
                "(24-hour), e.g. 02:30 \u2014 then tick the box again.")
            self.scrub_var.set(False)
            return
        if on:
            # v6.8.0: enabling the nightly picks its sites right here \u2014 the
            # 02:30 run itself never shows a dialog (nobody is at the PC).
            chosen = self._scrub_site_dialog("Save for nightly")
            if not chosen:
                self.scrub_var.set(False)    # cancelled \u2014 stays off
                return
            self.cfg["scrub_sites"] = chosen
        self.cfg["scrub_nightly"] = on
        if on:
            self.cfg["scrub_time"] = t
        save_cfg(self.cfg)

    def _scrub_time_edited(self, _e=None):
        """Entry <FocusOut>: keep only a valid HH:MM; else revert quietly."""
        t = (self.scrub_time_var.get() or "").strip()
        if _valid_scrub_time(t):
            self.cfg["scrub_time"] = t
            save_cfg(self.cfg)
        else:
            self.scrub_time_var.set(
                str(self.cfg.get("scrub_time", "02:30")))

    def _open_scrub_gallery(self):
        try:
            path = write_scrub_gallery()
            # Proper file URI: percent-encodes spaces/#/%, handles drive
            # letters AND UNC/redirected profiles (\\server\share\...),
            # which naive "file:///" + replace() mangles.
            from urllib.request import pathname2url
            open_url("file:" + pathname2url(path))
            # Mark the gallery as VIEWED: per Ferf's storage rule, the next
            # scrub (manual or nightly) wipes the old rows + thumbnails when
            # the gallery has been opened since the last run finished —
            # viewed results are disposable, unviewed ones are kept.
            self.cfg["scrub_opened_at"] = \
                datetime.datetime.now().isoformat(timespec="seconds")
            save_cfg(self.cfg)
        except Exception as ex:
            messagebox.showwarning(
                "Photo scrub", f"Couldn't open the gallery: {ex}")

    def _settings_dialog(self):
        """One place for the optional integrations — the AI-search API key,
        the LPU profile link, the walled-sites Chrome extension, and the
        phone link — moved off the search card to keep it clean (Ferf,
        v6.4.0; four sections since v6.2.7).

        v7.0.2 (B22): opens ONCE (a second "Settings…" click raises the open
        dialog instead of building a twin whose labels then fight over
        self.walled_status_lbl / phone_status_lbl); the AI-key line is
        refreshed after "Enter/Change API key"; and Tk grabs do not stack —
        every nested dialog (key prompt, Connect, the two Set up… windows)
        took the grab and RELEASED it on close, leaving Settings ungrabbed,
        so the main X could hide the app under an open Settings window —
        the grab is now handed back to Settings when a nested dialog ends."""
        prev = getattr(self, "_settings_win", None)
        try:
            if prev is not None and prev.winfo_exists():
                prev.deiconify()
                prev.lift()
                prev.focus_force()
                try:
                    prev.grab_set()
                except Exception:
                    pass
                return
        except Exception:
            pass
        win = tk.Toplevel(self)
        self._settings_win = win
        win.title("Settings")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(frm, text="Settings", bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w")

        def _regrab():
            try:
                if win.winfo_exists():
                    win.grab_set()
            except Exception:
                pass

        def _nested(fn):
            """Run a dialog-opening action; when it (or the window it
            opened) is gone, give the grab back to Settings."""
            def run(*_a):
                before = set(self.winfo_children())
                try:
                    fn()
                finally:
                    _refresh_ai_lbl()
                    new_tops = [w for w in self.winfo_children()
                                if w not in before
                                and isinstance(w, tk.Toplevel)]
                    live = []
                    for w in new_tops:
                        try:
                            if w.winfo_exists():
                                live.append(w)
                        except Exception:
                            pass
                    if not live:
                        _regrab()          # modal one — already closed
                    for w in live:         # non-modal (Set up… windows)
                        w.bind("<Destroy>",
                               lambda e, _w=w: (e.widget is _w) and _regrab(),
                               add="+")
            return run

        def _section(title, blurb):
            tk.Label(frm, text=title, bg=self.C_BG, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 11)).pack(
                anchor="w", pady=(14, 0))
            tk.Label(frm, text=blurb, bg=self.C_BG, fg=self.C_MUTE,
                     font=("Segoe UI", 9), justify="left",
                     wraplength=470).pack(anchor="w", pady=(1, 4))
            row = tk.Frame(frm, bg=self.C_BG)
            row.pack(fill="x")
            return row

        r1 = _section("AI web search",
                      "Optional: when 'Also use AI web search' is ticked, "
                      "Claude web-searches each single-lock search for extra "
                      "listings (hunts never use it). Uses your own "
                      "Anthropic API key.")
        _ai_lbl_var = tk.StringVar()

        def _refresh_ai_lbl():
            _has = bool((self.cfg.get("api_key") or "").strip())
            try:
                _ai_lbl_var.set("API key saved" if _has
                                else "no API key saved")
            except Exception:
                pass
        _refresh_ai_lbl()
        tk.Label(r1, textvariable=_ai_lbl_var,
                 bg=self.C_BG, fg=self.C_MUTE,
                 font=("Segoe UI", 10)).pack(side="left")
        FlatButton(r1, "Enter/Change API key",
                   command=_nested(lambda: self._prompt_api_key(force=True)),
                   kind="outline").pack(side="right")

        # v7.0.1: just the profile link — the service is read with Lock
        # Hunter's own token, so there is no key to manage any more.
        r1b = _section("LPU profile",
                       "Your lpubelts.com profile link — Lock Hunter reads "
                       "your Owned/Wishlist from LPU's profile service with "
                       "it. Change it here if you connected the wrong one.")
        self._lpu_link_lbl = tk.Label(
            r1b, text=self._lpu_link_status(),
            bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 10))
        self._lpu_link_lbl.pack(side="left")
        FlatButton(r1b, "Connect/Change\u2026",
                   command=_nested(self._prompt_profile_link),
                   kind="outline").pack(side="right")

        r2 = _section("Walled sites \u2014 Chrome extension",
                      "Searches Leboncoin, Etsy, Allegro, DoneDeal, Gumtree "
                      "AU and Skelbiu in your real Chrome via the companion "
                      "extension.")
        ttk.Checkbutton(r2, text="Search walled sites via my extension",
                        variable=self.walled_var,
                        command=_nested(self._toggle_walled_ext)
                        ).pack(side="left")
        self.walled_status_lbl = tk.Label(r2, text="(off)", bg=self.C_BG,
                                          fg=self.C_MUTE,
                                          font=("Segoe UI", 9))
        self.walled_status_lbl.pack(side="left", padx=(10, 10))
        _ws = tk.Label(r2, text="Set up\u2026", bg=self.C_BG,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2")
        _ws.pack(side="right")
        _ws.bind("<Button-1>", _nested(self._walled_setup_dialog))

        r3 = _section("Phone link",
                      "Lets the Lock Hunter phone page on your home Wi-Fi "
                      "run live eBay + marketplace searches on this PC.")
        ttk.Checkbutton(r3, text="Phone link on this Wi-Fi",
                        variable=self.phone_var,
                        command=_nested(self._toggle_phone)).pack(side="left")
        self.phone_status_lbl = tk.Label(r3, text="(off)", bg=self.C_BG,
                                         fg=self.C_MUTE,
                                         font=("Segoe UI", 9))
        self.phone_status_lbl.pack(side="left", padx=(10, 10))
        _ps = tk.Label(r3, text="Set up\u2026", bg=self.C_BG,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2")
        _ps.pack(side="right")
        _ps.bind("<Button-1>", _nested(self._phone_setup_dialog))

        def _close():
            # detach the status labels so the 2s polls go back to no-ops
            self.walled_status_lbl = None
            self.phone_status_lbl = None
            self._settings_win = None
            try:
                win.destroy()
            except Exception:
                pass
        win.protocol("WM_DELETE_WINDOW", _close)
        FlatButton(frm, "Close", command=_close, kind="primary").pack(
            anchor="e", pady=(16, 0))
        self._update_walled_status()
        self._update_phone_status()
        try:
            win.grab_set()
        except Exception:
            pass

    # ---------- minimize-to-tray: X hides; tray icon; right-click Exit -------
    def _tray_image(self):
        """PIL image for the tray icon: the real LPU asset when present, else
        a drawn amber padlock. None when PIL is unavailable."""
        try:
            from PIL import Image as _Img
        except Exception:
            return None
        for parts in (("assets", "lpu_icon.png"),
                      ("assets", "lpu_icon_256.png")):
            try:
                p = resource_path(*parts)
                if p and os.path.exists(p):
                    return _Img.open(p)
            except Exception:
                pass
        try:
            from PIL import ImageDraw
            im = _Img.new("RGB", (64, 64), (22, 26, 30))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle([14, 28, 50, 56], radius=6,
                                fill=(224, 162, 49))
            d.arc([20, 8, 44, 40], 180, 360, fill=(224, 162, 49), width=6)
            return im
        except Exception:
            return None

    def _tray_start(self, wait=True):
        """Create + show the tray icon (once per session). Returns True only
        when the icon is CONFIRMED visible — the window is never hidden on a
        maybe. Menu callbacks run on pystray's thread and only set a request
        flag; the 500ms Tk-side poll acts on it, so no Tk is ever touched off
        the UI thread.

        v6.2.8: called at LAUNCH too (wait=False), so the icon is in the tray
        from the moment the app opens, not only after the first X. On that
        path the visibility confirmation runs on the Tk timer instead of
        sleeping on the UI thread (see _tray_confirm_launch)."""
        icon = getattr(self, "_tray_icon", None)
        if icon is not None:
            if getattr(icon, "visible", False):
                if not wait:
                    return True
                # v6.2.11 (review B10a): on the X path never trust pystray's
                # flag alone — it only records that NIM_ADD was called. Ask
                # the shell (cheap) every time; a dead icon (pystray's loop
                # gone) is caught here too, and the X then closes instead of
                # hiding the window under nothing.
                if self._tray_probe(icon):
                    self._tray_confirmed = True
                    return True
                self._tray_fail("shell rejected the tray icon")
                return False
            if not wait:
                return False
            # created at launch, not yet confirmed: give it the same grace
            for _ in range(25):
                if getattr(icon, "visible", False):
                    if self._tray_probe(icon):
                        self._tray_confirmed = True
                        return True
                    self._tray_fail("shell rejected the tray icon")
                    return False
                time.sleep(0.1)
            self._tray_fail("tray icon never became visible")
            return False
        try:
            import pystray

            self._tray_reap_dead()   # v6.2.11: never build a 2nd icon over a stray one
            img = self._tray_image()
            if img is None:
                raise RuntimeError("no icon image (PIL missing?)")

            def _req_open(_icon, _item):
                self._tray_req = "open"

            def _req_exit(_icon, _item):
                self._tray_req = "exit"

            menu = pystray.Menu(
                pystray.MenuItem("Open Lock Hunter", _req_open, default=True),
                pystray.MenuItem("Exit", _req_exit))
            icon = pystray.Icon("LockHunter", img,
                                f"Lock Hunter v{VERSION}", menu)
            icon.run_detached()      # default setup flips .visible on-ready
            self._tray_icon = icon
            self._tray_confirmed = False
            if not wait:
                self._tray_confirm_tries = 0
                self.after(100, self._tray_confirm_launch)
                return False         # provisional — confirmed by the timer
            for _ in range(25):      # confirm it actually appeared (<=2.5s)
                if getattr(icon, "visible", False):
                    break
                time.sleep(0.1)
            if not getattr(icon, "visible", False):
                raise RuntimeError("tray icon never became visible")
            if not self._tray_probe(icon):
                raise RuntimeError("shell rejected the tray icon")
            self._tray_confirmed = True
            return True
        except Exception as ex:
            self._tray_fail(ex)
            return False

    def _tray_fail(self, ex):
        """Tray couldn't be shown: drop the icon and fall back to the classic
        X-closes-the-app behaviour.

        v6.2.11 (review B10/B11): the dropped icon is NOT forgotten — an
        icon that missed the 2.5 s confirmation can still come alive later
        (pystray's stop() is a no-op before its loop is ready), so it goes on
        the _tray_dead list and is taken down for real at exit / before the
        next icon is built. And as a safety net, if the window is hidden at
        this moment (an X handled just before a late probe failure) it is
        shown again — the window is never left hidden with no icon."""
        log(f"Tray unavailable ({ex}) — the X closes the app as before.")
        icon = getattr(self, "_tray_icon", None)
        self._tray_icon = None
        self._tray_confirmed = False
        if icon is not None:
            try:
                icon.visible = False      # synchronous NIM_DELETE
            except Exception:
                pass
            try:
                icon.stop()
            except Exception:
                pass
            self._tray_dead = list(getattr(self, "_tray_dead", []) or [])
            self._tray_dead.append(icon)
        try:
            if self.state() == "withdrawn":
                self.deiconify()
                self.lift()
        except Exception:
            pass

    def _tray_reap_dead(self):
        """v6.2.11 (review B11): take down icons dropped by _tray_fail that
        have since come alive (their menu still worked and the next X would
        have added a SECOND icon). Ones that never got ready stay on the
        list — stop() does nothing to them yet — and are tried again at the
        next call and at exit."""
        keep = []
        for icon in list(getattr(self, "_tray_dead", []) or []):
            alive = bool(getattr(icon, "_running", False))
            try:
                icon.visible = False
            except Exception:
                pass
            if alive:
                try:
                    icon.stop()
                except Exception:
                    pass
            else:
                keep.append(icon)
        self._tray_dead = keep

    def _tray_shutdown(self):
        """v6.2.11 (review B11): at exit, delete the tray icon SYNCHRONOUSLY
        (icon.visible = False is a blocking NIM_DELETE) before stop() — which
        only posts a message to pystray's thread and used to race the hard
        os._exit, leaving a ghost icon that vanished on mouse-over. Every
        abandoned icon on _tray_dead gets the same treatment. Called from the
        real close (_on_close_window) and from the crash handler."""
        icons = []
        cur = getattr(self, "_tray_icon", None)
        if cur is not None:
            icons.append(cur)
        icons.extend(getattr(self, "_tray_dead", []) or [])
        self._tray_icon = None
        self._tray_dead = []
        self._tray_confirmed = False
        for icon in icons:
            try:
                icon.visible = False
            except Exception:
                pass
            try:
                icon.stop()
            except Exception:
                pass

    def _tray_confirm_launch(self):
        """Tk-timer confirmation for the launch-time tray icon (v6.2.8):
        polls pystray's visible flag for up to 2.5s, then runs the shell
        probe. On failure the icon is dropped so the X still closes the app
        (the window is never hidden on a maybe).

        v6.2.11 (review B10b): once ANY successful probe has confirmed the
        icon (an X handled by _tray_start's wait loop before this timer got
        to run), this timer has nothing left to check — it must not run a
        second probe whose transient failure would drop the icon under an
        already-hidden window."""
        icon = getattr(self, "_tray_icon", None)
        if icon is None:
            return
        if getattr(self, "_tray_confirmed", False):
            return
        if getattr(icon, "visible", False):
            if self._tray_probe(icon):
                self._tray_confirmed = True
            else:
                self._tray_fail("shell rejected the tray icon")
            return
        self._tray_confirm_tries = getattr(self, "_tray_confirm_tries", 0) + 1
        if self._tray_confirm_tries >= 25:
            self._tray_fail("tray icon never became visible")
            return
        self.after(100, self._tray_confirm_launch)

    def _tray_start_at_launch(self):
        """Startup chore (v6.2.8, per Ferf): put the icon in the tray as soon
        as the app opens. Non-blocking; any failure just means the icon
        appears on the first X instead (or not at all — X then closes)."""
        try:
            self._tray_start(wait=False)
        except Exception as ex:
            self._tray_fail(ex)

    def _grab_holder(self):
        """v6.2.11 (review C12): whoever holds a Tk grab in this app right
        now — a widget (one of our modal dialogs), a string for a Tcl-created
        window that has no Python side (a ttk Combobox popdown; grab_current()
        raises KeyError for those), or None. Never raises."""
        try:
            name = str(self.tk.call("grab", "current", self._w) or "")
        except tk.TclError:
            return None
        if not name:
            return None
        try:
            return self.nametowidget(name)
        except (KeyError, tk.TclError):
            return name

    def _on_close_to_tray(self):
        """X button (v6.5.0, per Ferf): hide to the system tray instead of
        closing — the phone link and nightly scrub keep running with no
        taskbar button. Right-click the tray icon → Exit really closes.
        ANY tray failure falls back to the original close (window-state save
        + hard exit), so the app can never become invisible AND unreachable.

        v6.2.11 (review C12): while a modal dialog of ours holds the grab
        (the Connect-to-LPU dialog, Settings…, a text prompt), the X on the
        main window is refused with a beep instead of hiding the window under
        the dialog (or, with no tray, destroying the root from inside the
        dialog's wait). Close the dialog first."""
        if self._grab_holder() is not None:
            try:
                self.bell()
            except tk.TclError:
                pass
            return
        if self._tray_start():
            try:
                self._save_window_state()
            except Exception:
                pass
            try:
                self.withdraw()
            except Exception:
                self._on_close_window()
                return
            if not self.cfg.get("tray_hint_shown"):
                self.cfg["tray_hint_shown"] = True
                save_cfg(self.cfg)
                try:
                    self._tray_icon.notify(
                        "Lock Hunter is still running here. Double-click the "
                        "icon to reopen; right-click \u2192 Exit to close "
                        "for real.", "Lock Hunter")
                except Exception:
                    pass
        else:
            self._on_close_window()

    def _tray_poll(self):
        """The single 500ms Tk-thread consumer of tray-menu requests (and of
        second-launch knocks — see _single_instance_serve)."""
        try:
            req = getattr(self, "_tray_req", None)
            if getattr(self, "_tray_exit_pending", False):
                req = "exit"         # an Exit deferred by a modal (see below)
            elif not req and _SINGLE.pending:
                # v6.2.11 (review B2): a second launch knocked while this
                # window was still being built — the serve thread answered
                # it at once and parked the request here.
                _SINGLE.pending = False
                req = "open"
            if req:
                self._tray_req = None
                if req == "open":
                    # tray menu "Open", OR a second launch knocking (v6.2.8):
                    # un-hide if hidden, un-minimize if minimized, and come to
                    # the front either way
                    try:
                        self.deiconify()
                        if self.cfg.get("win_zoomed"):
                            try:
                                self.state("zoomed")
                            except Exception:
                                pass
                        self.lift()
                        self.focus_force()
                        # topmost pulse: the reliable "bring to front" on
                        # Windows when another window has focus
                        try:
                            self.attributes("-topmost", True)
                            self.after(150, lambda: self.attributes(
                                "-topmost", False))
                        except Exception:
                            pass
                    except Exception:
                        pass
                elif req == "exit":
                    # v6.2.11 (review C12): if one of our modal dialogs is
                    # up (it holds the grab and its caller sits in
                    # wait_window), destroying the root from in here would
                    # leave that caller running on a dead window. Close the
                    # dialog first, keep the exit pending, and finish it on
                    # the next poll once nothing is waiting.
                    g = self._grab_holder()
                    if g is not None and g is not self:
                        if isinstance(g, str):
                            # a Tcl-only window (a Combobox popdown): not
                            # ours to destroy — just drop its grab
                            try:
                                self.tk.call("grab", "release", g)
                            except tk.TclError:
                                pass
                        else:
                            try:
                                g.winfo_toplevel().destroy()
                            except Exception:
                                pass
                        self._tray_exit_pending = True
                    else:
                        # the icon comes down inside _on_close_window
                        # (_tray_shutdown: synchronous delete, no ghost)
                        self._on_close_window()
                        return       # window destroyed — never re-arm
        except Exception:
            pass
        self.after(500, self._tray_poll)

    def _tray_probe(self, icon):
        """Definitive existence check. pystray's `visible` flag only records
        that NIM_ADD was CALLED — the shell can reject the add (busy, or just
        after logon) with no exception, which would hide the window with NO
        tray icon. A checked NIM_MODIFY against the same hwnd/id returns
        FALSE when the icon truly is not there.

        Icon identity (verified against pystray 0.19.5 source + a live
        ctypes test): pystray passes hID= into NOTIFYICONDATAW, but the
        struct field is named uID — ctypes stores the unknown kwarg as an
        inert python attribute, so every pystray icon is REALLY registered
        with uID=0. The first probe targets that. Should a future pystray
        fix its typo (icons then registered with uID=id(icon) truncated to
        32 bits), the first probe would miss — so a second probe tries that
        identity before treating the icon as rejected: a library upgrade
        must never switch this feature off. If the probe itself cannot run
        (pystray internals moved), trust the flag rather than break the
        feature."""
        try:
            import ctypes
            from pystray._util import win32 as _pw

            def _modify(**ident):
                return bool(_pw.Shell_NotifyIcon(
                    _pw.NIM_MODIFY, _pw.NOTIFYICONDATAW(
                        cbSize=ctypes.sizeof(_pw.NOTIFYICONDATAW),
                        hWnd=icon._hwnd,
                        uFlags=_pw.NIF_TIP,
                        szTip=str(icon.title or "Lock Hunter"),
                        **ident)))
            if _modify():                    # pystray <= 0.19.x: uID is 0
                return True
            return _modify(uID=(id(icon) & 0xFFFFFFFF))
        except Exception as ex:
            log(f"tray probe skipped ({ex}) — trusting the visible flag")
            return True

    def _dispatch_walled(self, lock_names):
        """Fan the walled-site searches for these locks out to the browser
        extension — but ONLY if the box is ticked AND the extension is
        connected. Always bumps the search generation first, so listings from
        an earlier search that arrive late are discarded (never merged into a
        newer search). If the feature is off or nothing is connected this is a
        silent no-op: that is the fallback — the app works exactly as before."""
        self._search_gen = getattr(self, "_search_gen", 0) + 1
        # read a PLAIN bool, never the Tk var — this runs on a background thread
        # during hunts, and Tk variables aren't safe to touch off the main loop
        if not getattr(self, "_walled_enabled", False):
            return
        br = getattr(self, "_bridge", None)
        if not (br and br.connected()):
            return
        names, seen = [], set()
        for n in lock_names or []:
            n = (n or "").strip()
            if n and n.lower() not in seen:
                seen.add(n.lower())
                names.append(n)
        if not names:
            return
        targets = []
        for n in names:
            targets.extend(_walled_targets(n))
        br.enqueue({"id": f"j{self._search_gen}", "gen": self._search_gen,
                    "targets": targets})
        self.q.put(("status", log(
            f"Walled sites: handed {len(names)} lock(s) to your browser "
            f"extension ({len(_WALLED_SEARCHES)} sites each).")))

    def _bridge_results(self, payload):
        """Merge listings the extension read off a walled site's rendered page.
        Runs on the bridge's HTTP thread and uses its own db() connection
        (WAL-safe). Stale results (a newer search has started) are dropped."""
        try:
            gen = int(payload.get("gen", -1))
        except Exception:
            gen = -1
        if gen != getattr(self, "_search_gen", 0):
            return 0                              # superseded by a newer search
        site = str(payload.get("site") or "walled site")
        lock = str(payload.get("lock") or "")
        rows = payload.get("rows")
        if not lock or not isinstance(rows, list):
            return 0
        added = 0
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")
        try:
            conn = db()
            try:
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    url = str(r.get("url") or "").strip()
                    title = str(r.get("title") or "").strip()
                    if not url or not title:
                        continue
                    if _insert_listing_row(conn, lock, {
                            "site": site, "title": title,
                            "price": str(r.get("price") or ""),
                            "currency": str(r.get("currency") or ""),
                            "url": url, "location": r.get("location") or "",
                            "notes": f"found in your browser via the "
                                     f"companion extension ({site})"}):
                        added += 1
                    else:
                        # Already in the table from an EARLIER search (the
                        # insert is OR IGNORE, so the row kept its old
                        # found_at). Touch the stamp, or the end-of-search
                        # swap would delete this row as "older than this
                        # search" — v7.0.2 review finding 2.
                        conn.execute(
                            "UPDATE listings SET found_at=? WHERE url=?"
                            " AND COALESCE(found_at,'') < ?",
                            (now_iso, _canon_listing_url(url), now_iso))
                conn.commit()
            finally:
                conn.close()
        except sqlite3.Error:
            return 0
        if added:
            self.q.put(("refresh_table", None))
        self.q.put(("status", log(
            f"Walled sites: {site} → {len(rows)} listing(s) for "
            f"“{lock}” ({added} new).")))
        return added

    def _bridge_captcha(self, payload):
        site = str(payload.get("site") or "a walled site")
        self.q.put(("status",
                    f"Walled sites: {site} showed a check — solve it in the "
                    "browser tab and the search continues on its own."))

    def _toggle_walled_ext(self):
        """Checkbox handler: persist the choice, and start/stop the bridge."""
        on = bool(self.walled_var.get())
        self._walled_enabled = on             # plain bool for background threads
        self.cfg["walled_ext_enabled"] = on
        save_cfg(self.cfg)
        if on:
            if not self._bridge_start():
                messagebox.showwarning(
                    "Walled sites",
                    "Couldn't open the local connection for the browser "
                    "extension — every loopback port it uses is busy.\n\n"
                    "Close any other copy of Lock Hunter and try again.")
                self.walled_var.set(False)
                self._walled_enabled = False
                self.cfg["walled_ext_enabled"] = False
                save_cfg(self.cfg)
                self._update_walled_status()
                return
            self._walled_setup_dialog(first=True)
        else:
            self._bridge_stop()
        self._update_walled_status()

    def _update_walled_status(self):
        """Refresh the connection indicator ONCE (no re-arm — the perpetual
        2s poll is _walled_status_poll, armed a single time at startup). Safe
        to call directly from a toggle without spawning another timer chain."""
        lbl = getattr(self, "walled_status_lbl", None)
        if lbl is None:
            return
        try:
            if not self.walled_var.get():
                lbl.config(text="(off)", fg=self.C_MUTE)
            elif self._bridge_connected():
                lbl.config(text="● extension connected", fg=self.C_DEAL)
            else:
                lbl.config(text="○ waiting for extension…", fg=self.C_MUTE)
        except Exception:
            pass

    def _walled_status_poll(self):
        """The single self-perpetuating status refresher (armed once at
        startup). Kept separate from _update_walled_status so that toggling the
        checkbox — which calls _update_walled_status directly — can never spawn
        a second timer chain."""
        self._update_walled_status()
        try:
            self.after(2000, self._walled_status_poll)
        except Exception:
            pass

    def _walled_setup_dialog(self, first=False):
        """One-time setup / pairing window: shows the install steps (no Chrome
        Web Store needed) and the pairing code the extension needs."""
        br = getattr(self, "_bridge", None)
        port = br.port if br else "—"
        token = self._bridge_token()
        win = tk.Toplevel(self)
        win.title("Walled sites — browser extension setup")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(frm, text="Search walled marketplaces through your own Chrome",
                 bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        steps = (
            "Leboncoin, Etsy, Allegro, DoneDeal, Gumtree AU and Skelbiu block "
            "automated searches. The companion Chrome extension searches them "
            "in your real browser and drops the results into the table here.\n\n"
            "One-time setup — no Chrome Web Store needed:\n"
            "   1.  Find the “chrome-extension” folder: it is next to "
            "README.txt in the Lock Hunter zip (the release zip "
            "LockHunter-v" + VERSION + ".zip or the source zip on the "
            "GitHub Releases page). If you only downloaded LockHunter.exe, "
            "download that zip too and unpack the folder anywhere.\n"
            "   2.  Open Chrome and go to  chrome://extensions\n"
            "   3.  Turn on “Developer mode” (top-right).\n"
            "   4.  Click “Load unpacked” and choose that "
            "“chrome-extension” folder.\n"
            "   5.  The “Lock Hunter — Walled Sites Companion” card appears. "
            "Click the puzzle-piece icon in Chrome’s toolbar (up top) and "
            "pin it so you can see it.\n"
            "   6.  Click that pinned icon, paste the pairing code below, "
            "and click “Save & connect”.\n\n"
            "After that, just search with the box ticked — walled-site "
            "results arrive in the table. Untick it any time to go straight "
            "back to the normal search, with the extension doing nothing.")
        tk.Label(frm, text=steps, bg=self.C_BG, fg=self.C_TEXT,
                 font=("Segoe UI", 10), justify="left", wraplength=540).pack(
            anchor="w", pady=(8, 12))
        row = tk.Frame(frm, bg=self.C_BG)
        row.pack(fill="x")
        tk.Label(row, text="Pairing code:", bg=self.C_BG, fg=self.C_MUTE,
                 font=("Segoe UI", 10)).pack(side="left")
        ent = tk.Entry(row, width=40, font=("Consolas", 10),
                       readonlybackground=self.C_FIELD, fg=self.C_TEXT,
                       relief="flat")
        ent.insert(0, token)
        ent.config(state="readonly")
        ent.pack(side="left", padx=(8, 6))

        def _copy():
            try:
                self.clipboard_clear()
                self.clipboard_append(token)
                self.status.set("Pairing code copied to the clipboard.")
            except Exception:
                pass
        FlatButton(row, "Copy", command=_copy, kind="outline").pack(side="left")
        tk.Label(frm,
                 text=f"(Local only: 127.0.0.1 port {port} — nothing leaves "
                      "your machine, and the code keeps other apps out.)",
                 bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 9)).pack(
            anchor="w", pady=(8, 0))
        FlatButton(frm, "Close", command=win.destroy, kind="primary").pack(
            anchor="e", pady=(14, 0))
        try:
            win.grab_set()
        except Exception:
            pass

    def _ai_key_dialog(self):
        """Key-entry popup shown when 'Also use AI web search' is ticked with
        no saved key. Explains the feature (optional, costs money, can add
        results), takes the sk-ant- key, and has a Help button that opens the
        step-by-step guide for getting one. Cancel / empty leaves the AI
        checkbox off."""
        win = tk.Toplevel(self)
        win.title("AI web search — Claude API key")
        win.configure(bg=self.C_PANEL)
        win.transient(self)
        win.grab_set()
        win.resizable(False, False)
        tk.Label(win, text="Turn on AI web search?",
                 bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w",
                                                      padx=20, pady=(16, 4))
        blurb = (
            "This is OPTIONAL. The normal search — eBay, ~46 marketplaces, "
            "Facebook and the LPU Lock Bazaar — is free and runs without it.\n\n"
            "Turning it on ALSO asks Anthropic's Claude AI to web-search each "
            "lock, which can find extra listings the built-in sites miss. It "
            "uses your own Anthropic API key, and a full search typically "
            "costs several US dollars of API credit.\n\n"
            "Paste your API key below (it starts with sk-ant-). Your key is "
            "stored on this computer only.")
        tk.Label(win, text=blurb, bg=self.C_PANEL, fg=self.C_TEXT,
                 justify="left", wraplength=470,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=20, pady=(0, 10))
        key_in = tk.StringVar()
        ent = ttk.Entry(win, textvariable=key_in, width=52, show="\u2022")
        ent.pack(padx=20, fill="x")
        show_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(win, text="Show characters", variable=show_var,
                        command=lambda: ent.config(
                            show="" if show_var.get() else "\u2022")
                        ).pack(anchor="w", padx=20, pady=(6, 2))
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(fill="x", padx=20, pady=(10, 16))

        def _done(save):
            key = key_in.get().strip() if save else ""
            if key:
                # v7.0.2 (B22): confirm a key that doesn't look like one
                # (sk-ant-…) instead of saving it silently — a wrong paste
                # made every AI-ticked search fail with "API error 401".
                if not _looks_like_claude_key(key) and not messagebox.askyesno(
                        "Claude API key",
                        "That doesn't look like a Claude API key — they "
                        "start with  sk-ant-  (console.anthropic.com → API "
                        "keys).\n\nSave it anyway?", parent=win):
                    try:
                        win.grab_set()
                        ent.focus_set()
                    except Exception:
                        pass
                    return                  # stay open, let them re-paste
                self.key_var.set(key)
                self.cfg["api_key"] = key
                save_cfg(self.cfg)
                if hasattr(self, "status"):
                    self.status.set("API key saved — AI web search enabled.")
                log("API key saved (AI web search dialog)")
            else:
                # no key -> AI search can't run; leave the box unticked
                self.ai_var.set(False)
            try:
                win.destroy()
            except Exception:
                pass

        FlatButton(btns, "Help — what is this / get a key",
                   command=lambda: self._show_api_key_help(regrab=win),
                   kind="ghost").pack(side="left")
        FlatButton(btns, "Cancel", command=lambda: _done(False),
                   kind="ghost").pack(side="right", padx=(8, 0))
        FlatButton(btns, "OK", command=lambda: _done(True),
                   kind="primary").pack(side="right")
        win.protocol("WM_DELETE_WINDOW", lambda: _done(False))
        ent.focus_set()
        win.wait_window()

    def _search_lock_from_locks_tab(self, name):
        # jump to the Search tab, load the lock, and kick off a live search
        self._show_tab("Search")
        self.lock_var.set(name)
        self._on_lock_selected()
        self._start_search()

    # ---- batch "hunt my whole wishlist" (free search only) ----------------
    def _toggle_wishlist_hunt(self, new_only=False):
        """Each wishlist button does double duty: start its hunt, or cancel a
        hunt already in progress."""
        if getattr(self, "_wishlist_hunt_running", False):
            self._cancel_wishlist_hunt()
        else:
            self._start_wishlist_hunt(new_only)

    def _cancel_wishlist_hunt(self):
        # signal the worker to stop after the current lock; reflect it in the UI
        self._wishlist_hunt_cancel = True
        btn = (getattr(self, "_hunt_active_btn", None)
               or getattr(self, "hunt_wishlist_btn", None))
        if btn is not None:
            btn.config(text="Cancelling…")
            btn.set_enabled(False)
        self.status.set("Cancelling hunt after the current lock…")

    def _set_hunt_wishlist_enabled(self, on):
        btn = getattr(self, "hunt_wishlist_btn", None)
        if btn is not None:
            btn.set_enabled(bool(on))

    def _sync_hunt_wishlist_button(self):
        """Restore BOTH wishlist buttons to idle. Enabled only in the
        'All locks'/'My wishlist' views with no hunt running; the "New Wishlist
        Search" button also requires a baseline from a previous wishlist
        search. While a hunt IS running the buttons are the live Cancel /
        disabled pair set by _start_wishlist_hunt — leave them."""
        if getattr(self, "_wishlist_hunt_running", False):
            return
        view_ok = self.locks_show_var.get() in ("All locks", "My wishlist")
        wb = getattr(self, "hunt_wishlist_btn", None)
        if wb is not None:
            wb.config(text="Search for Wishlist Locks")
            wb.set_enabled(view_ok)
        nb = getattr(self, "hunt_new_btn", None)
        if nb is not None:
            nb.config(text="Only new searches")
            nb.set_enabled(view_ok and _wl_has_baseline())

    def _wishlist_locks(self, belt):
        """Names of all wishlisted locks, optionally limited to one belt."""
        q = ("SELECT DISTINCT l.name FROM locks l"
             " JOIN my_collection m ON m.lock_id = l.id"
             " WHERE m.status='wishlist'")
        params = []
        if belt and belt != "All belts":
            q += " AND l.belt = ?"; params.append(belt)
        q += " ORDER BY l.name COLLATE NOCASE"
        conn = db()
        rows = conn.execute(q, params).fetchall()
        conn.close()
        return [r[0] for r in rows if r[0]]

    # ---------- batch hunts (any set of locks, not just the wishlist) ------
    def _owned_lock_names(self):
        """Names of every lock marked as owned (a set, for fast exclusion)."""
        conn = db()
        try:
            rows = conn.execute(
                "SELECT DISTINCT l.name FROM locks l"
                " JOIN my_collection m ON m.lock_id=l.id"
                " WHERE m.status='own'").fetchall()
        finally:
            conn.close()
        return {r[0] for r in rows if r[0]}

    def _batch_hunt_names(self):
        """What 'Hunt these locks' would search right now: the hand-picked
        selection if any rows are selected, otherwise every lock in the
        current filtered view — minus locks already owned, unless the view is
        'Locks I own' or 'My priorities' (in both, hunting locks you own is
        clearly intentional).
        Returns (names, human description) — names deduped, view order."""
        nmap = getattr(self, "_locks_names", {})
        def _dedup(seq):
            seen, out = set(), []
            for n in seq:
                if n and n not in seen:
                    seen.add(n)
                    out.append(n)
            return out
        sel = _dedup(nmap.get(i) for i in self.locks_tree.selection())
        if sel:
            # Picked rows win over the view — but say so LOUDLY and name them
            # when they're only part of what's on screen, so a stray click
            # can't quietly shrink a 43-lock hunt down to one.
            total = len(self.locks_tree.get_children())
            listed = ", ".join(f"“{n}”" for n in sel[:6])
            if len(sel) > 6:
                listed += f" … (+{len(sel) - 6} more)"
            desc = f"ONLY the {len(sel)} lock(s) you picked:\n{listed}"
            if total > len(sel):
                desc += (f"\n\nThe other {total - len(sel)} lock(s) on screen "
                         f"will NOT be searched. Say No, then press Esc in the "
                         f"list to drop the picks and hunt all {total}.")
            return sel, desc
        shown = _dedup(nmap.get(i) for i in self.locks_tree.get_children())
        mode = self.locks_show_var.get()
        belt = self.locks_belt_var.get()
        view = mode if belt in ("", "All belts") else f"{mode}, {belt} belt"
        find = self.locks_find_var.get().strip()
        if find:
            view += f", matching “{find}”"
        # the Locks table displays at most 2000 rows — if the view hit that
        # cap, say so instead of silently hunting only part of it. Uses the
        # flag set by the refresh, because names are deduped here and the
        # catalog repeats names, so len(shown) can be < 2000 on a capped view.
        capped = ("\n(NOTE: the view is capped at 2000 rows — narrow the "
                  "filter to hunt the rest)"
                  if getattr(self, "_locks_view_capped", False) else "")
        if mode not in ("Locks I own", "My priorities"):
            owned = self._owned_lock_names()
            kept = [n for n in shown if n not in owned]
            skipped = len(shown) - len(kept)
            desc = f"all {len(kept)} lock(s) shown ({view})?"
            if skipped:
                desc += f"\n({skipped} you already own will be skipped)"
            return kept, desc + capped
        return shown, f"all {len(shown)} lock(s) shown ({view})?" + capped

    def _toggle_batch_hunt(self):
        if getattr(self, "_wishlist_hunt_running", False):
            self._cancel_wishlist_hunt()
        else:
            self._start_batch_hunt()

    def _start_batch_hunt(self):
        """Hunt an arbitrary set of locks — the selection, or the filtered
        view — with the same FREE engine as the wishlist hunt. Never touches
        the wishlist's 'only new' baseline (record_baseline=False)."""
        if getattr(self, "_wishlist_hunt_running", False):
            return
        # One-writer rule (see _start_wishlist_hunt): never start a hunt while
        # a single search is rewriting the listings table.
        if getattr(self, "_search_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A search is already running — its results would be lost if a "
                "hunt started now.\n\nWait for it to finish, then start the "
                "hunt.")
            return
        names, desc = self._batch_hunt_names()
        if not names:
            mode = self.locks_show_var.get()
            messagebox.showinfo(
                "Lock Hunter",
                "No locks to hunt — nothing is shown in the list."
                if mode in ("Locks I own", "My priorities") else
                "No locks to hunt — nothing is shown, or every lock shown is "
                "already in your collection.")
            return
        big = ("\n\nThis is a BIG hunt — it searches ~46 sites per lock, so "
               "it may take a long time. You can cancel any time; everything "
               "found so far is kept.") if len(names) > 40 else ""
        if not messagebox.askyesno(
                "Hunt these locks",
                f"Search all listings for {desc}\n\n"
                "Uses the FREE search (eBay + ~46 marketplaces + Lock Bazaar, "
                "no API credits) — results appear on the Search tab as they "
                "arrive." + big):
            return
        # Record the SCOPE, so a "why did it only search one lock?" question
        # is answerable from the log alone.
        try:
            picked = len(self.locks_tree.selection())
            log(f"Batch hunt: {len(names)} lock(s) — "
                + (f"{picked} picked row(s)" if picked else
                   f"the whole view (Show: {self.locks_show_var.get()}, "
                   f"Belt: {self.locks_belt_var.get()}, "
                   f"{len(self.locks_tree.get_children())} row(s) shown)"))
        except Exception:
            pass
        self._wishlist_hunt_running = True
        self._wishlist_hunt_cancel = False
        btn = getattr(self, "hunt_batch_btn", None)
        self._hunt_active_btn = btn
        if btn is not None:
            btn.config(text="Cancel hunt")
            btn.set_enabled(True)
        for b in (getattr(self, "hunt_wishlist_btn", None),
                  getattr(self, "hunt_new_btn", None)):
            if b is not None:
                b.set_enabled(False)
        self._show_tab("Search")
        try:
            conn = db()
            conn.execute("DELETE FROM listings")
            conn.commit()
            conn.close()
        except sqlite3.Error:
            pass
        self._refresh_table()
        self._show_scan_overlay(True)
        threading.Thread(
            target=self._wishlist_hunt_worker,
            args=(names, "", False, False, "Batch", "locks"),
            daemon=True).start()

    def _sync_batch_hunt_button(self):
        """Restore the batch-hunt button to idle (mirrors
        _sync_hunt_wishlist_button; left alone while a hunt is running).

        The LABEL states the scope, because picked rows silently override the
        view: with rows picked it reads "Hunt 3 picked", otherwise
        "Hunt all 43 shown". A stray click can no longer shrink a whole-list
        hunt without the button saying so."""
        if getattr(self, "_wishlist_hunt_running", False):
            return
        b = getattr(self, "hunt_batch_btn", None)
        if b is None:
            return
        label = "Hunt these locks"
        n_sel = 0
        try:
            # distinct NAMES, matching what _batch_hunt_names would hunt
            _nm = getattr(self, "_locks_names", {})
            n_sel = len({_nm.get(i) for i in self.locks_tree.selection()
                         if _nm.get(i)})
        except Exception:
            pass
        # NOT len(rows): the hunt works on distinct names and skips locks you
        # already own in most views, so the row count would overstate it.
        n_all = getattr(self, "_locks_huntable_count", 0)
        if n_sel:
            label = f"Hunt {n_sel} picked" if n_sel > 1 else "Hunt 1 picked lock"
        elif n_all:
            label = (f"Hunt all {n_all}" if n_all > 1
                     else "Hunt the 1 lock")
        b.config(text=label)
        b.set_enabled(True)
        # "Clear picks" is HIDDEN until something is picked, then shown — packed
        # into its original spot (leftmost of the right-hand group). Uses the
        # geometry manager (pack / pack_forget), not enable/disable, so an empty
        # selection shows no button at all rather than a greyed one.
        cb = getattr(self, "clear_picks_btn", None)
        if cb is not None:
            if n_sel:
                if not cb.winfo_manager():
                    cb.pack(side="right", padx=(0, 10))
                cb.set_enabled(True)
            elif cb.winfo_manager():
                cb.pack_forget()

    def _start_wishlist_hunt(self, new_only=False):
        if self.locks_show_var.get() not in ("All locks", "My wishlist"):
            return
        if getattr(self, "_wishlist_hunt_running", False):
            return
        # One-writer rule: a single search and a hunt both clear-and-rewrite
        # the `listings` table, so they must never run at once (mirrors
        # _start_search, which blocks the reverse). Without this, starting a
        # hunt while a search runs silently clobbers the results.
        if getattr(self, "_search_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A search is already running — its results would be lost if a "
                "hunt started now.\n\nWait for it to finish, then start the "
                "hunt.")
            return
        if new_only and not _wl_has_baseline():
            return   # "New" needs a prior wishlist search to diff against
        belt = self.locks_belt_var.get()
        names = self._wishlist_locks(belt)
        if not names:
            messagebox.showinfo(
                "Lock Hunter",
                "No wishlist locks to search"
                + ("" if belt in ("", "All belts") else f" for the {belt} belt")
                + ". Import your profile or pick a different belt.")
            return
        beltmsg = "" if belt in ("", "All belts") else f" ({belt} belt)"
        # Simple confirm — the scope is chosen by WHICH button was clicked
        # (standard vs new). v7.0.2 (C12): the dialog used to promise "shows
        # locks only" whatever the user had done with the "Lock results only"
        # box; it now reports how that box is actually set (it starts every
        # session ticked) instead of forcing it or lying about it.
        scope = ("only listings NEW since your last wishlist search"
                 if new_only else "all listings")
        lo = bool(getattr(self, "lockonly_var", None)
                  and self.lockonly_var.get())
        lomsg = ("shows locks only (the \u201cLock results only\u201d box is "
                 "ticked)" if lo else
                 "shows EVERY matching listing \u2014 your \u201cLock "
                 "results only\u201d box is unticked")
        if not messagebox.askyesno(
                "Hunt my wishlist",
                f"Search {scope} for all {len(names)} wishlist lock(s)"
                f"{beltmsg}?\n\n"
                "Uses the FREE search (eBay + 48 marketplaces + Lock Bazaar, "
                f"no API credits) and {lomsg}. It scans many sites per "
                "lock, so it can take a while \u2014 results appear on the "
                "Search tab as they arrive."):
            return
        # Load the previous run's findings now (baseline for "only new"); a
        # fresh baseline is written when THIS run finishes.
        self._wl_baseline = _wl_load_seen()
        self._wishlist_hunt_running = True
        self._wishlist_hunt_cancel = False
        # the button that started the hunt becomes "Cancel hunt"; the other
        # wishlist button greys out for the duration
        active = self.hunt_new_btn if new_only else self.hunt_wishlist_btn
        other = self.hunt_wishlist_btn if new_only else self.hunt_new_btn
        self._hunt_active_btn = active
        if active is not None:
            active.config(text="Cancel hunt")
            active.set_enabled(True)
        if other is not None:
            other.set_enabled(False)
        bb = getattr(self, "hunt_batch_btn", None)
        if bb is not None:
            bb.set_enabled(False)   # one hunt at a time
        # show results on the Search tab and clear the table once up front
        self._show_tab("Search")
        try:
            conn = db()
            conn.execute("DELETE FROM listings")
            conn.commit()
            conn.close()
        except sqlite3.Error:
            pass
        self._refresh_table()
        self._show_scan_overlay(True)
        belt_arg = "" if belt in ("", "All belts") else belt
        threading.Thread(target=self._wishlist_hunt_worker,
                         args=(names, belt_arg, new_only),
                         daemon=True).start()

    def _wishlist_hunt_worker(self, names, belt,
                              new_only=False, record_baseline=True,
                              status_tag="Wishlist", hunt_noun="wishlist"):
        """Run the FREE search for each wishlist lock in turn, accumulating
        results into the listings table (no clear between locks). Free search =
        eBay scrape + all marketplace probes + Bazaar; never calls Claude.
        Lock-context filtering is a display-time toggle (the "Lock results
        only" box on the results strip), so the hunt touches no scrape-time
        filter flag — the confirm dialog says which way that box is set
        instead (v7.0.2, C12; the dead `lock_only` argument went with it). When
        `new_only`, listings whose URL was already found in the PREVIOUS
        wishlist search (the baseline) are not shown — only genuinely new ones —
        but every listing found is still recorded so the baseline advances to
        this run's full state. Batch hunts (any set of locks, not just the
        wishlist) reuse this worker with record_baseline=False so they never
        pollute the wishlist's "only new" baseline."""
        baseline = getattr(self, "_wl_baseline", set())
        all_urls = set()
        total = len(names)
        grand = 0
        # Site health is judged ONCE for the whole hunt, not once per lock: a
        # working marketplace will surface something across hundreds of locks,
        # so a site that ends a full sweep on zero is genuinely suspicious —
        # whereas per-lock zeros are completely normal.
        hunt_probed, hunt_attempts = {}, {}
        done_locks = 0        # locks actually completed (cancel-aware)
        # Hand these locks' walled sites to the browser extension as well
        # (capped — a real browser navigates one page at a time). No-op unless
        # the extension is ticked and connected.
        self._dispatch_walled(names[:_WALLED_HUNT_CAP])
        try:
            for i, lock_name in enumerate(names, 1):
                if getattr(self, "_wishlist_hunt_cancel", False):
                    self.q.put(("status", log(f"{status_tag} hunt cancelled.")))
                    break
                self.q.put(("status", log(
                    f"[{status_tag} {i}/{total}] searching “{lock_name}”…")))
                if hasattr(self, "scan_overlay"):
                    self.q.put(("scanmsg",
                                f"Hunting {hunt_noun}… {i}/{total}\n{lock_name}"))
                results = []
                # Expand the catalog name into every query: as written, each
                # slash-separated lock, and a broadened variant of each
                # (pin-count / numeric-code stripped). See _search_terms.
                comps = _search_terms(lock_name)
                if len(comps) > 1:
                    self.q.put(("status", log(
                        f"  ({lock_name}) → {len(comps)} searches: "
                        f"{', '.join(comps)}")))
                cb = lambda s: self.q.put(("status", s))
                # eBay (API if configured + direct scrape) runs in the
                # BACKGROUND while the big marketplace sweep runs below —
                # same overlap as the single-search worker. I/O-bound, so more
                # workers just overlap network waits (same requests, sooner).
                phase_pool = concurrent.futures.ThreadPoolExecutor(
                    max_workers=8)
                try:
                    efuts = []
                    for comp in comps:
                        origin = _origin_for_lock(comp)
                        # eBay API first if configured (still free of Claude
                        # credits)
                        if ebay_api_enabled():
                            efuts.append(("eBay API", phase_pool.submit(
                                search_ebay_api, comp, cb,
                                deep=True, origin=origin)))
                        # eBay scrape
                        efuts.append(("eBay probe", phase_pool.submit(
                            search_ebay_direct, comp, cb,
                            deep=True, origin=origin)))
                    for _ci, comp in enumerate(comps):
                        origin = _origin_for_lock(comp)
                        # all no-key marketplace probes. `attempts` is passed
                        # for the FIRST component only: a catalog entry can
                        # expand into several queries, and an attempt must
                        # mean "asked about this LOCK", not "ran this query".
                        try:
                            results.extend(run_extra_marketplace_probes(
                                comp, cb, origin=origin, deep=True,
                                probed=hunt_probed,
                                attempts=(hunt_attempts if _ci == 0 else None)))
                        except Exception as ex:
                            self.q.put(("status", log(
                                f"  marketplace error: {ex}")))
                    # NOTE: Facebook Marketplace is deliberately NOT run in the
                    # wishlist hunt — it would mean ~10 city requests per lock
                    # across the whole wishlist, which Facebook would quickly
                    # rate-limit. Facebook is single-lock-search only.
                    _eb_n = 0
                    for label, fut in efuts:
                        try:
                            _got = fut.result() or []
                            _eb_n += len(_got)
                            results.extend(_got)
                        except Exception as ex:
                            self.q.put(("status", log(
                                f"  {label} error: {ex}")))
                    if efuts:   # eBay counts toward site health as well
                        hunt_probed["eBay"] = hunt_probed.get("eBay", 0) + _eb_n
                        hunt_attempts["eBay"] = hunt_attempts.get("eBay", 0) + 1
                finally:
                    phase_pool.shutdown(wait=False)
                # Bazaar (matches the catalog entry; use the full name once).
                # v7.0.2 (C12): a belt-limited hunt narrows the Bazaar match
                # by that belt too, exactly as a single search does — the
                # `belt` argument used to be accepted and ignored here.
                try:
                    bz = search_bazaar_direct(
                        lock_name, lambda s: self.q.put(("status", s)),
                        belt=belt or "")
                    if bz:
                        results.extend(bz)
                except Exception:
                    pass
                # verify + store (accumulate; do NOT clear the table)
                try:
                    results = verify_listings(
                        results, lambda s: self.q.put(("status", s)))
                except Exception:
                    pass
                stored = 0
                by_site = {}          # every site that RETURNED anything —
                                      # counted before the new/duplicate
                                      # filtering below, so the log can tell
                                      # "the probes found nothing" apart from
                                      # "we'd already seen all of it"
                for it in results:
                    s = str(it.get("site") or "?")
                    by_site[s] = by_site.get(s, 0) + 1
                conn = None
                # The baseline may only advance for listings that are ACTUALLY
                # stored and committed. Recording a url we then failed to save
                # marks it "seen last time", so "Only new searches" hides it
                # for good and the user never learns it existed.
                pending_urls = set()
                try:
                    conn = db()
                    for it in results:
                        url = it.get("url", "")
                        if new_only and url and url in baseline:
                            if url:
                                pending_urls.add(url)  # seen last time -> hide
                            continue
                        try:
                            if _insert_listing_row(conn, lock_name, it):
                                stored += 1
                            if url:
                                pending_urls.add(url)
                        except sqlite3.Error as e:
                            log(f"Could not store a listing for "
                                f"{lock_name}: {e}")
                    conn.commit()
                    all_urls |= pending_urls           # committed -> baseline
                except sqlite3.Error as e:
                    log(f"Saving results for {lock_name} failed, so none of "
                        f"them were recorded as seen: {e}")
                    stored = 0
                finally:
                    if conn is not None:
                        conn.close()
                grand += stored
                done_locks += 1
                # Name the responding sites in the log. Without this, a hunt
                # logged only eBay's own diagnostics, so there was no way to
                # tell afterwards whether the ~46 marketplace probes had
                # returned anything or silently found nothing.
                top = sorted(by_site.items(), key=lambda kv: (-kv[1], kv[0]))
                sites_txt = "  [no site returned a match]"
                if top:
                    sites_txt = "  [from " + ", ".join(
                        f"{s} {n}" for s, n in top[:8]) + (
                        f", +{len(top) - 8} more" if len(top) > 8 else "") + "]"
                self.q.put(("status", log(
                    f"[{status_tag} {i}/{total}] “{lock_name}” -> {stored} new "
                    f"(total {grand}).{sites_txt}")))
                # refresh the visible table as results accumulate
                self.q.put(("refresh_table", None))
            # Record this run as the baseline. Completed runs replace it;
            # cancelled runs MERGE their partial findings into it — so even a
            # part-way hunt unlocks (and improves) "New Wishlist Search".
            # Batch hunts skip this entirely: they aren't wishlist sweeps, so
            # they must not advance the wishlist's "only new" baseline.
            if record_baseline:
                to_save = _wl_record_run(
                    baseline, all_urls,
                    getattr(self, "_wishlist_hunt_cancel", False))
                if to_save is not None:
                    _wl_save_seen(to_save)
            self.q.put(("status", log(
                f"{status_tag} hunt done: {grand} "
                + ("new " if new_only else "")
                + f"listing(s) across {total} lock(s).")))
        except Exception as ex:
            self.q.put(("status", log(f"{status_tag} hunt FAILED: {ex}")))
        finally:
            # Cap the price history ONCE for the whole sweep. Running it per
            # lock cost two full scans of the table 250 times a hunt.
            try:
                _c = db()
                _prune_listing_history(_c)
                _c.commit()
                _c.close()
            except sqlite3.Error:
                pass
            try:
                # one verdict for the whole sweep, weighted by how many
                # locks actually got searched (a cancelled hunt that only
                # covered a handful must not condemn anybody)
                record_site_health(hunt_probed, hunt_attempts,
                                   locks_searched=done_locks)
            except Exception:
                pass
            self._wishlist_hunt_running = False
            self.q.put(("wishlist_hunt_done", None))

    # ---- lock names / autocomplete
    def _all_lock_names(self, needle="", belt=None, customs=True):
        # belt=None -> use the Search tab's own belt filter (default). Pass an
        # explicit belt to filter by that instead.
        if belt is None:
            bf = getattr(self, "belt_filter_var", None)
            belt = bf.get() if bf else "All belts"
        belt_val = belt
        base = "SELECT DISTINCT name FROM locks WHERE 1=1"
        params = []
        if belt_val and belt_val != "All belts":
            base += " AND belt = ?"; params.append(belt_val)
        base += " ORDER BY name LIMIT 2400"
        conn = db()
        rows = conn.execute(base, params).fetchall()
        customs_rows = custom_lock_rows(conn) if customs else []
        conn.close()
        names = [r[0] for r in rows]
        # v7.0.2 (F24): the locks you added yourself ("Not on LPU?" on the
        # Locks tab) are offered here too — they are searchable like any
        # other name, and until now the only way to run one was the Locks
        # tab's right-click. They carry no belt, so a belt filter hides
        # them; listed FIRST so they are easy to spot in a long list, and
        # the SELECTED LOCK card marks them "your own entry".
        if customs and not (belt_val and belt_val != "All belts"):
            have = {_pkey(n) for n in names}
            names = [n for _k, n in customs_rows
                     if _pkey(n) not in have] + names
        if needle:
            # accent-blind: typing 'semag' finds 'Sémag'; prefix hits rank first
            nf = _fold(needle)
            names = [n for n in names if nf in _fold(n)]
            starts = [n for n in names if _fold(n).startswith(nf)]
            rest = [n for n in names if not _fold(n).startswith(nf)]
            names = (starts + rest)[:1200]
        return names

    # The ten belt ranks shown on lpubelts.com, in order. These are ALWAYS
    # offered in the dropdowns (not just belts that happen to be present).
    BELTS = ["White", "Yellow", "Orange", "Green", "Blue", "Purple",
             "Brown", "Red", "Black", "Unranked"]

    def _belt_order(self):
        return list(self.BELTS)

    def _clear_combo_highlight(self, evt):
        # readonly ttk comboboxes keep a blue selection highlight after a pick;
        # move focus off the widget so it doesn't stay highlighted.
        try:
            evt.widget.selection_clear()
            self.focus_set()
        except Exception:
            pass

    def _on_belt_filter_changed(self):
        # Refresh the pick list for the new belt, and if a lock is already
        # selected, re-pull its preview so the picture/page switch to the
        # selected belt's version.
        self._reload_lock_names()
        if self.lock_var.get().strip():
            self._on_lock_selected()

    def _reload_lock_names(self):
        names = self._all_lock_names()
        self.lock_box["values"] = names
        # (v7.0.2, C16: the Owners tab is hidden and its loader is retired,
        # so its autocomplete is NOT re-indexed here any more — that query
        # ran after every catalog sync and every profile import for a page
        # nobody can open. _build_owners_tab still fills it once, and
        # _run_owner_search refreshes it if the hidden page is ever driven.)
        # Default the Lock box to BLANK. Only clear it if the current text is
        # no longer a valid option (e.g. after switching belts); never auto-
        # pick the first lock.
        cur = self.lock_var.get().strip()
        if cur and cur not in names:
            self.lock_var.set("")
            self._on_lock_selected()
        # belt dropdown ALWAYS offers the full canonical belt list
        self.belt_box["values"] = ["All belts"] + self._belt_order()
        conn = db()
        own = conn.execute("SELECT COUNT(*) FROM my_collection WHERE status='own'").fetchone()[0]
        wish = conn.execute("SELECT COUNT(*) FROM my_collection WHERE status='wishlist'").fetchone()[0]
        conn.close()
        # top-right: "Created by: Ferf" with Owned / Wishlist counts beneath it
        if own or wish:
            self.count_var.set(f"Created by: Ferf\nOwned {own}  ·  Wishlist {wish}")
        else:
            self.count_var.set("Created by: Ferf")






    def _commit_lock_selection(self, evt=None):
        # Accept whatever is in the box (including an auto-filled completion),
        # drop any highlighted tail selection, and refresh the preview.
        try:
            self.lock_box.selection_clear()
            self.lock_box.icursor("end")
        except Exception:
            pass
        self._on_lock_selected()
        return "break"  # don't let Return also trigger other default handling

    def _filter_locks(self, evt=None):
        keysym = getattr(evt, "keysym", "") if evt is not None else ""
        # Let navigation / selection keys through untouched
        if keysym in ("Up", "Down", "Return", "Escape", "Left", "Right",
                      "Tab", "Home", "End"):
            return
        typed = self.lock_var.get()
        matches = self._all_lock_names(typed.strip())
        self.lock_box["values"] = matches
        # Inline autofill: when adding characters (not deleting), complete the
        # box to the first match and select the added tail so the next
        # keystroke overwrites it — e.g. type "Mast" -> "Master Lock 2" with
        # "er Lock 2" highlighted.
        if keysym in ("BackSpace", "Delete") or not typed:
            return
        typed_f = _fold(typed)
        first = next((m for m in matches if _fold(m).startswith(typed_f)), None)
        if first and _fold(first) != typed_f:
            try:
                self.lock_var.set(first)
                self.lock_box.icursor(len(typed))         # cursor after typed part
                self.lock_box.selection_range(len(typed), "end")  # highlight the rest
            except Exception:
                pass

    # ---- thumbnail
    def _lock_row(self, name):
        # Some locks share a name across belts (e.g. ASSA 700 exists as Blue,
        # Red, and Black). If a specific belt is selected in the dropdown,
        # prefer that belt's row so we show the correct picture and LPU page.
        belt = getattr(self, "belt_filter_var", None)
        belt_val = belt.get() if belt else "All belts"
        conn = db()
        row = None
        if belt_val and belt_val != "All belts":
            row = conn.execute(
                "SELECT image_url, page_url, belt,"
                " (SELECT status FROM my_collection m WHERE m.lock_id = locks.id)"
                " FROM locks WHERE name=? AND belt=? LIMIT 1",
                (name, belt_val)).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT image_url, page_url, belt,"
                " (SELECT status FROM my_collection m WHERE m.lock_id = locks.id)"
                " FROM locks WHERE name=? LIMIT 1",
                (name,)).fetchone()
        conn.close()
        return row

    def _on_lock_selected(self):
        name = self.lock_var.get().strip()
        row = self._lock_row(name)
        self.name_var.set(name if name else "")
        self.belt_var.set("")
        self.lpu_btn.set_enabled(False)
        self.bazaar_btn.set_enabled(False)
        self._page_url = None
        self._thumb_ref = None
        self.thumb_label.config(image="", text="loading…")
        if not row:
            # not an LPU lock — could be a hand-added priority or free text;
            # keep the name so the search still reads sensibly
            # keyed with _pkey, exactly as custom_locks stores it — _fold()
            # flattens accents and erases non-Latin scripts, so "Kłódka 5"
            # and "南京錠" never matched their own row (v7.0.2, F24)
            if name and _pkey(name) in {k for k, _n in custom_lock_rows()}:
                self.belt_var.set("your own entry — not in the LPU catalog")
                self.thumb_label.config(image="", text="no image")
                return
            self.name_var.set("")
            self.thumb_label.config(image="", text="select a lock")
            return
        img_url, page_url, belt, mine = row
        parts = []
        if belt:
            parts.append(f"{belt} belt")
        if mine == "own":
            parts.append("\u2714 Owned")
        elif mine == "wishlist":
            parts.append("\u2605 Wishlist")
        self.belt_var.set("   ·   ".join(parts))
        if page_url:
            self._page_url = page_url
            self.lpu_btn.set_enabled(True)
        # thumbnail: use cached URL, else fetch it from the lock's LPU page
        if img_url and HAVE_PIL:
            threading.Thread(target=self._fetch_thumb, args=(img_url, name), daemon=True).start()
        elif page_url and HAVE_PIL:
            threading.Thread(target=self._lazy_image, args=(page_url, name), daemon=True).start()
        else:
            self.thumb_label.config(image="", text="no image")
        # auto-check the Lock Bazaar for this lock, enable button on a hit
        if self.bazaar_var.get():
            belt = self.belt_filter_var.get()
            belt = "" if belt == "All belts" else belt
            threading.Thread(target=self._bazaar_check, args=(name, belt),
                             daemon=True).start()

    def _lazy_image(self, page_url, name):
        img = fetch_lock_image(page_url, lambda s: self.q.put(("status", s)))
        if img:
            self._fetch_thumb(img, name)
        else:
            self.q.put(("thumb", (name, None)))

    def _bazaar_check(self, name, belt=""):
        # Result states the UI uses:
        #   True  = confirmed entries in the bazaar for this lock -> button on
        #   False = feed WAS read and had zero entries            -> button off
        #   None  = feed couldn't be read                         -> button on
        # We grey the button only when we positively confirmed there are no
        # entries; if we can't read the feed we still enable it (the search
        # deep-link works, and a real lock like "Abloy Classic" must not be
        # greyed just because the feed URL couldn't be reached).
        try:
            hits = search_bazaar_direct(name, lambda s: None, belt=belt)
        except Exception:
            hits = None
        if hits is None:
            state = None            # feed unreachable
        else:
            state = bool(hits)      # verified match / no match
        self.q.put(("bazaar_state", (name, state)))

    def _open_bazaar_for_lock(self):
        name = self.lock_var.get().strip()
        # deep-link into the bazaar's search for this lock, e.g.
        #   https://lpulocks.com/#/lockbazaar?search=assa+700
        url = BAZAAR_URL + "?search=" + urllib.parse.quote_plus(name)
        # if a specific belt is selected, pass it to the bazaar's belt filter
        belt = getattr(self, "belt_filter_var", None)
        belt_val = belt.get() if belt else "All belts"
        if belt_val and belt_val != "All belts":
            url += "&belt=" + urllib.parse.quote_plus(belt_val)
        open_url(url)

    def _fetch_thumb(self, url, name):
        try:
            fn = self._cached_image_path(url)
            img = Image.open(fn)
            # flatten transparency onto the panel color so PNGs don't show black
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGBA", img.size, (15, 19, 23, 255))  # C_FIELD
                img = Image.alpha_composite(bg, img).convert("RGB")
            else:
                img = img.convert("RGB")
            img.thumbnail((196, 196), Image.LANCZOS)
            self.q.put(("thumb", (name, img)))
        except Exception as ex:
            self.q.put(("thumb", (name, None)))
            self.q.put(("status", f"Thumbnail failed: {ex}"))

    def _open_lpu(self):
        if getattr(self, "_page_url", None):
            open_url(self._page_url)

    # ---- profile import
    def _start_profile_import(self):
        # v6.2.11 (review B9): one import at a time. Connect right after
        # launch used to be able to overlap the 2.6 s startup refresh — two
        # workers writing my_collection and config at once.
        if getattr(self, "_profile_running", False):
            # ...and instead of dropping THIS request (a Connect with a new
            # link while the 2.6 s startup refresh is still in flight), run
            # it again as soon as the current one finishes.
            self._profile_rerun = True
            self.status.set("A profile import is already running — yours "
                            "will run right after it.")
            return
        url = self.profile_var.get().strip()
        if not url:
            # No saved profile yet — ask for it (same prompt as startup).
            # The prompt itself starts the import when a link is accepted, so
            # return here either way instead of falling through and kicking
            # off a SECOND import of the same profile.
            self._prompt_profile(force=True)
            return
        # v7.0.3: see the Compare gate above - the parser decides, or the
        # dialog accepts a shape this screen then refuses, permanently
        # (cfg["profile_url"] is set, so the dialog never re-offers itself).
        if not extract_profile_uid(url):
            messagebox.showwarning(
                "Lock Hunter",
                "That doesn't look like an LPU profile.\n\n"
                "Paste your profile link:\n"
                "   https://lpubelts.com/#/profile/<your-id>?collection=Any\n"
                "…or just your member id.")
            return
        # v7.0.3: this is the SECOND pipeline that writes cfg["profile_url"],
        # and the gate above was widened without it. Canonicalise here too or
        # a bare id becomes "<id>?collection=Any" below - which parses as
        # nothing, fails the import, and leaves a saved link that every later
        # "Update profile" refuses. Same reason as in _lpu_connect.
        url = canonical_profile_url(url) or url
        # normalize to the ?collection=Any form (the app reads Own + Wishlist
        # regardless, but this keeps the saved link consistent)
        url = re.sub(r"[?&]collection=[^&]*", "", url)
        url = url + ("&collection=Any" if "?" in url else "?collection=Any")
        self.profile_var.set(url)
        self.cfg["profile_url"] = url
        save_cfg(self.cfg)
        self.profile_btn.config(state="disabled")
        self.profile_btn.config(text="Working…")
        self._profile_running = True
        self.status.set("Reading your LPU profile… this can take a few seconds.")
        threading.Thread(target=self._profile_worker, args=(url,),
                         daemon=True).start()

    def _profile_worker(self, url):
        try:
            own, wish, uid = import_lpu_profile(
                url, lambda s: self.q.put(("status", s)))
            save_profile(uid, own, wish)
            self.cfg["profile_url"] = url
            self.cfg["profile_uid"] = uid
            self.cfg["profile_synced"] = datetime.datetime.now().isoformat(timespec="seconds")
            save_cfg(self.cfg)
            self._phone_refresh_profile()
            self.q.put(("profile_loaded", None))
            self.q.put(("status", log(
                f"✔ Profile loaded: {len(own)} owned, {len(wish)} wishlist.")))
            if not own and not wish:
                # v6.2.11 (review B1): an empty answer is saved and reported
                # as what it is — connected, nothing listed — not an error.
                self.q.put(("popup_info", (
                    "Profile loaded — empty",
                    "Your LPU profile connected, but both lists are empty on "
                    "LPU right now (0 owned, 0 wishlist), so your local "
                    "collection is now empty too.\n\nAdd locks to your "
                    "collection or wishlist on lpubelts.com, then click "
                    "“Update profile” again.")))
            else:
                self.q.put(("popup_info", (
                    "Profile loaded",
                    f"Your LPU profile loaded successfully.\n\n"
                    f"Owned locks: {len(own)}\nWishlist locks: {len(wish)}\n\n"
                    f"Browse them on the Locks tab.")))
        except Exception as ex:
            self.q.put(("status", log(f"Profile import failed: {ex}")))
            self.q.put(("popup_error", (
                "Profile not loaded",
                f"Your LPU profile could not be loaded — {ex}")))
        finally:
            self._profile_running = False
            self.q.put(("profile_reset", None))
            self.q.put(("profile_done", None))
            if getattr(self, "_profile_rerun", False):
                self._profile_rerun = False
                self.q.put(("profile_rerun", None))

    def _auto_profile_refresh(self):
        """Startup chore: silently re-import the user's LPU profile so newly
        wishlisted/owned locks are known. Runs only when a profile link was
        saved by a previous session; never pops dialogs."""
        url = (self.cfg.get("profile_url") or "").strip()
        if not url:
            return
        # v6.2.11 (review B9): a manual import (Connect right after launch)
        # may already be running — never overlap it.
        if getattr(self, "_profile_running", False):
            return
        # v6.2.8 / v7.0.1: profiles are read only through LPU's profile
        # service (Lock Hunter's own token) — never their database.
        self._profile_running = True
        threading.Thread(target=self._auto_profile_worker, args=(url,),
                         daemon=True).start()

    def _auto_profile_worker(self, url):
        try:
            own, wish, uid = import_lpu_profile(
                url, lambda s: self.q.put(("status", s)))
            if extract_profile_uid(str(self.cfg.get("profile_url") or "")) != uid:
                # the member connected a DIFFERENT profile while this refresh
                # was in flight — never save the old member's lists over the
                # new link (the re-run queued by _start_profile_import loads
                # the right one)
                self.q.put(("status", log(
                    "Profile refresh skipped — the profile link changed "
                    "while it was running.")))
                return
            if not own and not wish:
                # v6.2.11 (review B1): the SILENT startup refresh never wipes
                # a saved collection on an empty answer — that is for the
                # explicit “Update profile” click, which saves it and says so.
                conn = db()
                try:
                    n_local = conn.execute(
                        "SELECT COUNT(*) FROM my_collection").fetchone()[0]
                finally:
                    conn.close()
                if n_local:
                    self.q.put(("status", log(
                        f"Profile refresh: LPU lists your collection as empty "
                        f"right now — keeping the {n_local} saved lock(s). "
                        f"Click “Update profile” to apply the empty list.")))
                    return
            save_profile(uid, own, wish)
            self.q.put(("status", log(
                f"Profile refreshed: {len(own)} owned, "
                f"{len(wish)} wishlist.")))
            self.q.put(("profile_done", None))
        except ProfileKeyRejected as ex:
            # v6.2.11 (review B5): a refused token used to reach only the
            # status bar, overwritten by the catalog sync seconds later — the
            # collection then quietly stopped refreshing. Say it once.
            self.q.put(("status", log(f"Profile auto-refresh skipped: {ex}")))
            self.q.put(("lpu_access_refused", str(ex)))
        except Exception as ex:
            self.q.put(("status", log(f"Profile auto-refresh skipped: {ex}")))
        finally:
            self._profile_running = False
            if getattr(self, "_profile_rerun", False):
                self._profile_rerun = False
                self.q.put(("profile_rerun", None))

    def _start_sync(self):
        if str(self.sync_btn["state"]) == "disabled":
            return
        self.sync_btn.config(state="disabled")
        self.sync_btn.config(text="Working…")
        self._sync_running = True
        self.status.set("Downloading the LPU lock catalog… this can take 10–20 seconds.")
        threading.Thread(target=self._sync_worker, daemon=True).start()

    def _sync_worker(self):
        try:
            n, url = sync_lpu_catalog(lambda s: self.q.put(("status", s)))
            # (no cfg["lpu_synced"] stamp since v7.0.2, C14: nothing read it —
            # the catalog is refreshed on every launch anyway, and the profile
            # timestamp that IS shown is cfg["profile_synced"].)
            self.q.put(("status", log(
                f"✔ LPU catalog updated: {n} locks loaded. "
                f"Browse them in the Locks tab.")))
        except Exception as ex:
            self.q.put(("status", log(f"LPU sync failed: {ex}")))
        finally:
            self._sync_running = False
            self.q.put(("sync_reset", None))
            self.q.put(("sync_done", None))

    # ---- search
    def _check_for_updates(self, auto=False):
        if not auto:
            self.status.set("Checking for updates…")
        threading.Thread(target=self._update_worker, args=(auto,),
                         daemon=True).start()

    def _open_help_email(self):
        """Generate a diagnostic report, COPY the complete report text to the
        clipboard, and open a pre-filled GitHub issue page; the user describes
        the problem and just presses Ctrl+V to paste the full report (a URL
        can't safely carry the whole log, and the app can't type into the
        browser, so the clipboard bridges the gap). Name kept for history —
        it stopped drafting emails when reporting moved to GitHub."""
        try:
            subject, body, full_path = build_help_report()
        except Exception as ex:
            messagebox.showerror("Help", f"Couldn't build the report:\n{ex}")
            return
        # put the COMPLETE report on the clipboard so the user only pastes
        clip_ok = False
        try:
            with open(full_path, "r", encoding="utf-8",
                      errors="replace") as f:
                full_text = f.read()
            self.clipboard_clear()
            self.clipboard_append(full_text)
            self.update()   # hand the clipboard to Windows right away
            clip_ok = True
        except Exception:
            clip_ok = False
        if clip_ok:
            body = body.replace(
                "__REPORT_BANNER__",
                "\n"
                "============================================================\n"
                "  >>>  THE FULL REPORT IS ALREADY COPIED TO YOUR CLIPBOARD "
                " <<<\n"
                "  >>>  CLICK BELOW THIS LINE AND PRESS  Ctrl+V  TO PASTE IT "
                " <<<\n"
                "============================================================")
        else:
            body = body.replace(
                "__REPORT_BANNER__",
                "\n"
                "============================================================\n"
                "  The full diagnostics are below; the complete report is\n"
                "  also saved on this PC (see the path at the bottom).\n"
                "============================================================")
        # Open a pre-filled GitHub issue (the open-source way to report a
        # problem). The full diagnostics are also saved to disk and copied to
        # the clipboard as a fallback.
        link = (GITHUB_ISSUES_URL + "/new?title=" +
                urllib.parse.quote(subject) + "&body=" +
                urllib.parse.quote(body))
        opened = False
        try:
            opened = open_url(link)
        except Exception:
            opened = False
        if clip_ok:
            self.status.set(
                "Problem report ready \u2014 the full report is on your "
                "clipboard; paste it into the GitHub issue with Ctrl+V.")
        else:
            self.status.set(f"Problem report ready \u2014 full report saved to "
                            f"{full_path}")
        if not opened:
            extra = ("\n\nThe full report is already COPIED — just press "
                     "Ctrl+V in the email to paste it."
                     if clip_ok else
                     f"\n\nPlease attach this file:\n{full_path}")
            messagebox.showinfo(
                "Help",
                "Couldn't open the issue page automatically.\n\n"
                "Please open an issue at\n" + GITHUB_ISSUES_URL +
                "\nand describe the problem." + extra)

    def _auto_update_check(self):
        """Startup check, at most once per day: quietly looks for a newer
        release and only speaks up if one exists (offline/no-news are
        silent)."""
        today = datetime.date.today().isoformat()
        if self.cfg.get("last_update_check") == today:
            return
        self.cfg["last_update_check"] = today
        save_cfg(self.cfg)
        self._check_for_updates(auto=True)

    def _update_worker(self, auto=False):
        latest, lt, status = find_latest_version(
            lambda s: (None if auto else self.q.put(("status", s))))
        if status == "error":
            if auto:
                return   # silent when the startup check can't reach the server
            # Couldn't reach the server at all — don't claim they're current.
            self.q.put(("popup_info", (
                "Check for updates",
                "Couldn't reach the update server. Please check your internet "
                "connection and try again.")))
            return
        # status is "ok" (found a version) or "none" (reached, nothing found).
        # A newer version -> offer it; otherwise the user has the latest.
        if latest and lt > _version_tuple(VERSION):
            self.q.put(("update_available", latest))
        elif not auto:
            self.q.put(("popup_info", (
                "Up to date",
                f"You have the latest version (v{VERSION}).")))

    def _show_api_key_help(self, regrab=None):
        """The step-by-step guide. `regrab` (v7.0.2): the dialog that opened
        this one — Tk grabs don't stack, so it gets its grab back when the
        guide closes."""
        win = tk.Toplevel(self)
        win.title("Getting a Claude API key")
        win.configure(bg=self.C_PANEL)
        win.geometry("560x560")
        win.minsize(480, 420)
        win.resizable(True, True)
        win.transient(self); win.grab_set()
        tk.Label(win, text="How to get your Claude API key",
                 bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w", padx=20, pady=(18, 4))
        steps = (
            "Lock Hunter uses Anthropic's Claude API to run the live web "
            "searches. You need your own API key. Here's how:\n\n"
            "1.  Go to the Claude Developer Platform:\n"
            "        console.anthropic.com\n\n"
            "2.  Sign up or log in (this is a developer account, separate "
            "from a Claude.ai subscription).\n\n"
            "3.  Add a payment method under Billing and buy some credit. "
            "The API is pay-as-you-go — each AI lock search typically costs "
            "several US dollars, so budget for it.\n\n"
            "4.  Open the API keys page:\n"
            "        console.anthropic.com/settings/keys\n\n"
            "5.  Click 'Create Key', give it a name (e.g. 'Lock Hunter'), "
            "and copy the key. It starts with 'sk-ant-'.\n\n"
            "6.  Paste it into the key box (the AI web search pop-up, or "
            "Settings\u2026 \u2192 AI web search \u2192 Enter/Change API "
            "key) and press OK. It's stored locally on your computer "
            "only.\n\n"
            "Keep your key private — anyone with it can spend your credit."
        )
        # Buttons FIRST, anchored to the bottom, so they can never be the
        # thing that gets clipped — at the old fixed 560x420 the window needed
        # 510px and neither button was ever drawn, leaving a modal dialog with
        # no way out except the title bar.
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(side="bottom", anchor="w", padx=20, pady=16)
        msg = tk.Label(win, text=steps, bg=self.C_PANEL, fg=self.C_TEXT,
                       font=("Segoe UI", 10), justify="left", wraplength=520,
                       anchor="w")
        msg.pack(anchor="w", padx=20)
        def _close_help():
            try:
                win.destroy()
            except Exception:
                pass
            try:
                if regrab is not None and regrab.winfo_exists():
                    regrab.grab_set()
            except Exception:
                pass
        win.protocol("WM_DELETE_WINDOW", _close_help)
        FlatButton(btns, "Open the API keys page", kind="primary",
                   command=lambda: open_url(
                       "https://console.anthropic.com/settings/keys")).pack(side="left")
        FlatButton(btns, "Close", kind="subtle",
                   command=_close_help).pack(side="left", padx=(8, 0))

    def _clear_all(self):
        # Background workers started at launch (catalog sync at +1.5s, silent
        # profile refresh at +2.6s) would write the catalog and the profile
        # link straight back after the wipe. Refuse while any of them is in
        # flight rather than pretending to have erased everything.
        busy = [n for n, flag in (
            ("a search", getattr(self, "_search_running", False)),
            ("a hunt", getattr(self, "_wishlist_hunt_running", False)),
            ("the catalog update", getattr(self, "_sync_running", False)),
            ("the profile import", getattr(self, "_profile_running", False)),
            ("the owner scan", getattr(self, "_owners_loading", False)),
        ) if flag]
        if busy:
            messagebox.showinfo(
                "Lock Hunter",
                "Can't clear yet — " + " and ".join(busy) + " is still "
                "running, and it would write data back straight afterwards."
                "\n\nWait for it to finish (a few seconds after launch), "
                "then try again.")
            return
        # First confirmation
        if not messagebox.askyesno(
                "Clear all?",
                "This will completely reset Lock Hunter:\n\n"
                "•  Delete the local lock database (all locks + search results)\n"
                "•  Delete the activity log\n"
                "•  Remove your saved LPU profile link and imported "
                "collection\n"
                "•  Remove your saved Claude API key\n\n"
                "Do you want to continue?"):
            return
        # Second confirmation
        if not messagebox.askyesno(
                "Are you absolutely sure?",
                "This cannot be undone. Everything above will be permanently "
                "erased and you'll need to reconnect your profile (and "
                "re-enter your Claude API key if you use AI search).\n\n"
                "Click Yes to clear everything, or No to cancel."):
            return
        errors = []
        # 1) empty the database tables
        try:
            conn = db()
            # listing_history was missing here, so "Times seen", "Typical
            # price" and every deal flag survived a reset that promised a
            # clean slate.
            for tbl in ("locks", "my_collection", "listings", "searches",
                        "site_health", "priority_locks", "custom_locks",
                        "listing_history"):
                conn.execute(f"DELETE FROM {tbl}")
            self._broken_cache = None      # forget any red-site colouring
            self._priority_names = None
            conn.commit()
            try:
                conn.execute("VACUUM")     # actually give the disk space back
            except sqlite3.Error:
                pass
            conn.close()
        except Exception as ex:
            errors.append(f"database: {ex}")
        # 2) delete the log file
        try:
            if os.path.exists(LOG_PATH):
                os.remove(LOG_PATH)
        except Exception as ex:
            errors.append(f"log: {ex}")
        # 2b) delete the wishlist "already seen" baseline. Otherwise a full
        # reset would silently keep it, and the first "New Wishlist Search"
        # after re-importing a profile would diff against pre-reset data and
        # hide currently-listed wishlist locks as "already seen" — contrary to
        # this dialog's promise of a clean slate.
        try:
            if os.path.exists(_wl_seen_path()):
                os.remove(_wl_seen_path())
            self._wl_baseline = set()
        except Exception as ex:
            errors.append(f"wishlist baseline: {ex}")
        # 2c) the other on-disk leftovers a "complete reset" has to include:
        # the scraped roster of other collectors, the Bazaar baseline, the
        # crash log, and the thumbnail cache.
        for label, path in (
                ("owners cache", _owners_cache_path()),
                ("Bazaar baseline", os.path.join(APP_DIR, "bazaar_seen.json")),
                ("crash log", CRASH_LOG_PATH)):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception as ex:
                errors.append(f"{label}: {ex}")
        try:
            if os.path.isdir(IMG_DIR):
                for fn in os.listdir(IMG_DIR):
                    try:
                        os.remove(os.path.join(IMG_DIR, fn))
                    except OSError:
                        pass
        except Exception as ex:
            errors.append(f"image cache: {ex}")
        # 3) clear the saved profile + API key from config. Keep ONLY the
        # window geometry — everything else is user data or a stale marker.
        try:
            keep = {k: self.cfg[k] for k in
                    ("win_geometry", "win_zoomed") if k in self.cfg}
            self.cfg.clear()
            self.cfg.update(keep)
            save_cfg(self.cfg)
            _set_shipto_country("")
            if hasattr(self, "country_var"):
                self.country_var.set("(not set)")
        except Exception as ex:
            errors.append(f"settings: {ex}")
        # 4) reset in-memory state + UI
        try:
            self.key_var.set("")
            self.profile_var.set("")
            self.lock_var.set("")
            self._reload_lock_names()
            self._refresh_table()
            if hasattr(self, "locks_tree"):
                self._refresh_locks_table()
            if hasattr(self, "coll_belts"):
                self._refresh_collection_tab()
        except Exception as ex:
            errors.append(f"ui: {ex}")

        if errors:
            messagebox.showerror(
                "Cleared with issues",
                "Some items couldn't be cleared:\n\n" + "\n".join(errors))
        else:
            self.status.set("Cleared everything — database, log, profile "
                            "and Claude API key.")
            messagebox.showinfo(
                "Cleared",
                "Everything has been reset. Click 'Update LPU catalog' to "
                "reload the locks, then connect your LPU profile again "
                "(Locks tab → Update profile) and, if you use AI search, "
                "re-enter your Claude API key.")

    def _fit_status_text(self):
        """Trim the status line to the width it actually has. Tk labels do not
        elide, so a 200-character message simply grew the label and shoved the
        Export / Help / Check-for-updates links off the window — and those
        links are the only way to reach those features."""
        lbl = getattr(self, "status_label", None)
        if lbl is None:
            return
        try:
            avail = lbl.winfo_width()
            if avail <= 1:
                return
            full = self.status.get()
            font = tkfont.Font(font=lbl.cget("font"))
            if font.measure(full) <= avail - 28:
                if lbl.cget("text") != full:
                    lbl.config(text=full)
                return
            lo, hi = 0, len(full)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if font.measure(full[:mid] + " …") <= avail - 28:
                    lo = mid
                else:
                    hi = mid - 1
            lbl.config(text=full[:lo].rstrip() + " …")
        except Exception:
            pass

    def _show_scan_overlay(self, on):
        if not hasattr(self, "scan_overlay"):
            return
        try:
            if on:
                self.scan_overlay.place(relx=0.5, rely=0.5, anchor="center")
                self.scan_overlay.lift()
            else:
                self.scan_overlay.place_forget()
        except Exception:
            pass

    def _start_search(self):
        # Every search path funnels through here — the button, Enter, the
        # Locks-tab right-click, the Hunt-next double-click. They ALL have to
        # respect the one-writer rule: `listings` is cleared and rewritten by
        # whoever runs, so a second search on top of a hunt (or of another
        # search) silently deletes results the user is still looking at.
        if getattr(self, "_wishlist_hunt_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A hunt is already running — it would lose its results if a "
                "new search started now.\n\nCancel the hunt first (the button "
                "on the Locks tab), or wait for it to finish.")
            return
        if getattr(self, "_search_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A search is already running. Wait for it to finish — its "
                "results would be thrown away if a second one started now.")
            return
        lock_name = self.lock_var.get().strip()
        if not lock_name:
            messagebox.showwarning("Lock Hunter", "Enter or pick a lock name.")
            return
        if self.ai_var.get() and not self.key_var.get().strip():
            messagebox.showwarning(
                "Lock Hunter",
                "Enter your Claude API key first — or untick 'Use AI web "
                "search' for a free eBay + Bazaar search.")
            return
        self._search_running = True
        self.search_btn.config(state="disabled")
        # clear the old results from view and show the scanning message
        self._refresh_table()
        if hasattr(self, "scan_overlay"):
            self.scan_overlay.config(
                text="Extended scan in progress… (this can take a minute)")
        self._show_scan_overlay(True)
        # Also fan this lock's walled sites out to the browser extension. This
        # bumps the search generation and is a no-op unless the extension is
        # ticked AND connected — the fallback is simply: nothing changes.
        # The start stamp is taken BEFORE the hand-over: rows the extension
        # posts for this search carry a found_at at or after it, and the
        # worker's end-of-search swap keeps everything from this stamp on
        # (v7.0.2 — earlier the swap deleted them, see _worker).
        self._search_started_at = datetime.datetime.now().isoformat(
            timespec="seconds")
        self._dispatch_walled([lock_name])
        belt = self.belt_filter_var.get()
        belt = "" if belt == "All belts" else belt
        sales_map = {"Auction / secondhand": "Auction",
                     "Website sales": "Website", "Both": "Both"}
        # Condition is always "Both" (the New/Used selector was removed in
        # 4.5.4) — the plumbing still carries it so the AI prompt and the
        # searches log keep their shape.
        # Facebook is opt-in AND rate-limited (see _fb_gate_for_search).
        use_fb = self._fb_gate_for_search()
        args = (self.key_var.get().strip(), lock_name,
                "Both", self.pickup_var.get(), self.bazaar_var.get(),
                self.deep_var.get(), belt,
                sales_map.get(self.sales_var.get(), "Both"),
                self.ai_var.get(), use_fb)
        try:
            threading.Thread(target=self._worker, args=args, daemon=True).start()
        except Exception as ex:
            # never strand the one-writer flag if the thread can't start
            self._search_running = False
            self.search_btn.config(state="normal")
            self._show_scan_overlay(False)
            messagebox.showerror("Lock Hunter", f"Couldn't start the search: {ex}")

    def _kick_shipto_probe(self):
        """Start (once) the background job that opens each not-yet-checked eBay
        listing and records whether it ships to the user's country. Guarded so
        toggling the checkbox rapidly can't launch overlapping probes."""
        if not _SHIPTO["name"]:
            return
        if getattr(self, "_shipto_probing", False):
            return
        self._shipto_probing = True
        threading.Thread(target=self._shipto_probe_worker, daemon=True).start()

    def _shipto_probe_worker(self):
        """Open each eBay listing that has no ship-to verdict yet (capped for
        politeness), read its "Ships to" section, and STORE the verdict on the
        row ('yes'/'no'/'unknown'). Non-destructive: nothing is deleted, so the
        display filter can be toggled on and off freely. Undeterminable pages
        are recorded 'unknown' and are never hidden."""
        try:
            country = _SHIPTO["name"]
            sess = None
            n_yes = n_no = n_unk = done = 0
            SAFETY_CAP = 400          # never probe more than this in one drain
            # Drain in polite batches until no eBay row is left unclassified.
            # Looping (rather than one 40-row shot) means rows added by a
            # search that finished WHILE this probe was running still get
            # classified in the same run — no need for the user to re-toggle.
            while done < SAFETY_CAP:
                conn = db()
                try:
                    rows = list(conn.execute(
                        "SELECT url FROM listings WHERE site LIKE 'eBay%'"
                        " AND url IS NOT NULL AND url<>''"
                        " AND (shipto IS NULL OR shipto='')"
                        " LIMIT 40"))
                finally:
                    conn.close()
                urls = [r[0] for r in rows]
                if not urls:
                    break
                if sess is None:
                    self.q.put(("status", log(
                        f"Ship-to check: opening eBay listing(s) "
                        f"(do they ship to {country}?)…")))
                    sess, _tls = _ebay_session()
                for url in urls:
                    dom = urllib.parse.urlparse(url).netloc or "www.ebay.com"
                    verdict = None
                    try:
                        st, text = _ebay_get(sess, url, dom)
                        if st == 200 and text:
                            verdict = _ebay_ships_to(text)
                    except Exception:
                        verdict = None
                    val = "yes" if verdict is True else (
                        "no" if verdict is False else "unknown")
                    if val == "yes":
                        n_yes += 1
                    elif val == "no":
                        n_no += 1
                    else:
                        n_unk += 1
                    try:
                        c2 = db()
                        c2.execute("UPDATE listings SET shipto=? WHERE url=?",
                                   (val, url))
                        c2.commit()
                        c2.close()
                    except sqlite3.Error:
                        pass
                    done += 1
                    if done % 8 == 0:
                        self.q.put(("status", log(
                            f"  ship-to check: {done} listing(s) so far…")))
                    if done >= SAFETY_CAP:
                        break
                    time.sleep(0.35)
                # refresh as each batch lands so hidden rows disappear promptly
                self.q.put(("shipto_done", None))
            if done:
                self.q.put(("status", log(
                    f"Ship-to {country}: {n_no} won't ship here (hidden), "
                    f"{n_yes} confirmed, {n_unk} undetermined (kept).")))
        except Exception as ex:
            self.q.put(("status", log(f"Ship-to check failed: {ex}")))
        finally:
            self._shipto_probing = False
            self.q.put(("shipto_done", None))

    def _worker(self, key, lock_name, cond, excl, bazaar, deep=False, belt="",
                sales="Both", use_ai=True, use_fb=False):
        # the same second-resolution local ISO stamp _insert_listing_row
        # writes into found_at; taken in _start_search before the walled
        # hand-over so the swap below can tell this search's rows apart
        started = getattr(self, "_search_started_at", None) or \
            datetime.datetime.now().isoformat(timespec="seconds")
        conn = None
        sid = None
        ai_failed = False
        probed = {}       # {site: listings found} incl. zeros — site health
        attempts = {}     # {site: locks it was asked about}
        try:
            conn = db()
            # A new search replaces ALL previous results — but NOT yet. The
            # clear happens in the same transaction as the insert, at the very
            # end, so a failed/abandoned scan (or closing the window mid-sweep,
            # which hard-exits) leaves the previous results intact instead of
            # an empty table.
            cur = conn.execute(
                "INSERT INTO searches(lock_name,condition,exclude_pickup,results,started_at,status)"
                " VALUES(?,?,?,?,?,?)",
                (lock_name, cond, int(excl), 0, started, "running"))
            sid = cur.lastrowid
            conn.commit()
            self.q.put(("status", log(
                f"Search started: {lock_name} [{cond}] sales={sales} "
                f"excl_pickup={excl} bazaar={bazaar} extended={deep} "
                f"ai={use_ai}")))
            results = []
            # Expand the catalog name into every query to run: the name as
            # written, each slash-separated lock, and a broadened variant of
            # each (pin-count descriptors and numeric codes stripped) — so
            # e.g. "Dejo 7 pin" also searches "Dejo". See _search_terms.
            components = _search_terms(lock_name)
            if len(components) > 1:
                self.q.put(("status", log(
                    f"Expanding “{lock_name}” into {len(components)} "
                    f"searches: {', '.join(components)}")))
            bazaar_direct = None
            if bazaar:
                bazaar_direct = search_bazaar_direct(
                    lock_name, lambda s: self.q.put(("status", s)), belt=belt)
                if bazaar_direct is not None:
                    results.extend(bazaar_direct)
                    self.q.put(("status", log(
                        f"Lock Bazaar direct feed: {len(bazaar_direct)} match(es)")))
                else:
                    self.q.put(("status", log(
                        "Lock Bazaar feed unreachable; Claude will search it instead")))
            # Phase OVERLAP: the eBay lookups (API + direct page probe) and the
            # optional AI search are network work independent of the big
            # marketplace sweep, so they're launched in the background FIRST
            # and collected after the sweep — wall time becomes
            # max(sweep, eBay, AI) instead of their sum. Results are assembled
            # in the exact order of the old sequential flow (and the DB
            # de-dupes by url), so the OUTPUT is unchanged — only sooner.
            cb = lambda s: self.q.put(("status", s))
            comp_meta = [(comp, _origin_for_lock(comp),
                          "" if len(components) == 1 else f"[{comp}] ")
                         for comp in components]
            # eBay markets + direct domains run concurrently here; give them
            # enough workers to all overlap (I/O-bound, so extra threads just
            # wait on the network). No result change — same requests, sooner.
            phase_pool = concurrent.futures.ThreadPoolExecutor(max_workers=12)
            try:
                ebay_futs = []      # (log label, tag, future) in submit order
                for comp, comp_origin, tag in comp_meta:
                    # eBay Browse API (official) first when in scope —
                    # reliable, all marketplaces via one keyset. Merges with
                    # the scrape via dedupe. Inert unless credentials are set.
                    if sales in ("Auction", "Both") and ebay_api_enabled():
                        ebay_futs.append(("eBay API", tag, phase_pool.submit(
                            search_ebay_api, comp, cb,
                            deep=deep, origin=comp_origin)))
                    # Direct eBay probe: eBay's own search pages (origin
                    # domain first) so live listings surface even when search
                    # engines haven't indexed them. Skipped for New-only.
                    if sales in ("Auction", "Both"):
                        ebay_futs.append(("Direct eBay probe", tag,
                                          phase_pool.submit(
                                              search_ebay_direct, comp, cb,
                                              deep=deep, origin=comp_origin)))
                ai_futs = []
                if use_ai:
                    ai_bazaar = bazaar and bazaar_direct is None
                    # give the AI the component names too so it searches each
                    for comp, _o, _t in comp_meta:
                        ai_futs.append(phase_pool.submit(
                            call_claude, key,
                            build_prompt(comp, cond, excl,
                                         include_bazaar=ai_bazaar,
                                         deep=deep, sales=sales),
                            cb, deep=deep))
                        ai_bazaar = False   # only ask about the Bazaar once
                else:
                    self.q.put(("status", log(
                        "AI search skipped — free mode (eBay probe + Bazaar "
                        "only, no API credits used).")))
                # The no-key marketplace sweep runs on THIS thread, fully
                # overlapping the background phases above. Like the eBay
                # probes it only applies to Auction/secondhand scope —
                # "Website sales"-only searches skip it (same as before).
                extra_by_comp = {}
                if sales in ("Auction", "Both"):
                    for _ci, (comp, comp_origin, tag) in enumerate(comp_meta):
                        # Extra no-key probes: Catawiki, Leboncoin, Kleinanzeigen…
                        # attempts on the first component only (see the hunt
                        # worker) so an attempt means one LOCK, not one query.
                        try:
                            extra = run_extra_marketplace_probes(
                                comp, cb, origin=comp_origin, deep=deep,
                                probed=probed,
                                attempts=(attempts if _ci == 0 else None))
                            if extra:
                                extra_by_comp[comp] = extra
                                self.q.put(("status", log(
                                    f"{tag}Extra marketplace probes: "
                                    f"{len(extra)} candidate(s)")))
                        except Exception as ex:
                            self.q.put(("status", log(
                                f"marketplace probe error: {ex}")))
                # Collect eBay futures (old wording + old per-phase isolation).
                ebay_got = {}
                for label, tag, fut in ebay_futs:
                    try:
                        got = fut.result() or []
                        if got:
                            ebay_got.setdefault((tag, label), []).extend(got)
                            self.q.put(("status", log(
                                f"{tag}{label}: {len(got)} candidate(s)")))
                    except Exception as ex:
                        err = ("eBay API error" if label == "eBay API"
                               else "eBay probe error")
                        self.q.put(("status", log(f"{err}: {ex}")))
                # Assemble in the historical order: per component eBay API,
                # direct eBay, then that component's sweep results…
                for comp, comp_origin, tag in comp_meta:
                    results.extend(ebay_got.get((tag, "eBay API"), []))
                    results.extend(ebay_got.get((tag, "Direct eBay probe"), []))
                    results.extend(extra_by_comp.get(comp, []))
                # eBay counts toward site health too (it is the single biggest
                # source, and its markup changes like anyone else's)
                if ebay_futs:
                    _eb = sum(len(v) for v in ebay_got.values())
                    probed["eBay"] = probed.get("eBay", 0) + _eb
                    attempts["eBay"] = attempts.get("eBay", 0) + 1
                # …then the AI results, in component order. v7.0.2 (A7):
                # an AI failure — bad/expired key, 429/529, the 300 s
                # timeout, an unparseable answer — is reported and the free
                # sweep's results are KEPT. Until v7.0.1 it propagated and
                # the whole search was marked failed, throwing away a
                # minute of eBay + marketplace results with it.
                for fut in ai_futs:
                    try:
                        got = fut.result() or []
                    except Exception as ex:
                        ai_failed = True
                        self.q.put(("status", log(
                            f"AI search error (free results kept): {ex}")))
                        continue
                    # only listing objects can be verified/stored; anything
                    # else the model put in the array is dropped here too
                    results.extend(it for it in got if isinstance(it, dict))
            finally:
                phase_pool.shutdown(wait=False)
            # Facebook Marketplace: opt-in, SINGLE-LOCK only. Runs ONCE on the
            # original lock name (never per split-variant), sequential and
            # throttled inside the probe. Its results are marked preverified,
            # so verify_listings won't re-fetch them into a login wall.
            if use_fb:
                try:
                    fb = search_facebook_marketplace(lock_name, cb)
                    if fb:
                        results.extend(fb)
                        self.q.put(("status", log(
                            f"Facebook Marketplace: {len(fb)} candidate(s)")))
                except Exception as ex:
                    self.q.put(("status", log(
                        f"Facebook Marketplace error: {ex}")))
            # Verify each listing URL is live (drops 404/403/ended-eBay etc).
            before = len(results)
            # NOTE: the ship-to check is NO LONGER a destructive pre-scan step.
            # It now runs on demand as a reversible DISPLAY filter (the "ships
            # to me" checkbox on the results strip): toggling it probes eBay
            # rows, stores a per-listing verdict, and hides only the ones that
            # definitively don't ship here — so it can be turned on/off after a
            # scan without re-searching. The eBay Browse API deliveryCountry
            # filter (applied earlier when a country is set) still pre-narrows
            # the API path for free.
            results = verify_listings(
                results, lambda s: self.q.put(("status", s)))
            if before != len(results):
                self.q.put(("status", log(
                    f"Verification removed {before - len(results)} dead/ended "
                    f"listing(s); {len(results)} live.")))
            kept = 0
            # ONE transaction: swap the old results for the new ones. Either
            # the user ends up with this search's results or with the ones
            # they already had — never with an empty table. Only rows OLDER
            # than this search go: the walled-site rows the Chrome extension
            # posted for THIS search (_bridge_results inserts them as they
            # arrive, usually before the sweep is done) carry found_at >=
            # started and stay. Until v7.0.1 an unconditional DELETE wiped
            # them at "Search done".
            conn.execute("DELETE FROM listings WHERE COALESCE(found_at,'') < ?",
                         (started,))
            for it in results:
                # Pickup/meetup-only rows (shipping='no') are STORED now — the
                # "Exclude pickup / meetup-only" box hides them at display time
                # (_refresh_table), so it's a reversible post-scan toggle.
                try:
                    _insert_listing_row(conn, lock_name, it)
                    kept += 1
                except sqlite3.Error as e:
                    log(f"Could not store a listing for {lock_name}: {e}")
            _prune_listing_history(conn)
            conn.execute("UPDATE searches SET results=?, finished_at=?, status=? WHERE id=?",
                         (kept, datetime.datetime.now().isoformat(timespec="seconds"),
                          "ok (AI failed)" if ai_failed else "ok", sid))
            conn.commit()
            self.q.put(("status", log(
                f"Search done: {lock_name} -> {kept} listing(s) stored"
                + (" (AI search failed — free results only)" if ai_failed else ""))))
        except Exception as ex:
            # Best-effort: mark the search row as errored (if we got that far).
            if conn is not None and sid is not None:
                try:
                    conn.execute("UPDATE searches SET status=? WHERE id=?",
                                 (f"error: {ex}", sid))
                    conn.commit()
                except sqlite3.Error:
                    pass
            self.q.put(("status", log(f"Search FAILED: {ex}")))
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            # Fold this search into the per-site health counters (see
            # record_site_health). Wrapped so a health hiccup can never stop
            # the UI being restored below.
            try:
                # one lock: wins are recorded, blanks are NOT held against
                # anyone (see record_site_health)
                record_site_health(probed, attempts, locks_searched=1)
            except Exception:
                pass
            # ALWAYS re-enable the search button and clear the overlay, even if
            # the DB setup above threw — otherwise the UI would lock up.
            self.q.put(("done", None))

    # ---- event pump
    def _poll(self):
        try:
            self._poll_once()
        finally:
            # ALWAYS reschedule. If a queue handler raised, the exception is
            # reported by Tk's report_callback_exception, but the pump must
            # keep running or every future background result would be stranded
            # (buttons stuck disabled, overlays never clearing) until restart.
            self.after(150, self._poll)

    def _poll_once(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "status":
                    self.status.set(payload)
                elif kind == "done":
                    self._search_running = False
                    self.search_btn.config(state="normal")
                    self._show_scan_overlay(False)
                    self._refresh_table()
                    self._warn_broken_sites()
                    # If the "ships to me" filter is on, classify the fresh
                    # eBay rows now so the filter reflects this search too.
                    if (getattr(self, "shipto_var", None) is not None
                            and self.shipto_var.get() and _SHIPTO["name"]):
                        self._kick_shipto_probe()
                elif kind == "shipto_done":
                    self._refresh_table()
                elif kind == "scanmsg":
                    if hasattr(self, "scan_overlay"):
                        self.scan_overlay.config(text=payload)
                elif kind == "refresh_table":
                    # a 250-lock hunt posts one of these per lock; coalesce
                    self._debounced_refresh_table(400)
                elif kind == "wishlist_hunt_done":
                    self._show_scan_overlay(False)
                    self._refresh_table()
                    self._sync_hunt_wishlist_button()
                    self._sync_batch_hunt_button()
                    self._warn_broken_sites()
                elif kind == "sync_reset":
                    self.sync_btn.config(text="Update LPU catalog")
                elif kind == "profile_reset":
                    self.profile_btn.config(text="Update profile")
                elif kind == "sync_done":
                    self._priority_names = None
                    self.sync_btn.config(state="normal")
                    self._reload_lock_names()
                    if hasattr(self, "locks_tree"):
                        self._refresh_locks_table()
                    if hasattr(self, "coll_belts"):
                        self._refresh_collection_tab()
                    # a catalog sync can rename locks — repaint the results so
                    # the blue priority rows aren't left stale
                    if hasattr(self, "tree"):
                        self._refresh_table()
                elif kind == "profile_done":
                    self._priority_names = None
                    self.profile_btn.config(state="normal")
                    self._reload_lock_names()
                    if hasattr(self, "locks_tree"):
                        self._refresh_locks_table()
                    if hasattr(self, "coll_belts"):
                        self._refresh_collection_tab()
                    if hasattr(self, "tree"):
                        self._refresh_table()
                elif kind == "compare_results":
                    who, their_total, their_wish_total, rows = payload
                    self._compare_running = False
                    self.compare_btn.config(state="normal")
                    self.compare_btn.config(text="Compare")
                    self._populate_compare(who, their_total,
                                           their_wish_total, rows)
                    self.status.set(
                        f"Compared {who}'s collection \u2014 {len(rows)} "
                        f"match(es) on your wishlist.")
                elif kind == "compare_error":
                    self._compare_running = False
                    self.compare_btn.config(state="normal")
                    self.compare_btn.config(text="Compare")
                    title, body = payload
                    self.status.set(title)
                    messagebox.showerror(title, body)

                elif kind == "owners_loaded":
                    owners, oq = payload
                    self._owners_loading = False
                    self._owners_cache = owners
                    self._owners_loaded_at = datetime.datetime.now()
                    try:
                        save_owners_cache(owners)
                    except Exception:
                        pass
                    self.owners_btn.config(state="normal")
                    self.owners_btn.config(text="Search owners")
                    self.owners_refresh_btn.config(state="normal")
                    self.wishtop_btn.config(state="normal",
                                            text="Top wishlist owners")
                    self.status.set(f"Loaded {len(owners)} collections.")
                    mode = getattr(self, "_owners_load_mode", "search")
                    self._owners_load_mode = "search"
                    if mode == "wishtop":
                        self._show_wishlist_top_owners()
                    else:
                        lid = getattr(self, "_pending_owner_lock_id", None)
                        if oq or lid:
                            self.status.set(
                                f"Loaded {len(owners)} collections. "
                                "Searching\u2026")
                            self._run_owner_search(oq, lock_id=lid)
                elif kind == "owners_error":
                    self._owners_loading = False
                    self.owners_btn.config(state="normal")
                    self.owners_btn.config(text="Search owners")
                    self.owners_refresh_btn.config(state="normal")
                    self.wishtop_btn.config(state="normal",
                                            text="Top wishlist owners")
                    self._owners_load_mode = "search"
                    title, body = payload
                    self.status.set(title)
                    messagebox.showerror(title, body)
                elif kind == "owners_rerun":
                    rq, rlid = payload
                    if getattr(self, "_owners_cache", None):
                        self._run_owner_search(rq, lock_id=rlid,
                                               bazaar_retry=False)
                elif kind == "bazaar_top_rerun":
                    self._show_bazaar_top_sellers(bazaar_retry=False)

                elif kind == "bazaar_news":
                    lines = payload
                    n = len(lines)
                    shown = lines[:8]
                    body = "\n".join("\u2022 " + b for b in shown)
                    if n > len(shown):
                        body += f"\n\u2026and {n - len(shown)} more."
                    self.status.set(
                        f"{n} wishlist lock listing(s) are NEW on the LPU "
                        f"Lock Bazaar.")
                    messagebox.showinfo(
                        "New on the LPU Lock Bazaar",
                        f"Since you last opened Lock Hunter, {n} new Bazaar "
                        f"listing(s) match your wishlist:\n\n{body}\n\n"
                        "Open the lock in Lock Hunter and use the "
                        "\u201cOpen Lock Bazaar\u201d button to see them.")
                elif kind == "popup_info":
                    title, body = payload
                    messagebox.showinfo(title, body)
                elif kind == "update_available":
                    latest = payload
                    self.status.set(f"Update available: v{latest}")
                    if messagebox.askyesno(
                            "Update available",
                            f"A newer version is available: v{latest}\n"
                            f"(You have v{VERSION}.)\n\n"
                            "Open the download page now?"):
                        open_url(GITHUB_RELEASES_PAGE)
                elif kind == "popup_error":
                    title, body = payload
                    messagebox.showerror(title, body)
                elif kind == "profile_rerun":
                    # v6.2.11: an import requested while another was running
                    self._start_profile_import()
                elif kind == "profile_loaded":
                    # v7.0.1: the Settings… "LPU profile" label, if it is
                    # showing, now says the collection is really loaded
                    lbl = getattr(self, "_lpu_link_lbl", None)
                    if lbl is not None:
                        try:
                            lbl.config(text=self._lpu_link_status())
                        except tk.TclError:
                            pass
                elif kind == "lpu_access_refused":
                    # v6.2.11 (review B5) / v7.0.1: the silent startup refresh
                    # found LPU's profile service refusing Lock Hunter's own
                    # token. Once per session, say so plainly instead of
                    # leaving the collection silently frozen until noticed.
                    if not getattr(self, "_lpu_key_warned", False):
                        self._lpu_key_warned = True
                        messagebox.showerror(
                            "LPU profile service refused",
                            f"{payload}\n\nYour locally saved collection is "
                            f"untouched; it just can't refresh until this is "
                            f"sorted out.")
                elif kind == "thumb":
                    tname, img = payload
                    # ignore images that arrived late for a lock we left
                    if tname != self.lock_var.get().strip():
                        continue
                    if img is None:
                        self._thumb_ref = None
                        self.thumb_label.config(image="", text="no image")
                    else:
                        self._thumb_ref = ImageTk.PhotoImage(img)
                        self.thumb_label.config(image=self._thumb_ref, text="")
                elif kind == "locks_thumb":
                    tname, img = payload
                    # only apply if it's still the selected lock on the Locks tab
                    if tname != getattr(self, "_locks_thumb_current", ""):
                        continue
                    if img is None:
                        self._locks_thumb_ref = None
                        self.locks_thumb_label.config(image="", text="no image")
                    else:
                        self._locks_thumb_ref = ImageTk.PhotoImage(img)
                        self.locks_thumb_label.config(image=self._locks_thumb_ref,
                                                      text="")
                elif kind == "usd_rates":
                    # Record failure so _refresh_table's automatic
                    # _ensure_rates_async() call won't re-trigger a fetch and
                    # loop; user actions clear this via force=True.
                    self._rates_failed = not bool(payload)
                    if payload:
                        self.status.set("Exchange rates loaded.")
                    else:
                        self.status.set("Couldn't fetch exchange rates — "
                                        "USD estimates unavailable.")
                    self._refresh_table()
                elif kind == "bazaar_state":
                    checked_name, state = payload
                    # only act if the user is still on the same lock
                    if checked_name == self.lock_var.get().strip():
                        if state is True:
                            # confirmed entries in the bazaar for this lock ->
                            # clickable, light-blue.
                            self.bazaar_btn.set_highlight(self.C_BAZAAR)
                        elif state is False:
                            # feed read, no entries for this lock -> grey out.
                            self.bazaar_btn.set_enabled(False)
                        else:
                            # state is None: couldn't read the feed at all.
                            # Enable anyway so a momentary network hiccup doesn't
                            # hide a lock that may well be on the bazaar (the
                            # deep-link search still works).
                            self.bazaar_btn.set_highlight(self.C_BAZAAR)
        except queue.Empty:
            pass

    def _clear_results(self):
        # Wipe all stored search results (the listings table) and refresh.
        if not messagebox.askyesno(
                "Clear results?",
                "Remove all search results currently listed?\n\n"
                "(This clears the results table only — your lock catalog and "
                "owned/wishlist collection are not affected.)"):
            return
        try:
            conn = db()
            conn.execute("DELETE FROM listings")
            conn.commit()
            conn.close()
        except Exception as ex:
            messagebox.showerror("Lock Hunter", f"Could not clear results:\n{ex}")
            return
        self._refresh_table()
        self.status.set("Search results cleared.")

    def _usd_toggled(self):
        """USD checkbox: fetch rates in the background on first enable, then
        redraw. If rates can't be fetched, prices simply show without estimates."""
        self.cfg["show_usd"] = bool(self.usd_var.get())
        save_cfg(self.cfg)
        if self.usd_var.get() and not _rates_cache["rates"]:
            self.status.set("Fetching exchange rates…")
            self._ensure_rates_async(force=True)
            return
        self._refresh_table()

    def _ensure_rates_async(self, force=False):
        """Load USD exchange rates in the background if not already cached; when
        they arrive the poll loop calls _refresh_table (via the 'usd_rates'
        message). No-op if rates are present or a load is already in flight.
        Used by the price filter and the deal-score feature, which both need a
        USD-normalized price even when the 'Show USD estimate' box is off.

        If a prior fetch FAILED, this does NOT auto-retry — otherwise, with a
        price bound set and the network down, the fail→refresh→fetch→fail cycle
        would thrash forever. User actions (typing a price, toggling USD) pass
        force=True to clear that flag and try again."""
        if force:
            self._rates_failed = False
        if _rates_cache.get("rates"):
            return
        if getattr(self, "_rates_loading", False):
            return
        if getattr(self, "_rates_failed", False):
            return
        self._rates_loading = True

        def _w():
            try:
                ok = bool(_usd_rates())
            except Exception:
                ok = False
            self._rates_loading = False
            self.q.put(("usd_rates", ok))
        threading.Thread(target=_w, daemon=True).start()

    def _on_price_filter_changed(self):
        """A price bound was typed: make sure rates are loading (they refresh
        the table when they arrive) and refresh now so an already-loaded rate
        table filters immediately. force=True so a previously-failed fetch is
        retried on this explicit user action."""
        self._ensure_rates_async(force=True)
        self._refresh_table()

    def _sort_by(self, col):
        """Cycle a column's sort: ascending → descending → default order."""
        if self._sort_col != col:
            self._sort_col, self._sort_rev = col, False
        elif not self._sort_rev:
            self._sort_rev = True
        else:
            self._sort_col, self._sort_rev = None, False
        for c, base in self._res_heads.items():
            mark = ""
            if c == self._sort_col:
                mark = "  ▼" if self._sort_rev else "  ▲"
            self.tree.heading(c, text=base + mark)
        # remember the choice across launches (state is written eagerly —
        # there is no clean-close hook to save it in)
        self.cfg["results_sort_col"] = self._sort_col
        self.cfg["results_sort_rev"] = bool(self._sort_rev)
        save_cfg(self.cfg)
        self._refresh_table()

    def _export_search_xlsx(self):
        """Export the current Search results to an Excel file with columns:
        Lock name, Rarity (stars), Title, Price, Price (USD), Site, Seller
        (the LPU Bazaar username, where the source knows it), and a clickable
        hyperlink. Honors the SAME filters that shape the on-screen table — the
        name filter plus the three display toggles (ships-to, exclude pickup,
        lock results only) — so the export matches exactly what you see."""
        # Pull the same rows the results table shows (same WHERE clauses as
        # _refresh_table, so hidden rows are not exported).
        qy = ("SELECT lock_name,title,price,currency,site,url,seller,shipping,"
              "shipto,image_url FROM listings WHERE 1=1")
        # match the results view: "Never show again" listings stay out
        qy += " AND url NOT IN (SELECT url FROM hidden_listings)"
        params = []
        f = self.filter_var.get().strip()
        if f:
            qy += " AND lock_name LIKE ?"; params.append(f"%{f}%")
        if (getattr(self, "shipto_var", None) is not None
                and self.shipto_var.get() and _SHIPTO["name"]):
            qy += " AND NOT (site LIKE 'eBay%' AND COALESCE(shipto,'')='no')"
        if getattr(self, "pickup_var", None) is not None and self.pickup_var.get():
            qy += " AND LOWER(COALESCE(shipping,'')) <> 'no'"
        qy += (" ORDER BY (CASE WHEN site='LPU Lock Bazaar' THEN 0 ELSE 1 END),"
               " found_at DESC LIMIT 10000")
        try:
            conn = db()
            rows = list(conn.execute(qy, params))
            # lock name -> rarity stars, same map the results table uses (the
            # rarest variant's count wins when one name exists at several
            # belts; non-catalog searches simply get no stars).
            rarity_by_name = {}
            for nm, cnt in conn.execute(
                    "SELECT name, MIN(owner_count) FROM locks"
                    " WHERE owner_count IS NOT NULL GROUP BY name"):
                if nm:
                    rarity_by_name[_fold(nm)] = cnt
            conn.close()
        except sqlite3.Error as ex:
            messagebox.showerror("Export", f"Couldn't read results: {ex}")
            return
        # "Lock results only" is a Python display filter, so apply it here too
        # (rec: 0=lock_name, 1=title, 4=site) so the export matches the table —
        # including the blank-key exclusion.
        if getattr(self, "lockonly_var", None) is not None and self.lockonly_var.get():
            rows = [
                rec for rec in rows
                if str(rec[4] or "") == "LPU Lock Bazaar"
                or (not _is_key_blank(str(rec[1] or ""))
                    and not _is_parts_only(str(rec[1] or ""))
                    and (_search_has_lock_word(str(rec[0] or ""))
                         or _has_lock_context(
                             _strip_css_junk(str(rec[1] or "")))))
            ]
        # Price-range and site filters, same as the table (rec: 2=price,
        # 3=currency, 4=site), so the export matches exactly what's on screen.
        _pmin = _parse_price_bound(self.price_min_var.get()) \
            if hasattr(self, "price_min_var") else None
        _pmax = _parse_price_bound(self.price_max_var.get()) \
            if hasattr(self, "price_max_var") else None
        _crates = _rates_cache.get("rates")
        if (_pmin is not None or _pmax is not None) and _crates:
            def _keep_price(rec):
                u = _usd_estimate(rec[2], rec[3], _crates)
                if u is None:
                    return True
                if _pmin is not None and u < _pmin:
                    return False
                if _pmax is not None and u > _pmax:
                    return False
                return True
            rows = [r for r in rows if _keep_price(r)]
        _sel_site = (self.site_filter_var.get()
                     if hasattr(self, "site_filter_var") else "All sites")
        if _sel_site and _sel_site != "All sites":
            rows = [r for r in rows if str(r[4] or "") == _sel_site]
        if not rows:
            messagebox.showinfo(
                "Export", "No search results to export yet. Run a search first.")
            return

        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment
        except Exception:
            messagebox.showerror(
                "Export",
                "The Excel export needs the 'openpyxl' library, which isn't "
                "available in this build. Rebuild with the updated "
                "requirements, or let me know and I can switch export to CSV.")
            return

        default_name = "lock_search_" + datetime.datetime.now().strftime(
            "%Y%m%d_%H%M") + ".xlsx"
        path = filedialog.asksaveasfilename(
            title="Export Lock Search",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel workbook", "*.xlsx")])
        if not path:
            return   # user cancelled

        # Use current USD rates if the user has them loaded (or fetch-on-demand
        # isn't done here to keep export instant; USD is filled when available).
        rates = _rates_cache.get("rates")

        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Lock Search"
            # "Image" carries the photo URL this app ALREADY scraped during
            # the search — so downstream tools (Lock Lister) never have to
            # re-fetch marketplace pages that bot-wall plain scripts.
            headers = ["Lock name", "Rarity", "Title", "Price", "Price (USD)",
                       "Site", "Seller", "Listing", "Image"]
            ws.append(headers)
            hdr_font = Font(bold=True, color="FFFFFF")
            hdr_fill = PatternFill("solid", fgColor="C58A2E")
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=1, column=c)
                cell.font = hdr_font
                cell.fill = hdr_fill
                cell.alignment = Alignment(vertical="center")
            link_font = Font(color="0563C1", underline="single")

            for rec in rows:
                # rec also carries shipping/shipto at [7],[8] (display-filter
                # WHERE only) and image_url at [9].
                lock_name, title, price, currency, site, url, seller = rec[:7]
                image_url = str(rec[9] or "") if len(rec) > 9 else ""
                price_disp = " ".join(p for p in (str(price or "").strip(),
                                                  str(currency or "").strip())
                                      if p)
                usd_val = None
                if rates:
                    u = _usd_estimate(price, currency, rates)
                    _amt, cur = _parse_price(price, currency)
                    if u is not None and cur:
                        usd_val = round(u, 2)
                fk = _fold(lock_name or "")
                stars = (_rarity_stars(rarity_by_name[fk])
                         if fk in rarity_by_name else "")
                r = ws.max_row + 1
                ws.cell(row=r, column=1, value=lock_name or "")
                ws.cell(row=r, column=2, value=stars)
                ws.cell(row=r, column=3, value=title or "")
                ws.cell(row=r, column=4, value=price_disp)
                ws.cell(row=r, column=5,
                        value=(usd_val if usd_val is not None else ""))
                if usd_val is not None:
                    ws.cell(row=r, column=5).number_format = '$#,##0.00'
                ws.cell(row=r, column=6, value=site or "")
                ws.cell(row=r, column=7, value=str(seller or ""))
                # Clickable hyperlink: display the title (or "View listing"),
                # link to the URL — a real hyperlink, not raw text.
                link_cell = ws.cell(row=r, column=8)
                u = str(url or "").strip()
                if u.startswith("http"):
                    link_cell.value = "View listing"
                    link_cell.hyperlink = u
                    link_cell.font = link_font
                else:
                    link_cell.value = u
                ws.cell(row=r, column=9,
                        value=image_url if image_url.startswith("http") else "")

            # Reasonable column widths.
            widths = [26, 10, 46, 16, 13, 16, 18, 18, 40]
            for i, w in enumerate(widths, 1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
            ws.freeze_panes = "A2"
            wb.save(path)
        except Exception as ex:
            messagebox.showerror("Export", f"Couldn't write the file: {ex}")
            return

        n = len(rows)
        note = "" if rates else ("\n\n(Tip: tick 'Show USD estimate' before "
                                 "exporting to fill the Price (USD) column.)")
        if messagebox.askyesno(
                "Export complete",
                f"Exported {n} listing(s) to:\n{path}\n\nOpen the file now?"
                + note):
            try:
                os.startfile(path)   # Windows: open in Excel
            except Exception:
                open_url("file://" + path.replace("\\", "/"))

    def _refresh_table(self):
        # Reset the tick-tracking set BEFORE clearing rows: deleting selected
        # rows fires <<TreeviewSelect>>, and a clean prev keeps that sync from
        # chasing iids that are about to vanish.
        self._checked_rows = set()   # row iids change each render; start fresh
        for row in self.tree.get_children():
            self.tree.delete(row)
        self._row_urls = {}
        self._row_images = {}
        self._visible_titles = []   # raw titles on screen (for translation)
        # posted_at is appended LAST so rec[0..10] indices used below stay put.
        qy = ("SELECT lock_name,title,price,currency,condition,site,"
              "location,shipping,found_at,url,image_url,posted_at "
              "FROM listings WHERE 1=1")
        # "Never show again" (right-click): those exact listings stay stored
        # but never render, until Clear all (Locks tab) empties the table.
        qy += " AND url NOT IN (SELECT url FROM hidden_listings)"
        params = []
        f = self.filter_var.get().strip()
        if f:
            qy += " AND lock_name LIKE ?"; params.append(f"%{f}%")
        # "Ships to me" display filter: when ticked, hide only eBay rows we've
        # CONFIRMED won't ship to the user's country (shipto='no'). Unknown /
        # unchecked rows and every non-eBay row stay visible — never hide on
        # doubt. Reversible: unticking shows them again with no re-search.
        if (getattr(self, "shipto_var", None) is not None
                and self.shipto_var.get() and _SHIPTO["name"]):
            # COALESCE so a NULL (not-yet-probed) shipto is treated as "keep",
            # not hidden — SQL NULL would otherwise make NOT(...) evaluate NULL
            # and drop the row.
            qy += " AND NOT (site LIKE 'eBay%' AND COALESCE(shipto,'')='no')"
        # "Exclude pickup / meetup-only" display filter: when ticked, hide rows
        # the source marked as local-pickup-only (shipping='no'). Unknown/ships
        # rows stay. Reversible post-scan — the rows are stored either way.
        if getattr(self, "pickup_var", None) is not None and self.pickup_var.get():
            qy += " AND LOWER(COALESCE(shipping,'')) <> 'no'"
        # Default order: LPU Lock Bazaar first, then newest first.
        _RESULT_CEILING = 10000   # safety ceiling only; real result sets are
        #                           far smaller and show in full
        qy += (" ORDER BY (CASE WHEN site='LPU Lock Bazaar' THEN 0 ELSE 1 END),"
               f" found_at DESC LIMIT {_RESULT_CEILING}")
        conn = db()
        rows = list(conn.execute(qy, params))
        # "Lock results only" display filter (reversible post-scan toggle):
        # hide token-matching rows that don't look like actual lock/key
        # listings — e.g. a "Sol" sunglasses when hunting the "Sol 2500" lock.
        # Kept ALWAYS: LPU Lock Bazaar rows (curated locks) and rows whose
        # search name itself already carries a lock word. rec[0]=lock_name,
        # rec[1]=title, rec[5]=site. Mirrors the old scrape-time rule, just
        # applied at display so the box can flip on/off without re-searching.
        if getattr(self, "lockonly_var", None) is not None and self.lockonly_var.get():
            rows = [
                rec for rec in rows
                if str(rec[5] or "") == "LPU Lock Bazaar"
                or (not _is_key_blank(str(rec[1] or ""))
                    and not _is_parts_only(str(rec[1] or ""))
                    and (_search_has_lock_word(str(rec[0] or ""))
                         or _has_lock_context(
                             _strip_css_junk(str(rec[1] or "")))))
            ]
        # "Hide listings older than 6 months" display filter (reversible):
        # drop rows whose source gave a posted date (rec[11]) older than the
        # cutoff. Unknown/'' dates are KEPT — never hide on doubt. rec[11] is
        # the appended posted_at column.
        if getattr(self, "hide_old_var", None) is not None and self.hide_old_var.get():
            _cut = _posted_cutoff_iso()
            rows = [rec for rec in rows
                    if not _row_is_old(rec[11] if len(rec) > 11 else "", _cut)]
        # Rarity stars per catalog lock NAME for the Rarity column. When the
        # same name exists at several belts, the rarest variant's count is
        # used. Custom (non-catalog) searches simply show no stars.
        rarity_by_name = {}
        for nm, cnt in conn.execute(
                "SELECT name, MIN(owner_count) FROM locks"
                " WHERE owner_count IS NOT NULL GROUP BY name"):
            if nm:
                rarity_by_name[_fold(nm)] = cnt
        # LPU catalog image per folded name — the fallback thumbnail when a
        # listing has no image of its own.
        self._lpu_img_by_name = {}
        for nm, img in conn.execute(
                "SELECT name, image_url FROM locks"
                " WHERE image_url IS NOT NULL AND image_url <> ''"):
            if nm:
                self._lpu_img_by_name[_fold(nm)] = img

        usd_on = bool(getattr(self, "usd_var", None) and self.usd_var.get())
        # Cached rates are read for the PRICE FILTER and DEAL SCORE regardless
        # of the "Show USD estimate" checkbox (they both need a USD-normalized
        # price); the USD estimate is only DISPLAYED when the box is ticked.
        cached_rates = _rates_cache.get("rates")

        # --- Price-range filter (USD-normalized) ---
        pmin = _parse_price_bound(self.price_min_var.get()) \
            if hasattr(self, "price_min_var") else None
        pmax = _parse_price_bound(self.price_max_var.get()) \
            if hasattr(self, "price_max_var") else None
        if pmin is not None or pmax is not None:
            if not cached_rates:
                # can't normalize yet — load rates, which refreshes when ready;
                # keep every row for now (never hide on doubt)
                self._ensure_rates_async()
            else:
                def _in_band(rec):
                    u = _usd_estimate(rec[2], rec[3], cached_rates)
                    if u is None:
                        return True    # unparseable/unconvertible -> keep
                    if pmin is not None and u < pmin:
                        return False
                    if pmax is not None and u > pmax:
                        return False
                    return True
                rows = [r for r in rows if _in_band(r)]

        # --- Site filter: fill the dropdown from sites present now, then
        # narrow to the chosen one. Populated BEFORE applying so the list keeps
        # every available site; reset to "All sites" if the selection vanished.
        if hasattr(self, "site_filter_menu"):
            site_vals = sorted({str(r[5] or "") for r in rows if r[5]})
            # Sites that have gone quiet aren't in the results (that's the
            # symptom), so add them explicitly — otherwise the one thing you
            # need to see would be the one thing missing from the list.
            broken = self._broken_site_cache()
            extra = sorted(s for s in broken if s not in site_vals)
            choices = ["All sites"] + site_vals + extra
            self._rebuild_site_menu(choices, broken)
            if self.site_filter_var.get() not in choices:
                self.site_filter_var.set("All sites")
            sel_site = self.site_filter_var.get()
            if sel_site and sel_site != "All sites":
                rows = [r for r in rows if str(r[5] or "") == sel_site]

        # --- Deal score: median USD price per lock from listing_history.
        # Chunk the IN() query to stay under SQLite's host-parameter limit.
        median_by = {}
        if cached_rates and rows:
            names = list({str(r[0]) for r in rows if r[0]})
            hist = {}
            for cs in range(0, len(names), 400):
                chunk = names[cs:cs + 400]
                qm = ",".join("?" * len(chunk))
                try:
                    for ln, pr, curc in conn.execute(
                            "SELECT lock_name, price, currency FROM "
                            f"listing_history WHERE lock_name IN ({qm})",
                            tuple(chunk)):
                        u = _usd_estimate(pr, curc, cached_rates)
                        if u is not None:
                            hist.setdefault(_fold(ln or ""), []).append(u)
                except sqlite3.Error:
                    break
            for fk_, vals in hist.items():
                if len(vals) >= _DEAL_MIN_POINTS:
                    median_by[fk_] = _median(vals)
        conn.close()

        # Update the visible count (after ALL filters). If we somehow hit the
        # ceiling, say so honestly instead of silently truncating.
        _n = len(rows)
        if hasattr(self, "results_count_var"):
            if _n >= _RESULT_CEILING:
                self.results_count_var.set(f"showing first {_n:,} results")
            else:
                self.results_count_var.set(
                    f"{_n:,} result" + ("" if _n == 1 else "s"))

        rates = cached_rates if usd_on else None

        # Optional column sort (header click). Rows without a value for the
        # chosen column always sink to the bottom, whichever direction.
        # Rarity sorts by the underlying collector count, so ascending shows
        # the RAREST locks first (same convention as the Locks tab).
        if self._sort_col:
            def keyval(rec):
                if self._sort_col == "price":
                    u = _usd_estimate(rec[2], rec[3], rates or _rates_cache["rates"])
                    if u is not None:
                        return u
                    amt, _cur = _parse_price(rec[2], rec[3])
                    return amt
                if self._sort_col == "rarity":
                    return rarity_by_name.get(_fold(rec[0]))
                idx = {"lock": 0, "title": 1, "site": 5,
                       "loc": 6}[self._sort_col]
                v = (rec[idx] or "").strip()
                return v.lower() if v else None
            valued = [r for r in rows if keyval(r) is not None]
            blank = [r for r in rows if keyval(r) is None]
            valued.sort(key=keyval, reverse=self._sort_rev)
            rows = valued + blank

        # Priority locks float to the TOP, whatever else the table is ordered
        # by — that's the point of flagging one. Within the priority block and
        # within the rest, the order chosen above is preserved (sorted() is
        # stable), so a column sort still sorts both groups.
        pri_names = self._priority_name_set()
        _pf = {}
        def _isp(nm):
            """0 for a priority lock, 1 otherwise — computed once per distinct
            name. Matches on the accent-blind fold OR the plain case-folded
            key, so a lock named only in Japanese or Cyrillic (which folds to
            nothing) is still recognised."""
            nm = nm or ""
            v = _pf.get(nm)
            if v is None:
                f = _fold(nm)
                v = _pf[nm] = 0 if ((f and f in pri_names)
                                    or _pkey(nm) in pri_names) else 1
            return v
        if pri_names:
            rows = sorted(rows, key=lambda r: _isp(r[0]))

        for i, rec in enumerate(rows):
            price_disp = " ".join(p for p in (str(rec[2] or "").strip(),
                                              str(rec[3] or "").strip()) if p)
            if not price_disp or not str(rec[2] or "").strip():
                # listed anyway — price not readable. A currency with no
                # amount used to render as a bare "AUD" / "CAD", which reads
                # like a truncated price rather than a missing one.
                price_disp = "unknown"
            if usd_on and rates:
                u = _usd_estimate(rec[2], rec[3], rates)
                _amt, cur = _parse_price(rec[2], rec[3])
                if u is not None and cur and cur != "USD":
                    price_disp += f"  (~${u:,.0f})"
            fk = _fold(rec[0] or "")
            rar = _rarity_stars(rarity_by_name[fk]) if fk in rarity_by_name else ""
            # Deal flag: this listing is at/under 80% of the lock's median.
            is_deal = False
            med = median_by.get(fk)
            if med:
                u2 = _usd_estimate(rec[2], rec[3], cached_rates)
                if u2 is not None and u2 <= _DEAL_FACTOR * med:
                    is_deal = True
                    price_disp += "  ✓ deal"
            # Title cell shows the English translation (when "Translate
            # titles" is on and fetched) or a foreign-term gloss — display
            # only; filters used the raw title above.
            self._visible_titles.append(rec[1] or "")
            # `or ""` on every cell: a NULL location rendered as the literal
            # word "None" in the Location column.
            vals = ("☐", rec[0] or "", self._display_title(rec[1]), price_disp,
                    rec[5] or "", _display_location(rec[6]), rar)
            stripe = "even" if i % 2 else "odd"
            tags = (stripe, "deal") if is_deal else (stripe,)
            if pri_names and _isp(rec[0]) == 0:
                # priority beats the deal colour — it is the stronger signal
                tags = (stripe, "priority")
            iid = self.tree.insert("", "end", values=vals, tags=tags)
            self._row_urls[iid] = rec[9]
            self._row_images[iid] = (rec[10] or "", rec[0] or "")
        # fetch any missing translations in the background (no-op when the
        # checkbox is off, a fetch is running, or a scan is still filling
        # the table)
        self._maybe_translate_async()

    def _thumb_url_for(self, iid):
        """Image URL for a result row: ONLY the listing's own captured photo.
        We deliberately do NOT fall back to the LPU catalog image — that's a
        reference photo of the model, not the actual item for sale, so it's
        misleading. No listing photo -> no thumbnail."""
        listing_img, _name = getattr(self, "_row_images", {}).get(iid, ("", ""))
        return listing_img or ""

    def _thumb_motion(self, evt):
        iid = self.tree.identify_row(evt.y)
        if iid == self._thumb_row:
            return
        self._thumb_row = iid
        if self._thumb_after:
            try:
                self.after_cancel(self._thumb_after)
            except Exception:
                pass
            self._thumb_after = None
        if not iid:
            self._thumb_hide()
            return
        xr, yr = evt.x_root + 24, evt.y_root + 16
        self._thumb_after = self.after(300, lambda: self._thumb_show(iid, xr, yr))

    def _thumb_show(self, iid, xr, yr):
        if not HAVE_PIL:
            self._thumb_hide()
            return
        if iid != self._thumb_row:
            return
        url = self._thumb_url_for(iid)
        if not url:
            self._thumb_hide()
            return
        self._thumb_ensure_win(xr, yr)
        cached = self._thumb_cache.get(url)
        if cached is not None:
            self._thumb_set(cached)
            return
        if self._thumb_lbl:
            self._thumb_lbl.config(text="loading\u2026", image="")
        threading.Thread(target=self._thumb_fetch, args=(url, iid),
                         daemon=True).start()

    def _thumb_fetch(self, url, iid):
        # Fetch + decode off the main thread, but NEVER build the Tk PhotoImage
        # here — Tcl/Tk objects created on a background thread can crash the
        # process ("Tcl_AsyncDelete: async handler deleted by the wrong
        # thread") when they are later GC'd. Hand the decoded PIL image to the
        # main thread via after(); the PhotoImage is built there (same pattern
        # as _poll for result thumbnails).
        im = None
        try:
            import io
            r = requests.get(url, timeout=10,
                             headers={"User-Agent": _BROWSER_UA})
            if r.status_code == 200:
                im = Image.open(io.BytesIO(r.content))
                im.load()
                im.thumbnail((240, 240))
        except Exception:
            im = None

        def apply():
            photo = None
            if im is not None:
                try:
                    photo = ImageTk.PhotoImage(im)   # built on the main thread
                except Exception:
                    photo = None
            if photo is not None:
                # Cap the cache: a long session hovering many rows would other-
                # wise accumulate one Tcl-owned PhotoImage (~200KB) per image
                # forever. Keep the most-recent _THUMB_CACHE_MAX; evict oldest.
                _lru_put(self._thumb_cache, url, photo, _THUMB_CACHE_MAX)
            if (self._thumb_row == iid and self._thumb_win is not None
                    and self._thumb_win.winfo_exists()):
                if photo is not None:
                    self._thumb_set(photo)
                else:
                    self._thumb_hide()
        try:
            self.after(0, apply)
        except Exception:
            pass

    def _thumb_ensure_win(self, xr, yr):
        if self._thumb_win is None or not self._thumb_win.winfo_exists():
            self._thumb_win = tk.Toplevel(self)
            self._thumb_win.overrideredirect(True)
            try:
                self._thumb_win.attributes("-topmost", True)
            except Exception:
                pass
            self._thumb_lbl = tk.Label(
                self._thumb_win, bg=self.C_PANEL, fg=self.C_MUTE, bd=1,
                relief="solid", text="loading\u2026", padx=2, pady=2)
            self._thumb_lbl.pack()
        try:
            self._thumb_win.geometry(f"+{int(xr)}+{int(yr)}")
            self._thumb_win.deiconify()
        except Exception:
            pass

    def _thumb_set(self, photo):
        if (self._thumb_lbl and self._thumb_win is not None
                and self._thumb_win.winfo_exists()):
            self._thumb_img = photo
            self._thumb_lbl.config(image=photo, text="")

    def _thumb_hide(self):
        if self._thumb_after:
            try:
                self.after_cancel(self._thumb_after)
            except Exception:
                pass
            self._thumb_after = None
        if self._thumb_win is not None and self._thumb_win.winfo_exists():
            try:
                self._thumb_win.withdraw()
            except Exception:
                pass

    def _open_url(self, _evt):
        sel = self.tree.selection()
        if sel:
            url = getattr(self, "_row_urls", {}).get(sel[0])
            if url:
                open_url(url)

    def _results_context_menu(self, evt):
        """Right-click menu on the search results table: open, copy link, or
        remove the selected row(s) from the current results."""
        iid = self.tree.identify_row(evt.y)
        if not iid:
            return
        # With 0-1 rows selected, select just the clicked row (file-manager
        # behaviour). But when a multi-row set is already selected/checked, KEEP
        # it even if the click lands outside it — the checkboxes ARE the
        # selection, so a right-click should act on the whole checked set
        # (Open Listings / Remove N / Never-show N) instead of silently
        # collapsing to one row and dropping "Open Listings".
        sel = self.tree.selection()
        if iid not in sel and len(sel) <= 1:
            self.tree.selection_set(iid)
        n = len(self.tree.selection())
        menu = tk.Menu(self, tearoff=0, bg=self.C_PANEL2, fg=self.C_TEXT,
                       activebackground=self.C_ACCENT, activeforeground="#20140a",
                       bd=0)
        menu.add_command(label="Open listing",
                         command=lambda: self._open_url(None))
        menu.add_command(label="Copy link",
                         command=self._copy_selected_result_link)
        # "Open Listings" — opens the CHECKED rows' listings at once. Driven by
        # the checkbox column, not the row highlight. The 15-listing cap
        # applies only here (the open), never to selecting rows: when more than
        # 15 are checked the action stays enabled and opens the first 15.
        nchk = self._checked_count()
        if nchk >= 2:
            menu.add_separator()
            if nchk <= _OPEN_LISTINGS_MAX:
                menu.add_command(
                    label=f"Open Listings ({nchk})",
                    command=self._open_checked_listings)
            else:
                menu.add_command(
                    label=(f"Open first {_OPEN_LISTINGS_MAX} listings "
                           f"({nchk} checked)"),
                    command=self._open_checked_listings)
        if nchk >= 1:
            menu.add_command(label="Clear checkboxes",
                             command=self._clear_all_checks)
        menu.add_separator()
        menu.add_command(
            label=("Remove from results" if n <= 1
                   else f"Remove {n} from results"),
            command=self._remove_selected_results)
        # "Never show again" is the permanent cousin of Remove: Remove prunes
        # the row until the next scan re-finds it; this one filters that exact
        # listing out of every future view/export until Clear all (Locks tab).
        menu.add_command(
            label=("Never show again" if n <= 1
                   else f"Never show these {n} again"),
            command=self._never_show_selected)
        try:
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            menu.grab_release()

    # ---------- results checkboxes (unified with the row selection) ----------
    # The checkbox column and the native row highlight are the SAME set: the
    # tree's selection() is the single source of truth, and _sync_check_glyphs
    # keeps the ☐/☑ glyphs redrawn to match it. So "Open Listings" (which the
    # checkboxes drive) and Remove / Never-show (which the highlight drives)
    # always act on exactly the same rows — the whole point of unifying them.
    def _sync_check_glyphs(self, _evt=None):
        """Redraw each row's ☐/☑ glyph to match the current selection. Only the
        rows whose tick actually changed are touched (diffed against the
        last-synced set), so this stays cheap even on a full select-all."""
        try:
            sel = set(self.tree.selection())
        except tk.TclError:
            return
        prev = getattr(self, "_checked_rows", set())
        for iid in (prev - sel):
            if self.tree.exists(iid):
                self.tree.set(iid, "chk", "☐")
        for iid in (sel - prev):
            if self.tree.exists(iid):
                self.tree.set(iid, "chk", "☑")
        self._checked_rows = set(sel)

    def _checked_iids(self):
        """Selected (ticked) rows that still exist, in visible top-to-bottom
        order. Reads the selection directly — the ticks only mirror it."""
        sel = set(self.tree.selection())
        return [i for i in self.tree.get_children() if i in sel]

    def _checked_count(self):
        return len(self._checked_iids())

    def _on_results_click(self, evt):
        """A left-click in the checkbox column toggles that row in the
        selection (additive, like a checkbox) and swallows the click so it
        doesn't collapse the highlight to just that row. Clicks anywhere else
        behave normally — the <<TreeviewSelect>> sync keeps the ticks honest."""
        if self.tree.identify_region(evt.x, evt.y) != "cell":
            return None
        # the checkbox is the FIRST (leftmost) column
        if self.tree.identify_column(evt.x) != "#1":
            return None
        iid = self.tree.identify_row(evt.y)
        if not iid:
            return None
        if iid in self.tree.selection():
            self.tree.selection_remove(iid)
        else:
            self.tree.selection_add(iid)
        self._sync_check_glyphs()   # reflect now, don't wait for the event
        return "break"

    def _toggle_all_checks(self):
        """Checkbox-column header: select-all / deselect-all. Clears the whole
        selection when anything is selected, else selects EVERY row in the view
        (no cap — the 15-listing limit applies only when actually opening
        links, not to selecting rows)."""
        kids = self.tree.get_children()
        if not kids:
            return
        if self._checked_count():
            self._clear_all_checks()
        else:
            self.tree.selection_set(*kids)
            self._sync_check_glyphs()

    def _clear_all_checks(self):
        """Drop every tick = clear the selection, then redraw the glyphs."""
        sel = self.tree.selection()
        if sel:
            self.tree.selection_remove(*sel)
        self._sync_check_glyphs()

    def _open_checked_listings(self):
        """Open the checked rows' listings in the browser, de-duplicated, in
        table order, CAPPED at _OPEN_LISTINGS_MAX (the only place the 15 limit
        applies). When more than the cap are checked, opens the first 15 and
        says so, so nothing opens silently-truncated."""
        urls, seen = [], set()
        for iid in self._checked_iids():
            u = getattr(self, "_row_urls", {}).get(iid)
            if u and u not in seen:
                seen.add(u)
                urls.append(u)
        n_checked = len(urls)
        urls = urls[:_OPEN_LISTINGS_MAX]
        if not urls:
            return
        opened = 0
        for u in urls:
            if open_url(u):
                opened += 1
        try:
            if n_checked > _OPEN_LISTINGS_MAX:
                self.status.set(
                    f"Opened the first {opened} of {n_checked} checked "
                    f"({_OPEN_LISTINGS_MAX} max) in your browser.")
            else:
                self.status.set(f"Opened {opened} listing(s) in your browser.")
        except Exception:
            pass

    def _copy_selected_result_link(self):
        sel = self.tree.selection()
        if not sel:
            return
        url = getattr(self, "_row_urls", {}).get(sel[0])
        if url:
            try:
                self.clipboard_clear()
                self.clipboard_append(url)
                self.status.set("Listing link copied to clipboard.")
            except Exception:
                pass

    def _remove_selected_results(self):
        """Remove the selected row(s) from the current search results. Deletes
        them from the `listings` table (the live results view) by URL, then
        drops the rows from the table. `listing_history` is left intact — this
        prunes what's shown now, not the app's record that the listing was
        ever seen, so a fresh search can surface it again if it's still live."""
        sel = list(self.tree.selection())
        if not sel:
            return
        urls = [self._row_urls.get(iid) for iid in sel]
        urls = [u for u in urls if u]
        if urls:
            try:
                conn = db()
                conn.executemany(
                    "DELETE FROM listings WHERE url=?", [(u,) for u in urls])
                conn.commit()
                conn.close()
            except sqlite3.Error as ex:
                messagebox.showerror(
                    "Remove", f"Couldn't remove the listing(s): {ex}")
                return
        for iid in sel:
            self._row_urls.pop(iid, None)
            try:
                self.tree.delete(iid)
            except Exception:
                pass
        remaining = len(self.tree.get_children())
        removed = len(sel)
        self.status.set(
            f"Removed {removed} result{'' if removed == 1 else 's'} "
            f"({remaining} remaining).")

    def _never_show_selected(self):
        """'Never show again' on the selected result row(s): those EXACT
        listings (by canonical URL) stop appearing in the results view and
        the export — now and after every future scan — until 'Clear all' on
        the Locks tab. Only the selected listings are affected; other
        listings of the same lock keep showing."""
        sel = list(self.tree.selection())
        if not sel:
            return
        urls = [self._row_urls.get(iid) for iid in sel]
        urls = [u for u in urls if u]
        if not urls:
            return
        try:
            n = hide_listings(urls)
        except sqlite3.Error as ex:
            messagebox.showerror(
                "Never show again", f"Couldn't save the hide(s): {ex}")
            return
        for iid in sel:
            self._row_urls.pop(iid, None)
            try:
                self.tree.delete(iid)
            except Exception:
                pass
        self._sync_hidden_button()
        remaining = len(self.tree.get_children())
        self.status.set(
            f"Never showing {n} listing{'' if n == 1 else 's'} again "
            f"({remaining} remaining).  Undo: Locks tab → Clear all.")

    def _sync_hidden_button(self):
        """Keep the Locks-tab 'Clear all' button honest: label carries the
        live hidden count, and it's disabled when nothing is hidden."""
        btn = getattr(self, "clear_hidden_btn", None)
        if btn is None:
            return
        try:
            n = hidden_count()
        except Exception:
            n = 0
        btn.config(text=f"Clear all ‘Never show again’ ({n})")
        btn.set_enabled(n > 0)

    def _clear_hidden_listings(self):
        """'Clear all' (Locks tab): un-hide every 'Never show again' listing
        after a confirm, and refresh the results view so they reappear."""
        try:
            n = hidden_count()
        except Exception:
            n = 0
        if not n:
            self.status.set("Nothing is hidden — all results already show.")
            return
        if not messagebox.askyesno(
                "Clear all ‘Never show again’",
                f"Show {n} hidden listing{'' if n == 1 else 's'} again "
                f"everywhere (results view and exports)?"):
            return
        try:
            cleared = clear_hidden()
        except sqlite3.Error as ex:
            messagebox.showerror(
                "Clear all", f"Couldn't clear the hidden list: {ex}")
            return
        self._sync_hidden_button()
        self._refresh_table()
        self.status.set(
            f"Cleared — {cleared} listing{'' if cleared == 1 else 's'} "
            f"will show again.")



# ---------------------------------------------------------------------------
# Embedded icon data — moved to lockhunter/assets.py (v7.0.3). It was 1,177
# lines of base64 sitting in the middle of this file. The names are re-exported
# here because the test estate and any other caller still expect them.
# ---------------------------------------------------------------------------
from lockhunter.assets import _ICO_B64, _PNG256_B64
from lockhunter.assets import EMBEDDED_ASSETS as _EMBEDDED_ASSETS


# ------------------------------------------------- single instance (v6.2.8)
# Per Ferf: launching Lock Hunter while it is already running (usually
# minimized to the tray) used to start a SECOND copy. Now the first copy
# holds a loopback listener; a later launch finds it, sends one line, and
# quits — the running window comes back to the front instead. Deliberately a
# TCP socket rather than a Windows mutex: it doubles as the wake-up channel,
# needs no extra libraries, and a stale lock can't wedge future launches
# (nobody answers → the new launch simply starts). If some other program
# happens to own the port, the handshake fails and we start normally too.
_SINGLE_PORT = 47665
_SINGLE_HELLO = b"LOCKHUNTER SHOW\n"       # v6.2.8 wire format — still spoken
_SINGLE_OK = b"LOCKHUNTER OK\n"
# v6.2.11 (review B4): the version rides along in the handshake. A launcher
# knocks with ITS version first; a v6.2.11+ primary answers with its own, an
# older primary (which only knows the bare hello) answers nothing to it — the
# launcher then knocks the old way, so every mix of old/new launcher and
# primary still ends with exactly ONE running copy. And when the versions
# differ, the launcher can now say so instead of silently exiting (which read
# as "the update didn't apply" when an old copy sat in the tray).
_SINGLE_HELLO_V = b"LOCKHUNTER SHOW v"      # + version + b"\n"
_SINGLE_OK_V = b"LOCKHUNTER OK v"           # + version + b"\n"


class _SingleInstanceState:
    """v6.2.11 (review B2): shared between the serve thread and the Tk app.
    The serve thread starts the moment the port is ours — BEFORE the window
    is built — so a second launch during startup is answered at once instead
    of timing out and starting a duplicate. A knock that arrives before the
    app exists is parked in `pending`; _tray_poll drains it."""
    def __init__(self):
        self.app = None
        self.pending = False


_SINGLE = _SingleInstanceState()


def _single_instance_acquire():
    """Try to become THE instance. Returns the bound listening socket, or None
    when another Lock Hunter (or something else) already holds the port."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # SO_REUSEADDR only OFF Windows: there it means "bind despite
        # TIME_WAIT leftovers" (what we want after a wake-up handshake); on
        # Windows the same flag would let a SECOND copy bind alongside the
        # first, defeating the whole point.
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", _SINGLE_PORT))
        s.listen(5)
        return s
    except OSError:
        return None


def _single_knock(hello, timeout):
    """One connection to the primary: send `hello`, return the reply line
    (bytes, stripped; b"" when the other side just closed) or None when no
    connection could be made at all."""
    try:
        with socket.create_connection(("127.0.0.1", _SINGLE_PORT),
                                      timeout=timeout) as c:
            c.settimeout(timeout)
            c.sendall(hello)
            got = b""
            while len(got) < 64 and not got.endswith(b"\n"):
                chunk = c.recv(64)
                if not chunk:
                    break
                got += chunk
            return got.strip()
    except OSError:
        return None


def _single_instance_signal(timeout=2.0):
    """Ask an already-running Lock Hunter to show itself. Returns the running
    copy's VERSION string when a real Lock Hunter answered — "" for a copy
    older than v6.2.11, which brings itself to the front but doesn't say its
    version — or None when nobody did (start normally).

    Order (v6.2.11): the versioned hello first (a v6.2.11+ primary answers
    it and reports its version); if the port answered but not with a
    versioned OK, the v6.2.8 bare hello (an older primary shows itself and
    answers the bare OK). A foreign program on the port answers neither →
    None, as before."""
    hello_v = _SINGLE_HELLO_V + VERSION.encode("ascii", "replace") + b"\n"
    r = _single_knock(hello_v, timeout)
    if r is None:
        return None                       # nothing listening / refused
    if r.startswith(_SINGLE_OK_V):
        return r[len(_SINGLE_OK_V):].decode("ascii", "replace").strip()
    r = _single_knock(_SINGLE_HELLO, timeout)
    if r is not None and r == _SINGLE_OK.strip():
        return ""                         # an older Lock Hunter (< v6.2.11)
    return None


def _single_instance_serve(sock, state):
    """Daemon thread: each accepted connection that says hello gets an OK and
    raises the running window through the same request flag the tray menu
    uses (consumed on the Tk thread by _tray_poll — no Tk touched here).

    v6.2.11: `state` is the _SingleInstanceState — started right after the
    port is acquired, so knocks during startup are answered immediately (B2)
    and parked in state.pending until the window exists. Speaks both the
    bare v6.2.8 hello (answered with the bare OK, so an older launcher is
    satisfied) and the versioned one (answered with our version, B4)."""
    while True:
        try:
            c, _addr = sock.accept()
        except OSError:
            return
        try:
            c.settimeout(2.0)
            got = c.recv(64).strip()
            reply = None
            if got == _SINGLE_HELLO.strip():
                reply = _SINGLE_OK
            elif got.startswith(_SINGLE_HELLO_V):
                reply = _SINGLE_OK_V + VERSION.encode("ascii", "replace") + b"\n"
            if reply is not None:
                app = state.app
                if app is not None:
                    app._tray_req = "open"
                else:
                    state.pending = True
                c.sendall(reply)
                # let the OTHER side close first, so the TIME_WAIT lands on
                # the exiting launcher, not on our listening port
                try:
                    c.recv(16)
                except OSError:
                    pass
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass


def _single_instance_notice(running):
    """v6.2.11 (review B4): a launcher that found a DIFFERENT version already
    running tells the user (the running copy has just been brought to the
    front by the knock). `running` is its version, "" when it is older than
    v6.2.11. Best effort — any failure just exits quietly as before."""
    try:
        import tkinter as _tk
        from tkinter import messagebox as _mb
        mine = _version_tuple(VERSION)
        if running:
            theirs = _version_tuple(running)
            if theirs > mine:
                msg = (f"Lock Hunter v{running} is already running — it has "
                       f"been brought to the front.\n\nThat copy is NEWER "
                       f"than the v{VERSION} you just started, so there is "
                       f"nothing to do; you can delete this older copy.")
            else:
                msg = (f"Lock Hunter v{running} is still running — it has "
                       f"been brought to the front — so this v{VERSION} "
                       f"exited.\n\nTo switch to v{VERSION}: right-click the "
                       f"Lock Hunter tray icon → Exit (or close the old "
                       f"window for real), then start v{VERSION} again.")
        else:
            msg = (f"An older Lock Hunter (before v6.2.11) is still running "
                   f"— it has been brought to the front — so this "
                   f"v{VERSION} exited.\n\nTo switch to v{VERSION}: "
                   f"right-click the Lock Hunter tray icon → Exit (or close "
                   f"the old window for real), then start v{VERSION} again.")
        _root = _tk.Tk()
        _root.withdraw()
        try:
            # the knock has just raised the OTHER window (with a topmost
            # pulse) — keep this box on top of it or it can vanish behind
            _root.attributes("-topmost", True)
        except Exception:
            pass
        _mb.showinfo("Lock Hunter is already running", msg, parent=_root)
        _root.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    _leave_bundle_dir()
    _single_sock = _single_instance_acquire()
    if _single_sock is None:
        _running = _single_instance_signal()
        if _running is not None:
            # Another Lock Hunter is running and has just been asked to show
            # itself. If it is a different version, say so (v6.2.11);
            # either way nothing else to do here.
            if _running != VERSION:
                _single_instance_notice(_running)
            os._exit(0)
    else:
        # v6.2.11 (review B2): answer second launches from now on — before
        # the window exists — so a double-click during startup can't time
        # out and start a duplicate.
        threading.Thread(target=_single_instance_serve,
                         args=(_single_sock, _SINGLE), daemon=True).start()
        # v7.0.2: the leftover-_MEI sweep runs ONLY here, in the copy that
        # won the lock. A knock-and-exit relaunch (above) never sweeps, so it
        # can no longer strip the files out of the running copy's own bundle
        # folder (that took HTTPS down until a restart, v6.x–v7.0.1).
        _sweep_stale_bundle_dirs()
    _app = None
    try:
        _app = LockHunter()
        _SINGLE.app = _app          # knocks now raise the window directly
        _app.mainloop()
        # Normal exit (tray → Exit, or the X with no tray). The tray icon was
        # already deleted synchronously in _on_close_window; this repeat is a
        # no-op safety net for any other way out of mainloop (v6.2.11, B11).
        try:
            _app._tray_shutdown()
        except Exception:
            pass
        # Background scraping runs on
        # ThreadPoolExecutor workers, which are NON-daemon — Python would join
        # them at interpreter shutdown, keeping the process (and the taskbar /
        # Task-Manager entry) alive for the minutes an in-flight probe or AI
        # call takes to finish. All state is written eagerly (config on every
        # change, DB committed per operation), so exit hard and immediately.
        # NOTE: in a --windowed PyInstaller build there is no console, so
        # sys.stdout / sys.stderr are None — guard the flush or it raises
        # AttributeError and pops the crash dialog on every close.
        for _stream in (sys.stdout, sys.stderr):
            try:
                if _stream is not None:
                    _stream.flush()
            except Exception:
                pass
        os._exit(0)
    except SystemExit:
        raise
    except BaseException:
        # Fatal startup/mainloop error. Save a copy-pasteable crash log and try
        # to show it; fall back to printing (which any console/installer log
        # will capture).
        _path = write_crash_log(*sys.exc_info(), where="startup / mainloop")
        # v6.2.11 (review B11): take the tray icon(s) down synchronously
        # before the hard exit — a crash used to leave a ghost icon behind —
        # and give the single-instance port back so a relaunch can take it.
        try:
            if _app is not None:
                _app._tray_shutdown()
        except Exception:
            pass
        try:
            if _single_sock is not None:
                _single_sock.close()
        except Exception:
            pass
        try:
            import tkinter as _tk
            from tkinter import messagebox as _mb
            _root = _tk.Tk()
            _root.withdraw()
            _m = "Lock Hunter hit a fatal error and had to close.\n\n"
            if _path:
                _m += (f"A crash log was saved here:\n{_path}\n\n"
                       "Please open it, copy everything, and send it over so it "
                       "can be fixed.")
            _mb.showerror("Lock Hunter — startup error", _m)
            _root.destroy()
        except Exception:
            # Windowed build has no console (sys.stderr is None), so guard the
            # last-ditch print too.
            try:
                if sys.stderr is not None:
                    traceback.print_exc()
            except Exception:
                pass
        # HARD exit, mirroring the normal path above: once the tray has been
        # used, a non-daemon pystray thread exists, and plain sys.exit would
        # join it forever — a zombie process with a dead tray icon.
        os._exit(1)
