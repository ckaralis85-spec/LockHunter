"""Keeping the local list of locks in step with LPU's.

The dataset is preferred; the belt-explorer HTML is the fallback for when it
moves or fails. Entries LPU has retired are pruned - but only above a floor,
because a sync that reads a truncated or half-served response must never be
allowed to delete the user's catalogue."""
import requests

import re
import sqlite3
import urllib.error
from lockhunter.belts import _canonical_belt
from lockhunter.database import db, reconcile_custom_locks
from lockhunter.logging_setup import log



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
