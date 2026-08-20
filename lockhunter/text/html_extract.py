"""Pulling listings out of a marketplace's HTML.

Every no-key marketplace probe ends up here. A site is read three ways, in
falling order of trust:

  1. JSON-LD product blocks, when the site publishes them - a name, a URL and
     an offer price, structured and unambiguous.
  2. embedded JSON blobs in script tags, for the sites that render client
     side and leave their state on the page.
  3. an anchor scan against a URL shape that only that site's listings match,
     with the title and price read out of the markup AROUND the link.

Note what the third one cannot tell you: whether the page it read was a
search result at all. A homepage, a browse page and a bot-wall interstitial
all carry anchors of the same shape, so a probe pointed at the wrong URL
reports a full page of items that can never match the query rather than an
error. That is a property of scraping by URL shape, not a bug here - the
probe layer is where it has to be caught.
"""
import json
import re
import urllib.parse


# Currencies of every marketplace Lock Hunter probes. PRE = tokens that come
# BEFORE the amount ("CHF 45", "US $12", "₪120"); SUF = tokens that come AFTER
# ("249 kr", "12 000 Ft", "3400円"). Codes cover eBay/JSON-LD style prices
# ("SEK 249"); symbols cover on-page prices.
_MP_CUR_PRE = (r"US\s*\$|AU\s*\$|CA\s*\$|C\s*\$|NZ\s*\$|HK\s*\$|R\$|"
               r"€|£|\$|¥|₪|₽|₺|₴|Kč|zł|Ft|лв|руб|грн|"
               r"EUR|GBP|USD|CHF|SEK|NOK|DKK|ISK|PLN|CZK|HUF|RON|RSD|BGN|"
               r"TRY|ILS|RUB|UAH|JPY|CNY|CAD|AUD|NZD|BRL|BYN")

_MP_CUR_SUF = (r"€|£|\$|¥|₪|₽|₺|₴|kr\.?|Kč|zł|Ft|лв|дин|din|lei|руб|Br|円|元|"
               r"EUR|GBP|USD|CHF|SEK|NOK|DKK|ISK|PLN|CZK|HUF|RON|RSD|BGN|"
               r"TRY|TL|ILS|RUB|UAH|JPY|CNY")

# amount: 12 / 12.34 / 1,234.56 / 1 234,56 (space or nbsp thousands) plus the
# Swiss "45.–" ending
_MP_AMT = r"\d(?:[\d., ]{0,12}\d)?(?:[.,]\s?[–—-])?"

def _mp_price_near(text, idx, window=240):
    """Find a price-looking token near a position in text. Knows the currency
    of every site the app probes — €/£/$ plus kr (SEK/NOK/DKK/ISK), Kč, zł,
    Ft, CHF, ₪, ₽, ₺/TL, лв, din, lei, ¥/円 … — in both prefix ("CHF 45.–")
    and suffix ("12 000 Ft", "249 kr") positions, plus the Swedish "249:-"
    shorthand. Space/nbsp thousands are handled."""
    return _mp_price_scan(text[idx:idx + window])

def _mp_price_scan(seg, last=False, with_gap=False):
    """The price-token regexes, run over one already-sliced segment. `last`
    picks the final match instead of the first — used when scanning BACKWARDS
    from a title anchor, where the nearest price is the one just before it.
    With `with_gap`, returns (price, characters between the price and the end
    of the segment (last=True) or its start (last=False))."""
    seg = (str(seg or "").replace("&nbsp;", " ").replace("&#160;", " ")
              .replace("\u00a0", " ").replace("\u202f", " ")
              .replace("\xa0", " "))
    pats = (r"(?<![A-Za-z])((?:" + _MP_CUR_PRE + r")\s?" + _MP_AMT + r")",
            r"(" + _MP_AMT + r"\s?(?:" + _MP_CUR_SUF + r"))(?![A-Za-z])",
            r"(\d[\d ]{0,9}\d\s?:[-–—]|\d\s?:[-–—])")
    for pat in pats:
        found = list(re.finditer(pat, seg))
        if found:
            m = found[-1] if last else found[0]
            txt = re.sub(r"\s+", " ", m.group(1)).strip()
            if with_gap:
                return txt, (len(seg) - m.end() if last else m.start())
            return txt
    return ("", 10 ** 9) if with_gap else ""

