"""Currencies, as marketplaces actually write them.

A price arrives as whatever the seller's site rendered - 'US $12.00',
'249 kr', '12 000 Ft', '3400 yen', 'zl 45'. These two tables are what turns
that into a code: _CUR_CODES for the ISO forms that appear in JSON-LD and
eBay markup, _CUR_SYMBOLS for what is printed on the page, longest first so
'US $' wins over '$'.

Everything that reads them lives here too: parsing an amount out of whatever
the seller typed, working out which currency a site quotes in when the symbol
is ambiguous ($ is four different currencies), the daily USD rates, and the
median and deal thresholds the "good deal" flag is built on.

The FX fetch is best-effort and cached for the day. When it fails, prices
simply stay in their own currency rather than becoming wrong.
"""
import datetime
import re

import requests

from lockhunter.net.transport import _BROWSER_UA


_CUR_CODES = {"USD", "EUR", "GBP", "JPY", "SEK", "DKK", "NOK", "CHF", "PLN",
              "CZK", "AUD", "CAD", "NZD", "ILS", "RUB", "CNY", "HKD", "HUF",
              "RON", "BRL", "INR", "MXN", "SGD", "ZAR", "UAH", "ISK", "BGN",
              "RSD", "TRY", "BYN", "KZT", "UZS"}

_CUR_SYMBOLS = [  # longest first so "US $" wins over "$"
    ("US $", "USD"), ("AU $", "AUD"), ("CA $", "CAD"), ("C $", "CAD"),
    ("A$", "AUD"), ("NZ$", "NZD"), ("HK$", "HKD"), ("R$", "BRL"),
    ("zł", "PLN"), ("Kč", "CZK"), ("грн", "UAH"), ("₴", "UAH"),
    ("Ft", "HUF"), ("₺", "TRY"), ("TL", "TRY"), ("лв", "BGN"),
    ("lei", "RON"), ("дин", "RSD"), ("din", "RSD"), ("руб", "RUB"),
    ("Fr.", "CHF"), ("円", "JPY"), ("元", "CNY"),
    ("€", "EUR"), ("£", "GBP"), ("¥", "JPY"),
    ("₪", "ILS"), ("₽", "RUB"), ("₹", "INR"), ("$", "USD"),
]


def _median(vals):
    """Median of a non-empty list of numbers."""
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return None
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0

def _parse_price_bound(s):
    """Parse a user-typed price bound to a float, or None if blank/invalid.
    Tolerant of a leading currency symbol, thousands commas, and spaces
    ('$50', '1,234', '20.5')."""
    s = str(s or "").strip()
    if not s:
        return None
    s = re.sub(r"[^\d.]", "", s.replace(",", ""))
    if not s or s.count(".") > 1:
        return None
    try:
        return float(s)
    except ValueError:
        return None

# Deal score: a listing is a "good price" when its USD-estimated price is at or
# below _DEAL_FACTOR × the median USD price seen for that lock across
# listing_history — but only once there are at least _DEAL_MIN_POINTS prices to
# form a meaningful median (else there's no basis and nothing is flagged).
_DEAL_FACTOR = 0.80

_DEAL_MIN_POINTS = 4

# ---------------------------------------------------------- currency → USD
# Optional "Show USD estimate" feature: parse a listing's price + currency and
# convert to US dollars using live rates (open.er-api.com, free, no key),
# cached for 12 hours. If rates can't be fetched, estimates simply don't show.
RATES_URL = "https://open.er-api.com/v6/latest/USD"

_rates_cache = {"rates": None, "at": None}

