"""Turning one catalogue entry into the queries to actually run.

LPU's catalogue is written for people, not for search boxes. One entry can
name several locks ('Wilka PR100 series / Wilka TH6 / Wilka SI6'), carry a
descriptive qualifier that no seller writes ('Dejo 7 pin'), or hold a part
number in brackets that only the manufacturer uses.

So an entry becomes: each individual lock as written, then a broadened form
of each with pin counts and numeric brackets stripped. Exact terms lead so
precise matches come first.

The hand-written overrides win outright. They are the entries whose correct
search terms cannot be derived - ambiguous groupings, and placeholders that
are not searchable at all and map to nothing.
"""
import re

from lockhunter.text.normalise import _fold


def _split_catalog_names(name):
    """LPU catalog entries sometimes list several distinct locks in one entry,
    separated by '/' (e.g. 'Anbo X18u / Lex X18 / GLK X18 / Apec XS'). These
    are separate locks and must be searched individually — no seller lists all
    of them in one title. Returns the component names (deduped, order
    preserved); a normal single-name entry returns just [name].

    Splits on slashes used as name separators, but not on dimensions like
    '30/30' or '30/10': a purely numeric fragment is reattached to the
    previous name.

    Whenever a split actually happens, the UNTOUCHED full name is kept as the
    FIRST search as well. The splitter can't always tell a separator slash
    from a model slash (real catalog cases: 'ABUS 74/40 LOTO' is ONE lock
    whose size has a suffix word, and '(UCF/UCH/UCS)' lists variants inside
    parentheses), so searching the full name too guarantees the entry is
    always hunted exactly as written, with the split parts as extras."""
    if not name or "/" not in name:
        return [name]
    rough = re.split(r"\s*/\s*", name)
    parts = [seg.strip() for seg in rough if seg.strip()]
    cleaned = []
    for p in parts:
        # A fragment that STARTS with a bare number is a size, not a lock
        # name: "ABUS 74/40 LOTO" is one lock, and splitting it produced the
        # nonsense query "40 LOTO" which was then fired at all ~46 sites and
        # filed whatever it found under the parent lock. Real component names
        # always start with a brand/model word.
        if cleaned and re.match(r"^\d+(\s|$)", p):
            cleaned[-1] = cleaned[-1] + "/" + p
        else:
            cleaned.append(p)
    seen, out = set(), []
    for p in cleaned:
        k = p.lower()
        if p and k not in seen:
            seen.add(k)
            out.append(p)
    # keep the full original name as the first search whenever it differs
    # from what the split produced (i.e. an actual split happened)
    full = re.sub(r"\s+", " ", name.strip())
    if full and full.lower() not in {o.lower() for o in out}:
        out.insert(0, full)
    return out or [name]

def _broaden_lock_name(name):
    """A broader form of a lock name with descriptive qualifiers stripped, so
    an over-specific catalog entry also gets searched by its core brand+model.
    Removes:
      - pin-count descriptors: '7 pin', '6-pin', '5 pins', '5 pin lock',
        '7 pin cylinder'  (the count word, plus an optional trailing
        'lock'/'cylinder')
      - parenthetical NUMERIC codes such as '(70091)'

    Examples:
      'Dejo 7 pin'               -> 'Dejo'
      'Mauer Variator A (70091)' -> 'Mauer Variator A'

    Returns '' when nothing containing a letter is left, so a bare code or a
    lone '7 pin' never becomes a junk query."""
    s = name or ""
    # parenthetical codes: only parens whose contents include a digit, so a
    # numeric code '(70091)' is dropped but a word note '(euro profile)' isn't
    s = re.sub(r"\(\s*[^)]*\d[^)]*\)", " ", s)
    # pin-count descriptors, with an optional trailing 'lock'/'cylinder'
    s = re.sub(r"\b\d+\s*-?\s*pins?\b(?:\s+(?:locks?|cylinders?|cyl))?",
               " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -/,")
    if not re.search(r"[A-Za-z]", s):
        return ""
    return s

