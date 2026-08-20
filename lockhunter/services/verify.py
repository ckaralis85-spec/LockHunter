"""Is this listing still there.

A search that returns items sold three weeks ago is worse than one that
returns fewer. Each URL is fetched and judged: gone, ended, or live. The
interesting case is the one in between - a bot wall is NOT evidence a listing
is dead, so a blocked fetch keeps the row rather than dropping it."""
import concurrent.futures
from lockhunter.net.transport import _scrape_get



# Signs (in page text) that an auction/listing has ended or is otherwise gone.
_ENDED_MARKERS = (
    "this listing was ended", "this listing has ended", "bidding has ended",
    "this listing sold", "the listing sold", "item sold", "sold for",
    "listing ended", "auction has ended", "auction ended", "no longer available",
    "this item is out of stock", "out of stock", "currently out of stock",
    "ended on", "sale has ended", "this offer has ended",
    "this listing is no longer available", "we looked everywhere",
    "this item is not available", "esta subasta ha finalizado",
    "objet n'est plus disponible",
    # origin-country languages (Finnish, Swedish, Danish, German, Italian,
    # Dutch, Japanese, Russian, Spanish) — common "sold/ended/removed" phrases
    "myyty", "päättynyt",                       # Finnish: sold / ended
    "såld", "avslutad", "auktionen har avslutats",  # Swedish
    "solgt", "afsluttet",                       # Danish/Norwegian
    # German: NOT bare "verkauft" — live multi-quantity eBay.de listings show
    # a sold-counter like "126 verkauft"; only the full ended phrases are safe.
    "wurde verkauft", "bereits verkauft", "beendet", "nicht mehr verfügbar",
    "venduto", "asta terminata", "annuncio non", "scaduto",  # Italian
    "verkocht", "verlopen", "niet meer beschikbaar",  # Dutch
    "落札", "終了", "売り切れ",                    # Japanese: won/ended/sold-out
    "продано", "продан", "снято с продажи", "объявление снято",  # Russian
    # Spanish: NOT bare "vendido" — live eBay.es listings show "34 vendidos";
    # "se ha vendido" / "vendió" (accented, as in "Se vendió el 15 jul.") only
    # appear once a listing has actually ended.
    "se ha vendido", "vendió", "finalizada", "anuncio no disponible",
)

# Words that indicate a page is an error / access wall rather than a listing.
_DEAD_MARKERS = (
    "page not found", "404 not found", "403 forbidden", "access denied",
    "the page you requested", "sorry, we can", "this page isn",
    "no results found", "your access to this site has been limited",
)

# Purchase/bid affordances that appear on LIVE eBay item pages (per language).
# Checked FIRST for eBay URLs: any one of these proves the listing is live, so
# the ended/sold markers above can never falsely kill it — live multi-quantity
# listings legitimately contain sold-counter text like "126 verkauft" /
# "34 vendidos" that would otherwise read as an ended state.
_EBAY_LIVE_SIGNALS = (
    "add to cart", "buy it now", "place bid", "add to watchlist",
    "time left", "watchlisted", "add to basket", "make offer",
    # German
    "sofort-kaufen", "sofort kaufen", "gebot abgeben",
    "in den warenkorb", "auf die beobachtungsliste",
    "preis vorschlagen", "restzeit",
    # French
    "achat immédiat", "achat immediat", "enchérir",
    "ajouter au panier", "ajouter à la liste", "temps restant",
    "faire une offre",
    # Italian
    "compralo subito", "fai un'offerta", "aggiungi al carrello",
    "tempo rimasto",
    # Spanish
    "cómpralo ya", "comprar ahora", "pujar", "añadir a la cesta",
    "tiempo restante", "hacer una oferta",
    # Dutch (eBay.nl also shows a "verkocht" sold-counter on live listings)
    "nu kopen", "doe een bod", "toevoegen aan winkelwagen",
    "resterende tijd",
    # Polish
    "kup teraz",
)

