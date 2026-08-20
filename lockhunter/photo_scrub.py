"""The image-first sweep: find locks nobody wrote a name for.

Every other search in the app starts from a name. This one does not. It walks
the Nordic and EU classifieds by generic terms - 'las', 'hanglas', 'slot',
'schloss' - and keeps the PHOTOS, because the locks worth finding are the ones
listed as 'gammalt las' with no brand, no model and no chance of matching a
catalogue entry. A person recognises them at a glance; no amount of text
matching would.

So the output is a contact sheet, not a result list, and the machine's only
job is to throw out what obviously is not a lock: jewellery that calls itself
a padlock, key blanks, accessories sold WITH a lock, and multi-packs.

It is paced deliberately slowly - the whole sweep takes an hour and a half.
These are small sites, this is a courtesy, and nothing about the feature needs
it to be fast.

Self-contained: its own database, its own thumbnail cache, its own expiry.
Deleting it would take nothing else with it.
"""
from lockhunter.logging_setup import log
from lockhunter.marketplaces.probes import (
    _lbc_fetch, _parse_finn, _parse_huuto_api, _parse_kleinanzeigen, _parse_leboncoin, _parse_marktplaats, _parse_recommerce, _parse_skelbiu, _parse_tori, _parse_tradera,
)
from lockhunter.net.transport import _MP_UA, _scrape_get
from lockhunter.pricing import _usd_estimate, _usd_rates
from lockhunter.text.html_extract import (
    _first_image_url, _img_near_link, _ld_or_anchor, _mp_price_scan, _sanitize_title,
)
from lockhunter.text.urls import _canon_listing_url

import datetime
import os
import re
import sqlite3
import threading
import time
import urllib.parse

import requests

from lockhunter import paths


_SCRUB_QUERIES = ["hänglås", "lås"]        # fallback when a site lists none

_SCRUB_PAGE_CAP = 20                       # pages per query per site

_SCRUB_EXPIRE_DAYS = 21                    # rows unseen this long get pruned

_SCRUB_THUMB_CAP = 12000                   # max cached thumbnails — sized

_SCRUB_STOP_STATUSES = (403, 429, 503)     # bot-wall -> stop the whole site

_SCRUB_SITES = [
    {
        "site": "Tradera",
        "base": "https://www.tradera.com/search?q={q}",
        # `paging` VERIFIED from the live site's own page-2 URL
        # (…/search?q=Assa&paging=2 — supplied by Ferf, 2026-08-13). The
        # self-validating walk still guards it: a repeated page ends the walk.
        "page_params": ["&paging={p}"],
        "parser": "tradera",
        "currency": "SEK",
        "queries": ["hänglås", "lås"],         # Swedish: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Vinted",
        "base": "https://www.vinted.se/catalog?search_text={q}",
        # `page` LIVE-VERIFIED (page 2 returns a different result set).
        "page_params": ["&page={p}"],
        "parser": "vinted_se",
        "currency": "SEK",
        # v6.9.0: "lås" dropped here — measured on Ferf's real gallery,
        # Vinted's fuzzy search made that query 75% handbags and clothes
        # (676 of 898 Vinted cards had no lock word at all).
        "queries": ["hänglås"],
        "pace": (8.0, 12.0),
    },
    {
        "site": "Leboncoin",
        "base": "https://www.leboncoin.fr/recherche?text={q}",
        # `page` comes from the app's own shipped Leboncoin probe
        # (search_leboncoin_direct walks …&page={p}) — proven code, not a
        # guess. The site is DataDome-walled: the warmed-session transport
        # below beats it some of the time; a 403 night just stops this site
        # cleanly and the others carry on.
        "page_params": ["&page={p}"],
        "parser": "leboncoin",
        "currency": "EUR",
        "queries": ["cadenas", "serrure"],     # French: padlock, lock
        "fetch": "lbc",                        # warmed-session transport
        "pace": (8.0, 12.0),
    },
    # ---- v6.6.0 (per Ferf): the northern-Europe roster ---------------------
    {
        "site": "Finn.no",
        "base": "https://www.finn.no/recommerce/forsale/search?q={q}",
        # `page` LIVE-VERIFIED 2026-08-13: the site's own pagination link is
        # /recommerce/forsale/search?page=2&q=… and returns a fresh set.
        "page_params": ["&page={p}"],
        "parser": "finn",
        "currency": "NOK",
        "queries": ["hengelås", "lås"],        # Norwegian: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "DBA.dk",
        # DBA now runs the same Schibsted 'recommerce' platform as Finn/Tori
        # (LIVE 2026-08-13: /soeg redirects there; its own page-2 link is
        # /recommerce/forsale/search?page=2&q=…).
        "base": "https://www.dba.dk/recommerce/forsale/search?q={q}",
        "page_params": ["&page={p}"],
        "parser": "recommerce",
        "currency": "DKK",
        "queries": ["hængelås", "lås"],        # Danish: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Tori.fi",
        "base": "https://www.tori.fi/recommerce/forsale/search?q={q}",
        # `page` LIVE-VERIFIED 2026-08-13 (site's own page-2 link).
        "page_params": ["&page={p}"],
        "parser": "tori",
        "currency": "EUR",
        "queries": ["riippulukko", "lukko"],   # Finnish: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Huuto.net",
        # Huuto publishes a PUBLIC JSON API — the most stable source there
        # is. Shape LIVE-VERIFIED 2026-08-13: totalCount, items[].title,
        # currentPrice/buyNowPrice, links.alternative (listing URL),
        # images[].links.medium; pagination &page=N in the API's own links.
        "base": "https://api.huuto.net/1.1/items?words={q}",
        "page_params": ["&page={p}"],
        "parser": "huuto_api",
        "currency": "EUR",
        "queries": ["riippulukko", "lukko"],
        "pace": (6.0, 9.0),
    },
    {
        "site": "Osta.ee",
        # The live search form's GET target (verified 2026-08-11 for the name
        # probe; re-verified 2026-08-13, 60 rows/page). NO URL pagination
        # exists — q[start] and q[page] were probed live and do NOT change
        # the page — so each query is a single 60-listing page, by design.
        "base": ("https://www.osta.ee/?fuseaction=search.search"
                 "&q%5Bq%5D={q}&q%5Bshow_items%5D=1"),
        "page_params": [],
        "parser": "osta",
        "currency": "EUR",
        "queries": ["tabalukk", "lukk"],       # Estonian: padlock, lock
        "pace": (6.0, 9.0),
    },
    {
        "site": "Kleinanzeigen",
        # SEO-style URLs, LIVE-VERIFIED 2026-08-13: page 1 is /s-{q}/k0 and
        # page N is /s-seite:{p}/{q}/k0 ("26 - 50 von 1.939 Ergebnissen"
        # confirmed on page 2). ASCII query on purpose — it is the site's
        # own canonical spelling ("vorhaengeschloss").
        "base": "https://www.kleinanzeigen.de/s-{q}/k0",
        "page_url": "https://www.kleinanzeigen.de/s-seite:{p}/{q}/k0",
        "parser": "kleinanzeigen",
        "currency": "EUR",
        "queries": ["vorhaengeschloss"],       # German: padlock. "Schloss"
        "pace": (8.0, 12.0),                   # alone floods with castles.
    },
    {
        "site": "Marktplaats",
        # /q/{q}/ LIVE-VERIFIED 2026-08-13. /p/{p}/ is the site's page-URL
        # form; the mostly-new gate validates it at runtime and simply stops
        # after page 1 if the server ignores it.
        "base": "https://www.marktplaats.nl/q/{q}/",
        "page_url": "https://www.marktplaats.nl/q/{q}/p/{p}/",
        "parser": "marktplaats",
        "currency": "EUR",
        "queries": ["hangslot"],               # Dutch: padlock. "slot" alone
        "pace": (8.0, 12.0),                   # floods with castles/doors.
    },
    # ---- v6.7.0: built from Ferf's SAVED search pages (real markup) --------
    {
        "site": "Blocket",
        # Blocket ALSO moved to the Schibsted recommerce platform — Ferf's
        # saved page (2026-08-13): canonical /recommerce/forsale/search?q=,
        # ?page=N links on the page itself, the exact <article> markup the
        # shared parser reads (54/54 cards parsed with price + photo).
        "base": "https://www.blocket.se/recommerce/forsale/search?q={q}",
        "page_params": ["&page={p}"],
        "parser": "recommerce",
        "currency": "SEK",
        "queries": ["hänglås", "lås"],
        "pace": (6.0, 9.0),
    },
    {
        "site": "Skelbiu",
        # From Ferf's saved page (2026-08-13): ads /skelbimai/<slug>-<id>
        # .html, whole card inside the anchor, pagination in the PATH —
        # /skelbimai/2?keywords=… (page-1 form has no number).
        "base": "https://www.skelbiu.lt/skelbimai/?keywords={q}",
        "page_url": "https://www.skelbiu.lt/skelbimai/{p}?keywords={q}",
        "parser": "skelbiu",
        "currency": "EUR",
        "queries": ["spyna"],                  # Lithuanian: lock/padlock
        "pace": (6.0, 9.0),
    },
]

