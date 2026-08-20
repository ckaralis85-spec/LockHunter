"""Is this listing the lock you asked for, or just a title with the word in it.

Token matching gets you as far as 'the title contains every word of the
name'. That is not enough: a search for 'Segal' finds an Erich Segal novel,
'Bond' finds James Bond DVDs, 'Sol' finds sunglasses. So a title also has to
look like a LOCK.

Three ways it can qualify, in order:

  1. it carries a lock word - in any of the languages the app searches in,
     including Cyrillic, and including compound forms that a plain word list
     misses;
  2. or the SEARCH TERM already carried one, in which case the token match
     has done the constraining and this filter would only over-drop;
  3. or the title simply IS the lock's catalogue name, which is how most real
     listings for a specific lock read - terse, and with no lock word
     anywhere.

Against that there are three vetoes that no amount of lock context rescues:
a key blank, a parts-only lot, and a wrong-category item.

The same function decides what earns a place in the permanent price history
and what the 'Lock results only' box shows, so the two can never disagree.
"""
import re

from lockhunter.text.html_extract import _strip_css_junk
from lockhunter.text.normalise import _fold, _lock_tokens, _match_tokens


# Lock-context words across the languages of the marketplaces we probe. A
# listing whose title contains at least one of these is very likely an actual
# lock/key item — used to filter out same-name non-lock junk (e.g. a "Sol"
# lock model vs. "Sol" sunglasses). Folded (accent/case-stripped) for matching.
_LOCK_CONTEXT_WORDS = {
    # English
    "lock", "locks", "padlock", "padlocks", "cylinder", "cylinders", "deadbolt",
    "latch", "key", "keys", "keyed", "keyway", "lockset", "mortise", "mortice",
    "rim lock", "cam lock", "keycard", "locking", "locksmith", "safe",
    # written as one word by plenty of sellers. NOT a blanket "ends in lock"
    # rule — that would swallow block / clock / flock / warlock.
    "camlock", "camlocks", "keylock", "doorlock", "gunlock", "padlocked",
    # French
    "serrure", "serrures", "cadenas", "cle", "cles", "clef", "clefs", "verrou",
    "barillet", "cylindre", "gache", "goupille",
    # German
    "schloss", "schloesser", "vorhangeschloss", "vorhangschloss", "zylinder",
    "schluessel", "schliesszylinder", "riegel", "schliessanlage",
    # Spanish / Portuguese
    "cerradura", "cerraduras", "candado", "candados", "llave", "llaves",
    "bombin", "bombillo", "cilindro", "cadeado", "fechadura", "chave", "canhao",
    "trinco",
    # Italian
    "serratura", "lucchetto", "chiave", "chiavi", "cilindro", "catenaccio",
    # Dutch
    "slot", "sloten", "hangslot", "cilinder", "sleutel", "grendel",
    # Nordic
    "las", "hanglas", "nyckel", "nokkel", "sylinter", "lukko", "avain",
    "sylinteri", "cylinder",
    # Nordic additions: Danish/Norwegian key + padlock forms (as they fold),
    # Finnish padlock, Danish "security lock/cylinder"
    "nogle", "haengelas", "hengelas", "hanglaas", "riippulukko",
    "sikkerhedslas", "sikkerhedscylinder", "hengelaas", "kombinasjonslas",
    # Polish / Czech / Slovak / others
    "zamek", "klodka", "klucz", "wkladka", "wkladki", "bebenkowa", "zamok",
    "kljuc", "brava", "lokot", "kilit", "anahtar", "zamki", "cilindar",
    # Turkish
    "kilidi", "silindir",
    # Hungarian (Jófogás) — short words like "zar" match on word boundaries
    "lakat", "kulcs", "zarbetet", "hevederzar", "zar",
    # Lithuanian / Estonian / Latvian (Skelbiu, Osta, SS.com)
    "spyna", "raktas", "lukk", "tabalukk", "sledzene", "atslega",
    "piekarama atslega", "voti",
    # Romanian (OLX.ro)
    "lacat", "cheie", "broasca",
    # Icelandic (Bland.is)
    "hengilas", "lykill",
    # Serbian / Croatian (KupujemProdajem, Njuškalo)
    "katanac",
    # v7.0.2 (B19): compounds and inflections real listings use that the
    # boundary rules above could not see (each verified against titles for
    # catalog brands — ASSA/Ruko/TrioVing/Nemef/LIPS/FAB/Gerda/Abloy):
    # Swedish / Norwegian / Danish lock compounds (folded spellings)
    "dorrlas", "dorlas", "lashus", "laskista", "laskasse", "lasekasse",
    "tillhallarlas", "kodlas", "cykellas", "cylinderlas", "sylinderlas",
    "lassylinder", "laset", "lasen", "nycklar", "nokler", "nogler",
    # Dutch lock compounds
    "deurslot", "insteekslot", "cilinderslot", "kastslot", "meubelslot",
    "oplegslot", "kistslot", "bijzetslot", "veiligheidsslot", "fietsslot",
    # Czech / Slovak declensions (a bare "vlozka" is also an insole/insert,
    # so only the lock phrases count for it)
    "zamky", "zamku", "zamkem", "zamkov", "klic", "klice", "kluc", "kluce",
    "bezpecnostni vlozka", "cylindricka vlozka", "visaci zamek",
    # Polish / Finnish / Estonian / Hungarian plurals
    "klodki", "lukot", "lukon", "avaimet", "avaimia", "lukud", "votmed",
    "zarak",
}

