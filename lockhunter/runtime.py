"""Running as one app, on one machine, from a folder that unpacks itself.

Three things that are only about being a desktop program: a socket lock so a
second launch raises the first window instead of opening another, the sweep of
PyInstaller temp folders left behind by builds Windows could not clean up, and
the desktop shortcut and its content-hashed icon.

ORDER-SENSITIVE: the single-instance check has to happen before the bundle
sweep, or a second launch deletes the first one's unpack folder out from
under it."""
from lockhunter.assets import EMBEDDED_ASSETS as _EMBEDDED_ASSETS

import os
import shutil
import socket
import sys
import time
import webbrowser
from lockhunter.logging_setup import log
from lockhunter.paths import resource_path
from lockhunter.version import VERSION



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
    # Belt and braces on the scheme too. Storage refuses non-http(s) now, but
    # open_url is reached from the scrub gallery, the Bazaar column and the
    # phone as well, and on Windows webbrowser.open is ShellExecute — it will
    # cheerfully run a UNC path or a registered protocol handler.
    from lockhunter.text.urls import is_safe_url
    if not is_safe_url(url):
        log(f"Refused to open a non-web link: {str(url)[:120]!r}")
        return False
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


def open_local_file(path):
    """Open a file THIS APP just wrote, using the OS file association.

    v8.0.3. open_url refuses anything that is not http(s) — correct for a URL
    that arrived from a marketplace listing, and the reason the scrub gallery
    stopped opening in v8.0.2: it is a file:// link, so open_url logged
    "Refused to open a non-web link" and returned False, and the caller
    ignored the return value. No dialog, no browser, nothing. The four
    "Open the file now?" export paths had the same fallback and were broken
    the same way anywhere os.startfile does not exist.

    The scheme guard was never the right tool here. It exists to stop a
    hostile string from a web page reaching ShellExecute; a path this app
    computed, or one the user just picked in a Save dialog, is neither. So
    this is a separate door with its own, narrower rules:

      * it must be a real, existing FILE on this machine — not a URL, not a
        directory, not a registered protocol handler;
      * UNC paths are refused outright (\\server\share\...), because that
        is the one local-looking string that makes ShellExecute reach the
        network, and nothing this app writes lives there;
      * it goes to the OS file association, never to a browser — an .xlsx
        should land in Excel, and it keeps open_url the estate's single
        browser launcher, which audit_fixes_test pins by location.

    Returns True only when the opener was actually invoked, so callers can
    stop pretending a refused open succeeded."""
    p = str(path or "").strip()
    if not p:
        log("Refused to open an empty file path")
        return False
    if p.startswith("\\\\") or p.startswith("//"):
        log(f"Refused to open a network path: {p[:120]!r}")
        return False
    try:
        full = os.path.realpath(os.path.abspath(p))
    except Exception as e:
        log(f"Could not resolve {p[:120]!r}: {e}")
        return False
    if not os.path.isfile(full):
        log(f"Refused to open, not a file on this machine: {full[:120]!r}")
        return False
    try:
        _leave_bundle_dir()
    except Exception:
        pass
    try:
        starter = getattr(os, "startfile", None)
        if starter is not None:              # Windows
            starter(full)
        else:                                # macOS / Linux
            import subprocess
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, full],
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        log(f"Could not open {full[:120]!r}: {e}")
        return False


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
