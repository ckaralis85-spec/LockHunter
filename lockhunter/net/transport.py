"""The hardened GET every marketplace probe goes through.

Marketplaces bot-wall scrapers, and the single biggest reason is TLS: plain
requests has a fingerprint no browser produces, and no amount of good headers
hides it. So the preferred transport is curl_cffi impersonating Chrome, with
plain requests behind it, and a fetch that comes back looking like a
challenge page is retried on the other one.

_scrape_get NEVER raises. It returns (status, text), and (0, empty) only when
every transport errored — a bot-walled fetch still hands back the last real
response, because callers have different policies for it (the listing
verifier, for one, treats a wall as keep-unverified rather than as a dead
listing).
"""
import requests


_BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
               "AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/124.0 Safari/537.36")

# Marketplace-probe timeout as a (connect, read) pair. The 12s connect makes
# a dead/black-holed host release its pool worker in 12s instead of squatting
# on it for the old flat 30s; the read timeout stays at the full 30s, so any
# site that actually responds gets exactly as much time to answer as before —
# a pure tail-killer with NO quality trade. Applies ONLY to the ~45 no-key
# marketplace probes and the direct eBay page scrape — infrastructure calls
# (LPU catalog sync, LPU profile service, Bazaar feed, eBay API, the Claude
# call, update check) keep their own timeouts.
PROBE_TIMEOUT = (12, 30)

# ============================================================================
# Additional no-API-key marketplace probes (Catawiki, Leboncoin, Kleinanzeigen)
# ----------------------------------------------------------------------------
# Same idea as the eBay probe: fetch the site's own search-results page and
# parse listings ourselves — zero API credits. These sites are JS-heavy and
# defended, so each parser is best-effort: it prefers structured data embedded
# in the page (JSON-LD, __NEXT_DATA__, itemprop microdata), falls back to
# listing-anchor scraping, and ALWAYS degrades to [] on trouble. They may need
# maintenance when a site changes its markup.
_SCRAPE_HEADERS = {
    "User-Agent": _BROWSER_UA,
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "en-US,en;q=0.9,de;q=0.7,fr;q=0.7,*;q=0.5",
    "Referer": "https://www.google.com/",
    "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "cross-site", "Upgrade-Insecure-Requests": "1",
}

_BLOCK_PHRASES = (
    "pardon our interruption", "are you a human", "are you a robot",
    "captcha", "just a moment", "attention required", "access denied",
    "unusual traffic", "request blocked", "px-captcha",
    "challenge-platform", "enable javascript and cookies",
    "checking your browser",
)

def _rate_limited(status):
    """429/503 mean "you are asking too often" or "I am overloaded" — both are
    requests to STOP, not invitations to try a different TLS fingerprint.

    _scrape_get used to treat them like any other bot-wall and immediately
    re-fire the same URL on the alternate transport. On a 250-lock hunt where a
    site returned 503 throughout, that doubled an already-large number: 27,750
    requests, no site ever dropped, and hours of retry sleeps. A 503 is the
    response most likely to mean a small classifieds site is having a bad hour,
    and it was the one the app leaned on hardest."""
    return status in (429, 503)


def _looks_blocked(status, text):
    """Heuristic: is this response a bot-wall/challenge rather than results?
    Challenge pages are small; real search pages are big — so the phrase test
    only applies to short responses, which keeps the word 'captcha' in the
    footer of a real 100 KB results page from false-positiving."""
    if status in (403, 407, 429, 503, 509):
        return True
    t = text or ""
    if len(t) < 25000:
        low = t[:8000].lower()
        return any(p in low for p in _BLOCK_PHRASES)
    return False

def _curl_cffi_active():
    """True when the curl_cffi browser-TLS transport is importable — logged
    at startup so a log can tell WHICH transport a bot-walled site saw."""
    try:
        import curl_cffi  # noqa: F401
        return True
    except Exception:
        return False