def _parse_price(price, currency=""):
    """Extract (amount, currency_code) from listing price/currency strings.
    Handles '€ 10.00', 'US $40', '1.234,56 EUR', '1,234.56', '10,50'.
    Returns (None, code) when no number found; code may be None if unknown
    (e.g. bare 'kr', which is ambiguous across SEK/DKK/NOK)."""
    text = f"{currency or ''} {price or ''}".strip()
    cur = None
    up = " " + text.upper() + " "
    for code in _CUR_CODES:
        if re.search(r"(?<![A-Z])" + code + r"(?![A-Z])", up):
            cur = code
            break
    if not cur:
        for sym, code in _CUR_SYMBOLS:
            if sym in text:
                cur = code
                break
    m = re.search(r"\d[\d\s\u00a0.,]*", str(price or "")) or \
        re.search(r"\d[\d\s\u00a0.,]*", text)
    if not m:
        return None, cur
    num = m.group(0).replace(" ", "").replace("\u00a0", "").rstrip(".,")
    if "," in num and "." in num:
        dec = "," if num.rfind(",") > num.rfind(".") else "."
        other = "." if dec == "," else ","
        num = num.replace(other, "").replace(dec, ".")
    elif "," in num:
        tail = num.rsplit(",", 1)[-1]
        # A trailing group of 1 or 2 digits after the ONLY comma is a decimal
        # ("8,5" -> 8.5, "10,50" -> 10.50); thousands groups are always 3
        # digits, so a 3-digit tail with more commas/digits means grouping.
        num = (num.replace(",", ".")
               if (len(tail) in (1, 2) and num.count(",") == 1)
               else num.replace(",", ""))
    elif "." in num:
        parts = num.split(".")
        if len(parts[-1]) == 3 and all(len(p) <= 3 for p in parts):
            num = num.replace(".", "")   # 1.234 / 1.234.567 -> thousands
    try:
        return float(num), cur
    except ValueError:
        return None, cur

def _usd_rates(force=False):
    """Live 'units per 1 USD' rate table, cached 12h. Returns dict or None."""
    now = datetime.datetime.now()
    c = _rates_cache
    if not force and c["rates"] and c["at"] and \
            (now - c["at"]).total_seconds() < 12 * 3600:
        return c["rates"]
    try:
        r = requests.get(RATES_URL, timeout=20,
                         headers={"User-Agent": _BROWSER_UA})
        if r.status_code == 200:
            rates = (r.json() or {}).get("rates") or {}
            if rates.get("EUR"):
                c.update(rates=rates, at=now)
                return rates
    except Exception:
        pass
    return c["rates"]

def _usd_estimate(price, currency, rates):
    """USD value for a listing price, or None if unparseable/unconvertible."""
    amt, cur = _parse_price(price, currency)
    if amt is None or not cur:
        return None
    if cur == "USD":
        return amt
    try:
        rate = float((rates or {}).get(cur) or 0)
        return amt / rate if rate > 0 else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None

# --------------------------------------------------- per-site currency
# Symbols that do NOT identify a currency on their own: "$" is used by the
# US, Australia, New Zealand, Canada, Mexico, Hong Kong and Singapore; "kr"
# by Sweden, Denmark, Norway and Iceland. A bare one used to be read as USD
# (or as unknown for "kr"), so an AU$45 Gumtree lock was valued as US$45 —
# roughly 50% too high — which then skewed the USD column, the price-range
# filter and the deal-score median (false "✓ deal" flags).
# "¥" and the fullwidth "￥" are shared by the Japanese yen and the Chinese
# yuan — 20x apart. Reading a Taobao ¥1200 lock as ¥1200 JPY valued it at $8
# instead of $167, which guaranteed a false "✓ deal" and let it slip through
# price bands. Treated as ambiguous so the marketplace's own currency decides.
_AMBIGUOUS_CUR_SYMBOLS = ("$", "kr", "\u00a5", "\uffe5")