def _find_listing_link_pos(html, url):
    """Position of a listing's REAL anchor in the page markup. The same path
    usually also appears inside a head-of-page JSON-LD blob, so a naive find()
    would land there and read a neighbouring card's price — anchor-context
    (href=) is required, with a last-resort of the LAST occurrence (markup
    follows the head)."""
    path = url.split("://")[-1].split("?")[0]
    path = path[path.find("/"):] if "/" in path else "/" + path
    for probe in (f'href="{path}', f"href='{path}"):
        i = html.find(probe)
        if i != -1:
            return i
    keys = []
    tail = path.rstrip("/").split("/")[-1]
    if len(tail) >= 4:          # 1-3 char tails match all over the page
        keys.append(tail)
    m = re.search(r"\d{6,}", path)
    if m and m.group(0) not in keys:
        keys.append(m.group(0))
    for k in keys:
        for mm in re.finditer(re.escape(k), html):
            if "href=" in html[max(0, mm.start() - 160):mm.start()]:
                return mm.start()
    for k in keys:
        i = html.rfind(k)
        if i != -1:
            return i
    return -1

def _enrich_prices_from_html(items, html):
    """For (title, price, url[, ...]) tuples whose price is EMPTY — typical
    when a site's JSON-LD ItemList names products but carries no offers
    (Tradera does this) — find each listing's own link in the page markup and
    read the price token next to it. Entries that already have a price are
    untouched."""
    fixed = []
    for t in items:
        title, price, url = t[0], t[1], t[2]
        if not price and url:
            i = _find_listing_link_pos(html, url)
            if i != -1:
                price = _mp_price_near(html, i, 700)
        fixed.append((title, price) + tuple(t[2:]))
    return fixed

def _jsonld_products(html):
    """Yield product-ish dicts from any <script type=ld+json> blocks."""
    out = []
    for m in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html, re.S | re.I):
        raw = m.group(1).strip()
        try:
            data = json.loads(raw)
        except Exception:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                t = node.get("@type", "")
                t = " ".join(t) if isinstance(t, list) else str(t)
                if "Product" in t or "Offer" in t or "Vehicle" in t:
                    out.append(node)
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
    return out

_IMG_JUNK = ("sprite", "icon", "logo", "placeholder", "blank", "spacer",
             "1x1", "pixel", "/svg", ".svg", "loading", "no-image",
             "noimage", "default", "avatar")

def _clean_img_url(u):
    u = (u or "").strip().replace("&amp;", "&")
    if u.startswith("//"):
        u = "https:" + u
    return u

# Matches an HTML attribute value that may be double-quoted, single-quoted, or
# UNQUOTED — eBay now ships minified search markup where href/src/etc. have no
# quotes (href=https://... , src=https://...). Group 1/2/3 = the three forms.
_ATTR_VAL = r'''(?:"([^"]+)"|'([^']+)'|([^\s"'>]+))'''

def _attr_val(m):
    return _clean_img_url(m.group(1) or m.group(2) or m.group(3) or "")

def _first_image_url(window):
    """Pick the best real photo URL from a chunk of card HTML. Tolerant of
    eBay's minified markup where attribute values are UNQUOTED. Prefers
    lazy-load attributes (data-src / srcset — their value is the real URL, the
    plain src is often a 1x1 or base64 placeholder), then plain src, then JSON
    image fields; filters out sprites, icons, logos and placeholders."""
    cands = []
    # lazy-load / data-* image attributes first (most reliable real URL)
    for attr in ("data-src", "data-imgsrc", "data-original", "data-lazy",
                 "data-image", "data-thumb", "data-defersrc", "data-img"):
        for m in re.finditer(attr + r'\s*=\s*' + _ATTR_VAL, window, re.I):
            cands.append(_attr_val(m))
    # srcset: take the first URL of the candidate list
    for m in re.finditer(r'\bsrcset\s*=\s*' + _ATTR_VAL, window, re.I):
        v = (m.group(1) or m.group(2) or m.group(3) or "")
        cands.append(_clean_img_url(v.split(",")[0].strip().split(" ")[0]))
    # plain src, but NOT the 'src' inside data-src / xlink:src etc.
    for m in re.finditer(r'(?<![-\w:])src\s*=\s*' + _ATTR_VAL, window, re.I):
        cands.append(_attr_val(m))
    # JSON-ish image fields
    for m in re.finditer(
            r'"(?:image|imageUrl|thumbnailUrl|img|thumbnail)"\s*:\s*"([^"]+)"',
            window, re.I):
        cands.append(_clean_img_url(m.group(1)))
    for u in cands:
        ul = u.lower()
        if not ul.startswith("http") or u.startswith("data:"):
            continue
        if any(b in ul for b in _IMG_JUNK):
            continue
        if re.search(r"\.(?:jpe?g|png|webp|avif)(?:[?#]|$)", ul) or \
                any(w in ul for w in ("/img", "image", "media", "photo",
                                      "thumb", "/i/", "ebayimg", "static")):
            return u
    return ""

