# -*- coding: utf-8 -*-
"""Lock Hunter site checker — evidence, not guesses.

Run this from the Lock Hunter folder (CHECK-SITES.bat does it for you) and it
probes every marketplace the app probes, using the app's OWN url builders,
transports and parsers, then says for each site WHY it returned what it
returned.

Why this exists
---------------
A batch hunt's log could tell you a site returned nothing. It could not tell
you whether the site was blocked, had genuinely no results, or had results the
adapter can no longer read. Those three look identical from the outside and
need completely different fixes. Mercari JP sat in the third bucket for two
whole hunts -- HTTP 200 on every search, zero rows parsed out of every one --
and nothing in the log distinguished it from a site that simply had no Maglok
padlocks that day.

So this does not re-implement anything. It monkeypatches the ONE function every
adapter fetches through (_scrape_get), keeps the bytes that came back, lets the
real adapter run to completion, and then reads the app's own probe stats for
the parsed/matched counts. What it adds is the post-mortem on the zeros:

  OK            parser read rows, and some matched.
  NO MATCH      parser read rows, none matched the query. Normal for one
                narrow search; a bug only if it happens on every query.
  EMPTY         200, parser read 0, and the page says so in its own words
                ("no results", "inga traffar", "nessun risultato", ...).
  WALLED        200, but the body is a challenge/consent/sign-in page.
  BLOCKED       non-200.
  STALE PARSER  200, page demonstrably contains listings (JSON-LD Product
                nodes, or item-shaped links), parser read 0. This is a bug in
                OUR adapter and the report prints the evidence.
  JS SHELL      200, but there is nothing on the page to parse -- no item
                links, no product JSON, an app skeleton. Needs the browser
                bridge, not a parser fix.
  UNKNOWN       none of the above fit. Report says so rather than picking.

Usage
  python tools/site_check.py                      # default query
  python tools/site_check.py "Abloy PL 350"       # your own query
  python tools/site_check.py --save-html out\\    # keep the raw pages too
  python tools/site_check.py --only "Mercari,Tradera"
"""
from __future__ import annotations

import os
import re
import sys
import json
import time
import ssl
import argparse
import datetime
import platform
import subprocess
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

DEFAULT_QUERY = "padlock"


# ---------------------------------------------------------------------------
# Reproducibility metadata
#
# A report is most useful when two people can tell whether they actually ran
# the same code and network stack.  Keep this deliberately software-only:
# never collect a hostname, username, path, IP/MAC address, Wi-Fi name, locale
# or local timezone.  In particular, platform.node() and environment dumps do
# not belong here.
# ---------------------------------------------------------------------------

def _package_version(name):
    """Installed distribution version, or ``not installed``.

    importlib.metadata is in every supported Python (3.9+). Reading package
    metadata avoids importing optional modules merely to learn their version.
    """
    try:
        from importlib import metadata
        return metadata.version(name)
    except Exception:
        return "not installed"


def _git_revision():
    """Commit plus tracked-file state, without leaking paths or branch names."""
    if not os.path.exists(os.path.join(_ROOT, ".git")):
        return "not available (source archive or packaged build)"
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "--short=12", "HEAD"], cwd=_ROOT,
            stderr=subprocess.DEVNULL, text=True, timeout=2).strip()
        changed = subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=_ROOT, stderr=subprocess.DEVNULL, text=True,
            timeout=2).strip()
        return "%s (%s)" % (sha, "modified" if changed else "clean")
    except Exception:
        return "unavailable"


def _os_description():
    """OS family/version/architecture only -- no machine identity."""
    system = platform.system() or "unknown OS"
    if system == "Darwin":
        system = "macOS"
        release = platform.mac_ver()[0] or platform.release()
    elif system == "Windows":
        release = platform.win32_ver()[0] or platform.release()
    else:
        release = platform.release()
    machine = platform.machine() or "unknown architecture"
    return "%s %s (%s)" % (system, release or "unknown version", machine)