def _verify_listing(it, status_cb):
    """Decide whether to KEEP a listing. Policy: innocent until proven dead.
    Only EVIDENCE of death drops a listing: HTTP 404/410, an explicit
    ended/sold state, or a genuine not-found page. Bot walls, 403s, consent
    pages and other automated-fetch blocks are NOT death — marketplaces serve
    those to programs while the listing is perfectly alive in a browser — so
    those are kept and tagged 'could not verify' instead of dropped."""
    url = str(it.get("url") or "").strip()
    if not url.startswith("http"):
        return False  # no usable URL
    is_ebay = "ebay." in url.lower()

    def _tag_unverified():
        note = str(it.get("notes") or "").strip()
        tag = "could not verify (site blocked automated check)"
        if tag not in note:
            it["notes"] = (note + "; " + tag).strip("; ").strip()

    code, _vbody = _scrape_get(url, lambda _s: None, label="verify",
                               timeout=25, attempts=1)
    if code == 0:
        status_cb(f"  (couldn't verify {url[:60]}; keeping)")
        _tag_unverified()
        return True  # network hiccup — don't punish the listing
    if code in (404, 410):
        status_cb(f"  dropped (gone, HTTP {code}): {url[:70]}")
        return False
    body = (_vbody or "").lower()
    # LIVE-SIGNAL FIRST for eBay: a purchase/bid affordance on the page proves
    # the listing is live RIGHT NOW, so it must be kept before the ended/sold
    # markers get a say — live multi-quantity listings carry sold-counters
    # ("126 verkauft", "34 vendidos") that would otherwise match as ended.
    if is_ebay and body and any(s in body for s in _EBAY_LIVE_SIGNALS):
        return True
    # Explicit ended / sold state -> genuinely dead, drop (any status code).
    if body and any(m in body for m in _ENDED_MARKERS):
        status_cb(f"  dropped (ended/sold): {url[:70]}")
        return False
    # Bot walls / access blocks: the LISTING may be fine; the FETCH was
    # refused. Keep, tagged.
    _WALL_MARKERS = (
        "pardon our interruption", "checking your browser",
        "verify you are a human", "are you a human", "unusual traffic",
        "access denied", "403 forbidden",
        "your access to this site has been limited", "captcha",
        "please enable javascript", "attention required",
    )
    if code != 200 or (body and any(m in body for m in _WALL_MARKERS)):
        status_cb(f"  kept unverified (blocked: HTTP {code}): {url[:70]}")
        _tag_unverified()
        return True
    # Genuine not-found pages disguised as 200.
    _GONE_MARKERS = ("page not found", "404 not found",
                     "the page you requested", "this page isn",
                     "no results found")
    if body and any(m in body for m in _GONE_MARKERS):
        status_cb(f"  dropped (not-found page): {url[:70]}")
        return False
    if is_ebay and body:
        # No purchase/bid affordance was found (the live-signal check above
        # would have returned already). Absence is NOT death — modern eBay
        # pages are often JS-rendered shells — so absence only tags.
        status_cb(f"  kept unverified (no live signal): {url[:70]}")
        _tag_unverified()
    return True

def verify_listings(items, status_cb, max_workers=6):
    """Verify a list of listing dicts in parallel; return only the live ones.
    LPU Lock Bazaar entries are trusted (not fetched) since they come from the
    community feed, not an external marketplace."""
    keep = []
    to_check = []
    for it in items:
        if not isinstance(it, dict):
            continue          # v7.0.2: never let a stray value abort the run
        if (str(it.get("site") or "").strip().lower() == "lpu lock bazaar"
                or it.get("preverified")):
            # Bazaar entries and direct-probe results parsed straight off a
            # marketplace's own LIVE search page are already proof-of-life;
            # re-fetching them just invites bot walls.
            keep.append(it)
        else:
            to_check.append(it)
    if not to_check:
        return keep
    status_cb(f"Verifying {len(to_check)} listing link(s)…")
    _cf = concurrent.futures
    results = {}
    with _cf.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_verify_listing, it, status_cb): i
                for i, it in enumerate(to_check)}
        for fut in _cf.as_completed(futs):
            i = futs[fut]
            try:
                results[i] = fut.result()
            except Exception:
                results[i] = True  # keep on unexpected error
    for i, it in enumerate(to_check):
        if results.get(i, True):
            keep.append(it)
    return keep