def _img_near_link(html, link):
    """Best-effort thumbnail for a listing whose parser didn't supply one: find
    the listing's href in the page and take the nearest photo in that card.
    Marketplaces render the image right next to the link, so a tight window
    around the href position catches the card's own photo without modifying
    each of the ~46 site parsers."""
    try:
        path = re.sub(r"^https?://[^/]+", "", link or "").split("?")[0]
        idx = -1
        if len(path) >= 5:
            idx = html.find(path)
        if idx < 0:
            seg = path.rstrip("/").split("/")[-1]
            if len(seg) >= 5:
                idx = html.find(seg)
        if idx < 0:
            return ""
        return _first_image_url(html[max(0, idx - 700): idx + 1400])
    except Exception:
        return ""

def _offer_price(node):
    off = node.get("offers")
    if isinstance(off, list) and off:
        off = off[0]
    if isinstance(off, dict):
        p = off.get("price") or off.get("lowPrice") or ""
        cur = off.get("priceCurrency") or ""
        if p:
            return f"{p} {cur}".strip()
    return ""

def _strip_css_junk(title):
    """Remove leaked stylesheet fragments from a scraped title. Some sites
    (Jófogás notably) inline emotion-style CSS next to the listing text, so
    the captured anchor text arrives as '.css-1dr3k5d{display:-webkit-box;…}
    Real title'. Strips every `.css-xxx{...}` blob plus any stray leading
    `{...}` block, then collapses whitespace."""
    t = str(title or "")
    if ".css-" in t:
        t = re.sub(r"\.css-[A-Za-z0-9_-]+\s*\{[^}]*\}?", " ", t)
        t = re.sub(r"\{[^}]*(?:\}|$)", " ", t)
        # brace-less remnants (a capture truncated before its "{") and any
        # stray braces from nested @media blocks
        t = re.sub(r"\.css-[A-Za-z0-9_-]+", " ", t)
        t = re.sub(r"[{}]", " ", t)
        t = re.sub(r"\s+", " ", t)
    return t.strip()

def _unescape_entities(t):
    """HTML entities -> the characters they stand for (v7.0.2, C13).

    The anchor-text parsers strip tags but not entities, so "Lås &amp;
    nycklar" reached the results table, the export and the scrub gallery
    with the entity still in it — and the gallery/phone re-escape for HTML,
    so the user saw "&amp;" literally. Matching benefits too ("&#039;" and
    "&quot;" become real punctuation). Every HTML sink escapes on the way
    out, so decoding here cannot inject markup."""
    t = str(t or "")
    if "&" not in t:
        return t
    import html as _htmlmod
    return _htmlmod.unescape(t)

def _sanitize_title(title):
    """Guard against an embedded JSON/ad payload leaking into a listing title
    (some marketplaces stash a data blob where the visible title should be,
    e.g. {"creditText":"Kleinanzeigen","title":"..."}). If the 'title' is
    actually JSON, pull its human 'title' field; if there isn't one, drop it so
    a garbage row never reaches the results table. Also strips leaked CSS
    fragments (see _strip_css_junk) — a title that is ONLY css comes back
    empty, so the probe drops the row."""
    t = (title or "").strip()
    # Only treat this as an embedded payload if it really looks like one: a
    # braces/brackets wrapper, or a quoted KEY immediately followed by a
    # colon. The old test fired on any quote-colon-quote sequence, so an
    # ordinary title like 'Vintage "Yale" : "Rare" brass padlock' was
    # silently discarded.
    looks_json = (t.startswith("{") or t.startswith("[")
                  or re.search(r'"[A-Za-z_][A-Za-z0-9_]*":["\[{]', t))
    if looks_json and ".css-" not in t:
        jt = re.search(r'"title"\s*:\s*"([^"]{2,})"', t)
        return _unescape_entities(jt.group(1).strip()) if jt else ""
    # Marktplaats favourite-button text leaks into anchor titles (seen in
    # Ferf's real gallery, v6.9.1): strip the UI prefix, keep the listing.
    t = re.sub(r"^Bewaren in Mijn Favorieten\s*", "", t, flags=re.I)
    return _strip_css_junk(_unescape_entities(t))

