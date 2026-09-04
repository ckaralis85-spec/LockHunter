"""What the desktop hands the phone server.

One function per injected callback: read the collection, list the wishlist,
look up medians and rarity, hide a URL, record what a phone search found.
Keeping them here rather than on the GUI class is what lets the phone server
be constructed - and tested - with no window open."""
import datetime
import sqlite3
from lockhunter.belts import _rarity_stars
from lockhunter.config import load_cfg
from lockhunter.database import (
    _prune_listing_history, custom_lock_rows, db, hide_listings,
)
from lockhunter.logging_setup import log
from lockhunter.pricing import (
    _DEAL_MIN_POINTS, _median, _resolve_currency, _usd_estimate, _usd_rates,
)
from lockhunter.services.lpu_profile import fetch_other_profile
from lockhunter.text.location import _default_location
from lockhunter.text.lock_filter import _looks_like_lock_listing
from lockhunter.text.normalise import _fold, _norm_posted_at
from lockhunter.text.urls import _canon_listing_url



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
                # 'both' belongs in BOTH lists the phone receives — it is
                # one row here only because the Locks tab JOINs this table
                # and a second row would draw the lock twice.
                if st in ("own", "both"):
                    own.append(str(lid))
                if st in ("wishlist", "both"):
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
                    " WHERE m.status IN ('wishlist','both')"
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
