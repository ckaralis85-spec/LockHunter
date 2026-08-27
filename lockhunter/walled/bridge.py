"""Where the Chrome companion posts what it read behind a login wall.

A localhost-only HTTP listener. The extension runs in the user's own logged-in
browser, reads a site the server could never reach, and posts the rows here;
the desktop inserts them into the search that is already running, which is why
they carry the search's own timestamp and survive the results swap at the end
of it.

Bound to 127.0.0.1 and nothing else, and it accepts only what the extension
sends.
"""
import http.server
import json
import queue
import socketserver
import threading
import time
import urllib.parse

from lockhunter.logging_setup import log


# ==================== Walled-sites companion bridge (Option 2) ==============
# Six marketplaces sit behind DataDome-class walls that refuse Lock Hunter's
# own network code — proven live: a real browser NAVIGATION passes, but a
# background fetch carrying the very same cookie still returns HTTP 403. The
# optional companion Chrome extension rides the user's real browser to
# navigate those searches, read the rendered listings, and post them back here
# through a loopback-only (127.0.0.1) bridge, where they merge into the results
# table like any other source. It is FULLY OPT-IN and additive: with the
# extension off or not connected, this code never runs and the app behaves
# exactly as before (the walled sites' own probes just 403 fast, as today).
_WALLED_SEARCHES = {
    # site label (as shown in the results table) -> search-URL template ({q})
    "Leboncoin":    "https://www.leboncoin.fr/recherche?text={q}",
    "Etsy":         "https://www.etsy.com/search?q={q}",
    "Allegro":      "https://allegro.pl/listing?string={q}",
    "Gumtree (AU)": "https://www.gumtree.com.au/s-search?keyword={q}",
    # Mercari JP was added here and then REMOVED, in the same version, and the
    # removal is the part worth keeping a note about. It was added on an
    # inference: the direct probe answered HTTP 200 and read zero rows on all
    # 56 locks of two hunts, which did not look like a site with nothing to
    # sell. Two live CHECK-SITES runs then read the page instead of guessing
    # at it, and it says 該当する商品がありません — "no matching products" —
    # to "padlock" and to "Maglok" alike. The adapter was never broken; a
    # Japanese C2C site simply has no Western padlocks under those words. A
    # browser tab per lock buys exactly the same empty answer, which is what
    # got DoneDeal and Skelbiu removed. Do not add it back without a report
    # showing the direct probe failing on a query the site does have results
    # for.
}

# A real browser navigates one page at a time, so a 255-lock wishlist across
# six walled sites would be an endless marathon — cap how many locks a single
# hunt hands to the extension (single searches are always the one lock).
_WALLED_HUNT_CAP = 25

def _walled_sites_phrase():
    """The walled site names as an English list — "A, B and C".

    Exists so no window, dialog or log line retypes them. Every place that
    did drifted: the Settings row and the Connect dialog were still naming
    DoneDeal and Skelbiu long after both were removed from the list they
    claimed to describe, and neither mentioned a site that had been added.
    One list, read where it is needed."""
    # the table label carries the country in brackets ("Gumtree (AU)");
    # in a sentence that reads better without them.
    names = [n.replace("(", "").replace(")", "") for n in _WALLED_SEARCHES]
    if len(names) < 2:
        return names[0] if names else ""
    return "%s and %s" % (", ".join(names[:-1]), names[-1])

def _walled_targets(lock_name):
    """The walled-site {lock, site, url} search targets for one lock name."""
    q = urllib.parse.quote_plus((lock_name or "").strip())
    return [{"lock": lock_name, "site": site, "url": tmpl.format(q=q)}
            for site, tmpl in _WALLED_SEARCHES.items()]

