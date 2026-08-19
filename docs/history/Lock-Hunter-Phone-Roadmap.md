# Lock Hunter Phone — Roadmap

*Built from a full re-audit of every change from v1.0.2 → v1.0.7, done the way you
asked: no guessing. Each bazaar/URL claim below was checked against the actual LPU
source (the belt-explorer and lock-trackers repos) and the live data feed, not against
memory or the desktop app's comments. The audit turned up one real functional bug plus
a handful of leftovers; the fixes are already in **v1.0.8**, and everything else is
laid out here as upgrades and new features.*

---

## 1. What the audit checked, and the verdict

I walked every request you made since 1.0.2 and confirmed the shipped code against it.
All of these are correct in the code as delivered:

- **Priorities removed** from the phone (feature gone; a couple of cosmetic leftovers
  cleaned up in 1.0.8).
- **Swipe-down-to-close** on the detail sheet — gesture logic is correct, including the
  guard that a *scrolled* sheet doesn't close on a downward drag.
- **Compare = trade check** — verified line-for-line against the desktop's
  `_compare_worker`: *they have* = their owned ∩ **your wishlist**; *you have* = your
  owned ∩ their wishlist. Correct.
- **Owners "ADMIN_ONLY_OPERATION" 400** — the code tolerates the disabled anonymous
  sign-in and reads Firestore with a null token, with a per-document fallback if the
  batch read fails. Correct.
- **Owners CSV / Compare CSV / Bazaar tab** — all removed.
- **Clickable Owned / Wishlist tiles** → filtered Locks list. Correct.
- **Compare row → open lock**, **Owner row → run Compare**, **Top wishlist owner → run
  Compare** (the 1.0.7 correction), **Top Bazaar seller → open bazaar**. All wired
  correctly through event delegation.
- **Version in the header top-right.** Correct.

### The one real bug (now fixed in 1.0.8)

**The per-lock "on Lock Bazaar ↗" link never actually filtered to the lock.** It was
built as `…/lockbazaar?id=<lockId>&name=…`. The Lock Bazaar site (lpulocks.com)
**destructures `id` and `name` straight out of the query and never reads them** — I
confirmed this in the live source (`DataProviderLB.jsx`: the exempt set is
`{search, id, tab, name, sellerId, sort, image, …}`; only `search` drives filtering).
So `?id=` opened the *entire, unfiltered* bazaar — which is exactly the "still not
opening to the correct page" you reported.

The fix is the format the belt-explorer itself uses for its own **"VIEW LISTINGS FOR
THIS LOCK"** button (`OpenLinkToLockbazaarButton.jsx`):

```
https://lpulocks.com/#/lockbazaar?search=<lockId>&name=<safeName>
```

The bazaar fuzzy-matches `?search=` against each listing's internal id, and those ids
are shaped `"<lockId>-<sellerId>"` — so searching the 8-character lock id lands exactly
on that lock's listings, and it's **robust for slash-joined multi-name locks** like
"ASSA 700 / Ruko 700" where searching the name matched nothing. This is now verified by
a test that includes a multi-name case.

Where the confusion came from: `?id=<lockId>` *is* a real, working format — but for the
**separate** `share.lpubelts.com` page (the LPU catalog page), not the bazaar. The feed's
own `url` field points there (`share.lpubelts.com/?id=…`), which is precisely the "it
pulls up the LPU page, not the bazaar post" complaint from way back. The two sister
sites use different query keys; the code had them crossed.

### Housekeeping also shipped in 1.0.8

Removed a dead second link-builder that still embodied the old `?id=`/LPU-page behavior;
removed an orphaned CSV-download helper and a leftover "priority" badge style; corrected
two stale bits of on-screen text ("…owners and Bazaar", "profile, priorities, caches");
made the onboarding screen's version number read from the single source of truth (it was
hard-coded, so it would have silently drifted); and made "Clear everything" also reset
the onboarding flag so a full wipe truly starts fresh.

**Test status:** logic 71/71, UI 47/47, rigorous 17/17 — all green on the delivered file.

---

## 2. Fixes still open (ranked)

