"""Comprehensive test harness for lock_hunter.py — exercises pure/testable
functions for correctness AND robustness (every parser fed empty/garbage input
to prove it never raises). Network + GUI paths are reviewed separately."""
import sys, os, types, inspect, sqlite3, tempfile, traceback

import io
import _source
import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

PASS = 0
FAIL = []
def chk(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f"{name} {detail}".strip())
        print(f"  FAIL: {name} {detail}")

# ---------------------------------------------------------------- version logic
# A hard-coded version pin goes stale the moment anyone ships, and this one
# had: it still read 6.1.1 against a 7.0.3 build, so the one check meant to
# catch version drift was itself the drift. Assert the invariants that
# actually matter and cannot go stale.
import re as _vre
_vsrc = open(os.path.join(_bootstrap.REPO_ROOT, "lockhunter", "version.py"),
             encoding="utf-8").read()
chk("VERSION is a plain x.y.z string", bool(_vre.fullmatch(r"\d+\.\d+\.\d+", lh.VERSION)),
    repr(lh.VERSION))
# package_release.bat reads the version with: findstr /b /c:"VERSION = "
_vlines = [l for l in _vsrc.splitlines() if l.startswith("VERSION = ")]
chk("exactly one line of lockhunter/version.py starts with 'VERSION = '",
    len(_vlines) == 1, str(_vlines))
chk("…and it is the version the module reports",
    _vlines and _vlines[0].split("=", 1)[1].strip().strip('"') == lh.VERSION,
    str(_vlines[:1]) + " vs " + lh.VERSION)
_readme = open(os.path.join(_bootstrap.REPO_ROOT, "README.txt"), encoding="utf-8").read()
chk("README.txt states the same version", ("v" + lh.VERSION) in _readme, lh.VERSION)
chk("_version_tuple basic", lh._version_tuple("5.0.4") == (5, 0, 4))
chk("_version_tuple v-prefix", lh._version_tuple("v5.0.4") == (5, 0, 4))
chk("_version_tuple compare", lh._version_tuple("5.0.10") > lh._version_tuple("5.0.9"))
chk("bump_version x.N.9->x.(N+1).1", lh.bump_version("3.2.9") == "3.3.1")
chk("bump_version x.9.9->(x+1).1.1", lh.bump_version("3.9.9") == "4.1.1")
chk("bump_version normal", lh.bump_version("5.0.4") == "5.0.5")
# NOTE: find_latest_version() parses the GitHub tag with its own boundary-free
# regex (verified separately); _latest_from_text is for scraping free text and
# is currently unused. Test its documented "LockHunter V#.#.#" form:
chk("_latest_from_text lockhunter form", lh._latest_from_text("LockHunter V5.1.2")[0] == "5.1.2")
chk("find_latest_version tag regex", __import__('re').search(r"(\d+\.\d+\.\d+)", "v5.1.2").group(1) == "5.1.2")

# ---------------------------------------------------------------- fold / tokens
chk("_fold accents", lh._fold("Sémag") == "semag")
chk("_fold scandi ø", lh._fold("nøkkel") == "nokkel")
chk("_fold polish ł", lh._fold("kłódka") == "klodka")
chk("_fold empty", lh._fold(None) == "")
chk("_lock_tokens drops single chars", "a" not in lh._lock_tokens("a Abloy PL341"))
chk("_lock_tokens size glue", "8345" in lh._lock_tokens("Mul-T-Lock 83/45"))
chk("_match_tokens all present", lh._match_tokens("Abloy PL341 padlock", ["abloy", "pl341"]))
chk("_match_tokens missing fails", not lh._match_tokens("Abloy padlock", ["abloy", "pl341"]))
chk("_match_tokens empty title", not lh._match_tokens("", ["abloy"]))
chk("_match_tokens empty tokens", not lh._match_tokens("Abloy", []))
# single-char MODEL designators are kept (digits always, uppercase letters);
# short tokens match on word boundaries — the "Kaba 8 shows every Kaba" fix
chk("_lock_tokens keeps digit model", "8" in lh._lock_tokens("Kaba 8"))
chk("_lock_tokens keeps uppercase model letter", "z" in lh._lock_tokens("GOAL Z"))
chk("_lock_tokens still drops lowercase article", "a" not in lh._lock_tokens("a Abloy PL341"))
chk("Kaba 8 rejects Kaba Ace", not lh._match_tokens("Kaba Ace (13 pins)", lh._lock_tokens("Kaba 8")))
chk("Kaba 8 accepts Kaba 8", lh._match_tokens("Kaba 8 Zylinder", lh._lock_tokens("Kaba 8")))
chk("GOAL Z rejects GOAL S", not lh._match_tokens("GOAL S (5 pins)", lh._lock_tokens("GOAL Z")))
chk("GOAL Z rejects Zylinder-substring", not lh._match_tokens("Goal Zylinder", lh._lock_tokens("GOAL Z")))
chk("short token needs word boundary", not lh._match_tokens("Abloy 2010 catalogue", lh._lock_tokens("Abloy 10")))
# size-gluing in the TITLE must not hide a genuine short-token match
chk("Kaba 8 survives '8 x 22mm' size-glue", lh._match_tokens("Kaba 8 x 22mm Zylinder", lh._lock_tokens("Kaba 8")))
chk("ABUS 85 matches '85/50' size form", lh._match_tokens("ABUS 85/50 Vorhangschloss", lh._lock_tokens("ABUS 85")))
# a name must not match only as the HEAD OF A PART NUMBER: searching "FUG"
# was returning 51 Land Rover tailgate actuators (part FUG500010)
def _tokmatch(name, title):
    return any(lh._match_tokens(title, lh._lock_tokens(c))
               for c in lh._search_terms(name))
chk("FUG does not match part FUG500010",
    not _tokmatch("FUG", "FUG500010 Rear Door Tailgate Lock Actuator for Land Rover"))
chk("Mul-T-Lock Classic does not match Motul MTL104510 oil",
    not _tokmatch("Mul-T-Lock Classic", "Motul USA MTL104510 Classic Oil SAE 50 2 Liter"))
chk("Mul-T-Lock Classic does not match New Balance MTL574WW",
    not _tokmatch("Mul-T-Lock Classic", "New Balance Men's MTL574WW Breathe Classic Running Shoes"))
# …but a lock written COMPACTLY is still the same lock
chk("Mul-T-Lock 400 still matches 'MTL400'",
    _tokmatch("Mul-T-Lock 400", "Цилиндр мультилок дедболт MTL400 в Видном"))
chk("a real FUG listing still matches", _tokmatch("FUG", "FUG padlock brass"))
chk("MTL alias still matches a spaced model", _tokmatch("Mul-T-Lock C10", "MTL C10 cylinder"))
# Swedish 'lås' folds to 'las' — same as Spanish 'las' and half of 'Las Vegas'
chk("Swedish las needs a Nordic co-word",
    lh._has_lock_context("Gammalt las med nyckel"))
chk("Spanish 'las' is not a lock",
    not lh._has_lock_context("Vestido camisero rosa talla L Dejo las medidas"))
chk("'Las Vegas' is not a lock",
    not lh._has_lock_context("Las Vegas Raiders Custom Matte Black Eclipse Mini Football Helmet"))
# explicitly requested, plus the automotive family behind it
for _t in ("FUG500010 Trunk Lock Actuator Replacement for Land Rover LR4",
           "LAND ROVER DISCOVERY 3 4 TAILGATE LOCK ACTUATOR CONTROL",
           "Liftgate-Lock Actuator FUG500010 Fit Land Rover 10-16 LR4"):
    chk(f"land rover rejected: {_t[:34]}", not lh._has_lock_context(_t))
# non-Latin text must not glue words together when folded
chk("CJK title folds with word breaks, not glued",
    lh._fold("ALPHA、南京錠、No.1000") == "alpha no.1000")
chk("accents still fold to one word", lh._fold("Sémag") == "semag")
# ---- "parts only": loose pins/wafers/springs are not locks. Must NOT touch
# pin COUNTS, which is how locks are normally described.
_PARTS = [
    "10 Medeco Security Locks TP-F53-5Q Medeco3/Medeco Biaxial Broached Bottom Pins",
    "10 Medeco Security Locks TP-F50-1B Medeco3/Biaxial Bottom Pins (.025\" increment)",
    "25 NEW Medeco Locks TP-F50-1W Medeco3/Biaxial Master Wafers (.025 increment)",
    "MEDECO SECURITY LOCKS INC TPF906K MEDECO BIAXIAL MASTER TOP PIN FORE",
    "MEDECO SECURITY LOCKS INC TP-F50-2Q BIAXIAL BOTTOM PINS (BAGS OF 100)",
    "Medeco Security Locks Biaxial/M3 60 Series Bottom Pins, Pack of 25",
    "Medeco Biaxial Mini Pinning Kit Complete Rekeying Kit Locksport Locksmith",
    "Lot of spool pins and serrated pins", "Top springs pack of 100",
    "Abus Kernstifte Satz 100 Stuck",
]
for _t in _PARTS:
    chk(f"parts-only hidden: {_t[:40]}", lh._is_parts_only(_t))
_NOT_PARTS = [
    # pin COUNTS describe locks — these must all survive
    "Medeco - 20T200S1 - M3 Biaxial - 6-Pin - Cal Royal (KIK) Key-in-Knob Cylinder",
    "Medeco Original, Biaxial, M3 (>= 6 pin with >= 4 key pins with false gates)",
    "Abloy Protec2 6 pin padlock", "Schlage deadbolt 5 pins",
    "Mul-T-Lock cylinder 6 pins with keys",
    # a lock that merely mentions parts is still a lock
    "Medeco Biaxial cylinder with spare bottom pins",
    "ABUS padlock + pinning kit included",
    "Medeco Deadbolt Lock Biaxial. For Parts.",
    # real locks from the same search
    "Medeco Biaxial High Security Mortise Lock Cylinder 2 1/2'' - G3 Keyway",
    "Medeco Biaxial Double Cylinder Deadbolt w/ 2 Keys - 11C624",
    "NEW Medeco G3 Biaxial KIK Lock Cylinder with 2 Keys",
    "MEDECO BIAXIAL3 10T0400H UNASSEMBLED RIM CYL",
    "Wafer lock vintage brass",
]
for _t in _NOT_PARTS:
    chk(f"real lock kept: {_t[:40]}", not lh._is_parts_only(_t))
chk("parts filter rides with 'Lock results only' (history gate too)",
    not lh._looks_like_lock_listing(
        "Medeco Biaxial",
        "10 Medeco Security Locks TP-F53-5Q Medeco3/Medeco Biaxial Broached Bottom Pins",
        "eBay"))
chk("…but a Bazaar row is still always kept",
    lh._looks_like_lock_listing("Medeco Biaxial",
                                "Medeco Original, Biaxial, M3 (>= 5 pins)",
                                "LPU Lock Bazaar"))
chk("glossary compound german", "profile cylinder" in lh._glossed_title("Profilzylinder C42"))
chk("glossary japanese", "padlock" in lh._glossed_title("南京錠 中古"))
g = lh._glossed_title("挂锁 黄铜 钥匙")
chk("glossary chinese dedupes padlock/lock", "padlock" in g and ", lock" not in g, f"got {g!r}")

