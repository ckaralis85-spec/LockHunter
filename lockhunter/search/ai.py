"""The optional AI pass.

Everything else in the app works without it. What this adds is a model that
can fetch a marketplace's own search page and read it the way a person would,
which reaches listings no parser was written for.

It is optional in the strong sense: no key, a bad key, an exhausted balance
or a timeout all fall back to the free path with its results kept, rather
than failing the search."""
import requests

import json
import urllib.error
from lockhunter.text.html_extract import _clean_img_url
from lockhunter.text.normalise import _origin_for_lock



API_URL = "https://api.anthropic.com/v1/messages"

API_VERSION = "2023-06-01"

MODEL = "claude-sonnet-4-6"

SECONDHAND_SITES = (
    "the LPU Lock Bazaar (https://lpulocks.com/#/lockbazaar — community "
    "marketplace, all listings are member-sold used locks), "
    "eBay, DBA.dk, Tradera, Blocket, Lauritz, Catawiki, Facebook Marketplace, "
    "Gumtree, Leboncoin, Marktplaats, Finn.no, Kleinanzeigen, ShopGoodwill, "
    "Etsy (vintage), LiveAuctioneers, Invaluable, Delcampe, Ricardo.ch, Todocoleccion"
)

# Country -> (native-language marketplaces + language hint) for localized search.
COUNTRY_MARKETS = {
    "Finland": "Finnish sites Tori.fi, Huuto.net (search in Finnish, e.g. 'lukko')",
    "Sweden": "Swedish sites Tradera, Blocket, Marketplace (search in Swedish, 'lås')",
    "Norway": "Norwegian site Finn.no (search in Norwegian, 'lås')",
    "Denmark": "Danish sites DBA.dk, Lauritz (search in Danish, 'lås')",
    "Denmark/Sweden": "DBA.dk, Tradera, Blocket (Danish/Swedish, 'lås')",
    "Germany": "German sites eBay.de, Kleinanzeigen.de (search in German, 'Schloss', 'Zylinder', 'Schließzylinder')",
    "Austria": "eBay.at, willhaben.at, Kleinanzeigen.de (German, 'Schloss', 'Zylinder')",
    "Switzerland/Germany": "Ricardo.ch, tutti.ch, eBay.de, Kleinanzeigen.de (German/French)",
    "Italy": "Italian sites eBay.it, Subito.it (search in Italian, 'serratura', 'cilindro')",
    "France": "French sites Leboncoin, eBay.fr (search in French, 'serrure', 'cylindre', 'barillet')",
    "Netherlands": "Dutch site Marktplaats.nl (search in Dutch, 'slot', 'cilinder')",
    "Australia": "Australian Gumtree, eBay.com.au, Facebook Marketplace (English)",
    "USA": "eBay.com, US Facebook Marketplace, ShopGoodwill, Craigslist, LiveAuctioneers (English)",
    "USA/UK": "eBay.com and eBay.co.uk (English)",
    "UK": "UK sites eBay.co.uk, Gumtree (English)",
    "Japan": "Japanese sites Yahoo! Auctions Japan (auctions.yahoo.co.jp), Mercari (search in Japanese, '錠' / 'ロック' / brand in katakana)",
    "China": "AliExpress, Taobao (Chinese)",
    "Russia": "Avito.ru, Meshok.net (search in Russian, 'замок', 'цилиндр')",
    "Russia/Ukraine": "Avito.ru, OLX.ua (Russian/Ukrainian, 'замок')",
    "Israel": "Yad2 (yad2.co.il), eBay (search in Hebrew, 'מנעול')",
    "Spain": "Spanish sites Wallapop, Milanuncios, eBay.es (search in Spanish, 'cerradura', 'cilindro', 'bombín')",
    "Poland": "Polish sites OLX.pl, Allegro (search in Polish, 'wkładka', 'zamek', 'bębenkowa')",
    "Portugal": "Portuguese sites OLX.pt, CustoJusto (search in Portuguese, 'canhão', 'fechadura')",
}