def diagnostic_metadata(now=None):
    """Privacy-safe facts needed to compare reports from different systems."""
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    started = now.astimezone(datetime.timezone.utc).replace(
        microsecond=0).isoformat().replace("+00:00", "Z")

    try:
        from lockhunter.version import VERSION
    except Exception:
        VERSION = "unknown"

    frozen = bool(getattr(sys, "frozen", False))
    curl_version = _package_version("curl_cffi")
    curl_build = ""
    curl_active = False
    try:
        import curl_cffi
        curl_active = True
        curl_build = getattr(curl_cffi, "__curl_version__", "") or ""
    except Exception:
        pass

    libraries = [
        "curl_cffi %s (%s)" % (
            curl_version, "active" if curl_active else "unavailable"),
        "requests %s" % _package_version("requests"),
        "urllib3 %s" % _package_version("urllib3"),
        "certifi %s" % _package_version("certifi"),
    ]
    return {
        "started_utc": started,
        "build": "Lock Hunter %s | %s | git %s" % (
            VERSION, "packaged" if frozen else "source", _git_revision()),
        "runtime": "%s | %s %s" % (
            _os_description(), platform.python_implementation(),
            platform.python_version()),
        "transport": ("curl_cffi browser-TLS first; requests fallback"
                      if curl_active else "requests only (curl_cffi absent)"),
        "network_libraries": " | ".join(libraries),
        "curl_build": curl_build or "not available; using requests transport",
        "python_tls": ssl.OPENSSL_VERSION,
    }

# ---------------------------------------------------------------------------
# Classification
#
# Every phrase below is a page SAYING something about itself. None of it is
# inferred from how many bytes came back or how long the fetch took, because
# those tell you about the network and the question here is about the page.
# ---------------------------------------------------------------------------

# "we searched and found nothing" in the languages the site list actually
# covers. A site that says this is HEALTHY -- the adapter did its job.
_EMPTY_PHRASES = (
    "no results", "no result found", "0 results", "no items found",
    "nothing found", "no matches", "no ads", "no listings", "no products",
    "we couldn't find", "we could not find", "did not match any",
    "keine ergebnisse", "keine anzeigen", "nichts gefunden",
    "aucun resultat", "aucun résultat", "aucune annonce",
    "geen resultaten", "geen advertenties",
    "inga träffar", "inga resultat", "ingen treff", "ingen resultater",
    "ingen resultater fundet", "ei tuloksia", "ei hakutuloksia",
    "nessun risultato", "nessun annuncio",
    "sin resultados", "no hay resultados", "no se encontraron",
    "nenhum resultado", "sem resultados",
    "brak wyników", "nie znaleziono",
    "ничего не найдено", "не найдено", "нічого не знайдено",
    "検索結果はありません",
    "該当する商品がありません",
    "0件", "sonuç bulunamadı", "nem találtunk",
    "žiadne výsledky", "žádné výsledky",
    "nema rezultata", "nav rezultātu", "nėra rezultatų",
    "engin niðurstöðu",
)

# "prove you are a person / accept these terms / sign in first". A site that
# says this never ran the search at all.
_WALL_PHRASES = (
    "captcha", "recaptcha", "hcaptcha", "cf-challenge", "cf_chl",
    "just a moment", "checking your browser", "attention required",
    "are you a robot", "are you a human", "unusual traffic",
    "access denied", "verify you are human", "verifying you are human",
    "enable javascript and cookies", "please enable javascript",
    "ddos protection", "security check", "bot detection",
    "press and hold", "pardon our interruption",
    "accept all cookies", "manage your cookie", "consent to the use of cookies",
    "cookie-einstellungen", "datenschutzeinstellungen",
    "sign in to continue", "log in to continue", "please log in",
    "create an account to continue",
)

