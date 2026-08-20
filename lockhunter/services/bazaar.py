"""The LPU Lock Bazaar, as the rest of the app sees it.

The feed itself is fetched in marketplaces/probes.py; this is the part the
GUI asks questions of - which entries match this lock, what image goes with
it - plus the small in-memory thumbnail cache."""
import requests

import re
from lockhunter.database import db
from lockhunter.marketplaces.probes import (
    _bz_belt, _bz_lock_id, _bz_lockname, _bz_make, _bz_model, _bz_price, _bz_seller,
)
from lockhunter.text.normalise import _fold, _lock_tokens, _match_tokens
from lockhunter.text.search_terms import _split_catalog_names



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

# LPU Lock Bazaar (lpulocks.com) — community marketplace
BAZAAR_URL = "https://lpulocks.com/#/lockbazaar"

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

def bazaar_entries_for_lock_id(lock_id, data):
    """All Bazaar listings for an exact LPU lock id — the precise match,
    since production rows embed the lock id they were validated against."""
    if not lock_id:
        return []
    return [e for e in (data or [])
            if isinstance(e, dict) and _bz_lock_id(e) == lock_id]

_BZ_SNAP_VER = 2   # bump when _bazaar_entry_key's format changes, so an old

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