# ------------------------------------------------- direct marketplace search
# General web search barely indexes live marketplace listings (short-lived
# auctions rarely make it into the index before they end). So rather than only
# *searching about* the marketplaces, we hit their own on-site search URLs:
#  - these templates are handed to the AI to FETCH directly (web_fetch tool)
#  - and the app itself probes eBay's regional search pages deterministically.
MARKET_SEARCH_URLS = {
    "Finland": ["https://www.tori.fi/koko_suomi?q={q}",
                "https://www.huuto.net/haku?words={q}"],
    "Sweden": ["https://www.tradera.com/search?q={q}",
               "https://www.blocket.se/annonser/hela_sverige?q={q}"],
    "Norway": ["https://www.finn.no/bap/forsale/search.html?q={q}"],
    "Denmark": ["https://www.dba.dk/soeg/?soeg={q}"],
    "Denmark/Sweden": ["https://www.dba.dk/soeg/?soeg={q}",
                       "https://www.tradera.com/search?q={q}"],
    "Germany": ["https://www.kleinanzeigen.de/s-suchanfrage.html?keywords={q}",
                "https://www.ebay.de/sch/i.html?_nkw={q}"],
    "Austria": ["https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword={q}",
                "https://www.ebay.de/sch/i.html?_nkw={q}"],
    "Switzerland/Germany": ["https://www.ricardo.ch/de/s/{q}",
                            "https://www.ebay.de/sch/i.html?_nkw={q}"],
    "Italy": ["https://www.subito.it/annunci-italia/vendita/usato/?q={q}",
              "https://www.ebay.it/sch/i.html?_nkw={q}"],
    "France": ["https://www.leboncoin.fr/recherche?text={q}",
               "https://www.ebay.fr/sch/i.html?_nkw={q}"],
    "Netherlands": ["https://www.marktplaats.nl/q/{q}/"],
    "UK": ["https://www.ebay.co.uk/sch/i.html?_nkw={q}",
           "https://www.gumtree.com/search?search_category=all&q={q}"],
    "USA": ["https://www.ebay.com/sch/i.html?_nkw={q}",
            "https://shopgoodwill.com/categories/listing?st={q}"],
    "USA/UK": ["https://www.ebay.com/sch/i.html?_nkw={q}",
               "https://www.ebay.co.uk/sch/i.html?_nkw={q}"],
    "Australia": ["https://www.ebay.com.au/sch/i.html?_nkw={q}"],
    "Japan": ["https://auctions.yahoo.co.jp/search/search?p={q}",
              "https://jp.mercari.com/search?keyword={q}"],
    "Spain": ["https://es.wallapop.com/app/search?keywords={q}",
              "https://www.ebay.es/sch/i.html?_nkw={q}"],
    "Russia": ["https://www.avito.ru/all?q={q}"],
    "Israel": ["https://www.ebay.com/sch/i.html?_nkw={q}"],
}

GLOBAL_MARKET_URLS = [
    "https://www.ebay.com/sch/i.html?_nkw={q}",
    "https://www.ebay.co.uk/sch/i.html?_nkw={q}",
    "https://www.catawiki.com/en/s?q={q}",
    "https://www.delcampe.net/en_US/collectibles/search?term={q}",
    "https://shopgoodwill.com/categories/listing?st={q}",
]

def _market_urls(lock_name, origin, deep=False):
    """Ready-to-fetch marketplace search URLs for this lock: the origin
    country's venues first, then the global secondhand tier. Never filtered
    to auction-format only — fixed-price (Buy It Now) secondhand listings are
    a huge share of rare-lock sales and must always be visible."""
    q = urllib.parse.quote_plus(lock_name.strip())
    urls = []
    for t in MARKET_SEARCH_URLS.get(origin, []):
        u = t.format(q=q)
        if u not in urls:
            urls.append(u)
    for t in GLOBAL_MARKET_URLS:
        u = t.format(q=q)
        if u not in urls:
            urls.append(u)
    return urls[:12 if deep else 7]