# Layer-2 catalog overrides (from Ferf's reviewed spreadsheet). LPU packs
# several distinct locks into one entry in inconsistent ways; these are the
# entries where the correct search terms can't be derived automatically, so
# they're specified by hand. Keyed by the FOLDED catalog name (the app builds
# names identically, so this matches). Value = list of search terms, or None
# to skip the entry entirely (unsearchable placeholders).
_CATALOG_OVERRIDES = {
    'abus mylock / t65al': ['ABUS MyLock', 'ABUS T65AL'],
    'assa 500 / assa flexcore/flexcore plus': ['ASSA 500', 'ASSA Flexcore', 'ASSA Flexcore Plus'],
    'avocet abs / era professional cylinder / federal lock u-systems (ucf/uch/ucs/uus)-3100 / thirard federal s / thirard federal 2': ['Avocet ABS', 'ERA Professional Cylinder', 'Federal Lock U-systems 3100', 'Thirard Federal S', 'Thirard Federal 2'],
    'bison/hyt/lays/qlsy chain key lock': ['Bison Chain Key Lock', 'HYT Chain Key Lock', 'Lays Chain Key Lock', 'Qlsy Chain Key Lock'],
    'ccl sesamee 900 series': ['CCL Sesamee 900'],
    'eagle "supr-security" (with shutter)': ['Eagle "Supr-Security"',
                                             'Eagle Supr-Security'],
    'eclipse (any model)': ['Eclipse'],
    'evva gpi/als': ['EVVA GPI', 'EVVA ALS'],
    'generic/unknown 1 or 2 lever cabinet lock': ['1 Lever Cabinet lock', '2 lever cabinet lock'],
    'generic/unknown 3 lever cabinet lock': ['3 Lever Cabinet lock'],
    'generic/unknown 3 lever mortice lock': ['3 Lever mortice lock'],
    'generic/unknown 4 lever curtained lock': ['4 lever curtained lock', '4 lever lock'],
    'generic/unknown 4 lever uncurtained lock': ['4 lever uncurtained lock', '4 lever lock'],
    'generic/unknown 6 or 7 lever lock': ['6 Lever lock', '7 lever lock'],
    'generic/unranked lock cylinder': None,
    'kasp 160 series diskus': ['Kasp 160 Diskus'],
    'kawaha (any) / magmaus (any)': ['Kawaha', 'Magmaus'],
    'lips keso (door cylinder) / lips octro': ['LIPS Keso', 'LIPS Octro'],
    'master lock pro series': ['Master Lock Pro'],
    'miwa/anker 3800': ['MIWA 3800', 'Anker 3800'],
    's&g 4544 / s&g 4440 series': ['S&G 4544', 'S&G 4440'],
    'schlage original commercial/residential': ['Schlage Original Commercial', 'Schlage Original Residential'],
    'wilka pr100 series / wilka th6 / wilka si6': ['Wilka PR100', 'Wilka TH6', 'Wilka SI6'],
    'yale y110 series brass padlock': ['Yale Y110'],
    'yale y120 series brass padlock': ['Yale Y120'],
    'yuema 750 series / forte enigma': ['Yuema 750', 'Forte Enigma'],
    # ---- Ferf's slash-name review (decision spreadsheet, 2026-08-04) ----
    # Boda 428/429 is TWO sibling models, not a size: the automatic splitter
    # keeps number/number pairs whole (right for ABUS 83/45), so sellers
    # listing a single "Boda 428" were invisible. Search all three forms.
    'boda 428/429': ['Boda 428/429', 'Boda 428', 'Boda 429'],
    # The parenthetical made the as-written query unmatchable (every word,
    # including "(Lock Out Tag Out)", had to appear). Ferf's chosen term:
    'abus brady 71/40 loto (lock out tag out)': ['ABUS Brady 71/40'],
    # ---- Ferf's custom-term review, round 2 (2026-08-05) — his exact
    # search terms per catalog entry. Note S32: the catalog joins Master
    # Lock LOTO 406 into the same entry, so the 406 terms are kept
    # alongside his S32 pair (flagged to him; trim if unwanted).
    'brinks r60 disk lock / brinks r70 disk lock / brinks r80 disk lock':
        ['Brinks R60', 'Brinks R70', 'Brinks R80'],
    'garrison 40mm brass padlock': ['Garrison padlock'],
    'mailboss "12" wafer mailbox camlock': ['Mailboss mailbox lock'],
    'master lock 1921d "100 anniversary" padlock': ['Master Lock 1921D'],
    'schlage original f-series kik with collapsible bible':
        ['Schlage F-series'],
    'trelock euro cylinder': ['Trelock Cylinder'],
    'bks 51 (livius) / bks 51-sl (livius)':
        ['BKS 51', 'BKS 51-SL', 'BKS 51 Livius'],
    'chateau c970 disk padlock': ['Chateau C970'],
    'master lock 410 loto (lockout tagout)':
        ['Master Lock 410', 'Master Lock 410 LOTO'],
    'master lock s32 loto (lockout tagout) / master lock loto 406':
        ['Master Lock S32', 'Master Lock S32 LOTO',
         'Master Lock 406', 'Master Lock 406 LOTO'],
    'solon super-lock company nix pix':
        ['Solon Super-Lock Company Nix Pix', 'Nix Pix'],
    'alpha z cam lock': ['Alpha Z lock', 'Alpha Z cam lock'],
    'fab 3* profi / fab 4* profi':
        ['FAB 3* Pro', 'FAB 3 Pro', 'FAB 4 Pro', 'FAB 4* Pro'],
    'gege pextra / alfa "pextra"': ['Gege pExtra', 'Gege Alfa pExtra'],
    'kwikset smartkey (gen iii)': ['Kwikset Smartkey'],
    'kwikset smartkey (gens i & ii)': ['Kwikset Smartkey'],
    'liquidonics miracle magnetic':
        ['Liquidonics Miracle Magnetic', 'Miracle Magnetic'],
    'australian lock co. galaxy':
        ['Australian Lock Co. Galaxy', 'Galaxy lock'],
    'eagle "supr-security"': ['Eagle "Supr-Security"', 'Eagle Supr-Security'],
    'fichet-bauche monopole': ['Fichet-Bauche Monopole', 'Fichet Monopole'],
    'ikon tk5 sperwellenprofil': ['IKON tk5 sperwellenprofil', 'IKON TK5'],
    'robur 2391 safe deposit lock':
        ['Robur 2391 Safe Deposit Lock', 'Robur 2391'],
    'ikon sk6 sperrwelleprofil': ['IKON SK6 Sperrwelleprofil', 'IKON SK6'],
    'fichet-bauche m2b / fichet-bauche m3b':
        ['Fichet-Bauche M2B', 'Fichet-Bauche M3B',
         'Fichet Bauche M2B', 'Fichet Bauche M3B'],
    'urbanalps stealth key sk1':
        ['UrbanAlps Stealth Key SK1', 'UrbanAlps Stealth Key'],
    'a.s.i. inc. royal guardian':
        ['A.S.I. Inc. Royal Guardian', 'Royal Guardian'],
}

