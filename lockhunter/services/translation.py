"""Reading a Finnish listing without speaking Finnish.

Titles come back in whatever language the seller wrote, and the free endpoint
used here is unofficial and rate-limited, so this is written to fail softly:
results are cached, a language that failed once is not retried this session,
and a title that cannot be translated is shown as it was. The glossary in
text/lock_filter.py handles the words that matter most, so translation is a
convenience on top rather than something the matching depends on."""
import requests

import json
import re
import time
import urllib.error
from lockhunter.net.transport import _scrape_get
from lockhunter.text.html_extract import _strip_css_junk
from lockhunter.text.lock_filter import _glossed_title



# ---------------------------------------------------------------- free title translation
# Full-title translation via the free Google Translate web endpoint (the same
# one the translate.google.com page uses). No API key, no cost. Best-effort in
# the same spirit as the marketplace probes: when the endpoint is unreachable
# or blocked it returns nothing and the display quietly falls back to the
# built-in glossary. Display-only — stored titles, filters and exports always
# use the original text.
_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"

# Foreign listing titles are translated INTO the user's country's primary
# language (Google 'tl' code), not always English — so a French collector
# reads French, a German reads German. Default 'en' until a country is set.
# Keys match _COUNTRY_META's country names.
_COUNTRY_LANG = {
    "United States": "en", "United Kingdom": "en", "Ireland": "en",
    "Canada": "en", "Australia": "en", "New Zealand": "en", "Malta": "en",
    "Germany": "de", "Austria": "de", "Switzerland": "de",
    "France": "fr", "Netherlands": "nl", "Belgium": "nl",
    "Sweden": "sv", "Denmark": "da", "Norway": "no", "Finland": "fi",
    "Iceland": "is", "Italy": "it", "Spain": "es", "Portugal": "pt",
    "Poland": "pl", "Czechia": "cs", "Slovakia": "sk", "Hungary": "hu",
    "Romania": "ro", "Croatia": "hr", "Serbia": "sr", "Greece": "el",
    "Cyprus": "el", "Estonia": "et", "Latvia": "lv", "Lithuania": "lt",
    "Türkiye": "tr", "Israel": "iw", "Japan": "ja",
}

_TRANSLATE_TARGET = {"lang": "en"}

def _set_translate_target(country_name):
    """Point title translation at a country's primary language ('' / unknown
    -> English). When the target language actually CHANGES, drop the session
    translation caches so already-seen titles re-translate into the NEW
    language instead of showing the previous one (the cache is keyed by title
    only, so it would otherwise serve stale-language text after a country
    switch)."""
    lang = _COUNTRY_LANG.get((country_name or "").strip(), "en")
    if lang != _TRANSLATE_TARGET.get("lang"):
        _TRANSLATE_CACHE.clear()
        _TRANSLATE_FAILED.clear()
    _TRANSLATE_TARGET["lang"] = lang

_TRANSLATE_CACHE = {}      # original title -> translation, in the current

_TRANSLATE_FAILED = set()  # titles a fetch failed for — skipped on later table

def _needs_translation(title):
    """True for titles worth machine-translating: any non-ASCII letters
    (Cyrillic, CJK, accented Latin), or a title the glossary recognizes as
    foreign. Plain-English titles return False."""
    t = str(title or "")
    if not t.strip():
        return False
    if any(ord(c) > 127 and c.isalpha() for c in t):
        return True
    return _glossed_title(t) != t

def _extract_gtx(data):
    """Pull the translated text out of a gtx response payload."""
    segs = data[0] if isinstance(data, list) and data else []
    out = "".join(s[0] for s in segs
                  if isinstance(s, list) and s and isinstance(s[0], str))
    return out or None

def _translate_batch_request(text):
    """One request to the gtx endpoint; returns the translated text (segments
    joined) or None on any failure. Never raises. Tries a plain request
    first, then falls back to the hardened scraping transport (browser TLS
    fingerprint) — the endpoint sometimes 429s/blocks plain clients while
    still serving browser-shaped ones."""
    params = {"client": "gtx", "sl": "auto",
              "tl": _TRANSLATE_TARGET.get("lang", "en"), "dt": "t", "q": text}
    try:
        r = requests.get(_TRANSLATE_URL, params=params,
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code == 200:
            out = _extract_gtx(r.json())
            if out:
                return out
    except Exception:
        pass
    try:                        # fallback: browser-fingerprint transport
        url = _TRANSLATE_URL + "?" + urllib.parse.urlencode(params)
        st, txt = _scrape_get(url, lambda s: None, label="translate",
                              timeout=15, attempts=1)
        if st == 200 and txt:
            return _extract_gtx(json.loads(txt))
    except Exception:
        pass
    return None

def translate_titles_free(titles):
    """Translate a list of titles into the current target language (see
    _TRANSLATE_TARGET; English unless the user's country sets otherwise).
    Batches ~15 titles per request
    joined by newlines (titles are whitespace-collapsed first, so an embedded
    newline inside a stored title can never shift the alignment); if a batch
    comes back misaligned anyway (translator segment drift), falls back to one
    request per title for that batch. A request FAILURE is treated as the
    endpoint being down — no per-title retry storm, and two failed batches in
    a row abort the whole run. Returns {original: translation} for everything
    that succeeded — callers treat a missing key as 'show the original'."""
    out = {}
    todo = [t for t in titles if t and t.strip()]
    down = 0
    for i in range(0, len(todo), 15):
        if i:
            time.sleep(1.0)     # pace the free endpoint between batches
        batch = todo[i:i + 15]
        cleaned = [re.sub(r"\s+", " ", _strip_css_junk(t)).strip() or t.strip()
                   for t in batch]
        joined = _translate_batch_request("\n".join(cleaned))
        if joined is None:              # endpoint down / blocked — no retries
            down += 1
            if down >= 2:
                break
            continue
        down = 0
        lines = joined.split("\n")
        if len(lines) == len(batch):
            for orig, tr in zip(batch, lines):
                tr = tr.strip()
                if tr:
                    out[orig] = tr
            continue
        for orig, cl in zip(batch, cleaned):   # drift -> per-title fallback
            tr = _translate_batch_request(cl)
            if tr and tr.strip():
                out[orig] = tr.strip()
    return out