# a few short ones need word-boundary care to avoid matching inside other words
# Lock words in scripts that _fold() would strip to nothing (Cyrillic, Hebrew,
# Greek, Japanese, Chinese) — matched against the RAW lowercased title instead.
# Helps listings that pair a Latin brand ("Ruko") with a native description,
# and whole-script titles on Yad2 / Buyee / Yahoo JP / Mercari / Taobao /
# Bazaraki / Kufar / Avito.
_LOCK_WORDS_CYRILLIC = (
    "ключалка", "катинар", "цилиндър", "цилиндр", "секрет", "брава",
    "замок", "замка", "патрон", "заключв", "ключ",
    # Serbian
    "катанац", "кључ",
    # Hebrew (Yad2)
    "מנעול", "מנעולים", "צילינדר", "מפתח",
    # Greek (Bazaraki)
    "κλειδαριά", "λουκέτο", "κλειδί", "κύλινδρος",
    # Japanese (Buyee / Yahoo / Mercari)
    "南京錠", "錠前", "鍵", "カギ", "シリンダー",
    # Chinese (Taobao)
    "挂锁", "锁芯", "钥匙", "门锁", "锁具", "锁",
)

# Words that legitimately match INSIDE longer words: compound-building
# languages (German/Dutch/Nordic/Finnish — "Türschloss", "munalukko",
# "nycklar") and Romance plurals/inflections. Everything NOT in this set
# matches on word boundaries only — substring matching is what let "lock"
# match inside "Blocking"/"Messerblock"/"klocki" and "lakat" (HU padlock)
# inside "filmplakat" (film poster).
_LOCK_COMPOUND_STEMS = (
    "schloss", "zylinder", "schluessel", "schlussel", "sleutel", "cilinder",
    "hangslot", "hanglas", "haengelas", "hengelas", "hanglaas", "hengelaas",
    "lukko", "avain", "nyckel", "sylinter", "klodka", "wkladk",
    "lucchett", "serratur", "cerradur", "candado", "cadeado", "fechadur",
    "padlock", "deadbolt", "cylinder", "cylindre", "cilindro",
    # v7.0.2: the Polish kłódk- stem (kłódka, kłódki, kłódkę, kłódką).
    # (Norwegian "sylinder" is deliberately NOT a stem — bremsesylinder is a
    # brake part; the lock compounds are listed as whole words above.)
    "klodk",
)

# 'safe' counts as a lock word ONLY in these real safe/vault phrases — bare
# "safe" is the most common ad-copy adjective there is ("Color-Safe",
# "Aquarium Safe", "100% SAFE" on eclipse glasses). Matched on word
# boundaries, so "Monkey safe" or "pole vault" can't sneak through.
_SAFE_LOCK_PHRASES = (
    "key safe", "gun safe", "wall safe", "fire safe", "fireproof safe",
    "floor safe", "home safe", "money safe", "digital safe", "safe lock",
    "safe box", "safe deposit", "safety deposit", "bank vault", "vault door",
    "vault lock",
)

# Inflection-friendly PREFIX stems: tokens beginning with these count
# (Hungarian/Polish/Romanian/etc. decline heavily — "lakatok", "kulcsokkal",
# "lacate", "verrous", "latches" must still read as lock words).
_LOCK_PREFIX_STEMS = (
    "kulcs", "klucz", "kljuc", "lacat", "chei", "broas", "verrou",
    "latch", "lockset", "keyway", "locksmith", "spyn",
    # v7.0.2: Turkish kilit-/anahtar- inflections (kilitler, anahtarlar…)
    "kilit", "anahtar",
)