# aliases
for alias, canon_expected in [("Mul-T-Lock C10", "mtl"), ("MTL C10", "mtl")]:
    toks = lh._lock_tokens(alias)
    chk(f"alias canon {alias}", canon_expected in toks, f"got {toks}")
chk("alias variants MTL", any("mtl" in v or "mult" in v for v in lh._alias_variants("Mul-T-Lock C10")))

# An alias only counts when it stands alone. Every case below was generated
# for real by a live batch hunt before v7.0.4: 'kaba' matched inside 'Dekaba'
# and the app searched eBay for "dedormakaba guard"; the two-letter 'zi'
# (Zeiss Ikon) matched inside any name containing those letters.
for name, forbidden in [
        ("Dekaba Guard", "dormakaba"),
        ("Mauer Red Line G / Dekaba Guard", "dormakaba"),
        ("Zieher 5", "zeiss"),
        ("Ezio", "zeiss"),
        ("Vizio Bar", "zeiss"),
        ("Passa 100", "assaabloy"),
        ("Burglar Buster", "wachter"),
        ("Protec 20", "abloy"),          # 'protec 2' must not match 'protec 20'
]:
    got = lh._alias_variants(name)
    chk(f"alias needs a word boundary: {name}",
        not any(forbidden in v for v in got), f"got {got}")

# the real brands still expand
for name, wanted in [("Kaba 8", "dormakaba"), ("S&G 8077", "sargent greenleaf"),
                     ("CAWI 2870", "wittkopp"), ("ASSA 600", "assa abloy"),
                     ("Burg-Wachter 500", "waechter"),
                     ("Zeiss Ikon N", "zi ikon")]:
    got = lh._alias_variants(name)
    chk(f"alias still expands: {name}", any(wanted in v for v in got), f"got {got}")

# _ALIAS_INDEX is built from sets, so an unsorted walk gives a different four
# variants every launch. The s&g group has 6 members and the burg group 7,
# both over the cap of 4 — so that is the group that actually drifted.
chk("alias variants are deterministic",
    all(lh._alias_variants("S&G 8077") == lh._alias_variants("S&G 8077")
        for _ in range(3)))
chk("alias variants keep the long spellings when the group overflows",
    lh._alias_variants("S&G 8077")[0].startswith("sargent"),
    f"got {lh._alias_variants('S&G 8077')}")

# --------------------------------------------- eBay's no-result substitute grid
# eBay never returns an empty search page: a query it cannot match comes back
# as a full grid of substitutes under a "0 results" / "results matching fewer
# words" banner, every one with a real /itm/ link. Parsing those was the source
# of parsed=120 on locks eBay does not stock, and of the junk that buried the
# short-name searches ('Bond', 'Eclipse', 'Segal') in the live logs.
def _ebay_card(iid, title, price="US $10.00"):
    return ('<li class="s-item s-item__pl-on-bottom">'
            '<a href="https://www.ebay.com/itm/%s">'
            '<div class="s-item__title">%s</div>'
            '<span class="s-item__price">%s</span></a></li>' % (iid, title, price))

_real = _ebay_card("111111111111", "Abloy PL 350 padlock")
_subs = "".join(_ebay_card("22222222222%d" % i, "Unrelated brass padlock %d" % i)
                for i in range(9))

# 1. a page whose count heading says zero: everything on it is a substitute
for heading in ('<h1 class="srp-controls__count-heading">'
                '<span class="BOLD">0</span> results for lock</h1>',
                '<h1 class="srp-controls__count-heading">0 Ergebnisse</h1>',
                '<h1 class="srp-controls__count-heading">&nbsp;0 r\u00e9sultats</h1>'):
    page = "<html>" + heading + _subs + "</html>"
    chk("eBay zero-result page parses to nothing (%s)" % heading[42:60],
        lh._parse_ebay_search(page) == [], "got %d" % len(lh._parse_ebay_search(page)))
    chk("eBay zero-result reason is logged (%s)" % heading[42:60],
        lh._parse_ebay_search_diag(page)[1] == "zero-results")

# a real count must never be read as zero
for heading in ('<h1 class="srp-controls__count-heading">10 results</h1>',
                '<h1 class="srp-controls__count-heading">1.234 Ergebnisse</h1>',
                '<h1 class="srp-controls__count-heading">0.0 nonsense</h1>'):
    chk("eBay real count is not zero (%s)" % heading[42:58],
        not lh._ebay_zero_results("<html>" + heading + _subs + "</html>"))

# 2. genuine hits ABOVE the marker survive; the substitute grid below is cut
for marker in ('<div class="srp-river-answer srp-river-answer--REWRITE_START">',
               '<div class="srp-river-answer srp-river-answer--NULL_SEARCH">',
               '<div class="srp-save-null-search__heading">'):
    page = "<html>" + _real + marker + _subs + "</html>"
    got = lh._parse_ebay_search(page)
    chk("eBay substitute grid cut at %s" % marker[38:60],
        len(got) == 1 and got[0][0] == "Abloy PL 350 padlock", "got %r" % (got,))
    chk("eBay cut is reported at %s" % marker[38:60],
        lh._parse_ebay_search_diag(page)[1].startswith("cut@"),
        lh._parse_ebay_search_diag(page)[1])

# 3. a healthy page is untouched — the cut must not cost a single real listing
_healthy = "<html>" + _real + _subs + "</html>"
chk("eBay healthy page keeps every card",
    len(lh._parse_ebay_search(_healthy)) == 10,
    "got %d" % len(lh._parse_ebay_search(_healthy)))
chk("eBay healthy page reports no cut",
    lh._parse_ebay_search_diag(_healthy)[1] == "")
chk("eBay cut helper is a no-op without a marker",
    lh._ebay_cut_rewrite(_healthy) == (_healthy, ""))
chk("eBay parsers survive empty input",
    lh._parse_ebay_search("") == [] and lh._parse_ebay_search(None) == []
    and lh._ebay_zero_results(None) is False)

# ---------------------------------------------------------------- price parsing
price_cases = [
    ("8,5", "EUR", 8.5), ("12,5", "EUR", 12.5), ("10,50", "EUR", 10.5),
    ("1,234", "EUR", 1234.0), ("1.234,56", "EUR", 1234.56),
    ("1,234.56", "USD", 1234.56), ("40", "USD", 40.0), ("1.234", "EUR", 1234.0),
    ("US $40.00", "", 40.0), ("€ 10.00", "", 10.0), ("1.234.567", "EUR", 1234567.0),
    ("", "", None), ("no price here", "", None),
]
for p, c, exp in price_cases:
    got = lh._parse_price(p, c)[0]
    ok = (got is None and exp is None) or (got is not None and exp is not None and abs(got - exp) < 1e-6)
    chk(f"_parse_price {p!r}/{c!r}", ok, f"got {got} exp {exp}")

# ---------------------------------------------------------------- belt / rarity
chk("_belt_rank order", lh._belt_rank("White") < lh._belt_rank("Black"))
chk("_canonical_belt Black3->Black", lh._canonical_belt("Black 3") == "Black")
# v8.0.4 recalibrated bands over owned-only ownCount: 0-1=5, 2-8=4, 9-20=3,
# 21-50=2, 51+=1 ("Extremely Rare" kept an exclusive slice). Both sides pinned.
chk("_rarity_stars extremely rare (<=1)",
    lh._rarity_stars(0).count("★") == 5 and lh._rarity_stars(1).count("★") == 5)
chk("_rarity_stars very rare (2-8)",
    lh._rarity_stars(2).count("★") == 4 and lh._rarity_stars(8).count("★") == 4)
chk("_rarity_stars rare (9-20)",
    lh._rarity_stars(9).count("★") == 3 and lh._rarity_stars(20).count("★") == 3)
chk("_rarity_stars common (21-50)",
    lh._rarity_stars(21).count("★") == 2 and lh._rarity_stars(50).count("★") == 2)
chk("_rarity_stars very common (51+)", lh._rarity_stars(100).count("★") == 1)
# _rarity_stars(None): documented as "absent from stats = 0 owners = 5 stars"
chk("_rarity_stars None => 5 stars (documented: absent=0 owners=rarest)", lh._rarity_stars(None).count("★") == 5)
chk("_rarity_level matches star count", lh._rarity_level(7) == 4 and lh._rarity_level(None) == 5)
chk("_disp_belt uses full", lh._disp_belt("Black", "Black 3") == "Black 3")

# ---------------------------------------------------------------- lock context
chk("has_lock_context padlock", lh._has_lock_context("brass padlock"))
chk("has_lock_context german schloss", lh._has_lock_context("Vorhängeschloss Messing"))
chk("has_lock_context no for sunglasses", not lh._has_lock_context("solar eclipse sunglasses"))
# precision rework: substring false-positives are junk, compounds still pass
_CTX_JUNK = [
    "Olaplex Bond Smoother No.6 Vegan Color-Safe",           # ad-copy 'safe'
    "Bond It Silicone Sealant Aquarium Safe",
    "JAMES BOND FILMPOSTER KINOPLAKAT",                      # 'lakat' in plakat
    "Vintage filmplakat James Bond Octopussy",
    "KAI Messerset Eiche Messerblock selten",                # 'lock' in block
    "Hands-On IoT Solutions with Blockchain - Santos",
    "CHARLY Santos Laguna Colourblock Track Jacket",
    "Cartier Key Chain Santos Keyring Plane Motif",          # key accessory
    "Cartier Santos klocklänkar i stål",                     # 'lock' in klock
    "Metal RFID Blocking Wallet Credit Card Holder",
    "Wire Metal Mesh Blocks Rat",
    "Metric Hex Lock Locking Nut Zinc",                      # hardware junk
    "Steel Metal Zip Ties Self Locking",
    "2PCS Guitar Strap Locks Metal Fastener",
    "Keyring Silver Split Ring Metal Key Fob",
    "Metal Tube Toothpaste Squeezer Keys",
    "LEGO 9441 Ninjago Mieczocykl klocki",                   # 'lock' in klocki
]
for _t in _CTX_JUNK:
    chk(f"ctx junk rejected: {_t[:38]}", not lh._has_lock_context(_t))
for _t in [
    "filmplakatok Bond 007",                     # plural posters (HU)
    "Porte-clés Cartier Santos",                 # accessories, any language
    "Schlüsselanhänger ABUS Werbung",
    "Sleutelhanger leer bruin", "Nyckelring i silver",
    "Fallout Vault Boy figurine", "Pole vault crossbar",
]:
    chk(f"ctx junk rejected: {_t[:38]}", not lh._has_lock_context(_t))
_CTX_REAL = [
    "Kaba 8 Zylinder gebraucht", "Türschloss antik Messing",
    "Zylinderschloss BKS mit Schlüssel", "Ancienne serrure de porte",
    "Antiek hangslot met sleutel", "Vanha riippulukko avaimella",
    "munalukko 2 avainta", "ASSA hänglås med nycklar",
    "Kłódka GERDA z kluczami", "Régi függőlakat kulccsal",   # HU compound
    "Candado antiguo de bronce", "Mottura serratura 52.571",
    "Yale night latch complete with keys",
    "Key Safe Wall Mounted Metal Key Lock Box 4 Digit",      # safe phrase
    "Vintage door lock with original key",
    # declined forms must still read as locks
    "Régi lakatok kulcsokkal", "Lacate vechi de colectie",
    "Verrous anciens en laiton", "Antique latches and locksets",
    # a real lock WITH an accessory word still passes
    "ABUS Vorhängeschloss mit Schlüsselanhänger",
    "Padlock with keyring included",
    "Bank vault door lock antique",
]
for _t in _CTX_REAL:
    chk(f"ctx real kept: {_t[:38]}", lh._has_lock_context(_t))
