"""Every marketplace Lock Hunter can search, and how it reads them.

Forty-eight sites, four hand-written adapters and one generic one.

_generic_probe is the shape: build the site's own search URL, fetch it
through the hardened transport, hand the HTML to that site's parser, keep
the rows whose title (or description) carries every token of the lock name.
Forty-seven sites are one function each on top of it.

The four that are not are eBay's page scrape, eBay's Browse API, Facebook
Marketplace and the LPU Lock Bazaar. Each has its own auth, pagination,
session warm-up or rate limiting, and each satisfies the same OUTPUT
contract rather than the same call shape. Forcing them into _generic_probe
would be a rewrite, not a refactor.

Every adapter is best-effort and returns [] rather than raising: one site
being bot-walled, slow or newly-restyled must never cost the other 47. What
the caller gets back instead is the per-site diagnostic - parsed vs matched
vs blocked - which is the only way a zero-result sweep can be told apart
from a broken one after the fact.

This module is the whole probe layer in one file. Splitting it into
generic/international/ebay/facebook/bazaar is a text split with no
dependency work left in it: nothing here reaches outside the package.
"""
import concurrent.futures
import datetime
import json
import os
import random
import re
import threading
import time
import urllib.parse

import requests

from lockhunter.logging_setup import _log_diag, log
from lockhunter.net.transport import (
    PROBE_TIMEOUT, _BROWSER_UA, _MP_UA, _SCRAPE_HEADERS, _looks_blocked,
    _scrape_get,
)
from lockhunter.prefs import _SHIPTO
from lockhunter.pricing import _CUR_CODES, _CUR_SYMBOLS
from lockhunter.text.html_extract import (
    _anchor_scan, _enrich_prices_from_html, _first_image_url, _img_near_link,
    _jsonld_products, _ld_or_anchor, _mp_price_near, _mp_price_scan,
    _offer_price, _sanitize_title, _script_json_blobs,
)
from lockhunter.text.urls import _EBAY_ITM_RE, _canon_ebay_url
from lockhunter.text.lock_filter import _has_lock_context
from lockhunter.text.normalise import (
    _alias_variants, _fold, _lock_tokens, _match_tokens, _norm_posted_at,
    _norm_sizes, _origin_for_lock,
)


# eBay regional domain that matches a lock's origin country (probed first).
ORIGIN_EBAY = {
    "Germany": "www.ebay.de", "Austria": "www.ebay.at",
    "Switzerland/Germany": "www.ebay.ch", "Italy": "www.ebay.it",
    "France": "www.ebay.fr", "Spain": "www.ebay.es",
    "Netherlands": "www.ebay.nl", "UK": "www.ebay.co.uk",
    "USA": "www.ebay.com", "USA/UK": "www.ebay.com",
    "Australia": "www.ebay.com.au",
}

_EBAY_GLOBAL = ["www.ebay.com", "www.ebay.co.uk", "www.ebay.de"]

# eBay's zero-result pages are NOT empty. When a query matches nothing, the
# page comes back as a full grid of SUBSTITUTES under a "0 results found" /
# "Results matching fewer words" banner, and every substitute carries a real
# /itm/ link — so the parser happily reads 120 of them. A live batch hunt
# logged parsed=120 for 'Elzett X11', 'Hori Trident', 'JPM Quartz UP' and
# 'Mindy AF 8-50 smiley dimple padlock', none of which eBay had at all. For a
# distinctive name the token filter absorbs it; for a short or dictionary-word
# lock name ('Bond', 'Eclipse', 'Segal', 'Norman') enough of the substitute
# grid survives the filter to bury the real finds — this is where the hundreds
# of junk rows on those searches came from.
#
# eBay marks the boundary with a CSS CLASS, not with prose, so both checks
# below are locale-proof: the same markers appear on .com, .de, .co.uk, .fr.
# Both fail SAFE — an unrecognised layout simply means no cut and the old
# behaviour, never a lost real listing.
_EBAY_REWRITE_MARKERS = ("REWRITE_START", "srp-save-null-search",
                         "NULL_SEARCH")

# "0 results" in the count heading. The negative lookahead keeps a real count
# that merely starts with a zero-ish run ("0" is only a zero when nothing
# numeric follows it) from being read as none.
_EBAY_ZERO_COUNT_RE = re.compile(
    r'srp-controls__count-heading[^>]*>(?:\s|&nbsp;|&#160;|<[^>]+>)*'
    r'0(?![\d.,\u00a0])', re.I)

def _ebay_zero_results(html):
    """True when eBay's own count heading says this search found nothing.
    Everything with an /itm/ link on such a page is a substitute."""
    return bool(_EBAY_ZERO_COUNT_RE.search(html or ""))

def _ebay_cut_rewrite(html):
    """(html, marker) truncated at eBay's substitute-grid marker.

    Real results sit ABOVE the marker and are kept, which is what makes this
    safe on a page that found two genuine hits and then padded the rest —
    those two still parse. `marker` is "" when nothing was cut."""
    text = html or ""
    best, hit = None, ""
    for mark in _EBAY_REWRITE_MARKERS:
        i = text.find(mark)
        if i != -1 and (best is None or i < best):
            best, hit = i, mark
    if best is None:
        return text, ""
    return text[:best], hit

def _parse_ebay_search_diag(html):
    """_parse_ebay_search plus a short reason string for the saved log.

    Reason is "" on a normal page, "zero-results" when eBay said it found
    nothing, or "cut@<marker>" when the substitute grid was trimmed off."""
    if _ebay_zero_results(html):
        return [], "zero-results"
    text, marker = _ebay_cut_rewrite(html)
    items = _parse_ebay_search_strict(text)
    if not items:
        items = _parse_ebay_search_loose(text)
    return items, ("cut@" + marker if marker else "")

def _parse_ebay_search(html):
    """Extract (title, price, item_url) tuples from an eBay search-results
    page. Tries the classic 's-item' card markup first; if that yields
    nothing (eBay ships newer layouts too), falls back to a looser pass that
    keys off /itm/ links directly.

    eBay's no-result substitute grid is dropped before either parser runs —
    see _ebay_cut_rewrite."""
    return _parse_ebay_search_diag(html)[0]

def _parse_ebay_search_loose(html):
    """Layout-robust fallback. eBay ships several search-result card designs
    (classic 's-item', newer 's-card'/'su-card', mobile), and the /itm/ anchor
    wraps a large block of nested markup — so instead of reading the anchor's
    own text we find every /itm/<id> link and pull a title + price from the
    card markup around it. TITLE comes from a window near the link (heading
    span, s-item__title, the newer su-styled-text primary line, image alt,
    aria-label — in that order). PRICE is searched across the WHOLE card —
    from this card's link up to the NEXT card's link — because in the s-card
    layout the price element sits thousands of characters after the anchor
    (past the srcset image block), beyond any fixed-size window. Card
    boundaries also stop a neighbour's price from bleeding in. Item ids are
    global, so the link is rebuilt canonically from the id."""
    out = []
    title_pats = (
        r'role="heading"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{3,180})',
        r's-item__title[^"]*"[^>]*>\s*(?:<span[^>]*>\s*)*([^<]{3,180})',
        r'su-styled-text[^"]*(?:primary|bold)[^"]*"[^>]*>\s*([^<]{3,180})',
        r'<img[^>]+alt="([^"]{3,180})"',
        r'aria-label="([^"]{3,180})"',
    )
    _CUR = r'(?:US\s*\$|C\s*\$|AU\s*\$|EUR|GBP|£|€|\$)'
    price_pats = (
        # eBay's own price element (new + classic class names)
        r'(?:s-card__price|s-item__price)[^>]*>\s*(?:<[^>]+>\s*)*'
        r'([^<]{1,60}\d[^<]{0,40})',
        # any styled-text span whose text starts with a currency
        r'su-styled-text[^"]*"[^>]*>\s*(' + _CUR + r'\s?\d[\d.,]*)',
        # bare currency-prefixed amount ($12.34, EUR 12,34, US $5.00)
        r'(?<![A-Za-z])(' + _CUR + r'\s?\d[\d.,]*)',
        # European suffix style (12,34 €)
        r'(\d[\d.,]*\s?(?:€|EUR))',
    )
    # first occurrence of each distinct item id, in page order — the gap
    # between one id's first link and the next id's first link IS the card
    firsts, seen = [], set()
    for m in re.finditer(r'/itm/(?:[^"/?\s]+/)?(\d{9,})', html):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            firsts.append((m.start(), m.group(1)))
    for k, (pos, iid) in enumerate(firsts):
        card_end = firsts[k + 1][0] if k + 1 < len(firsts) else pos + 9000
        card = html[pos: min(card_end, pos + 9000)]
        window = html[max(0, pos - 600): pos + 2600]
        # Title: search THIS card first (forward from its link) so a
        # neighbouring card's trailing spans can't be mistaken for it; the
        # pre-link window is only a fallback. A candidate that is just a
        # price ("$26.99") is skipped — some layouts style the price with the
        # same su-styled-text classes as the title.
        _pricey = re.compile(r"^(?:US\s*\$|C\s*\$|AU\s*\$|EUR|GBP|£|€|\$)"
                             r"\s?\d[\d.,]*$")
        title = ""
        for scope in (card, window):
            for pat in title_pats:
                for tm in re.finditer(pat, scope, re.I | re.S):
                    cand = re.sub(r"\s+", " ", tm.group(1)).strip()
                    if cand and not _pricey.match(cand):
                        title = cand
                        break
                if title:
                    break
            if title:
                break
        title = re.sub(r"\s+", " ", title).strip()
        title = re.sub(r"^New Listing\s*", "", title, flags=re.I)
        title = title.replace("&amp;", "&").replace("&nbsp;", " ").strip()
        low = title.lower()
        if not title or low in ("shop on ebay", "new listing") \
                or low.startswith("opens in a"):
            continue
        price = ""
        for pat in price_pats:
            pm = re.search(pat, card, re.S)
            if pm:
                cand = re.sub(r"<[^>]+>", " ", pm.group(1))
                cand = cand.replace("&nbsp;", " ").replace("&amp;", "&")
                cand = re.sub(r"\s+", " ", cand).strip()
                if re.search(r"\d", cand):
                    price = cand
                    break
        img = _first_image_url(card) or _first_image_url(window)
        out.append((title, price, f"https://www.ebay.com/itm/{iid}", img))
        if len(out) >= 120:
            break
    return out

def _parse_ebay_search_strict(html):
    """Classic 's-item' card markup: per-item chunks so fields can't bleed
    across listings; skips the 'Shop on eBay' placeholder card."""
    out = []
    for chunk in re.split(r'<li[^>]*class="[^"]*s-item', html)[1:]:
        lm = re.search(r'href="(?:(?:https?:)?//www\.ebay\.[a-z.]+)?'
                       r'/itm/(?:[^"/?]+/)?(\d+)[^"]*"', chunk)
        tm = re.search(r's-item__title[^>]*>(.{0,500}?)</(?:div|h3)>', chunk,
                       re.S)
        pm = re.search(r's-item__price[^>]*>(.{0,160}?)</span>', chunk, re.S)
        if not (lm and tm):
            continue
        def _txt(frag):
            return re.sub(r"\s+", " ",
                          re.sub(r"<[^>]+>", " ", frag or "")).strip()
        title = re.sub(r"^New Listing\s*", "", _txt(tm.group(1)), flags=re.I)
        if not title or title.lower() == "shop on ebay":
            continue
        url = f"https://www.ebay.com/itm/{lm.group(1)}"
        price = _txt(pm.group(1)).replace("&nbsp;", " ").strip() if pm else ""
        img = _first_image_url(chunk)
        out.append((title.replace("&amp;", "&"), price, url, img))
    return out

def _ebay_session():
    """A persistent session for eBay scraping. curl_cffi (real Chrome TLS
    fingerprint) when bundled — plain-requests TLS is a big reason eBay 403s —
    else a requests session carrying browser headers. Cookies persist across
    calls on the returned session, which is what the homepage warm-up needs."""
    try:
        from curl_cffi import requests as _cffi
        return _cffi.Session(impersonate="chrome"), True
    except Exception:
        s = requests.Session()
        s.headers.update(_SCRAPE_HEADERS)
        return s, False

def _ebay_get(sess, url, dom):
    """Fetch an eBay search URL on a warmed session, with headers that look
    like a same-site navigation from the homepage (Referer + Sec-Fetch), which
    matters to eBay's bot check. Returns (status, text)."""
    hdrs = {
        "Referer": f"https://{dom}/",
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "image/avif,image/webp,*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9,de;q=0.7,fr;q=0.6",
        "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin", "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
    }
    # The contract is (status, text), never raise — the retry below was
    # already guarded; guard the FIRST request too so a first-call network
    # drop returns (0, "") like any other miss instead of propagating.
    try:
        r = sess.get(url, headers=hdrs, timeout=_FB_TIMEOUT)
        st = getattr(r, "status_code", 0) or 0
        try:
            text = r.text or ""
        except Exception:
            text = ""
    except Exception:
        return 0, ""
    # N2 (Roadmap v6): eBay's bot wall throws the occasional one-off 503/429
    # (measured: 6 in 9,834 pages over 3.5 days). ONE polite retry after a
    # short pause recovers those without hammering a genuinely angry wall —
    # a second refusal is accepted as final.
    if st in (503, 429):
        _log_diag(f"eBay {dom}: HTTP {st} — retrying once after a pause")
        time.sleep(2.5)
        try:
            r = sess.get(url, headers=hdrs, timeout=_FB_TIMEOUT)
            st = getattr(r, "status_code", 0) or 0
            try:
                text = r.text or ""
            except Exception:
                text = ""
        except Exception:
            pass          # keep the first response's verdict
    return st, text

def search_ebay_direct(lock_name, status_cb, deep=False, origin=""):
    """Probe eBay's own search pages directly (origin-country domain first,
    then global ones) and return listing dicts whose titles match every word
    of the lock name. Deterministic — doesn't depend on the AI or on search
    engines having indexed the listing. Failures degrade to []."""
    domains = []
    od = ORIGIN_EBAY.get(origin)
    if od:
        domains.append(od)
    for d in _EBAY_GLOBAL:
        if d not in domains:
            domains.append(d)
    domains = domains[:5 if deep else 3]
    # Query variants (brand aliases like CAWI->Wittkopp, size forms, a native
    # lock word) fire on the FIRST/origin domain — the one most likely to hold
    # the listing — while the other domains get the exact term only, so recall
    # goes up without multiplying requests across every country.
    variants = _query_variants(lock_name, origin, deep)
    plan = []          # (domain, query_string, is_variant)
    for i, dom in enumerate(domains):
        if i == 0:
            for v in variants:
                plan.append((dom, v, v != lock_name))
        else:
            plan.append((dom, lock_name, False))
    tokens = _lock_tokens(lock_name)
    out, seen = [], set()
    # eBay 403s a cold /sch/ request that carries no session cookies. A real
    # browser gets those cookies by loading eBay first, so we do the same:
    # ONE persistent session (browser-TLS via curl_cffi when available), warmed
    # up on each domain's homepage before its first search. Cookies from the
    # warm-up ride along on the search requests.
    sess, _tls = _ebay_session()
    warmed = set()
    import time as _time
    for dom, qstr, is_var in plan:
        q = urllib.parse.quote_plus(qstr.strip())
        url = (f"https://{dom}/sch/i.html?_nkw={q}"
               f"&_ipg={240 if deep else 120}")
        try:
            status_cb(f"Probing {dom} directly"
                      + (f" ({qstr})…" if is_var else "…"))
            # Latch, same as every other site. search_ebay_direct never
            # reported to _probe_stats_note and never checked the drop set, so
            # a hunt against a blocked eBay made 1,750 requests and dropped
            # nothing. Per-domain, so a walled .de does not silence .com.
            # Latch, same as every other site. search_ebay_direct never
            # reported to _probe_stats_note and never checked the drop set, so
            # a hunt against a blocked eBay made 1,750 requests and dropped
            # nothing. Per-domain, so a walled .de does not silence .com.
            #
            # The homepage warm-up below is still per call. Hoisting it to a
            # process-wide TTL only saves requests if the SESSION is shared
            # too (_ebay_session builds a fresh one each call), and a warm mark
            # without the cookies it stands for would send cold requests into
            # eBay's wall. That is a session-lifetime change and wants testing
            # against live eBay, so it is deliberately not done here.
            if _batch_block_skip(f"eBay direct ({dom})"):
                continue
            if dom not in warmed:
                warmed.add(dom)
                try:
                    sess.get(f"https://{dom}/", timeout=_FB_TIMEOUT)
                    _time.sleep(0.4)
                except Exception:
                    pass
            st, text = _ebay_get(sess, url, dom)
            _probe_stats_note(f"eBay direct ({dom})", http=st)
            # Persistent diagnostic so a zero-result eBay is DEBUGGABLE from the
            # saved log: status, page size, whether the HTML even carries /itm/
            # links (if not, it's a wall or a JS-only shell, not a parser bug),
            # and whether it looks bot-walled.
            kb = len(text) // 1024
            has_itm = "/itm/" in text
            blocked = _looks_blocked(st, text)
            diag = (f"eBay diag {dom} '{qstr}': HTTP {st or 'none'}, {kb}KB, "
                    f"itm_links={'yes' if has_itm else 'NO'}, "
                    f"blocked={'yes' if blocked else 'no'}")
            if st != 200:
                _log_diag(diag)
                status_cb(f"  {dom}: HTTP {st or 'no response'} "
                          "on search page")
                continue
            items, why = _parse_ebay_search_diag(text)
            n_img = sum(1 for it in items if len(it) > 3 and it[3])
            n_price = sum(1 for it in items if it[1])
            _log_diag(diag + f", parsed={len(items)}, imgs={n_img}"
                             f", prices={n_price}"
                           + (f", {why}" if why else ""))
            # If eBay served listings (itm_links=yes) but the parser got no
            # titles — OR got titles but no photos — dump a cleaned sample of
            # the card markup around the first /itm/ link so the exact
            # structure (and image tag) is visible in the saved log.
            # `why` means the emptiness is already explained (eBay found
            # nothing and padded the page with substitutes), so no sample:
            # otherwise every no-result query would dump 1.6KB of eBay's
            # fallback grid into the log, which is most queries.
            if has_itm and not why and (not items or n_img == 0):
                _im = re.search(r'/itm/\d{9,}', text)
                if _im:
                    _s = text[max(0, _im.start() - 200): _im.start() + 1700]
                    _s = re.sub(r"\s+", " ", _s.replace("<", " <"))
                    _log_diag("eBay markup sample: " + _s[:1600])
            matched = 0
            for row in items:
                title, price, link = row[0], row[1], row[2]
                img = row[3] if len(row) > 3 else ""
                if tokens and not _match_tokens(title, tokens):
                    continue
                # (Lock-context filtering moved to display time — see
                # _refresh_table. Everything matching the tokens is stored so
                # the "Lock results only" box can be toggled after a scan.)
                if link in seen:
                    continue
                seen.add(link)
                matched += 1
                out.append({
                    "title": title, "price": price, "currency": "",
                    "condition": "used",
                    "site": "eBay" if dom == "www.ebay.com"
                            else "eBay (" + dom.replace("www.ebay.", "") + ")",
                    "url": link, "location": "",
                    "shipping": "unknown",
                    "notes": "found via direct eBay search",
                    "image": img, "preverified": True,
                })
            status_cb(f"  {dom}: {len(items)} result(s) parsed, "
                      f"{matched} matched")
        except Exception as ex:
            status_cb(f"  {dom}: probe error {ex}")
            continue
    return out

