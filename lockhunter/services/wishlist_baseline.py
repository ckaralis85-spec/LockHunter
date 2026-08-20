"""What was already there last time, so NEW means new.

A wishlist hunt that flags everything it finds is noise after the first run.
This keeps the set of listing URLs seen on previous runs, so only genuinely
fresh ones are marked - and it is written atomically, because the app exits
with os._exit(0) and a half-written baseline would silently reset it."""
import datetime
import json
import os
from lockhunter.config import _write_json_atomic
from lockhunter.paths import APP_DIR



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