# CSS-junk stripping (Jófogás leaks emotion CSS into anchor text)
chk("css-only title strips to empty",
    lh._strip_css_junk(".css-1dr3k5d{display:-webkit-box;display:-ms-flexbox}") == "")
chk("brace-less css remnant stripped",
    lh._strip_css_junk("2 67 990 Ft .css-1z1194") == "2 67 990 Ft")
chk("nested @media braces fully cleaned",
    lh._strip_css_junk(".css-x{a:b;@media screen{c:d}} Zár") == "Zár")
chk("css suffix stripped, real title kept",
    lh._strip_css_junk("Seiko MOD Santos 38mm .css-1z1194{overflow:hidden}") == "Seiko MOD Santos 38mm")
chk("css prefix stripped",
    lh._strip_css_junk(".css-abc{x:y} Fém lakat kulccsal") == "Fém lakat kulccsal")
chk("normal title untouched", lh._strip_css_junk("Abus 85/40 padlock") == "Abus 85/40 padlock")
chk("sanitize drops css-only titles", lh._sanitize_title(".css-1x{display:-webkit-box}") == "")

# ---- wrong-product-category veto (measured against a real 1588-row export:
# removes 87% of the user-marked junk, costs 0 genuine locks)
_WRONG_CAT = [
    # firearms rail accessories — "M-LOK"/"Mlock" and counted rail slots
    "M-Lock Rail Section 1913 Picatinny Rail 3,5,7,9,11,13 Slots MLOCK Rail",
    "3Slot Key mod / Mlock Picatinny Rail Section Segment for Hunting",
    "Ultralight Aluminum Barrel Nut For NSR Key mod or Mlock Hander guard",
    "2Stk M Lock Sets Airsoft Mlock",
    # vehicle parts (German glues the compound together)
    "2x NK RADBREMSZYLINDER passend für TOYOTA CARINA COROLLA PASEO STARLET",
    "A.B.S. GEBERZYLINDER KUPPLUNG passend für TOYOTA PASEO STARLET",
    "ELRING Dichtungssatz Zylinderkopfhaube 389.310 für TOYOTA COROLLA",
    "Toyota Starlet Ignition Barrel + Key Set 1996-1999 3dr/5dr",
    "keyless remote key 2009 for Ford Taurus CAR FOB ENTRY FAB control",
    "Hyundai Tucson MK4 2021-2023 Spare Key Remote Fab Control",
    "Centralna brava Skoda Fabia 2000-2006 elektricna",
    "Hovedcylinder, Toyota Starlet",
    "Pneumatik cylinder, Metal work",
    "FXL Hydraulic Cylinder CDL1MP5/40/22/40D1",
    # media / packaging / cards
    "50 NEW 14MM SINGLE BLACK DVD CASES W/M-LOCK HUB, PSD11MLOCK-ST",
    "Weiss Schwarz Burns Red Isuzu Ohshima Key to Victory HBR/W103-029 RR",
    # fasteners
    "ALL METAL LOCKING FLANGE NUTS STOVER NUTS GRADE 10 M6-M20 METRIC",
    # a castle, not a lock (German Schloss is both)
    "Martin Engelbrecht Stadtansicht Urbis Paranü in Hungaria Königsschloss",
    # appliances
    "Sintrix Fab Knob Set for KitchenAid Food Processor Speed Control",
]
for _t in _WRONG_CAT:
    chk(f"wrong category rejected: {_t[:40]}", not lh._has_lock_context(_t))
# NOT vetoed on purpose: bicycle locks. ABUS Granit / Bordo are collectable,
# so "Fahrradschloss" must stay searchable even though it lets a brand
# collision like "Starlet24 Kinder Fahrradschloss" through.
chk("bicycle locks stay searchable (ABUS Granit)",
    lh._has_lock_context("ABUS Granit X-Plus 540 Fahrradschloss mit 2 Schlüsseln"))
# Also deliberately NOT vetoed, because each term appears in genuine lock
# listings ("Locker lock slide rail set", "padlock with hand protection
# shackle guard"). The cost is that a couple of rail/door-closer rows leak;
# the alternative was silently deleting real locks.
chk("slide-rail wording stays searchable",
    lh._has_lock_context("Locker lock slide rail set"))
chk("hand-protection wording stays searchable",
    lh._has_lock_context("Vintage padlock with hand protection shackle guard"))
# …and none of this may cost a real lock
_STILL_LOCKS = [
    "MUL-T-LOCK Interactive High Security Cogwheel Cylinder Lock",  # not "wheel cylinder"
    "Cylindre à double entrée Radial NT+ A2P 32,5X77,5 pour serrure",
    "Demi Cylindre Vachette Radial IS A2P 30x10 pour garage",
    "ABUS Diskus 20/70 padlock with 2 keys",
    "Medeco Original Camlock (<5 pins)",
    "Hangslot met sleutel, oud",                       # Dutch 'slot' = lock
    "Abloy PL341 slot met 3 sleutels",
    "Kaba 8 Zylinder gebraucht",                       # plain Zylinder is fine
    "Zylinderschloss BKS mit Schlüssel",
    "Key Safe Wall Mounted Metal Key Lock Box 4 Digit",
]
for _t in _STILL_LOCKS:
    chk(f"real lock still kept: {_t[:40]}", lh._has_lock_context(_t))
chk("counted rail slots are not the Dutch word 'slot'",
    not lh._has_lock_context("13Slots M-lock Picatinny Rail Sections Aluminum"))
chk("plain Dutch 'slot' still reads as a lock",
    lh._has_lock_context("Oud slot met sleutel"))
# a model number before "slot" is a Dutch listing, not a rail measurement
for _t in ("Nemef 4119 slot", "ABUS 65/40 slot", "Mauer 70090 slot",
           "DOM ix 5 slot", "2 sloten te koop"):
    chk(f"Dutch model-number listing kept: {_t}", lh._has_lock_context(_t))
# the veto must never outrank a non-Latin lock word (fold() strips the script,
# so the veto only ever sees a title's Latin fragment)
for _t in ("Умный замок Aqara N100 с transmitter",
           "南京錠 ABUS 65/40 booster box", "Замок навесной ABUS 83/45"):
    chk(f"non-Latin lock word wins: {_t[:26]}", lh._has_lock_context(_t))
# genuine locks that use vocabulary the veto might have grabbed
for _t in ("Nuki Smart Lock 3.0 Pro + Door Sensor transmitter",
           "Mul-T-Lock 7x7 master cylinder + 2 keys",
           "Vintage central locking door lock cylinder Mercedes W123",
           "BMW E30 ignition lock cylinder with immobilizer",
           "Boot lock hatchback Volvo 240",
           "ABUS Granit X-Plus 540 Fahrradschloss mit 2 Schlüsseln",
           "Cabinet lock rail mount 22mm", "Locker lock slide rail set",
           "Chubb door closer lock hardware lot",
           "Vintage padlock with hand protection shackle guard",
           "Vintage brass padlock with leather key fob and 2 keys"):
    chk(f"real lock survives the veto: {_t[:36]}", lh._has_lock_context(_t))

# ------------------------------------------------- A5: per-site currency
chk("site currency AU", lh._site_currency("Gumtree (AU)") == "AUD")
chk("site currency NZ", lh._site_currency("Trade Me (NZ)") == "NZD")
chk("site currency CH", lh._site_currency("Ricardo") == "CHF")
chk("site currency MX", lh._site_currency("Mercado Libre (MX)") == "MXN")
chk("site currency kr-countries distinct",
    (lh._site_currency("Blocket"), lh._site_currency("DBA.dk (DK)"),
     lh._site_currency("Finn.no (NO)")) == ("SEK", "DKK", "NOK"))
chk("site currency eBay by tld",
    (lh._site_currency("eBay"), lh._site_currency("eBay (co.uk)"),
     lh._site_currency("eBay (com.au)"), lh._site_currency("eBay (de)"))
    == ("USD", "GBP", "AUD", "EUR"))
chk("site currency OLX by tld", lh._site_currency("OLX (ro)") == "RON")
chk("site currency unknown/mixed -> blank",
    lh._site_currency("LPU Lock Bazaar") == "" and lh._site_currency("Nope") == "")
# resolution only kicks in for AMBIGUOUS text; explicit forms always win
chk("bare $ resolves to the site's currency",
    lh._resolve_currency("$45", "", "Gumtree (AU)") == "AUD")
chk("bare kr resolves per country",
    lh._resolve_currency("450 kr", "", "DBA.dk (DK)") == "DKK")
chk("qualified symbol wins over site",
    lh._resolve_currency("US $40", "", "Gumtree (AU)") == "")
chk("explicit ISO code wins over site",
    lh._resolve_currency("$45", "USD", "Gumtree (AU)") == "USD")
chk("unambiguous symbol untouched",
    lh._resolve_currency("€25", "", "Kleinanzeigen") == "")
chk("mixed-currency site never overrides",
    lh._resolve_currency("$45", "", "LPU Lock Bazaar") == "")
# a row with NO price must not gain a currency (the price cell must still
# read "unknown", not a bare "DKK")
for _s in ("DBA.dk (DK)", "Trade Me (NZ)", "Mercado Libre (MX)"):
    chk(f"empty price gains no currency ({_s})", lh._resolve_currency("", "", _s) == "")
chk("price with no digits gains no currency",
    lh._resolve_currency("Contact seller", "", "Blocket") == "")
# sites whose sellers routinely quote in another currency stay unmapped
for _s in ("Kufar (BY)", "Delcampe", "Etsy", "Vinted"):
    chk(f"USD-quoting site left unmapped ({_s})", lh._site_currency(_s) == "")
_R = {"USD": 1.0, "AUD": 1.5, "NZD": 1.65, "DKK": 6.9}
chk("AU$45 is no longer valued as US$45",
    abs(lh._usd_estimate("$45", lh._resolve_currency("$45", "", "Gumtree (AU)"), _R) - 30.0) < 0.01)
chk("NZ$45 converts correctly",
    abs(lh._usd_estimate("$45", lh._resolve_currency("$45", "", "Trade Me (NZ)"), _R) - 27.27) < 0.01)
chk("Danish kr now converts at all (was unknown)",
    lh._usd_estimate("450 kr", lh._resolve_currency("450 kr", "", "DBA.dk (DK)"), _R) is not None)

# --------------------------- price history keeps only real lock listings
chk("history keeps a real lock", lh._looks_like_lock_listing("ABUS 85", "ABUS 85/50 padlock", "eBay"))
chk("history keeps every Bazaar row", lh._looks_like_lock_listing("Bond", "anything at all", "LPU Lock Bazaar"))
chk("history rejects cosmetics junk",
    not lh._looks_like_lock_listing("Bond", "Olaplex Bond Smoother Color-Safe", "eBay"))
chk("history rejects poster junk",
    not lh._looks_like_lock_listing("Bond", "JAMES BOND FILMPLAKAT", "eBay (de)"))
chk("history rejects key blanks",
    not lh._looks_like_lock_listing("Abloy", "Abloy key blank uncut", "eBay"))
chk("history keeps when the search term itself is a lock word",
    lh._looks_like_lock_listing("Abloy padlock", "Abloy 330 something", "eBay"))