def _scrape_transports():
    """Ordered fetch transports for scraping: browser-TLS (curl_cffi,
    impersonating Chrome's TLS fingerprint) first when bundled — many
    marketplaces bot-wall plain-requests TLS no matter how good the headers
    are — then standard requests. Without curl_cffi, a second plain slot
    still gives transient failures one retry."""
    out = []
    try:
        from curl_cffi import requests as _cffi

        def _tls_get(url, headers, timeout, _c=_cffi):
            t = timeout[-1] if isinstance(timeout, (tuple, list)) else timeout
            s = _c.Session(impersonate="chrome")
            try:
                return s.get(url, headers=headers, timeout=t or 30)
            finally:
                try:
                    s.close()
                except Exception:
                    pass
        out.append(("browser-TLS", _tls_get))
    except Exception:
        pass

    def _std_get(url, headers, timeout):
        r = requests.get(url, headers=headers, timeout=timeout,
                         allow_redirects=True)
        try:
            ct = (r.headers.get("content-type") or "").lower()
            if "charset" not in ct and \
                    (r.encoding or "").lower() in ("", "iso-8859-1"):
                r.encoding = r.apparent_encoding or "utf-8"
        except Exception:
            pass
        return r
    out.append(("standard", _std_get))
    if len(out) == 1:
        out.append(("standard retry", _std_get))
    return out

def _scrape_get(url, status_cb=lambda s: None, label="", timeout=None,
                headers=None, attempts=2):
    """Hardened GET used by every scraping probe. Browser-TLS transport when
    available, realistic headers, bot-wall detection, and one retry on the
    alternate transport with a short jittered pause. Returns (status, text);
    (0, "") only when every attempt errored. A blocked-everywhere fetch still
    returns the last (status, text) so callers keep their own keep/drop
    policy (the verifier treats walls as keep-unverified, for instance)."""
    import time as _time
    import random as _random
    hdrs = dict(_SCRAPE_HEADERS)
    if headers:
        hdrs.update(headers)
    to = timeout if timeout is not None else PROBE_TIMEOUT
    transports = _scrape_transports()[:max(1, attempts)]
    last = (0, "")
    for i, (tname, getter) in enumerate(transports):
        if i:
            _time.sleep(0.5 + _random.random() * 0.7)
        try:
            r = getter(url, hdrs, to)
        except Exception as ex:
            status_cb(f"  {label or url[:40]}: {tname} fetch error {ex}")
            continue
        st = getattr(r, "status_code", 0) or 0
        try:
            text = r.text or ""
        except Exception:
            text = ""
        last = (st, text)
        if not _looks_blocked(st, text):
            return last
        if _rate_limited(st):
            # Do not re-fire. One request, one answer, move on — the batch
            # latch upstream is what stops us coming back this hunt.
            status_cb(f"  {label or url[:40]}: HTTP {st} (rate limited) — "
                      f"not retrying")
            return last
        if i + 1 < len(transports):
            status_cb(f"  {label or url[:40]}: bot-wall via {tname} "
                      f"(HTTP {st}) — retrying with {transports[i+1][0]}…")
            continue
        status_cb(f"  {label or url[:40]}: bot-wall on every transport "
                  f"(HTTP {st})")
    return last

_MP_UA = {
    "User-Agent": _BROWSER_UA,
    "Accept-Language": "en;q=0.9,fr;q=0.8,de;q=0.8,*;q=0.5",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def browser_get(url, headers=None, timeout=30):
    """A GET that presents to the server as a real Chrome, for LPU's JSON
    endpoints — the user API (a member's Own/Wishlist) and the leaderboard
    (name → id). Both used to go out over plain requests, the user API even with
    'User-Agent: LockHunter/<ver>', which a bot-wall in front of LPU blocks
    while it waves real browsers (and the phone) through — the collection read
    behind BOTH Update-profile and Compare then fails together though the site
    loads fine in a browser. This sends what a browser sends:
      * a browser User-Agent + Accept, and
      * Chrome's TLS/HTTP-2 fingerprint via curl_cffi (impersonate='chrome') —
        the SAME transport the marketplace scraper already uses to pass walls.
    Falls back to plain requests (still with browser headers) only when
    curl_cffi is not importable or errors at the socket level; a real HTTP
    answer, even a 4xx, is returned as-is so the caller keeps its own status
    handling. This changes ONLY how the bytes are fetched, never the parsing."""
    hdrs = dict(_MP_UA)
    hdrs["Accept"] = "application/json, text/plain, */*"
    if headers:
        hdrs.update(headers)
    try:
        from curl_cffi import requests as _cffi
        s = _cffi.Session(impersonate="chrome")
        try:
            return s.get(url, headers=hdrs, timeout=timeout)
        finally:
            try:
                s.close()
            except Exception:
                pass
    except Exception:
        pass
    return requests.get(url, headers=hdrs, timeout=timeout, allow_redirects=True)