# Key ACCESSORIES: a title whose only lock-ish evidence is "key(s)" plus one
# of these sells jewellery/merch for keys, not a lock (Cartier keyrings,
# keychain pendants, Schlüsselanhänger…).
_KEY_ACCESSORY_PHRASES = (
    "keyring", "key ring", "keychain", "key chain", "key fob", "key pouch",
    "key wallet", "key organizer", "key organiser", "schlusseletui",
    "sleuteletui", "porte-cles", "porte cles",
    "portachiavi", "llavero", "chaveiro", "sleutelhanger", "schlusselanhanger",
    "nyckelring", "brelok", "breloczek",
)

# Hardware/merch phrases where "lock/locking/key" is incidental: a title whose
# only evidence is a generic lock/key word AND one of these is junk
# ("Hex Lock Locking Nut", "Guitar Strap Locks", "Self Locking Zip Ties").
_LOCK_JUNK_PHRASES = (
    "locking nut", "lock nut", "locknut", "lock washer", "strap lock",
    "zip tie", "zip ties", "cable tie", "cable ties", "self locking",
    "self-locking", "rfid blocking", "toothpaste", "hair dye",
    "thread locker", "threadlocker", "loctite",
)

# The generic English words the two vetoes above apply to; every OTHER match
# (padlock, cylinder, serrure, Türschloss…) is specific enough to stand alone.
_LOCK_GENERIC_WORDS = {"lock", "locks", "locking", "key", "keys", "keyed"}

# Swedish/Norwegian "lås" folds to "las" — which is also the Spanish article
# ("Dejo LAS medidas") and half of "LAS Vegas". On its own it means nothing,
# so it only counts when the title carries some other Nordic marker.
# NB: no "for", "med", "av", "st" or "vintage" here — each is an ordinary
# English word, and together they made "LAS VEGAS neon sign for man cave" and
# "Las Palmas travel poster, av 1970" read as Swedish "lås" listings.
_NORDIC_MARKERS = frozenset((
    "och", "utan", "till", "nyckel", "nycklar",
    "nokkel", "nokler", "gammalt", "gammal", "gamla", "gammel", "aldre",
    "saljes", "salges", "begagnad", "brukt", "brugt", "massing", "gjutjarn",
    "stort", "litet", "antikt", "skick", "lasbart", "hanglas", "cylinderlas",
))

# Titles that belong to a DIFFERENT product world. These are checked before
# any lock word is looked for, because the problem they solve is listings that
# genuinely contain a lock word while being nothing to do with locks:
# firearms rail accessories ("M-LOK", "3-Slot Picatinny Rail"), car parts
# (German "…zylinder" compounds are brake/clutch cylinders; "keyless remote",
# "central locking"), DVD cases with an "M-LOCK hub", locking NUTS, and prints
# of a Königs-SCHLOSS (German "Schloss" is both a lock and a castle).
# Matched on word boundaries so "cogwheel cylinder" — a real Mul-T-Lock — is
# not mistaken for an automotive "wheel cylinder".
_WRONG_CATEGORY_TERMS = (
    # firearms / airsoft rail accessories
    "picatinny", "m lok", "mlok", "keymod", "key mod", "handguard",
    "hand guard", "rail section", "rail cover",
    "slot rail", "barrel nut", "qd swivel", "airsoft",
    "optic mount", "t nut",
    # vehicle parts, keys and remotes
    "dichtungssatz", "land rover", "lock actuator", "door lock actuator",
    "tailgate", "liftgate", "funkschlussel", "funk schlussel",
    "ignition barrel", "keyless remote",
    "remote fob", "fob entry", "key remote",
    "centralna brava",
    "wheel cylinder", "slave cylinder", "brake cylinder",
    "hovedcylinder", "pneumatik cylinder", "pneumatic cylinder",
    "hydraulic cylinder",     # media, cards, packaging
    "dvd case", "cd case", "blu ray", "trading card", "weiss schwarz",
    "booster box", "booster pack", "treble clef",
    "45 rpm", "33 rpm", "vinyl record", "vinyl lp", "hinged mint",
    "key value", "scv",
    "postkarte",
    # fasteners
    "flange nut", "stover nut", "nyloc",
    # prints and pictures of castles (Schloss = lock AND castle)
    "kupferstich", "stadtansicht", "radierung", "lithographie",
    "ansichtskarte",
    "schlossbrucke", "schlosskirche", "schlossgarten", "schlosspark",
    "schlossplatz", "schlosshotel", "schlossruine",
    # door-closer / appliance hardware
    "turschliesser", "food processor",
    "kitchenaid",
    # Unmistakably-not-a-lock product nouns. A catalogue name like "Sol 2500"
    # or "Viro Panther" collides with ordinary consumer goods, and those
    # titles carry no lock word to reject them by — so name the goods.
    # Everything here is a word a genuine lock listing essentially never uses.
    "necklace", "pendant", "jewelry", "jewellery", "earrings", "bracelet",
    "charm bracelet", "keepsake",
    "sunglasses", "sunglass", "eyeglasses", "spectacles",
    "perfume", "cologne", "eau de toilette", "mascara", "lipstick",
    "shampoo", "conditioner",
    "jersey", "sneakers", "trainers", "hoodie", "t shirt", "tee shirt",
    "leggings", "swimsuit", "handbag", "wallet purse",
    "poster print", "wall art", "canvas print",
    "headphones", "earbuds", "smartphone", "tablet pc", "laptop",
    "power inverter", "inverter", "power bank",
    "guitar", "ukulele", "drone", "jigsaw puzzle", "lego", "plush toy",
    "action figure", "bike helmet", "bicycle helmet", "cycling helmet",
)

