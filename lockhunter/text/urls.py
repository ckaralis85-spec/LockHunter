"""One canonical URL per listing, so the same item found twice is one row.

The same listing reaches the app by several routes - the AI, a direct probe,
the eBay API, the Chrome bridge - each with its own tracking parameters,
locale prefixes and trailing slashes. Dedupe, 'never show again' and the
new-since-last-run baseline all key off the canonical form, so they only work
if every route produces the same string.
"""
import re
import urllib.parse



# Moved here from lockhunter/marketplaces/probes.py: canonicalising a URL
# is text work, and the probe module imports requests. With the import the
# other way round, lockhunter/text/ was not a leaf: importing any text module
# pulled in the 3,000-line probe layer and, with it, requests. It does not
# follow that lockhunter/database.py became loadable without requests - it
# still is not, because database.py imports pricing.py, which imports requests
# for the exchange-rate fetch. That is a separate chain and a separate job.
# tests/test_layering.py enforces the direction this fixed.
_EBAY_ITM_RE = re.compile(r"^https?://[^/]*\bebay\.[a-z.]+/itm/(?:[^/?]+/)?(\d+)",
                          re.I)

def _canon_ebay_url(url):
    """One canonical URL per eBay item id.

    The Browse API returns the marketplace host (www.ebay.de/itm/335284991123)
    while the page scrape always writes www.ebay.com — so the SAME listing was
    stored twice whenever API credentials were set, and counted twice in the
    price history that drives the deal median. `listings.url` is UNIQUE, so
    agreeing on one form is all it takes."""
    m = _EBAY_ITM_RE.match(str(url or ""))
    if m:
        return f"https://www.ebay.com/itm/{m.group(1)}"
    return str(url or "").split("?")[0]

_TRACKING_PARAMS = re.compile(
    r"^(utm_.*|gclid|fbclid|msclkid|srsltid|ref|referrer|source|src|from|"
    r"campaign|sort|order|page|pos|position|_trksid|_trkparms|hash|epid|"
    r"var|mkevt|mkcid|mkrid|campid|customid|toolid|spm|scm|pvid|impression|"
    r"tracking|trk|share|sharer|utm|si|s_kwcid)$", re.I)

def _canon_listing_url(url):
    """One stable URL per listing, so `listings.url` (UNIQUE) really does
    dedupe. Two shapes broke it: eBay's API and page scrape disagreed on the
    host, and sites whose listing id lives in the query string (Finn's
    ?finnkode=, Taobao's ?id=) came back with different tracking parameters
    on every run, so the same lock was stored — and price-histor-counted —
    again and again. Tracking junk is dropped; real parameters are kept and
    ordered, so the link still opens the right page."""
    u = str(url or "").strip()
    if not u:
        return u
    if re.search(r"\bebay\.[a-z.]+/itm/", u, re.I):
        return _canon_ebay_url(u)
    base, _, query = u.partition("?")
    if not query:
        return base
    keep = []
    for part in query.split("&"):
        if not part:
            continue
        name = part.split("=", 1)[0]
        if not _TRACKING_PARAMS.match(name):
            keep.append(part)
    return base + ("?" + "&".join(sorted(keep)) if keep else "")

def _pkey(s):
    """Identity key for a lock NAME, safe for every script.

    _fold() exists for fuzzy MATCHING of listing titles, so it flattens
    everything to ASCII — which turns '南京錠' and 'МЕДЕКО' into the empty
    string and collides 'アブロイ 341' with 'Аблой 341'. That is fine for
    title matching and useless as an identity, so names are keyed on a plain
    case-folded, whitespace-collapsed form instead."""
    return " ".join(str(s or "").casefold().split())