# Path fragments used by marketplace item URLs. Deliberately generic -- this
# is asked of pages whose adapter already FAILED, so it only has to be right
# about "there are listing links here", not about which ones.
_ITEM_PATH_HINTS = (
    "/item/", "/itm/", "/items/", "/listing", "/listings/", "/ad/", "/ads/",
    "/anuncio", "/annonce", "/annonser", "/annunci", "/anzeige", "/oferta",
    "/produkt", "/product/", "/products/", "/auction", "/auktion", "/lot/",
    "/inzerat", "/hirdetes", "/oglas", "/skelbimas", "/sludinajum",
    "/objave", "/urun", "/dp/", "/p/", "/artikel", "/vare", "/tuote",
)

_SHELL_MARKERS = ("__next_data__", "__nuxt__", "__nuxt_data__",
                  "window.__initial_state__",
                  "window.__apollo_state__", "data-reactroot", "ng-app",
                  "id=\"root\"", "id='root'", "id=\"app\"", "id='app'",
                  "id=\"__next\"", "id='__next'")


def _phrase_hit(low, phrases):
    for p in phrases:
        if p and p in low:
            return p
    return ""


def item_link_count(body):
    """How many DISTINCT item-shaped links the page contains.

    Distinct matters: a results page repeats each listing's href in the card,
    the image and the title, so a raw count triples. What we want to know is
    how many listings are on the page."""
    seen = set()
    for m in re.finditer(r'href=["\']([^"\'<>]{6,300})["\']', body or "",
                         re.I):
        href = m.group(1)
        low = href.lower()
        if any(h in low for h in _ITEM_PATH_HINTS):
            seen.add(href.split("?")[0].split("#")[0])
    return len(seen)


def jsonld_product_count(body):
    """Nodes the page publishes that could actually BE a listing, read with the
    app's own reader so this agrees with what an adapter would have seen.

    "Could be a listing" means it carries a NAME and a URL. That qualifier is
    load-bearing. _jsonld_products deliberately also returns bare Offer nodes
    -- correct for a parser, which meets them nested inside a Product -- but an
    Offer on its own is a price with nothing attached, and counting those as
    evidence of listings is how this told me to fix Gumtree UK's parser. That
    parser reads JSON-LD first and had returned 28 rows out of 28 on the very
    same site one query earlier. The page was simply empty of Maglok ads and
    carried two nameless Offer nodes, and a nameless node is not a listing any
    parser could have read."""
    try:
        from lockhunter.text.html_extract import _jsonld_products
        nodes = _jsonld_products(body or "") or []
    except Exception:
        return 0
    n = 0
    for nd in nodes:
        try:
            if (nd.get("name") or "").strip() and (nd.get("url") or "").strip():
                n += 1
        except Exception:
            continue
    return n