# Compound words that can only be one thing, so they're matched as substrings
# (German glues them together: RADbremsZYLINDER, ZylinderKOPFhaube). They are
# long and unambiguous enough that a substring match is safe.
_WRONG_CATEGORY_STEMS = (
    "bremszylinder", "geberzylinder", "nehmerzylinder", "zylinderkopf",
    "radzylinder", "hauptzylinder", "kupplungszylinder", "arbeitszylinder",
)

def _wrong_product_category(title):
    """True when a title is plainly a different kind of product. Checked
    first, so a lock word appearing inside it can't rescue it. Phrases match
    on word boundaries (so a Mul-T-Lock "cogwheel cylinder" isn't read as an
    automotive "wheel cylinder") with an optional plural s ("DVD cases",
    "flange nuts"); the compound stems match anywhere."""
    folded = _fold(title)
    for st in _WRONG_CATEGORY_STEMS:
        if st in folded:
            return True
    tl = " " + re.sub(r"[^a-z0-9]+", " ", folded) + " "
    for t in _WRONG_CATEGORY_TERMS:
        if f" {t} " in tl or f" {t}s " in tl:
            return True
    return False

def _has_lock_context(title):
    """True if the title looks like an actual lock/key listing (contains a
    lock-context word in any supported language). Precision rules:
    - compound stems match inside words (Germanic/Nordic/Finnish compounds);
    - every other word must stand alone on word boundaries;
    - bare 'safe' never counts — only real safe/vault phrases do;
    - a title whose ONLY evidence is generic 'lock/key' words is rejected
      when it also carries key-accessory (keyring/keychain) or hardware-junk
      (locking nut / zip tie / strap lock) vocabulary;
    - Hungarian 'lakat' (padlock) matches standalone or as a compound suffix
      ('fuggolakat') but never inside '…plakat' (poster)."""
    raw = str(title or "").lower()
    # Non-Latin lock words first: _fold() strips these scripts entirely, so
    # the category veto below can only see a title's Latin fragment — and a
    # Russian or Japanese listing that plainly says "padlock" must not be
    # thrown away because an English word elsewhere in it looks industrial.
    for w in _LOCK_WORDS_CYRILLIC:
        if w in raw:
            return True
    if _wrong_product_category(title):
        return False                    # a different product entirely
    tl = _fold(title)
    if not tl:
        return False
    # Neutralize key-ACCESSORY vocabulary FIRST (keyring / Schlüsselanhänger /
    # porte-clés…): matching then runs on what remains, so an accessory-only
    # title has no lock evidence left in ANY language, while a real "padlock
    # with keyring" still passes via its own words.
    tl = tl.replace("-", " ")
    had_accessory = False
    for p in _KEY_ACCESSORY_PHRASES:
        pp = p.replace("-", " ")
        if pp in tl:
            tl = tl.replace(pp, " ")
            had_accessory = True
    tls = " " + re.sub(r"[^a-z0-9]+", " ", tl) + " "
    if any(" " + p + " " in tls for p in _SAFE_LOCK_PHRASES):
        return True
    words = set(re.split(r"[^a-z0-9]+", tl))
    generic_hit = False
    for w in _LOCK_CONTEXT_WORDS:
        if w == "safe":
            continue                    # phrases-only (checked above)
        if " " in w or "-" in w:
            if w.replace("-", " ") in tl:
                return True
        elif w == "lakat":
            if any((t.startswith("lakat")
                    or (t.endswith("lakat") and not t.endswith("plakat")))
                   for t in words):
                return True
        elif w == "las":
            # Swedish "lås" only — needs a second Nordic word to be believed
            if w in words and (words & _NORDIC_MARKERS):
                return True
        elif w in _LOCK_GENERIC_WORDS:
            if w in words:
                generic_hit = True      # decided after the loop (junk veto)
        elif w in _LOCK_COMPOUND_STEMS:
            if w in tl:
                return True
        elif w in words:                # word boundary for everything else
            return True
    for stem in _LOCK_COMPOUND_STEMS:   # stems not in the word list proper
        if stem in tl:
            return True
    for tok in words:                   # declined forms: lakatok, kulcsokkal,
        for p in _LOCK_PREFIX_STEMS:    # lacate, verrous, latches…
            if tok.startswith(p):
                return True
    if generic_hit:
        # A title that carried key-ACCESSORY vocabulary and whose only
        # remaining evidence is a generic "key"/"keys" is an accessory: "key
        # pouch for car keys" left "for car keys" behind and passed.
        if had_accessory:
            return False
        return not any(p in tl for p in _LOCK_JUNK_PHRASES)
    return False