_SCRUB_PAD_RE = re.compile(
    # explicit padlock words per roster language, incl. antique padlock
    # families (munlås, bultlås) and combination padlocks. schl[öo]ss also
    # matches the German PLURAL (Vorhängeschlösser — measured 2026-08-14).
    r"hängl[åa]s|hengelås|hængelås|riippulukko|tabalukk|padlock|"
    r"vorh[äa]nge?schl[öo]ss|hangschl[öo]ss|hangslot|cadenas|"
    r"munlås|bultlås|pakabinama|kombinations?lås|kombilås|"
    r"kahlelukko|smideslås|"
    # split/spaced Finnish padlock words, measured 2026-08-14:
    # "RIIPPU/MUNA LUKKO", "munalukko" (antique egg padlock)
    r"riippu(?:\s*/\s*muna)?\s*lukko|muna\s?lukko", re.I)

_SCRUB_JUNK_RE = re.compile(
    # KNOWN non-lock families, all observed in Ferf's real 9.5k-card
    # gallery (2026-08-13). Kept deliberately UNambiguous — when in doubt a
    # title stays (tier "other"), it is never junked on a hunch.
    r"rauman[ -]?lukko|jääkiek|fanipaita|"                # hockey club merch
    r"blixtlås|dragkedj|lynlås|glidelås|vetoketju|tõmblukk|zipper|"
    r"cykellås|sykkellås|kædelås|kettinglås|fietsslot|beugelslot|"
    r"kettingslot|insteekslot|rattlås|styrlås|skivbromslås|bremselås|"
    r"motorlås|mc-lås|wirelås|vaijerilukko|spirallås|bygellås|"
    r"tanklås|tanklokk|tanklock(?![a-z])|"
    r"dörr[s]?lås|dørlås|deurslot|door\s?lock|låskista|låskolv|"
    r"cylinderlås|låscylind|sylinderlås|lås\s?cylinder|"
    r"oven\s?lukko|ukselukk|"
    r"durų spyn|fönsterlås|vindus\s?lås|vindue[st]?lås|smæklås|"
    r"smeklås|patentlås|barnlås|bälteslås|beltelås|turvavyö|"
    r"säkerhetsbälte|sikkerhedssele|låsbar[ta]?\b|lukittava|"
    r"aflåselig|avlåsbar|"
    # round 2 (v6.9.1), all measured in Ferf's gallery:
    r"(?<![a-z])cardset|(?<![a-z])hockey|"               # hockey card sets
    r"takaluuk|virtalukko|konepel|tavaratilan|"          # car-part locks
    r"(?:l[åa]s|lock|lukko|slot)\s*(?:till?|för|for|voor)\s*"
    r"(?:sykkel|cykel|polkupyör|fiets|moped|mc\b|båt|bil\b)|"
    r"(?:sykkel|cykel|polkupyör[äa]n?|fiets)\s?-?\s?"
    r"(?:l[åa]s|lock|lukko|slot)|"                       # spaced bike locks
    r"låsolja|låsspray|låsefedt|lock\s?oil|lukkoöljy|"
    # round 3 (v6.2.6), all measured in Ferf's real 3,977-card strict
    # gallery (2026-08-14). Padlock words still WIN over these (an
    # "Aisalukko + riippulukko" bundle with a real padlock stays):
    r"trailerlås|trailerilukko|tilhengerlås|släpvagnslås|aisalukko|"
    r"kulkopplings?lås|kulekobling|winterhoff|vetokouku|"  # trailer hitches
    r"husvagnsl[åa]s|husbil|(?<![a-z])bobil|asuntovaun|campingvogn|"
    r"kaarilukko|runkolukko|sankalukko|(?<![a-z])u-lukko|lukitusketju|"
    r"kjedelås|batterilås|(?<![a-z])ringlås|kabel[- ]?l[åa]s|"
    r"cykeltillbehör|hybridcykel|bycykel|stadscykel|tankvesk|"
    r"sparkesykkel|iscooter|skive\s?l[åa]s|pyörän\s+lukko|mopon\b|"
    r"kypärä|moottorikelk|"                              # bike/moto gear
    r"perämoottor|påhengsmotor|påhængsmotor|"            # outboard motors
    r"(?:lukko|l[åa]s)\s+(?:moottoripyör|mopo(?![a-z]))|"
    r"båttillbehör|båtutstyr|låsbygel|snowboard|"
    r"lukkoklipsi|sata[- ]?kaapeli|"                     # SATA cable clips
    r"laptop\s?-?l[åa]s|(?<![a-z])pc[- ]?l[åa]s|kensingston|"
    r"sikkerhetsvaier|l[åa]s-?vaier|"                    # laptop cable locks
    r"usb\s?(?:port)?-?\s?l[åa]s|"                       # USB port blockers
    r"bakluke|takaovi|virta\s?lukko|fronthjelm|bagklap|"  # car-part locks
    r"takakont|etuov\w*\s+lukko|lukkolaite|takaistui|"
    r"[cs]entral\s?-?\s?l[åa]s|"                         # car central locking
    r"startspærre|håndbremse|sikkerhetsbelte|"
    r"barns[äe]kerhets?lås|skapsd[øö]r|"                 # child cabinet locks
    r"låshus|låse?kasse|sylinder\s?l[åa]s|l[åa]s\s+sylinder|"
    r"d[øö]rr?(?:håndtak|handtag|greb|vrider|beslag|plåt|blad)|"
    r"d[øö]rr?\s+l[åa]se?(?![a-z])|skyvel[åa]s|"
    r"vindus?vrider|vindues?\s?greb|vindus?krok|paskvil|"
    r"l[åa]svred|l[åa]ssp[äe]rr|"                        # thumbturns/catches
    r"slutbleck|l[åa]se?beslag|solenoidl[åa]s|danalock|"
    r"ulko-?ovi|ovilukk|ovi\s+lukko|wc[- ]?l(?:ås|ukko)|vindu\s?l[åa]s|"
    r"(?:veske|taske)\s?-?\s?l[åa]s|herm[èe]s|picotin|"  # purse clasps/bags
    r"louis\s?vuitton|"
    r"parkering|automatsikring|vesilukk|tarra(?![a-z])|"  # barriers/plumbing
    r"(?<![a-z])liiga|(?<![a-z])khl(?![a-z])|tappara|mallasjuoma|"
    r"ex-?\s?lukko|korttej|"                             # hockey, round 3
    r"(?:l[åa]s\w{0,4}|lock|lukko|slot)\s*(?:till?|för|for|voor|av)\s*"
    r"(?:tilhenger|släpvagn|trailer|släp\b|peräkärry|perävaunu|husvagn|"
    r"campingvogn|bunad\w*|laptop|b[æe]rbar|(?<![a-z])pc(?![a-z])|"
    r"mac(?:book)?|"
    r"datamaskin|dator\b|computer|d[øö]rr?\b|vindu\w*|f[öø]nster\w*|"
    r"ikkuna\w*|altand[öø]rr?\w*|glasd[öø]rr?\w*|balkongd[øö]r\w*|"
    r"ytterd[øö]r\w*|automatsikring\w*)|"
    r"(?:tilhenger|trailer|släpvagn|husvagn|campingvogn|f[öø]nster|"
    r"vindu)\s?-?\s?l[åa]se?(?![a-z])", re.I)

