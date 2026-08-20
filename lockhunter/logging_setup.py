"""The app log, the diagnostic log and the crash report.

lockhunter.log is the file the user is asked for when something goes wrong,
so writing to it must never itself be the thing that goes wrong. Every
function here is best-effort and swallows its own errors: a transient Windows
file lock (antivirus, backup) or a read-only home directory must not take
down a worker thread or a status update.
"""
import datetime
import os
import platform
import traceback

from lockhunter import paths
from lockhunter.version import VERSION

# Paths are read through the module (paths.LOG_PATH), never bound with a
# from-import. The whole test estate redirects the app by ASSIGNING to these
# names, and a from-import would freeze the value this module saw at import
# time — the assignment would appear to work while every write still went to
# the user's real ~/.lockhunter.


def log(msg):
    """Append one stamped line to lockhunter.log and RETURN it.

    The return value is not incidental — the usual call is
    self.q.put(("status", log(...))), which both records the line and shows
    it, so callers depend on getting the formatted text back even when the
    write fails."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {msg}"
    # Never let logging raise — many callers do self.q.put(("status", log(...)))
    # so a transient Windows file lock (antivirus/backup) or a missing dir must
    # not take down a worker or a status update. Best-effort write.
    try:
        paths.ensure_dirs()
        with open(paths.LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    return line


def _log_diag(msg):
    """Persist a scrape diagnostic to the saved log (lockhunter.log) so a
    zero-result eBay/marketplace probe can be diagnosed after the fact —
    per-probe status_cb messages only reach the live status bar, not the file."""
    try:
        log(msg)
    except Exception:
        pass


def _rotate_log(max_bytes=2_000_000, keep_bytes=1_000_000):
    """Cap the app log. lockhunter.log is append-only during a run; once at
    startup, if it has grown past `max_bytes`, keep only the newest
    `keep_bytes` (trimmed to a whole line) and drop the rest. The rewrite is
    atomic (temp file + os.replace), so a crash mid-rotation leaves the old
    log intact rather than a truncated one."""
    try:
        if os.path.getsize(paths.LOG_PATH) <= max_bytes:
            return False
    except OSError:
        return False               # no log yet — nothing to rotate
    try:
        with open(paths.LOG_PATH, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - keep_bytes))
            tail = f.read()
        nl = tail.find(b"\n")      # start at a whole line, not mid-line
        if nl != -1:
            tail = tail[nl + 1:]
        tmp = paths.LOG_PATH + ".tmp"
        with open(tmp, "wb") as f:
            f.write(b"[log rotated \xe2\x80\x94 older entries trimmed]\n")
            f.write(tail)
        os.replace(tmp, paths.LOG_PATH)
        return True
    except OSError:
        return False               # a locked/unreadable log is never fatal


def write_crash_log(exc_type, exc_value, exc_tb, where=""):
    """Append a full, copy-pasteable crash report to ~/.lockhunter/crash_log.txt
    and return its path. Best-effort: never raises. This matters because the
    built .exe runs with no console, so an unhandled error would otherwise
    vanish silently with nothing for the user to send back."""
    try:
        paths.ensure_dirs()
        with open(paths.CRASH_LOG_PATH, "a", encoding="utf-8") as f:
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
        return paths.CRASH_LOG_PATH
    except Exception:
        return None
