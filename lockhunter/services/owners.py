"""Who else owns this lock.

Read from the LPU belt explorer's public leaderboard and cached on disk,
because it is a large read and it changes slowly. Members who have not set a
display name are skipped rather than shown as a raw id."""
import requests

import datetime
import json
import os
from lockhunter.config import _write_json_atomic
from lockhunter.net.transport import _MP_UA, browser_get
from lockhunter.paths import APP_DIR



# ------------------------------------------------- LPU leaderboard / owners
# The public LPU leaderboard is a precomputed stats file (per-user OWNED counts,
# display names, privacy flags) — NOT the actual owned lock ids. The (hidden)
# Owners tab used it to list collectors; the per-collector collection reads
# that completed the picture came from LPU's database and were removed in
# v7.0.1 (see load_top_owners). fetch_leaderboard is kept: it is a plain LPU
# static file, and a future Owners revival would start from it.
#
# v8.0.6: LPU moved its static data (the leaderboard included) to a dedicated
# assets host; the old explore path stays as a transition fallback until LPU
# retires it. New host is primary.
#     old  https://explore.lpubelts.com/data/leaderboardData.json
#     new  https://assets.lpubelts.com/data/leaderboardData.json
LEADERBOARD_URL = "https://assets.lpubelts.com/data/leaderboardData.json"
LEADERBOARD_URLS = [LEADERBOARD_URL,
                    "https://explore.lpubelts.com/data/leaderboardData.json"]

def _is_no_display_name(name):
    """True if an owner's display name is missing or a known placeholder
    ('no display name', '(unknown)', empty). Such owners are hidden from the
    Owners results."""
    n = (name or "").strip().lower()
    return n in ("", "(unknown)", "unknown", "no display name",
                 "no displayname", "no name")

def fetch_leaderboard(status_cb=lambda s: None):
    """Fetch the public LPU leaderboard. Returns a list of per-user dicts with
    (at least) id/displayName/own(count)/privacy flags. Raises on failure.

    v8.0.6: the new assets host is tried first and the old explore host second
    (LEADERBOARD_URLS), so name resolution keeps working across LPU's host
    migration and through the overlap before the old host is turned off."""
    status_cb("Fetching the LPU leaderboard…")
    # v8.0.4: fetch as Chrome (browser TLS + headers via curl_cffi) — the same
    # bot-wall the user API can hit blocks name resolution here otherwise.
    last = None
    for url in LEADERBOARD_URLS:
        try:
            r = browser_get(url, timeout=30)
            if r.status_code != 200:
                last = RuntimeError(f"Leaderboard fetch failed (HTTP {r.status_code}).")
                continue
            data = r.json()
            if isinstance(data, dict):
                for k in ("leaders", "data", "leaderboard", "entries", "rows", "results"):
                    if isinstance(data.get(k), list):
                        data = data[k]
                        break
            if not isinstance(data, list):
                last = RuntimeError("Leaderboard data was not in the expected format.")
                continue
            return data
        except Exception as ex:
            last = ex
            continue
    raise last or RuntimeError("Leaderboard fetch failed.")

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
