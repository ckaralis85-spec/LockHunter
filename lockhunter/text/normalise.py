"""Making a seller's title comparable to a catalogue name.

The hard part of this app is not finding listings, it is deciding whether a
listing is the lock you asked for. A Swedish seller writes 'Abloy las', a
German one writes 'ABUS Schloss 83/45', an eBay title glues the size on as
'8345', and half the world spells Mul-T-Lock four different ways.

So a name is folded (accents dropped, case removed, non-Latin scripts turned
into spaces rather than deleted, which used to glue neighbouring words
together), brand nicknames are collapsed to one canonical token, and sizes
like 83/45 are joined at a private seam character so 8345 and 83/45 match
while 83 alone does not.

The alias tables are used two ways and the difference matters: at MATCH time
any alias in a title satisfies that brand token, and at QUERY time each alias
becomes an extra search. Both are boundary-guarded - an alias only counts as
a brand when it stands alone as a word.
"""
import datetime
import re
import unicodedata


# Lock brands mapped to their country of origin / primary market. Used to steer
# searches toward the marketplaces and language where a given lock is most
# likely to appear secondhand. Keys are lowercase brand tokens matched against
# the start of the lock name. This is guidance for the AI, not a hard filter.
BRAND_ORIGINS = {
    "abloy": "Finland", "sento": "Finland",
    "assa": "Sweden", "ruko": "Denmark/Sweden", "trioving": "Norway",
    "assa abloy": "Sweden",
    "bks": "Germany", "dom": "Germany", "abus": "Germany", "burg": "Germany",
    "burg-wächter": "Germany", "ces": "Germany", "evva": "Austria",
    "winkhaus": "Germany", "wilka": "Germany", "zeiss": "Germany",
    "cawi": "Germany", "wittkopp": "Germany", "carl wittkopp": "Germany",
    "mauer": "Germany", "kromer safe": "Germany",
    "ikon": "Germany", "kaba": "Switzerland/Germany", "dorma kaba": "Switzerland/Germany",
    "gege": "Austria", "kromer": "Germany", "zi ikon": "Germany",
    "mottura": "Italy", "cisa": "Italy", "iseo": "Italy", "securemme": "Italy",
    "viro": "Italy", "mia": "Italy", "potent": "Italy",
    "fichet": "France", "bricard": "France", "vachette": "France",
    "pollux": "France", "heracles": "France", "muel": "France",
    "mul-t-lock": "Israel", "multlock": "Israel", "rav bariah": "Israel",
    "lips": "Netherlands", "nemef": "Netherlands", "oxloc": "Netherlands",
    "lockwood": "Australia", "gainsborough": "Australia", "brava": "Australia",
    "whitco": "Australia",
    "medeco": "USA", "sargent": "USA", "corbin": "USA", "russwin": "USA",
    "corbin russwin": "USA", "schlage": "USA", "kwikset": "USA",
    "american lock": "USA", "master lock": "USA", "best": "USA", "arrow": "USA",
    "s&g": "USA", "sargent and greenleaf": "USA", "yale": "USA/UK",
    "chubb": "UK", "union": "UK", "era": "UK", "squire": "UK", "ingersoll": "UK",
    "banham": "UK", "asec": "UK",
    "goal": "Japan", "miwa": "Japan", "west": "Japan", "showa": "Japan",
    "guli": "China", "wafangdian": "China",
    "border": "Russia", "kerberos": "Russia", "guardian": "Russia",
    "titan": "Russia/Ukraine",
    "robur": "Sweden", "rosengrens": "Sweden",
    "tesa": "Spain", "azbe": "Spain", "fac": "Spain", "ucem": "Spain",
    "lince": "Spain",
    "lob": "Poland", "lobix": "Poland", "gerda": "Poland", "bordo": "Poland",
    "metalplast": "Poland", "zamki": "Poland",
    "abus pl": "Poland",
    "portugal": "Portugal", "jma": "Spain", "stv": "Portugal",
    "kale": "Turkey", "kale kilit": "Turkey", "srannaz": "Turkey",
    "rostex": "Czechia", "tokoz": "Czechia", "fab": "Czechia",
    "hefele": "Slovakia",
    "vagner": "Croatia",
}