def _offer_image(node):
    """Image URL from a JSON-LD product/offer node (string, list, or an
    ImageObject dict)."""
    img = node.get("image") or node.get("thumbnailUrl") or ""
    if isinstance(img, list) and img:
        img = img[0]
    if isinstance(img, dict):
        img = img.get("url") or img.get("contentUrl") or ""
    return _clean_img_url(img) if isinstance(img, str) else ""

# Whether the lock-context filter is active. On by default; the UI can toggle
# it (a checkbox) so the user can loosen filtering if a terse-titled real
# listing gets dropped.
_LOCK_CONTEXT_FILTER = True

def build_prompt(lock_name, condition, exclude_pickup, include_bazaar=False,
                 deep=False, auction=False, sales=None):
    # 'sales' picks the VENUE type:
    #   "Auction"  -> auction & member-to-member secondhand marketplaces only
    #   "Website"  -> retail website sales only (shops, dealers, manufacturers)
    #   "Both"     -> search both venue types in the same pass
    # 'condition' is the ITEM condition: New / Used / Both — independent of
    # venue, so e.g. New + Auction finds new-old-stock on eBay. The legacy
    # boolean 'auction' maps to sales="Auction" for backward compatibility.
    if sales is None:
        sales = "Auction" if auction else "Both"
    if sales not in ("Auction", "Website", "Both"):
        sales = "Both"

    venue_rules = {
        "Auction": (
            "Search ONLY auction and secondhand marketplaces such as: "
            + SECONDHAND_SITES + ". Include BOTH auction-format listings AND "
            "fixed-price (Buy It Now) secondhand listings from private "
            "sellers. Do NOT return retail shops, manufacturer stores, or "
            "price-comparison sites."),
        "Website": (
            "Search ONLY retailers selling through their own website "
            "(manufacturer stores, locksmith shops, hardware retailers, "
            "specialist lock dealers). Exclude auction sites and "
            "member-to-member secondhand marketplaces."),
        "Both": (
            "Search BOTH venue types in this one pass: (a) auction and "
            "secondhand marketplaces such as: " + SECONDHAND_SITES + ", AND "
            "(b) retail websites (manufacturer stores, locksmith shops, "
            "hardware retailers). Cover both — do not skip either kind."),
    }
    cond_rules = {
        "New": ("Only include items in NEW condition — including "
                "new-old-stock (NOS) and new-in-box listings on secondhand "
                "sites. Mark each result's condition as 'new'."),
        "Used": ("Only include USED / vintage / pre-owned items. Mark each "
                 "result's condition as 'used'."),
        "Both": ("Include both new and used items and label each result's "
                 "condition accurately."),
    }
    cond_text = (venue_rules[sales] + "\n"
                 + cond_rules.get(condition, cond_rules["Both"]))
    pickup_rule = (
        "For each listing, determine whether it can be SHIPPED or is "
        "pickup/meetup only. Set the 'shipping' field to 'yes', 'no', or "
        "'unknown'."
    )
    if exclude_pickup:
        pickup_rule += " Prefer listings that ship; still report shipping status honestly."
    bazaar_rule = ""
    if include_bazaar:
        bazaar_rule = (
            "\nADDITIONALLY: check the LPU Lock Bazaar, the Lockpickers United "
            "community marketplace at https://lpulocks.com/#/lockbazaar (searchable "
            "listing browser for the #lock-bazaar Discord channel). Search for this "
            "lock there (e.g. web search: site or query 'lpulocks lock bazaar "
            f"{lock_name}'). Bazaar listings are member-sold used locks; report any "
            "matches with site='LPU Lock Bazaar' and condition='used'."
        )

    # Accuracy rules applied to every search.
    accuracy_rules = (
        "ACCURACY REQUIREMENTS (critical):\n"
        f"1. EXACT MODEL MATCH. The listing must be for the SAME lock: "
        f"\"{lock_name}\". Match brand AND model/variant precisely. Do NOT "
        "return a different model, a similar-looking lock, a different size, "
        "a key blank, parts, a keyed-alike variant, or an accessory. If the "
        "title's model number/name differs, discard it.\n"
        "2. LIVE LISTINGS ONLY — NO ENDED AUCTIONS. Only include listings that "
        "are currently available to buy or bid on RIGHT NOW. This is critical "
        "for eBay and other auction sites: EXCLUDE any listing that has ENDED, "
        "SOLD, or EXPIRED. Signs a listing is over and must be excluded: it "
        "shows 'Sold', 'Ended', 'This listing was ended', 'bidding has ended', "
        "a past end date, a URL like ebay.com/itm that returns a sold/ended "
        "state, or a completed/sold search result. If you cannot confirm the "
        "listing is still active, DO NOT include it. Also exclude "
        "search-result/category pages, forum threads, blog posts, and review "
        "pages — each url must be a single, currently-active listing page.\n"
        "3. REAL, VERIFIED DATA. Only report a listing you actually saw in "
        "search results with a real URL. Never invent, guess, or extrapolate "
        "a URL, price, or seller. If you are not confident the URL is a real "
        "live listing for this exact lock, leave it out.\n"
        "4. PRICE + CURRENCY as shown on the listing (e.g. price '129.99', "
        "currency 'USD'/'EUR'/'GBP'). For an active auction use the current "
        "bid and note it (e.g. notes 'auction, current bid'). If a price isn't "
        "visible, use '' and explain in notes.\n"
        "5. Set 'condition' to 'new' or 'used' based on the listing itself, "
        "not on the site type.\n"
        "6. De-duplicate: one entry per unique listing URL."
    )

    if deep:
        depth_rules = (
            "SEARCH DEPTH: EXTENDED / THOROUGH. Do many searches (aim for "
            "12-20) and be exhaustive. Try: the exact model; common brand+model "
            "spelling variants and abbreviations; the manufacturer's own part "
            "number; and localized terms for the relevant markets in their own "
            "language. Check multiple marketplaces rather than stopping at the "
            "first hit. Prioritize precision over volume — a wrong-model match "
            "is worse than fewer results."
        )
    else:
        depth_rules = (
            "SEARCH DEPTH: STANDARD. Do a focused set of searches (about "
            "5-9) across the most likely marketplaces for this lock, leading "
            "with its country of origin. Favor precise matches over quantity."
        )

    # Origin-first strategy: a lock is most likely to appear secondhand in its
    # country of origin, listed in that country's language. Steer the search
    # there first before falling back to global/English marketplaces.
    origin = _origin_for_lock(lock_name)
    if origin:
        market = COUNTRY_MARKETS.get(origin, "")
        origin_rule = (
            "ORIGIN-FIRST SEARCH STRATEGY (very important):\n"
            f"- This lock's brand originates from / is primarily sold in: {origin}.\n"
            f"- Secondhand examples are most likely to appear there, listed in "
            f"the local language. Search THAT country's marketplaces FIRST and "
            f"HARDEST, using native-language search terms.\n"
        )
        if market:
            origin_rule += f"- Prioritize: {market}.\n"
        origin_rule += (
            "- Translate the generic word 'lock'/'cylinder'/'padlock' into the "
            "local language and combine it with the brand+model (the brand name "
            "usually stays in Latin letters). Run separate queries in the local "
            "language AND in English.\n"
            "- THEN broaden to international sites (eBay.com/.co.uk, Catawiki, "
            "Delcampe, Facebook Marketplace) and the LPU Lock Bazaar.\n"
            "- A US-based collector is the buyer, so for each result note in "
            "'shipping' whether the seller ships internationally when you can "
            "tell, and put the seller's country in 'location'.\n"
        )
    else:
        origin_rule = (
            "SEARCH STRATEGY: Determine the lock brand's country of origin, then "
            "search that country's marketplaces in its own language first "
            "(translate 'lock'/'padlock'/'cylinder' into the local language and "
            "pair it with the brand+model), before broadening to international "
            "and English-language sites and the LPU Lock Bazaar.\n"
        )

    wants_secondhand = sales in ("Auction", "Both")

    # Direct marketplace fetching — the decisive step for rare locks. Their
    # listings live on secondhand/auction venues and are short-lived, so
    # search engines rarely index them in time; a plain web search misses
    # them. Hand the model ready-made on-site search URLs to OPEN directly.
    market_block = ""
    if wants_secondhand:
        origin_urls = _market_urls(lock_name, origin, deep=deep)
        market_block = (
            "FETCH THE MARKETPLACES DIRECTLY (critical for rare locks):\n"
            "Rare collectible locks are usually sold ONLY on secondhand/"
            "auction marketplaces, and those listings are short-lived and "
            "poorly indexed — plain web search misses them. Do NOT rely on "
            "web_search alone:\n"
            "- Use the web_fetch tool to OPEN each of these marketplace "
            "search URLs and read the live results on the page itself:\n"
            + "".join(f"    {u}\n" for u in origin_urls) +
            "- From those results pages, open the matching ITEM pages "
            "(web_fetch again) and cite the item page URL, never the search "
            "URL.\n"
            "- If a search URL errors or redirects, adapt the path or use "
            "the site's own search from its homepage.\n"
            "- THEN supplement with general web_search queries for venues "
            "not listed above.\n")

    # Explicit per-site secondhand query technique. Naming sites in a list isn't
    # enough — instruct concrete `site:` searches against the highest-yield
    # secondhand marketplaces, plus query-construction tactics that surface used
    # locks (this is what made the earlier sourcing sheet effective).
    secondhand_technique = ""
    if wants_secondhand:
        secondhand_technique = (
            "SECONDHAND QUERY TECHNIQUE (do this, don't just name sites):\n"
            "- Run EXPLICIT per-site searches with the site: operator against the "
            "top secondhand marketplaces, one query per site, e.g.:\n"
            f"    site:ebay.com \"{lock_name}\"\n"
            f"    site:ebay.co.uk \"{lock_name}\"\n"
            f"    site:catawiki.com {lock_name}\n"
            f"    site:delcampe.net {lock_name}\n"
            f"    site:etsy.com {lock_name} vintage\n"
            f"    site:shopgoodwill.com {lock_name}\n"
            f"    site:facebook.com/marketplace {lock_name}\n"
            "  and the origin-country sites named above (e.g. site:tori.fi, "
            "site:subito.it, site:kleinanzeigen.de, site:tradera.com, "
            "site:leboncoin.fr, site:marktplaats.nl, site:avito.ru, "
            "site:auctions.yahoo.co.jp) using the local-language term.\n"
            "- Also try queries WITHOUT site: but WITH secondhand cue words: "
            "'for sale', 'used', 'vintage', 'NOS', 'lot', 'collection', "
            "'estate', plus the local-language equivalents.\n"
            "- Vary the model text: full name, brand+number only, with and "
            "without spaces/hyphens, and any common abbreviation or part number.\n"
            "- Prefer individual listing pages over search/category pages. When a "
            "marketplace search page shows a matching item, open it and cite the "
            "item's own URL, not the search URL.\n"
        )

    return f"""You are a meticulous sourcing agent for a serious lock collector.
Find CURRENT, live, for-sale listings for this EXACT lock: "{lock_name}".

{origin_rule}
{market_block}
{secondhand_technique}
{cond_text}
{pickup_rule}{bazaar_rule}

{depth_rules}

{accuracy_rules}

Use the web_search tool (multiple queries as needed). Read the actual listing
pages you cite; do not rely on snippets alone when deciding if the model
matches and the listing is live.

Respond with ONLY a JSON array, no markdown fences, no commentary. Each
element must be exactly:
{{"title": str, "price": str, "currency": str,
"condition": "new"|"used", "site": str, "url": str, "location": str,
"shipping": "yes"|"no"|"unknown", "notes": str}}
Order the array best-match-first. Only include listings you actually found at
real, live URLs for this exact lock. If nothing qualifies, return []."""