chk("sanitize_title strips json", lh._sanitize_title('{"creditText":"x","title":"Real Lock"}') == "Real Lock")
chk("sanitize_title passes plain", lh._sanitize_title("Abloy PL341") == "Abloy PL341")

# ---------------------------------------------------------------- URL builders
import urllib.parse
chk("quote path %20", urllib.parse.quote("Abus Diskus") == "Abus%20Diskus")

# ---------------------------------------------------------------- bazaar accessors
sample_entry = {"name": "seller1", "sellerId": "abc", "make": "Abloy",
                "model": "PL341", "belt": "Blue", "price": "$50",
                "url": "https://lpubelts.com/x", "listingType": "Sale"}
chk("_bz_seller", lh._bz_seller(sample_entry) == "seller1")
chk("_bz_price", "50" in str(lh._bz_price(sample_entry)))
chk("_bazaar_entry_key stable", lh._bazaar_entry_key(sample_entry) == lh._bazaar_entry_key(dict(sample_entry)))

# ------------------------------------------------------ bazaar deep-link URL
# Regression: the Lock Bazaar site turns every query key into a strict field
# filter EXCEPT an exempt set (search,id,tab,name,sellerId,sort,image,
# profileUpdated,add). A `seller=` param is NOT exempt, so it matched a field
# the rows don't have and hid EVERY listing ("No matching listings were
# found"). The link must open via id+name and carry uniqueness under the
# exempt `sellerId` key — never `seller=`. Verified against lock-trackers
# FilterContext.jsx + DataProviderLB.jsx + LockBazaarMain.jsx.
_bz_deep = {"id": "533c7408-2", "lpubeltsName": "EVVA Dual",
            "make": "EVVA", "model": "Dual", "name": "decoder",
            "sellerId": "DECODERID123", "price": "70,00 €"}   # no feed `url`
_u = lh._bz_url(_bz_deep)
chk("bz_url: never emits filtering seller=", "&seller=" not in _u and "?seller=" not in _u)
chk("bz_url: uses exempt sellerId=", "sellerId=DECODERID123" in _u)
chk("bz_url: opens via lock id (strip -index)", "id=533c7408" in _u and "533c7408-2" not in _u)
chk("bz_url: carries name", "name=" in _u)
chk("bz_url: lockbazaar deep-link host", _u.startswith("https://lpulocks.com/#/lockbazaar?"))
# two sellers of the same lock must stay distinct (listings.url is UNIQUE, so a
# collision would silently drop a seller via INSERT OR IGNORE) — before AND
# after canonicalization, which is what actually gets stored/clicked.
_ua = lh._canon_listing_url(lh._bz_url(dict(_bz_deep, sellerId="AAA")))
_ub = lh._canon_listing_url(lh._bz_url(dict(_bz_deep, sellerId="BBB")))
chk("bz_url: distinct per seller after canon", _ua != _ub)
chk("bz_url: both open the same lock", "id=533c7408" in _ua and "id=533c7408" in _ub)
chk("bz_url: canon keeps no seller= filter", "&seller=" not in _ua and "&seller=" not in _ub)
# fallback when the feed omits sellerId: still no seller= filter, still distinct
_uf = lh._bz_url({"id": "abcd1234-1", "make": "Abus", "model": "85", "name": "joe"})
chk("bz_url: sellerId fallback, no seller= filter", "&seller=" not in _uf and "?seller=" not in _uf)
chk("bz_url: sellerId fallback uses seller name", "sellerId=" + urllib.parse.quote("joe") in _uf)
# a row that carries its own share url is returned verbatim (unchanged behavior)
chk("bz_url: feed share url passthrough",
    lh._bz_url({"id": "x-1", "url": "https://share.lpubelts.com/?id=x&name=Y"})
    == "https://share.lpubelts.com/?id=x&name=Y")

# ---------------------------------------------------------------- profile id
# Real LPU/Firebase uids are long (~28 chars); the regex requires >=10.
chk("extract_profile_uid", lh.extract_profile_uid("https://lpubelts.com/#/profile/aBcD1234efGH5678?collection=Own") == "aBcD1234efGH5678")
chk("extract_profile_uid none", lh.extract_profile_uid("https://example.com/nothing") in (None, ""))

# ---------------------------------------------------------------- AI json parse
good = '[{"title":"Abloy PL341","price":"$50","url":"https://x.com/1","site":"eBay"}]'
parsed = lh._parse_listings_json(good)
chk("_parse_listings_json list", isinstance(parsed, list) and len(parsed) == 1)
chk("_parse_listings_json garbage safe", lh._parse_listings_json("not json at all") == [])
chk("_parse_listings_json fenced", isinstance(lh._parse_listings_json('```json\n[]\n```'), list))

# ---------------------------------------------------------------- ROBUSTNESS SWEEP
# Every _parse_* function and _anchor-style helper must survive empty + garbage.
GARBAGE = ['', '<html></html>', '<a href="x">y</a>', '{"broken":', 'null',
           '<script>{"itemId":}</script>', '\x00\xff not html', 'a' * 5000]
# _parse_ebay_api_items takes a JSON payload (dict), not HTML — exclude from the
# HTML-garbage sweep (it now has its own isinstance guard, tested below).
chk("_parse_ebay_api_items non-dict safe", lh._parse_ebay_api_items("not a dict", "EBAY_US") == [])
chk("_parse_ebay_api_items None safe", lh._parse_ebay_api_items(None, "EBAY_US") == [])
parse_fns = [n for n in dir(lh) if n.startswith("_parse_") and callable(getattr(lh, n))
             and n != "_parse_ebay_api_items"]
swept = 0
for fn_name in parse_fns:
    fn = getattr(lh, fn_name)
    try:
        sig = inspect.signature(fn)
        nparams = len([p for p in sig.parameters.values()
                       if p.default is inspect.Parameter.empty])
    except (ValueError, TypeError):
        nparams = 1
    for g in GARBAGE:
        try:
            args = [g] + ["x"] * (nparams - 1)   # extra positional args = dummy strings
            fn(*args)
            swept += 1
        except Exception as e:
            chk(f"robust {fn_name}({g[:12]!r})", False, f"raised {type(e).__name__}: {e}")
chk(f"parser robustness sweep ({len(parse_fns)} parsers x {len(GARBAGE)} inputs = {swept} calls, no crashes)", True)

# ------------------------------------------- Ferf's slash-review overrides
chk("Boda 428/429 expands to pair + both models",
    lh._search_terms("Boda 428/429") == ["Boda 428/429", "Boda 428", "Boda 429"])
chk("a lone 'Boda 428' listing matches its component search",
    lh._match_tokens("Boda 428 hänglås", lh._lock_tokens("Boda 428")))
chk("Brady LOTO uses Ferf's custom term",
    lh._search_terms("ABUS Brady 71/40 LOTO (Lock Out Tag Out)")
    == ["ABUS Brady 71/40"])
chk("size entries stay single-term (ABUS 60/50)",
    lh._search_terms("ABUS 60/50") == ["ABUS 60/50"])

# ---------------------------------- Ferf's custom-term review, round 2
_R2 = {
 "Brinks R60 disk lock / Brinks R70 disk lock / Brinks R80 disk lock":
    ["Brinks R60", "Brinks R70", "Brinks R80"],
 "Garrison 40mm Brass Padlock": ["Garrison padlock"],
 'Mailboss "12" wafer mailbox camlock': ["Mailboss mailbox lock"],
 'Master Lock 1921D "100 Anniversary" Padlock': ["Master Lock 1921D"],
 "Schlage Original F-series KiK with collapsible bible": ["Schlage F-series"],
 "Trelock Euro Cylinder": ["Trelock Cylinder"],
 "BKS 51 (Livius) / BKS 51-SL (Livius)":
    ["BKS 51", "BKS 51-SL", "BKS 51 Livius"],
 "Chateau C970 disk padlock": ["Chateau C970"],
 "Master Lock 410 LOTO (Lockout Tagout)":
    ["Master Lock 410", "Master Lock 410 LOTO"],
 "Master Lock S32 LOTO (Lockout Tagout) / Master Lock LOTO 406":
    ["Master Lock S32", "Master Lock S32 LOTO",
     "Master Lock 406", "Master Lock 406 LOTO"],
 "Solon Super-Lock Company Nix Pix":
    ["Solon Super-Lock Company Nix Pix", "Nix Pix"],
 "ALPHA Z cam lock": ["Alpha Z lock", "Alpha Z cam lock"],
 "FAB 3* Profi / FAB 4* Profi":
    ["FAB 3* Pro", "FAB 3 Pro", "FAB 4 Pro", "FAB 4* Pro"],
 'Gege pExtra / Alfa "pExtra"': ["Gege pExtra", "Gege Alfa pExtra"],
 "Kwikset Smartkey (Gen III)": ["Kwikset Smartkey"],
 "Kwikset Smartkey (Gens I & II)": ["Kwikset Smartkey"],
 "Liquidonics Miracle Magnetic":
    ["Liquidonics Miracle Magnetic", "Miracle Magnetic"],
 "Australian Lock Co. Galaxy": ["Australian Lock Co. Galaxy", "Galaxy lock"],
 'Eagle "Supr-Security"': ['Eagle "Supr-Security"', "Eagle Supr-Security"],
 'Eagle "Supr-Security" (with shutter)':
    ['Eagle "Supr-Security"', "Eagle Supr-Security"],
 "Fichet-Bauche Monopole": ["Fichet-Bauche Monopole", "Fichet Monopole"],
 "IKON tk5 sperwellenprofil": ["IKON tk5 sperwellenprofil", "IKON TK5"],
 "Robur 2391 Safe Deposit Lock": ["Robur 2391 Safe Deposit Lock", "Robur 2391"],
 "IKON SK6 Sperrwelleprofil": ["IKON SK6 Sperrwelleprofil", "IKON SK6"],
 "Fichet-Bauche M2B / Fichet-Bauche M3B":
    ["Fichet-Bauche M2B", "Fichet-Bauche M3B",
     "Fichet Bauche M2B", "Fichet Bauche M3B"],
 "UrbanAlps Stealth Key SK1":
    ["UrbanAlps Stealth Key SK1", "UrbanAlps Stealth Key"],
 "A.S.I. Inc. Royal Guardian": ["A.S.I. Inc. Royal Guardian", "Royal Guardian"],
 "Yale Y110 series brass padlock": ["Yale Y110"],
 "Yale Y120 series brass padlock": ["Yale Y120"],
 "LIPS Keso (door cylinder) / LIPS Octro": ["LIPS Keso", "LIPS Octro"],
}
for _nm, _want in _R2.items():
    chk(f"custom terms: {_nm[:44]}", lh._search_terms(_nm) == _want,
        str(lh._search_terms(_nm)))

# ------------------------------------------------- N2: one retry on eBay 503
class _FakeResp:
    def __init__(self, st, text="ok"):
        self.status_code = st
        self.text = text
class _FakeSess:
    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.calls = 0
    def get(self, url, **kw):
        self.calls += 1
        return _FakeResp(self.statuses.pop(0)
                         if self.statuses else 200)
