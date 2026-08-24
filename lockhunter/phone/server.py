"""The HTTP server the phone talks to over the LAN.

Everything it needs from the desktop arrives as an injected callback - read
the collection, run a search, fetch a profile, hide a URL, look up medians and
rarity. The class itself owns no application state and imports no GUI, which
is what lets the whole thing be driven headlessly against stubs in the e2e
suite.

Authentication is a shared token in the URL the desktop shows as a QR code.
That is deliberately modest: this listens on the local network only, and the
threat it defends against is another device on the same Wi-Fi, not the
internet.
"""
import concurrent.futures
import datetime
import hashlib
import hmac
import http.server
import json
import re
import socket
import socketserver
import threading
import time
import urllib.parse
import urllib.request

from lockhunter.errors import ProfileApiError
from lockhunter.logging_setup import log
from lockhunter.phone.search import _run_phone_search
from lockhunter.pricing import (
    _DEAL_FACTOR, _parse_price, _resolve_currency, _usd_estimate, _usd_rates,
)
from lockhunter.text.location import _default_location, _display_location
from lockhunter.text.lock_filter import _looks_like_lock_listing
from lockhunter.text.normalise import _fold
from lockhunter.text.urls import _canon_listing_url


class _PhoneServer:
    """A LAN-facing HTTP server for the phone companion. Distinct from the
    loopback _WalledBridge: this one binds the LAN (0.0.0.0) so a phone on the
    same Wi-Fi can reach it, serves the companion page, and runs searches.

    Security model: binds 0.0.0.0 on a fixed port range. The page itself
    (GET /, /index.html) is served un-gated (a static page is not sensitive,
    and you must load it before you can hold the token). EVERY /api/* endpoint
    requires the shared token (a 128-bit secret, constant-time compared),
    supplied as ?token= or the X-LH-Token header. Only ONE search runs at a
    time (mirrors the desktop's one-writer rule); a new search supersedes any
    finished job but is refused while one is still running.

        GET  /               -> the companion page (text/html)
        GET  /index.html     -> same
        GET  /api/hello       -> {ok, app, version, profile:{url,uid}} (gated)
        GET  /api/priority    -> {ok, locks:[{name,belt}]}             (gated)
        GET  /api/wishlist    -> {ok, locks:[{name,belt}]}             (gated)
        POST /api/batch       -> {ok, job, total}; body {list}          (gated)
        POST /api/cancel      -> {ok}; body {job} (stops between locks) (gated)
        POST /api/hide        -> {ok}; body {url} — shared Never-show-again (gated)

    Results honor the PC's "Never show again" list (v6.2.4): dismissed
    listings are dropped server-side before rows ever reach the phone.
        POST /api/search      -> {ok, job} ; body {lock, belt}          (gated)
        GET  /api/status?job= -> {state, progress[], results[], count}  (gated)
    """
    PORTS = (8761, 8762, 8763, 8764, 8765)
    # One tap, one screen-off phone, ~55 requests per lock on a deep
    # sweep. A class attribute, not a module constant: several suites
    # extract this class by text and exec it, and a module-level name
    # is invisible to them (MAX_PROGRESS is here for the same reason).
    MAX_BATCH_LOCKS = 400
    MAX_PROGRESS = 200

    def __init__(self, token, page_bytes=b"", version="", profile=None,
                 run_search=None, bind_host="0.0.0.0", get_priority=None,
                 get_wishlist=None, get_hidden=None, get_medians=None,
                 get_rarity=None, get_baseline=None, record_results=None,
                 hide_url=None, get_collection=None, fetch_profile=None):
        self._token = str(token)
        self._page = page_bytes or b""
        self._version = version
        self._profile = dict(profile or {})   # {"url":..., "uid":...}
        # injectable for tests; defaults to the module-level runner
        self._run_search = run_search or _run_phone_search
        # v6.2.2/v6.2.3: live PC lists for the phone (called fresh per
        # request; None -> the endpoint answers with an empty list)
        self._get_priority = get_priority
        self._get_wishlist = get_wishlist
        # v6.2.4: the PC's "Never show again" URLs — dismissed listings are
        # dropped from phone results server-side (single AND batch)
        self._get_hidden = get_hidden
        # v6.2.5 parity sweep: deal medians, rarity stars, wishlist "only
        # new" baseline (read-only), history recording, hide-from-phone
        self._get_medians = get_medians
        self._get_rarity = get_rarity
        self._get_baseline = get_baseline
        self._record_results = record_results
        self._hide_url_fn = hide_url
        # v6.2.8: the phone no longer reads LPU's database itself. Its
        # Collection tab takes the PC's saved own/wishlist (get_collection ->
        # {"own": [...], "wish": [...]}) and its Compare tab asks the PC to
        # read the other member THROUGH LPU's profile service (fetch_profile
        # (uid) -> (own, wish), raising ProfileApiError on failure).
        self._get_collection = get_collection
        self._fetch_profile = fetch_profile
        # v6.2.11 (review C8): at most ONE compare read in flight on the PC
        # at a time — a second /api/compare while one is running gets 409
        # instead of a second live LPU read.
        self._compare_lock = threading.Lock()
        self._bind_host = bind_host
        self._srv = None
        self.port = None
        self.last_poll = 0.0
        self._jobs = {}          # id -> {state, progress[], results[], count, at}
        self._job_seq = 0
        self._active = None      # id of the currently-running job, or None
        self._lock = threading.Lock()

    # ---- job lifecycle ----------------------------------------------------
    def _new_job(self, lock_name, belt):
        with self._lock:
            if self._active is not None:
                return None, self._active     # refuse: one already running
            self._job_seq += 1
            jid = f"s{self._job_seq}"
            self._jobs[jid] = {"state": "running", "progress": [],
                               "results": [], "count": 0, "lock": lock_name}
            # keep only the few most recent jobs — order by the numeric seq, not
            # lexically (else s10 < s2 would evict newer jobs).
            if len(self._jobs) > 6:
                def _seq(k):
                    try:
                        return int(k[1:])
                    except Exception:
                        return -1
                for old in sorted(self._jobs, key=_seq)[:-6]:
                    if old != jid:
                        self._jobs.pop(old, None)
            self._active = jid
        try:
            threading.Thread(target=self._job_worker,
                             args=(jid, lock_name, belt), daemon=True).start()
        except Exception:
            # the worker never ran, so nothing will clear _active — undo it here
            # or every future search is stuck on 409.
            with self._lock:
                if self._active == jid:
                    self._active = None
                self._jobs.pop(jid, None)
            return None, None
        return jid, None

    def _job_worker(self, jid, lock_name, belt):
        def status_cb(msg):
            try:
                s = str(msg)
            except Exception:
                return
            with self._lock:
                j = self._jobs.get(jid)
                if j is None:
                    return
                j["progress"].append(s)
                if len(j["progress"]) > self.MAX_PROGRESS:
                    del j["progress"][:-self.MAX_PROGRESS]
        try:
            # Per Ferf (v6.2.1): phone searches ALWAYS run deep — there is
            # no checkbox on the phone, and the server forces it so even an
            # older companion page gets the deep sweep.
            results = self._run_search(lock_name, belt, status_cb,
                                       deep=True) or []
            # v6.2.4: dismissed-on-PC listings never reach the phone
            results = self._drop_hidden(results, self._hidden_set())
            # v6.2.5: full desktop-parity tags (deal/rarity/loc + the
            # v6.2.1 lockish/USD), then feed the PC's permanent history
            med = self._call_safe(self._get_medians, [lock_name],
                                  default={}) or {}
            rar = self._call_safe(self._get_rarity, [lock_name],
                                  default={}) or {}
            self._enrich(lock_name, results, med, rar, None)
            self._call_safe(self._record_results, "phone", lock_name,
                            results)
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["results"] = results
                    j["count"] = len(results)
                    j["state"] = "done"
        except Exception as ex:
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["state"] = "error"
                    j["progress"].append(f"search failed: {ex}")
        finally:
            with self._lock:
                if self._active == jid:
                    self._active = None

    def _job_snapshot(self, jid, since=None):
        """State + results for one job.

        v7.0.2 (C2): with `since` the reply carries only the rows added AFTER
        that many (results are append-only), plus `since` echoed back so the
        phone knows the answer is a delta and `count` for the running total.
        A poll used to resend the WHOLE result list every second — megabytes
        per second over Wi-Fi on a long batch hunt. Without `since` (an older
        phone page) the full list is returned exactly as before."""
        with self._lock:
            j = self._jobs.get(jid)
            if j is None:
                return None
            rows = j["results"]
            snap = {"state": j["state"], "progress": list(j["progress"]),
                    "count": j["count"]}
            if since is None:
                snap["results"] = list(rows)
            else:
                start = max(0, min(int(since), len(rows)))
                snap["results"] = list(rows[start:])
                snap["since"] = start          # the phone's new base
            if "batch" in j:                       # batch hunts (v6.2.3)
                snap["batch"] = j["batch"]
                snap["total"] = j.get("total", 0)
                snap["done_locks"] = j.get("done_locks", 0)
            return snap

    def _hidden_set(self):
        """The PC's 'Never show again' canonical URLs, read fresh at job
        start (v6.2.4). Empty on any failure — filtering is best-effort,
        never a reason for a search to fail."""
        try:
            return set(self._get_hidden() or []) if self._get_hidden \
                else set()
        except Exception:
            return set()

    @staticmethod
    def _drop_hidden(rows, hidden):
        """Remove rows whose URL (raw or canonical) the PC has dismissed.
        Mirrors the desktop results view's hard filter — these never reach
        the phone at all, in single searches and batch hunts alike."""
        if not hidden:
            return rows
        out = []
        for r in rows or []:
            if not isinstance(r, dict):
                continue
            u = str(r.get("url") or "")
            try:
                cu = _canon_listing_url(u) if u else ""
            except Exception:
                cu = ""
            if u and (u in hidden or (cu and cu in hidden)):
                continue
            out.append(r)
        return out

    @staticmethod
    def _call_safe(fn, *a, default=None):
        try:
            return fn(*a) if fn else default
        except Exception:
            return default

    @staticmethod
    def _enrich(lock_name, rows, medians=None, rarity=None, baseline=None):
        """Per-row tags for the phone — every display verdict the desktop
        computes, computed the same way (v6.2.1 … v6.2.5): lock-context
        flag, USD estimate, '✓ deal' vs the history median, rarity stars,
        display location (site home-country fallback included), and — for
        wishlist batches — NEW-since-the-last-desktop-hunt. Flags, not
        filters: the phone shows/hides reversibly."""
        try:
            fx = _usd_rates() or {}
            fk = _fold(str(lock_name or ""))
            med = (medians or {}).get(fk)
            stars = (rarity or {}).get(fk, "")
            for r in rows:
                if not isinstance(r, dict):
                    continue
                # PER-ROW guard: one odd row (weird location, hostile URL)
                # must never strip the tags off every row after it
                try:
                    r["lockish"] = bool(_looks_like_lock_listing(
                        lock_name, str(r.get("title") or ""),
                        str(r.get("site") or "")))
                    # v7.0.2 (B6): resolve the currency by SITE exactly as
                    # _insert_listing_row does for the desktop — a bare "$"
                    # on Gumtree AU is AUD, "¥" on Taobao is CNY, "kr" on
                    # Tradera is SEK. The raw probe rows carry currency ""
                    # for every scrape probe, so until v7.0.1 the phone's
                    # USD estimate, price filter and ✓ deal used the wrong
                    # currency (or none). The resolved code rides along so
                    # the page can decide whether to show a USD line.
                    cur = _resolve_currency(str(r.get("price") or ""),
                                            str(r.get("currency") or ""),
                                            str(r.get("site") or ""))
                    if cur:
                        r["currency"] = cur
                    _amt, code = _parse_price(r.get("price"), cur)
                    if code:
                        r["cur"] = code       # the code the price resolves to
                    u = _usd_estimate(r.get("price"), cur, fx)
                    if u is not None:
                        r["usd"] = round(u, 2)
                    loc = _display_location(_default_location(
                        str(r.get("site") or ""), r.get("location")))
                    if loc:
                        r["loc"] = loc
                    if stars:
                        r["rarity"] = stars
                    if (med is not None and u is not None
                            and u <= _DEAL_FACTOR * med):
                        r["deal"] = True
                    if baseline is not None:
                        ru = str(r.get("url") or "")
                        try:
                            cu = _canon_listing_url(ru) if ru else ""
                        except Exception:
                            cu = ""
                        if ru and ru not in baseline and \
                                (not cu or cu not in baseline):
                            r["new_since"] = True
                except Exception:
                    continue
        except Exception:
            pass

    def _new_batch_job(self, kind, locks):
        """Start a BATCH hunt (v6.2.3, per Ferf: batch hunting from the
        phone): one job that sweeps every lock on the PC's priority list or
        wishlist, sequentially, deep. Same one-at-a-time rule as single
        searches; cancellable between locks.

        Capped at MAX_BATCH_LOCKS. A deep sweep is ~55 requests per lock, so
        an uncapped wishlist of a few thousand is a five-figure request count
        started by one tap on a phone, with the screen off. The cap is
        deliberately generous — it is a guard against the accidental, not a
        limit on real use."""
        locks = list(locks or [])[:self.MAX_BATCH_LOCKS]
        with self._lock:
            if self._active is not None:
                return None, self._active
            self._job_seq += 1
            jid = f"s{self._job_seq}"
            self._jobs[jid] = {"state": "running", "progress": [],
                               "results": [], "count": 0,
                               "lock": f"batch:{kind}", "batch": kind,
                               "total": len(locks), "done_locks": 0,
                               "cancel": False}
            if len(self._jobs) > 6:
                def _seq(k):
                    try:
                        return int(k[1:])
                    except Exception:
                        return -1
                for old in sorted(self._jobs, key=_seq)[:-6]:
                    if old != jid:
                        self._jobs.pop(old, None)
            self._active = jid
        try:
            threading.Thread(target=self._batch_worker,
                             args=(jid, list(locks)), daemon=True).start()
        except Exception:
            with self._lock:
                if self._active == jid:
                    self._active = None
                self._jobs.pop(jid, None)
            return None, None
        return jid, None

    def _batch_worker(self, jid, locks):
        def status_cb(msg):
            try:
                s = str(msg)
            except Exception:
                return
            with self._lock:
                j = self._jobs.get(jid)
                if j is None:
                    return
                j["progress"].append(s)
                if len(j["progress"]) > self.MAX_PROGRESS:
                    del j["progress"][:-self.MAX_PROGRESS]
        seen = set()
        hidden = self._hidden_set()          # v6.2.4: once per batch
        # v6.2.5: one context fetch for the whole batch
        names = [str((it or {}).get("name") or "") for it in locks]
        medians = self._call_safe(self._get_medians, names, default={}) or {}
        rarity = self._call_safe(self._get_rarity, names, default={}) or {}
        with self._lock:
            _kind = (self._jobs.get(jid) or {}).get("batch")
        baseline = (self._call_safe(self._get_baseline, default=None)
                    if _kind == "wishlist" else None)
        # Arm the batch latch, exactly as the desktop hunt does.
        #
        # The latch is what stops a hunt re-probing a site that has already
        # refused it twice. Only lock_hunter.py armed it, so the phone's batch
        # — which loops the same locks through the same sweep with deep=True —
        # never dropped anything. Measured against an all-403 estate: desktop
        # 1,950 requests, phone 26,750. The phone is the surface most likely to
        # be left running on a home connection, so it was the wrong one to
        # leave unlatched.
        try:
            from lockhunter.marketplaces.probes import (
                batch_block_arm as _arm, batch_block_disarm as _disarm)
        except Exception:
            _arm = _disarm = None
        if _arm:
            try:
                _arm()
            except Exception:
                pass
        try:
            total = len(locks)
            for i, itm in enumerate(locks):
                # cancel check: NEVER call status_cb while holding the lock
                # (it takes the same non-reentrant lock — instant deadlock;
                # caught by the e2e cancel test)
                with self._lock:
                    j = self._jobs.get(jid)
                    cancelled = (j is None or j.get("cancel"))
                if cancelled:
                    status_cb(f"Batch cancelled after {i}/{total} lock(s).")
                    break
                name = str((itm or {}).get("name") or "").strip()
                belt = str((itm or {}).get("belt") or "").strip()
                if not name:
                    continue
                status_cb(f"[{i + 1}/{total}] {name}…")
                try:
                    rows = self._run_search(name, belt, status_cb,
                                            deep=True) or []
                except Exception as ex:
                    status_cb(f"[{i + 1}/{total}] {name} failed: {ex}")
                    rows = []
                rows = self._drop_hidden(rows, hidden)
                self._enrich(name, rows, medians, rarity, baseline)
                self._call_safe(self._record_results,
                                f"phone batch {_kind}", name, rows)
                fresh = []
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    key = str(r.get("url") or "") or (
                        str(r.get("title", "")) + "|"
                        + str(r.get("site", "")))
                    if key in seen:
                        continue          # same listing matched 2 locks
                    seen.add(key)
                    r["lock"] = name      # group results per lock on phone
                    fresh.append(r)
                with self._lock:
                    j = self._jobs.get(jid)
                    if j is None:
                        break
                    j["results"].extend(fresh)
                    j["count"] = len(j["results"])
                    j["done_locks"] = i + 1
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["state"] = "done"
        except Exception as ex:
            with self._lock:
                j = self._jobs.get(jid)
                if j is not None:
                    j["state"] = "error"
                    j["progress"].append(f"batch failed: {ex}")
        finally:
            if _disarm:
                try:
                    _dropped, _saved = _disarm()
                    if _dropped:
                        status_cb("Dropped %d site(s) that kept refusing: %s"
                                  % (len(_dropped), ", ".join(sorted(_dropped))))
                except Exception:
                    pass
            with self._lock:
                if self._active == jid:
                    self._active = None

    # ---- server -----------------------------------------------------------
    def start(self):
        import http.server
        import socketserver
        if self._srv is not None:
            return True
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            # bound the read so a stalled/slowloris LAN client can't hold a
            # worker thread forever (this server is on 0.0.0.0, unlike the
            # loopback bridge). BaseHTTPRequestHandler applies this to the
            # connection socket in setup().
            timeout = 12

            def log_message(self, *a):
                pass

            def _authed(self, params):
                import hmac
                if not server._token:          # fail CLOSED on a missing secret
                    return False
                supplied = (params.get("token", [""])[0]
                            or self.headers.get("X-LH-Token", ""))
                try:
                    return hmac.compare_digest(str(supplied).encode("utf-8"),
                                               server._token.encode("utf-8"))
                except Exception:
                    return False

            def _json(self, code, obj):
                # NO CORS headers: the real phone page is served BY this server,
                # so every /api call is same-origin (which never needs CORS and
                # never preflights). Omitting them means a cross-origin page in a
                # browser cannot read these responses even if it guessed the
                # token — free hardening on a LAN-facing listener.
                body = json.dumps(obj).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def _html(self, code, body, ctype="text/html; charset=utf-8"):
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def do_OPTIONS(self):
                self._json(200, {"ok": True})

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                path = u.path
                if path in ("/", "/index.html", "/index.htm"):
                    if server._page:
                        self._html(200, server._page)
                    else:
                        self._html(503, b"Phone page not found on this PC.",
                                   "text/plain; charset=utf-8")
                    return
                if path == "/favicon.ico":
                    self._html(404, b"", "text/plain")
                    return
                if not path.startswith("/api/"):
                    self._html(404, b"Not found", "text/plain; charset=utf-8")
                    return
                if not self._authed(params):
                    self._json(401, {"ok": False, "error": "bad token"})
                    return
                server.last_poll = time.time()
                if path == "/api/hello":
                    self._json(200, {"ok": True, "app": "lockhunter",
                                     "version": server._version,
                                     "profile": server._profile})
                elif path == "/api/priority":
                    # the PC's live priority list (v6.2.2) — read fresh so
                    # a star/unstar on the desktop shows on the next tap
                    try:
                        locks = (server._get_priority() or []
                                 ) if server._get_priority else []
                    except Exception:
                        locks = []
                    self._json(200, {"ok": True, "locks": locks})
                elif path == "/api/wishlist":
                    # the PC's live wishlist (v6.2.3) — for batch hunts
                    try:
                        locks = (server._get_wishlist() or []
                                 ) if server._get_wishlist else []
                    except Exception:
                        locks = []
                    self._json(200, {"ok": True, "locks": locks})
                elif path == "/api/collection":
                    # v6.2.8: the PC's saved own/wishlist for the phone's
                    # Collection tab — the phone no longer reads LPU's
                    # database itself.
                    # v6.2.11 (review C18): a failed PC-side read answers
                    # 500 + the reason instead of an empty collection.
                    try:
                        col = (server._get_collection() or {}
                               ) if server._get_collection else {}
                    except Exception as ex:
                        col = {"ok": False, "error":
                               f"the PC couldn't read its saved collection "
                               f"({ex})"}
                    if col.get("ok") is False:
                        self._json(500, {"ok": False,
                                         "error": str(col.get("error") or
                                                      "collection read failed")})
                    else:
                        self._json(200, {"ok": True,
                                         "own": list(col.get("own") or []),
                                         "wish": list(col.get("wish") or []),
                                         "url": str(col.get("url") or ""),
                                         "synced": str(col.get("synced") or "")})
                elif path == "/api/compare":
                    # v6.2.8: read ANOTHER member's collection for the phone's
                    # Compare tab — the PC does the read (v7.0.1: LPU's
                    # profile service with the app token, fetch_other_profile),
                    # the phone never touches LPU. Errors come back as text
                    # the phone can show. v6.2.11: one compare at a time (409
                    # while one is running); a repeat inside ten minutes is
                    # served from the PC's cache.
                    ouid = str(params.get("uid", [""])[0] or "").strip()
                    # ?fresh=1 skips the ten-minute compare cache (phone page
                    # v1.8.5: the phone's OWN collection must not come back
                    # stale after the member edited it on lpubelts.com)
                    fresh = str(params.get("fresh", [""])[0] or "") in ("1", "true", "yes")
                    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}", ouid):
                        self._json(400, {"ok": False, "kind": "answered",
                                         "error": "bad profile id"})
                    elif not server._fetch_profile:
                        self._json(503, {"ok": False, "kind": "unreachable",
                                         "error":
                                         "the PC can't read profiles yet"})
                    elif not server._compare_lock.acquire(blocking=False):
                        self._json(409, {"ok": False, "kind": "busy", "error":
                                         "the PC is already running a compare "
                                         "— try again in a moment"})
                    else:
                        try:
                            own, wish = server._fetch_profile(ouid, fresh=fresh)
                            self._json(200, {"ok": True,
                                             "own": sorted(own or []),
                                             "wish": sorted(wish or [])})
                        except ProfileApiError as ex:
                            # v1.8.5: SAY whether LPU answered or was never
                            # reached. They are both ProfileApiError, but the
                            # phone must retry/fall back on one and never on
                            # the other — and a connection error's text is a
                            # wall of Python internals (with the token and the
                            # member id in it), unfit for a phone screen.
                            unreachable = str(ex).startswith(
                                "couldn't reach the LPU profile service")
                            self._json(502, {
                                "ok": False,
                                "kind": "unreachable" if unreachable else "answered",
                                "error": ("this PC couldn't reach LPU's profile "
                                          "service — check the PC is online")
                                         if unreachable else str(ex)})
                        except Exception as ex:
                            self._json(502, {"ok": False, "kind": "unreachable",
                                             "error": f"profile read failed "
                                                      f"({ex})"})
                        finally:
                            server._compare_lock.release()
                elif path == "/api/status":
                    jid = params.get("job", [""])[0]
                    # ?since=N -> send only the rows after the first N
                    # (v7.0.2, C2). Anything unparseable means "send all".
                    try:
                        since = int(params.get("since", [""])[0])
                    except (TypeError, ValueError):
                        since = None
                    snap = server._job_snapshot(jid, since)
                    if snap is None:
                        self._json(404, {"ok": False, "error": "no such job"})
                    else:
                        snap["ok"] = True
                        self._json(200, snap)
                else:
                    self._json(404, {"ok": False, "error": "unknown endpoint"})

            def do_POST(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                if not self._authed(params):
                    self._json(401, {"ok": False, "error": "bad token"})
                    return
                server.last_poll = time.time()
                try:
                    n = int(self.headers.get("Content-Length", 0) or 0)
                    # cap the body so a hostile LAN device can't OOM us
                    raw = self.rfile.read(min(n, 65536)) if n else b""
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except Exception:
                    payload = {}
                # v7.0.3: see the walled bridge above - `null`, `[]` and `"x"`
                # are valid JSON but not dicts, and every handler below calls
                # payload.get().
                if not isinstance(payload, dict):
                    payload = {}
                if u.path == "/api/search":
                    lock_name = str(payload.get("lock") or "").strip()[:200]
                    belt = str(payload.get("belt") or "").strip()[:40]
                    if not lock_name:
                        self._json(400, {"ok": False, "error": "no lock name"})
                        return
                    jid, busy = server._new_job(lock_name, belt)
                    if jid is None and busy:
                        self._json(409, {"ok": False, "busy": True,
                                         "job": busy,
                                         "error": "a search is already running"})
                    elif jid is None:
                        self._json(500, {"ok": False,
                                         "error": "couldn't start the search"})
                    else:
                        self._json(200, {"ok": True, "job": jid})
                elif u.path == "/api/batch":
                    # batch hunt over a PC list (v6.2.3)
                    kind = str(payload.get("list") or "").strip()
                    getter = {"priority": server._get_priority,
                              "wishlist": server._get_wishlist}.get(kind)
                    if getter is None:
                        self._json(400, {"ok": False,
                                         "error": "list must be 'priority'"
                                                  " or 'wishlist'"})
                        return
                    try:
                        locks = getter() or []
                    except Exception:
                        locks = []
                    if not locks:
                        self._json(400, {"ok": False,
                                         "error": f"the {kind} list is "
                                                  "empty on the PC"})
                        return
                    jid, busy = server._new_batch_job(kind, locks)
                    if jid is None and busy:
                        self._json(409, {"ok": False, "busy": True,
                                         "job": busy,
                                         "error": "a search is already running"})
                    elif jid is None:
                        self._json(500, {"ok": False,
                                         "error": "couldn't start the batch"})
                    else:
                        self._json(200, {"ok": True, "job": jid,
                                         "total": len(locks)})
                elif u.path == "/api/hide":
                    # "Never show again" from the phone (v6.2.5): shared
                    # store with the desktop right-click
                    hu = str(payload.get("url") or "").strip()[:2000]
                    if not hu.startswith("http"):
                        self._json(400, {"ok": False, "error": "bad url"})
                        return
                    server._call_safe(server._hide_url_fn, hu)
                    self._json(200, {"ok": True})
                elif u.path == "/api/cancel":
                    # stop a batch after its current lock (v6.2.3)
                    jid = str(payload.get("job") or "")
                    with server._lock:
                        j = server._jobs.get(jid)
                        if j is None:
                            self._json(404, {"ok": False,
                                             "error": "no such job"})
                            return
                        j["cancel"] = True
                    self._json(200, {"ok": True})
                else:
                    self._json(404, {"ok": False, "error": "unknown endpoint"})

        class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        last_err = None
        for p in self.PORTS:
            try:
                self._srv = _Server((self._bind_host, p), Handler)
                self.port = p
                break
            except OSError as ex:
                last_err = ex
                self._srv = None
        if self._srv is None:
            raise last_err or OSError("no free LAN port")
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return True

    def stop(self):
        srv, self._srv, self.port = self._srv, None, None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass

    def set_profile(self, profile):
        self._profile = dict(profile or {})

    def connected(self, within=35.0):
        return self.last_poll > 0 and (time.time() - self.last_poll) < within