def classify(http, parsed, matched, body, error=""):
    """(verdict, detail) for one site. Pure -- no network, no globals.

    Order is deliberate. An error beats everything; a non-200 beats page
    content; a parser that READ rows is fine no matter what else the page
    says. Only then do the zeros get taken apart, and there "the page told us
    it found nothing" outranks every structural guess, because a real empty
    result set often still ships an empty JS shell and would otherwise be
    reported as a broken adapter forever."""
    body = body or ""
    low = body[:200000].lower()

    if error:
        return "ERROR", error
    if http in (None, 0):
        return "BLOCKED", "no response (connection failed or timed out)"
    if int(http) != 200:
        return "BLOCKED", "HTTP %d" % int(http)
    if parsed and matched:
        return "OK", "%d parsed, %d matched the query" % (parsed, matched)
    if parsed:
        # Read rows, kept none. For ONE narrow query that is completely
        # normal -- most sites have no Abloy PL 350 today. It is only worth
        # looking at when a site does this on every query you try, which is
        # what a parser reading the wrong elements (nav links, "related
        # searches", recommendation carousels) looks like from here. So it is
        # reported separately and is NOT counted as something to fix.
        return "NO MATCH", ("%d parsed, 0 matched -- normal for a narrow "
                            "query; suspicious only if it never matches"
                            % parsed)

    if not body:
        return "UNKNOWN", "HTTP 200 but the body was not captured"

    hit = _phrase_hit(low, _EMPTY_PHRASES)
    if hit:
        return "EMPTY", 'page says "%s" -- no results for this query' % hit

    hit = _phrase_hit(low, _WALL_PHRASES)
    if hit:
        return "WALLED", 'challenge/consent/sign-in page ("%s")' % hit

    prods = jsonld_product_count(body)
    links = item_link_count(body)
    if prods or links >= 3:
        bits = []
        if prods:
            bits.append("%d JSON-LD product node(s)" % prods)
        if links:
            bits.append("%d item-shaped link(s)" % links)
        return "STALE PARSER", ("page HAS listings (%s) but our parser read 0"
                                % " and ".join(bits))

    # Zero item links is the strongest single signal there is, and it does not
    # get weaker on a big page: Yad2 sent 118 KB with not one <a> pointing at a
    # listing, and only the size cutoff stopped that being called what it is.
    # Being honest about the second possibility matters though -- it can also
    # mean the site's listing urls are a shape _ITEM_PATH_HINTS has never seen.
    if links == 0 and not prods:
        return "JS SHELL", ("%d bytes, no product JSON and not one listing "
                            "link -- drawn by JavaScript, or its listing urls "
                            "are a shape we do not recognise" % len(body))
    if _phrase_hit(low, _SHELL_MARKERS) or len(body) < 20000:
        return "JS SHELL", ("%d bytes, no product JSON, %d item link(s) -- "
                            "the listings are drawn by JavaScript"
                            % (len(body), links))

    return "UNKNOWN", ("%d bytes, %d item link(s), no product JSON, no "
                       "no-results wording" % (len(body), links))


# Verdicts that mean "we have a bug", in the order a fix should be attempted.
_ACTIONABLE = ("STALE PARSER", "UNKNOWN", "ERROR")


def link_shapes(body, limit=8):
    """Distinct URL PATH SHAPES on the page, digits collapsed. This is the
    part that makes a stale parser fixable from the report alone: it says what
    the item links now look like without shipping the whole page."""
    from collections import Counter
    c = Counter()
    for m in re.finditer(r'href=["\']([^"\'<>]{6,300})["\']', body or "", re.I):
        href = m.group(1).split("?")[0].split("#")[0]
        low = href.lower()
        if not any(h in low for h in _ITEM_PATH_HINTS):
            continue
        shape = re.sub(r"\d+", "N", href)
        shape = re.sub(r"/[^/]{25,}", "/<slug>", shape)
        c[shape] += 1
    return [s for s, _ in c.most_common(limit)]


# ---------------------------------------------------------------------------
# Live run
# ---------------------------------------------------------------------------

class _Recorder(object):
    """Wraps _scrape_get, keeps what came back, changes nothing about it."""

    def __init__(self, real):
        self._real = real
        self._lock = threading.Lock()
        self.by_label = {}

    def __call__(self, url, status_cb=lambda s: None, label="", **kw):
        st, text = self._real(url, status_cb, label=label, **kw)
        if label:
            with self._lock:
                prev = self.by_label.get(label)
                # keep the most informative attempt: a 200 always wins, and
                # among equals the longer body wins (paged probes call twice)
                if (prev is None or (st == 200 and prev[1] != 200)
                        or (st == prev[1] and len(text or "") > len(prev[2] or ""))):
                    self.by_label[label] = (url, st, text or "")
        return st, text