_real_sleep = lh.time.sleep
lh.time.sleep = lambda s: None
try:
    s = _FakeSess([503, 200])
    st, _ = lh._ebay_get(s, "https://www.ebay.com/sch/i.html?x", "www.ebay.com")
    chk("503 then 200: retry recovers", st == 200 and s.calls == 2,
        f"st={st} calls={s.calls}")
    s = _FakeSess([503, 503])
    st, _ = lh._ebay_get(s, "u", "www.ebay.com")
    chk("503 twice: ONE retry only, verdict stands", st == 503 and s.calls == 2,
        f"st={st} calls={s.calls}")
    s = _FakeSess([429, 200])
    st, _ = lh._ebay_get(s, "u", "www.ebay.com")
    chk("429 also retried once", st == 200 and s.calls == 2)
    s = _FakeSess([200])
    st, _ = lh._ebay_get(s, "u", "www.ebay.com")
    chk("200 never retries", st == 200 and s.calls == 1)
    s = _FakeSess([404])
    st, _ = lh._ebay_get(s, "u", "www.ebay.com")
    chk("other errors (404) never retry", st == 404 and s.calls == 1)
    # exception paths — the contract is (status, text), never raise
    class _RaiseSess:
        def __init__(self, raise_on): self.raise_on = raise_on; self.calls = 0
        def get(self, url, **kw):
            self.calls += 1
            if self.calls in self.raise_on:
                raise OSError("network drop")
            return _FakeResp(200)
    rs = _RaiseSess({1})              # FIRST request throws
    st, txt = lh._ebay_get(rs, "u", "www.ebay.com")
    chk("first-call network drop -> (0, '') not a crash",
        st == 0 and txt == "" and rs.calls == 1)
    rs = _RaiseSess({2})             # 503 then the RETRY throws
    rs2 = _FakeSess([503])           # reuse the 503-first behaviour
    # build a session that returns 503 then raises
    class _503thenRaise:
        def __init__(self): self.calls = 0
        def get(self, url, **kw):
            self.calls += 1
            if self.calls == 1: return _FakeResp(503)
            raise OSError("drop on retry")
    r3 = _503thenRaise()
    st, _ = lh._ebay_get(r3, "u", "www.ebay.com")
    chk("retry throws -> keeps first 503 verdict, no crash",
        st == 503 and r3.calls == 2)
finally:
    lh.time.sleep = _real_sleep

# ---------------------------------------------------------------- DB schema + migrations
tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp
lh.DB_PATH = os.path.join(tmp, "test.db")
lh.LOG_PATH = os.path.join(tmp, "test.log")
lh.CFG_PATH = os.path.join(tmp, "cfg.json")
lh.IMG_DIR = os.path.join(tmp, "images")
try:
    lh.init_db()
    conn = lh.db()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(listings)")}
    chk("listings has shipto column", "shipto" in cols)
    chk("listings has shipping column", "shipping" in cols)
    chk("listings has image_url", "image_url" in cols)
    chk("listings has seller", "seller" in cols)
    # idempotent: run again
    conn.close()
    lh.init_db()
    chk("init_db idempotent", True)
    # insert round-trip
    conn = lh.db()
    lh._insert_listing_row(conn, "Abloy PL341",
                           {"title": "Abloy PL341", "price": "50", "currency": "USD",
                            "site": "eBay", "url": "https://x.com/1", "shipping": "yes"})
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    chk("insert_listing_row stored", n == 1)
    # duplicate url ignored
    lh._insert_listing_row(conn, "Abloy PL341",
                           {"title": "Abloy PL341", "price": "50", "currency": "USD",
                            "site": "eBay", "url": "https://x.com/1", "shipping": "yes"})
    conn.commit()
    n2 = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    chk("insert_listing_row dedup by url", n2 == 1)
    lh._prune_listing_history(conn)
    chk("_prune_listing_history no crash", True)
    conn.close()
