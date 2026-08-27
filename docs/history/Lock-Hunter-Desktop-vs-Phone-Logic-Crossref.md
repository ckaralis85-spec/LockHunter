# Lock Hunter — Desktop (Windows, v6.1.1) vs Phone (v1.0.8): logic cross-reference

*You asked whether the phone app's logic matches the dialed-in Windows app, function by
function, with no guessing. I compared every shared function in the phone's `LHC` logic
core against its `lock_hunter.py` counterpart, ran four independent deep comparisons, and
then personally re-verified every candidate difference against the actual Python source
**and the live Lock Bazaar feed** (`data.lpulocks.com/lockbazaar/lockBazaarData.json`).
Where a difference only bites on a hypothetical feed shape, I say so; where it bites on
today's real data, I say that too.*

## Update — v1.0.9 (D-1 and D-3 aligned to the desktop)

Per request, the phone was aligned to the desktop on the two differences worth closing:

- **D-1 (Compare sort) — RESOLVED.** The phone's Compare groups now sort by **name only**
  (alphabetical), matching the desktop's default (`_render_compare` keyf = `(r[0] or "").lower()`).
- **D-3 (bazaar matching fidelity) — RESOLVED.** The phone now ports the desktop's full
  matching pipeline: `_fold` (punctuation-preserving), `_norm_sizes` (83/45→8345),
  `_canon_aliases` (S&G→sng, Mul-T-Lock→mtl), and the `_match_tokens` part-number guard
  (FUG500010 rejected) plus non-Latin token carry. Verified **byte-for-byte against
  `lock_hunter.py`**: JS `tokensOf` vs `_lock_tokens` matched on all **836** real catalog
  names, and JS `matchTokens` vs `_match_tokens` matched on all **31,008** title×token
  cases — 0 differences. D-3 below is now closed.

The remaining items (D-2, D-4, D-5 minor; D-6 latent) are unchanged and low/no impact.

**v1.0.10 — perf fix (regression from 1.0.9).** The 1.0.9 matching port recomputed the
expensive fold→alias→size normalization of each listing's text *inside every
listing×lock×component comparison*, making `matchBazaar` ~60× slower (~23 s on desktop,
minutes on a phone). Because `matchBazaar` runs synchronously while the bazaar feed loads
during the onboarding screen, it froze the main thread — the reported "can't tap or type"
onboarding. Fixed by hoisting the per-listing normalization to run once per listing
(`foldTitle`/`matchPrepared`) and memoizing the alias step; match results are byte-for-byte
unchanged (836 tokens + 31,008 cases still 0 diff), and a real iPhone-viewport tap test
confirms onboarding responds in ~20 ms. `matchBazaar` now ~0.4 s for 3,000 listings.

**v1.1.1 — confirmed working; version relabel only.** Ferf confirmed the perf fix also
cured the "works in Safari, breaks when saved to home screen" report — consistent with
iOS home-screen web apps running JS without Safari's full JIT (several× slower), which
turned the 1.0.9 freeze into a minutes-long lock in standalone mode. No code changes
from 1.0.10; version bumped to 1.1.1 per Ferf (md5 ce56f6760633fcd276cd5aedb917eefa).

## Bottom line

The port is faithful. The **large majority of the shared logic is behaviorally identical**
to the desktop — I could not construct a realistic input that makes them differ. A handful
of the phone's choices are deliberate adaptations for the browser, and two of those are
actually *more* correct than the desktop. That leaves a short list of **real differences**,
only one of which is user-visible in normal use (the Compare sort order), and none of which
is a correctness bug.

## Identical — verified faithful ports (no action needed)

These match the desktop for all realistic inputs (quoted both sides, checked edge cases):