# ---- Marktplaats (Netherlands) --------------------------------------------
def _script_json_blobs(html, marker):
    """Yield the JSON object embedded in each <script> block that contains
    `marker`, one script at a time.

    v7.0.2 (B19): the old regex `<script[^>]*>(.*?"itemId".*?)</script>` with
    re.S let the lazy `.*?` run ACROSS script boundaries, so the match began
    at the page's FIRST <script> (analytics/config in <head>) and ended at
    the first </script> after the marker; the JSON parse of that mixture
    always failed and finditer resumed AFTER the real data script — the
    structured (title / price / vipUrl) path was dead and the anchor fallback
    quietly ran instead. Now every script body is looked at on its own and
    the first JSON value in it is decoded (raw_decode tolerates a trailing
    ';' or other junk after the object)."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"<script\b[^>]*>(.*?)</script>", html, re.S | re.I):
        body = m.group(1)
        if marker not in body:
            continue
        i = body.find("{")
        while i >= 0:
            try:
                data, end = dec.raw_decode(body, i)
            except ValueError:
                i = body.find("{", i + 1)
                continue
            # keep looking when THIS object isn't the one holding the marker:
            # a bootstrap script often assigns a config object first
            # (window.__CONFIG__ = {...}; window.__STATE__ = {…"itemId"…}).
            if marker in body[i:end] and isinstance(data, (dict, list)):
                yield data
                break
            i = body.find("{", end)

# ---- helpers reused by the parsers below -----------------------------------
def _anchor_scan(html, href_re, base, note_price_window=400, keep_query=False):
    """Generic anchor-based scan: find listing links matching href_re, take the
    anchor text or aria-label as the title, and a nearby price token. Returns
    (title, price, absolute_url) tuples. Defensive; used as a fallback.

    By default the query string is stripped (most sites carry tracking junk
    there). Pass keep_query=True for sites whose listing ID lives in the query
    (e.g. Finn's ?finnkode=, Taobao's ?id=) so links stay clickable."""
    out, seen = [], set()
    # Card fences. Scanning blindly forward from a title anchor reads the NEXT
    # listing's price whenever the markup puts the price above the title
    # (image → price → title is a very common card order), so every row got
    # its neighbour's price. Bound the forward scan at the next anchor, and
    # when nothing is found there, look BACKWARDS within this card instead.
    marks = list(re.finditer(href_re, html, re.S | re.I))
    for i, m in enumerate(marks):
        href = m.group(1)
        key = m.group(2) if m.lastindex and m.lastindex >= 2 else href
        if key in seen:
            continue
        inner = m.group(m.lastindex) if m.lastindex else ""
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        am = re.search(r'(?:aria-label|title|alt)="([^"]{5,200})"', m.group(0))
        if am and len(am.group(1).strip()) > len(title):
            title = am.group(1).strip()
        if not title:
            continue
        seen.add(key)
        url = href if href.startswith("http") else base + href
        if not keep_query:
            url = url.split("?")[0]
        nxt = marks[i + 1].start() if i + 1 < len(marks) else len(html)
        hi = min(m.end() + note_price_window, max(m.end(), nxt))
        fwd, fwd_gap = _mp_price_scan(html[m.end():hi], with_gap=True)
        lo = max(marks[i - 1].end() if i else 0,
                 m.start() - note_price_window)
        back, back_gap = _mp_price_scan(html[lo:m.start()], last=True,
                                        with_gap=True)
        # whichever price sits CLOSER to this title wins: the one after it in
        # an "image → title → price" card, the one before it in the equally
        # common "image → price → title" card
        price = back if back and back_gap < fwd_gap else fwd
        out.append((title, price, url))
        if len(out) >= 50:
            break
    return out

# ---- A batch of national marketplaces (mostly Latin-script). Each follows
#      the same pattern: try JSON-LD, then an anchor scan; degrade to []. ----
def _ld_or_anchor(html, base, href_re):
    out = []
    for node in _jsonld_products(html):
        name = node.get("name") or ""
        urlp = node.get("url") or ""
        if name and urlp:
            out.append((name, _offer_price(node),
                        urlp if urlp.startswith("http") else base + urlp))
    if out:
        return _enrich_prices_from_html(out, html)
    return _anchor_scan(html, href_re, base)
