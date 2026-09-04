"""The report to paste into a bug report.

Versions, paths, what is installed, what the database holds, which sites are
currently failing - assembled in one place so a user can send something
useful without being walked through a checklist."""
import os
import platform
from lockhunter.config import load_cfg
from lockhunter.database import db
from lockhunter.paths import APP_DIR, CRASH_LOG_PATH, LOG_PATH, ensure_dirs
from lockhunter.version import VERSION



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
                           " status IN ('own','both')").fetchone()[0]
        wsh = conn.execute("SELECT COUNT(*) FROM my_collection WHERE"
                           " status IN ('wishlist','both')").fetchone()[0]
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
