"""LPU belt ranks, and how they are said and coloured.

A belt arrives in several spellings and sometimes with a Black sub-tier
('Black 3'). One canonical form is used for filtering and colour, the full
form is kept for display, and rarity becomes stars from the owner counts the
catalogue sync collects."""
import re



CANONICAL_BELTS = ["White", "Yellow", "Orange", "Green", "Blue", "Purple",
                   "Brown", "Red", "Black", "Unranked"]

# Rank for sorting by belt colour: White, Yellow, Orange, Green, Blue, Purple,
# Brown, Red, Black, then Unranked/unknown last.
BELT_RANK = {b: i for i, b in enumerate(CANONICAL_BELTS)}

# Authoritative LPU belt colours, copied verbatim from the belt-explorer source
# (lpu-belt-explorer/src/data/belts.js) so the Collection dashboard matches
# lpubelts.com exactly. `line` is the accent LPU draws on the black/unranked
# belts. Used for the belt swatches and progress bars.
_BELT_COLORS = {
    "White":  "#eeeeee", "Yellow": "#dcdc1f", "Orange": "#e16936",
    "Green":  "#34732f", "Blue":   "#3e71bd", "Purple": "#9f21e5",
    "Brown":  "#9d6837", "Red":    "#c52323", "Black":  "#000000",
    "Unranked": "#000000",
}

_UNRANKED_GREY = "#8b939b"

def _belt_swatch_color(belt):
    """Fill colour for a belt swatch (the true LPU belt colour). Unranked has
    no belt colour of its own — grey, so it can't be mistaken for Black."""
    if belt == "Unranked":
        return _UNRANKED_GREY
    return _BELT_COLORS.get(belt, "#555a60")

def _belt_bar_color(belt):
    """Fill colour for a belt's progress bar. Black stays TRUE black — the bar
    painter overlays a white-dot pattern so it reads on the dark UI (see
    _build_belt_row). Unranked is grey."""
    if belt == "Unranked":
        return _UNRANKED_GREY
    return _BELT_COLORS.get(belt, "#555a60")

def _belt_rank(belt):
    """Sort rank for a belt label. Handles Black sub-tiers ('Black 3' -> Black)
    and unknown/blank belts (sorted last)."""
    if not belt:
        return 99
    first = belt.split()[0]            # "Black 3" -> "Black"
    return BELT_RANK.get(first, BELT_RANK.get(belt, 99))

def _canonical_belt(raw):
    """Map a raw belt header from lpubelts.com to one of the ten canonical
    belt colors. 'Black 1'..'Black 5' all fold into 'Black'; Project / Tier /
    Dan / Hall of Fame tiers (which sit past Black) fold into 'Unranked'."""
    raw = (raw or "").strip()
    low = raw.lower()
    if low.startswith("black"):
        return "Black"
    for b in CANONICAL_BELTS:
        if low == b.lower():
            return b
    # Project/Tier/Dan/Dan Points/Hall of Fame and anything else -> Unranked
    return "Unranked"

def _disp_belt(belt, belt_full):
    """Belt label for DISPLAYING a lock: the specific Black sub-tier
    ('Black 3') when we have it, otherwise the plain canonical belt. Belt
    FILTERS still use the canonical belt ('Black' matches Black 1..5); this is
    only for what the user sees when locks are listed."""
    return belt_full if (belt == "Black" and belt_full) else (belt or "")

# Rarity bands over how many LPU members OWN a lock.
#
# v8.0.4: RECALIBRATED. The number feeding these used to be own+wishlist saves
# (LPU's collectionStatsById), not owners \u2014 so the "owners" label was wrong and
# the counts ran large. LPU's new API gives an OWNED-ONLY count (ownCount), and
# the old absolute bands (0-5 / 6-15 / 16-25 / 26-35 / 36+) over the smaller
# owned numbers piled 29% of the catalogue into "Extremely Rare". These edges
# come from the live ownCount distribution across the 964-lock catalogue
# (measured 2026-09-03: p10=1, p20=3, p50=15, p80=53, max=1850). Per Ferf,
# "Extremely Rare" is kept a genuinely EXCLUSIVE slice \u2014 a lock owned by at
# most one collector \u2014 rather than a full fifth:
#   5 stars  Extremely Rare : 0-1 owners   (~12%)
#   4 stars  Very Rare       : 2-8          (~23%)
#   3 stars  Rare            : 9-20          (~23%)
#   2 stars  Common          : 21-50         (~21%)
#   1 star   Very Common     : 51+           (~21%)
# Edges are the INCLUSIVE upper owner-count of each tier, rarest first. The
# phone re-implements the SAME bands in phonepage/index.html (rarityStars);
# a golden-fixture parity test keeps the two in lockstep.
_RARITY_BANDS = ((1, 5), (8, 4), (20, 3), (50, 2))    # (upper_inclusive, stars)


