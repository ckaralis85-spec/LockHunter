"""The database: schema, migrations, and everything that reads or writes it.

One SQLite file under ~/.lockhunter, opened with WAL so the UI thread and the
background workers can touch it at once. init_db creates and migrates in one
place, and every migration is written to be safe to run again.

The rules worth knowing: price history is append-only and capped, a listing is
only kept in history if it looks like a lock, and 'never show again' is stored
by canonical URL so the same item hidden once stays hidden however it is found
again."""
import datetime
import os
import re
import sqlite3
import time
from lockhunter.logging_setup import log
from lockhunter.paths import DB_PATH, IMG_DIR
from lockhunter.pricing import _resolve_currency
from lockhunter.text.location import _default_location
from lockhunter.text.lock_filter import _looks_like_lock_listing
from lockhunter.text.normalise import _fold, _norm_posted_at
from lockhunter.text.urls import _canon_listing_url, _pkey, is_safe_url



def db():
    """Open a connection with the concurrency pragmas set. Schema creation and
    migration happen once via init_db() (called at startup), so this stays
    lightweight for the many times it's called during normal use."""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    # WAL + busy timeout let the background sync/import threads and the UI
    # touch the database concurrently without "database is locked" errors.
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.Error:
        pass
    return conn

def hide_listings(urls, conn=None):
    """'Never show again' for SPECIFIC listings: persist their canonical URLs
    so the results view and the export skip them from now on — including when
    a future scan finds the very same listing again (same canonical URL ->
    same row, still filtered). Only the exact listings given are hidden;
    other listings of the same lock are untouched. Returns how many were
    recorded. Undone only by clear_hidden() ("Clear all", Locks tab)."""
    urls = [_canon_listing_url(u) for u in urls if str(u or "").strip()]
    urls = [u for u in urls if u]
    if not urls:
        return 0
    own = conn is None
    if own:
        conn = db()
    try:
        now = datetime.datetime.now().isoformat(timespec="seconds")
        rows = []
        for u in urls:
            r = conn.execute(
                "SELECT lock_name,title,site FROM listings WHERE url=?",
                (u,)).fetchone()
            rows.append((u, (r[0] if r else "") or "", (r[1] if r else "") or "",
                         (r[2] if r else "") or "", now))
        conn.executemany(
            "INSERT OR REPLACE INTO hidden_listings"
            "(url,lock_name,title,site,hidden_at) VALUES(?,?,?,?,?)", rows)
        if own:
            conn.commit()
        return len(rows)
    finally:
        if own:
            conn.close()

def hidden_count(conn=None):
    """How many listings are currently 'Never show again'."""
    own = conn is None
    if own:
        conn = db()
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM hidden_listings").fetchone()[0]
    except sqlite3.Error:
        return 0
    finally:
        if own:
            conn.close()

def clear_hidden(conn=None):
    """'Clear all' (Locks tab): forget every 'Never show again' so those
    listings appear in the results view and export again. Returns how many
    were cleared."""
    own = conn is None
    if own:
        conn = db()
    try:
        n = conn.execute("SELECT COUNT(*) FROM hidden_listings").fetchone()[0]
        conn.execute("DELETE FROM hidden_listings")
        if own:
            conn.commit()
        return n
    finally:
        if own:
            conn.close()