def _origin_for_lock(lock_name):
    """Best-guess country of origin for a lock name, matched by brand prefix.
    Returns a country string (a key of COUNTRY_MARKETS) or ''. Longer brand
    keys are tried first so 'assa abloy' beats 'assa', 'dorma kaba' beats 'kaba'."""
    n = (lock_name or "").strip().lower()
    for brand in sorted(BRAND_ORIGINS, key=len, reverse=True):
        if n.startswith(brand):
            return BRAND_ORIGINS[brand]
    # also allow the brand to appear as a standalone word anywhere in the name
    tokens = set(re.split(r"[^a-z0-9&]+", n))
    for brand in sorted(BRAND_ORIGINS, key=len, reverse=True):
        if " " not in brand and brand in tokens:
            return BRAND_ORIGINS[brand]
    return ""

def _fold(s):
    """Accent- and case-insensitive text for MATCHING only ('Sémag' ->
    'semag'). Display always keeps the real accented name. Letters that do NOT
    decompose to ASCII under NFKD (ø, æ, ł, ß, ...) are mapped explicitly
    first — otherwise NFKD+ascii would strip them entirely and Scandinavian /
    Polish words like 'nøkkel' or 'kłódka' would fold to 'nkkel' / 'kodka' and
    never match."""
    s = str(s or "")
    for a, b in (("ø", "o"), ("Ø", "o"), ("æ", "ae"), ("Æ", "ae"),
                 ("œ", "oe"), ("Œ", "oe"), ("ß", "ss"), ("ł", "l"),
                 ("Ł", "l"), ("đ", "d"), ("Đ", "d"), ("ð", "d"), ("Ð", "d"),
                 ("þ", "th"), ("Þ", "th"), ("ı", "i")):
        if a in s:
            s = s.replace(a, b)
    import unicodedata
    s = unicodedata.normalize("NFKD", s)
    # Combining accents are DROPPED (é -> e, so 'Sémag' stays one word), but
    # whole non-Latin characters become a SPACE rather than vanishing:
    # deleting them glued neighbouring words together, so "ALPHA、南京錠、
    # No.1000" folded into a single run and word-boundary matching failed on
    # every CJK / Cyrillic / Greek title.
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = "".join(c if ord(c) < 128 else " " for c in s)
    # C0 controls become spaces too (v7.0.2): a marketplace title can carry
    # one, and \x01 is the size-seam marker _match_tokens works with.
    s = re.sub(r"[\x00-\x1f]", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()

# A size delimiter that _norm_sizes removed. Kept ONLY in the matching copy
# of a title (_match_tokens) so the boundary rules in _token_occurs can tell a
# real digit neighbour ("6000" around "600") from two numbers that gluing
# pushed together ("45/30 x 2" -> "45302"): v7.0.2, review finding 1.
_SIZE_SEAM = "\x01"

_SIZE_DELIM_RE = re.compile(r'(?<=\d)\s*[/xX\u00d7\u2715-]\s*(?=\d)')

def _norm_sizes(s, seam=""):
    """Collapse the many ways sellers write a lock size to ONE canonical form
    so matching and querying line up: 83/45, 83-45, 83x45 and 8345 all become
    '8345'. Runs on FOLDED text. Only joins across a single size delimiter
    that has a digit on each side, so words and spaced-out numbers are not
    fused ('83 45' and '83//45' stay as they are).

    `seam` (v7.0.2, internal): what to leave behind where a delimiter was
    removed — "" for the canonical form everything else uses, _SIZE_SEAM for
    the matching copy (see _token_occurs)."""
    return _SIZE_DELIM_RE.sub(seam, s)

# Brand aliases: every set is a group of names that mean the SAME maker/line.
# Used two ways — at match time (any alias in the title satisfies that brand
# token) and at query time (each alias becomes an extra search variant). Keep
# entries FOLDED (lowercase, no accents) since that's how they're compared.
_BRAND_ALIASES = [
    {"mul-t-lock", "mult-lock", "multlock", "mtl", "mul t lock"},
    {"cawi", "wittkopp", "carl wittkopp"},
    {"s&g", "s & g", "s and g", "sargent & greenleaf",
     "sargent and greenleaf", "sargent greenleaf", "sng"},
    {"burg-wachter", "burg wachter", "burgwachter", "burg-waechter",
     "burg waechter", "burgwaechter", "burg"},
    {"zeiss ikon", "zi ikon", "zeiss", "zi"},
    {"assa abloy", "assaabloy", "assa"},
    {"dorma kaba", "dormakaba", "kaba"},
    {"corbin russwin", "corbin", "russwin"},
    {"abloy protec", "abloy protec2", "protec2", "protec 2"},
    {"emhart", "emha"},
    # DO NOT add {"maglok", "magic lock"} here. It was added in v8.0.3 and
    # taken straight back out, and the reasoning that put it in was sound
    # right up to the point where it met a marketplace.
    #
    # The reasoning: jp.mercari.com/item/m52283696831 is "Toyo Tetsusen Kogyo
    # Magic Lock DOM-500K" — a magnetic knob lock with no keyhole, the LPU
    # catalogue's Maglok down to the mechanism — and the word "maglok" is
    # nowhere in its text, only on the box in the photo. So teach the app that
    # the two names mean the same lock.
    #
    # What actually happened: "magic lock" is a MAGIC TRICK. eBay answered the
    # query with 120 rows and the search went from 5 results to 12, the new
    # seven being "Vintage Toysmith Magic Lock Box Pocket Magic Tricks",
    # "Magic Lock Box By James Israel Van Epps", a gun case and a chastity
    # cage. Every one of them a correct token match, and every one of them
    # past "Lock results only" too, because "Magic Lock Box" contains the word
    # lock. This is the Keil lesson in a second language: an alias is only
    # safe when the phrase means the lock and nothing else. One real listing
    # on a Japanese site does not buy seven junk ones on eBay.
    #
    # If this is ever worth another try, it needs a phrase that cannot mean a
    # party trick — "toyo magic lock", or the model number DOM-500K, which the
    # LPU catalogue does not carry for this lock.
]

_ALIAS_INDEX = {}
for _grp in _BRAND_ALIASES:
    for _a in _grp:
        _ALIAS_INDEX.setdefault(_a, set()).update(_grp)

def _alias_variants(term):
    """Yield query variants of a term where a recognized brand alias is
    swapped for its siblings (e.g. 'Mul-T-Lock C10' -> 'MTL C10'). The longest
    matching alias phrase wins so multi-word brands substitute cleanly. Capped
    to keep request counts sane.

    BOUNDARY-GUARDED, exactly like _canon_aliases: an alias only counts when
    it stands alone as a word. Until v7.0.4 this matched bare substrings, so
    'kaba' fired inside 'Dekaba Guard' and the app really did search for
    'dedormakaba guard'; the two-letter 'zi' (Zeiss Ikon) matched inside any
    name containing those letters, turning 'Zieher 5' into 'zeisseher 5'.
    Both were seen in a live batch hunt.

    Deterministic: aliases are ranked longest-first with an alphabetical tie
    break, and siblings are substituted in sorted order, so the capped list
    is the SAME in every process. _ALIAS_INDEX is built from sets, whose
    iteration order is not stable across runs — the same reason _ALIAS_CANON
    sorts. Without this the s&g (6) and burg (7) groups overflow the cap of 4
    and a different subset got searched each launch.

    Siblings are ordered LONGEST FIRST because that is also the better search:
    the expanded spellings ('sargent greenleaf') are what sellers type and are
    distinctive, while the short ones ('sng', 'zi', 'burg') are the initialisms
    that drag in unrelated listings. When a group overflows the cap it is the
    junk-generating end that gets dropped."""
    low = _fold(term)
    out = []
    for alias in sorted(_ALIAS_INDEX, key=lambda a: (-len(a), a)):
        if not alias:
            continue
        pat = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        if not re.search(pat, low):
            continue
        for sib in sorted(_ALIAS_INDEX[alias], key=lambda s: (-len(s), s)):
            if sib == alias:
                continue
            # replacement via a lambda so a sibling containing \ or & is
            # never read as a backreference
            variant = re.sub(pat, lambda _m, _s=sib: _s, low, count=1)
            variant = re.sub(r"\s+", " ", variant).strip()
            if variant and variant not in out:
                out.append(variant)
        break
    return out[:4]

_ALIAS_CANON = []      # (alias_phrase, canonical_single_token), longest first
for _grp in _BRAND_ALIASES:
    _alnum = [a for a in _grp if a.isalnum()]
    _canon = min(_alnum or _grp, key=len)
    _canon = re.sub(r"[^a-z0-9]+", "", _canon) or "x"
    for _al in _grp:
        _ALIAS_CANON.append((_al, _canon))
# longest alias first; ties broken alphabetically so the order is the SAME in
# every process (the list is built from sets — v7.0.2) and matches the phone
# page's hardcoded copy
_ALIAS_CANON.sort(key=lambda p: (-len(p[0]), p[0]))

def _canon_aliases(folded):
    """Replace any brand-alias spelling with one canonical token so multi-word
    brands (Mul-T-Lock -> mtl, Sargent and Greenleaf -> sng) survive being
    split into tokens. Boundary-guarded so a short canon can't match inside an
    unrelated word."""
    for alias, canon in _ALIAS_CANON:
        folded = re.sub(r'(?<![a-z0-9])' + re.escape(alias) + r'(?![a-z0-9])',
                        canon, folded)
    return folded

def _lock_tokens(name):
    """Canonical match tokens for a lock name: accent-folded, brand-aliases
    canonicalized, sizes glued (83/45 -> 8345), split on non-alphanumerics.
    Single-character MODEL designators are kept — digits always ('Kaba 8'),
    letters only when UPPERCASE in the original name ('GOAL Z' keeps z) —
    while single lowercase words ('a padlock') are dropped as noise. Dropping
    them all used to make 'Kaba 8' match every Kaba and 'GOAL Z' every GOAL.
    The one place token lists are made, so every probe matches identically."""
    prepared = _norm_sizes(_canon_aliases(_fold(name)))
    keep_singles = {t.lower() for t in re.split(r"[^0-9A-Za-z]+", str(name or ""))
                    if len(t) == 1 and (t.isdigit() or t.isupper())}
    toks = [t for t in re.split(r"[^a-z0-9]+", prepared)
            if len(t) > 1 or t in keep_singles]
    # _fold() maps every non-ASCII character to a space, so the Japanese,
    # Cyrillic or Chinese part of a name vanishes here — and for a name with
    # NO Latin part the token list came back empty, which switches the "does
    # this title match?" guard off entirely in every probe (the sweep then
    # accepted whatever the site returned: jeans, games, other people's
    # padlocks). Carry the non-Latin words through as tokens of their own —
    # but ONLY the words that folding erases (CJK, Cyrillic, Greek…). An
    # accented Latin word ('Wächter', 'Sémag', 'Dény') already sits in `toks`
    # in its folded form ('wachter'); carrying it as a mandatory literal token
    # too (v6.x–v7.0.1) meant those 19 catalog names matched nothing but the
    # exact precomposed spelling and could never match the folded Bazaar feed.
    toks += [t for t in re.split(r"[^\w]+", str(name or "").casefold())
             if len(t) > 1 and not t.isascii() and not _fold(t)]
    return toks

def _match_tokens(title, tokens):
    """True if EVERY search token appears in the title, size-tolerant and
    alias-aware: the title is put through the same fold -> canon-alias ->
    size-glue pipeline as the tokens, so '8345' matches '83/45' and a title
    saying 'MTL' satisfies a 'Mul-T-Lock' token. Exact-model discipline holds —
    each token must still be accounted for. SHORT tokens (1-2 chars — model
    designators like '8', 'Z', 'N1') must stand alone on word boundaries,
    otherwise '8' would match inside '1980' and 'z' inside 'zylinder'."""
    if not title or not tokens:
        return False
    tl_raw = _canon_aliases(_fold(title))
    tl = _norm_sizes(tl_raw)
    # same string with the removed size delimiters marked (v7.0.2) — equal to
    # `tl` when the title had none, which is the usual case
    tl_seam = _norm_sizes(tl_raw, _SIZE_SEAM) if len(tl) != len(tl_raw) else tl
    # _fold() erases non-Latin scripts, so a Japanese/Cyrillic token can only
    # be found in the title as the user actually typed it.
    tl_native = None
    for tok in tokens:
        if not tok.isascii():
            if tl_native is None:
                tl_native = str(title).casefold()
            if tok in tl_native:
                continue
            return False
        tk = _norm_sizes(_canon_aliases(tok))
        if len(tok) <= 2:
            # check the size-glued, the raw AND the seam-marked title: gluing
            # can fuse a short model number into a size ("Kaba 8 x 22mm" ->
            # "kaba 822mm", "Mul-T-Lock 7X7 x 2" -> "772"), which would
            # wrongly hide a genuine match. In the seam copy the join is
            # still marked, so the boundary holds (v7.0.2).
            pat = r"(?<![a-z0-9])" + re.escape(tok) + r"(?![a-z0-9])"
            if re.search(pat, tl) or re.search(pat, tl_raw):
                continue
            if tl_seam is not tl and any(
                    _SIZE_SEAM in tl_seam[a:b]
                    for a, b in _seam_bounded_spans(tok, tl_seam)):
                continue
            if tk != tok and tk in tl:
                continue
            return False
        if _token_occurs(tok, tk, tl, tokens, tl_seam):
            # …but a purely alphabetic token that appears ONLY as the head of
            # a long part number is not that lock: searching "FUG" must not
            # match "FUG500010", a Land Rover tailgate actuator. A genuine
            # listing writes the name as its own word somewhere.
            if tok.isalpha() and tok not in _title_words(tl) \
                    and _only_in_part_number(tok, tl, tokens):
                return False
            continue
        return False
    return True

def _title_words(tl):
    return set(re.split(r"[^a-z0-9]+", tl))

# Generic lock nouns and filler words that occur in catalog names ("Master
# Lock 150", "Any Cutaway Lock", "Chubb 3G114 5 lever", "ABUS Series 83") and
# legitimately live INSIDE compounds and plurals in listing titles
# ("Masterlock", "padlocks", "levers", "keys"). They carry no model
# discrimination, so they keep the anywhere-in-the-title rule of v7.0.1 and
# earlier; brand and model tokens do not (see _token_occurs).
_LOOSE_TOKENS = frozenset({
    "lock", "locks", "padlock", "padlocks", "key", "keys", "lever", "levers",
    "cylinder", "cylinders", "pin", "pins", "disc", "disk", "camlock",
    "cabinet", "door", "rim", "safe", "mortice", "mortise", "deadbolt",
    "tubular", "dimple", "wafer", "chain", "shackle", "laminated", "brass",
    "steel", "metal", "combination", "cutaway", "tool", "any", "with", "and",
    "from", "non", "out", "otherwise", "unless", "known", "specified",
    "formerly", "model", "brand", "company", "corporation", "inc", "tbd",
    "unranked", "generic", "unknown", "series", "serie", "system", "systems",
    "clone", "look", "double", "dual", "five", "six", "nine", "round",
    "level", "code", "magnetic", "security", "professional", "commercial",
    "residential", "marine", "home", "house", "profile", "profil",
})

# Lock NOUNS (English + every language the sweep sees), FOLDED. Used only by
# _compact_spelling, to recognise a title word that glues the brand to its
# noun ("Yalelock", "Abusschloss", "Diskusschloss", "Assalas") as this lock
# written compactly. Deliberately NOT the whole of _LOOSE_TOKENS: name
# fillers ("any", "with", "series", "model"…) are not compound parts.
_COMPACT_FILLER = sorted({
    "lock", "locks", "padlock", "padlocks", "key", "keys", "lever", "levers",
    "cylinder", "cylinders", "camlock", "deadbolt", "mortice", "mortise",
    "rim", "cabinet", "door", "safe", "chain", "shackle", "disc", "disk",
    "tubular", "dimple", "wafer", "pin", "pins",
    "schloss", "schlosser", "schlossern", "vorhangeschloss", "hangeschloss",
    "zylinder", "las", "lasen", "laset", "hanglas", "hengelas", "haengelas",
    "hangelas", "lukko", "lukot", "riippulukko", "lukk", "lukud", "tabalukk",
    "slot", "sloten", "slotje", "hangslot", "cilinder", "serrure", "serrures",
    "cadenas", "cylindre", "candado", "candados", "cilindro", "lucchetto",
    "lucchetti", "zamek", "zamki", "klodka", "klodki", "kladka", "kilit",
    "kilidi", "lakat", "zar", "cle", "cles", "clef", "chiave", "chiavi",
    "llave", "llaves", "nyckel", "nycklar", "nokkel", "nogle", "avain",
    "avaimet", "klucz", "klic", "kluc", "voti", "votmed", "schlussel",
}, key=lambda t: (-len(t), t))

_COMPACT_FILLER_SET = frozenset(_COMPACT_FILLER)

_COMPACT_LENS = sorted({len(t) for t in _COMPACT_FILLER}, reverse=True)

_COMPACT_MAX_WORD = 64        # longer than any real lock name: never compact

_COMPACT_MEMO = {}

def _compact_spelling(word, tokens):
    """True when a title WORD that glues letters onto a token is just this lock
    written compactly ('masterlock' = master + lock, 'abloypl330' = abloy +
    pl330, 'yalelock' = yale + a lock noun, 'diskusschloss') or an English
    plural of it ('levers', 'classics').

    Implemented as a segmentation test (v7.0.2): can the word be tiled end to
    end by this search's tokens, lock nouns and digit runs, allowing a
    trailing 's'/'es'? Stripping the pieces one after another (the first
    v7.0.2 attempt) depended on the order and shredded 52 catalog tokens that
    happen to CONTAIN a lock noun — 'classic' holds the Swedish 'las', so
    'classics' stopped matching."""
    if not word or len(word) > _COMPACT_MAX_WORD:
        return False
    key = (word, tokens if isinstance(tokens, tuple) else tuple(tokens))
    hit = _COMPACT_MEMO.get(key)
    if hit is not None:
        return hit
    pieces = {t for t in key[1] if t and t.isascii()}
    lens = sorted({len(t) for t in pieces} | set(_COMPACT_LENS), reverse=True)
    n = len(word)
    reach = [False] * (n + 1)
    reach[0] = True
    for i in range(n):
        if not reach[i]:
            continue
        j = i
        while j < n and word[j].isdigit():   # a digit run is always allowed
            j += 1
        if j > i:
            reach[j] = True
        for L in lens:
            if i + L > n:
                continue
            part = word[i:i + L]
            if part in pieces or part in _COMPACT_FILLER_SET:
                reach[i + L] = True
    out = reach[n] or any(word.endswith(t) and reach[n - len(t)]
                          for t in ("es", "s"))
    if len(_COMPACT_MEMO) > 20000:
        _COMPACT_MEMO.clear()
    _COMPACT_MEMO[key] = out
    return out

_SEAM_PAT_MEMO = {}

def _seam_pattern(tok):
    """Compiled pattern matching `tok` in a seam-marked title, tolerating a
    removed size delimiter between any two characters (seams only ever sit
    between digits, so this can never match anything else)."""
    pat = _SEAM_PAT_MEMO.get(tok)
    if pat is None:
        if len(_SEAM_PAT_MEMO) > 4000:
            _SEAM_PAT_MEMO.clear()
        pat = re.compile((_SIZE_SEAM + "?").join(re.escape(c) for c in tok))
        _SEAM_PAT_MEMO[tok] = pat
    return pat

_SEAM_BOUND_MEMO = {}

def _seam_bounded(tok):
    """`tok` on word boundaries in a seam-marked title, tolerating a removed
    size delimiter between characters (used for 1-2 character model
    designators; a seam is not alphanumeric, so it IS a boundary)."""
    pat = _SEAM_BOUND_MEMO.get(tok)
    if pat is None:
        if len(_SEAM_BOUND_MEMO) > 4000:
            _SEAM_BOUND_MEMO.clear()
        # The lookBEHIND also refuses a seam: a token that sits AFTER a glue
        # join is the second operand of a size/quantity ("Master Lock 150x2"
        # -> "150\x012"), not the model — v7.0.2 review rv-2. On the right a
        # seam IS a boundary ("Kaba 8 x 22mm" -> "8\x0122mm" still matches).
        pat = re.compile(r"(?<![a-z0-9" + _SIZE_SEAM + r"])"
                         + (_SIZE_SEAM + "?").join(re.escape(c) for c in tok)
                         + r"(?![a-z0-9])")
        _SEAM_BOUND_MEMO[tok] = pat
    return pat

def _seam_bounded_spans(tok, hay):
    """(start, end) of every word-bounded occurrence of `tok` in a seam-marked
    title, overlapping (step 1). Only a span that CONTAINS a seam tells the
    caller anything new: a plain occurrence was already judged against the
    glued and the raw title (v7.0.2 review rv-2 — "Master Lock 150x2" must
    not satisfy the model token "2", while "Mul-T-Lock 7X7 x 2" must still
    satisfy "77", whose two digits sit either side of a join)."""
    pat = _seam_bounded(tok)
    i = 0
    while i <= len(hay) - len(tok):
        m = pat.search(hay, i)
        if m is None:
            return
        yield m.start(), m.end()
        i = m.start() + 1

def _token_occurs(tok, tk, tl, tokens, tl_seam=None):
    """Boundary-aware presence test for a token of 3+ characters (v7.0.2).

    Plain substring containment (v4-v7.0.1) let "ASSA 600" match "ASSA Twin
    6000", "Yale 500" match "Yale 5000", "ABUS 65/40" match "ABUS 165/40",
    "Titan" match "Titanium", "Union" match "Reunion" and "DOM" match
    "random" - and every such row was stored, fed the price medians and lit
    the Bazaar hint. Now a token has to stand on its own inside the title
    word that holds it:
      * a digit boundary is never crossed - a token that starts/ends with a
        digit may not have another digit glued to that end ("600" is not in
        "6000", "6540" not in "16540"), while letters glued to a model number
        are fine ("abus8345", "ruko600", "8345mm", "114e", "mtl400");
      * a token that starts/ends with a LETTER may have letters glued to that
        end only when the whole word is a compact spelling of this very lock
        or its plural (_compact_spelling: "masterlock", "abloypl330",
        "yalelock", "levers") - so "titan" is not "titanium" and "era" is
        not "camera";
      * the generic words in _LOOSE_TOKENS keep the old anywhere rule.
    A digit that only became a neighbour because _norm_sizes glued a size
    together ("ABUS 45/30 x 2" -> "45302") is NOT a real neighbour: the
    search runs on `tl_seam`, where those joins are still marked, so the
    listing still matches (v7.0.2 finding 1). `tk` is the size-glued /
    alias-canonical form of `tok` (usually identical); either spelling
    counts, exactly as before."""
    cands = [c for c in dict.fromkeys((tok, tk)) if c]
    if not cands:
        return False
    if any(c in _LOOSE_TOKENS for c in cands):
        return any(c in tl for c in cands)
    if not any(c in tl for c in cands):
        return False                     # cheap reject on the glued title
    hay = tl if tl_seam is None else tl_seam
    seamed = hay is not tl and len(hay) != len(tl)
    for c in cands:
        head_digit, tail_digit = c[0].isdigit(), c[-1].isdigit()
        head_alpha, tail_alpha = c[0].isalpha(), c[-1].isalpha()
        # OVERLAPPING occurrences, in both paths: a seam-tolerant match eats
        # the seam, so a plain finditer would skip a genuine occurrence that
        # starts inside the previous one ("101" in "abus 10\x01101") — and the
        # phone page's port scans with step 1 (v7.0.2 review rv-3).
        spans = (_seam_finditer(c, hay) if seamed else _plain_finditer(c, hay))
        last_i = last_j = None
        last_ok = False
        for a, b in spans:
            left = hay[a - 1] if a else ""
            right = hay[b] if b < len(hay) else ""
            ok = not ((head_digit and left.isdigit())
                      or (tail_digit and right.isdigit()))
            if ok and ((head_alpha and left.isalpha())
                       or (tail_alpha and right.isalpha())):
                # letters glued on: only a compact spelling of this lock.
                # Every span inside the same word gets ONE verdict — a long
                # unbroken word would otherwise be re-scanned per span.
                if last_i is None or not (last_i <= a and b <= last_j):
                    i, j = a, b
                    while i > 0 and (hay[i - 1].isalnum()
                                     or hay[i - 1] == _SIZE_SEAM):
                        i -= 1
                    while j < len(hay) and (hay[j].isalnum()
                                            or hay[j] == _SIZE_SEAM):
                        j += 1
                    last_i, last_j = i, j
                    last_ok = _compact_spelling(
                        hay[i:j].replace(_SIZE_SEAM, ""), tokens)
                if not last_ok:
                    ok = False
            if ok:
                return True
    return False

def _seam_finditer(c, hay):
    """(start, end) of every occurrence of `c` in a seam-marked title,
    OVERLAPPING (step 1) — see _token_occurs."""
    pat = _seam_pattern(c)
    i = 0
    while i <= len(hay) - len(c):
        m = pat.search(hay, i)
        if m is None:
            return
        yield m.start(), m.end()
        i = m.start() + 1

def _plain_finditer(c, hay):
    """(start, end) of every occurrence of `c` in `hay` — the no-seam fast
    path of _token_occurs (str.find, no regex)."""
    i = hay.find(c)
    while i >= 0:
        yield i, i + len(c)
        i = hay.find(c, i + 1)

def _only_in_part_number(tok, tl, tokens=()):
    """True when every occurrence of `tok` in the title sits at the head of a
    longer part number (FUG500010) rather than standing as a word.

    A tail that begins with ANOTHER token of the same search doesn't count:
    that's just the lock written compactly. "MTL400" really is the
    Mul-T-Lock 400 — tokens 'mtl' + '400' — whereas "MTL104510" is Motul
    motor oil and "FUG500010" is a Land Rover actuator."""
    others = [t for t in tokens if t != tok and t]
    found = False
    for w in _title_words(tl):
        if tok not in w:
            continue
        tail = w[len(tok):]
        if not (w.startswith(tok) and len(tail) >= 3 and tail[:3].isdigit()):
            return False            # an ordinary occurrence — not a part no.
        if any(tail.startswith(o) for o in others):
            return False            # compact spelling of this very lock
        # A SHORT numeric tail is a model number, not a part number:
        # "RUKO600", "ABUS85" are how sellers write the lock. Real part
        # numbers that caused this rule ("FUG500010", "MTL104510") are long.
        if len(tail) <= 4 and tail.isdigit():
            return False
        found = True
    return found

def _norm_posted_at(val):
    """Normalize a source-supplied posted date to an ISO 'YYYY-MM-DD' prefix
    (string-comparable), or '' when there's nothing usable. Accepts ISO
    strings ('2025-08-18T23:50:00', '2025-08-18 23:50'), a bare date, or a
    unix epoch (int/float/numeric string). Anything unrecognised -> '' so the
    row is treated as unknown-age and always shown."""
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        try:
            return datetime.datetime.utcfromtimestamp(
                val / 1000 if val > 1e11 else val).date().isoformat()
        except Exception:
            return ""
    s = str(val).strip()
    if not s:
        return ""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:                 # reject impossible dates (e.g. "2025-13-45")
            datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return ""        # unparseable age -> treated as unknown -> shown
        return m.group(0)
    if re.fullmatch(r"\d{10,13}", s):            # epoch seconds or millis
        try:
            n = int(s)
            return datetime.datetime.utcfromtimestamp(
                n / 1000 if len(s) >= 13 else n).date().isoformat()
        except Exception:
            return ""
    return ""