def _rarity_level(owner_count):
    """Rarity as an integer 1..5 over how many LPU members OWN the lock (5 is
    rarest). A lock absent from the stats counts as 0 owners = rarest. See
    _RARITY_BANDS for the tiers and how they were calibrated."""
    n = 0 if owner_count is None else int(owner_count)
    for hi, stars in _RARITY_BANDS:
        if n <= hi:
            return stars
    return 1


def _rarity_stars(owner_count):
    """Rarity as a star string over how many LPU members OWN the lock; see
    _rarity_level for the bands. Locks absent from the stats count as 0
    owners (5 stars)."""
    return "\u2605" * _rarity_level(owner_count)

def _compare_display_row(lid, info, side, wish=False):
    """One Compare row (name, belt, page_url, side, on_my_wishlist), or None
    to HIDE it.

    `info` maps catalog id -> (name, belt, belt_full, page_url). When the id
    ISN'T in the local catalog — a lock LPU has retired, or a track this build
    doesn't sync (safe/challenge locks) — we can't name it, so per Ferf's
    request such rows are DROPPED entirely (returns None) rather than shown as
    a bare "(not in your catalog · <id>)" line. The group counts, the trade
    summary and the export all follow, because they're all derived from the
    surviving rows.

    v8.0.2: `wish` rides along on a "they" row to say whether it is on YOUR
    wishlist. Compare now keeps EVERY lock they own that you don't, and the
    two view toggles filter those rows in place — without the flag on the row,
    switching views would mean reading their profile from LPU a second time."""
    hit = info.get(lid)
    if not hit:
        return None
    name, belt, belt_full, page = hit
    return (name or lid, _disp_belt(belt, belt_full) or "—",
            page or "", side, bool(wish))


# The two Compare views, and they are mutually exclusive on purpose: a lock on
# your wishlist is by definition one you do NOT own (my_collection keys on
# lock_id with a single status), so "on my wishlist" is a strict SUBSET of
# "they own it and I don't". Showing both at once would just repeat rows.
COMPARE_MODES = ("wish", "notmine")
COMPARE_MODE_DEFAULT = "wish"


def _compare_mode_ok(mode):
    """The stored/passed view name, or the default when it is anything else.
    Config files and localStorage both survive downgrades, so an unknown value
    has to fall back rather than render an empty table."""
    return mode if mode in COMPARE_MODES else COMPARE_MODE_DEFAULT


def _compare_filter(rows, mode):
    """The rows one Compare view shows, out of the full set the worker kept.

    "you" rows — locks YOU own that are on THEIR wishlist — are the other half
    of a trade and are never filtered: they show in both views. A row whose
    side is neither is dropped rather than guessed at, so a future third side
    cannot leak into a view by accident.

    Pure, and shared by the renderer AND the export, so what you export is
    always exactly what you are looking at."""
    wish_only = (_compare_mode_ok(mode) == "wish")
    out = []
    for r in rows:
        side = r[3] if len(r) > 3 else ""
        if side == "you":
            out.append(r)
        elif side == "they" and not (wish_only and not (len(r) > 4 and r[4])):
            out.append(r)
    return out

def _lock_id_from_page(url):
    """Pull the LPU lock id (hex) out of a .../locks/<id>.html page URL."""
    m = re.search(r"/locks/([0-9a-fA-F]{6,10})\.html", url or "")
    return m.group(1) if m else None