# ---------------------------------------------------------------------------
# "Blank key" junk: listings selling a KEY BLANK / uncut key / key-cutting
# service FOR a lock. They match the lock's name and contain a key word, so
# they slip past the lock-context filter — but the PRODUCT is a key, not the
# lock. We match only UNAMBIGUOUS multilingual key-blank vocabulary — phrasing
# a listing for the actual lock essentially never uses — so hiding these does
# not drop real locks (a lock sold "with a key" / "2 keys included" contains
# none of these phrases). Folded (ASCII) terms are tested against _fold(title);
# the raw list covers scripts _fold() would strip (Cyrillic / CJK).
_KEYBLANK_TERMS = (
    # English
    "blank key", "key blank", "keyblank", "blank keys", "key blanks",
    "uncut key", "uncut keys", "uncut blank", "cut to code", "cut to card",
    "key cutting", "keys cut", "cut your own key", "key cut to code",
    # German — Schlüsselrohling / Rohling
    "schlusselrohling", "schluesselrohling", "schlusselrohlinge", "rohling",
    # French — clé/clef vierge, ébauche de clé
    "cle vierge", "clef vierge", "cles vierges", "clefs vierges",
    "ebauche de cle", "ebauche de clef", "ebauche",
    # Spanish — llave virgen / en bruto / sin cortar
    "llave virgen", "llaves virgenes", "llave en bruto", "llave sin cortar",
    "llave bruta",
    # Portuguese — chave virgem / bruta
    "chave virgem", "chave bruta",
    # Italian — chiave grezza / vergine
    "chiave grezza", "chiavi grezze", "chiave vergine",
    # Dutch — blanco/blank sleutel, ongesneden
    "blanco sleutel", "sleutel blanco", "sleutel blank", "sleutelblank",
    "ongesneden sleutel",
    # Nordic — nyckelämne / nøkkelemne / nøgleemne
    "nyckelamne", "nyckelamnen", "nokkelemne", "nogleemne",
    # Finnish — avainaihio
    "avainaihio",
    # Polish — klucz surowy / półsurówka
    "klucz surowy", "polsurowka", "surowka klucza",
    # Czech / Slovak — polotovar klíče
    "polotovar klice", "klic polotovar", "polotovar kluca",
    # Turkish — anahtar taslağı
    "anahtar taslagi",
)

_KEYBLANK_RAW = (
    # Russian / Ukrainian / Bulgarian — заготовка (ключа), болванка
    "заготовка ключа", "ключ заготовка", "заготовка", "болванка",
    "заготівка ключа",
    # Japanese — ブランクキー / キーブランク / 鍵ブランク
    "ブランクキー", "キーブランク", "鍵ブランク",
    # Chinese — 钥匙胚 / 毛坯钥匙 / 钥匙坯 / 鑰匙胚
    "钥匙胚", "毛坯钥匙", "钥匙坯", "鑰匙胚",
)

# Inclusion markers: when a key term is preceded/attached by one of these, the
# key is an ACCESSORY of a lock that's also in the title ("padlock WITH 2 keys",
# "lock, keys included", "mit Schlüssel", "avec clé", "con llave", "med nøgle"),
# so the listing IS the lock — keep it. A KEY-PRODUCT title instead reads
# "blank key FOR <lock>" and carries no such marker.
_KEY_INCL_PADDED = (" with ", " w/ ", " avec ", " mit ", " con ", " met ",
                    " med ", " comes with ", " incl ", " inkl ")

_KEY_INCL_SUB = ("included", "includes", "including", "inclusive", "inklusive",
                 "inklusiv", "inclus", "incluye", "incluida", "incluido",
                 "compreso", "compresa", "complete with", "e chiave",
                 "und schlussel", "en sleutel", "og nogle", "och nyckel")

_KEY_INCL_RAW = ("付き", "付属", "込み", "с ключом", "с ключами", "в комплекте")