_SCRUB_LOCKISH_RE = re.compile(
    # anything else lock-flavored (compounds welcome — mässingslås,
    # järnlås…) plus keys, which travel with old locks in job lots.
    # Guards: lås(?!ter) keeps "plåster" (band-aid) out; boundary guards
    # keep "Sherlock", "klocka" (watch!), "turkey", "lukket" (closed) out.
    r"lås(?!ter)|lukko|lukk(?!e)|spyn|schl[oö]ss|schlüssel|sleutel|"
    r"(?<![a-z])locks?(?![a-z])|lockpick|låssmed|"
    r"(?<![a-z])slot(?![a-z])|atslēg|slēdzen|serrure|verrou|"
    r"nyckel|nøkkel|nøgle|avaim|avain|võti|võtme|raktas|raktai|"
    r"(?<![a-z])keys?(?![a-z])|(?<![a-z])hasps?(?![a-z])", re.I)

# Jewelry with lock words — a padlock CHARM is jewelry, not a padlock, and
# Nordic clasps are literally called "lås" (hjertelås, klolås, karbinlås).
# Round 2 (v6.9.1), measured on Ferf's real gallery. Beats the pad tier.
# Round 3 (v6.2.6) adds pearl strands sold by their silver clasp
# (helminauha/hopealukko) and the Kensington laptop-lock brand — Kensington
# never sells padlocks, so it must beat even a "Kombinationslås" title.
# karat only counts as jewelry with a NUMBER in front ("21 karat guld",
# "14 Karat Vergoldung") — Burg-Wächter's "Karat 217" PADLOCK line must
# survive. Hermès lives in _SCRUB_JUNK_RE instead, not here: their bags
# (Picotin Lock) are junk but their brass Vorhängeschloss is a REAL padlock
# and the pad tier must win over the brand name.
_SCRUB_JEWELRY_RE = re.compile(
    r"armb[åa]nd|halsb[åa]nd|halskæde|halskjede|smykke|smycke|kaulakoru|"
    r"korvakoru|korurasia|riipus|berlock|(?<![a-z])charms?(?![a-z])|"
    r"bedel(?![a-z])|øredobb|"
    r"örhäng|klo\s?l[åa]s|kara?bin\s?l[åa]s|hjerte\s?l[åa]s|"
    r"gullbelagt|forgyldt|helminauha|hopealukko|kensington|"
    r"lyngg?aard|perlekjede|stenkjede|rannekoru|korujen|"
    r"koru\s+lukko|koru\s?paketti|\d{1,2}\s*karat", re.I)

# "X med lås" — the item is furniture/a diary/a bag that merely COMES WITH
# a lock. Detected as: the FIRST lock word in the title is preceded by a
# with-preposition (within a few words). Quantity words guard lock LOTS
# ("Stort parti med hänglås" stays a padlock lot).
_SCRUB_LOCKANY_RE = re.compile(
    r"hängl[åa]s|hængelås|hengelås|riippulukko|tabalukk|padlock|"
    r"vorh[äa]nge?schloss|hangslot|cadenas|lås(?!ter)|lukko|lukk(?!e)|"
    r"schl[oö]ss|(?<![a-z])locks?(?![a-z])|(?<![a-z])slot(?![a-z])|spyn",
    re.I)

# NOTE (v6.2.6, measured): "+" is deliberately NOT a with-marker here —
# marketplace "X + hänglås" titles are LOTS of separate items where the
# padlock is really for sale ("ANTIKE SCHLÜSSEL + VORHÄNGESCHLOSS",
# "KJETTING+ HENGELÅS", "Nycklar + ett litet lås"), unlike "X med hänglås"
# where the lock is built into the diary/cabinet being sold.
_SCRUB_WITH_RE = re.compile(
    r"(?:\bmed|\bm\.|\bmit|\bwith|\bavec|\bmet|\bincl\.?|\binkl\.?|"
    r"\bink\.|\bsis[äa]lt[äa][äa])\s+(?:\S+\s+){0,3}$", re.I)

_SCRUB_QTY_RE = re.compile(
    r"parti|(?<![a-z])lot|sæt|sett(?![a-z])|(?<![a-z])set(?![a-z])|"
    r"paket|pakke|samling|kokoelma|komplekt|erä(?![a-z])|bunt|"
    r"massa|gäng|blandade|mixade", re.I)

def _scrub_is_accompaniment(t):
    """True when the title's FIRST lock word only tags along after a
    with-marker ('Dagbok med hänglås', 'Metallschrank mit Vorhängeschloss',
    'Arkku riippulukolla', 'matkalaukku + lukko', 'Bunadsveske M/lås') —
    the listing is the diary / cabinet / chest / suitcase, not the lock.
    Lock LOTS are guarded ('Stort parti med hänglås')."""
    if re.search(r"lukolla|lukuga(?![a-z])", t, re.I):
        return True                      # Finnish/Estonian "with lock" case
    m = _SCRUB_LOCKANY_RE.search(t)
    if not m:
        return False
    # back up to the start of the WORD containing the match, so compound
    # suffixes count too ("…med kodelås" — the lock word starts mid-word)
    ws = m.start()
    while ws > 0 and not t[ws - 1].isspace():
        ws -= 1
    prefix = t[:ws]
    # attached with-markers INSIDE the word ("M/lås", "+lukko"), measured
    # 2026-08-14: the marker glues straight onto the lock word.
    if re.match(r"(?:m/|\+)", t[ws:m.start()], re.I):
        return not _SCRUB_QTY_RE.search(prefix)
    if not _SCRUB_WITH_RE.search(prefix):
        return False
    return not _SCRUB_QTY_RE.search(prefix)