def _search_terms(name):
    """Every query to run for one catalog lock name:
      1. the name AS WRITTEN — plus, for slash entries, each individual lock
         (see _split_catalog_names); and
      2. a BROADENED variant of each individual lock, with pin-count
         descriptors and numeric parenthetical codes removed (see
         _broaden_lock_name) — e.g. 'Dejo 7 pin' also searches 'Dejo', and
         'Mauer Variator A (70091)' also searches 'Mauer Variator A'.

    Deduped, order preserved, with the exact/original terms first so precise
    matches lead and the broader ones follow.

    A hand-curated override (from the reviewed spreadsheet) wins outright for the
    handful of catalog entries LPU labels ambiguously: it returns the exact
    search terms, or [] to skip an unsearchable placeholder entirely."""
    _ov = _CATALOG_OVERRIDES.get(_fold(name))
    if _ov is not None:
        return list(_ov)
    if _ov is None and _fold(name) in _CATALOG_OVERRIDES:
        return []      # explicit skip (value was None)
    parts = _split_catalog_names(name)
    out, seen = [], set()

    def add(t):
        t = re.sub(r"\s+", " ", (t or "").strip())
        k = t.lower()
        if t and k not in seen:
            seen.add(k)
            out.append(t)

    for p in parts:                       # originals, exactly as written
        add(p)
    # broaden the INDIVIDUAL locks only — never the joined full slash-name,
    # which _split_catalog_names keeps at parts[0] when a split happened.
    comps = parts[1:] if len(parts) > 1 else parts
    for p in comps:
        b = _broaden_lock_name(p)
        if b and b.lower() != p.lower():
            add(b)
    return out