class _WalledBridge:
    """A loopback-ONLY HTTP server the companion browser extension talks to.

    Security model (matches the design doc): binds 127.0.0.1 only (never
    reachable off the machine); every request must carry the shared token,
    compared in constant time; the token is a long random secret the user
    pairs once (shown as a pairing code). Endpoints, all token-gated:
        GET  /hello    -> {ok, app, version, gen, sites}  (connection check)
        GET  /jobs     -> long-poll (~25s); {jobs:[job]} or {jobs:[]}
        POST /results  -> {ok, accepted}              (extension posts listings)
        POST /captcha  -> {ok}                         (extension reports a wall)
    A request touching the server updates last_poll, so "connected" == a poll
    within the last ~35s (the extension re-polls immediately after each cycle).
    """
    PORTS = (8756, 8757, 8758, 8759, 8760)

    def __init__(self, token, on_results, on_captcha=None, version=""):
        self._token = str(token)
        self._on_results = on_results
        self._on_captcha = on_captcha
        self._version = version
        self._jobs = queue.Queue()
        self._srv = None
        self.port = None
        self.last_poll = 0.0
        # The generation of the most recently enqueued job, -1 before any.
        # Reported by /hello so a running extension can stop early.
        self.current_gen = -1

    def start(self):
        import http.server
        import socketserver
        if self._srv is not None:
            return True
        bridge = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass    # never spam stdout

            def _authed(self, params):
                import hmac
                supplied = (params.get("token", [""])[0]
                            or self.headers.get("X-LH-Token", ""))
                # compare on BYTES: hmac.compare_digest raises on non-ASCII
                # str, and a hostile caller could put non-ASCII in the token to
                # trigger that in the (unauthenticated) auth path
                try:
                    return hmac.compare_digest(str(supplied).encode("utf-8"),
                                               bridge._token.encode("utf-8"))
                except Exception:
                    return False

            def _reply(self, code, obj):
                body = json.dumps(obj).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    # Only the companion extension gets CORS. "*" meant any
                    # page you happened to be browsing could read this
                    # server's replies — enough to fingerprint you as a Lock
                    # Hunter user from a readable {"ok": false}, and enough to
                    # drive the bridge outright the day a pairing code leaks.
                    # An extension's own origin is chrome-extension://<id>,
                    # and we cannot know the id, so echo it back when that is
                    # what asked. A request with no Origin is not a CORS
                    # request and needs no header at all.
                    _org = self.headers.get("Origin") or ""
                    if _org.startswith(("chrome-extension://",
                                        "moz-extension://")):
                        self.send_header("Access-Control-Allow-Origin", _org)
                        self.send_header("Vary", "Origin")
                        self.send_header("Access-Control-Allow-Headers",
                                         "Content-Type, X-LH-Token")
                        self.send_header("Access-Control-Allow-Methods",
                                         "GET, POST, OPTIONS")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def do_OPTIONS(self):
                self._reply(200, {"ok": True})

            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                if not self._authed(params):
                    self._reply(401, {"ok": False, "error": "bad token"})
                    return
                bridge.last_poll = time.time()
                if u.path == "/hello":
                    # v8.0.3: `gen` lets the extension check, between tabs,
                    # that the job it is running is still the current one.
                    # Without it a finished or superseded hunt kept opening
                    # browser tabs — and if the app had CLOSED, the extension
                    # simply carried on through all 150 targets (25 locks x 6
                    # sites), because a failed POST was treated as "keep
                    # going". Ferf: tabs still opening after the program was
                    # shut.
                    self._reply(200, {"ok": True, "app": "lockhunter",
                                      "version": bridge._version,
                                      "gen": bridge.current_gen,
                                      "sites": list(_WALLED_SEARCHES)})
                elif u.path == "/jobs":
                    try:
                        job = bridge._jobs.get(timeout=25)
                    except queue.Empty:
                        job = None
                    self._reply(200, {"jobs": [job] if job else []})
                else:
                    self._reply(404, {"ok": False})

            def do_POST(self):
                u = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(u.query)
                if not self._authed(params):
                    self._reply(401, {"ok": False, "error": "bad token"})
                    return
                bridge.last_poll = time.time()
                try:
                    n = int(self.headers.get("Content-Length", 0) or 0)
                    raw = self.rfile.read(n) if n else b""
                    payload = json.loads(raw.decode("utf-8") or "{}")
                except Exception:
                    payload = {}
                # v7.0.3: valid JSON is not necessarily an OBJECT. A body of
                # `null`, `[]` or `"x"` parses without raising, so the except
                # above never fires, and the first payload.get() below dies
                # with AttributeError - dropping the connection and printing a
                # traceback. Reproduced against a live server on the LAN.
                if not isinstance(payload, dict):
                    payload = {}
                if u.path == "/results":
                    accepted = 0
                    try:
                        accepted = bridge._on_results(payload) or 0
                    except Exception:
                        accepted = 0
                    self._reply(200, {"ok": True, "accepted": accepted})
                elif u.path == "/captcha":
                    if bridge._on_captcha:
                        try:
                            bridge._on_captcha(payload)
                        except Exception:
                            pass
                    self._reply(200, {"ok": True})
                else:
                    self._reply(404, {"ok": False})

        class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        last_err = None
        for p in self.PORTS:
            try:
                self._srv = _Server(("127.0.0.1", p), Handler)
                self.port = p
                break
            except OSError as ex:
                last_err = ex
                self._srv = None
        if self._srv is None:
            raise last_err or OSError("no free loopback port")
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

    def enqueue(self, job):
        # v8.0.3: remember which generation is current. /hello reports it so
        # the extension can tell that the job it is working through has been
        # superseded — see current_gen below.
        try:
            self.current_gen = int((job or {}).get("gen", -1))
        except Exception:
            self.current_gen = -1
        self._jobs.put(job)

    def connected(self, within=35.0):
        return self.last_poll > 0 and (time.time() - self.last_poll) < within