def run(query, only=None, save_html="", quiet=False):
    import lockhunter.marketplaces.probes as P

    def _say(msg):
        if not quiet:
            sys.stdout.write("  . %s\n" % msg)
            sys.stdout.flush()

    rec = _Recorder(P._scrape_get)
    P._scrape_get = rec
    # Some adapters warm their own session and only fall back to _scrape_get;
    # patching the transport module too keeps those honest.
    try:
        import lockhunter.net.transport as T
        T._scrape_get = rec
    except Exception:
        pass

    P._probe_stats_reset()
    P.batch_block_disarm()      # never latch a site off during a health check

    sites = dict(_registry(P))
    if only:
        want = [w.strip().lower() for w in only.split(",") if w.strip()]
        sites = {k: v for k, v in sites.items()
                 if any(w in k.lower() for w in want)}

    results = {}
    out_lock = threading.Lock()
    t0 = time.time()

    def check_one(name):
        # Every site is a different host, so they are asked CONCURRENTLY --
        # the same way a real hunt asks them. Sequentially this is 46
        # timeouts end to end and nobody would run it twice.
        fn = sites[name]
        started = time.time()
        err = ""
        try:
            rows = fn(query, lambda m: None) or []
        except Exception as ex:
            rows, err = [], "%s: %s" % (type(ex).__name__, ex)
        with P._PROBE_STATS_LOCK:
            st = dict(P._PROBE_STATS.get(name) or {})
        url, http, body = rec.by_label.get(name, ("", st.get("http"), ""))
        if http is None:
            http = st.get("http")
        parsed = int(st.get("parsed") or 0)
        matched = int(st.get("matched") or 0)
        err = err or st.get("error") or ""
        verdict, detail = classify(http, parsed, matched, body, err)
        row = {
            "site": name, "url": url, "http": http, "bytes": len(body),
            # Sites that fetch through their own transport (Leboncoin's warmed
            # session, Yahoo JP's) never reach the recorder, so there is no
            # body to size. Saying "0 bytes, 50 parsed" reads as a
            # contradiction; say the body was not captured instead.
            "captured": bool(body),
            "parsed": parsed, "matched": matched, "returned": len(rows),
            "verdict": verdict, "detail": detail,
            "seconds": round(time.time() - started, 1),
            "shapes": link_shapes(body) if verdict in _ACTIONABLE else [],
        }
        with out_lock:
            results[name] = row
            _say("%-24s %-13s %s" % (name, verdict, detail))
            if save_html and body:
                _dump(save_html, name, url, body)

    names = sorted(sites)
    workers = max(1, min(16, len(names)))
    if workers > 1:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            list(pool.map(check_one, names))
    else:
        for n in names:
            check_one(n)
    return results, round(time.time() - t0, 1)


def _registry(P):
    """(label, callable) for every site a hunt probes, read off the app's own
    registry rather than a copy of it -- a copy is how a checker starts lying
    about the thing it is checking."""
    import inspect
    src = inspect.getsource(P.run_extra_marketplace_probes)
    out = []
    for m in re.finditer(r'"([^"]+)":\s*(search_\w+),', src):
        label, fname = m.group(1), m.group(2)
        fn = getattr(P, fname, None)
        if callable(fn):
            out.append((label, fn))
    # OLX picks its domain from the origin and is not in that dict by name
    if hasattr(P, "search_olx_direct"):
        out.append(("OLX (pl)", P.search_olx_direct))
    return out


def _dump(folder, name, url, body):
    try:
        os.makedirs(folder, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:60]
        with open(os.path.join(folder, safe + ".html"), "w",
                  encoding="utf-8", errors="replace") as fh:
            fh.write("<!-- %s -->\n" % url)
            fh.write(body)
    except Exception as ex:
        sys.stdout.write("    (could not save %s: %s)\n" % (name, ex))