def _scrub_classify(title):
    """Tier a scrub row by TITLE (v6.9.0/v6.9.1, round 3 v6.2.6 — per
    Ferf: 'A lot of non locks' — every family below was measured in his
    real galleries):
    'pad'  — padlock-titled (the good stuff, shown first);
    'junk' — a KNOWN non-lock family (hockey merch + card sets + player
             cards, zippers, jewelry with lock charms/clasps + pearl-strand
             clasps + designer-bag brands, bike/e-bike/moto/trailer/
             caravan/boat-motor locks, laptop cable locks + USB/SATA
             accessories, car-part locks, door/window installation
             hardware incl. mortise cases + cylinders + handles, purse
             clasps, seat belts, child cabinet locks, parking barriers,
             'lockable' furniture, lock oil) → dropped at collection time,
             never thumbnailed, retro-cleaned from old rows at prune time;
    'lock' — some other lock word (mässingslås, old locks, keys, lots)
             → shown by default next to the padlocks;
    'other'— no lock word at all (fuzzy strays AND the no-name gems this
             feature exists for), plus 'X med lås' items that merely COME
             WITH a lock → kept, behind the 'Everything' button.
    Precedence: jewelry beats pad (a hänglås CHARM is jewelry); an
    accompaniment demotes before pad ('Dagbok med hänglås' is a diary); a
    LEADING padlock word beats the junk families (a padlock lot that
    mentions a bike lock stays)."""
    t = str(title or "")
    if _SCRUB_JEWELRY_RE.search(t):
        return "junk"
    acc = _scrub_is_accompaniment(t)
    if not acc and _SCRUB_PAD_RE.search(t):
        return "pad"
    if _SCRUB_JUNK_RE.search(t):
        return "junk"
    if acc:
        return "other"
    if _SCRUB_LOCKISH_RE.search(t):
        return "lock"
    return "other"

def _scrub_parse(kind, html):
    """Parser rows for a scrub page: reuses the app's own site parsers."""
    if kind == "tradera":
        return _parse_tradera(html) or []
    if kind == "vinted_se":
        return _ld_or_anchor(
            html, "https://www.vinted.se",
            r'<a[^>]+href="((?:https://www\.vinted\.se)?/items/(\d{5,})[^"]*)"[^>]*>(.*?)</a>') or []
    if kind == "leboncoin":
        return _parse_leboncoin(html) or []
    if kind == "finn":                     # recommerce-first + finn fallbacks
        return _parse_finn(html) or []
    if kind == "tori":                     # recommerce-first + tori fallbacks
        return _parse_tori(html) or []
    if kind == "recommerce":               # DBA.dk (same Schibsted platform)
        return _parse_recommerce(html) or []
    if kind == "huuto_api":
        return _parse_huuto_api(html) or []
    if kind == "osta":
        return _ld_or_anchor(
            html, "https://www.osta.ee",
            r'<a[^>]+href="((?:https://www\.osta\.ee)?/[^"]*?-(\d{5,})\.html)"[^>]*>(.*?)</a>') or []
    if kind == "kleinanzeigen":
        return _parse_kleinanzeigen(html) or []
    if kind == "marktplaats":
        return _parse_marktplaats(html) or []
    if kind == "skelbiu":
        return _parse_skelbiu(html) or []
    return []

def _scrub_img_for_link(html_cards, link):
    """The card's own photo for one listing link. Tries a FORWARD-only window
    from the href first (marketplace cards put the <img> inside the anchor,
    i.e. after the href attribute) — the app's wider _img_near_link window
    scans backwards too, which in a dense grid can grab the PREVIOUS card's
    photo; in a photo gallery a neighbour's image is worse than none. Falls
    back to the wide window only when the forward window finds nothing."""
    try:
        path = re.sub(r"^https?://[^/]+", "", link or "").split("?")[0]
        idx = -1
        if len(path) >= 5:
            idx = html_cards.find(path)
        if idx < 0:
            seg = path.rstrip("/").split("/")[-1]
            if len(seg) >= 5:
                idx = html_cards.find(seg)
        if idx >= 0:
            img = _first_image_url(html_cards[idx: idx + 1400])
            if img:
                return img
    except Exception:
        pass
    return _img_near_link(html_cards, link) or ""

def _scrub_price_for_link(html_cards, link, fence=None):
    """Second-chance price for a listing whose parser found none: read the
    price token near the link in the SCRIPT-STRIPPED page.

    v6.7.0, measured on Ferf's SAVED Tradera search page (real markup): a
    card's link appears TWICE (image anchor, then title anchor) and the
    price span sits ~1.9k chars after the FIRST occurrence — far outside
    the old 700-char forward window — while the PREVIOUS card's price sits
    only ~950 chars BEHIND it, so a naive wider/backward window would steal
    the neighbour's price. The fix is a CARD-FENCED forward scan: try each
    occurrence of this link (LAST first — the title anchor is nearest the
    price) and scan forward only as far as the next listing link (`fence` =
    sorted positions of every card link on the page, built once by
    _scrub_rows), capped at 2000 chars. A price can never leak across the
    fence, and a genuinely price-less card stays price-less."""
    try:
        path = re.sub(r"^https?://[^/]+", "", link or "").split("?")[0]
        needle = path if len(path) >= 5 else ""
        occs = ([m.start() for m in re.finditer(re.escape(needle),
                                                html_cards)]
                if needle else [])
        if not occs:
            seg = path.rstrip("/").split("/")[-1]
            if len(seg) >= 5:
                needle = seg
                occs = [m.start() for m in
                        re.finditer(re.escape(seg), html_cards)]
        if not occs:
            return ""
        import bisect
        fence = fence or []
        for occ in reversed(occs):       # title anchor first: nearest price
            start = occ + len(needle)
            j = bisect.bisect_right(fence, start)
            bound = fence[j] if j < len(fence) else start + 2000
            end = min(start + 2000, max(bound, start))
            p = _mp_price_scan(html_cards[start:end])
            if p:
                return p
    except Exception:
        pass
    return ""

def _scrub_rows(kind, html):
    """Normalize parser output into scrub dicts: title, price, url, img.
    The parsers return (title, price, url[, img...]) tuples; when no image was
    captured, the card's own photo is pulled from the page HTML (forward-first
    window; see _scrub_img_for_link)."""
    out, seen = [], set()
    # For the image pass, search a copy with <script> blocks removed: sites
    # embed the SAME listing URLs inside JSON-LD/state scripts, and when that
    # occurrence comes first, the photo-window search lands in the script (no
    # <img> there) instead of on the real card.
    html_cards = re.sub(r"<script\b.*?</script>", " ", html,
                        flags=re.S | re.I)
    try:
        parsed = _scrub_parse(kind, html)
    except Exception as ex:
        # v7.0.2 (B11): the shared JSON-LD parsers raise on odd-but-legal
        # input (a schema.org `url` that is a list, say); the name-search
        # probe wraps them (_generic_probe "probe error"), so does the scrub
        # now — a bad page is a page with no rows, not the end of the night.
        log(f"Photo scrub: {kind} parser error — {type(ex).__name__}: {ex}")
        parsed = []
    # Card fence for the price scan (see _scrub_price_for_link): the sorted
    # positions of EVERY listing link on the page, built once. A card's
    # price search may never cross the next card's link.
    fence = []
    for row in parsed:
        try:
            lp = re.sub(r"^https?://[^/]+", "",
                        str(row[2] or "")).split("?")[0]
            if len(lp) >= 5:
                fence.extend(m.start() for m in
                             re.finditer(re.escape(lp), html_cards))
        except Exception:
            continue
    fence = sorted(set(fence))
    for row in parsed:
        try:
            title, price, link = row[0], row[1], row[2]
        except Exception:
            continue
        title = _sanitize_title(str(title or ""))
        link = str(link or "").strip()
        if not title or not link.startswith("http"):
            continue
        key = _canon_listing_url(link)
        if key in seen:
            continue
        seen.add(key)
        img = str(row[3]).strip() if len(row) > 3 and row[3] else ""
        if not img:
            img = _scrub_img_for_link(html_cards, link)
        price = str(price or "").strip()
        if not price:
            price = _scrub_price_for_link(html_cards, link, fence)
        out.append({"title": title, "price": price,
                    "url": link, "key": key, "img": img})
    return out

