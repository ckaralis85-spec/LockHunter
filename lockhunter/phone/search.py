"""The search the phone runs, which is the desktop's FREE path and nothing else.

No API key is involved and none is spent: the Lock Bazaar feed, eBay (the
official Browse API when credentials happen to be set, plus the direct page
probe) and the no-key marketplace sweep, over every expanded query component.

It runs synchronously on the server worker's thread and returns the same row
shape the desktop stores, de-duped by canonical URL. Every site failing
degrades to nothing rather than to an error.
"""
import concurrent.futures

from lockhunter.marketplaces.probes import (
    ebay_api_enabled, run_extra_marketplace_probes, search_bazaar_direct,
    search_ebay_api, search_ebay_direct,
)
from lockhunter.text.normalise import _origin_for_lock
from lockhunter.text.search_terms import _search_terms
from lockhunter.text.urls import _canon_listing_url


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