# ---------------------------------------------------------------------------
# "Parts only" junk: loose pins, wafers, springs and pinning kits. They carry
# the lock's exact name (a bag of Medeco Biaxial bottom pins really is for a
# Medeco Biaxial) and read as a lock listing in every other way, but the
# PRODUCT is a handful of components, not a lock.
#
# The vocabulary below is deliberately narrow: every entry names a specific
# component or kit. Pin COUNTS — the way locks are normally described — are
# untouched, so "6-Pin Cal Royal cylinder", "Biaxial (≥ 5 pins)" and
# "6 pin with 4 key pins" all still read as locks. Generic words like "pin",
# "pins", "wafer" and "spring" are never matched on their own.
_PARTS_ONLY_TERMS = (
    # loose pins, by the names only a parts listing uses
    "bottom pin", "bottom pins", "top pin", "top pins",
    "master pin", "master pins", "driver pin", "driver pins",
    "spool pin", "spool pins", "serrated pin", "serrated pins",
    "mushroom pin", "mushroom pins", "master wafer", "master wafers",
    # springs
    "top spring", "top springs", "driver spring", "driver springs",
    # kits and bench kit
    "pinning kit", "pin kit", "rekey kit", "rekeying kit",
    "repin kit", "repinning kit", "pinning tray", "pin tray",
    "pinning mat", "plug follower", "pinning block",
    # German / Dutch parts vocabulary
    "kernstifte", "gehausestifte", "steuerstifte", "stiftpaket",
    "kernstift", "gehausestift",
)

# …unless the listing is plainly a LOCK that happens to mention parts
# ("cylinder with spare bottom pins", "deadbolt + pinning kit"). Same idea as
# the key-blank filter's "keys included" escape hatch.
_PARTS_WITH_LOCK = (
    "cylinder", "deadbolt", "padlock", "mortise", "rim cyl", "knob",
    "lever set", "door lock", "cam lock", "camlock", "lockset",
)

def _is_parts_only(title):
    """True when the listing is selling lock COMPONENTS rather than a lock.

    Kept deliberately conservative: it needs one of the specific component
    phrases above, and it stands down when the title also names an actual
    lock body — so a cylinder sold with a bag of spare pins survives, while
    '10 Medeco Security Locks TP-F53-5Q … Broached Bottom Pins' does not."""
    folded = _fold(title)
    if not folded:
        return False
    norm = " " + re.sub(r"[^a-z0-9]+", " ", folded).strip() + " "
    if not any(f" {t} " in norm for t in _PARTS_ONLY_TERMS):
        return False
    # names an actual lock body too -> it's a lock, keep it
    return not any(f" {w} " in norm or w in folded
                   for w in _PARTS_WITH_LOCK)

def _is_key_blank(title):
    """True if the title is selling a KEY BLANK / uncut key / key-cutting
    service (it matches the lock's name but is NOT the lock). Uses unambiguous
    multilingual key-blank vocabulary, and KEEPS a listing when the key is
    presented as an included accessory of a lock ('padlock with 2 uncut keys',
    'keys included') — so real locks that ship with blank keys aren't dropped."""
    raw = str(title or "").lower()
    has_term = any(t in raw for t in _KEYBLANK_RAW)
    folded = _fold(title)
    if not has_term and folded:
        has_term = any(t in folded for t in _KEYBLANK_TERMS)
    if not has_term:
        return False
    # The key is an included accessory of a lock -> real lock, keep it.
    norm = " " + re.sub(r"[^a-z0-9/]+", " ", folded).strip() + " "
    if any(m in norm for m in _KEY_INCL_PADDED):
        return False
    if any(m in norm for m in _KEY_INCL_SUB):
        return False
    if any(m in raw for m in _KEY_INCL_RAW):
        return False
    return True