| # | Fix | Why it matters | Effort |
|---|-----|----------------|--------|
| F-1 | **Owners belt filter resets on refresh.** The Owners belt `<select>` is rebuilt on every full re-render (which fires when the bazaar feed finishes loading and after a profile sync), snapping a belt you picked back to "All belts". | Minor but annoying — a selection can change under you. | S |
| F-2 | **Owners exact-name search doesn't narrow.** Typing an exact lock name that also fuzzy-matches siblings (e.g. "abus 65" → also 65/40, 65/30) shows all variants; the intended "collapse to the exact match" line is a no-op. Needs a product call: collapse to exact, or keep showing variants (showing variants is arguably useful, so this is "decide", not "obviously broken"). | Small UX clarity. | S |
| F-3 | **Dead internal state.** A few result-buffer fields left over from the removed CSV exports are still written but never read. Harmless, purely hygiene. | Code cleanliness. | S |

None of these are user-facing failures; F-1 is the only one a user would notice.

---

## 3. Upgrades (make existing features better)

**"New since last visit" badge — nearly free.** The page already computes the set of
bazaar listings that are new since your last open (it keeps a localStorage snapshot and
diffs it), but nothing shows it. Surfacing a small "NEW" badge on those locks, and/or a
"what's new" filter, is mostly wiring up data that's already there. *Effort: S.*

**True offline / installable PWA.** Add a web-app manifest and a service worker that
caches the catalog and stats JSON. The app then opens instantly and works with no
signal (collection/wishlist re-sync when back online). Also unlocks a proper "Add to
Home Screen" install prompt instead of the manual Share-sheet route. *Effort: M.*

**Feed resilience.** Right now a blocked or slow feed shows a terse message. Add retry
with backoff, a clear per-feed status, and — if `explore.lpubelts.com` or
`data.lpulocks.com` ever turn out to be origin-locked — the daily GitHub-Action mirror
fallback already sketched in the original audit. *Effort: M.*

**Search parity with the desktop's `_fold`.** The phone uses a lighter name-fold than
the desktop (which also does alias and size-token normalization). Porting the fuller
fold would make lock search match the desktop on messy names. *Effort: M.*

**Owners quality-of-life.** Remember the belt filter (see F-1), add pull-to-refresh, and
show a "last refreshed" timestamp so it's clear when owner data is stale. *Effort: S–M.*

**Loading polish.** Skeleton rows while the catalog/feeds load, so first open doesn't
flash empty. *Effort: S.*

---

## 4. New features (net-new capability)

**Watchlist + alerts.** The bazaar has a real watchlist concept. Let a user star locks
on the phone and get a highlighted "watchlist has new listings" view on open. A natural
extension of the "new since last visit" data. *Effort: M.*

**Bazaar seller profile, inline.** Tapping a seller currently opens lpulocks.com filtered
to them. An inline panel — this seller's listings pulled from the feed you already load —
would keep users in the app. *Effort: M.*

**Deep-linkable app.** Make the phone page itself openable to a specific lock or a
specific compare via its own URL (e.g. `#/lock/<id>`), so you can bookmark or share a
lock straight to the app. *Effort: M.*

**Faster compare.** A "compare from QR / paste" flow, and optionally comparing against
several profiles at once to find who you can trade with across a group. *Effort: M–L.*

**Collection insights.** "Closest to your next belt", per-belt completion goals, and a
"rarest you're missing that's for sale right now" cross-reference of your wishlist
against the live bazaar feed. Most of the inputs are already on the page. *Effort: M.*

**Light/dark toggle.** The app is dark-only today; a light theme is straightforward given
the palette is already centralized. *Effort: S.*

---

## 5. Suggested sequencing

- **1.0.9 (quick wins):** F-1 (belt filter), the "NEW listings" badge, loading
  skeletons. All small, all visible.
- **1.1.0 (robustness):** installable/offline PWA + feed resilience. This is the jump
  that makes the phone app feel like a real app rather than a saved webpage.
- **1.2.0 (depth):** watchlist + alerts, inline seller profile, collection insights.
- **Backlog / decide:** F-2 behavior call, search-fold parity, deep-linking, multi-profile
  compare, light theme.

---

## 6. Ground rules for future work (so nothing regresses)

- **Bazaar per-lock link = `?search=<lockId>`**, never `?id=` (that key is inert on
  lpulocks.com). `?id=<lockId>` is only for `share.lpubelts.com`. Per-seller link =
  `?sellerName=<name>`.
- **Firestore reads work with a null token**; anonymous sign-in is disabled at LPU and
  returns HTTP 400 — treat that as expected, not an error.
- **The feed row's `url` field points to the LPU catalog page, not the bazaar** — don't
  use it as the "Lock Bazaar" link.
- **Version stays put until you say bump**, and every delivered file is the exact file
  that was tested (md5-checked).

*Roadmap written 2026-08-12, against the v1.0.8 build.*