except Exception as e:
    chk("DB schema/migration", False, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------------- default listing location
try:
    import re as _re
    chk("default loc: mapped site fills empty",
        lh._default_location("Leboncoin", "") == "France")
    chk("default loc: eBay (fr) -> France",
        lh._default_location("eBay (fr)", None) == "France")
    chk("default loc: eBay (co.uk) -> United Kingdom",
        lh._default_location("eBay (co.uk)", "") == "United Kingdom")
    chk("default loc: bare eBay (ebay.com) -> United States",
        lh._default_location("eBay", "") == "United States")
    chk("default loc: Buyee -> Japan (whitespace loc counts as empty)",
        lh._default_location("Buyee (JP)", "  ") == "Japan")
    chk("default loc: provided location NEVER overwritten",
        lh._default_location("eBay (fr)", "from Poland") == "from Poland")
    chk("default loc: international sites deliberately unmapped",
        all(lh._default_location(s, "") == "" for s in
            ("Etsy", "Catawiki", "Delcampe", "Vinted", "LiveAuctioneers")))
    chk("default loc: unknown site stays empty",
        lh._default_location("SomeNewSite", "") == "")
    chk("default loc: OLX (pl) -> Poland",
        lh._default_location("OLX (pl)", "") == "Poland")
    # typo guard: every mapping key must be a site label the code really
    # emits (probe _generic_probe literals, eBay domain labels, OLX labels,
    # Bazoš f-string labels) — a renamed site can't silently orphan its
    # default.
    # the probes moved into lockhunter/marketplaces/ in Phase 3, so read the
    # labels from wherever _generic_probe is called now rather than from one
    # hard-coded file (see tests/_source.py for the same lesson)
    _src = "\n".join(io.open(_p, encoding="utf-8").read()
                     for _p in _source.sources())
    # v8.0.2: adapters with a verified page parameter call _paged_probe
    # instead, so harvest BOTH entry points — otherwise every paged site
    # looks like an unknown label.
    _labels = set(_re.findall(r'_(?:generic|paged)_probe\(\s*"([^"]+)"', _src))
    _labels |= {"eBay"} | {"eBay (%s)" % d.replace("www.ebay.", "") for d in
                           list(lh.ORIGIN_EBAY.values()) + lh._EBAY_GLOBAL}
    _labels |= {"OLX (%s)" % d.replace("www.olx.", "") for d in
                lh._OLX_DOMAINS.values()}
    _labels |= {"Bazoš (CZ)", "Bazoš (SK)"}
    _unknown = [k for k in lh._SITE_DEFAULT_LOCATION if k not in _labels]
    chk("default loc: every mapped key is a real site label", not _unknown,
        str(_unknown))
    # db round-trip: default stored for empty, provided kept verbatim
    conn = lh.db()
    lh._insert_listing_row(conn, "Abloy PL341",
        {"title": "Abloy PL341 padlock", "price": "€10", "site": "Leboncoin",
         "url": "https://leb.example/1", "shipping": "unknown"})
    lh._insert_listing_row(conn, "Abloy PL341",
        {"title": "Abloy PL341 lock", "price": "$12", "site": "eBay",
         "url": "https://ebay.example/2", "location": "from Poland",
         "shipping": "unknown"})
    conn.commit()
    _locs = dict(conn.execute(
        "SELECT url, location FROM listings WHERE url LIKE '%example%'"))
    chk("default loc db: empty -> home country stored",
        _locs.get("https://leb.example/1") == "France", str(_locs))
    chk("default loc db: provided location stored untouched",
        _locs.get("https://ebay.example/2") == "from Poland", str(_locs))
    # display normalization: US always "USA"; other ISO2 -> full country name
    chk("loc display: eBay ISO2 'US' -> USA", lh._display_location("US") == "USA")
    chk("loc display: 'United States' -> USA",
        lh._display_location("United States") == "USA")
    chk("loc display: 'USA' stays USA", lh._display_location("USA") == "USA")
    chk("loc display: 'U.S.' -> USA", lh._display_location("U.S.") == "USA")
    chk("loc display: 'DE' -> Germany", lh._display_location("DE") == "Germany")
    chk("loc display: 'GB' -> United Kingdom",
        lh._display_location("GB") == "United Kingdom")
    # the bare 'UK' label (Facebook markets emit it; its ISO code is GB, so the
    # generic 2-letter path misses it) must fold to the same "United Kingdom"
    # eBay shows, so one country never reads two ways in the same table.
    chk("loc display: 'UK' -> United Kingdom",
        lh._display_location("UK") == "United Kingdom")
    chk("loc display: 'U.K.' -> United Kingdom",
        lh._display_location("U.K.") == "United Kingdom")
    chk("loc display: 'Great Britain' -> United Kingdom",
        lh._display_location("Great Britain") == "United Kingdom")
    chk("loc display: 'United Kingdom' stays United Kingdom",
        lh._display_location("United Kingdom") == "United Kingdom")
    chk("loc display: full name passes through",
        lh._display_location("France") == "France")
    chk("loc display: city detail preserved",
        lh._display_location("France (WASSY)") == "France (WASSY)")
    chk("loc display: empty stays empty",
        lh._display_location("") == "" and lh._display_location(None) == "")
    chk("loc display: unknown 2-letter passes through",
        lh._display_location("ZZ") == "ZZ")
    # clean up: later sections assert EXACT row sets in these tables
    for _tbl in ("listings", "listing_history"):
        conn.execute(f"DELETE FROM {_tbl} WHERE url LIKE '%example%'")
    conn.commit()
    conn.close()
except Exception as e:
    chk("default listing location", False,
        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------------- description matching (6.1.x)
# The two real Fichet 787 misses: Leboncoin listings whose model number lived
# only in the DESCRIPTION. Probes now match title+description when the parser
# captured one, mark such rows, and record per-site stats for the log.
try:
    import json as _json
    # 1) Leboncoin parser captures `body` into row[4]
    _nd = {"props": {"ads": [
        {"list_id": 3041535854, "subject": "Serrure FICHET Canon + Clefs",
         "price": [60], "url": "/ad/bricolage/3041535854",
         "body": "Canon FICHET. Serrure vertibar 787. 2 clefs."},
        {"list_id": 3151720087, "subject": "787 mono", "price": [60],
         "url": "/ad/bricolage/3151720087",
         "body": "VEND SERRURE FICHET 787 MONO 2 CLES"},
    ]}}
    _html = ('<script id="__NEXT_DATA__" type="application/json">'
             + _json.dumps(_nd) + '</script>')
    _rows = lh._parse_leboncoin(_html)
    chk("leboncoin: both ads parsed", len(_rows) == 2, str(len(_rows)))
    chk("leboncoin: description captured in row[4]",
        len(_rows[0]) >= 5 and "787" in _rows[0][4], str(_rows[0])[:120])
    # 2) _generic_probe: desc fallback keeps BOTH real misses, marks them
    _real_get = lh._scrape_get
    lh._scrape_get = lambda *a, **k: (200, _html)
    try:
        got = lh._generic_probe("Leboncoin", "http://x", lh._parse_leboncoin,
                                "Fichet 787", lambda s: None, "found via test")
    finally:
        lh._scrape_get = _real_get
    chk("desc match: both description-only listings now kept", len(got) == 2,
        str([g["title"] for g in got]))
    chk("desc match: rows marked 'matched in description'",
        all("matched in description" in g["notes"] for g in got))
    st = dict(lh._PROBE_STATS).get("Leboncoin") or {}
    chk("probe stats: parsed/matched recorded",
        st.get("parsed") == 2 and st.get("matched") == 2, str(st))
    # 3) title-only match must NOT get the description mark; junk still drops
    def _mix_parse(_):
        return [("FICHET 787 cylinder", "10 EUR", "https://t/1"),
                ("Random padlock", "5 EUR", "https://t/2", "", "no match here"),
                ("Serrure ancienne", "7 EUR", "https://t/3", "",
                 "belle serrure FICHET 787 mono")]
    lh._scrape_get = lambda *a, **k: (200, "<html></html>")
    try:
        got2 = lh._generic_probe("Leboncoin", "http://x", _mix_parse,
                                 "Fichet 787", lambda s: None, "note")
    finally:
        lh._scrape_get = _real_get
    chk("desc match: title hit unmarked, desc hit marked, junk dropped",
        len(got2) == 2
        and "matched in description" not in got2[0]["notes"]
        and "matched in description" in got2[1]["notes"],
        str([(g["title"], g["notes"]) for g in got2]))
    # 4) HTTP failure recorded for the log summary
    lh._scrape_get = lambda *a, **k: (403, "")
    try:
        got3 = lh._generic_probe("Vinted", "http://x", _mix_parse,
                                 "Fichet 787", lambda s: None, "note")
    finally:
        lh._scrape_get = _real_get
    chk("probe stats: HTTP fail recorded, no rows", got3 == [] and
        (dict(lh._PROBE_STATS).get("Vinted") or {}).get("http") == 403)
    # 5) summary formatting: hits, blocked, filtered, boring
    lh._probe_stats_reset()
    lh._probe_stats_note("Ricardo", http=200, parsed=2, matched=2)
    lh._probe_stats_note("Leboncoin", http=200, parsed=54, matched=0)
    lh._probe_stats_note("Vinted", http=403)
    lh._probe_stats_note("Tradera", http=200, parsed=0, matched=0)
    _lines = lh._probe_summary_lines(
        ["Ricardo", "Leboncoin", "Vinted", "Tradera", "OLX (pl)"],
        {"Ricardo": [1, 2]})
    chk("summary: hits line", "1 of 5" in _lines[0] and "Ricardo=2" in _lines[0],
        str(_lines))
    # v8.0.3: the last group used to read "nothing parsed: 2 site(s)" and that
    # count is exactly where Mercari JP hid for two entire hunts — 200 on
    # every search, zero rows out of every one, indistinguishable from a site
    # that simply had no Maglok padlocks. Naming them is the fix, so the names
    # are what this pins. Do not put the bare count back.
    chk("summary: notable zeros line",
        len(_lines) == 2 and "Vinted(HTTP 403)" in _lines[1]
        and "Leboncoin(54 parsed/0 matched)" in _lines[1]
        and "nothing parsed (2)" in _lines[1]
        and "Tradera" in _lines[1] and "OLX (pl)" in _lines[1], str(_lines))
    lh._probe_stats_reset()
except Exception as e:
    chk("description matching", False,
        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------------- Leboncoin session+pages (6.1.x)
# Live-verified premise (real browser, 2026-08-11): search pages serve a
# parser-compatible __NEXT_DATA__ payload behind DataDome, which cookies a
# session on its first clean page. The probe therefore uses a warmed
# persistent session and reads up to 4 result pages, stopping at the first
# page that parses nothing.
try:
    import json as _json

    def _nd_html(subjects, base=9000000):
        ads = [{"list_id": base + i, "subject": s, "price": [10 + i],
                "url": f"/ad/bricolage/{base + i}", "body": ""}
               for i, s in enumerate(subjects)]
        return ('<script id="__NEXT_DATA__" type="application/json">'
                + _json.dumps({"props": {"ads": ads}}) + "</script>")

    # unique ids per page — real result pages never repeat list_ids
    _pages = {1: _nd_html(["Cylindre FICHET 787 z", "Barillet Fichet 787"],
                          9000100),
              2: _nd_html(["Serrure FICHET modèle 787", "Random junk"],
                          9000200),
              3: _nd_html([], 9000300)}
    _urls_fetched = []

    def _fake_lbc_fetch(url, status_cb):
        _urls_fetched.append(url)
        import re as _re2
        m = _re2.search(r"[&?]page=(\d+)", url)
        return 200, _pages.get(int(m.group(1)) if m else 1, _nd_html([]))

    _real_lbc_fetch = lh._lbc_fetch
    _real_pause = lh._LBC_PAGE_PAUSE
    lh._lbc_fetch = _fake_lbc_fetch
    lh._LBC_PAGE_PAUSE = 0
    lh._probe_stats_reset()
    try:
        got = lh.search_leboncoin_direct("Fichet 787", lambda s: None,
                                         deep=True)
    finally:
        lh._lbc_fetch = _real_lbc_fetch
        lh._LBC_PAGE_PAUSE = _real_pause
    chk("lbc pages: fetched 1,2,3 then stopped (empty page 3, no page 4)",
        len(_urls_fetched) == 3 and "page=2" in _urls_fetched[1]
        and "page=3" in _urls_fetched[2]
        and not any("page=4" in u for u in _urls_fetched), str(_urls_fetched))
    chk("lbc pages: 3 matching rows across pages, junk dropped",
        len(got) == 3, str([g["title"] for g in got]))
    _st = dict(lh._PROBE_STATS).get("Leboncoin") or {}
    chk("lbc pages: stats aggregated across pages (4 parsed / 3 matched)",
        _st.get("parsed") == 4 and _st.get("matched") == 3
        and _st.get("http") == 200, str(_st))

    # deep=False → a single page
    _urls_fetched.clear()
    lh._lbc_fetch = _fake_lbc_fetch
    lh._LBC_PAGE_PAUSE = 0
    lh._probe_stats_reset()
    try:
        got1 = lh.search_leboncoin_direct("Fichet 787", lambda s: None,
                                          deep=False)
    finally:
        lh._lbc_fetch = _real_lbc_fetch
        lh._LBC_PAGE_PAUSE = _real_pause
    chk("lbc pages: deep=False reads exactly one page",
        len(_urls_fetched) == 1 and len(got1) == 2, str(_urls_fetched))

    # session-fetch failure falls back to the standard hardened GET
    _real_scrape = lh._scrape_get
    lh._lbc_fetch = lambda url, cb: (0, "")
    lh._scrape_get = lambda *a, **k: (200, _pages[1])
    lh._LBC_PAGE_PAUSE = 0
    lh._probe_stats_reset()
    try:
        got2 = lh.search_leboncoin_direct("Fichet 787", lambda s: None,
                                          deep=False)
    finally:
        lh._lbc_fetch = _real_lbc_fetch
        lh._scrape_get = _real_scrape
        lh._LBC_PAGE_PAUSE = _real_pause
    chk("lbc fallback: standard GET used when the session fetch fails",
        len(got2) == 2, str([g["title"] for g in got2]))

    # warm-up: homepage first, once per session, then page URLs only
    class _FakeSess:
        def __init__(self): self.calls = []
        def get(self, url, **k):
            self.calls.append(url)
            class R: status_code = 200; text = "<html>ok</html>"
            return R()
        def close(self): pass
    lh._lbc_reset_session()
    _fs = _FakeSess()
    lh._LBC_SESS["sess"] = _fs
    lh._lbc_fetch("https://www.leboncoin.fr/recherche?text=x", lambda s: None)
    lh._lbc_fetch("https://www.leboncoin.fr/recherche?text=x&page=2",
                  lambda s: None)
    chk("lbc warm-up: homepage first, exactly once",
        len(_fs.calls) == 3 and _fs.calls[0] == "https://www.leboncoin.fr/"
        and "page=2" in _fs.calls[2], str(_fs.calls))
    lh._lbc_reset_session()

    # additive stats unit: blocked page then clean page keeps http=200
    lh._probe_stats_reset()
    lh._probe_stats_note("X", http=403, add=True)
    lh._probe_stats_note("X", http=200, parsed=10, matched=2, add=True)
    lh._probe_stats_note("X", http=200, parsed=5, matched=1, add=True)
    _sx = dict(lh._PROBE_STATS)["X"]
    # v8.0.3: "oneword" joined the entry — how many token-matching rows the
    # one-word flood rule threw away on this site, so the probe summary can
    # name that instead of folding it into a zero. It sums like the others.
    chk("stats add-mode: sums and settles on http=200",
        _sx == {"http": 200, "parsed": 15, "matched": 3, "error": "",
                "oneword": 0}, str(_sx))
    lh._probe_stats_reset()
    lh._probe_stats_note("Y", http=200, parsed=9, matched=0, oneword=9, add=True)
    lh._probe_stats_note("Y", http=200, parsed=9, matched=0, oneword=7, add=True)
    chk("stats add-mode: one-word drops sum across pages too",
        dict(lh._PROBE_STATS)["Y"]["oneword"] == 16,
        str(dict(lh._PROBE_STATS).get("Y")))
    lh._probe_stats_reset()
except Exception as e:
    chk("leboncoin session+pages", False,
        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------------- listing-age filter (6.1.x)
try:
    import datetime as _dt, json as _json2
    # 1) _norm_posted_at across shapes
    chk("posted: ISO datetime -> date prefix",
        lh._norm_posted_at("2025-08-18T23:50:00") == "2025-08-18")
    chk("posted: space datetime", lh._norm_posted_at("2025-08-18 23:50") == "2025-08-18")
    chk("posted: bare date", lh._norm_posted_at("2024-01-05") == "2024-01-05")
    chk("posted: epoch seconds",
        lh._norm_posted_at(1700000000) == "2023-11-14")
    chk("posted: epoch millis string",
        lh._norm_posted_at("1700000000000") == "2023-11-14")
    chk("posted: junk -> ''", lh._norm_posted_at("last week") == "")
    chk("posted: empty/None -> ''",
        lh._norm_posted_at("") == "" and lh._norm_posted_at(None) == "")
    # impossible-but-well-formed dates are rejected (treated as unknown -> shown)
    chk("posted: impossible month -> ''", lh._norm_posted_at("2025-13-45") == "")
    chk("posted: impossible day -> ''", lh._norm_posted_at("2025-02-30") == "")
    chk("posted: leap day kept", lh._norm_posted_at("2024-02-29") == "2024-02-29")
    # 2) cutoff + _row_is_old (unknown always shown)
    _now = _dt.datetime(2026, 8, 11)
    _cut = lh._posted_cutoff_iso(_now)
    chk("cutoff: ~6 months before now", _cut == "2026-02-11", _cut)
    chk("age: known-old is old", lh._row_is_old("2025-01-01", _cut) is True)
    chk("age: recent is not old", lh._row_is_old("2026-06-01", _cut) is False)
    chk("age: exactly-cutoff not old (strict <)", lh._row_is_old(_cut, _cut) is False)
    chk("age: unknown date NEVER old", lh._row_is_old("", _cut) is False
        and lh._row_is_old("garbage", _cut) is False)
    # 3) Leboncoin parser emits first_publication_date as row[5]
    _nd = {"props": {"ads": [
        {"list_id": 1, "subject": "FICHET 787 cylindre", "price": [60],
         "url": "/ad/x/1", "body": "desc", "first_publication_date": "2024-02-01 10:00:00"}]}}
    _h = ('<script id="__NEXT_DATA__" type="application/json">'
          + _json2.dumps(_nd) + "</script>")
    _r = lh._parse_leboncoin(_h)
    chk("lbc parser: posted date in row[5]",
        len(_r[0]) >= 6 and _r[0][5].startswith("2024-02-01"), str(_r[0]))
    # 4) _generic_probe stores normalized posted_at
    _real = lh._scrape_get
    lh._scrape_get = lambda *a, **k: (200, _h)
    try:
        _got = lh._generic_probe("Leboncoin", "http://x", lh._parse_leboncoin,
                                 "Fichet 787", lambda s: None, "note")
    finally:
        lh._scrape_get = _real
    chk("probe: posted_at captured + normalized",
        _got and _got[0].get("posted_at") == "2024-02-01", str(_got and _got[0].get("posted_at")))
    # 5) DB round-trip: posted_at stored; a no-date row stores ''
    conn = lh.db()
    lh._insert_listing_row(conn, "Fichet 787",
        {"title": "old cylinder Fichet 787", "price": "€10", "site": "Leboncoin",
         "url": "https://age.example/old", "posted_at": "2024-02-01",
         "shipping": "unknown"})
    lh._insert_listing_row(conn, "Fichet 787",
        {"title": "eBay Fichet 787 lock", "price": "$5", "site": "eBay",
         "url": "https://age.example/nodate", "shipping": "unknown"})
    conn.commit()
    _pa = dict(conn.execute(
        "SELECT url, posted_at FROM listings WHERE url LIKE 'https://age.example/%'"))
    chk("db: dated listing keeps its posted_at",
        _pa.get("https://age.example/old") == "2024-02-01", str(_pa))
    chk("db: dateless listing stores '' (shown by default)",
        (_pa.get("https://age.example/nodate") or "") == "", str(_pa))
    # the filter predicate: old hidden, dateless kept
    _cut2 = lh._posted_cutoff_iso(_dt.datetime(2026, 8, 11))
    _keep = [u for u, p in _pa.items() if not lh._row_is_old(p, _cut2)]
    chk("filter: hides the 2024 listing, keeps the dateless eBay one",
        "https://age.example/nodate" in _keep
        and "https://age.example/old" not in _keep, str(_keep))
    for _t in ("listings", "listing_history"):
        conn.execute(f"DELETE FROM {_t} WHERE url LIKE 'https://age.example/%'")
    conn.commit(); conn.close()
except Exception as e:
    chk("listing-age filter", False, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------------- translate target by country (6.1.x)
try:
    lh._set_translate_target("United States")
    chk("translate target: US -> en", lh._TRANSLATE_TARGET["lang"] == "en")
    lh._set_translate_target("France")
    chk("translate target: France -> fr", lh._TRANSLATE_TARGET["lang"] == "fr")
    lh._set_translate_target("Germany")
    chk("translate target: Germany -> de", lh._TRANSLATE_TARGET["lang"] == "de")
    lh._set_translate_target("Japan")
    chk("translate target: Japan -> ja", lh._TRANSLATE_TARGET["lang"] == "ja")
    lh._set_translate_target("")
    chk("translate target: unset -> en default", lh._TRANSLATE_TARGET["lang"] == "en")
    # _set_shipto_country wires it too
    lh._set_shipto_country("Italy")
    chk("shipto sets translate target too (Italy -> it)",
        lh._TRANSLATE_TARGET["lang"] == "it")
    lh._set_shipto_country("United States")   # restore for later sections
    # every mapped country is a real _COUNTRY_META country (no typos)
    _bad = [c for c in lh._COUNTRY_LANG if c not in lh._COUNTRY_META]
    chk("translate map keys are all real countries", not _bad, str(_bad))
    # changing the target LANGUAGE drops the session caches (else already-seen
    # titles would keep showing the previous language after a country switch);
    # same-language calls keep the cache.
    lh._set_translate_target("United States")          # en
    lh._TRANSLATE_CACHE.clear(); lh._TRANSLATE_FAILED.clear()
    lh._TRANSLATE_CACHE["Vorhängeschloss"] = "Padlock"
    lh._TRANSLATE_FAILED.add("failed-title")
    lh._set_translate_target("United States")          # en again -> keep
    chk("translate: same-language target keeps the cache",
        lh._TRANSLATE_CACHE.get("Vorhängeschloss") == "Padlock"
        and "failed-title" in lh._TRANSLATE_FAILED)
    lh._set_translate_target("Germany")                # de -> clear
    chk("translate: language change clears cache + failed set",
        "Vorhängeschloss" not in lh._TRANSLATE_CACHE
        and not lh._TRANSLATE_FAILED and lh._TRANSLATE_TARGET["lang"] == "de")
    lh._set_translate_target("United States")          # restore for later tests
    lh._TRANSLATE_CACHE.clear(); lh._TRANSLATE_FAILED.clear()
    lh._set_shipto_country("United States")
    # the removed translate checkbox left no dangling method / cfg reads
    _tsrc = open(os.path.join(_bootstrap.REPO_ROOT, "lock_hunter.py"),
                 encoding="utf-8").read()
    chk("dead _toggle_translate removed", "def _toggle_translate" not in _tsrc)
    # the hide-old filter restores its saved state on launch (was save-only)
    chk("hide_old restores from cfg on init",
        'self.cfg.get("hide_old"' in _tsrc)
except Exception as e:
    chk("translate target by country", False, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------------- Compare unresolved id (6.1.x)
try:
    _info = {"aa11bb22": ("Abloy Protec2", "Black", "Black 2",
                          "https://lpubelts.com/locks/aa11bb22.html?name=x")}
    _known = lh._compare_display_row("aa11bb22", _info, "they")
    chk("compare: known id shows name + belt",
        _known[0] == "Abloy Protec2" and _known[1] == "Black 2", str(_known))
    _unk = lh._compare_display_row("3129ee7e", _info, "they")
    chk("compare: unknown id is HIDDEN (returns None)", _unk is None, str(_unk))
except Exception as e:
    chk("compare unresolved id", False, f"{type(e).__name__}: {e}")

# ------------------------------------------------- 404-site fixes (6.1.x)
# Tori.fi / Finn.no / Osta.ee / Yahoo JP — URLs + parsers rebuilt against
# markup captured LIVE (2026-08-11) in the user's browser.
try:
    # 1) shared recommerce parser: fixture mirrors the REAL tori card —
    # empty overlay anchor, title in <h2 id="search-ad-<id>-...">, bare
    # price span, CDN image (structure captured live).
    def _rc_card(host, iid, title, price):
        return (f'<article class="relative isolate sf-search-ad card">'
                f'<a class="sf-search-ad-link absolute inset-0 z-10" '
                f'href="https://www.{host}/recommerce/forsale/item/{iid}" '
                f'id="{iid}"></a><div><a href="https://www.{host}/recommerce'
                f'/forsale/item/{iid}" class="sf-ad-carousel-desktop-wrapper">'
                f'<img class="sf-ad-carousel-desktop-item" '
                f'src="https://img.tori.net/dynamic/default/item/{iid}/x"/>'
                f'</a></div><div class="m-8"><div class="flex font-bold">'
                f'<span>{price}</span></div>'
                f'<h2 class="h4" id="search-ad-{iid}-_R_2kuq_">{title}</h2>'
                f'</div></article>')
    _tori_html = ('<div class="sf-result-list">'
                  + _rc_card("tori.fi", "45418837", "ABUS Granit 37/55", "320 €")
                  + _rc_card("tori.fi", "45418838", "Polkupyörä", "50 €")
                  + '</div>')
    _rows_t = lh._parse_recommerce(_tori_html)
    chk("recommerce parser: both cards, titles from h2",
        len(_rows_t) == 2 and _rows_t[0][0] == "ABUS Granit 37/55",
        str(_rows_t))
    chk("recommerce parser: price + item url + image",
        _rows_t[0][1] == "320 €"
        and _rows_t[0][2] == "https://www.tori.fi/recommerce/forsale/item/45418837"
        and _rows_t[0][3].startswith("https://img.tori.net"), str(_rows_t[0]))
    _finn_html = _rc_card("finn.no", "472424678",
                          "ABUS Granit 37/55 hengelås", "45 000 kr")
    _rows_f = lh._parse_finn(_finn_html)
    chk("recommerce parser: finn kr prices too",
        len(_rows_f) == 1 and _rows_f[0][1] == "45 000 kr", str(_rows_f))

    # 2) URL builders hit the LIVE-verified formats
    _urls = []
    _real_scrape2 = lh._scrape_get
    lh._scrape_get = lambda url, *a, **k: (_urls.append(url), (200, _tori_html))[1]
    try:
        lh.search_tori_direct("ABUS Granit", lambda s: None)
        lh.search_finn_direct("ABUS Granit", lambda s: None)
        lh.search_osta_direct("ABUS Granit", lambda s: None)
    finally:
        lh._scrape_get = _real_scrape2
    chk("tori url: /recommerce/forsale/search",
        "tori.fi/recommerce/forsale/search?q=ABUS+Granit" in _urls[0], _urls[0])
    chk("finn url: /recommerce/forsale/search",
        "finn.no/recommerce/forsale/search?q=ABUS+Granit" in _urls[1], _urls[1])
    chk("osta url: fuseaction=search.search with q[q]",
        "osta.ee/?fuseaction=search.search&q%5Bq%5D=ABUS+Granit" in _urls[2],
        _urls[2])
    # tori probe end-to-end: matching card kept, junk card dropped
    lh._scrape_get = lambda url, *a, **k: (200, _tori_html)
    lh._probe_stats_reset()
    try:
        _got_t = lh.search_tori_direct("ABUS Granit", lambda s: None)
    finally:
        lh._scrape_get = _real_scrape2
    chk("tori probe: ABUS kept, bicycle dropped",
        len(_got_t) == 1 and _got_t[0]["title"] == "ABUS Granit 37/55",
        str([g["title"] for g in _got_t]))

    # 3) Yahoo JP: widened regex takes page.-host + query tails; the old
    # bare-host form still parses
    _yjp_html = (
        '<li class="Product"><a class="Product__titleLink" '
        'href="https://page.auctions.yahoo.co.jp/jp/auction/x123456789?query=1">'
        'ABUS Granit 37/55 南京錠</a><span class="Product__priceValue">'
        '¥3,500</span></li>'
        '<li class="Product"><a class="Product__titleLink" '
        'href="https://auctions.yahoo.co.jp/jp/auction/b987654321">'
        'ABUS Granit padlock</a><span class="Product__priceValue">'
        '¥2,000</span></li>')
    _rows_y = lh._parse_yahoo_jp(_yjp_html)
    chk("yahoo parser: page.-host + query tail parsed",
        len(_rows_y) == 2 and "page.auctions" in _rows_y[0][2]
        and "?" not in _rows_y[0][2], str(_rows_y))
    chk("yahoo parser: prices found", _rows_y[0][1].startswith("¥"), str(_rows_y[0]))
    # gated fetch wiring: the probe uses _yjp_fetch (not _scrape_get)
    _yurls = []
    _real_yjp = lh._yjp_fetch
    lh._yjp_fetch = lambda url, cb: (_yurls.append(url), (200, _yjp_html))[1]
    lh._probe_stats_reset()
    try:
        _got_y = lh.search_yahoo_jp_direct("ABUS Granit", lambda s: None)
    finally:
        lh._yjp_fetch = _real_yjp
    chk("yahoo probe: warmed-session fetch used + rows matched",
        len(_yurls) == 1 and "auctions.yahoo.co.jp/search/search?p=" in _yurls[0]
        and len(_got_y) == 2, f"{_yurls} {len(_got_y)}")
    # warm-up ordering on the yahoo session dict (shared engine)
    class _FakeSess2:
        def __init__(self): self.calls = []
        def get(self, url, **k):
            self.calls.append(url)
            class R: status_code = 200; text = "<html>ok</html>"
            return R()
        def close(self): pass
    lh._YJP_SESS["sess"] = _FakeSess2(); lh._YJP_SESS["warmed"] = False
    lh._yjp_fetch("https://auctions.yahoo.co.jp/search/search?p=x", lambda s: None)
    chk("yahoo warm-up: homepage first on the shared engine",
        lh._YJP_SESS["sess"].calls[0] == "https://auctions.yahoo.co.jp/"
        and len(lh._YJP_SESS["sess"].calls) == 2,
        str(lh._YJP_SESS["sess"].calls))
    lh._YJP_SESS["sess"] = None; lh._YJP_SESS["warmed"] = False

    # 4) osta parser: observed live link shape slug-NNNNNNNNN.html
    _osta_html = ('<a href="/abus-sildkraana-tali-telfer-2-tonni-256344868.html">'
                  '1 ABUS Sildkraana, tali, telfer 2 tonni</a>'
                  '<a href="/kiiver-abus-skurb-ace-s-55-59cm-255895665.html">'
                  'Kiiver Abus Skurb Ace</a>')
    _rows_o = lh._ld_or_anchor(
        _osta_html, "https://www.osta.ee",
        r'<a[^>]+href="(/[^"]*?-(\d{5,})[^"]*)"[^>]*>(.*?)</a>')
    chk("osta parser: live slug-id.html links parsed",
        len(_rows_o) == 2 and _rows_o[0][2].endswith("-256344868.html"),
        str(_rows_o))

    # 5) transport helper is a clean bool + startup line exists in source
    chk("_curl_cffi_active returns bool",
        isinstance(lh._curl_cffi_active(), bool))
    _src3 = open(os.path.join(_bootstrap.REPO_ROOT, "lock_hunter.py"),
                 encoding="utf-8").read()
    chk("startup transport log present", "Transport: curl_cffi" in _src3)
except Exception as e:
    chk("404-site fixes", False,
        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------------- AI cost wording (6.1.x)
# Ferf measured real AI searches at several dollars, not cents — every
# user-facing cost mention must say so, and the old wording must be gone.
try:
    _src2 = open(os.path.join(_bootstrap.REPO_ROOT, "lock_hunter.py"),
                 encoding="utf-8").read()
    chk("AI cost: 'few US cents' wording fully removed",
        "few US cents" not in _src2)
    chk("AI cost: confirm dialog says SEVERAL US DOLLARS",
        "SEVERAL US DOLLARS" in _src2)
    chk("AI cost: key dialog + help say several US dollars",
        _src2.count("several US dollars") >= 2)
    # Facebook popup: once-per-session flag + auto-uncheck gate exist
    chk("FB: once-per-session guard present", "_fb_prompt_shown" in _src2)
    chk("FB: search gate present", "_fb_gate_for_search" in _src2)
except Exception as e:
    chk("AI cost wording", False, f"{type(e).__name__}: {e}")

# ------------------------------------------------- "Never show again" (5.1.3)
try:
    conn = lh.db()
    chk("hidden_listings table exists",
        conn.execute("SELECT COUNT(*) FROM hidden_listings").fetchone()[0] == 0)
    # seed three listings; one carries eBay tracking junk in its live URL
    raw_ebay = ("https://www.ebay.com/itm/225573413511?_skw=x&hash=item123"
                "&itmmeta=01ABC&_sp=p2351460")
    for nm, u in [("Abloy PL341", "https://x.com/keep"),
                  ("ABUS E90", raw_ebay),
                  ("ASSA Twin", "https://y.com/a?utm_source=feed&id=77")]:
        lh._insert_listing_row(conn, nm, {"title": nm + " lock", "price": "10",
                                          "currency": "USD", "site": "eBay",
                                          "url": u, "shipping": "yes"})
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    # hide TWO specific listings, passing the RAW urls (as a UI row would)
    n_hidden = lh.hide_listings([raw_ebay, "https://y.com/a?utm_source=feed&id=77"],
                                conn=conn)
    conn.commit()
    chk("hide_listings hides exactly the given listings", n_hidden == 2)
    chk("hidden_count agrees", lh.hidden_count(conn=conn) == 2)
    # canonicalization: the stored hidden url must MATCH listings.url
    vis = list(conn.execute(
        "SELECT url FROM listings WHERE url NOT IN"
        " (SELECT url FROM hidden_listings)"))
    chk("display filter drops EXACTLY the two hidden listings",
        len(vis) == total - 2
        and "https://x.com/keep" in {v[0] for v in vis}
        and not any("ebay" in v[0] or "y.com" in v[0] for v in vis), str(vis))
    # a future scan re-finds the SAME eBay listing under different tracking
    before = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    lh._insert_listing_row(conn, "ABUS E90",
                           {"title": "ABUS E90 lock", "price": "10",
                            "currency": "USD", "site": "eBay",
                            "url": raw_ebay.replace("_skw=x", "_skw=refound"),
                            "shipping": "yes"})
    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    chk("re-found hidden listing dedupes to the same row", after == before)
    vis2 = list(conn.execute(
        "SELECT url FROM listings WHERE url NOT IN"
        " (SELECT url FROM hidden_listings)"))
    chk("…and STAYS hidden after the re-find", len(vis2) == len(vis))
    # metadata captured for a future 'manage hidden' view
    row = conn.execute("SELECT lock_name,title FROM hidden_listings"
                       " WHERE lock_name='ABUS E90'").fetchone()
    chk("hidden row remembers lock and title",
        row is not None and "E90" in row[1], str(row))
    # hiding the same listing twice is not an error and not a double-count
    lh.hide_listings([raw_ebay], conn=conn)
    chk("re-hiding is idempotent", lh.hidden_count(conn=conn) == 2)
    # junk input never raises, never counts
    chk("hide_listings ignores empty/None", lh.hide_listings(["", None]) == 0)
    # clear all restores everything
    cleared = lh.clear_hidden(conn=conn)
    conn.commit()
    chk("clear_hidden reports what it cleared", cleared == 2)
    chk("nothing hidden after clear", lh.hidden_count(conn=conn) == 0)
    vis3 = conn.execute(
        "SELECT COUNT(*) FROM listings WHERE url NOT IN"
        " (SELECT url FROM hidden_listings)").fetchone()[0]
    chk("all listings visible again", vis3 == after)
    conn.close()
except Exception as e:
    chk("never-show-again engine", False,
        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ---------------------------------------------------------------- build_prompt
try:
    pr = lh.build_prompt("Abloy PL341", "Both", True)
    chk("build_prompt returns str", isinstance(pr, str) and "Abloy PL341" in pr)
except Exception as e:
    chk("build_prompt", False, str(e))

# ---------------------------------- catalog sync prunes retired LPU locks
# (the "951 vs 943" ghost-lock bug: upsert-only kept locks LPU had removed)
try:
    ptmp = tempfile.mkdtemp()
    lh.APP_DIR = ptmp
    lh.DB_PATH = os.path.join(ptmp, "prune.db")
    lh.LOG_PATH = os.path.join(ptmp, "prune.log")
    lh.init_db()
    c = lh.db()
    # seed 3 GHOST lpu locks (as if a prior sync stored them) + a custom lock
    for i in range(3):
        c.execute("INSERT INTO locks(id,name,belt,source) VALUES(?,?,?, 'lpu')",
                  (f"ghost{i}", f"Ghost {i}", "Blue"))
    c.execute("INSERT INTO custom_locks(key,name,added_at) "
              "VALUES('custom:mine','My Custom Lock','now')")
    # a priority flag pointing at a ghost -> must be cleaned when it's pruned
    c.execute("INSERT INTO priority_locks(lock_id, added_at) VALUES('ghost0','now')")
    c.commit(); c.close()

    # an authoritative sync of 600 REAL locks (>= floor 500), none of them ghosts
    real_rows = [(f"real{i}", f"Real Lock {i}", "Orange", None, None, None, None)
                 for i in range(600)]
    n = lh._upsert_catalog_rows(real_rows, prune=True)
    c = lh.db()
    total = c.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
    ghosts = c.execute("SELECT COUNT(*) FROM locks WHERE id LIKE 'ghost%'").fetchone()[0]
    customs = c.execute("SELECT COUNT(*) FROM custom_locks").fetchone()[0]
    pri = c.execute("SELECT COUNT(*) FROM priority_locks").fetchone()[0]
    c.close()
    chk("authoritative sync pruned the 3 ghost locks", ghosts == 0, f"ghosts={ghosts}")
    chk("catalog count == the real dataset size (no inflation)", total == 600, str(total))
    chk("custom locks are NEVER pruned", customs == 1, str(customs))
    chk("priority flag on a pruned ghost is cleaned up", pri == 0, str(pri))

    # prune=False (the HTML-fallback path) must NOT delete anything
    c = lh.db()
    c.execute("INSERT INTO locks(id,name,belt,source) VALUES('ghostX','GX','Red','lpu')")
    c.commit(); c.close()
    lh._upsert_catalog_rows(real_rows, prune=False)   # same 600, no prune
    c = lh.db()
    stayed = c.execute("SELECT COUNT(*) FROM locks WHERE id='ghostX'").fetchone()[0]
    c.close()
    chk("prune=False leaves ghosts alone (fallback safety)", stayed == 1)

    # the FLOOR: a tiny authoritative batch (< 500) must NOT prune (truncated fetch)
    c = lh.db()
    before = c.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
    c.close()
    lh._upsert_catalog_rows(
        [("real0", "Real Lock 0", "Orange", None, None, None, None)], prune=True)
    c = lh.db()
    after = c.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
    c.close()
    chk("tiny batch below the floor does NOT wipe the catalog",
        after == before, f"{before}->{after}")
except Exception as e:
    chk("catalog prune", False, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")

# ------------------------------------------- hover-thumbnail cache cap (leak fix)
d = {}
for i in range(500):
    lh._lru_put(d, f"u{i}", object(), 250)
chk("thumb cache never exceeds the cap", len(d) == 250, str(len(d)))
chk("thumb cache keeps the MOST RECENT entries",
    "u499" in d and "u250" in d and "u0" not in d and "u249" not in d)
# re-inserting the newest key while at cap must not evict it to nothing
d2 = {f"u{i}": 1 for i in range(250)}
lh._lru_put(d2, "u249", 2, 250)
chk("re-put at cap keeps size and the key", len(d2) == 250 and d2["u249"] == 2)
# a tiny cap still works
d3 = {}
for i in range(5):
    lh._lru_put(d3, i, i, 1)
chk("cap of 1 keeps exactly the last", d3 == {4: 4})

# ------------------------------------------- log() never raises (release safety)
_real_log_path = lh.LOG_PATH
lh.LOG_PATH = "/nonexistent_dir_xyz/deep/nope.log"
try:
    r = lh.log("test line")
    chk("log() returns the line even when the file can't be written",
        isinstance(r, str) and "test line" in r)
except Exception as e:
    chk("log() never raises", False, str(e))
finally:
    lh.LOG_PATH = _real_log_path

print()
print(f"{'='*60}")
print(f"RESULT: {PASS} passed, {len(FAIL)} failed")
if FAIL:
    print("FAILURES:")
    for f in FAIL:
        print("  -", f)
    sys.exit(1)
print("ALL TESTS PASSED")