# ---------------------------------------------------------------------------
# Foreign-title glossary: annotate common non-English lock/condition words with
# a short English gloss FOR DISPLAY ONLY. It never changes the stored title or
# any filter — the filters read the raw title before this runs. English titles
# get nothing (the glossary holds only non-English terms). Single-word keys are
# matched whole-word (so "ny"=new can't fire inside "funny"); multi-word keys
# are matched as substrings of the folded title; the raw map covers Cyrillic
# that _fold() would strip.
_TITLE_GLOSSARY = {
    # lock/key nouns & key phrases (put phrases first so they win)
    "mit schlussel": "with key", "ohne schlussel": "no key",
    "avec cle": "with key", "sans cle": "no key",
    "con llave": "with key", "sin llave": "no key",
    "con chiave": "with key", "senza chiave": "no key",
    "met sleutel": "with key", "zonder sleutel": "no key",
    "med nyckel": "with key", "med nokkel": "with key", "med nogle": "with key",
    "z kluczem": "with key", "bez klucza": "no key",
    "vorhangeschloss": "padlock", "vorhangschloss": "padlock",
    "hangeschloss": "padlock", "hangschloss": "padlock",
    "schloss": "lock", "schlussel": "key", "schlussels": "keys",
    "zylinder": "cylinder", "schliesszylinder": "cylinder",
    # German compound cylinder vocabulary (very common on eBay.de listings)
    "profilzylinder": "profile cylinder", "doppelzylinder": "double cylinder",
    "kurzzylinder": "short cylinder", "halbzylinder": "half cylinder",
    "turzylinder": "door cylinder", "knaufzylinder": "knob cylinder",
    "turschloss": "door lock", "sicherheitsschloss": "security lock",
    "schliessanlage": "locking system", "mehrschlussel": "extra keys",
    "zusatzschlussel": "extra keys", "stiftig": "pins", "messing": "brass",
    "gleichschliessend": "keyed alike", "verschieden": "various",
    "konvolut": "lot", "sammlung": "collection", "ovp": "orig. packaging",
    "cadenas": "padlock", "serrure": "lock", "cle": "key", "clef": "key",
    "cles": "keys", "clefs": "keys", "cylindre": "cylinder",
    "verrou": "bolt lock", "laiton": "brass",
    "candado": "padlock", "cerradura": "lock", "llave": "key", "llaves": "keys",
    "bombin": "cylinder", "cilindro": "cylinder", "cerrojo": "bolt lock",
    "laton": "brass", "coleccion": "collection",
    "lucchetto": "padlock", "serratura": "lock", "chiave": "key",
    "chiavi": "keys", "ottone": "brass", "lotto": "lot",
    "collezione": "collection",
    # Portuguese (Mercado Libre Brazil)
    "cadeado": "padlock", "fechadura": "lock", "chave": "key",
    "chaves": "keys", "latao": "brass",
    "hangslot": "padlock", "slot": "lock", "sleutel": "key",
    "sleutels": "keys", "cilinder": "cylinder", "cilinderslot": "cylinder lock",
    "deurslot": "door lock", "verzameling": "collection",
    "hanglas": "padlock", "hengelas": "padlock", "hangelas": "padlock",
    "riippulukko": "padlock", "lukko": "lock", "nyckel": "key",
    "nycklar": "keys", "nokkel": "key", "nogle": "key",
    "avain": "key", "avaimet": "keys", "klodka": "padlock", "zamek": "lock",
    "klucz": "key", "klucze": "keys", "wkladka": "cylinder",
    "mosiadz": "brass", "kolekcja": "collection",
    # condition
    "gebraucht": "used", "neuwertig": "like new", "neu": "new",
    "gebrauchsspuren": "wear", "selten": "rare", "defekt": "faulty",
    "occasion": "used", "neuf": "new", "ancien": "old", "ancienne": "old",
    "casse": "broken",
    "usado": "used", "nuevo": "new", "antiguo": "old", "antigua": "old",
    "raro": "rare", "novo": "new", "antigo": "old",
    "usato": "used", "nuovo": "new", "funzionante": "working",
    "antico": "old", "antica": "old",
    "gebruikt": "used", "nieuw": "new", "zeldzaam": "rare", "oud": "old",
    "begagnad": "used", "brukt": "used", "brugt": "used", "sallsynt": "rare",
    "gammal": "old", "gammel": "old",
    "kaytetty": "used", "uusi": "new", "vanha": "old",
    "uzywany": "used", "nowy": "new", "rzadki": "rare", "stary": "old",
    "zabytkowy": "antique",
}

_TITLE_GLOSSARY_RAW = {
    # Cyrillic (substring match, so stems cover the case endings)
    "навесной замок": "padlock", "входная дверь": "front door",
    "б/у": "used", "бу": "used",
    "новый": "new", "редкий": "rare", "рабочий": "working",
    "старинный": "antique", "замок": "lock", "ключи": "keys", "ключ": "key",
    "цилиндр": "cylinder", "латунь": "brass",
    "врезной": "mortise", "сувальдн": "lever lock", "защёлк": "latch",
    "защелк": "latch", "дверн": "door", "дверь": "door",
    "гаражн": "garage", "универсал": "universal",
    # Japanese (Yahoo Auctions / Mercari / Buyee)
    "南京錠": "padlock", "錠前": "lock", "鍵": "key", "中古": "used",
    "新品": "new", "未使用": "unused", "真鍮": "brass",
    # Chinese (Taobao) — longer phrases first so "挂锁" wins before "锁"
    "挂锁": "padlock", "钥匙": "key", "全新": "new", "二手": "used",
    "黄铜": "brass", "锁": "lock",
}