| Area | Phone (LHC) | Desktop | Notes |
|---|---|---|---|
| Belt canon / rank / colors | `canonicalBelt`, `BELT_RANK`, `BELT_COLORS` | `_canonical_belt`, `CANONICAL_BELTS`, `_BELT_COLORS` | Same 10 belts, same order, same hex codes |
| Display belt | `dispBelt` | `_disp_belt` | Black keeps its sub-tier ("Black 3"), else canonical |
| Rarity stars | `rarityStars`/`starsTxt` | `_rarity_stars` | Same bands ≤5→5★ … >35→1★; None→5★ |
| LPU slug | `lpuSlug` | `_lpu_slug` | ASCII-alnum kept, space/`/`→`_`, everything else dropped |
| Catalog mapping | `mapCatalog` | `_sync_from_lpu_dataset` loop | All 7 shared fields identical (incl. the `0`-owner-count preservation and the thumbnail→fullsize→http-guard image pick) |
| Firestore value decode | `fsValue`/`decodeFields` | `_fs_value` | Same 6 value types; both fall through to null on timestamp/reference/null types |
| Profile → own/wish/anon | `profileFromFields` | `import_lpu_profile` / `_profile_from_fields` | Owned = `own` (v8.0.3: `safelocksOwn` is ignored on BOTH sides — LPU keeps safes on a separate track whose dataset Lock Hunter does not sync); wishlist = `wishlist`; anon = `privacyAnonymous` |
| Leaderboard parse + rank | `parseLeaderboard`/`rankLeaders` | `fetch_leaderboard`/`load_top_owners` | Same 6 wrapper keys, same filter (`privacyNoLeaderboard`, own>0), same own-desc sort |
| Compare trade math | `runCompare` core | `_compare_worker` | **theyHave = their-owned ∩ your-wishlist; youHave = your-owned ∩ their-wishlist** — identical, and both drop ids not in your catalog |
| Bazaar snapshot key | `bzEntryKey` | `_bazaar_entry_key` | Exact port (url→`u:`, else `c:seller|lock|price-digits`) |
| Bazaar field helpers | `bzSeller/Make/Model/Belt/LockName/Price` | `_bz_*` | Same field precedence/fallbacks |
| "No name" test | `isNoDisplayName` | `_is_no_display_name` | Same 6-string set |
| Profile-UID extract | `extractUid` | `extract_profile_uid` | Same regex, min length 10 |
| Anon sign-in | `anonSignIn` | `_anon_sign_in` | Same endpoint + payload; both proceed token-less on failure |
| Firestore batch read | `fsBatchGet` | `_fs_batch_get` | Same 100-chunk batchGet shape + per-doc fallback (one edge differs — see D-5) |

## Intentional adaptations (correct by design — 3 are neutral, 2 improve on desktop)

1. **Catalog `version` field** — the phone carries the dataset's `version` string; the
   desktop tuple doesn't. Additive, documented; it's how the phone tells apart catalog
   twins (the three "EVVA Dual"s). Neutral.
2. **Bazaar per-lock link uses `?search=<lockId>`** while the desktop's button uses
   `?search=<lockName>`. This is the fix from 1.0.8 and is **more robust** than the
   desktop — the id search resolves multi-name locks ("ASSA 700 / Ruko 700") that a name
   search misses. *Improvement.*
3. **`profileUrlFor` adds `encodeURIComponent`** to the name; the desktop emits it raw.
   The phone feeds its own URL back into Compare and re-parses it, so encoding is required
   for names with `&` or accents to survive the round-trip. **More correct.**
4. **`bazaarSellerUrl` (`?sellerName=`)** is a net-new phone capability; the desktop has no
   per-seller *bazaar* link at all (its seller links go to lpubelts profiles, which the
   phone also mirrors via `profileUrlFor`). New feature, no desktop equivalent to diverge from.
5. **`rarityStars` returns a count, `starsTxt` the glyphs** — the desktop returns the glyph
   string in one function. Same final output, just split for reuse.

## Real differences to be aware of (ranked by real-world impact)

### D-1 — Compare results are sorted differently *(user-visible; same locks, different order)*
The phone always sorts each Compare group by **belt rank, then name**. The desktop's
**default** Compare sort is **name only** (alphabetical); belt-rank ordering is a mode you
opt into by clicking the Belt column header. So out of the box the two show the *same
locks* in a *different order* — the phone groups by belt, the desktop lists A–Z.
*Verified:* desktop `self._compare_sort = ("name", False)` default; phone `bySort` keys on
`BELT_RANK` then `localeCompare`. Easy to align if you want the phone to default to
alphabetical like the desktop.

