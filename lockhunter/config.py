"""config.json, and the atomic write every side-file uses.

Two rules hold here, both learned the hard way and both pinned by tests:

  * A config that cannot be READ is never silently replaced by defaults. The
    file holds the user's API key and profile link; starting from {} and
    saving would destroy both. A damaged file is copied aside and kept.
  * A config is never written in place. The app exits with os._exit(0), which
    kills daemon threads mid-write, and config is written from the UI thread
    on every toggle as well as from the sync and profile workers. Temp file +
    os.replace makes the swap atomic; a lock makes it serial.
"""
import json
import os
import shutil
import threading

from lockhunter import paths
from lockhunter.logging_setup import log

# CFG_PATH is read through the module for the same reason logging_setup reads
# LOG_PATH that way: assigning to it is how the app is pointed at a scratch
# config, and a from-import would silently ignore the assignment.

_CFG_LOCK = threading.Lock()


def load_cfg():
    try:
        with open(paths.CFG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        # Do NOT quietly start from {} — the next save would overwrite a file
        # that still holds the user's API key and profile link with defaults.
        # Keep the damaged file so it can be recovered by hand, and say so.
        try:
            bad = paths.CFG_PATH + ".corrupt"
            if os.path.exists(paths.CFG_PATH) and not os.path.exists(bad):
                shutil.copyfile(paths.CFG_PATH, bad)
                log(f"config.json is unreadable ({e}). A copy was kept as "
                    f"{os.path.basename(bad)}; starting from defaults.")
            else:
                log(f"config.json is unreadable ({e}); starting from defaults.")
        except Exception:
            pass
        return {}


def save_cfg(cfg):
    # Atomic (temp file + os.replace) AND serialized. Config is written from
    # the UI thread on every toggle/sort/window-move and from the sync and
    # profile worker threads, so a shared temp path let two writers interleave
    # — one os.replace'd a file the other had already renamed away
    # (FileNotFoundError straight into a crash dialog), and json.dump could
    # walk a dict another thread was mutating.
    paths.ensure_dirs()
    with _CFG_LOCK:
        snapshot = dict(cfg)
        tmp = f"{paths.CFG_PATH}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snapshot, f)
            os.replace(tmp, paths.CFG_PATH)
        except OSError as e:
            log(f"Could not save settings: {e}")
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass


def _write_json_atomic(path, payload):
    """Write JSON so a kill mid-write can never leave a half file.

    The app exits with os._exit(0), which kills daemon threads without
    unwinding — a plain open(path, "w") truncates first, so the side-files
    (wishlist baseline, owners cache, bazaar snapshot) could be found empty on
    the next launch and silently reset. Temp file + os.replace makes the swap
    atomic. Returns True on success."""
    tmp = None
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
            if tmp and os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False