def _glossed_title(title):
    """Title with a compact English gloss of foreign lock/condition terms
    appended, for DISPLAY ONLY (does not change the stored title or filters).
    e.g. 'Vorhängeschloss gebraucht mit Schlüssel' ->
    '… · [with key, padlock, used]'. Returns the title unchanged if nothing
    foreign is recognized."""
    t = str(title or "")
    if not t.strip():
        return t
    raw = t.lower()
    folded = _fold(t)
    words = set(re.split(r"[^a-z0-9]+", folded))
    glosses, seen = [], set()

    def add(g):
        if g not in seen:
            seen.add(g)
            glosses.append(g)

    for key, g in _TITLE_GLOSSARY_RAW.items():
        if key in raw:
            add(g)
    for key, g in _TITLE_GLOSSARY.items():
        if len(glosses) >= 5:
            break
        if " " in key:
            if key in folded:
                add(g)
        elif key in words:
            add(g)
    # "key" is redundant once "with key" / "no key" is shown.
    if ("with key" in seen or "no key" in seen) and "key" in glosses:
        glosses.remove("key")
    # likewise "lock" is redundant next to "padlock", and "key" next to "keys"
    # (e.g. Chinese "挂锁" also contains "锁"; Cyrillic "ключи" contains "ключ")
    if "padlock" in seen and "lock" in glosses:
        glosses.remove("lock")
    if "keys" in seen and "key" in glosses:
        glosses.remove("key")
    if "front door" in seen and "door" in glosses:
        glosses.remove("door")
    if not glosses:
        return t
    return t + "   ·  [" + ", ".join(glosses[:5]) + "]"

def _search_has_lock_word(lock_name):
    """If the user's own search term already includes a lock word (e.g. they
    typed 'Abloy padlock'), the token match already constrains to locks, so we
    skip the extra context filter to avoid over-dropping."""
    return _has_lock_context(lock_name)

_SEARCH_LOCKWORD_MEMO = {}      # lock_name -> bool; the answer is the same for

_MODEL_NAME_RE = re.compile(r"\d")

def _title_is_the_named_lock(lock_name, title):
    """True when the title is, in substance, just this lock's catalogue name.

    Most real listings for a specific lock are terse — "Abloy Protec2 CY322",
    "Medeco Biaxial Original", "EVVA 3KS" — and say no lock word anywhere.
    Requiring one threw away the majority of genuine hits for any lock whose
    own name doesn't contain "lock"/"padlock"/"cylinder".

    Two conditions keep this from letting junk back in:
      * the name must be DISTINCTIVE — at least two words, with a model-number
        word among them (a digit) or a word long enough not to be a coincidence.
        A one-word catalogue name like "Bond" never qualifies.
      * the name must appear as a contiguous phrase, with at most three other
        words in the title. "Sol 2500 solar eclipse sunglasses" is stopped by
        the wrong-category veto, which runs before this is ever consulted.
    """
    nf, tf = _fold(lock_name), _fold(title)
    if not nf or not tf:
        return False
    parts = nf.split()
    if len(parts) < 2:
        return False
    if not any(_MODEL_NAME_RE.search(p) or len(p) >= 6 for p in parts):
        return False
    if f" {nf} " not in f" {tf} ":
        return False
    return len(tf.split()) - len(parts) <= 3

def _looks_like_lock_listing(lock_name, title, site):
    """The same test the 'Lock results only' display filter applies — the two
    are kept character-for-character equivalent (raw title to _is_key_blank,
    CSS-stripped title to _has_lock_context) so history and the screen can
    never disagree. Used to decide what earns a place in the PERMANENT price
    history (see _insert_listing_row)."""
    if str(site or "") == "LPU Lock Bazaar":
        return True                        # curated: always a real lock
    t = str(title or "")
    if _is_key_blank(t) or _is_parts_only(t):
        return False
    key = str(lock_name or "")
    has_word = _SEARCH_LOCKWORD_MEMO.get(key)
    if has_word is None:
        if len(_SEARCH_LOCKWORD_MEMO) > 4000:
            _SEARCH_LOCKWORD_MEMO.clear()
        has_word = _SEARCH_LOCKWORD_MEMO[key] = _search_has_lock_word(key)
    if has_word:
        return True
    clean = _strip_css_junk(t)
    if _has_lock_context(clean):
        return True
    # last chance: the title IS the lock's name (see above). Never reached for
    # a title the category veto has already rejected.
    return (not _wrong_product_category(clean)
            and _title_is_the_named_lock(key, clean))