def _scrub_conn(db_path=None):
    conn = sqlite3.connect(db_path or paths.DB_PATH, timeout=30)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
    except sqlite3.Error:
        pass
    conn.execute(
        "CREATE TABLE IF NOT EXISTS scrub_listings("
        " url TEXT PRIMARY KEY,"        # canonical listing url (dedupe key)
        " link TEXT,"                    # clickable original url
        " site TEXT, title TEXT, price TEXT, usd REAL,"
        " img_url TEXT, img_file TEXT, query TEXT,"
        " first_seen TEXT, last_seen TEXT)")
    conn.commit()
    return conn

def _scrub_thumb_name(key):
    import hashlib
    return hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:24] + ".jpg"

def _looks_like_image(data):
    """Magic-byte sniff: only store bytes that really are a photo. A CDN
    error/consent page served with HTTP 200 must become a placeholder tile,
    not a broken-image card that lives in the gallery for three weeks."""
    if not data or len(data) < 200:
        return False
    return (data[:2] == b"\xff\xd8"                      # JPEG
            or data[:8] == b"\x89PNG\r\n\x1a\n"          # PNG
            or data[:6] in (b"GIF87a", b"GIF89a")        # GIF
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"))

def _scrub_save_thumb(img_url, dest_path, img_get=None):
    """Download one listing photo and store a small JPEG thumbnail. Best
    effort: any failure returns False and the gallery shows a placeholder
    tile. Chunked, size- AND wall-clock-capped read; magic-byte checked; PIL
    shrink when available, raw image bytes otherwise."""
    try:
        truncated = False
        if img_get is not None:
            data = img_get(img_url)
        else:
            r = requests.get(img_url, timeout=(10, 15), stream=True,
                             headers={"User-Agent": _MP_UA.get(
                                 "User-Agent", "Mozilla/5.0")})
            try:
                if r.status_code != 200:
                    return False
                chunks, total, t0 = [], 0, time.time()
                for chunk in r.iter_content(65536):
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= 400_000 or time.time() - t0 > 25:
                        truncated = True    # the read hit the size/time cap
                        break
                data = b"".join(chunks)
            finally:
                try:
                    r.close()
                except Exception:
                    pass
        if not _looks_like_image(data):
            return False
        try:
            import io
            from PIL import Image as _PILImage
        except ImportError:
            _PILImage = None
        if _PILImage is not None:
            try:
                im = _PILImage.open(io.BytesIO(data))
                im = im.convert("RGB")
                im.thumbnail((320, 320))
                im.save(dest_path, "JPEG", quality=80)
            except Exception:
                # v7.0.2 (B11): a photo that did not decode is NOT stored.
                # Until v7.0.1 the raw (often cap-TRUNCATED, ~450 KB) bytes
                # were written instead and the gallery showed a broken
                # half-image for three weeks; now the row keeps img_file
                # empty, the gallery falls back to the remote URL, and the
                # next sighting retries the download (thumb repair).
                try:
                    if os.path.exists(dest_path):
                        os.remove(dest_path)
                except OSError:
                    pass
                return False
        else:
            if truncated:
                return False               # never keep a half image
            with open(dest_path, "wb") as f:   # no PIL: raw IMAGE bytes
                f.write(data)
        return os.path.exists(dest_path) and os.path.getsize(dest_path) > 0
    except Exception:
        return False

def _scrub_prune(conn, thumbs_dir, now_iso, expire_days=_SCRUB_EXPIRE_DAYS,
                 thumb_cap=_SCRUB_THUMB_CAP):
    """Age out rows not seen for `expire_days` (delete their thumbs too) and
    enforce the thumbnail-count cap, oldest last_seen first."""
    try:
        cutoff = (datetime.datetime.fromisoformat(now_iso)
                  - datetime.timedelta(days=expire_days)).isoformat(
                      timespec="seconds")
        dead = conn.execute(
            "SELECT url, img_file FROM scrub_listings WHERE last_seen < ?",
            (cutoff,)).fetchall()
        for _u, f in dead:
            if f:
                try:
                    os.remove(os.path.join(thumbs_dir, f))
                except OSError:
                    pass
        conn.execute("DELETE FROM scrub_listings WHERE last_seen < ?",
                     (cutoff,))
        conn.commit()
        # v6.9.0/v6.10.0 retro-clean: rows collected before the filters
        # existed leave with their thumbs — junk families AND anything
        # without a lock word (strict mode, per Ferf).
        junk = [(u, f) for u, t, f in conn.execute(
                    "SELECT url, title, img_file FROM scrub_listings")
                if _scrub_classify(str(t or "")) not in ("pad", "lock")]
        for u, f in junk:
            if f:
                try:
                    os.remove(os.path.join(thumbs_dir, f))
                except OSError:
                    pass
            conn.execute("DELETE FROM scrub_listings WHERE url=?", (u,))
        if junk:
            conn.commit()
        # Over the cap, strip 'other'-tier thumbs FIRST (hidden by default
        # anyway), then oldest — so the padlock/lock tiers keep their
        # photos even on a huge gallery (v6.9.1). Two stable sorts: newest
        # first, then pad/lock tiers bubbled to the front; everything past
        # the cap loses its thumbnail (the gallery falls back to the remote
        # photo URL, and a later sweep may re-download).
        rows = conn.execute(
            "SELECT url, img_file, title, last_seen FROM scrub_listings"
            " WHERE img_file != ''").fetchall()
        rows.sort(key=lambda r: str(r[3] or ""), reverse=True)
        rows.sort(key=lambda r: _scrub_classify(str(r[2] or "")) == "other")
        rows = [(r[0], r[1]) for r in rows]
        for _u, f in rows[thumb_cap:]:
            removed = False
            try:
                os.remove(os.path.join(thumbs_dir, f))
                removed = True
            except FileNotFoundError:
                removed = True                 # already gone counts as gone
            except OSError:
                pass                           # locked: retry next prune
            if removed:
                conn.execute(
                    "UPDATE scrub_listings SET img_file='' WHERE url=?",
                    (_u,))
        conn.commit()
        # Orphan sweep: thumbnails on disk that no row references (failed
        # removes from past runs, rows killed mid-write) never count toward
        # the cap, so sweep them against the DB.
        try:
            referenced = {f for (f,) in conn.execute(
                "SELECT img_file FROM scrub_listings WHERE img_file != ''")}
            for fn in os.listdir(thumbs_dir):
                if fn not in referenced:
                    try:
                        os.remove(os.path.join(thumbs_dir, fn))
                    except OSError:
                        pass
        except Exception:
            pass
    except Exception:
        pass

def _scrub_purge_all(db_path=None, thumbs_dir=None):
    """Wipe ALL collected scrub listings and their thumbnails — used when the
    previous gallery has already been VIEWED, so the next run starts fresh
    instead of accumulating forever. Returns (rows_deleted, files_deleted)."""
    rows = files = 0
    try:
        conn = _scrub_conn(db_path)
        try:
            rows = conn.execute(
                "SELECT COUNT(*) FROM scrub_listings").fetchone()[0]
            conn.execute("DELETE FROM scrub_listings")
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    try:
        tdir = thumbs_dir or os.path.join(paths.APP_DIR, "scrub_thumbs")
        if os.path.isdir(tdir):
            for fn in os.listdir(tdir):
                try:
                    os.remove(os.path.join(tdir, fn))
                    files += 1
                except OSError:
                    pass
    except Exception:
        pass
    return rows, files

def _scrub_should_purge(cfg):
    """True when the last finished scrub's gallery has been opened SINCE that
    scrub finished — per Ferf's rule: viewed results are disposable, unviewed
    results are kept. ISO timestamps compare as strings. Pure."""
    try:
        fin = str(cfg.get("scrub_finished_at") or "")
        opened = str(cfg.get("scrub_opened_at") or "")
        return bool(fin) and bool(opened) and opened >= fin
    except Exception:
        return False

def run_photo_scrub(status_cb=lambda s: None, pages_per_query=None,
                    fetch=None, sleep=None, rates=None, db_path=None,
                    thumbs_dir=None, img_get=None, now=None,
                    sites=None, queries=None, purge_first=False):
    """The scrub engine. Walks each site × query up to `pages_per_query`
    pages, politely paced, collecting title/price/url/photo for EVERY listing
    (no name filtering — that is the point), dedupes into scrub_listings,
    downloads thumbnails for NEW rows, converts prices to USD, and prunes
    old rows (the GUI wrapper rewrites the gallery when the run finishes).
    Returns a summary dict. Injectable
    everything, so tests run it entirely offline."""
    import random
    do_sleep = sleep if sleep is not None else time.sleep
    fx = rates if rates is not None else (_usd_rates() or {})
    tdir = thumbs_dir or os.path.join(paths.APP_DIR, "scrub_thumbs")
    os.makedirs(tdir, exist_ok=True)
    now_iso = now or datetime.datetime.now().isoformat(timespec="seconds")
    cap = int(pages_per_query or _SCRUB_PAGE_CAP)
    # Progress-% on every status line (per Ferf, v6.7.1). The total page
    # count is unknowable up front (walks end early when results run out;
    # a blocked site skips its remaining queries), so the honest unit is a
    # (site × query) WALK: percent = walks finished + pages-done/cap inside
    # the current walk, over total walks. Monotonic by construction — an
    # early-ending walk snaps FORWARD to its unit boundary, and a blocked
    # site completes all its remaining units at once.
    _site_list = list(sites or _SCRUB_SITES)
    _prog = {"done": 0.0, "page": 0,
             "total": max(1, sum(len(queries or c.get("queries")
                                     or _SCRUB_QUERIES)
                                 for c in _site_list))}
    _raw_cb = status_cb

    def status_cb(msg, _p=_prog, _cb=_raw_cb):
        pct = int(100 * min(1.0, (_p["done"]
                                  + min(1.0, _p["page"] / max(1, cap)))
                            / _p["total"]))
        _cb(f"{msg} · {pct}%")
    if purge_first:
        pr, pf = _scrub_purge_all(db_path, tdir)
        status_cb(f"Previous gallery was viewed — cleared {pr} old "
                  f"listing(s) and {pf} thumbnail(s); starting fresh.")
    conn = _scrub_conn(db_path)
    summary = {"pages": 0, "seen": 0, "new": 0, "thumbs": 0, "junk": 0,
               "blocked": [], "sites": {}}
    try:
        for cfg in _site_list:
            site = str(cfg.get("site") or "?")
            site_new = 0
            site_priced = 0            # new rows that also got a USD price
            site_blocked = False
            _site_base = _prog["done"]
            _site_units = len(queries or cfg.get("queries")
                              or _SCRUB_QUERIES)
            try:
                # Transport: the injected `fetch` (tests) always wins; otherwise a
                # per-site fetcher — Leboncoin goes through the app's warmed
                # browser-TLS session first (the shipped anti-DataDome pattern),
                # falling back to the standard hardened GET, exactly like the
                # name-search probe does.
                if fetch is not None:
                    site_fetch = fetch
                elif cfg.get("fetch") == "lbc":
                    def site_fetch(u, cb, label):
                        st, txt = _lbc_fetch(u, cb)
                        if st != 200:
                            st, txt = _scrape_get(u, cb, label=label,
                                                  headers=_MP_UA)
                        return st, txt
                else:
                    def site_fetch(u, cb, label):
                        return _scrape_get(u, cb, label=label, headers=_MP_UA)
                # Politeness: pace BEFORE every fetch after the site's first, so
                # candidate probes and query/page transitions are paced too —
                # never two back-to-back hits on the same site.
                _lo, _hi = cfg.get("pace", (6.0, 9.0))
                _nfetch = [0]

                def paced_fetch(u, _lo=_lo, _hi=_hi, _n=_nfetch, _s=site,
                                _f=site_fetch):
                    if _n[0]:
                        do_sleep(_lo + (_hi - _lo) * random.random())
                    _n[0] += 1
                    return _f(u, status_cb, _s)

                for query in (queries or cfg.get("queries") or _SCRUB_QUERIES):
                    if site_blocked:
                        break
                    q = urllib.parse.quote_plus(query)
                    prev_keys = None
                    page_param = None          # locked in once validated on page 2
                    for p in range(1, cap + 1):
                        if p == 1:
                            url = cfg["base"].format(q=q)
                        else:
                            # Page-URL candidates, normalized to FULL templates:
                            # a site-specific whole-URL form (path-embedded pages
                            # like Kleinanzeigen's /s-seite:2/…) or base + an
                            # appended parameter. An EMPTY list (Osta.ee) means
                            # the site has exactly one page per query — the walk
                            # ends cleanly with no candidate fetches at all.
                            if page_param:
                                tmpls = [page_param]
                            elif cfg.get("page_url"):
                                tmpls = [cfg["page_url"]]
                            else:
                                tmpls = [cfg["base"] + pp
                                         for pp in cfg.get("page_params", [])]
                            url = None
                            rows = []
                            for cand in tmpls:
                                u2 = cand.format(q=q, p=p)
                                st2, html2 = paced_fetch(u2)
                                summary["pages"] += 1
                                if st2 in _SCRUB_STOP_STATUSES:
                                    status_cb(f"  {site}: HTTP {st2} — backing "
                                              "off, stopping this site tonight")
                                    summary["blocked"].append(site)
                                    site_blocked = True
                                    break
                                if st2 != 200:
                                    continue
                                rows2 = _scrub_rows(cfg["parser"], html2)
                                keys2 = {r["key"] for r in rows2}
                                # Accept only a MOSTLY-new page: live pages churn,
                                # so "any difference" would lock in a parameter
                                # the server actually ignored (page 1 again with
                                # one new listing). At least half fresh = real
                                # next page; promoted repeats are tolerated.
                                fresh = keys2 - (prev_keys or set())
                                if rows2 and len(fresh) >= max(1, len(keys2) // 2):
                                    page_param, url, rows = cand, u2, rows2
                                    break
                            if site_blocked:
                                break
                            if url is None:
                                # Either the results genuinely ended (an empty or
                                # repeated next page) or no pagination parameter
                                # works — both mean the walk is done.
                                status_cb(f"  {site}: “{query}” ended after "
                                          f"page {p-1}")
                                break
                        if p == 1:
                            st, html = paced_fetch(url)
                            summary["pages"] += 1
                            if st in _SCRUB_STOP_STATUSES:
                                status_cb(f"  {site}: HTTP {st} — backing off, "
                                          "stopping this site tonight")
                                summary["blocked"].append(site)
                                site_blocked = True
                                break
                            if st != 200:
                                status_cb(f"  {site}: HTTP {st} on “{query}” — "
                                          "skipping this query")
                                break
                            rows = _scrub_rows(cfg["parser"], html)
                        if not rows:
                            break
                        keys = {r["key"] for r in rows}
                        if prev_keys is not None and keys == prev_keys:
                            break              # same content again: walk is done
                        prev_keys = keys
                        summary["seen"] += len(rows)
                        # v7.0.2 (A6): TWO passes per page. Pass 1 decides and
                        # downloads thumbnails with NO transaction open; pass 2
                        # writes every row in ONE short transaction. Until
                        # v7.0.1 the first INSERT opened the write transaction
                        # and every later row's thumbnail download (network,
                        # up to 25 s each) ran while it was held — a search
                        # storing its results, "Never show again", a hunt or a
                        # phone job then waited busy_timeout (30 s) and failed
                        # with "database is locked".
                        pending = []          # (kind, params) for pass 2
                        for r in rows:
                            # v6.10.0 (per Ferf: "not even have an option or
                            # save non-locks"): ONLY lock-worded listings are
                            # kept. Junk families AND titles with no lock word
                            # at all never enter the DB, never cost a
                            # thumbnail download.
                            if _scrub_classify(r["title"]) not in ("pad",
                                                                   "lock"):
                                summary["junk"] += 1
                                continue
                            usd = _usd_estimate(r["price"], cfg["currency"], fx)
                            cur = conn.execute(
                                "SELECT img_file FROM scrub_listings WHERE url=?",
                                (r["key"],)).fetchone()
                            if cur is None:
                                img_file = ""
                                if r["img"]:
                                    fn = _scrub_thumb_name(r["key"])
                                    if _scrub_save_thumb(
                                            r["img"], os.path.join(tdir, fn),
                                            img_get=img_get):
                                        img_file = fn
                                        summary["thumbs"] += 1
                                pending.append(("new", (
                                    r["key"], r["url"], site, r["title"],
                                    r["price"], usd, r["img"], img_file, query,
                                    now_iso, now_iso)))
                                summary["new"] += 1
                                site_new += 1
                                if usd is not None:
                                    site_priced += 1
                            else:
                                # v6.9.1 thumb repair: a row seen again whose
                                # thumbnail was cap-stripped (or failed last
                                # time) gets one fresh download attempt.
                                fix = ""
                                if not (cur[0] or "") and r["img"]:
                                    fn = _scrub_thumb_name(r["key"])
                                    if _scrub_save_thumb(
                                            r["img"], os.path.join(tdir, fn),
                                            img_get=img_get):
                                        fix = fn
                                        summary["thumbs"] += 1
                                if fix:
                                    pending.append(("fix", (
                                        now_iso, r["price"], usd, r["img"],
                                        fix, r["key"])))
                                else:
                                    pending.append(("seen", (
                                        now_iso, r["price"], usd, r["key"])))
                        # pass 2: one short write transaction for the whole page
                        for kind, params in pending:
                            if kind == "new":
                                conn.execute(
                                    "INSERT OR REPLACE INTO scrub_listings"
                                    " (url, link, site, title, price, usd,"
                                    "  img_url, img_file, query, first_seen,"
                                    "  last_seen)"
                                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)", params)
                            elif kind == "fix":
                                conn.execute(
                                    "UPDATE scrub_listings SET last_seen=?,"
                                    " price=?, usd=?, img_url=?, img_file=?"
                                    " WHERE url=?", params)
                            else:
                                conn.execute(
                                    "UPDATE scrub_listings SET last_seen=?,"
                                    " price=?, usd=? WHERE url=?", params)
                        conn.commit()
                        _prog["page"] = p
                        status_cb(f"  {site} “{query}” page {p}: {len(rows)} "
                                  f"listings ({summary['new']} new so far)")
                    # one (site × query) walk finished — snap to its boundary
                    _prog["done"] = min(_prog["done"] + 1,
                                        _site_base + _site_units)
                    _prog["page"] = 0
                # site over (or blocked): its remaining walks count done too
                _prog["done"] = _site_base + _site_units
                _prog["page"] = 0
                # per-site health record: new rows + how many of them carried a
                # convertible price — the done-message prints this so a parser
                # that stops finding prices is VISIBLE, not silent (canary rule)
                summary["sites"][site] = {"new": site_new, "priced": site_priced}
            except Exception as ex:
                # v7.0.2 (B11): one site's parser or page blowing up must not
                # end the whole sweep (it used to: the remaining sites were
                # skipped, no prune, no gallery rewrite, and the night still
                # counted as done). Record it and move on to the next site.
                try:
                    status_cb(f"  {site}: stopped — {type(ex).__name__}: {ex}")
                except Exception:
                    pass
                summary["sites"][site] = {"new": site_new, "priced": site_priced,
                                          "error": f"{type(ex).__name__}: {ex}"}
                try:
                    conn.rollback()
                except Exception:
                    pass
                _prog["done"] = _site_base + _site_units
                _prog["page"] = 0
    finally:
        # prune ALWAYS runs (v7.0.2) — even after an unexpected error above
        # the expired rows/thumbnails and orphans are still cleaned up
        try:
            _scrub_prune(conn, tdir, now_iso)
        except Exception as ex:
            try:
                status_cb(f"  prune skipped — {type(ex).__name__}: {ex}")
            except Exception:
                pass
        try:
            conn.close()
        except Exception:
            pass
    return summary

def write_scrub_gallery(db_path=None, out_path=None, now=None,
                        expire_days=_SCRUB_EXPIRE_DAYS):
    """Rewrite the self-contained HTML photo gallery from scrub_listings.
    Grid of thumbnail cards — USD price under each, site + age badges, click
    anywhere on a card to open the listing. 'New in the last 24h' section
    first. Hiding a card is per-browser (localStorage), guarded so file://
    quirks can never break the page. Returns the path written."""
    now_dt = (datetime.datetime.fromisoformat(now) if now
              else datetime.datetime.now())
    path = out_path or os.path.join(paths.APP_DIR, "scrub_gallery.html")
    conn = _scrub_conn(db_path)
    try:
        rows = conn.execute(
            "SELECT url, link, site, title, price, usd, img_file, first_seen,"
            " last_seen, img_url FROM scrub_listings"
            " ORDER BY first_seen DESC"
        ).fetchall()
    finally:
        try:
            conn.close()
        except Exception:
            pass

    def esc(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    def age_days(iso):
        try:
            return (now_dt - datetime.datetime.fromisoformat(iso)).days
        except Exception:
            return 0

    fresh_cut = (now_dt - datetime.timedelta(hours=24)).isoformat(
        timespec="seconds")
    live = [r for r in rows if age_days(r[8]) <= expire_days]
    # v6.10.0 strict mode (per Ferf): ONLY lock-worded listings exist here.
    # Anything else that predates the collection-time filter is not
    # rendered at all (the next prune deletes it for real).
    tier = {r[0]: _scrub_classify(str(r[3] or "")) for r in live}
    live = [r for r in live if tier[r[0]] in ("pad", "lock")]
    n_pad = sum(1 for r in live if tier[r[0]] == "pad")
    n_lock = sum(1 for r in live if tier[r[0]] == "lock")
    new_rows = [r for r in live if str(r[7] or "") >= fresh_cut]
    old_rows = [r for r in live if str(r[7] or "") < fresh_cut]

    def card(r):
        url, link, site, title, price, usd, img_file, first_seen, _ls, \
            img_url = r
        # NULL-tolerant: rows only ever come from our own inserts (always
        # strings), but a foreign INSERT into the shared DB must degrade to
        # blanks, not a "None" caption or a crashed gallery.
        link, site = str(link or ""), str(site or "")
        title, price = str(title or ""), str(price or "")
        img_file, first_seen = str(img_file or ""), str(first_seen or "")
        img_url = str(img_url or "")
        usd_txt = f"${usd:,.2f}" if isinstance(usd, (int, float)) else "?"
        # v6.9.1: no local thumbnail (cap-stripped, or the download failed)
        # but the listing's own photo URL is known → show it straight from
        # the site's CDN, so a card is never blank while a photo exists.
        if img_file:
            img_html = (f'<img loading="lazy" '
                        f'src="scrub_thumbs/{esc(img_file)}" alt="">')
        elif img_url.startswith("http"):
            img_html = f'<img loading="lazy" src="{esc(img_url)}" alt="">'
        else:
            img_html = '<div class="noimg">🔒</div>'
        days = age_days(first_seen)
        age = "today" if days <= 0 else (f"{days}d ago")
        cls = tier.get(url) or _scrub_classify(title)
        return (f'<a class="card c-{cls}" data-k="{esc(url)}" '
                f'href="{esc(link)}" '
                f'target="_blank" rel="noopener">{img_html}'
                f'<div class="p">{usd_txt}<span class="raw"> · '
                f'{esc(price) or "no price"}</span></div>'
                f'<div class="t" title="{esc(title)}">{esc(title)}</div>'
                f'<div class="m">{esc(site)} · {age}'
                f'<button class="hide" title="Hide this listing">✕</button>'
                f'</div></a>')

    def section(title, rs):
        if not rs:
            return ""
        return (f'<h2>{esc(title)} ({len(rs)})</h2><div class="grid">'
                + "".join(card(r) for r in rs) + "</div>")

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lock Hunter — Photo Scrub</title>
<style>
:root{{--bg:#161a1e;--panel:#1e2429;--text:#eceef0;--mute:#969ea6;
--accent:#e0a231;--line:#39424b;--deal:#3fb950}}
body{{margin:0;padding:18px;background:var(--bg);color:var(--text);
font:14px/1.4 "Segoe UI",system-ui,sans-serif}}
h1{{font-size:19px;margin:0 0 2px}} h1 span{{color:var(--accent)}}
.sub{{color:var(--mute);font-size:12px;margin-bottom:14px}}
h2{{font-size:14px;color:var(--accent);margin:18px 0 8px;
border-bottom:1px solid var(--line);padding-bottom:5px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));
gap:10px}}
.card{{display:block;background:var(--panel);border:1px solid var(--line);
border-radius:10px;overflow:hidden;text-decoration:none;color:var(--text)}}
.card:hover{{border-color:var(--accent)}}
.card img,.noimg{{width:100%;height:150px;object-fit:cover;display:block;
background:#0f1317}}
.noimg{{display:flex;align-items:center;justify-content:center;font-size:40px;
opacity:.35}}
.p{{padding:7px 9px 0;font-weight:650;color:var(--deal);font-size:14px}}
.p .raw{{color:var(--mute);font-weight:400;font-size:11px}}
.t{{padding:2px 9px 0;font-size:12px;color:var(--text);white-space:nowrap;
overflow:hidden;text-overflow:ellipsis}}
.m{{padding:3px 9px 8px;font-size:11px;color:var(--mute);display:flex;
align-items:center;justify-content:space-between}}
.hide{{background:none;border:none;color:var(--mute);cursor:pointer;
font-size:12px;padding:0 2px}} .hide:hover{{color:#f2545b}}
.hidden-card{{display:none}}
.showhid .hidden-card{{display:block;opacity:.45}}
#bar{{display:flex;gap:14px;align-items:center;margin-bottom:4px}}
#tog{{background:var(--panel);color:var(--mute);border:1px solid var(--line);
border-radius:7px;padding:4px 10px;cursor:pointer;font-size:12px}}
#tiers{{display:flex;gap:8px;margin:0 0 12px;flex-wrap:wrap}}
.tbtn{{background:var(--panel);color:var(--mute);border:1px solid
 var(--line);border-radius:7px;padding:5px 12px;cursor:pointer;
font-size:12px}}
.tbtn.on{{color:var(--accent);border-color:var(--accent);font-weight:600}}
body.mode-pad .card:not(.c-pad){{display:none}}
body.mode-lock .card.c-other{{display:none}}
</style></head><body class="mode-lock">
<div id="bar"><h1>Lock <span>Hunter</span> — photo scrub</h1>
<button id="tog">Show hidden (<span id="hn">0</span>)</button></div>
<div class="sub">{len(live)} listings · generated
 {esc(now_dt.isoformat(timespec="minutes"))} · click a photo to open the
 listing · ✕ hides a card (this browser only)</div>
<div id="tiers">
<button class="tbtn" data-m="pad">Padlocks only ({n_pad})</button>
<button class="tbtn on" data-m="lock">All locks ({n_pad + n_lock})</button>
</div>
{section("New in the last 24 hours", new_rows)}
{section("Everything else", old_rows)}
<script>
(function(){{
  var KEY="lh_scrub_hidden", hid={{}};
  try{{hid=JSON.parse(localStorage.getItem(KEY)||"{{}}")||{{}};}}catch(e){{}}
  function save(){{try{{localStorage.setItem(KEY,JSON.stringify(hid));}}
    catch(e){{}}}}
  function apply(){{
    var n=0;
    document.querySelectorAll(".card").forEach(function(c){{
      var h=!!hid[c.dataset.k];
      c.classList.toggle("hidden-card",h); if(h)n++;
    }});
    var e=document.getElementById("hn"); if(e)e.textContent=n;
  }}
  document.body.addEventListener("click",function(ev){{
    var b=ev.target.closest(".hide"); if(!b)return;
    ev.preventDefault(); ev.stopPropagation();
    var c=b.closest(".card"); if(!c)return;
    if(hid[c.dataset.k])delete hid[c.dataset.k]; else hid[c.dataset.k]=1;
    save(); apply();
  }});
  var t=document.getElementById("tog");
  if(t)t.onclick=function(){{document.body.classList.toggle("showhid");}};
  document.querySelectorAll(".tbtn").forEach(function(b){{
    b.onclick=function(){{
      document.body.classList.remove("mode-pad","mode-lock","mode-all");
      document.body.classList.add("mode-"+b.dataset.m);
      document.querySelectorAll(".tbtn").forEach(function(x){{
        x.classList.toggle("on",x===b);
      }});
    }};
  }});
  apply();
}})();
</script></body></html>"""
    # Atomic write (temp + os.replace), matching the app's file discipline:
    # the browser must never see a torn half-gallery, and the app's hard
    # os._exit shutdown must never leave one.
    # pid + thread id (v7.0.2): the scrub worker's end-of-run rewrite and a
    # click on "Open gallery" (UI thread) can run at the same moment
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(html)
        os.replace(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
    return path

def _valid_scrub_time(s):
    """True for a valid 24h 'HH:MM'."""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(s or "").strip())
    return m is not None

def scrub_due(now_dt, cfg):
    """True when the nightly scrub should fire: enabled, a valid HH:MM, the
    current time is within TEN MINUTES after it (a modal dialog left open, or
    any UI stall spanning the exact minute, must delay the run — not skip the
    whole night), and it hasn't already run today. Pure — trivially
    testable."""
    try:
        if not cfg.get("scrub_nightly"):
            return False
        t = str(cfg.get("scrub_time") or "").strip()
        if not _valid_scrub_time(t):
            return False
        hh, mm = t.split(":")
        sched = now_dt.replace(hour=int(hh), minute=int(mm),
                               second=0, microsecond=0)
        # v7.0.2 (B11): on the spring-forward night the scheduled wall time
        # may not exist (02:30 when the clock jumps 02:00 -> 03:00): the
        # 10-minute window was never entered and the night was skipped.
        # Round-trip through the epoch — the platform normalises a missing
        # local time to the one that does exist (03:30) — and use that.
        try:
            real = datetime.datetime.fromtimestamp(sched.timestamp())
            if real.tzinfo is None and real != sched:
                sched = real
        except (OverflowError, OSError, ValueError):
            pass
        if not (sched <= now_dt < sched + datetime.timedelta(minutes=10)):
            return False
        return str(cfg.get("scrub_last_date") or "") != \
            now_dt.date().isoformat()
    except Exception:
        return False