# ============================================================================
# eBay Browse API (official, no scraping) — one keyset covers all marketplaces
# ----------------------------------------------------------------------------
# Far more reliable than parsing HTML: no bot-walls, structured fields, and a
# single OAuth app credential (Client ID + Secret) queries EVERY eBay country
# via the X-EBAY-C-MARKETPLACE-ID header. Credentials come from the environment
# (EBAY_CLIENT_ID / EBAY_CLIENT_SECRET); if unset, this module is simply
# inert and the app falls back to the scrape probe. Nothing is hardcoded.
EBAY_OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"

EBAY_BROWSE_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"

EBAY_SCOPE = "https://api.ebay.com/oauth/api_scope"

# origin country -> eBay marketplace id (the API's equivalent of the domain).
ORIGIN_EBAY_MKT = {
    "Germany": "EBAY_DE", "Austria": "EBAY_AT", "Switzerland/Germany": "EBAY_CH",
    "Italy": "EBAY_IT", "France": "EBAY_FR", "Spain": "EBAY_ES",
    "Netherlands": "EBAY_NL", "UK": "EBAY_GB", "USA": "EBAY_US",
    "USA/UK": "EBAY_US", "Australia": "EBAY_AU", "Ireland": "EBAY_IE",
    "Belgium": "EBAY_BE", "Poland": "EBAY_PL",
}

_EBAY_MKT_GLOBAL = ["EBAY_US", "EBAY_GB", "EBAY_DE"]

# marketplace id -> currency + a human suffix for the site label
_EBAY_MKT_META = {
    "EBAY_US": ("USD", ""), "EBAY_GB": ("GBP", "co.uk"), "EBAY_DE": ("EUR", "de"),
    "EBAY_FR": ("EUR", "fr"), "EBAY_IT": ("EUR", "it"), "EBAY_ES": ("EUR", "es"),
    "EBAY_AT": ("EUR", "at"), "EBAY_CH": ("CHF", "ch"), "EBAY_NL": ("EUR", "nl"),
    "EBAY_AU": ("AUD", "com.au"), "EBAY_IE": ("EUR", "ie"),
    "EBAY_BE": ("EUR", "be"), "EBAY_PL": ("PLN", "pl"),
}

_ebay_token_cache = {"token": None, "exp": 0}

def _ebay_credentials():
    cid = os.environ.get("EBAY_CLIENT_ID", "").strip()
    secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    return (cid, secret) if (cid and secret) else (None, None)

def ebay_api_enabled():
    return _ebay_credentials()[0] is not None