def report(results, query, elapsed, metadata=None):
    order = {"STALE PARSER": 0, "UNKNOWN": 1, "ERROR": 2, "JS SHELL": 3,
             "WALLED": 4, "BLOCKED": 5, "NO MATCH": 6, "EMPTY": 7, "OK": 8}
    rows = sorted(results.values(),
                  key=lambda r: (order.get(r["verdict"], 9), r["site"]))
    L = []
    L.append("Lock Hunter site check")
    L.append("scope: direct adapters only; Chrome extension/browser bridge "
             "not tested")
    if metadata:
        L.append("started: %s" % metadata["started_utc"])
        L.append("build: %s" % metadata["build"])
        L.append("runtime: %s" % metadata["runtime"])
        L.append("transport: %s" % metadata["transport"])
        L.append("network libraries: %s" % metadata["network_libraries"])
        L.append("curl build: %s" % metadata["curl_build"])
        L.append("Python TLS: %s" % metadata["python_tls"])
        L.append("privacy: no IP, hostname, username, paths, Wi-Fi name, "
                 "locale or local timezone collected")
    L.append('query: "%s"    sites: %d    %.0fs'
             % (query, len(rows), elapsed))
    L.append("")
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    L.append("  ".join("%s=%d" % (k, counts[k])
                       for k in sorted(counts, key=lambda k: order.get(k, 9))))
    L.append("")
    L.append("%-24s %-13s %5s %8s %7s  %s"
             % ("SITE", "VERDICT", "HTTP", "BYTES", "PARSED", "WHY"))
    L.append("-" * 108)
    for r in rows:
        L.append("%-24s %-13s %5s %8s %7d  %s"
                 % (r["site"][:24], r["verdict"],
                    r["http"] if r["http"] is not None else "-",
                    ("%d" % r["bytes"]) if r.get("captured") else "n/a",
                    r["parsed"],
                    r["detail"] + ("" if r.get("captured")
                                   else "  (own transport: body not seen)")))
    zeros = [r for r in rows if r["verdict"] in ("JS SHELL", "UNKNOWN")]
    if zeros:
        L.append("")
        L.append("Note: a site with NO RESULTS for this query, that does not "
                 "say so in")
        L.append("words this checker knows, looks exactly like a JS SHELL --")
        L.append("no listings on the page either way. Before believing one, "
                 "re-run with")
        L.append("a word that has results everywhere (\"padlock\"): a site "
                 "that answers")
        L.append("that one is not broken, it just had nothing this time.")
    actionable = [r for r in rows if r["verdict"] in _ACTIONABLE]
    if actionable:
        L.append("")
        L.append("=" * 108)
        L.append("ADAPTERS TO FIX -- these pages have listings on them and our")
        L.append("parser read none. The link shapes are what the parser should")
        L.append("now be matching:")
        for r in actionable:
            L.append("")
            L.append("  %s   (%s)" % (r["site"], r["url"][:90]))
            L.append("    %s" % r["detail"])
            for s in r["shapes"]:
                L.append("      %s" % s[:100])
            if not r["shapes"]:
                L.append("      (no item-shaped links on the page at all)")
    L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check every Lock Hunter "
                                             "marketplace adapter.")
    ap.add_argument("query", nargs="?", default=DEFAULT_QUERY)
    ap.add_argument("--only", default="", help="comma-separated site filter")
    ap.add_argument("--save-html", default="", metavar="FOLDER",
                    help="also write each page's raw HTML there")
    ap.add_argument("--json", default="", metavar="FILE")
    ap.add_argument("--out", default="site-check-report.txt", metavar="FILE")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    sys.stdout.write('Checking every marketplace with query "%s".\n'
                     'This makes one real request per site; give it a minute.\n\n'
                     % a.query)
    metadata = diagnostic_metadata()  # timestamp the start, not file writing
    results, elapsed = run(a.query, only=a.only, save_html=a.save_html,
                           quiet=a.quiet)
    text = report(results, a.query, elapsed, metadata)
    sys.stdout.write("\n" + text + "\n")
    try:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        sys.stdout.write("Saved to %s -- paste that file.\n" % a.out)
    except Exception as ex:
        sys.stdout.write("(could not write %s: %s)\n" % (a.out, ex))
    if a.json:
        try:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(results, fh, indent=2, ensure_ascii=False)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