### D-2 — Bazaar "view this lock" link drops the optional `&belt=` filter *(minor)*
The desktop's open-bazaar button appends `&belt=<belt>` when a belt filter is active; the
phone's link doesn't. Low impact because the phone searches by the lock's **id**, which
already targets exactly one lock (one belt), so the belt filter is redundant under the
phone's scheme.

### D-3 — Bazaar→lock **matching fidelity**: the phone omits 3 desktop normalizations *(edge cases)*
The desktop's token matcher runs extra normalization the phone's `matchTokens`/`tokensOf`
skip: **alias canonicalization** ("S&G"→"sng"), **size gluing** ("83/45"→"8345"), and a
**part-number false-positive guard**. It also carries **non-Latin tokens** the phone drops.
On today's feed the impact is small: every live row carries `lpubeltsName` (the exact
catalog name it was validated to) plus make/model in LPU convention, and the phone adds an
**exact-`lpubeltsName` anchor** the desktop doesn't have — so the common case matches on
both. Divergence only shows up when a bazaar row spells a lock differently from the catalog
(cross-format sizes, `&`-aliases) or uses a non-Latin name. This is the one difference worth
closing if you want *exact* match-set parity; porting `_canon_aliases` + `_norm_sizes` would
do it.

### D-4 — Bazaar listing **count / "new since last visit"** includes non-lock rows *(minor)*
The desktop drops `"Tools"` / `"Gift Certificate"` listings when it loads the feed, so its
listing count and its new-listings snapshot are lock-only. The phone keeps every row in its
count/snapshot and only filters non-lock rows at *match* time. Net effect: the phone's
"N listings" number can be slightly higher, and its (currently un-surfaced) "new listings"
set could include a gift certificate. It does **not** pollute lock matches. Live lock rows
are `listingType:"Lock"`, which the phone keeps correctly.

### D-5 — Owners "couldn't be read" count, in the batch-failure fallback only *(minor; phone is arguably more correct)*
If a Firestore `batchGet` chunk fails and the phone/desktop fall back to one-doc-at-a-time
reads, a person with **no collection doc (404)** is counted as "read, empty" by the phone
but "failed/unavailable" by the desktop. Only affects the "N couldn't be read" tally in that
rare fallback path; the phone is the more consistent of the two (the desktop even treats the
same 404 as "empty" in its *primary* batch path).

### D-6 — Latent: the desktop's embedded-lock-id matcher has no phone equivalent *(inert on today's feed)*
The desktop can match bazaar rows to a lock by an `id` embedded in the row
(`bazaar_entries_for_lock_id` / `_bz_lock_id`), used as its precise first pass. **On the
current live feed this does nothing** — the `validListings`/`listings` rows carry no `id`
field (the lock id lives only inside each row's `url`), so `_bz_lock_id` returns "" and the
desktop falls through to the same name matcher the phone uses. It only activates on the
`allEntries` feed shape (which the desktop enriches with `id`). If LPU ever switches the feed
to carry per-row ids, the desktop would match by id and the phone would still name-match.
Nothing to fix today; worth knowing for the future.

## What I did *not* find
No divergence in the core numbers or trade logic: belts, rarity, catalog fields, collection
math, the Compare intersections, profile decoding, leaderboard ranking, and the snapshot key
are all faithful. The Compare **result set** (which locks trade) is identical to the desktop;
only its display **order** differs (D-1).

## If you want to close any of these
- **D-1 (sort):** make the phone's Compare default to alphabetical like the desktop — ~2-line change.
- **D-3 (match fidelity):** port `_canon_aliases` + `_norm_sizes` (and optionally the part-number guard) into the phone's tokenizer — the only change with real matching impact, medium effort.
- **D-2 / D-4 / D-5:** small alignments if you want exact parity; each is low-impact.
- **D-6:** no action unless the feed format changes.

*Cross-reference done 2026-08-12 against lock_hunter.py v6.1.1, index.html v1.0.8, and the live bazaar feed.*