def init_db():
    """Create tables if missing and run one-time migrations. Safe to call more
    than once, but intended to run just once at startup."""
    conn = db()
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS listings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lock_name TEXT, title TEXT, price TEXT, currency TEXT,
            condition TEXT, site TEXT, url TEXT UNIQUE, location TEXT,
            shipping TEXT, notes TEXT, found_at TEXT)""")
        # Append-only history of every listing ever found. Unlike `listings`
        # (the CURRENT results table, wiped at the start of each search), this
        # never gets cleared by searches — it keeps first-seen rows for future
        # features, pruned only by size.
        conn.execute("""CREATE TABLE IF NOT EXISTS listing_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lock_name TEXT, title TEXT, price TEXT, currency TEXT,
            condition TEXT, site TEXT, url TEXT UNIQUE, location TEXT,
            shipping TEXT, notes TEXT, found_at TEXT)""")
        # 4.5.9: listings carry the seller's username where the source knows
        # it (currently only LPU Lock Bazaar rows) — used by the Excel export.
        for _tbl in ("listings", "listing_history"):
            _lcols = [r[1] for r in conn.execute(f"PRAGMA table_info({_tbl})")]
            if "seller" not in _lcols:
                conn.execute(f"ALTER TABLE {_tbl} ADD COLUMN seller TEXT")
        # 4.7.3: listings carry the listing's own image URL where the source
        # exposes it (Facebook, eBay) — used for result thumbnails on hover.
        for _tbl in ("listings", "listing_history"):
            _lcols = [r[1] for r in conn.execute(f"PRAGMA table_info({_tbl})")]
            if "image_url" not in _lcols:
                conn.execute(f"ALTER TABLE {_tbl} ADD COLUMN image_url TEXT")
        # 6.1.x: the listing's OWN posted date (ISO 'YYYY-MM-DD...') where the
        # source exposes it — powers the "Hide listings older than 6 months"
        # display filter. '' when the source doesn't publish a date (most do
        # not — notably eBay), in which case the row is always SHOWN.
        for _tbl in ("listings", "listing_history"):
            _lcols = [r[1] for r in conn.execute(f"PRAGMA table_info({_tbl})")]
            if "posted_at" not in _lcols:
                conn.execute(f"ALTER TABLE {_tbl} ADD COLUMN posted_at TEXT")
        # 5.0.2: per-listing ship-to verdict for the "ships to me" display
        # filter. '' = not checked yet, 'yes'/'no'/'unknown' after probing the
        # eBay listing page. Stored (not applied destructively) so the filter
        # can be toggled on/off after a scan without re-searching.
        _lcols = [r[1] for r in conn.execute("PRAGMA table_info(listings)")]
        if "shipto" not in _lcols:
            conn.execute("ALTER TABLE listings ADD COLUMN shipto TEXT")
        # 5.1.3: "Never show again" — specific listings the user permanently
        # dismissed (right-click in results). The listing itself stays in
        # `listings`/`listing_history`, so re-finds still dedupe and history
        # stays honest; it is only FILTERED from the results view and the
        # export, until "Clear all" on the Locks tab empties this table.
        conn.execute("""CREATE TABLE IF NOT EXISTS hidden_listings(
            url TEXT PRIMARY KEY, lock_name TEXT, title TEXT, site TEXT,
            hidden_at TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS searches(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lock_name TEXT, condition TEXT, exclude_pickup INTEGER,
            results INTEGER, started_at TEXT, finished_at TEXT, status TEXT)""")
        # Per-marketplace health, accumulated from ordinary searches. A site
        # whose HTML changes stops parsing silently — the sweep still
        # "succeeds" and the other sites still return hits — so this tracks
        # which sites keep coming back empty while the rest deliver.
        conn.execute("""CREATE TABLE IF NOT EXISTS site_health(
            site TEXT PRIMARY KEY, ok_count INTEGER DEFAULT 0,
            zero_streak INTEGER DEFAULT 0, last_ok_at TEXT,
            last_seen_at TEXT, notified INTEGER DEFAULT 0,
            sessions INTEGER DEFAULT 0)""")
        try:      # added after the table shipped
            _sh = [r[1] for r in conn.execute("PRAGMA table_info(site_health)")]
            if "sessions" not in _sh:
                conn.execute("ALTER TABLE site_health ADD COLUMN"
                             " sessions INTEGER DEFAULT 0")
        except sqlite3.Error:
            pass
        conn.execute("""CREATE TABLE IF NOT EXISTS locks(
            id TEXT PRIMARY KEY, name TEXT, belt TEXT,
            image_url TEXT, page_url TEXT, source TEXT, belt_full TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS my_collection(
            lock_id TEXT PRIMARY KEY, status TEXT)""")
        # Locks you're actively chasing. Deliberately a SEPARATE table rather
        # than another my_collection status, because priority is orthogonal —
        # a lock can be owned, wishlisted, neither, and still be a priority.
        conn.execute("""CREATE TABLE IF NOT EXISTS priority_locks(
            lock_id TEXT PRIMARY KEY, added_at TEXT)""")
        # Locks that aren't in the LPU catalog at all, typed in by hand on the
        # Locks tab. They exist ONLY as priorities — deliberately kept out of
        # the `locks` table so they can never skew "% of the catalog owned",
        # the belt counts, or the Search tab's lock list. Keyed on the FOLDED
        # name so "abloy 341" and "Abloy 341" are the same entry.
        conn.execute("""CREATE TABLE IF NOT EXISTS custom_locks(
            key TEXT PRIMARY KEY, name TEXT, added_at TEXT)""")
        # Every "how often have I seen this lock, and for how much?" query
        # filters listing_history by lock_name, and the Collection tab runs
        # one per wishlist lock — 250 full scans of ~25k rows on the UI
        # thread, ~410ms. With this index the whole pass is ~8ms.
        for ddl in (
                "CREATE INDEX IF NOT EXISTS ix_hist_lock"
                " ON listing_history(lock_name)",
                "CREATE INDEX IF NOT EXISTS ix_listings_lock"
                " ON listings(lock_name)",
                "CREATE INDEX IF NOT EXISTS ix_coll_status"
                " ON my_collection(status)",
                "CREATE INDEX IF NOT EXISTS ix_locks_name"
                " ON locks(name)"):
            try:
                conn.execute(ddl)
            except sqlite3.Error:
                pass
        # --- migration: older versions declared locks.name UNIQUE, which breaks
        # the LPU sync (the catalog legitimately repeats a name across belts).
        # If we detect that old schema, rebuild the table without the constraint.
        try:
            ddl = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='locks'"
            ).fetchone()
            # Match the constraint, not the word: a future column literally
            # named e.g. "unique_key" must not re-arm this rebuild.
            if ddl and re.search(r"\bUNIQUE\b", ddl[0] or "", re.I) \
                    and "PRIMARY KEY" in (ddl[0] or "").upper() \
                    and re.search(r"name\s+TEXT\s+UNIQUE", ddl[0] or "", re.I):
                have = [r[1] for r in conn.execute("PRAGMA table_info(locks)")]
                # Carry over EVERY column the old table had. Hard-coding six
                # of them silently reset belt_full (Black sub-tiers) and
                # owner_count (rarity stars) to NULL for the whole catalog.
                carry = [c for c in ("id", "name", "belt", "image_url",
                                     "page_url", "source", "belt_full",
                                     "owner_count") if c in have]
                types = {"owner_count": "INTEGER"}
                defs = ", ".join(
                    ("id TEXT PRIMARY KEY" if c == "id"
                     else f"{c} {types.get(c, 'TEXT')}") for c in carry)
                cols = ", ".join(carry)
                conn.executescript(f"""
                    PRAGMA foreign_keys=off;
                    BEGIN;
                    CREATE TABLE locks_new({defs});
                    INSERT OR IGNORE INTO locks_new({cols})
                        SELECT {cols} FROM locks;
                    DROP TABLE locks;
                    ALTER TABLE locks_new RENAME TO locks;
                    COMMIT;
                    PRAGMA foreign_keys=on;
                """)
                log("Migrated the locks table off the old UNIQUE(name) "
                    f"constraint, carrying {len(carry)} column(s).")
        except sqlite3.Error as e:
            log(f"locks-table migration skipped: {e}")
        # Add belt_full (full belt incl. Black sub-tier like "Black 3") if the
        # column doesn't exist yet. `belt` stays canonical ("Black") for
        # filters/colors; belt_full is populated on the next catalog sync.
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(locks)")]
            if "belt_full" not in cols:
                conn.execute("ALTER TABLE locks ADD COLUMN belt_full TEXT")
            # How many LPU members OWN this lock — the "rarity" number. v8.0.4:
            # sourced from LPU's stats API ownCount (owned-only); before that it
            # was collectionStatsById, which mixed own+wishlist. Filled on
            # catalog sync; NULL until then.
            if "owner_count" not in cols:
                conn.execute("ALTER TABLE locks ADD COLUMN owner_count INTEGER")
        except sqlite3.Error:
            pass
        conn.commit()
    finally:
        conn.close()

_POSTED_MONTHS = 6           # "older than 6 months" cutoff for the filter

def _posted_cutoff_iso(now=None):
    """The ISO date 6 months before `now`. Listings whose posted_at is a real
    date EARLIER than this are 'older than 6 months'."""
    now = now or datetime.datetime.now()
    month = now.month - _POSTED_MONTHS
    year = now.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    day = min(now.day, 28)       # clamp so Feb/short months never overflow
    return datetime.date(year, month, day).isoformat()

def _row_is_old(posted_at, cutoff_iso):
    """True only when we KNOW the listing's date AND it predates the cutoff.
    Unknown/'' posted_at -> False (always shown), per the display rule."""
    p = _norm_posted_at(posted_at)
    return bool(p) and p < cutoff_iso

def _insert_listing_row(conn, lock_name, it):
    """Insert one found listing into the current-results table (`listings`,
    wiped per search) and — only when it actually looks like a lock — into
    the append-only `listing_history` (never wiped by searches; keeps the
    first-seen row per url). Returns True if the row was NEW in `listings`
    (i.e. not an already-present url).

    Why history is filtered but `listings` is not: the results table's "Lock
    results only" box is a REVERSIBLE display toggle, so every candidate must
    stay in `listings` for the user to un-hide. History is different — it is
    permanent and it feeds the deal-score median, "Times seen" and "Typical
    price". Letting non-lock noise in there is what made a generic catalog
    name like "Bond" report 663 sightings and a meaningless typical price."""
    # Refuse anything that is not plain http(s) BEFORE it can reach the table.
    # A stored row is one double-click away from ShellExecute on Windows, and
    # Bazaar rows skip verify_listings entirely, so this is the only gate they
    # ever pass through.
    if not is_safe_url((it or {}).get("url")):
        return False
    site = it.get("site", "")
    price = str(it.get("price", ""))
    ship = str(it.get("shipping", "unknown")).lower()
    # Resolve a bare "$"/"kr" against the marketplace's own currency before
    # storing, so every downstream consumer (USD column, price filter, deal
    # median, export) sees the right one.
    cur = _resolve_currency(price, it.get("currency", ""), site)
    vals = (lock_name, it.get("title", ""), price,
            cur, str(it.get("condition", "")).lower(),
            site, _canon_listing_url(it.get("url", "")),
            _default_location(site, it.get("location")),
            ship, it.get("notes", ""), str(it.get("seller", "") or ""),
            str(it.get("image", "") or ""),
            datetime.datetime.now().isoformat(timespec="seconds"),
            _norm_posted_at(it.get("posted_at", "")))
    before = conn.total_changes
    conn.execute(
        "INSERT OR IGNORE INTO listings(lock_name,title,price,currency,"
        "condition,site,url,location,shipping,notes,seller,image_url,found_at,"
        "posted_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
    is_new = conn.total_changes > before
    if _looks_like_lock_listing(lock_name, it.get("title", ""), site):
        try:
            conn.execute(
                "INSERT OR IGNORE INTO listing_history(lock_name,title,price,"
                "currency,condition,site,url,location,shipping,notes,seller,"
                "image_url,found_at,posted_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
        except sqlite3.Error:
            pass   # history is best-effort; never break live results for it
    return is_new

# --------------------------------------------------------- site health
# A marketplace parser reads HTML somebody else controls. When a site
# redesigns, the parser quietly returns nothing: the sweep still succeeds,
# other sites still deliver, and the only symptom is fewer results than there
# should be. These counters turn that silence into something visible, using
# the searches you already run instead of a separate check.
#
# The judgement is deliberately conservative — a site returning nothing is
# usually just "this lock isn't listed there":
#   * health is recorded ONCE PER SEARCH (a wishlist hunt over 255 locks
#     counts as one session, and a working site will surface something across
#     255 locks), never once per lock;
#   * a blank is only held against a site when the session was PRODUCTIVE —
#     at least _HEALTH_MIN_SITES other sites delivered — so a sweep for an
#     obscure lock that finds almost nothing anywhere blames nobody;
#   * a site must have delivered before (_HEALTH_MIN_OK) to be judged at all,
#     so a site that is simply never stocked is never flagged;
#   * one good result clears the streak instantly.
_HEALTH_MIN_OK = 4        # must have delivered this often historically

_HEALTH_ZERO_STREAK = 5   # …then come back empty this many big sweeps running

_HEALTH_MIN_SITES = 3     # a sweep only counts if this many sites delivered…

_HEALTH_MIN_FRAC = 0.35   # …and that's at least this share of the sites tried

_HEALTH_MIN_LOCKS = 20    # …and only a sweep of at least this many locks may

#                           hold a blank against a site (see below)
_HEALTH_MIN_RATE = 0.5    # a site is only judged if it normally delivers —

def record_site_health(probed, attempts=None, locks_searched=1, conn=None):
    """Fold one search session into the health counters. `probed` maps every
    site ATTEMPTED to how many listings it returned (0 included — that's the
    whole point); `attempts` maps it to how many locks it was actually asked
    about.

    A win always counts. A BLANK is only ever held against a site when all
    three of these hold, because "this lock isn't listed there" is by far the
    likeliest reason a site returns nothing:
      * the session swept at least _HEALTH_MIN_LOCKS locks — one search for
        one lock says nothing about the ~45 sites that didn't stock it, and
        this is what stops an ordinary search (or a cancelled hunt that got
        two locks in) from condemning the whole marketplace list;
      * the session was PRODUCTIVE — _HEALTH_MIN_SITES other sites delivered,
        so the sweep itself clearly worked;
      * the site was asked about enough locks itself — origin-specific probes
        like OLX (pt) only run for the handful of locks from that country, so
        they are never judged on that tiny sample.

    `sessions` counts the sweeps a site was judged in, and only a site that
    normally delivers (ok_count >= _HEALTH_MIN_RATE of them, see
    broken_sites) can ever be flagged. Without that, a small marketplace that
    genuinely stocks one of your locks perhaps once in six sweeps would be
    condemned within a month purely for being niche.
    Best-effort; never raises."""
    if not probed:
        return
    attempts = attempts or {}
    # "Productive" has to scale with how many sites were tried. A flat count
    # of 3 meant that during a partial network outage — where only eBay and a
    # couple of others got through — the sweep still looked productive and
    # every one of the other ~45 sites took a strike.
    hits = sum(1 for n in probed.values() if n > 0)
    productive = (hits >= _HEALTH_MIN_SITES
                  and hits >= _HEALTH_MIN_FRAC * len(probed))
    broad = locks_searched >= _HEALTH_MIN_LOCKS
    now = datetime.datetime.now().isoformat(timespec="seconds")
    own = conn is None
    try:
        if own:
            conn = db()
        for site, n in probed.items():
            if not site:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO site_health(site) VALUES(?)", (site,))
            if n > 0:
                # a win clears the streak AND re-arms the warning, so if this
                # site breaks again months from now you're told again
                conn.execute(
                    "UPDATE site_health SET ok_count=ok_count+1, zero_streak=0,"
                    " sessions=sessions+1, last_ok_at=?, last_seen_at=?,"
                    " notified=0 WHERE site=?", (now, now, site))
            elif (broad and productive
                    and attempts.get(site, 0) >= _HEALTH_MIN_LOCKS):
                conn.execute(
                    "UPDATE site_health SET zero_streak=zero_streak+1,"
                    " sessions=sessions+1, last_seen_at=? WHERE site=?",
                    (now, site))
            else:
                conn.execute(
                    "UPDATE site_health SET last_seen_at=? WHERE site=?",
                    (now, site))
        conn.commit()
    except sqlite3.Error:
        pass
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

def broken_sites(conn=None):
    """Sites that used to deliver and have now come back empty for
    _HEALTH_ZERO_STREAK productive searches running. Returns {site: streak}."""
    own = conn is None
    try:
        if own:
            conn = db()
        return {r[0]: r[1] for r in conn.execute(
            "SELECT site, zero_streak FROM site_health"
            " WHERE ok_count>=? AND zero_streak>=?"
            " AND ok_count >= ? * MAX(sessions,1) ORDER BY site",
            (_HEALTH_MIN_OK, _HEALTH_ZERO_STREAK, _HEALTH_MIN_RATE))}
    except sqlite3.Error:
        return {}
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

def take_newly_broken_sites():
    """Sites that have JUST crossed the threshold and haven't been reported
    yet. Marks them reported, so the warning appears once per breakage —
    not after every search."""
    try:
        conn = db()
    except sqlite3.Error:
        return []
    try:
        fresh = [r[0] for r in conn.execute(
            "SELECT site FROM site_health WHERE ok_count>=? AND zero_streak>=?"
            " AND ok_count >= ? * MAX(sessions,1)"
            " AND COALESCE(notified,0)=0 ORDER BY site",
            (_HEALTH_MIN_OK, _HEALTH_ZERO_STREAK, _HEALTH_MIN_RATE))]
        if fresh:
            conn.executemany("UPDATE site_health SET notified=1 WHERE site=?",
                             [(s,) for s in fresh])
            conn.commit()
        return fresh
    except sqlite3.Error:
        return []
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass

CUSTOM_ID_PREFIX = "custom:"

def custom_lock_rows(conn=None):
    """Hand-added locks as [(fold, name)], sorted by name. These are not in
    the LPU catalog and exist only on the priority list."""
    own = conn is None
    try:
        if own:
            conn = db()
        return [(r[0], r[1]) for r in conn.execute(
            "SELECT key, name FROM custom_locks ORDER BY name COLLATE NOCASE")
            if r[0] and r[1]]
    except sqlite3.Error as e:
        log(f"custom_lock_rows failed: {e}")
        return []
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

def add_custom_lock(name):
    """Add a hand-typed lock to the priority list.

    Returns (outcome, detail):
      ("added", name)        — stored as a new custom priority
      ("exists", name)       — already on the custom list
      ("catalog", real_name) — the name IS in the LPU catalog, so the caller
                               should prioritise the real lock(s) instead of
                               inventing a duplicate; detail is the catalog
                               spelling and the caller gets the ids from
                               catalog_ids_for_name()
      ("empty", "")          — nothing usable was typed
      (None, "")             — the database refused the write
    """
    name = " ".join((name or "").split())[:120]
    # must contain something searchable — "!!!" or "---" is not a lock name.
    # str.isalnum() is Unicode-aware, so 南京錠 and МЕДЕКО pass.
    if not name or not any(ch.isalnum() for ch in name):
        return ("empty", "")
    key = _pkey(name)
    fold = _fold(name)
    try:
        conn = db()
    except sqlite3.Error as e:
        log(f"add_custom_lock could not open the database: {e}")
        return (None, "")
    try:
        # a name that IS in the catalog should prioritise the real lock
        for r in conn.execute("SELECT name FROM locks"):
            if r[0] and (_pkey(r[0]) == key or (fold and _fold(r[0]) == fold)):
                return ("catalog", r[0])
        row = conn.execute("SELECT name FROM custom_locks WHERE key=?",
                           (key,)).fetchone()
        if row:
            return ("exists", row[0])
        conn.execute(
            "INSERT INTO custom_locks(key, name, added_at) VALUES(?,?,?)",
            (key, name,
             datetime.datetime.now().isoformat(timespec="seconds")))
        conn.commit()
        return ("added", name)
    except sqlite3.Error as e:
        log(f"add_custom_lock failed: {e}")
        return (None, "")
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass

def reconcile_custom_locks(conn):
    """A hand-added lock that LPU has since catalogued stops being custom.

    Without this the two surfaces disagree forever: the Locks tab stars the
    real catalog row by id (so: no star) while the results table colours by
    name (so: blue). Worse, "not on LPU *yet*" is the whole point of the
    feature, and on a fresh install — before the first catalog sync — every
    typed name becomes a custom entry that would never heal.

    Called after a successful catalog write. Returns how many were promoted.
    """
    try:
        rows = list(conn.execute("SELECT key, name FROM custom_locks"))
        if not rows:
            return 0
        catalog = [(r[0], r[1]) for r in conn.execute(
            "SELECT id, name FROM locks") if r[0] and r[1]]
        by_key = {}
        for lid, nm in catalog:
            by_key.setdefault(_pkey(nm), []).append(lid)
            f = _fold(nm)
            if f:
                by_key.setdefault(f, []).append(lid)
        now = datetime.datetime.now().isoformat(timespec="seconds")
        promoted = 0
        for key, nm in rows:
            ids = by_key.get(key) or by_key.get(_fold(nm) or "\0") or []
            if not ids:
                continue
            conn.executemany(
                "INSERT OR IGNORE INTO priority_locks(lock_id, added_at)"
                " VALUES(?,?)", [(i, now) for i in ids])
            conn.execute("DELETE FROM custom_locks WHERE key=?", (key,))
            promoted += 1
        if promoted:
            conn.commit()
            log(f"{promoted} of your own lock entries are now in the LPU "
                f"catalog — promoted to real priority locks.")
        return promoted
    except sqlite3.Error as e:
        log(f"reconcile_custom_locks failed: {e}")
        return 0

def catalog_ids_for_name(name, conn=None):
    """Every catalog lock id whose name matches `name`. Returns None if the
    database could not be read, so callers can tell that apart from "no such
    lock" — they are very different things to report to the user."""
    key = _pkey(name)
    fold = _fold(name or "")
    own = conn is None
    try:
        if own:
            conn = db()
        return [r[0] for r in conn.execute("SELECT id, name FROM locks")
                if r[0] and r[1]
                and (_pkey(r[1]) == key or (fold and _fold(r[1]) == fold))]
    except sqlite3.Error as e:
        log(f"catalog_ids_for_name failed: {e}")
        return None
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

def remove_custom_locks(keys, conn=None):
    """Delete hand-added locks outright. Un-prioritising one IS deleting it —
    a custom lock has no other purpose. Returns rows removed, None on error.
    Pass an open connection to make this part of a larger transaction."""
    keys = [k for k in keys if k]
    if not keys:
        return 0
    own = conn is None
    if own:
        try:
            conn = db()
        except sqlite3.Error as e:
            log(f"remove_custom_locks could not open the database: {e}")
            return None
    try:
        before = conn.total_changes
        conn.executemany("DELETE FROM custom_locks WHERE key=?",
                         [(k,) for k in keys])
        if own:
            conn.commit()
        return conn.total_changes - before
    except sqlite3.Error as e:
        log(f"remove_custom_locks failed: {e}")
        return None
    finally:
        if own:
            try:
                conn.close()
            except sqlite3.Error:
                pass

def priority_lock_ids(conn=None):
    """The set of lock ids marked as a priority. Hand-added custom locks are
    included as synthetic 'custom:<folded name>' ids, so the Locks table, the
    right-click menu and the star all treat them like any other priority."""
    own = conn is None
    try:
        if own:
            conn = db()
        ids = {r[0] for r in conn.execute(
            "SELECT lock_id FROM priority_locks")}
        ids |= {CUSTOM_ID_PREFIX + f for f, _n in custom_lock_rows(conn)}
        return ids
    except sqlite3.Error:
        return set()
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

def priority_lock_names(conn=None):
    """Priority locks as FOLDED names — results rows carry a lock_name, not an
    id, so highlighting and ordering match on the name. Returns None (not an
    empty set) if the database can't be read, so callers can tell "you have no
    priorities" apart from "I couldn't look" and avoid caching a failure."""
    own = conn is None
    try:
        if own:
            conn = db()
        raw = [r[0] for r in conn.execute(
            "SELECT l.name FROM priority_locks p"
            " JOIN locks l ON l.id = p.lock_id") if r[0]]
        raw += [n for _k, n in custom_lock_rows(conn)]
        # BOTH forms: _fold() for the accent-blind title matching the results
        # table has always used, and _pkey() so names that fold to nothing
        # (CJK, Cyrillic) still highlight. Empty folds are dropped — they
        # would match every other non-Latin lock.
        names = {_pkey(n) for n in raw}
        names |= {f for f in (_fold(n) for n in raw) if f}
        return names
    except sqlite3.Error as e:
        log(f"priority_lock_names failed: {e}")
        return None
    finally:
        if own and conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

def _same_name_lock_ids(conn, ids):
    """Every catalog id that shares a NAME with one of `ids`.

    The LPU catalog legitimately repeats a name across belts, and stored
    listings carry a lock NAME, not an id — so marking one of a pair of
    same-named locks and not the other would make the Locks tab (which shows
    the star by id) and the results table (which colours by name) disagree.
    Marking by name keeps both surfaces telling the same story."""
    batch = list(ids)
    out = set(batch)
    try:
        # chunked: SQLite caps host parameters (999 on builds before 3.32)
        for i in range(0, len(batch), 400):
            part = batch[i:i + 400]
            qs = ",".join("?" * len(part))
            for r in conn.execute(
                    f"SELECT id FROM locks WHERE name IN"
                    f" (SELECT name FROM locks WHERE id IN ({qs}))", part):
                if r[0]:
                    out.add(r[0])
    except sqlite3.Error:
        pass          # fall back to exactly the ids we were handed
    return out

def set_priority_locks(lock_ids, on):
    """Mark (on=True) or unmark a batch of lock ids. Returns how many rows
    actually changed, or None if the write failed (which is NOT the same as
    "nothing needed changing").

    Synthetic 'custom:<fold>' ids are hand-added locks: they are always
    priorities, so marking one is a no-op and unmarking DELETES it."""
    ids = [i for i in lock_ids if i]
    if not ids:
        return 0
    customs = [i[len(CUSTOM_ID_PREFIX):] for i in ids
               if i.startswith(CUSTOM_ID_PREFIX)]
    ids = [i for i in ids if not i.startswith(CUSTOM_ID_PREFIX)]
    now = datetime.datetime.now().isoformat(timespec="seconds")
    try:
        conn = db()
    except sqlite3.Error as e:
        log(f"set_priority_locks could not open the database: {e}")
        return None
    try:
        # ONE transaction for both kinds. Deleting the custom locks first and
        # committing separately would destroy them and then report failure if
        # the second write went wrong.
        before = conn.total_changes
        if customs and not on:
            if remove_custom_locks(customs, conn) is None:
                return None
        if ids:
            ids = sorted(_same_name_lock_ids(conn, ids))
            if on:
                conn.executemany(
                    "INSERT OR IGNORE INTO priority_locks(lock_id, added_at)"
                    " VALUES(?,?)", [(i, now) for i in ids])
            else:
                conn.executemany("DELETE FROM priority_locks WHERE lock_id=?",
                                 [(i,) for i in ids])
        conn.commit()
        return conn.total_changes - before
    except sqlite3.Error as e:
        log(f"set_priority_locks failed: {e}")
        try:
            conn.rollback()   # nothing half-applied: custom deletes revert too
        except sqlite3.Error:
            pass
        return None
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass

def purge_junk_price_history(conn):
    """One-time cleanup of price history collected BEFORE non-lock listings
    were kept out of it. Without this, an upgrading user keeps seeing the old
    nonsense — a generic catalog name like "Bond" reporting 663 sightings and
    a typical price built from hair products and film posters — because the
    new filter only gates fresh inserts. Returns how many rows were removed."""
    try:
        rows = list(conn.execute(
            "SELECT id, lock_name, title, site FROM listing_history"))
    except sqlite3.Error:
        return 0
    junk = [(r[0],) for r in rows
            if not _looks_like_lock_listing(r[1], r[2], r[3])]
    if not junk:
        return 0
    try:
        conn.executemany("DELETE FROM listing_history WHERE id=?", junk)
        conn.commit()
    except sqlite3.Error:
        return 0
    return len(junk)

def _prune_listing_history(conn, keep=20000):
    """Cap the append-only history at `keep` newest rows (best-effort)."""
    try:
        conn.execute(
            "DELETE FROM listing_history WHERE id NOT IN"
            " (SELECT id FROM listing_history ORDER BY id DESC LIMIT ?)",
            (keep,))
    except sqlite3.Error:
        pass

def _prune_image_cache(max_bytes=200_000_000, min_age_s=3600):
    """Cap the thumbnail cache. The images/ folder only ever grows (every
    thumbnail previewed is cached forever), so once at startup delete the
    OLDEST files until the folder is back under `max_bytes`. Files newer than
    `min_age_s` are never deleted — that also protects any download in
    progress. Returns how many files were removed."""
    try:
        entries = list(os.scandir(IMG_DIR))
    except OSError:
        return 0                   # cache dir missing — nothing to prune
    now = time.time()
    total = 0
    deletable = []                 # (mtime, size, path) — old files only
    for e in entries:
        try:
            if not e.is_file(follow_symlinks=False):
                continue
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        total += st.st_size
        if now - st.st_mtime > min_age_s:
            deletable.append((st.st_mtime, st.st_size, e.path))
    if total <= max_bytes:
        return 0
    deletable.sort()               # oldest first
    removed = 0
    for mt, sz, path in deletable:
        if total <= max_bytes:
            break
        try:
            # Re-stat right before deleting: if the file was re-downloaded
            # since the scan (fresh mtime), it's in use — leave it alone.
            st2 = os.stat(path)
            if st2.st_mtime != mt or time.time() - st2.st_mtime <= min_age_s:
                continue
            os.remove(path)
            total -= sz
            removed += 1
        except OSError:
            pass                   # a file in use just stays; try next time
    return removed
