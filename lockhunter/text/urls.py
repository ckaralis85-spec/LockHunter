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


# Schemes a listing URL is allowed to have. Everything else — file://, UNC
# paths, javascript:, ms-search:, anything a Windows ShellExecute would happily
# act on — is refused.
#
# Why this needs its own gate rather than relying on the verifier: listings
# from the LPU Lock Bazaar are EXEMPT from verify_listings (they are trusted
# not to be dead links), and the Bazaar is the one source whose URLs are
# member-submitted free text. Those rows also sort to the top of the results
# table. So the single source that skipped validation was the single source a
# stranger can write to. open_url on Windows is webbrowser.open -> os.startfile
# -> ShellExecute, and a UNC path there leaks a NetNTLM hash on one click with
# no dialog in between.
_SAFE_URL_SCHEMES = ("http://", "https://")


def is_safe_url(url):
    """True if this is a plain http(s) URL we are willing to store or open."""
    u = str(url or "").strip()
    if not u:
        return False
    low = u.lower()
    if not low.startswith(_SAFE_URL_SCHEMES):
        return False
    # "http:/\\evil" and friends: require a real authority after the scheme,
    # and refuse embedded control characters, which some launchers strip.
    rest = u.split("://", 1)[1] if "://" in u else ""
    if not rest or rest[0] in "/\\?#":
        return False
    return not any(ord(c) < 32 or ord(c) == 127 for c in u)