def _ebay_token(status_cb=lambda s: None):
    """Fetch/cache an application OAuth token (client-credentials grant).
    Cached until ~1 min before expiry. Returns None if creds missing or the
    token call fails (caller then just skips the API)."""
    import time as _t
    cid, secret = _ebay_credentials()
    if not cid:
        return None
    now = _t.time()
    if _ebay_token_cache["token"] and now < _ebay_token_cache["exp"] - 60:
        return _ebay_token_cache["token"]
    try:
        import base64
        basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
        r = requests.post(
            EBAY_OAUTH_URL,
            headers={"Authorization": f"Basic {basic}",
                     "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "client_credentials", "scope": EBAY_SCOPE},
            timeout=30)
        if r.status_code != 200:
            status_cb(f"  eBay API auth failed: HTTP {r.status_code}")
            return None
        j = r.json()
        tok = j.get("access_token")
        if not tok:
            return None
        _ebay_token_cache["token"] = tok
        _ebay_token_cache["exp"] = now + int(j.get("expires_in", 7200))
        return tok
    except Exception as ex:
        status_cb(f"  eBay API auth error: {ex}")
        return None

def _parse_ebay_api_items(payload, marketplace):
    """Turn a Browse API item_summary/search JSON response into listing tuples
    (title, price_str, url, condition, location)."""
    out = []
    if not isinstance(payload, dict):
        return out          # defensive: eBay 200s are JSON objects, but a
        #                     malformed body must degrade, not raise
    for it in payload.get("itemSummaries", []) or []:
        title = (it.get("title") or "").strip()
        url = it.get("itemWebUrl") or it.get("itemHref") or ""
        price = ""
        pr = it.get("price") or {}
        if pr.get("value"):
            cur = pr.get("currency") or _EBAY_MKT_META.get(marketplace, ("", ""))[0]
            price = f"{pr['value']} {cur}".strip()
        cond = (it.get("condition") or "").strip().lower() or "used"
        loc = ""
        il = it.get("itemLocation") or {}
        loc = il.get("country") or ""
        img = (it.get("image") or {}).get("imageUrl") or ""
        if not img:
            ti = it.get("thumbnailImages") or []
            if ti:
                img = (ti[0] or {}).get("imageUrl") or ""
        if title and url:
            out.append((title, price, _canon_ebay_url(url), cond, loc, img))
    return out

def _ebay_api_params(lock_name, limit):
    """Browse-API query params. When the user's country is set, filter to
    listings that actually DELIVER there (deliveryCountry) — free precision
    the scrape path can't match."""
    p = {"q": lock_name.strip(), "limit": str(limit)}
    if _SHIPTO["iso2"]:
        p["filter"] = "deliveryCountry:" + _SHIPTO["iso2"]
    return p

def search_ebay_api(lock_name, status_cb, deep=False, origin=""):
    """Search eBay via the official Browse API across the origin marketplace
    first, then the global ones. Returns listing dicts shaped exactly like the
    scrape probe (so results merge/dedupe cleanly). Inert if no credentials."""
    tok = _ebay_token(status_cb)
    if not tok:
        return []
    markets = []
    om = ORIGIN_EBAY_MKT.get(origin)
    if om:
        markets.append(om)
    for m in _EBAY_MKT_GLOBAL:
        if m not in markets:
            markets.append(m)
    markets = markets[:5 if deep else 3]
    tokens = _lock_tokens(lock_name)
    limit = 100 if deep else 50
    out, seen = [], set()
    for mkt in markets:
        try:
            status_cb(f"eBay API: searching {mkt}…")
            r = requests.get(
                EBAY_BROWSE_URL,
                headers={"Authorization": f"Bearer {tok}",
                         "X-EBAY-C-MARKETPLACE-ID": mkt,
                         "Content-Type": "application/json"},
                params=_ebay_api_params(lock_name, limit),
                timeout=30)
            if r.status_code == 401:
                # token expired mid-run — refresh once and retry this market
                _ebay_token_cache["token"] = None
                tok = _ebay_token(status_cb)
                if not tok:
                    break
                r = requests.get(
                    EBAY_BROWSE_URL,
                    headers={"Authorization": f"Bearer {tok}",
                             "X-EBAY-C-MARKETPLACE-ID": mkt,
                             "Content-Type": "application/json"},
                    params=_ebay_api_params(lock_name, limit),
                    timeout=30)
            if r.status_code != 200:
                status_cb(f"  {mkt}: HTTP {r.status_code}")
                continue
            items = _parse_ebay_api_items(r.json(), mkt)
            suffix = _EBAY_MKT_META.get(mkt, ("", ""))[1]
            matched = 0
            for title, price, url, cond, loc, img in items:
                if tokens and not _match_tokens(title, tokens):
                    continue
                # (Lock-context filtering moved to display time — see
                # _refresh_table.)
                if url in seen:
                    continue
                seen.add(url)
                matched += 1
                out.append({
                    "title": title, "price": price, "currency": "",
                    "condition": cond,
                    "site": "eBay" if not suffix else f"eBay ({suffix})",
                    "url": url, "location": loc, "shipping": "unknown",
                    "notes": "found via eBay API", "image": img,
                    "preverified": True,
                })
            status_cb(f"  {mkt}: {len(items)} item(s), {matched} matched")
        except Exception as ex:
            status_cb(f"  {mkt}: eBay API error {ex}")
            continue
    return out

# How many token-matching titles WITHOUT lock wording it takes, on ONE site,
# before a one-word search name is treated as an ordinary word rather than a
# model name. Keil filled the German sites' 50-row parse cap; Maglok returns a
# handful anywhere. Anything under this is kept, because dropping a real
# listing is the worse mistake and the "Lock results only" box can still hide
# them at display time. Deliberately well clear of both numbers.
_ONE_WORD_FLOOD = 15


def _one_word_query(tokens):
    """True for a search whose whole identity is a single plain word — no
    model number, no second word. Those are the queries that need help: see
    the _has_lock_context call in _generic_probe."""
    return (isinstance(tokens, (list, tuple)) and len(tokens) == 1
            and str(tokens[0]).isalpha())


def _query_variants(term, origin="", deep=False):
    """The set of search strings to actually fire for one component: the term
    as written, brand-alias swaps, and (on origin-native sites) a native-
    language 'brand + lock word' form so German/French/etc. sellers' titles
    surface. Deduped (case-insensitively) and capped. The exact term is always
    first so precise matches lead."""
    variants = [term]
    seen = {_fold(term)}
    for v in _alias_variants(term):
        if v not in seen:
            variants.append(v)
            seen.add(v)
    # size-glued form: 'ABUS 83/45' also searches 'abus 8345' (eBay treats the
    # slash form and the glued form as different queries, so both are needed).
    ns = _norm_sizes(_fold(term))
    if ns != _fold(term) and ns not in seen:
        variants.append(ns)
        seen.add(ns)
    native = _NATIVE_LOCK_WORD.get(origin)
    if native:
        brand = term.split()[0] if term.split() else term
        cand = f"{brand} {native}"
        if _fold(cand) not in seen:
            variants.append(cand)
            seen.add(_fold(cand))
    cap = 5 if deep else 4
    return variants[:cap]

# One representative native lock word per origin, for query variants on that
# origin's own marketplaces (sellers there rarely write English "lock").
_NATIVE_LOCK_WORD = {
    "Germany": "schloss", "Austria": "schloss",
    "Switzerland/Germany": "schloss",
    "France": "serrure", "Italy": "serratura", "Spain": "cerradura",
    "Netherlands": "slot", "Poland": "zamek",
    "Sweden": "las", "Denmark/Sweden": "las", "Norway": "las",
    "Finland": "lukko",
}

# Per-sweep probe statistics (parsed/matched/HTTP per site), so a search's
# saved log can answer "why did site X show nothing" after the fact: a
# bot-walled site (HTTP 403) reads differently from a parser that found rows
# the token filter then rejected (N parsed / 0 matched) or a site with simply
# nothing to offer. Reset at the start of each sweep; guarded by a lock since
# the ~48 probes run concurrently. One search at a time (one-writer rule), so
# a single module-level dict is safe.
_PROBE_STATS_LOCK = threading.Lock()

_PROBE_STATS = {}

# --------------------------------------------------- batch-hunt block latch
# A batch hunt searches every site for every lock. When a site is refusing us
# outright — 403, 429 — it will refuse for the next 184 locks too, and each
# refusal still costs a DNS lookup, a TLS handshake and a timeout. Once a site
# has proven it is blocking, stop asking it for the rest of THAT batch.
#
# Only these statuses latch. They are the unambiguous "go away" answers and
# none of them depends on what was searched for:
#
#   401/403/407  refused / needs auth        429  rate limited
#   451          blocked for legal reasons   0    no response at all
#
# 404 deliberately does NOT latch: several sites answer a no-results search
# with 404, and Yahoo Auctions JP alternates between 404 and real results
# inside one batch. 5xx does not latch either — that is usually the site
# having a bad minute, not blocking us.
#
# Two strikes, not one, so a single blip does not cost a site the whole run.
# The latch is armed only for the duration of a batch hunt; a single search
# always tries everything, because that is often the user retrying on purpose.
# 503 belongs here as much as 429 does. It was the one blocking status the
# latch ignored, while net/transport._looks_blocked DID treat it as a wall —
# so a site returning 503 was retried on the alternate transport every time
# and never dropped for the batch.
_BATCH_BLOCK_STATUSES = (0, 401, 403, 407, 429, 451, 503)
_BATCH_BLOCK_STRIKES = 2
# v8.0.3: an AMBIGUOUS non-200 must not latch on two — several sites answer a
# no-results search with 404, and Yahoo Auctions JP genuinely alternates
# between 404 and results (that is why 404/202/247/500/502 are not in the
# list above, and they stay out). But "not proof of refusal" is not "ask
# forever": in a 56-lock hunt Gumtree UK answered HTTP 247 on every single
# lock from batch 6 to the end, Buyee 202 on all 56, and neither was ever
# dropped. A site that has answered non-200 on TEN different lock names in a
# row is not about to start on the eleventh, and any single 200 clears the
# count — so an alternating site like Yahoo Auctions JP never reaches this.
_BATCH_BLOCK_SOFT_STRIKES = 10
_BATCH_BLOCK_LOCK = threading.Lock()
_BATCH_BLOCK = {"armed": False, "strikes": {}, "dropped": {}, "saved": 0}


def batch_block_arm():
    """Start latching. Called when a batch hunt begins."""
    with _BATCH_BLOCK_LOCK:
        _BATCH_BLOCK["armed"] = True
        _BATCH_BLOCK["strikes"] = {}
        _BATCH_BLOCK["dropped"] = {}
        _BATCH_BLOCK["saved"] = 0


def batch_block_disarm():
    """Stop latching and report. Returns (dropped, saved) where dropped is
    {site: status} and saved is how many probes were skipped."""
    with _BATCH_BLOCK_LOCK:
        dropped = dict(_BATCH_BLOCK["dropped"])
        saved = int(_BATCH_BLOCK["saved"])
        _BATCH_BLOCK["armed"] = False
        _BATCH_BLOCK["strikes"] = {}
        _BATCH_BLOCK["dropped"] = {}
        _BATCH_BLOCK["saved"] = 0
    return dropped, saved


def batch_block_drop_reason(st):
    """How a site earned its drop, in words: the status and how many times in
    a row it took. v8.0.3 — the end-of-hunt line used to say every site was
    "dropped after refusing twice", which stopped being true when ambiguous
    statuses got their own, much higher threshold. Gumtree UK's HTTP 247 and
    Yahoo Auctions JP's 404 are dropped on ten, not two, and a log that says
    otherwise sends you looking for the wrong thing."""
    st = 0 if st in (None, 0) else int(st)
    need = (_BATCH_BLOCK_STRIKES if st in _BATCH_BLOCK_STATUSES
            else _BATCH_BLOCK_SOFT_STRIKES)
    return "%s \u00d7%d" % ("no response" if st == 0 else "HTTP %d" % st, need)


def batch_block_dropped():
    """{site: status} for the sites latched off so far in this batch."""
    with _BATCH_BLOCK_LOCK:
        return dict(_BATCH_BLOCK["dropped"])


def _batch_block_note(site, http):
    """One probe outcome. Returns the message to log if this call is what
    latched the site, else ""."""
    if not site:
        return ""
    st = 0 if http in (None, 0) else int(http)
    with _BATCH_BLOCK_LOCK:
        if not _BATCH_BLOCK["armed"]:
            return ""
        if site in _BATCH_BLOCK["dropped"]:
            return ""
        if st == 200:
            _BATCH_BLOCK["strikes"].pop(site, None)   # it answered; forgive
            return ""
        # An unambiguous refusal latches on two; anything else non-200 needs
        # to repeat ten times (see _BATCH_BLOCK_SOFT_STRIKES).
        need = (_BATCH_BLOCK_STRIKES if st in _BATCH_BLOCK_STATUSES
                else _BATCH_BLOCK_SOFT_STRIKES)
        n = _BATCH_BLOCK["strikes"].get(site, 0) + 1
        _BATCH_BLOCK["strikes"][site] = n
        if n < need:
            return ""
        _BATCH_BLOCK["dropped"][site] = st
    return ("Batch hunt: dropping %s for the rest of this batch — "
            "%s %d times in a row." %
            (site, ("no response" if st == 0 else "HTTP %d" % st), n))


def _batch_block_armed():
    """True while a BATCH hunt is running.

    This, not the `deep` flag, is what tells a single search from a hunt.
    `deep` looked like the right gate and is not: self.deep_var is an inert
    leftover (set True at creation, no checkbox anywhere), and the phone forces
    deep=True on single searches too. Gating paging on it would have paged
    every search anyone ever ran, which is the opposite of the intent."""
    with _BATCH_BLOCK_LOCK:
        return bool(_BATCH_BLOCK["armed"])


def _batch_block_skip(site):
    """True if this site is latched off; counts the probe we did not make."""
    with _BATCH_BLOCK_LOCK:
        if not _BATCH_BLOCK["armed"] or site not in _BATCH_BLOCK["dropped"]:
            return False
        _BATCH_BLOCK["saved"] += 1
        return True


def _probe_stats_reset():
    with _PROBE_STATS_LOCK:
        _PROBE_STATS.clear()

def _probe_stats_note(site, http=None, parsed=0, matched=0, error="",
                      add=False, oneword=0):
    """Record one probe outcome. add=True SUMS parsed/matched into the
    site's existing entry (multi-page probes like Leboncoin call once per
    page); a 200 from any page keeps the site marked reachable.

    `oneword` is how many token-matching rows the one-word flood rule threw
    away here. It is carried so the summary can NAME that, which the first
    cut of the rule did not: rows dropped for a reason the user never chose,
    counted nowhere, looked exactly like rows that were never there."""
    with _PROBE_STATS_LOCK:
        if add and site in _PROBE_STATS:
            prev = _PROBE_STATS[site]
            _PROBE_STATS[site] = {
                "http": 200 if (prev.get("http") == 200 or http == 200)
                        else (http if http is not None else prev.get("http")),
                "parsed": int(prev.get("parsed") or 0) + int(parsed),
                "matched": int(prev.get("matched") or 0) + int(matched),
                "error": prev.get("error") or error,
                "oneword": int(prev.get("oneword") or 0) + int(oneword),
            }
        else:
            _PROBE_STATS[site] = {"http": http, "parsed": int(parsed),
                                  "matched": int(matched), "error": error,
                                  "oneword": int(oneword)}
    # Outside the stats lock: every probe that learns an HTTP status reports
    # it here, which makes this the one place the latch has to watch.
    msg = _batch_block_note(site, http)
    if msg:
        try:
            _log_diag(msg)
        except Exception:
            pass

def _probe_summary_lines(order, results_by_name):
    """Compact per-sweep log lines. Line 1: sites that produced candidates.
    Line 2 (only when there is something to say): the NOTABLE zeros —
    HTTP failures / errors, sites whose parser found rows that the token
    filter then rejected, and (v8.0.3) the sites that fetched fine and parsed
    NOTHING, by name. That last group used to be a bare count; a permanently
    dead adapter hid inside it, indistinguishable from a site that simply had
    no results for this lock."""
    with _PROBE_STATS_LOCK:
        stats = dict(_PROBE_STATS)
    hits, filtered, httpbad, boring, flooded = [], [], [], [], []
    for name in order:
        _ow = int((stats.get(name) or {}).get("oneword") or 0)
        if _ow:
            flooded.append("%s(%d)" % (name, _ow))
        n = len(results_by_name.get(name) or [])
        st = stats.get(name)
        if n:
            hits.append(f"{name}={n}")
            continue
        if st is None:                     # probe with its own plumbing (OLX)
            boring.append(name)
            continue
        if st.get("error"):
            httpbad.append(f"{name}({st['error']})")
        elif st.get("http") not in (200, None):
            httpbad.append(f"{name}(HTTP {st['http']})")
        elif st.get("parsed"):
            filtered.append(f"{name}({st['parsed']} parsed/0 matched)")
        else:
            boring.append(name)
    lines = [f"Probe summary: {len(hits)} of {len(order)} sites returned "
             f"candidates" + (" — " + ", ".join(hits) if hits else "")]
    bits = []
    if httpbad:
        bits.append("blocked/error: " + ", ".join(httpbad))
    if filtered:
        bits.append("parsed but all filtered: " + ", ".join(filtered))
    if flooded:
        # Rows the one-word flood rule discarded. They were token matches; the
        # only thing against them was that the search name is a single ordinary
        # word and the title carried no lock wording. That is a judgement call,
        # so it gets said out loud rather than folded into a zero.
        bits.append("one-word name read as an ordinary word, rows dropped: "
                    + ", ".join(flooded))
    if boring:
        # v8.0.3: NAME them. This used to be a bare count, and that is how
        # Mercari JP went unnoticed: it answered HTTP 200 on every search of
        # two whole hunts and its parser read zero rows out of every one, but
        # it only ever showed up inside "nothing parsed: 30 site(s)" — which
        # looks exactly like a site that genuinely had no results. A site that
        # fetches fine and parses nothing, search after search, is a broken
        # adapter, and you cannot see that until it has a name.
        bits.append("nothing parsed (%d): %s"
                    % (len(boring), ", ".join(boring)))
    dropped = batch_block_dropped()
    if dropped:
        bits.append("%d dropped earlier in this batch: %s"
                    % (len(dropped), ", ".join(sorted(dropped))))
    if bits:
        lines.append("Probe zeros — " + "; ".join(bits))
    return lines

# ---------------------------------------------------------------------------
# Paging
#
# Marketplace search pages sort by relevance or recency, not by usefulness to a
# collector. Search a big Swedish site for a padlock word and page 1 is key
# blanks and door furniture; the PL 350 can be on page 3. Until now every
# adapter but Leboncoin asked for page 1 and stopped, so those listings were
# not "missed" — they were never requested.
#
# The page parameter for each site is NOT guessed. Every entry here is one the
# photo scrub already walks in production (see _SCRUB_SITES in
# lockhunter/photo_scrub.py), against the same URL the adapter requests. A
# guessed parameter is worse than none: most sites ignore an unknown query
# argument and serve page 1 again, so you would pay three times the requests
# for three copies of the same results and never notice.
#
# That failure mode is also why _paged_probe checks. If a later page returns
# nothing the first page did not already contain, the parameter did not work —
# it stops immediately and says so once. Adding a site here therefore costs one
# wasted request if the guess is wrong, not a silent tripling.
# Keyed by the name each adapter passes to _generic_probe, not the scrub's
# label for the same site — they differ ("Tori.fi" vs "Tori.fi (FI)"), and a
# near-miss here silently means no paging at all.
#
# All six were confirmed working by a live CHECK-SITES.bat run on 2026-08-23:
# each returned HTTP 200 and parsed 50-54 rows on page 1. A full page is
# exactly the case where page 2 has more to give.
_PAGE_PARAM = {
    "Tradera": "&paging={p}",
    "Blocket": "&page={p}",
    "Tori.fi (FI)": "&page={p}",
    "Finn.no (NO)": "&page={p}",
    "DBA.dk (DK)": "&page={p}",
    "Vinted": "&page={p}",
}

_DEEP_MAX_PAGES = 3          # only on a wishlist/priority hunt
_PAGE_PAUSE = 0.6            # same as _LBC_PAGE_PAUSE; one host, be a guest


def _paged_probe(site_name, url, parse_fn, lock_name, status_cb, note,
                 deep=False, fetch=None, max_pages=None):
    """_generic_probe, then the next page or two when the caller asked for
    depth AND this site has a page parameter we have actually verified.

    A single search is always one page: it is interactive, the user is
    waiting, and page 1 is where the good matches are. Depth is for the
    wishlist and priority hunts, which already run for minutes — and those
    are exactly the runs that arm the batch latch, which is how this tells
    the two apart.

    Stops as soon as continuing cannot help — a page that yielded nothing new,
    a page smaller than the one before it (that is what a last page looks
    like), or a page parameter that turned out to be ignored."""
    first = _generic_probe(site_name, url, parse_fn, lock_name, status_cb,
                           note, fetch=fetch)
    tmpl = _PAGE_PARAM.get(site_name)
    # `deep` is accepted so callers read naturally, but it is NOT the gate:
    # it is True for every search in the app (see _batch_block_armed). Paging
    # happens only inside a batch hunt, where nobody is sitting watching.
    if not tmpl or not _batch_block_armed():
        return first

    cap = int(max_pages or _DEEP_MAX_PAGES)
    if cap < 2 or not first:
        # Nothing on page 1 means nothing on page 2 either — and it is the
        # commonest case for a rare lock, which is why paging costs almost
        # nothing on the searches collectors actually run.
        return first

    out = list(first)
    seen = {r.get("url") for r in first if r.get("url")}
    prev_count = len(first)
    for p in range(2, cap + 1):
        if _batch_block_skip(site_name):
            break                      # latched off mid-hunt; stop paging
        time.sleep(_PAGE_PAUSE)
        page_url = url + tmpl.format(p=p)
        rows = _generic_probe(site_name, page_url, parse_fn, lock_name,
                              status_cb, note, fetch=fetch, stats_add=True)
        fresh = [r for r in rows if r.get("url") and r["url"] not in seen]
        if not fresh:
            if rows:
                # The page parsed, but every row was already on page 1 — the
                # site ignored the page parameter and served page 1 again.
                # Say so ONCE, and never pay for it again this run.
                _log_diag(f"{site_name}: page {p} repeated page 1 — the page "
                          f"parameter {tmpl!r} looks wrong; not paging this "
                          f"site again")
                _PAGE_PARAM.pop(site_name, None)
            break
        for r in fresh:
            seen.add(r["url"])
        out.extend(fresh)
        status_cb(f"  {site_name}: page {p} added {len(fresh)} more")
        if len(rows) < prev_count:
            break                      # a short page is the last page
        prev_count = len(rows)
    return out


def _generic_probe(site_name, url, parse_fn, lock_name, status_cb, note,
                   fetch=None, stats_add=False):
    """Fetch one search URL, run its parser, token-filter, shape into listing
    dicts. Best-effort; returns [] on any failure.

    Matching (Ferf 6.1.x): every token must appear in the TITLE — or, when
    the parser captured a DESCRIPTION (row[4]), in title+description
    combined. Description-matched rows get a "matched in description" note,
    so looser matches stay visible (real case: Leboncoin "Serrure FICHET
    Canon + Clefs" / "787 mono", where the model number lives only in the
    description and title-only matching missed both)."""
    tokens = _lock_tokens(lock_name)
    out, seen = [], set()
    noctx = []          # one-word query, title has no lock wording — see below
    try:
        status_cb(f"Probing {site_name} directly…")
        if fetch is not None:
            # site-specific transport (e.g. Leboncoin's warmed persistent
            # session) — falls back to the standard hardened GET on failure
            st, text = fetch(url, status_cb)
            if st != 200:
                st, text = _scrape_get(url, status_cb, label=site_name,
                                       headers=_MP_UA)
        else:
            st, text = _scrape_get(url, status_cb, label=site_name,
                                   headers=_MP_UA)
        if st != 200:
            status_cb(f"  {site_name}: HTTP {st or 'no response'} "
                      "on search page")
            _probe_stats_note(site_name, http=st, add=stats_add)
            return []
        items = parse_fn(text) or []
        matched = 0
        for row in items:
            title, price, link = row[0], row[1], row[2]
            img = row[3] if len(row) > 3 else ""
            desc = str(row[4]) if len(row) > 4 and row[4] else ""
            posted = row[5] if len(row) > 5 and row[5] else ""
            title = _sanitize_title(title)
            if not title:
                continue
            if not link or link in seen:
                continue
            via_desc = False
            if tokens and not _match_tokens(title, tokens):
                if desc and _match_tokens(title + " " + desc, tokens):
                    via_desc = True   # tokens split across title+description
                else:
                    continue
            # v8.0.3: a catalog name that is ONE plain word carries no model
            # number to discriminate on, so the token alone is not evidence.
            # "Keil" is a lock maker AND the German for wedge: it returned 331
            # of one 56-lock hunt's 387 results — wedges, wedge cushions,
            # canvas stretchers. The token matcher was right every time; the
            # word simply means something else.
            #
            # But the first cut of this dropped such titles OUTRIGHT, and that
            # was too blunt by half: "Maglok" is also one plain word, and it is
            # not a word in any language — so "MAGLOK", "Vintage Maglok" and
            # "Maglok 3005" were thrown away for lacking wording they had no
            # reason to carry, silently, on a lock Ferf owns. Keil and Maglok
            # are indistinguishable by title. What separates them is VOLUME: an
            # ordinary word fills a marketplace's whole first page, a coined
            # brand name returns a handful. So hold these rows aside and decide
            # per site once the page is read — see below.
            if _one_word_query(tokens) and not _has_lock_context(title):
                if link not in seen:
                    seen.add(link)
                    noctx.append((title, price, link, img, via_desc, posted))
                continue
            # Lock-context filtering (drop same-name non-lock items, e.g. a
            # "Sol" lock model vs. "Sol" sunglasses) now happens at DISPLAY time
            # in _refresh_table, so the "Lock results only" box is a reversible
            # post-scan toggle. Everything matching the tokens is stored here.
            seen.add(link)
            matched += 1
            # Thumbnail: use the parser's image if it captured one, else find
            # the listing's own photo in the card markup around its link.
            if not img:
                img = _img_near_link(text, link)
            out.append({
                "title": title.strip(), "price": price, "currency": "",
                "condition": "used", "site": site_name, "url": link,
                "location": "", "shipping": "unknown",
                "notes": note + ("  ·  matched in description" if via_desc
                                 else ""),
                "image": img, "preverified": True,
                "posted_at": _norm_posted_at(posted),
            })
        # The one-word rows held aside above. A site answering a genuine
        # one-word model name returns a few; a site answering an ordinary word
        # returns its whole first page, which is what Keil did on the German
        # sites (their parsers cap at 50 and it filled the cap). Below the
        # flood mark they are kept — losing a real listing is the worse error,
        # and the "Lock results only" box still hides them on demand. At or
        # above it they go, and the log SAYS so, by site and count: the first
        # cut of this dropped them in silence and that is how it took a user
        # noticing a missing padlock to find out.
        if noctx:
            if len(noctx) < _ONE_WORD_FLOOD:
                for _t, _p, _l, _i, _vd, _po in noctx:
                    matched += 1
                    out.append({
                        "title": _t.strip(), "price": _p, "currency": "",
                        "condition": "used", "site": site_name, "url": _l,
                        "location": "", "shipping": "unknown",
                        "notes": note + ("  ·  matched in description"
                                         if _vd else ""),
                        "image": _i or _img_near_link(text, _l),
                        "preverified": True,
                        "posted_at": _norm_posted_at(_po),
                    })
                noctx = []
            else:
                status_cb("  %s: %d one-word matches with no lock wording — "
                          "dropped (\"%s\" reads as an ordinary word here)"
                          % (site_name, len(noctx), lock_name))
        status_cb(f"  {site_name}: {len(items)} parsed, {matched} matched")
        _probe_stats_note(site_name, http=200, parsed=len(items),
                          matched=matched, add=stats_add,
                          oneword=len(noctx))
    except Exception as ex:
        status_cb(f"  {site_name}: probe error {ex}")
        _probe_stats_note(site_name, error=type(ex).__name__, add=stats_add)
        return []
    return out

# ---- Catawiki (auctions; global) ------------------------------------------
def _parse_catawiki(html):
    out = []
    # Catawiki renders lots as <a href="/en/l/12345-...">; titles in the anchor
    # or an adjacent heading. Prefer JSON-LD when present.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node), urlp if urlp.startswith("http")
                        else "https://www.catawiki.com" + urlp))
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/[a-z]{2}/l/(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        # aria-label usually holds the real lot title; prefer it when the
        # visible anchor text is empty or too short to be a title.
        am = re.search(r'aria-label="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        price = _mp_price_near(html, m.end())
        out.append((title, price, "https://www.catawiki.com" + href))
        if len(out) >= 50:
            break
    return out

def search_catawiki_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.catawiki.com/en/s?q={q}"
    return _generic_probe("Catawiki", url, _parse_catawiki, lock_name,
                          status_cb, "found via direct Catawiki search")

# ---- Leboncoin (France) ---------------------------------------------------
def _parse_leboncoin(html):
    out = []
    # Leboncoin is a Next.js app; listings live in __NEXT_DATA__ as JSON with
    # list_id + subject + price. Fall back to /<id>.htm anchors.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack = [data]
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    if node.get("list_id") and (node.get("subject") or node.get("subject_text")):
                        lid = node["list_id"]
                        title = node.get("subject") or node.get("subject_text") or ""
                        price = ""
                        pv = node.get("price")
                        if isinstance(pv, list) and pv:
                            price = f"{pv[0]} EUR"
                        elif isinstance(pv, (int, float, str)) and pv:
                            price = f"{pv} EUR"
                        url = node.get("url") or f"https://www.leboncoin.fr/ad/{lid}"
                        if not url.startswith("http"):
                            url = "https://www.leboncoin.fr" + url
                        # Leboncoin's ad objects carry the listing text as
                        # `body` — captured so the token filter can match
                        # model numbers sellers only put in the description
                        # ("Serrure vertibar 787"). Absent field = "" and
                        # behavior is exactly as before.
                        desc = node.get("body") or node.get("body_text") or ""
                        # ...and the posted date (`first_publication_date`,
                        # verified live in the ad JSON) → row[5], for the
                        # "hide older than 6 months" filter.
                        posted = (node.get("first_publication_date")
                                  or node.get("index_date") or "")
                        out.append((title, price, url, "",
                                    desc if isinstance(desc, str) else "",
                                    posted if isinstance(posted, str) else ""))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        # de-dupe by url
        seen, uniq = set(), []
        for t in out:
            if t[2] not in seen:
                seen.add(t[2]); uniq.append(t)
        return uniq
    for m in re.finditer(r'<a[^>]+href="(https://www\.leboncoin\.fr/(?:ad|[a-z_]+)/(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        if title:
            out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

# Leboncoin sits behind DataDome. Verified live (2026-08-11, real browser on
# the exact probe URL): the search page serves a parser-compatible
# __NEXT_DATA__ payload (35 title-matching ads for 'Fichet 787' on page 1 of
# 4; descriptions present as a `body` key but EMPTY on search pages), while
# cold cookie-less fetches get the challenge wall. DataDome issues its cookie
# on the first clean page, so the probe uses ONE persistent browser-TLS
# session, warmed on the homepage — the exact pattern that beats eBay's wall
# (see _ebay_session) — and reads up to _LBC_MAX_PAGES result pages.
_LBC_MAX_PAGES = 4

_LBC_PAGE_PAUSE = 0.6

_LBC_SESS = {"sess": None, "warmed": False}

def _lbc_reset_session():
    """Drop the cached Leboncoin session (tests; and a fresh start if a
    session ever goes stale mid-run)."""
    s = _LBC_SESS.get("sess")
    _LBC_SESS["sess"] = None
    _LBC_SESS["warmed"] = False
    try:
        if s is not None:
            s.close()
    except Exception:
        pass

def _warm_session_fetch(state, home_url, label, url, status_cb):
    """Shared engine for gated sites: ONE persistent browser-TLS session per
    site (curl_cffi when installed, plain requests otherwise), warmed on the
    site's homepage so cookie-issuing gates see a returning visitor — the
    pattern that beats eBay's wall. Returns (status, text); (0, "") on
    transport failure, after which the caller falls back to the standard
    hardened GET, so this can never be WORSE than the old behavior."""
    try:
        if state["sess"] is None:
            try:
                from curl_cffi import requests as _cffi
                state["sess"] = _cffi.Session(impersonate="chrome")
            except Exception:
                s = requests.Session()
                s.headers.update(_SCRAPE_HEADERS)
                state["sess"] = s
        sess = state["sess"]
        to = PROBE_TIMEOUT[-1] if isinstance(PROBE_TIMEOUT, (tuple, list)) \
            else PROBE_TIMEOUT
        if not state["warmed"]:
            try:
                sess.get(home_url, timeout=to)
            except Exception:
                pass   # warm-up is best-effort; the real GET decides
            state["warmed"] = True
        r = sess.get(url, headers=_SCRAPE_HEADERS, timeout=to)
        st = getattr(r, "status_code", 0) or 0
        try:
            text = r.text or ""
        except Exception:
            text = ""
        if _looks_blocked(st, text):
            status_cb(f"  {label}: bot-wall on warmed session (HTTP {st})")
            # v7.0.2 (B19): a wall that comes back as HTTP 200 (a challenge
            # page) used to be handed to the caller as a success, so no
            # transport fallback ran and the "page" parsed to nothing; and
            # the flagged session was kept, so every later probe paid a
            # doomed warmed request first. Report it as a failure (the
            # caller then tries the standard hardened GET) and drop the
            # session so the next probe re-warms with fresh cookies.
            # drop the reference only — another thread (a phone search, the
            # nightly scrub) may still be reading from this session object
            state["sess"] = None
            state["warmed"] = False
            return (st if st != 200 else 0), ""
        return st, text
    except Exception as ex:
        status_cb(f"  {label}: session fetch error {type(ex).__name__}")
        return 0, ""

def _lbc_fetch(url, status_cb):
    return _warm_session_fetch(_LBC_SESS, "https://www.leboncoin.fr/",
                               "Leboncoin", url, status_cb)

# Yahoo Auctions JP serves its 404 to non-browser clients (verified live
# 2026-08-11: the SAME search URL returns HTTP 200 with 94 item links in a
# real browser and HTTP 404 to the app) — a gate, not a moved page. It gets
# the same warmed-session treatment as Leboncoin.
_YJP_SESS = {"sess": None, "warmed": False}

def _yjp_fetch(url, status_cb):
    return _warm_session_fetch(_YJP_SESS, "https://auctions.yahoo.co.jp/",
                               "Yahoo Auctions JP", url, status_cb)

def search_leboncoin_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    base = f"https://www.leboncoin.fr/recherche?text={q}"
    pages = _LBC_MAX_PAGES if deep else 1
    out, seen = [], []
    for p in range(1, pages + 1):
        url = base if p == 1 else f"{base}&page={p}"
        with _PROBE_STATS_LOCK:
            before = int((_PROBE_STATS.get("Leboncoin") or {}).get("parsed")
                         or 0)
        rows = _generic_probe("Leboncoin", url, _parse_leboncoin, lock_name,
                              status_cb, "found via direct Leboncoin search",
                              fetch=_lbc_fetch, stats_add=True)
        with _PROBE_STATS_LOCK:
            after = int((_PROBE_STATS.get("Leboncoin") or {}).get("parsed")
                        or 0)
        for it in rows:
            u = it.get("url")
            if u and u not in seen:
                seen.append(u)
                out.append(it)
        # a page that PARSED nothing means the results ran out (or the wall
        # came down) — deeper pages won't help; stop politely.
        if after - before <= 0:
            break
        if p < pages:
            time.sleep(_LBC_PAGE_PAUSE)
    return out

# ---- Kleinanzeigen (Germany) ----------------------------------------------
def _parse_kleinanzeigen(html):
    out = []
    # Kleinanzeigen server-renders article cards: <article ... data-href="/s-anzeige/..">
    # with an <h2> title and a price <p class="aditem-main--middle--price...">.
    for m in re.finditer(r'<article[^>]*\bdata-href="(/s-anzeige/[^"]+)"(.*?)</article>',
                         html, re.S | re.I):
        href, inner = m.group(1), m.group(2)
        tm = re.search(r'<h2[^>]*>(.*?)</h2>', inner, re.S)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tm.group(1))).strip() if tm else ""
        am = re.search(r'aria-label="([^"]{5,200})"', inner)
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        # v7.0.2 (B19): the price <p> sits INSIDE a wrapper whose class also
        # says "price" (…--price-shipping > …--price-shipping--price), so the
        # first "price…>" hit used to be the wrapper and its immediate text
        # was whitespace — every row came back price-less, with no fallback.
        # Take the first "price…>" text that actually carries a digit, then
        # fall back to the generic price scan over the card.
        price = ""
        for pm in re.finditer(r'price[^>]*>(.*?)<', inner, re.S | re.I):
            cand = re.sub(r"\s+", " ",
                          re.sub(r"<[^>]+>", " ", pm.group(1))).strip()
            if re.search(r"\d", cand):
                price = cand
                break
        if not price:
            price = _mp_price_scan(re.sub(r"<[^>]+>", " ", inner))
        url = "https://www.kleinanzeigen.de" + href.split("?")[0]
        out.append((title, price, url))
        if len(out) >= 50:
            break
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/s-anzeige/[^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        href, inner = m.group(1), m.group(2)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        if title:
            out.append((title, _mp_price_near(html, m.end()),
                        "https://www.kleinanzeigen.de" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_kleinanzeigen_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.kleinanzeigen.de/s-suchanfrage.html?keywords={q}"
    return _generic_probe("Kleinanzeigen", url, _parse_kleinanzeigen, lock_name,
                          status_cb, "found via direct Kleinanzeigen search")

# Which extra probes to run for a given origin. Catawiki is global; Leboncoin
# is France-centric; Kleinanzeigen is Germany/Austria/Switzerland-centric —
# but all three run regardless (rare locks travel), origin just affects order.
# ---- Delcampe (collectibles; global) --------------------------------------
def _parse_delcampe(html):
    out = []
    # Delcampe item links look like /en_US/collectibles/.../<id>.html ; titles
    # in the anchor or its img alt, price in an adjacent .price/.item-price.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http")
                        else "https://www.delcampe.net" + urlp))
    if out:
        return out
    for m in re.finditer(
            r'<a[^>]+href="(https://www\.delcampe\.net/[^"]*?/(\d+)\.html)"[^>]*>(.*?)</a>',
            html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_delcampe_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.delcampe.net/en_US/collectibles/search?term={q}"
    return _generic_probe("Delcampe", url, _parse_delcampe, lock_name,
                          status_cb, "found via direct Delcampe search")

# ---- Ricardo (Switzerland) ------------------------------------------------
def _parse_ricardo(html):
    out = []
    # Ricardo is a Next.js app: articles in __NEXT_DATA__ with id/title/
    # buyNowPrice, and item URLs like /de/a/<slug>-<id>/.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack, seen = [data], set()
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    aid = node.get("id") or node.get("articleId")
                    title = node.get("title") or node.get("name") or ""
                    if aid and title and isinstance(title, str):
                        price = ""
                        for key in ("buyNowPrice", "startPrice", "price",
                                    "currentBidPrice"):
                            pv = node.get(key)
                            if isinstance(pv, dict):
                                pv = pv.get("amount") or pv.get("value")
                            if pv:
                                price = f"{pv} CHF"; break
                        slug = re.sub(r"[^a-z0-9]+", "-", _fold(title)).strip("-")[:60]
                        url = f"https://www.ricardo.ch/de/a/{slug}-{aid}/"
                        if url not in seen:
                            seen.add(url)
                            out.append((title, price, url))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/[a-z]{2}/a/[^"]*?-(\d+)/?)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.ricardo.ch" + href))
        if len(out) >= 50:
            break
    return out

def search_ricardo_direct(lock_name, status_cb, deep=False):
    # Path segment (not a ?query): spaces must be %20, not '+' — quote(), not
    # quote_plus(), or a multi-word term searches for the literal '+'.
    # safe="" (v7.0.2, B19): quote() keeps "/" by default, so a size term
    # like "ABUS 83/45" became TWO path segments (…/s/ABUS%2083/45) — the
    # site saw a truncated query. Percent-encoded (%2F) it stays one segment.
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://www.ricardo.ch/de/s/{q}"
    return _generic_probe("Ricardo", url, _parse_ricardo, lock_name,
                          status_cb, "found via direct Ricardo search")

def _parse_marktplaats(html):
    out = []
    # Marktplaats embeds results in a __NEXT_DATA__-like JSON and also renders
    # <a href="/v/.../m<id>-..."> anchors with a title span + price.
    for data in _script_json_blobs(html, '"itemId"'):
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                iid = node.get("itemId") or node.get("id")
                title = node.get("title") or ""
                if iid and title and isinstance(title, str):
                    price = ""
                    pv = node.get("priceInfo") or node.get("price")
                    if isinstance(pv, dict):
                        cents = pv.get("priceCents") or pv.get("amount")
                        if isinstance(cents, (int, float)):
                            price = f"{cents/100:.2f} EUR"
                    url = node.get("vipUrl") or node.get("url") or ""
                    if url and not url.startswith("http"):
                        url = "https://www.marktplaats.nl" + url
                    if url:
                        out.append((title, price, url))
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
        if out:
            break
    if out:
        seen, uniq = set(), []
        for t in out:
            if t[2] not in seen:
                seen.add(t[2]); uniq.append(t)
        return uniq
    for m in re.finditer(r'<a[^>]+href="(/v/[^"]*?/m?(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.marktplaats.nl" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_marktplaats_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.marktplaats.nl/q/{q}/"
    return _generic_probe("Marktplaats", url, _parse_marktplaats, lock_name,
                          status_cb, "found via direct Marktplaats search")

# ---- Tradera (Sweden) -----------------------------------------------------
def _parse_tradera(html):
    out = []
    # Tradera exposes JSON-LD ItemList and renders /item/<cat>/<id>/<slug>.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http")
                        else "https://www.tradera.com" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    for m in re.finditer(r'<a[^>]+href="(/item/\d+/(\d+)/[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.tradera.com" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_tradera_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.tradera.com/search?q={q}"
    return _paged_probe("Tradera", url, _parse_tradera, lock_name,
                        status_cb, "found via direct Tradera search",
                        deep=deep)

# ---- Subito (Italy) -------------------------------------------------------
def _parse_subito(html):
    out = []
    # Subito renders <a href=".../<slug>-<id>.htm"> cards; titles in an <h2>,
    # price in a span[class*=price]. JSON-LD sometimes present.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and urlp.startswith("http"):
            out.append((name, _offer_price(node), urlp))
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(https://www\.subito\.it/[^"]*?-(\d+)\.htm)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        tm = re.search(r'<h2[^>]*>(.*?)</h2>', inner, re.S)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ",
                       tm.group(1) if tm else inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        pm = re.search(r'price[^>]*>(.*?)<', inner, re.S | re.I)
        price = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pm.group(1))).strip() if pm else ""
        if not price:
            price = _mp_price_near(html, m.end())
        out.append((title, price, href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_subito_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.subito.it/annunci-italia/vendita/usato/?q={q}"
    return _generic_probe("Subito", url, _parse_subito, lock_name,
                          status_cb, "found via direct Subito search")

# ---- Blocket (Sweden) -----------------------------------------------------
def _parse_blocket(html):
    out = []
    # Blocket is a Next.js app; ads carry an id + subject + price, and item
    # URLs look like /annons/.../<id>. Try JSON blobs then anchors.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack, seen = [data], set()
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    aid = node.get("ad_id") or node.get("id")
                    subj = node.get("subject") or node.get("heading") or ""
                    if aid and subj and isinstance(subj, str):
                        price = ""
                        pv = node.get("price")
                        if isinstance(pv, dict):
                            pv = pv.get("value") or pv.get("amount")
                        if pv:
                            price = f"{pv} SEK"
                        url = node.get("share_url") or node.get("url") or \
                            f"https://www.blocket.se/annons/{aid}"
                        if not url.startswith("http"):
                            url = "https://www.blocket.se" + url
                        if url not in seen:
                            seen.add(url)
                            out.append((subj, price, url))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(https://www\.blocket\.se/annons/[^"]*?(\d+))"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_blocket_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # Blocket moved onto the Schibsted 'recommerce' platform (verified from
    # a real saved search page, 2026-08-13 — same <article> markup as
    # Finn/Tori/DBA). Old __NEXT_DATA__ parser kept as fallback.
    url = f"https://www.blocket.se/recommerce/forsale/search?q={q}"
    return _paged_probe(
        "Blocket", url,
        lambda h: _parse_recommerce(h) or _parse_blocket(h),
        lock_name, status_cb, "found via direct Blocket search", deep=deep)

# ---- Willhaben (Austria) --------------------------------------------------
def _parse_willhaben(html):
    out = []
    # Willhaben embeds results in a __NEXT_DATA__ blob with heading + price +
    # a seo url; item pages end in -<id>/.
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
            stack, seen = [data], set()
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict):
                    # willhaben stores attributes as a list of {name,values}
                    attrs = node.get("attributes")
                    if isinstance(attrs, dict):
                        attrs = attrs.get("attribute")
                    if isinstance(attrs, list) and node.get("id"):
                        amap = {}
                        for a in attrs:
                            if isinstance(a, dict) and a.get("name"):
                                vals = a.get("values") or a.get("value")
                                if isinstance(vals, list) and vals:
                                    amap[a["name"]] = vals[0]
                                elif vals:
                                    amap[a["name"]] = vals
                        title = amap.get("HEADING") or ""
                        seo = amap.get("SEO_URL") or ""
                        price = amap.get("PRICE_FOR_DISPLAY") or amap.get("PRICE") or ""
                        if price and not re.search(r"[€A-Za-z]", str(price)):
                            price = f"{price} EUR"
                        if title and seo:
                            url = seo if seo.startswith("http") else \
                                "https://www.willhaben.at/iad/" + seo.lstrip("/")
                            if url not in seen:
                                seen.add(url)
                                out.append((title, str(price), url))
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        except Exception:
            pass
    if out:
        return out
    for m in re.finditer(r'<a[^>]+href="(/iad/[^"]*?-(\d+)/?)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.willhaben.at" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_willhaben_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword={q}"
    return _generic_probe("Willhaben", url, _parse_willhaben, lock_name,
                          status_cb, "found via direct Willhaben search")

# ---- Etsy (vintage/handmade; global) --------------------------------------
def _parse_etsy(html):
    out = []
    # Etsy exposes JSON-LD ItemList of products, and renders /listing/<id>/slug
    # anchors otherwise.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and "/listing/" in urlp:
            out.append((name, _offer_price(node), urlp.split("?")[0]))
    if out:
        return out
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(https://www\.etsy\.com/listing/(\d+)/[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, lid, inner = m.group(1), m.group(2), m.group(3)
        if lid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(lid)
        out.append((title, _mp_price_near(html, m.end()), href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_etsy_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # bias toward vintage/collectible where old locks live
    url = f"https://www.etsy.com/search?q={q}"
    return _generic_probe("Etsy", url, _parse_etsy, lock_name,
                          status_cb, "found via direct Etsy search")

# ---- 2dehands (Belgium) — same platform family as Marktplaats -------------
def _parse_2dehands(html):
    out = []
    for data in _script_json_blobs(html, '"itemId"'):
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                iid = node.get("itemId") or node.get("id")
                title = node.get("title") or ""
                if iid and title and isinstance(title, str):
                    price = ""
                    pv = node.get("priceInfo") or node.get("price")
                    if isinstance(pv, dict):
                        cents = pv.get("priceCents") or pv.get("amount")
                        if isinstance(cents, (int, float)):
                            price = f"{cents/100:.2f} EUR"
                    url = node.get("vipUrl") or node.get("url") or ""
                    if url and not url.startswith("http"):
                        url = "https://www.2dehands.be" + url
                    if url:
                        out.append((title, price, url))
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
        if out:
            break
    if out:
        seen, uniq = set(), []
        for t in out:
            if t[2] not in seen:
                seen.add(t[2]); uniq.append(t)
        return uniq
    for m in re.finditer(r'<a[^>]+href="(/v/[^"]*?/m?(\d+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, _id, inner = m.group(1), m.group(2), m.group(3)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        out.append((title, _mp_price_near(html, m.end()),
                    "https://www.2dehands.be" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_2dehands_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.2dehands.be/q/{q}/"
    return _generic_probe("2dehands", url, _parse_2dehands, lock_name,
                          status_cb, "found via direct 2dehands search")

# ---- Buyee (proxy for Yahoo Auctions Japan + Mercari; English) ------------
# Buyee is an international proxy that resells Japanese listings in English —
# easier to search AND buy than the native JP sites, so we probe it directly.
def _parse_buyee(html):
    out = []
    # Buyee item links look like /item/yahoo/auction/<id> or /item/mercari/...
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http")
                        else "https://buyee.jp" + urlp))
    if out:
        return out
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(/item/[a-z]+/[a-z0-9]+/([A-Za-z0-9]+))"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        price = _mp_price_near(html, m.end())
        if not price:
            pm = re.search(r'(¥|JPY|\$|US\s*\$)\s?[\d,]+', html[m.end():m.end()+300])
            price = pm.group(0).strip() if pm else ""
        out.append((title, price, "https://buyee.jp" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_buyee_direct(lock_name, status_cb, deep=False):
    # Path segment (not a ?query): spaces must be %20, not '+'; safe="" keeps
    # a "/" inside the term as %2F (one segment) — see search_ricardo_direct.
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://buyee.jp/item/search/query/{q}"
    return _generic_probe("Buyee (JP)", url, _parse_buyee, lock_name,
                          status_cb, "found via direct Buyee search")

# ---- Yahoo Auctions Japan (native) ----------------------------------------
def _parse_yahoo_jp(html):
    out = []
    # Auction item URLs: auctions.yahoo.co.jp/jp/auction/<id>. Titles in the
    # anchor; prices shown with ¥. Many listings are Japanese-only, so token
    # matching will naturally drop non-Latin ones — that's expected.
    seen = set()
    for m in re.finditer(r'<a[^>]+href="(https://(?:page\.)?auctions\.yahoo\.co\.jp/jp/auction/([a-z0-9]+)[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        pm = re.search(r'¥\s?[\d,]+', html[m.end():m.end()+300])
        price = pm.group(0).strip() if pm else ""
        out.append((title, price, href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_yahoo_jp_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://auctions.yahoo.co.jp/search/search?p={q}"
    # warmed-session fetch: Yahoo 404s non-browser clients (see _yjp_fetch)
    return _generic_probe("Yahoo Auctions JP", url, _parse_yahoo_jp, lock_name,
                          status_cb, "found via direct Yahoo Auctions JP search",
                          fetch=_yjp_fetch)

# ---- Mercari Japan (native) -----------------------------------------------
def _parse_mercari_jp(html):
    out = []
    # Mercari JP item URLs: jp.mercari.com/item/<id>. Heavily JS-rendered; try
    # JSON-LD and item anchors. Japanese-only titles will be filtered by tokens.
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and "/item/" in urlp:
            out.append((name, _offer_price(node), urlp.split("?")[0]))
    if out:
        return out
    seen = set()
    # v8.0.3: quote-agnostic, and href may be the FIRST attribute. The old
    # pattern demanded [^>]+ before href (so <a href=...> with nothing in
    # front never matched) and a double quote (so a templating change to
    # single quotes would silently kill the adapter while the page stayed
    # perfectly readable). Neither requirement was ever load-bearing; both
    # are ways to stop parsing a page that has not changed in any way that
    # matters. Same shape, fewer excuses to miss it.
    for m in re.finditer(r'<a[^>]*\shref=["\'](/item/(m?\d+))["\'][^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        pm = re.search(r'(¥|JPY)\s?[\d,]+', html[m.end():m.end()+300])
        price = pm.group(0).strip() if pm else ""
        out.append((title, price, "https://jp.mercari.com" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_mercari_jp_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://jp.mercari.com/search?keyword={q}"
    return _generic_probe("Mercari JP", url, _parse_mercari_jp, lock_name,
                          status_cb, "found via direct Mercari JP search")

# ---- OLX (Poland, Portugal, Ukraine, …) -----------------------------------
# OLX runs the same platform across countries on separate domains. It
# server-renders listing cards with a data-cy="l-card" wrapper, a title in an
# <h6>/<h4>, a price element, and item links like /d/oferta/<slug>-ID<id>.html.
_OLX_DOMAINS = {
    "Poland": "www.olx.pl", "Portugal": "www.olx.pt", "Ukraine": "www.olx.ua",
    "Russia/Ukraine": "www.olx.ua",
    "Romania": "www.olx.ro", "Bulgaria": "www.olx.bg",
    "Kazakhstan": "www.olx.kz", "Uzbekistan": "www.olx.uz",
}

_OLX_CUR = {"www.olx.pl": "PLN", "www.olx.pt": "EUR", "www.olx.ua": "UAH",
            "www.olx.ro": "RON", "www.olx.bg": "BGN", "www.olx.kz": "KZT",
            "www.olx.uz": "UZS"}

def _parse_olx(html, domain):
    out, seen = [], set()
    cur = _OLX_CUR.get(domain, "")
    # Preferred: per-card blocks so title & price can't bleed across listings.
    for cm in re.finditer(r'<div[^>]+data-cy="l-card"[^>]*>(.*?)</div>\s*</div>\s*</div>',
                          html, re.S | re.I):
        card = cm.group(1)
        lm = re.search(r'href="(/d/oferta/[^"]*?-ID([A-Za-z0-9]+)\.html[^"]*)"', card)
        if not lm:
            continue
        iid = lm.group(2)
        if iid in seen:
            continue
        tm = re.search(r'<h[46][^>]*>(.*?)</h[46]>', card, re.S)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", tm.group(1))).strip() if tm else ""
        if not title:
            am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', card)
            title = am.group(1).strip() if am else ""
        if not title:
            continue
        pm = re.search(r'data-testid="ad-price"[^>]*>(.*?)<', card, re.S | re.I)
        if not pm:
            pm = re.search(r'([\d\s.,]+\s*(?:zł|€|₴|PLN|EUR|грн))', card)
        price = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pm.group(1))).strip() if pm else ""
        if price and cur and not re.search(r"[a-zA-Zł€₴]", price):
            price = f"{price} {cur}"
        seen.add(iid)
        url = lm.group(1)
        out.append((title, price, f"https://{domain}" + url.split("?")[0]))
        if len(out) >= 50:
            break
    if out:
        return out
    # Fallback: bare offer anchors anywhere on the page.
    for m in re.finditer(r'<a[^>]+href="(/d/oferta/[^"]*?-ID([A-Za-z0-9]+)\.html[^"]*)"[^>]*>(.*?)</a>',
                         html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(iid)
        price = _mp_price_near(html, m.end())
        if price and cur and not re.search(r"[a-zA-Zł€₴]", price):
            price = f"{price} {cur}"
        out.append((title, price, f"https://{domain}" + href.split("?")[0]))
        if len(out) >= 50:
            break
    return out

def search_olx_direct(lock_name, status_cb, deep=False, origin=""):
    """Search OLX on the origin country's domain when known (olx.pl for Polish
    brands, olx.pt for Portuguese, olx.ua for Ukrainian). For other origins,
    default to olx.pl since that's where most collectible European lock
    listings on OLX appear."""
    domain = _OLX_DOMAINS.get(origin, "www.olx.pl")
    # Path segment (not a ?query): spaces must be %20, not '+'; safe="" keeps
    # a "/" inside the term as %2F (one segment) — see search_ricardo_direct.
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://{domain}/oferty/q-{q}/"
    return _generic_probe(f"OLX ({domain.replace('www.olx.', '')})", url,
                          lambda h: _parse_olx(h, domain), lock_name,
                          status_cb, "found via direct OLX search")

# ---- Tori.fi (Finland) — home of Abloy stock ------------------------------
def _parse_recommerce(html):
    """Schibsted 'recommerce' search results — tori.fi AND finn.no since
    their redesigns (markup verified LIVE 2026-08-11 on both): <article>
    cards; an overlay <a href=".../recommerce/forsale/item/<id>"> whose text
    is EMPTY (so anchor-text scans see nothing); the title in
    <h2 id="search-ad-<id>-...">; the price a bare <span>320 €</span> /
    <span>45 000 kr</span>; images on img.tori.net / finn CDNs."""
    out, seen = [], set()
    for chunk in re.split(r"<article\b", html)[1:]:
        lm = re.search(
            r'href="(https://www\.[a-z0-9.]+/recommerce/forsale/item/(\d+))"',
            chunk)
        if not lm:
            continue
        url, iid = lm.group(1), lm.group(2)
        if iid in seen:
            continue
        tm = re.search(r'<h2[^>]*id="search-ad-' + re.escape(iid) +
                       r'[^"]*"[^>]*>(.*?)</h2>', chunk, re.S)
        if not tm:
            tm = re.search(r"<h2[^>]*>(.*?)</h2>", chunk, re.S)
        if not tm:
            continue
        title = re.sub(r"\s+", " ",
                       re.sub(r"<[^>]+>", " ", tm.group(1))).strip()
        if not title:
            continue
        # v7.0.2 (B19): "kr" may carry the Danish/Norwegian full stop
        # ("1.200 kr." on dba.dk) — the old (?:€|kr) demanded "<" right after
        # "kr" and left every such row price-less; and a card whose price
        # sits in other markup now gets the generic card-wide price scan
        # instead of nothing (the recommerce rows never went through
        # _enrich_prices_from_html).
        pm = re.search(r">\s*([\d][\d\s\u00a0.,]*\s*(?:€|kr\.?))\s*<", chunk)
        price = re.sub(r"\s+", " ", pm.group(1)).strip() if pm else ""
        if not price:
            price = _mp_price_scan(re.sub(r"<[^>]+>", " ", chunk))
        im = re.search(r'<img[^>]+src="(https://[^"]+)"', chunk)
        seen.add(iid)
        out.append((title, price, url, im.group(1) if im else ""))
        if len(out) >= 60:
            break
    return out

def _parse_tori(html):
    out = _parse_recommerce(html)
    if out:
        return out
    # legacy fallbacks, kept in case the markup flips again
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://www.tori.fi" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(https://www\.tori\.fi/[^"]*?/(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.tori.fi")

def search_tori_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # old /koko_suomi search is a hard 404 since the redesign (verified live)
    url = f"https://www.tori.fi/recommerce/forsale/search?q={q}"
    return _paged_probe("Tori.fi (FI)", url, _parse_tori, lock_name,
                        status_cb, "found via direct Tori.fi search",
                        deep=deep)

# ---- Huuto.net (Finland auctions) -----------------------------------------
def _parse_huuto(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/kohde/[^"]*?/(\d+))"[^>]*>(.*?)</a>',
        "https://www.huuto.net")

def search_huuto_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.huuto.net/haku?words={q}"
    return _generic_probe("Huuto.net (FI)", url, _parse_huuto, lock_name,
                          status_cb, "found via direct Huuto.net search")

# ---- Gumtree (UK and AU share the platform) -------------------------------
def _parse_gumtree(html, domain):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else f"https://{domain}" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(/p/[^"]*?/(\d+))"[^>]*>(.*?)</a>',
        f"https://{domain}")

def search_gumtree_uk_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.gumtree.com/search?search_scope=false&q={q}"
    return _generic_probe("Gumtree (UK)", url,
                          lambda h: _parse_gumtree(h, "www.gumtree.com"),
                          lock_name, status_cb,
                          "found via direct Gumtree UK search")

def search_gumtree_au_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.gumtree.com.au/s-search?keyword={q}"
    return _generic_probe("Gumtree (AU)", url,
                          lambda h: _parse_gumtree(h, "www.gumtree.com.au"),
                          lock_name, status_cb,
                          "found via direct Gumtree AU search")

# ---- Wallapop (Spain) -----------------------------------------------------
def _parse_wallapop(html):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp and "/item/" in urlp:
            out.append((name, _offer_price(node), urlp.split("?")[0]))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(https://(?:es\.)?wallapop\.com/item/([a-z0-9-]+))"[^>]*>(.*?)</a>',
        "https://es.wallapop.com")

def search_wallapop_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://es.wallapop.com/app/search?keywords={q}"
    return _generic_probe("Wallapop (ES)", url, _parse_wallapop, lock_name,
                          status_cb, "found via direct Wallapop search")

# ---- Milanuncios (Spain) --------------------------------------------------
def _parse_milanuncios(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/[a-z-]+/[^"]*?-(\d+)\.htm)"[^>]*>(.*?)</a>',
        "https://www.milanuncios.com")

def search_milanuncios_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.milanuncios.com/anuncios/?s={q}"
    return _generic_probe("Milanuncios (ES)", url, _parse_milanuncios,
                          lock_name, status_cb,
                          "found via direct Milanuncios search")

# ---- Finn.no (Norway) -----------------------------------------------------
def _parse_finn(html):
    out = _parse_recommerce(html)
    if out:
        return out
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://www.finn.no" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(https://www\.finn\.no/[^"]*?finnkode=(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.finn.no", keep_query=True)

def search_finn_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # old /bap/forsale/search.html is gone since FINN's redesign (verified)
    url = f"https://www.finn.no/recommerce/forsale/search?q={q}"
    return _paged_probe("Finn.no (NO)", url, _parse_finn, lock_name,
                        status_cb, "found via direct Finn.no search",
                        deep=deep)

# ---- ShopGoodwill (USA auctions) ------------------------------------------
def _parse_shopgoodwill(html):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://shopgoodwill.com" + urlp))
    if out:
        return out
    return _anchor_scan(
        html, r'<a[^>]+href="(/item/(\d+))"[^>]*>(.*?)</a>',
        "https://shopgoodwill.com")

def search_shopgoodwill_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://shopgoodwill.com/categories/listing?st={q}"
    return _generic_probe("ShopGoodwill (US)", url, _parse_shopgoodwill,
                          lock_name, status_cb,
                          "found via direct ShopGoodwill search")

# ---- GovDeals (USA government surplus auctions) ----------------------------
def _parse_govdeals(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/[^"]*?asset[^"]*?/(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.govdeals.com")

def search_govdeals_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.govdeals.com/index.cfm?fa=Main.AdvSearchResults&kWord={q}"
    return _generic_probe("GovDeals (US)", url, _parse_govdeals, lock_name,
                          status_cb, "found via direct GovDeals search")

# ---- LiveAuctioneers (global specialty/estate auctions) --------------------
def _parse_liveauctioneers(html):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else "https://www.liveauctioneers.com" + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(
        html, r'<a[^>]+href="(/item/(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https://www.liveauctioneers.com")

def search_liveauctioneers_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.liveauctioneers.com/search/?keyword={q}"
    return _generic_probe("LiveAuctioneers", url, _parse_liveauctioneers,
                          lock_name, status_cb,
                          "found via direct LiveAuctioneers search")

# ---- Yad2 (Israel) — Hebrew, best-effort (cross-script matching limited) ---
def _parse_yad2(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/item/([a-z0-9]+))"[^>]*>(.*?)</a>',
        "https://www.yad2.co.il")

def search_yad2_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.yad2.co.il/products/search?query={q}"
    return _generic_probe("Yad2 (IL)", url, _parse_yad2, lock_name,
                          status_cb, "found via direct Yad2 search")

# ---- Avito (Russia) — Cyrillic, best-effort, heavily bot-defended ----------
def _parse_avito(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(/[^"]*?_(\d{6,})[^"]*)"[^>]*>(.*?)</a>',
        "https://www.avito.ru")

def search_avito_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.avito.ru/all?q={q}"
    return _generic_probe("Avito (RU)", url, _parse_avito, lock_name,
                          status_cb, "found via direct Avito search")

# ---- Taobao/Xianyu (China) — best-effort, very hostile to automation -------
def _parse_taobao(html):
    return _anchor_scan(
        html, r'<a[^>]+href="(//item\.taobao\.com/[^"]*?id=(\d+)[^"]*)"[^>]*>(.*?)</a>',
        "https:", keep_query=True)

def search_taobao_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://s.taobao.com/search?q={q}"
    return _generic_probe("Taobao (CN)", url, _parse_taobao, lock_name,
                          status_cb, "found via direct Taobao search")

# ---- Bland.is (Iceland) ---------------------------------------------------
def search_bland_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://bland.is/leit/?q={q}"
    return _generic_probe(
        "Bland.is (IS)", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/[^"]*?/(\d{4,})[^"]*)"[^>]*>(.*?)</a>',
                               "https://bland.is"),
        lock_name, status_cb, "found via direct Bland.is search")

# ---- DBA.dk (Denmark) -----------------------------------------------------
def search_dba_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # DBA moved onto the Schibsted 'recommerce' platform (verified live
    # 2026-08-13: /soeg redirects there; same <article> markup as Finn and
    # Tori, so the shared parser reads it). Old id- anchor kept as fallback.
    url = f"https://www.dba.dk/recommerce/forsale/search?q={q}"
    return _paged_probe(
        "DBA.dk (DK)", url,
        lambda h: _parse_recommerce(h) or _ld_or_anchor(
            h, "https://www.dba.dk",
            r'<a[^>]+href="(https://www\.dba\.dk/[^"]*?id-(\d+)[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct DBA.dk search", deep=deep)

# ---- Osta.ee (Estonia) ----------------------------------------------------
def search_osta_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # /otsi is a hard 404; the live search form (verified 2026-08-11) is a
    # GET to /?fuseaction=search.search with the query in q[q]
    url = (f"https://www.osta.ee/?fuseaction=search.search&q%5Bq%5D={q}"
           f"&q%5Bshow_items%5D=1")
    return _generic_probe(
        "Osta.ee (EE)", url,
        lambda h: _ld_or_anchor(h, "https://www.osta.ee",
                                r'<a[^>]+href="(/[^"]*?-(\d{5,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Osta.ee search")

# ---- SS.com (Latvia) ------------------------------------------------------
def search_sscom_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.ss.com/en/search/?q={q}"
    return _generic_probe(
        "SS.com (LV)", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/en/[^"]*?/[a-z0-9]+/([a-z0-9]+)\.html)"[^>]*>(.*?)</a>',
                               "https://www.ss.com"),
        lock_name, status_cb, "found via direct SS.com search")

# ---- Skelbiu (Lithuania) --- REMOVED in v8.0.3 ----------------------------
# Both DoneDeal and Skelbiu are gone from the search, at Ferf's call. Neither
# had produced a single result in a long time and both cost a request per
# lock: the direct probe answered HTTP 403 every time, and the browser
# extension — their only other route — returned 0 listings on every query of a
# 56-lock hunt. That is 2 direct probes plus 50 browser tabs per hunt for
# nothing. Skelbiu's PARSER stays (_parse_skelbiu): the nightly photo scrub
# still walks the site and that is a different code path with its own
# fixtures.

# ---- Kufar (Belarus) ------------------------------------------------------
def search_kufar_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.kufar.by/l?query={q}"
    return _generic_probe(
        "Kufar (BY)", url,
        lambda h: _ld_or_anchor(h, "https://www.kufar.by",
                                r'<a[^>]+href="(https://www\.kufar\.by/[^"]*?/(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Kufar search")

# ---- Bazoš (Czech .cz + Slovak .sk) ---------------------------------------
def _search_bazos(lock_name, status_cb, tld):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.bazos.{tld}/search.php?hledat={q}"
    base = f"https://www.bazos.{tld}"
    # v8.0.3, from a live CHECK-SITES run: this asked for a RELATIVE href and
    # the page has none. Bazoš splits its categories across subdomains and the
    # cross-category search links straight out to them, absolute:
    #     https://pc.bazos.cz/inzerat/183771234/nejaky-zamek.php
    #     https://sport.bazos.cz/inzerat/...
    # so /inzerat/ never appeared at the start of an href and the adapter read
    # zero rows off a page that had listings on it. Both forms now match;
    # _anchor_scan already leaves an absolute url alone and prefixes a
    # relative one, so nothing downstream changes.
    href_re = (r'<a[^>]+href="((?:https?://[a-z0-9-]+\.bazos\.%s)?'
               r'/inzerat/(\d+)/[^"]*)"[^>]*>(.*?)</a>' % tld)
    return _generic_probe(
        f"Bazoš ({tld.upper()})", url,
        lambda h: _anchor_scan(h, href_re, base),
        lock_name, status_cb, f"found via direct Bazoš.{tld} search")

def search_bazos_cz_direct(lock_name, status_cb, deep=False):
    return _search_bazos(lock_name, status_cb, "cz")

def search_bazos_sk_direct(lock_name, status_cb, deep=False):
    return _search_bazos(lock_name, status_cb, "sk")

# ---- Jófogás (Hungary) ----------------------------------------------------
def search_jofogas_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.jofogas.hu/magyarorszag?q={q}"
    return _generic_probe(
        "Jófogás (HU)", url,
        lambda h: _ld_or_anchor(h, "https://www.jofogas.hu",
                                r'<a[^>]+href="(https://www\.jofogas\.hu/[^"]*?(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Jófogás search")

# ---- Njuškalo (Croatia/Slovenia) ------------------------------------------
def search_njuskalo_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    # The site's own search form is GET /search/?keywords= — confirmed by
    # reading the form on the page. The old "/?trazi=" was the HOMEPAGE
    # with an ignored query parameter: it answered every search with the
    # same 43 promoted ads, which the token filter then rejected, so
    # Njuškalo scored "43 parsed / 0 matched" on all 185 locks of a batch
    # hunt and could never return a hit. /search/?keywords=abloy returns
    # real ASSA ABLOY listings under the same -oglas-<id> hrefs this
    # parser already reads.
    url = f"https://www.njuskalo.hr/search/?keywords={q}"
    return _generic_probe(
        "Njuškalo (HR)", url,
        lambda h: _ld_or_anchor(h, "https://www.njuskalo.hr",
                                r'<a[^>]+href="(/[^"]*?-oglas-(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Njuškalo search")

# ---- KupujemProdajem (Serbia) ---------------------------------------------
def search_kupujem_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.kupujemprodajem.com/pretraga?keywords={q}"
    return _generic_probe(
        "KupujemProdajem (RS)", url,
        lambda h: _anchor_scan(h, r'<a[^>]+href="(/[^"]*?/oglas/(\d{6,})[^"]*)"[^>]*>(.*?)</a>',
                               "https://www.kupujemprodajem.com"),
        lock_name, status_cb, "found via direct KupujemProdajem search")

# ---- Maltapark (Malta) — ad id lives in the query string, keep it ---------
def _parse_maltapark(html):
    out, seen = [], set()
    # v8.0.3, from a live CHECK-SITES run: the listing id used to travel in the
    # query string (?adid=123) and now travels in the path (/item/details/123).
    # The search page still had 73 item links on it; this read none of them.
    # Both forms match now — group(2) is the id either way — and the two
    # navigation shapes on the same page (/listings/category/N and
    # /listings/section/N) still do not, which is the point.
    for m in re.finditer(
            r'<a[^>]+href="([^"]*?(?:adid=|/item/details/)(\d+)[^"]*)"'
            r'[^>]*>(.*?)</a>', html, re.S | re.I):
        href, aid, inner = m.group(1), m.group(2), m.group(3)
        if aid in seen:
            continue
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(aid)
        # keep the FULL href incl. query (that's where adid lives); only drop
        # a trailing tracking fragment after '#'
        url = href.split("#")[0]
        if not url.startswith("http"):
            url = "https://www.maltapark.com" + (url if url.startswith("/") else "/" + url)
        out.append((title, _mp_price_near(html, m.end()), url))
        if len(out) >= 50:
            break
    return out

def search_maltapark_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.maltapark.com/searchresult.asp?keyword={q}"
    return _generic_probe("Maltapark (MT)", url, _parse_maltapark,
                          lock_name, status_cb,
                          "found via direct Maltapark search")

# ---- Sahibinden (Turkey) — Turkish is Latin, so matching works ------------
def search_sahibinden_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.sahibinden.com/kelime-ile-arama?query_text={q}"
    return _generic_probe(
        "Sahibinden (TR)", url,
        lambda h: _ld_or_anchor(h, "https://www.sahibinden.com",
                                r'<a[^>]+href="(/ilan/[^"]*?-(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Sahibinden search")

# ---- Bazaraki (Cyprus) ----------------------------------------------------
def search_bazaraki_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.bazaraki.com/search/?q={q}"
    return _generic_probe(
        "Bazaraki (CY)", url,
        lambda h: _ld_or_anchor(h, "https://www.bazaraki.com",
                                r'<a[^>]+href="(/adv/(\d+)_[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Bazaraki search")

# ---- Allegro (Poland) — biggest PL marketplace; OLX.pl is separate ---------
# Akamai-protected and JS-heavy, so this is best-effort: JSON-LD first, then a
# scan for /oferta/<slug>-<id> anchors. Degrades to [] when bot-walled.
def search_allegro_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://allegro.pl/listing?string={q}"
    return _generic_probe(
        "Allegro (PL)", url,
        lambda h: _ld_or_anchor(
            h, "https://allegro.pl",
            r'<a[^>]+href="((?:https://allegro\.pl)?/oferta/[^"]*?-(\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Allegro search")

# ---- Mercado Libre (Latin America) — defaults to the Mexico site -----------
# Region-limited to .com.mx by default (each ML country is a separate domain).
# ML emits rich JSON-LD, so that path is primary; anchor fallback matches
# absolute articulo/www.mercadolibre.com.mx item links.
def search_mercadolibre_direct(lock_name, status_cb, deep=False):
    # path segment; safe="" keeps a "/" inside the term as %2F (one segment)
    q = urllib.parse.quote(lock_name.strip(), safe="")
    url = f"https://listado.mercadolibre.com.mx/{q}"
    return _generic_probe(
        "Mercado Libre (MX)", url,
        lambda h: _ld_or_anchor(
            h, "https://www.mercadolibre.com.mx",
            r'<a[^>]+href="(https://(?:articulo|www)\.mercadolibre\.com\.mx/[^"]*?(ML[A-Z]-?\d{6,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Mercado Libre search")

# ---- Vinted (EU) — SPA/API-driven, hostile to plain HTTP; best-effort ------
# The logged-out catalog page is mostly a JS shell, so this often returns [].
# JSON-LD first, then a scan for /items/<id> anchors.
def search_vinted_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.vinted.com/catalog?search_text={q}"
    return _paged_probe(
        "Vinted", url,
        lambda h: _ld_or_anchor(
            h, "https://www.vinted.com",
            r'<a[^>]+href="((?:https://www\.vinted\.com)?/items/(\d{5,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Vinted search", deep=deep)

# ---- Trade Me (New Zealand) — the eBay of NZ -------------------------------
def search_trademe_direct(lock_name, status_cb, deep=False):
    q = urllib.parse.quote_plus(lock_name.strip())
    url = f"https://www.trademe.co.nz/a/marketplace/search?search_string={q}"
    return _generic_probe(
        "Trade Me (NZ)", url,
        lambda h: _ld_or_anchor(
            h, "https://www.trademe.co.nz",
            r'<a[^>]+href="((?:https://www\.trademe\.co\.nz)?/a/[^"]*?listing/(\d{4,})[^"]*)"[^>]*>(.*?)</a>'),
        lock_name, status_cb, "found via direct Trade Me search")

# Origin country -> the native marketplace(s) most likely to carry the lock,
# run first (ordering only; all probes still run — rare locks travel).
_ORIGIN_NATIVE = {
    "France": ["Leboncoin"],
    "Germany": ["Kleinanzeigen"], "Austria": ["Willhaben", "Kleinanzeigen"],
    "Switzerland/Germany": ["Ricardo", "Kleinanzeigen"],
    "Italy": ["Subito"],
    "Netherlands": ["Marktplaats"],
    "Belgium": ["2dehands", "Marktplaats"],
    "Sweden": ["Tradera", "Blocket"],
    "Denmark/Sweden": ["Tradera", "Blocket"],
    "Japan": ["Buyee (JP)", "Yahoo Auctions JP", "Mercari JP"],
    "Poland": ["OLX (pl)", "Allegro (PL)"],
    "Portugal": ["OLX (pt)"],
    "Russia/Ukraine": ["OLX (ua)"],
    "Finland": ["Tori.fi (FI)", "Huuto.net (FI)"],
    "Norway": ["Finn.no (NO)"],
    "Spain": ["Wallapop (ES)", "Milanuncios (ES)"],
    "UK": ["Gumtree (UK)"],
    "USA": ["ShopGoodwill (US)", "GovDeals (US)", "LiveAuctioneers"],
    "USA/UK": ["ShopGoodwill (US)", "Gumtree (UK)"],
    "Australia": ["Gumtree (AU)"],
    "Israel": ["Yad2 (IL)"],
    "Russia": ["Avito (RU)"],
    "China": ["Taobao (CN)"],
    "Iceland": ["Bland.is (IS)"],
    "Denmark": ["DBA.dk (DK)"],
    "Estonia": ["Osta.ee (EE)"],
    "Latvia": ["SS.com (LV)"],
    "Belarus": ["Kufar (BY)"],
    "Czechia": ["Bazoš (CZ)"],
    "Slovakia": ["Bazoš (SK)"],
    "Hungary": ["Jófogás (HU)"],
    "Croatia": ["Njuškalo (HR)"],
    "Slovenia": ["Njuškalo (HR)"],
    "Serbia": ["KupujemProdajem (RS)"],
    "Malta": ["Maltapark (MT)"],
    "Turkey": ["Sahibinden (TR)"],
    "Cyprus": ["Bazaraki (CY)"],
    "Romania": ["OLX (ro)"],
    "Bulgaria": ["OLX (bg)"],
}

# ---- Facebook Marketplace (opt-in, single-lock searches only) -------------
# Facebook has NO public API, but it EMBEDS public Marketplace listing data as
# JSON inside <script type="application/json"> blobs that it serves to
# logged-out requests. So we can read it with a plain GET — no login, no
# browser engine, nothing stored — and walk that JSON for listing nodes.
# Two hard rules keep this from getting an IP rate-limited by Facebook:
#   * it runs SEQUENTIALLY and THROTTLED (never in the parallel probe pool), and
#   * it runs for SINGLE-LOCK searches only (never the Hunt-Wishlist batch).
# It is best-effort: Facebook rotates its page shape from time to time, so if a
# parse yields nothing the probe just returns [] like any other site would.
# Marketplace is location-scoped, so we sweep a short list of major-city
# markets. Edit _FB_MARKETS to taste — fewer markets = faster + smaller
# footprint. (City slugs are Facebook's own; adjust if a market stops
# resolving.)
_FB_MARKETS = [
    ("USA", "nyc"), ("Germany", "berlin"), ("France", "paris"),
    ("Netherlands", "amsterdam"), ("Poland", "warsaw"),
    ("Sweden", "stockholm"), ("Denmark", "copenhagen"),
    ("Bulgaria", "sofia"), ("UK", "london"), ("Italy", "milan"),
    ("Finland", "helsinki"), ("Switzerland", "zurich"),
]

# Origin-aware market selection: instead of hitting all markets every time,
# pick the lock's likely-origin market (+ neighbours) plus a small always-on
# core. Fewer, more relevant markets = better coverage of the RIGHT places AND
# fewer requests per search (lighter on Facebook's rate limit). Keys are the
# country strings _origin_for_lock returns; values are _FB_MARKETS labels.
_FB_ORIGIN_PREF = {
    "Finland": ["Finland", "Sweden", "Denmark"],
    "Sweden": ["Sweden", "Denmark", "Finland"],
    "Norway": ["Denmark", "Sweden"],
    "Denmark": ["Denmark", "Sweden", "Germany"],
    "Germany": ["Germany", "Netherlands", "Poland"],
    "Austria": ["Germany", "Switzerland", "Italy"],
    "Switzerland": ["Switzerland", "Germany", "France", "Italy"],
    "Italy": ["Italy", "Switzerland", "France"],
    "France": ["France", "Netherlands", "Switzerland"],
    "Netherlands": ["Netherlands", "Germany", "France"],
    "Poland": ["Poland", "Germany"],
    "Spain": ["France", "Italy"],
    "Portugal": ["France", "Italy"],
    "UK": ["UK", "France", "Netherlands"],
    "USA": ["USA", "UK"],
    "Israel": ["Germany", "France", "UK"],
    "Russia": ["Poland", "Bulgaria"],
    "Ukraine": ["Poland", "Bulgaria"],
    "Czechia": ["Poland", "Germany"],
    "Slovakia": ["Poland", "Germany"],
    "Croatia": ["Italy", "Germany"],
    "Turkey": ["Bulgaria", "Germany"],
    "Australia": ["UK", "USA"],
    "Japan": ["USA", "UK"],
    "China": ["USA", "UK"],
}

_FB_CORE = ["USA", "Germany", "UK"]   # huge markets — anything can surface here

_FB_MAX_MARKETS = 6

def _fb_markets_for(lock_name):
    """Origin-aware pick of Facebook markets for a lock: its likely-origin
    market (+ neighbours) plus the always-on core, capped at _FB_MAX_MARKETS.
    Unknown origin falls back to the busiest general markets. Returns a list of
    (country_label, city_slug) from _FB_MARKETS."""
    origin = _origin_for_lock(lock_name)
    labels = []
    for part in re.split(r"[/,]", origin or ""):
        for lbl in _FB_ORIGIN_PREF.get(part.strip(), []):
            if lbl not in labels:
                labels.append(lbl)
    if not labels:   # unknown brand/origin -> busiest general markets
        labels = ["USA", "Germany", "UK", "France", "Italy", "Netherlands"]
    for lbl in _FB_CORE:
        if lbl not in labels:
            labels.append(lbl)
    labels = labels[:_FB_MAX_MARKETS]
    bylabel = {c: (c, s) for c, s in _FB_MARKETS}
    return [bylabel[l] for l in labels if l in bylabel]

_FB_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0.0.0 Safari/537.36"),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none", "Upgrade-Insecure-Requests": "1",
}

_FB_TIMEOUT = 30

# Self-imposed rate limit for the Facebook probe. Facebook's no-login ceiling
# is ~30-60 requests/hour per IP. With origin-aware market selection a sweep is
# now ~6 markets + a warm-up (~7 requests), so 3 sweeps/hour (~21 requests)
# stays comfortably under. Rolling 60-minute window, persisted so restarting
# the app can't reset it.
_FB_MAX_PER_HOUR = 3

_FB_WINDOW_MIN = 60

def _fb_session():
    """Return (session, using_curl_cffi). Facebook frequently serves a login
    wall to plain-`requests` traffic because urllib3's TLS fingerprint is
    recognizably not-a-browser — perfect headers don't fix that. curl_cffi
    impersonates a real Chrome TLS fingerprint, which is how the no-login
    scrapers actually get the public SSR JSON back. If curl_cffi isn't
    installed we fall back to requests (the probe then simply tends to return
    nothing rather than erroring)."""
    try:
        from curl_cffi import requests as _cffi
        return _cffi.Session(impersonate="chrome"), True
    except Exception:
        s = requests.Session()
        s.headers.update(_FB_HEADERS)
        return s, False

def _fb_walk_listings(node, out):
    """Recursively collect Marketplace listing nodes from Facebook's embedded
    JSON. A listing is any dict carrying a 'marketplace_listing_title' plus an
    'id'. Keying on that field (rather than a fixed path) is what lets this
    survive Facebook reshuffling the surrounding structure."""
    if isinstance(node, dict):
        if node.get("marketplace_listing_title") and node.get("id"):
            out.append(node)
        for v in node.values():
            _fb_walk_listings(v, out)
    elif isinstance(node, list):
        for v in node:
            _fb_walk_listings(v, out)

def _fb_photo(n):
    """Best-effort primary photo URL from a Facebook listing JSON node."""
    for k in ("primary_listing_photo", "primaryListingPhoto"):
        img = ((n.get(k) or {}).get("image") or {}).get("uri")
        if img:
            return img
    for k in ("listing_photos", "listingPhotos"):
        lp = n.get(k) or []
        if isinstance(lp, list) and lp:
            img = ((lp[0] or {}).get("image") or {}).get("uri")
            if img:
                return img
    return ""

def _fb_category(node):
    """The listing's own category text, if the payload carries one.

    Read GENERICALLY rather than by a field name we have guessed: walk the
    node for any key whose name contains "categor" and take the first usable
    string out of it (or out of a dict's name/text). Facebook renames fields
    on their own schedule and a hard-coded key would go quietly empty; this
    finds it whatever they call it, and finds nothing — harmlessly — if the
    payload has no such field at all.

    Why it is wanted: the photo scrub exists to surface locks NOBODY
    labelled, and a title with no lock word in it is exactly that listing.
    The seller still had to pick a category when they posted it."""
    out = []

    def walk(n, depth=0):
        if depth > 6 or len(out) > 3:
            return
        if isinstance(n, dict):
            for k, v in n.items():
                if "categor" in str(k).lower():
                    if isinstance(v, str) and v.strip():
                        out.append(v.strip())
                    elif isinstance(v, dict):
                        for kk in ("name", "text", "display_name", "title"):
                            if isinstance(v.get(kk), str) and v[kk].strip():
                                out.append(v[kk].strip())
                                break
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(n, list):
            for v in n[:20]:
                walk(v, depth + 1)

    try:
        walk(node)
    except Exception:
        return ""
    return " / ".join(dict.fromkeys(out)) if out else ""


def _fb_extract_rows(html):
    """(title, price, url, photo, CATEGORY) for each listing on the page.

    _fb_extract is this, minus the category — kept at four fields because the
    name-search path (search_facebook_marketplace) unpacks exactly four and
    must not be disturbed by a scrub feature."""
    return [(t, p, u, i, c) for (t, p, u, i, c) in _fb_extract_full(html)]


def _fb_extract(html):
    """(title, price, url, photo) — the four fields the name-search path
    unpacks. See _fb_extract_rows for the version that also carries the
    category."""
    return [r[:4] for r in _fb_extract_full(html)]


def _fb_extract_full(html):
    """Pull (title, price, url, photo, category) tuples out of the JSON blobs
    embedded in a logged-out Facebook Marketplace search page. Best-effort /
    defensive."""
    found = {}
    for m in re.finditer(
            r'<script[^>]+type="application/json"[^>]*>(.*?)</script>',
            html, re.S):
        blob = m.group(1)
        if "marketplace_listing_title" not in blob:
            continue
        try:
            data = json.loads(blob)
        except Exception:
            continue
        nodes = []
        _fb_walk_listings(data, nodes)
        for n in nodes:
            lid = str(n.get("id") or "").strip()
            if not lid or lid in found:
                continue
            title = str(n.get("marketplace_listing_title") or "").strip()
            if not title:
                continue
            price = ""
            lp = n.get("listing_price") or {}
            if isinstance(lp, dict):
                price = (lp.get("formatted_amount")
                         or lp.get("formatted_amount_zeros_stripped") or "")
                if not price and lp.get("amount"):
                    price = (f"{lp.get('amount')} "
                             f"{lp.get('currency', '')}").strip()
            found[lid] = (title, price,
                          f"https://www.facebook.com/marketplace/item/{lid}/",
                          _fb_photo(n), _fb_category(n))
    return list(found.values())

def search_facebook_marketplace(lock_name, status_cb, throttle=2.5):
    """Opt-in, single-lock-only Facebook Marketplace probe. Sweeps a short list
    of major-city markets SEQUENTIALLY with a delay between each (Facebook rate-
    limits bursts from one IP). No login or credentials — it reads the public
    JSON embedded in the logged-out search page. Best-effort; returns [] on
    trouble. Result dicts match the other marketplace probes."""
    import time
    tokens = _lock_tokens(lock_name)
    q = urllib.parse.quote_plus(lock_name.strip())
    out, seen = [], set()
    try:
        sess, tls_ok = _fb_session()
        if not tls_ok:
            status_cb("  Facebook: curl_cffi not installed — Facebook may "
                      "return no results (see note in requirements.txt)")
        # Warm-up: visit /marketplace/ once so Facebook sees a browser that
        # browsed first, and so the session picks up any cookies.
        try:
            sess.get("https://www.facebook.com/marketplace/",
                     timeout=_FB_TIMEOUT)
        except Exception:
            pass
        markets = _fb_markets_for(lock_name)
        for i, (country, city) in enumerate(markets):
            if i:
                time.sleep(throttle)   # space requests to stay under FB's limit
            url = (f"https://www.facebook.com/marketplace/{city}/search/"
                   f"?query={q}")
            try:
                status_cb(f"Probing Facebook Marketplace ({country})…")
                r = sess.get(url, timeout=_FB_TIMEOUT)
                if r.status_code != 200:
                    status_cb(f"  FB {country}: HTTP {r.status_code}")
                    continue
                items = _fb_extract(r.text)
                if not items:
                    _low = (r.text or "")[:4000].lower()
                    if "login" in _low or _looks_blocked(r.status_code,
                                                         r.text):
                        status_cb(f"  FB {country}: got a login/anti-bot "
                                  "page instead of listings")
                matched = 0
                for title, price, link, img in items:
                    if link in seen:
                        continue
                    if tokens and not _match_tokens(title, tokens):
                        continue
                    # (Lock-context filtering moved to display time — see
                    # _refresh_table.)
                    seen.add(link)
                    matched += 1
                    out.append({
                        "title": title, "price": price, "currency": "",
                        "condition": "used",
                        "site": f"Facebook Marketplace ({country})",
                        "url": link, "location": country,
                        "shipping": "unknown",
                        "notes": "found via direct Facebook Marketplace search",
                        "image": img, "preverified": True,
                    })
                status_cb(
                    f"  FB {country}: {len(items)} parsed, {matched} matched")
            except Exception as ex:
                status_cb(f"  FB {country}: {ex}")
                continue
    except Exception as ex:
        status_cb(f"  Facebook Marketplace: {ex}")
    return out

def run_extra_marketplace_probes(lock_name, status_cb, origin="", deep=False,
                                 probed=None, attempts=None):
    """Run every no-API-key marketplace probe and merge the results, de-duped
    by url. Origin-native sites go first (cosmetic). Any individual site
    failing never affects the others — each degrades to [].

    Pass a dict as `probed` to learn what each site returned: it is filled
    with {site_label: listings_found}, INCLUDING the zeros. That's the raw
    material for site-health tracking (see record_site_health) — without it
    a site that has quietly stopped parsing is indistinguishable from a site
    that simply had nothing to offer, because both contribute no rows."""
    by_name = {
        "Catawiki": search_catawiki_direct,
        "Leboncoin": search_leboncoin_direct,
        "Kleinanzeigen": search_kleinanzeigen_direct,
        "Delcampe": search_delcampe_direct,
        "Ricardo": search_ricardo_direct,
        "Marktplaats": search_marktplaats_direct,
        "Tradera": search_tradera_direct,
        "Subito": search_subito_direct,
        "Blocket": search_blocket_direct,
        "Willhaben": search_willhaben_direct,
        "Etsy": search_etsy_direct,
        "2dehands": search_2dehands_direct,
        "Buyee (JP)": search_buyee_direct,
        "Yahoo Auctions JP": search_yahoo_jp_direct,
        "Mercari JP": search_mercari_jp_direct,
        "Tori.fi (FI)": search_tori_direct,
        "Huuto.net (FI)": search_huuto_direct,
        "Gumtree (UK)": search_gumtree_uk_direct,
        "Gumtree (AU)": search_gumtree_au_direct,
        "Wallapop (ES)": search_wallapop_direct,
        "Milanuncios (ES)": search_milanuncios_direct,
        "Finn.no (NO)": search_finn_direct,
        "ShopGoodwill (US)": search_shopgoodwill_direct,
        "GovDeals (US)": search_govdeals_direct,
        "LiveAuctioneers": search_liveauctioneers_direct,
        "Yad2 (IL)": search_yad2_direct,
        "Avito (RU)": search_avito_direct,
        "Taobao (CN)": search_taobao_direct,
        "Bland.is (IS)": search_bland_direct,
        "DBA.dk (DK)": search_dba_direct,
        "Osta.ee (EE)": search_osta_direct,
        "SS.com (LV)": search_sscom_direct,
        "Kufar (BY)": search_kufar_direct,
        "Bazoš (CZ)": search_bazos_cz_direct,
        "Bazoš (SK)": search_bazos_sk_direct,
        "Jófogás (HU)": search_jofogas_direct,
        "Njuškalo (HR)": search_njuskalo_direct,
        "KupujemProdajem (RS)": search_kupujem_direct,
        "Maltapark (MT)": search_maltapark_direct,
        "Sahibinden (TR)": search_sahibinden_direct,
        "Bazaraki (CY)": search_bazaraki_direct,
        "Allegro (PL)": search_allegro_direct,
        "Mercado Libre (MX)": search_mercadolibre_direct,
        "Vinted": search_vinted_direct,
        "Trade Me (NZ)": search_trademe_direct,
    }
    # OLX needs the origin to pick its country domain; give it a canonical
    # label so origin-native ordering can reference it regardless of domain.
    olx_label = "OLX (" + _OLX_DOMAINS.get(origin, "www.olx.pl").replace(
        "www.olx.", "") + ")"

    def _run(name):
        # Latched off earlier in this batch hunt: no thread, no socket, no
        # timeout. This is where the time actually comes back.
        if _batch_block_skip(name):
            return []
        if name.startswith("OLX"):
            return search_olx_direct(lock_name, status_cb, deep=deep,
                                     origin=origin)
        fn = by_name.get(name)
        return fn(lock_name, status_cb, deep=deep) if fn else []

    native = _ORIGIN_NATIVE.get(origin, [])
    # normalize any origin-native OLX entry to this run's actual label
    native = [olx_label if n.startswith("OLX") else n for n in native]
    order = native + [n for n in by_name if n not in native]
    if olx_label not in order:
        order.append(olx_label)   # always probe OLX (defaults to .pl)
    # Every probe is an independent network fetch, so run them CONCURRENTLY
    # instead of one-after-another: wall-clock drops from the SUM of ~45
    # sites' fetch times to roughly the slowest single site. Each site is a
    # DIFFERENT domain and gets exactly ONE logical probe, so we size the pool
    # to the whole site list — one wave, not two — which nearly halves the
    # sweep time with identical results (no timeout/retry changes, so nothing
    # is dropped). Results are still merged origin-native-first, de-duped by
    # url, and any single site failing degrades to [] without affecting others.
    results_by_name = {}
    _probe_stats_reset()
    _sweep_workers = max(24, len(order))   # one wave for the full site list
    with concurrent.futures.ThreadPoolExecutor(max_workers=_sweep_workers) as pool:
        futures = {name: pool.submit(_run, name) for name in order}
        for name in order:
            try:
                results_by_name[name] = futures[name].result() or []
            except Exception:
                results_by_name[name] = []
    # Per-site outcome to the SAVED log (status_cb lines only reach the live
    # status bar) — "why did site X show nothing" becomes answerable later.
    try:
        for _line in _probe_summary_lines(order, results_by_name):
            _log_diag(_line)
    except Exception:
        pass
    if probed is not None:      # accumulate across locks within one session
        for name in order:
            probed[name] = probed.get(name, 0) + len(results_by_name[name])
            if attempts is not None:
                attempts[name] = attempts.get(name, 0) + 1
    out, seen = [], set()
    for name in order:
        for it in results_by_name[name]:
            u = it.get("url")
            if u and u not in seen:
                seen.add(u)
                out.append(it)
    return out

BAZAAR_DATA_URLS = [
    # One feed, hard-coded, and that is deliberate. Confirmed twice: captured
    # from the Lock Bazaar's own Network tab, and an LPU moderator has since
    # confirmed in writing that the LPU and Bazaar JSON URLs are static.
    #
    # There used to be three more entries and, behind them, a
    # _discover_bazaar_feed() that fetched lpulocks.com, pulled up to 20 script
    # URLs out of the HTML, downloaded each one and grepped the bundles for
    # anything matching bazaar|listing|marketplace|forsale|data\.json — with a
    # browser User-Agent, because the site refuses non-browser agents. Roughly
    # 21 requests at a community-run site, from every user's machine, at the
    # moment the feed was already having a bad day. Two of the three extra URLs
    # were dead (both raw.githubusercontent.com paths 404) and the third was an
    # unverified guess at a path robots.txt disallows. It bought nothing and
    # spent someone else's bandwidth to do it.
    #
    # If this URL ever moves, the app says so and stops. A moved feed is a
    # reason to ship a release, not to crawl the site.
    "https://data.lpulocks.com/lockbazaar/lockBazaarData.json",
]

# `fail_at` is the half nobody had: the cache only ever remembered SUCCESS, so
# a feed that was down, empty, or had changed shape was re-fetched once per
# lock — 250 requests to data.lpulocks.com on a 250-lock hunt, same URL, no
# backoff. The one thing a community-run host does not need while it is already
# unwell. Failures now stick for _BAZAAR_FAIL_TTL and the feature simply says
# it is unavailable.
_bazaar_cache = {"data": None, "at": None, "url": None, "fail_at": None}

# A hunt can run for hours; the Bazaar is not a live ticker. 10 minutes meant a
# 3-hour hunt re-downloaded the whole feed ~18 times.
_BAZAAR_OK_TTL = 3600.0
_BAZAAR_FAIL_TTL = 900.0


def _bazaar_dataset(status_cb):
    """Download (and briefly cache) the Lock Bazaar dataset. Returns list|None.

    One request to one published feed, then a cache. Nothing else: this used to
    fall back to scraping lpulocks.com's script bundles for a URL, which is the
    behaviour an LPU moderator flagged on review."""
    now = datetime.datetime.now()
    if _bazaar_cache["data"] is not None and _bazaar_cache["at"] and (
            (now - _bazaar_cache["at"]).total_seconds() < _BAZAAR_OK_TTL):
        return _bazaar_cache["data"]
    # Recently failed? Say so from memory. Asking again once per lock is how a
    # 250-lock hunt turned one unavailable feed into 250 requests.
    if _bazaar_cache["fail_at"] and (
            (now - _bazaar_cache["fail_at"]).total_seconds() < _BAZAAR_FAIL_TTL):
        return None
    ua = {"User-Agent": _BROWSER_UA, "Accept": "application/json,*/*;q=0.8"}

    for url in BAZAAR_DATA_URLS:
        data = _bazaar_fetch_one(url, ua, status_cb, now)
        if data is not None:
            return data

    _bazaar_cache["fail_at"] = now

    # Say what happened, in words, and stop. The Bazaar features degrade to
    # "unavailable" rather than the app going looking for the data itself.
    status_cb("The Lock Bazaar feed did not respond — Bazaar results are "
              "unavailable this run. If this keeps happening, check for a "
              "Lock Hunter update; the feed address may have moved.")
    log("Bazaar feed unavailable: %s did not return usable JSON"
        % ", ".join(BAZAAR_DATA_URLS))
    return None

def _bazaar_fetch_one(url, ua, status_cb, now):
    """Fetch + parse a single Bazaar feed URL. Returns the listing list on
    success (and fills the module cache), else None. Never raises."""
    try:
        status_cb(f"Checking Lock Bazaar feed: {url}")
        r = requests.get(url, headers=ua, timeout=45)
        if r.status_code != 200:
            return None
        data = r.json()
        if isinstance(data, dict):
            # Field names VERIFIED against the lock-trackers generator
            # (lpulocks-node/src/getLockbazaarListings.js):
            #   validListings = FLAT per-listing rows carrying
            #     name (= seller username), sellerId (= LPU profile id),
            #     make, model, belt, price, url, available, listingType…
            #   allEntries    = per-LOCK groups whose seller rows sit in a
            #     nested `listings` list keyed sellerName.
            # Prefer validListings — it is exactly the flat shape every
            # matcher here expects. (An older order flattened allEntries
            # WITHOUT descending into its nested seller rows, which is why
            # ★ for-sale sellers never showed up.)
            #
            # NOTE, checked against the live feed 2026-08-20: the top-level
            # keys it actually serves are sellerProfiles, sellerIdMap and
            # listings. There is no validListings today, so the SECOND branch
            # is the one that runs. A comment here used to call `listings` a
            # "non-existent key", which is the opposite of the truth. Both
            # branches stay: whichever the generator emits, wins.
            if isinstance(data.get("validListings"), list) and data["validListings"]:
                data = data["validListings"]
            elif isinstance(data.get("listings"), list) and data["listings"]:
                data = data["listings"]
            elif isinstance(data.get("allEntries"), list) and data["allEntries"]:
                data = _flatten_bazaar_entries(data["allEntries"])
            else:
                for k in ("entries", "data", "locks", "lots", "items"):
                    if isinstance(data.get(k), list):
                        data = data[k]
                        break
        if isinstance(data, list):
            # non-lock listings (tools, gift certificates) must not be
            # token-matched against lock names
            data = [e for e in data
                    if not (isinstance(e, dict) and
                            str(e.get("listingType") or "").strip()
                            in ("Tools", "Gift Certificate"))]
        if isinstance(data, list):
            # Cache an EMPTY list too. "The bazaar has no listings right now"
            # is a real answer; treating it as failure meant re-asking for
            # every lock in the hunt.
            _bazaar_cache.update(data=data, at=now, url=url, fail_at=None)
            try:
                k0 = sorted((data[0] or {}).keys())[:8]
                log(f"Bazaar feed loaded: {len(data)} listings from "
                    f"{url} (row keys: {', '.join(map(str, k0))}...)")
            except Exception:
                pass
            return data
        return None
    except Exception:
        return None

def _flatten_bazaar_entries(entries):
    """Flatten `allEntries` (per-LOCK groups) into flat per-seller rows.
    VERIFIED shape: each entry has `belt`, a `makeModels` list, and a nested
    `listings` list whose rows carry the seller as `sellerName` plus
    price/url/condition. Older/simpler shapes (seller at entry level) are
    kept as a fallback."""
    out = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        belt = e.get("belt", "")
        mms = e.get("makeModels") if isinstance(e.get("makeModels"), list) else []
        nested = e.get("listings")
        if isinstance(nested, list) and nested:
            for L in nested:
                if not isinstance(L, dict):
                    continue
                base = {"belt": L.get("belt") or belt,
                        # carry the lock id so id-based matching
                        # (bazaar_entries_for_lock_id / _bz_lock_id) still works
                        # on this fallback feed shape, not just validListings.
                        "id": L.get("id") or e.get("id", ""),
                        "lpubeltsName": (L.get("lpubeltsName")
                                         or e.get("lpubeltsName", "")),
                        "name": (L.get("sellerName") or L.get("name") or ""),
                        "sellerId": L.get("sellerId", ""),
                        "price": L.get("price", ""),
                        "url": L.get("url", ""),
                        "condition": L.get("condition", ""),
                        "country": L.get("country", ""),
                        "available": L.get("available", ""),
                        "listingType": L.get("listingType", ""),
                        "rowNum": L.get("rowNum", "")}
                if L.get("make") or L.get("model"):
                    out.append(dict(base, make=L.get("make", ""),
                                    model=L.get("model", "")))
                elif mms:
                    for mm in mms:
                        if isinstance(mm, dict):
                            out.append(dict(base, make=mm.get("make", ""),
                                            model=mm.get("model", "")))
                else:
                    out.append(dict(base, make=e.get("make", ""),
                                    model=e.get("model", "")))
            continue
        if mms:
            for mm in mms:
                if isinstance(mm, dict):
                    out.append({"make": mm.get("make", ""),
                                "model": mm.get("model", ""),
                                "belt": belt,
                                "id": e.get("id", ""),
                                "lpubeltsName": e.get("lpubeltsName", ""),
                                "url": e.get("url", ""),
                                "price": e.get("price", ""),
                                "condition": e.get("condition", ""),
                                "country": e.get("country", ""),
                                "sellerId": e.get("sellerId", ""),
                                "name": (e.get("sellerName")
                                         or e.get("name", ""))})
        else:
            out.append(e)
    return out

def search_bazaar_direct(lock_name, status_cb, belt=""):
    """Match a lock against the live LPU Lock Bazaar feed. Returns a list of
    listing dicts (in the same shape as the AI results), or None if the feed
    is unreachable.

    Production feed rows (validListings) carry the lock as sheetMake +
    sheetModel plus the canonical lpubeltsName, the seller as sellerName, the
    belt as lockBelt, and the LPU lock id inside `id` - all read through the
    _bz_* helpers.
    """
    data = _bazaar_dataset(status_cb)
    if data is None:
        return None
    # tokens from the searched lock name (drop 1-2 char noise)
    tokens = _lock_tokens(lock_name)
    belt_l = (belt or "").strip().lower()
    out = []
    for e in data:
        if not isinstance(e, dict):
            continue
        make = _bz_make(e)
        model = _bz_model(e)
        lock_text = _fold(f"{make} {model} {_bz_lockname(e)}")
        # every search token must appear in the make+model text
        if tokens and not _match_tokens(lock_text, tokens):
            continue
        # optional belt filter (e.g. "Brown", "Black 2" -> match on "black")
        if belt_l:
            entry_belt = _bz_belt(e).lower()
            base_belt = belt_l.split()[0] if belt_l else belt_l
            if base_belt and base_belt not in entry_belt:
                continue
        title = _bz_lockname(e) or f"{make} {model}".strip() or lock_name
        price = str(e.get("price") or "").strip()
        seller = _bz_seller(e)   # validListings: `name`; nested rows: `sellerName`
        ships = e.get("shipsTo")
        ships_txt = ", ".join(ships) if isinstance(ships, list) else str(ships or "")
        cond = str(e.get("condition") or "").strip().lower()
        cond = "new" if "new" in cond else "used"
        fmt = str(e.get("format") or "").strip()
        note_bits = [b for b in (
            f"seller: {seller}" if seller else "",
            f"format: {fmt}" if fmt else "",
            str(e.get("notes") or "").strip(),
        ) if b]
        out.append({
            "title": title,
            "price": price,
            "currency": "",   # price string already includes the symbol
            "condition": cond,
            "site": "LPU Lock Bazaar",
            "url": _bz_url(e),
            "location": str(e.get("country") or ""),
            "shipping": "yes" if ships_txt else "unknown",
            "notes": "  ·  ".join(note_bits),
            "seller": seller,
        })
    return out

def _bz_seller(e):
    """Seller username of a Bazaar row. The LIVE feed's validListings rows
    carry it as `sellerName` (verified from the production data file); older
    shapes used `name`."""
    return str(e.get("sellerName") or e.get("name") or "").strip()

def _bz_make(e):
    return str(e.get("make") or e.get("sheetMake") or "").strip()

def _bz_model(e):
    return str(e.get("model") or e.get("sheetModel") or "").strip()

def _bz_belt(e):
    return str(e.get("belt") or e.get("lockBelt") or "").strip()

def _bz_lockname(e):
    """The canonical LPU catalog name the listing was matched to
    (`lpubeltsName` in the production feed)."""
    return str(e.get("lpubeltsName") or "").strip()

_BZ_URL_ID_RE = re.compile(r"[?&]id=([0-9a-fA-F]{6,})\b")

def _bz_lock_id(e):
    """The LPU lock id a listing was validated against. '' when absent.

    Historically the feed put it on the row as `id` ('cba41cb7-2' ->
    'cba41cb7'). The LIVE feed's `listings` rows have no `id` field at all --
    checked against data.lpulocks.com, where a row's keys are: rowNum, name,
    sellerId, raflSeller, shipsTo, country, make, model, belt, mechanism,
    format, condition, keys, available, price, photo, notes, url,
    samelineIndex, listingType, packageContents.

    The id survives only inside the row's own share url, e.g.
    'https://share.lpubelts.com/?id=d9e3829f&name=ASSA_500_Flexcore...', so
    read that as a fallback. Without it `_bz_lock_id` returned '' for every
    live row, `bazaar_entries_for_lock_id()` returned [] for every lock, and
    the "exact LPU-id match first" path in all three callers was dead --
    silently, because each one unions a name-token match on top of it.

    It matters most where one name covers several catalog entries. FIVE
    entries begin "ASSA 500": e84582aa, 0b82681f, b89d9e11 and ef221c67 are
    all named "ASSA 500 / Ruko 500" and differ only by `version`, and
    d9e3829f is "ASSA 500 / ASSA Flexcore/Flexcore Plus". Name tokens alone
    attach every ASSA 500 listing to all five."""
    s = str(e.get("id") or "").strip()
    if s:
        return s.split("-")[0]
    m = _BZ_URL_ID_RE.search(str(e.get("url") or ""))
    return m.group(1) if m else ""

def _bz_price(e):
    return str(e.get("price") or "").strip()

def _bz_url(e):
    """A clickable link for the listing: its own share url when present, else
    the Bazaar deep-link for the lock.

    The deep-link format and its query-param rules are verified against the
    live site source (lock-trackers: src/context/FilterContext.jsx and
    src/lockbazaarContext/DataProviderLB.jsx). The Lock Bazaar view turns every
    query key into a strict field-equality filter EXCEPT a fixed exempt set it
    destructures out first: search, id, tab, name, sellerId, sort, image,
    profileUpdated, add. `id` opens the lock's detail; `name` is cosmetic.

    A `seller=` param is NOT exempt, so the site matches it against a `seller`
    field the listing rows don't have (their seller lives in `sellerName`) and
    hides EVERY listing -- "No matching listings were found". That was the bug:
    an earlier build appended `&seller=<name>` for row-uniqueness on the wrong
    assumption that the site ignores it.

    `sellerId` IS exempt (destructured out, never used to filter, redirect, or
    render -- only `viewSeller`/`sellerName` drive seller UI). So we carry the
    per-seller uniqueness token under `sellerId`: it keeps each seller's row
    distinct under the listings.url UNIQUE constraint (two sellers of one lock
    would otherwise build an identical deep-link and INSERT OR IGNORE would
    silently drop all but the first) while the link still opens the right lock.
    """
    u = str(e.get("url") or "").strip()
    if u:
        return u
    lid = _bz_lock_id(e)
    base = "https://lpulocks.com/#/lockbazaar"
    if lid:
        nm = urllib.parse.quote(_bz_lockname(e)
                                or f"{_bz_make(e)} {_bz_model(e)}".strip())
        base = f"{base}?id={lid}&name={nm}"
    # Uniqueness discriminator under the exempt `sellerId` key -- NEVER the
    # filtering `seller=`. Prefer the real sellerId (present on every live feed
    # row); fall back to the seller name only so a row without a sellerId still
    # stays distinct. Either value is inert on the site (sellerId never filters).
    disc = str(e.get("sellerId") or "").strip() or _bz_seller(e)
    if disc:
        sep = "&" if "?" in base else "?"
        base = f"{base}{sep}sellerId={urllib.parse.quote(disc)}"
    return base

def _bz_profile_url(e, display=None):
    """LPU profile link for a Bazaar row's seller, built from the feed's
    sellerId (their LPU profile id). '' when absent."""
    sid = str(e.get("sellerId") or "").strip()
    if not sid:
        return ""
    # v7.0.3: percent-encode. A display name is member-controlled text, and
    # unencoded it can carry "&id=<someone-else>" into a URL that
    # extract_profile_uid then reads back - Compare would open the wrong
    # member's collection under this seller's name.
    safe = urllib.parse.quote((display or _bz_seller(e)).replace(" ", "_"), safe="")
    return f"https://lpubelts.com/#/profile/{sid}?name={safe}&collection=Own"

def _ebay_ships_to(page_text):
    """Read an eBay LISTING page and decide whether it ships to the user's
    country. True = yes, False = explicitly no, None = can't tell (callers
    must KEEP None — never hide a listing on doubt)."""
    if not _SHIPTO["name"]:
        return None
    low = re.sub(r"\s+", " ", (page_text or "").replace("&nbsp;", " ")).lower()
    # English markers with WORD BOUNDARIES ("relationships to" must not
    # anchor the parser); localized markers are multi-word and safe as
    # substrings. The EARLIEST marker on the page wins — that's the real
    # shipping module.
    m = re.search(r"\b(?:ships|shipping)\s+to\b", low)
    pos = m.start() if m else -1
    for mk in ("versand nach", "lieferung nach", "livraison vers",
               "spedizione verso", "envío hacia", "envio hacia",
               "verzenden naar"):
        i = low.find(mk)
        if i != -1 and (pos == -1 or i < pos):
            pos = i
    if pos == -1:
        return None
    win = low[pos:pos + 3500]
    aliases = _SHIPTO["aliases"]
    for ex in ("does not ship to", "doesn't ship to", "no shipping to",
               "excludes:", "excluded:", "ausgeschlossen",
               "liefert nicht nach", "versendet nicht nach",
               "kein versand nach", "n'expédie pas", "no envía a",
               "non spedisce"):
        i = win.find(ex)
        if i != -1 and any(a in win[i:i + 600] for a in aliases):
            return False
    for wt in ("worldwide", "weltweit", "monde entier", "tutto il mondo",
               "todo el mundo", "wereldwijd", "hela världen"):
        if wt in win:
            return True
    if any(a in win for a in aliases):
        return True
    if "see details" in win or "siehe details" in win:
        return None
    # A NEGATIVE verdict is only safe when the marker is an explicit list
    # ("Ships to: <countries>"). Prose like "fast shipping to you" anchors
    # here too, and concluding False from it would wrongly hide listings.
    if ":" not in win[:30]:
        return None
    listed = win.split(":", 1)[1].strip()
    return False if len(listed) >= 3 else None

def _parse_skelbiu(html):
    """Skelbiu.lt search results (markup from Ferf's SAVED page,
    2026-08-13): the WHOLE card lives inside the ad anchor —
    <a href="/skelbimai/<slug>-<id>.html" class="… standard-list-item">
    with <div class="title">…</div>, <div class="price">240 000 &euro;</div>
    (HTML entity, not the € character) and the photo on skelbiu-img.dgn.lt.
    Collapsed + extended views repeat the same title/price inside one
    anchor; the first match of each wins."""
    out, seen = [], set()
    for m in re.finditer(
            r'<a[^>]+href="(/skelbimai/[^"]*?-(\d{6,})\.html)[^"]*"'
            r'[^>]*>(.*?)</a>', html, re.S | re.I):
        href, iid, inner = m.group(1), m.group(2), m.group(3)
        if iid in seen:
            continue
        tm = re.search(r'class="title"[^>]*>(.*?)</div>', inner, re.S)
        title = re.sub(r"\s+", " ", re.sub(
            r"<[^>]+>", " ", tm.group(1) if tm else "")).strip()
        if not title:
            continue
        pm = re.search(r'class="price"[^>]*>(.*?)</div>', inner, re.S)
        price = ""
        if pm:
            price = re.sub(r"\s+", " ", re.sub(
                r"<[^>]+>", " ",
                pm.group(1).replace("&euro;", "€"))).strip()
        im = re.search(r'<img[^>]+src="(https://[^"]+)"', inner)
        seen.add(iid)
        out.append((title, price,
                    "https://www.skelbiu.lt" + href.split("?")[0],
                    im.group(1) if im else ""))
        if len(out) >= 60:
            break
    return out

def _parse_huuto_api(text):
    """Huuto.net's PUBLIC JSON API (api.huuto.net/1.1/items?words=…&page=N;
    shape LIVE-VERIFIED 2026-08-13): items[] with title, currentPrice /
    buyNowPrice (numbers, EUR), links.alternative = the human listing URL,
    images[].links.medium/.thumbnail. Emits (title, price, url, img) tuples
    exactly like the HTML parsers, so the scrub pipeline treats the API page
    as just another site page."""
    out = []
    try:
        data = json.loads(text or "{}")
    except Exception:
        return out
    # v7.0.3: valid JSON is not necessarily an OBJECT. json.loads("null")
    # returns None and json.loads("[]") returns a list; both then blew up on
    # .get() with an AttributeError that the try above does not cover, because
    # it only wraps the parse. Every other parser here answers [] for input it
    # cannot use, and the harness asserts exactly that ("parser robustness
    # sweep ... no crashes") - this one was the sole exception.
    if not isinstance(data, dict):
        return out
    for it in (data.get("items") or []):
        try:
            title = str(it.get("title") or "").strip()
            links = it.get("links") or {}
            url = str(links.get("alternative") or "").strip()
            if not title or not url.startswith("http"):
                continue
            pv = it.get("currentPrice")
            if pv in (None, "") and it.get("buyNowPrice") is not None:
                pv = it.get("buyNowPrice")
            price = f"{pv} €" if pv not in (None, "") else ""
            img = ""
            for im in (it.get("images") or []):
                il = (im or {}).get("links") or {}
                img = str(il.get("medium") or il.get("thumbnail") or "")
                if img:
                    break
            out.append((title, price, url, img))
            if len(out) >= 60:
                break
        except Exception:
            continue
    return out