def _looks_like_claude_key(key):
    """Anthropic API keys start with 'sk-ant-'. Used only to CONFIRM an odd
    paste (v7.0.2, B22) — never to refuse one."""
    return str(key or "").strip().startswith("sk-ant-")

def call_claude(api_key, prompt, status_cb, deep=False):
    headers = {
        "x-api-key": api_key,
        "anthropic-version": API_VERSION,
        "content-type": "application/json",
        # enables the web_fetch tool: the model can OPEN marketplace search
        # pages directly instead of relying on search-engine indexing.
        "anthropic-beta": "web-fetch-2025-09-10",
    }
    body = {
        "model": MODEL,
        # Extended search gets more room to reason and more web searches.
        "max_tokens": 8000 if deep else 4000,
        "tools": [{"type": "web_search_20250305", "name": "web_search",
                   "max_uses": 20 if deep else 8},
                  {"type": "web_fetch_20250910", "name": "web_fetch",
                   "max_uses": 20 if deep else 10}],
        "messages": [{"role": "user", "content": prompt}],
    }
    status_cb("Calling Claude API (extended web search)..." if deep
              else "Calling Claude API (live web search)...")
    r = requests.post(API_URL, headers=headers, json=body,
                      timeout=600 if deep else 300)
    if r.status_code == 400 and "web_fetch" in (r.text or ""):
        # API key/tier without the fetch tool — retry search-only so the
        # search still completes rather than failing outright.
        status_cb("web_fetch unavailable on this API key — using search only.")
        headers.pop("anthropic-beta", None)
        body["tools"] = [t for t in body["tools"]
                         if t.get("name") != "web_fetch"]
        r = requests.post(API_URL, headers=headers, json=body,
                          timeout=600 if deep else 300)
    if r.status_code != 200:
        raise RuntimeError(f"API error {r.status_code}: {r.text[:300]}")
    data = r.json()
    text = "\n".join(
        blk.get("text", "") for blk in data.get("content", [])
        if blk.get("type") == "text"
    )
    return _parse_listings_json(text)

