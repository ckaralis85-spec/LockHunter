"""Regenerate the phone-page parity fixtures (expected.json) from the CURRENT
lock_hunter.py, using the REAL desktop functions (no reimplementation of the
non-trivial transforms). Emits the exact schema test_page.mjs consumes so the
phone page's JS port can be checked against today's 6.1.1 engine.

Usage:  python3 gen_expected.py  <catalog_live.json> <stats_live.json> <out.json>
"""
import sys, os, json, re

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "stubs"))
import lock_hunter as lh   # real desktop engine (tkinter stubbed)

cat_path, stats_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
data = json.load(open(cat_path, encoding="utf-8"))
stats = json.load(open(stats_path, encoding="utf-8"))

# ---- rows: replicate _sync_from_lpu_dataset's row loop (L6417-6444) verbatim,
#      calling the REAL _canonical_belt / _lpu_slug. Same iteration order as
#      the data file (the harness compares positionally).
counts = {str(k): int(v) for k, v in stats.items() if isinstance(v, (int, float))}
rows = []
first_components = []
for e in data:
    if not isinstance(e, dict):
        continue
    lid = str(e.get("id") or "").strip()
    parts = []
    for mm in (e.get("makeModels") or []):
        if isinstance(mm, dict):
            t = f'{(mm.get("make") or "").strip()} {(mm.get("model") or "").strip()}'.strip()
            if t:
                parts.append(re.sub(r"\s+", " ", t))
    name = " / ".join(parts)
    if not lid or not name:
        continue
    raw_belt = str(e.get("belt") or "").strip()
    belt = lh._canonical_belt(raw_belt)
    belt_full = raw_belt if belt == "Black" else belt
    page = f"https://lpubelts.com/locks/{lid}.html?name={lh._lpu_slug(parts[0])}"
    img = None
    media = e.get("media") or []
    if media and isinstance(media[0], dict):
        img = media[0].get("thumbnailUrl") or media[0].get("fullSizeUrl") or None
        if img and not str(img).startswith("http"):
            img = None
    rows.append({"id": lid, "name": name, "belt": belt, "beltFull": belt_full,
                 "page": page, "img": img, "count": counts.get(lid)})
    first_components.append(parts[0])

# ---- rarity: STAR COUNT (len of the star string) for 0..60 + None
rarity = {str(n): len(lh._rarity_stars(n)) for n in range(0, 61)}
rarity_none = len(lh._rarity_stars(None))

# ---- canonicalBelt: canonical belts (mixed case), Black sub-tiers, past-black
canon_inputs = []
for b in lh.CANONICAL_BELTS:
    canon_inputs += [b, b.lower(), b.upper()]
canon_inputs += ["Black 1", "Black 2", "Black 3", "Black 4", "Black 5", "black",
                 "Project", "Tier 1", "Dan", "Dan Points", "Hall of Fame",
                 "", "  Purple  ", "Grandmaster", "unranked"]
canon = {raw: lh._canonical_belt(raw) for raw in canon_inputs}

# ---- lpuSlug: first component of every row + the docstring specials
slug_inputs = list(dict.fromkeys(first_components +
    ["Mul-T-Lock MT5+", "ABUS 45/30", "American Lock 1100 / A1100",
     "EVVA Dual", "Sémag Klódka"]))
slug = {t: lh._lpu_slug(t) for t in slug_inputs}

# ---- splitCatalogNames: all real names
split = {r["name"]: lh._split_catalog_names(r["name"]) for r in rows}

# ---- bazaar entry keys: representative shapes
entry_inputs = [
    {"url": "https://share.lpubelts.com/?id=abc", "make": "X"},
    {"sellerName": "Ferf", "make": "Abloy", "model": "Protec2", "belt": "Black", "price": "€ 25.00"},
    {"name": "old_shape", "lpubeltsName": "ASSA Twin 2", "price": "€15"},
    {"sellerName": "S", "make": "Kaba", "model": "8", "price": "$1,234.50"},
    {"make": "NoSeller", "model": "Thing"},
]
entrykeys = [{"e": e, "k": lh._bazaar_entry_key(e)} for e in entry_inputs]

# ---- extract_profile_uid
uid_inputs = [
    "https://lpubelts.com/#/profile/AbCdEf123456?name=X",
    "https://lpubelts.com/#/profile/short",
    "https://lpubelts.com/#/lockbazaar",
    "profile/ZZ99xx00yy11",
]
uid = {u: lh.extract_profile_uid(u) for u in uid_inputs}

fixture = {"rows": rows, "rarity": rarity, "rarity_none": rarity_none,
           "canon": canon, "slug": slug, "split": split,
           "entrykeys": entrykeys, "uid": uid}
json.dump(fixture, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
print(f"wrote {out_path}: {len(rows)} rows, {len(split)} split names, "
      f"{len(slug)} slugs, {len(canon)} canon, {len(entrykeys)} entrykeys, "
      f"{len(uid)} uids")