# The currency each marketplace actually prices in. Only consulted when the
# listing's own text is ambiguous (above) — an explicit ISO code or a
# qualified symbol ("US $", "NZ$", "€") always wins.
_SITE_CURRENCY = {
    "Gumtree (AU)": "AUD", "Trade Me (NZ)": "NZD", "Ricardo": "CHF",
    "Mercado Libre (MX)": "MXN", "Gumtree (UK)": "GBP",
    "Blocket": "SEK", "Tradera": "SEK", "DBA.dk (DK)": "DKK",
    "Finn.no (NO)": "NOK", "Bland.is (IS)": "ISK",
    "Allegro (PL)": "PLN", "Avito (RU)": "RUB", "Buyee (JP)": "JPY",
    "Mercari JP": "JPY", "Yahoo Auctions JP": "JPY", "Taobao (CN)": "CNY",
    "Jófogás (HU)": "HUF", "Sahibinden (TR)": "TRY",
    "KupujemProdajem (RS)": "RSD", "Yad2 (IL)": "ILS",
    "GovDeals (US)": "USD", "ShopGoodwill (US)": "USD",
    "LiveAuctioneers": "USD",
    # Deliberately NOT mapped, because sellers there routinely quote in a
    # currency other than the country's own (a bare "$" usually means USD):
    # Kufar (BY), Delcampe, Etsy, Vinted, and the LPU Lock Bazaar.
    # euro-zone marketplaces
    "Catawiki": "EUR", "Kleinanzeigen": "EUR", "Leboncoin": "EUR",
    "Marktplaats": "EUR", "2dehands": "EUR", "Subito": "EUR",
    "Willhaben": "EUR", "Milanuncios (ES)": "EUR",
    "Wallapop (ES)": "EUR", "Tori.fi (FI)": "EUR", "Huuto.net (FI)": "EUR",
    "Osta.ee (EE)": "EUR", "SS.com (LV)": "EUR", "Skelbiu (LT)": "EUR",
    "DoneDeal (IE)": "EUR", "Maltapark (MT)": "EUR", "Bazaraki (CY)": "EUR",
    "Njuškalo (HR)": "EUR", "Bazoš (SK)": "EUR", "Bazoš (CZ)": "CZK",
}

# Parametrised site labels: "eBay (com.au)", "OLX (ro)" etc. carry their
# market in the suffix, so they're resolved by suffix instead of by name.
_EBAY_TLD_CURRENCY = {
    "": "USD", "co.uk": "GBP", "com.au": "AUD", "ca": "CAD", "ch": "CHF",
    "pl": "PLN", "de": "EUR", "fr": "EUR", "it": "EUR", "es": "EUR",
    "at": "EUR", "nl": "EUR", "ie": "EUR", "be": "EUR",
}

_OLX_TLD_CURRENCY = {
    "pl": "PLN", "ro": "RON", "bg": "BGN", "ua": "UAH", "pt": "EUR",
    "kz": "KZT", "uz": "UZS",
}

def _site_currency(site):
    """The currency a marketplace prices in, or "" when it's mixed/unknown
    (e.g. the LPU Lock Bazaar, where each seller sets their own)."""
    s = str(site or "").strip()
    if not s:
        return ""
    if s in _SITE_CURRENCY:
        return _SITE_CURRENCY[s]
    m = re.match(r"^eBay(?:\s*\(([^)]*)\))?$", s)
    if m:
        return _EBAY_TLD_CURRENCY.get((m.group(1) or "").lower(), "")
    m = re.match(r"^OLX\s*\(([^)]*)\)$", s)
    if m:
        return _OLX_TLD_CURRENCY.get(m.group(1).lower(), "")
    return ""

def _resolve_currency(price, currency, site):
    """The currency code to STORE for a listing. Trusts the listing's own
    text whenever it is unambiguous (an ISO code, or a qualified symbol like
    "US $" / "NZ$" / "€"), and only falls back to the marketplace's own
    currency when the text carries a bare "$"/"kr" or no currency at all.
    Returns the original `currency` unchanged when nothing better is known,
    so this can never make a listing's currency *less* accurate."""
    if not re.search(r"\d", str(price or "")):
        return currency or ""     # no price at all -> no currency to assign
                                  # (otherwise the results table would print a
                                  # bare "DKK" where it should say "unknown")
    text = f"{currency or ''} {price or ''}"
    up = " " + text.upper() + " "
    for code in _CUR_CODES:                       # explicit ISO code wins
        if re.search(r"(?<![A-Z])" + code + r"(?![A-Z])", up):
            return currency or ""
    for sym, _code in _CUR_SYMBOLS:               # qualified symbol wins
        if sym in text and sym not in _AMBIGUOUS_CUR_SYMBOLS:
            return currency or ""
    return _site_currency(site) or (currency or "")