def _parse_listings_json(text):
    """Extract the JSON array of listings from the model's text response,
    tolerant of markdown fences and surrounding prose."""
    cleaned = text.replace("```json", "").replace("```", "")
    # Single string-aware pass collecting only TOP-LEVEL [...] spans. A '[' or
    # ']' inside a JSON string value (e.g. "notes":"n/a []") is skipped because
    # we're `in_str` there, so it can neither open a span nor be chosen as a
    # start — the previous version scanned from the LAST '[' regardless of
    # whether it sat inside a string, which made `"notes":"no image []"` return
    # an empty list and drop every real listing.
    spans = []          # (start, end) of each balanced top-level array
    depth = 0
    start = None
    in_str = False
    esc = False
    for i, c in enumerate(cleaned):
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "[":
            if depth == 0:
                start = i
            depth += 1
        elif c == "]":
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    spans.append((start, i + 1))
                    start = None
    # v7.0.2 (A7): only an array OF OBJECTS counts. The last top-level
    # array used to win no matter what it held, so a trailing "Sources:
    # [1] ebay.com [2] …" parsed to [2] and a reply like ["no listings"] to
    # a list of strings — verify_listings then called .get() on an int/str
    # and the WHOLE search failed, marketplace results included. Now the
    # last array whose elements are objects wins and non-object elements
    # inside it are dropped.
    for s, e in reversed(spans):        # prefer the LAST top-level array
        try:
            out = json.loads(cleaned[s:e])
        except json.JSONDecodeError:
            continue
        if not isinstance(out, list):
            continue
        objs = [x for x in out if isinstance(x, dict)]
        if objs or not out:
            return objs
    return []
