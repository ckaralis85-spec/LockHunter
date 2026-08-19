# Lock Hunter v5.1.1 — Full Neutral Review

Three independent reviews were run over the entire codebase (13,385 lines) and
every shipped document — one on architecture and code quality, one on
correctness/robustness/performance, one on features, UX, privacy, and test
coverage. This is the combined result: strengths and weaknesses both, no
cheerleading. Line numbers refer to lock_hunter.py v5.1.1.

## The overall verdict

Lock Hunter is an unusually disciplined single-file application. The layered
structure (constants → pure helpers → ~45 probes → storage → services → GUI
class) is consistent; the threading model is uniform and **correct** — all
~24 worker threads communicate with the UI exclusively through one queue, and
no thread touches Tk directly (the classic Tkinter crash source, fully
avoided); config, log, and image writes are all atomic; every network call
has a timeout; the failure story for non-technical users (crash logs, plain
dialogs, graceful degradation of all ~50 external dependencies) is far better
than most hobby software. The comment culture is a genuine asset: comments
explain *why*, record invariants, and document Windows-specific traps.

The honest weaknesses cluster in four places: a **feature-level race** (three
different "search" entry points can wipe each other's results), a **results
table that freezes for seconds** at large scale because it fully rebuilds on
every keystroke, a **privacy claim in the README that is no longer true** now
that Translate titles is on by default, and a **5,650-line god class** whose
implicit invariants are starting to accumulate tax. None of these are fatal;
all are fixable at modest cost.

## Strengths worth keeping

**The probe layer is the best architectural decision in the file.** The ~45
marketplace searchers are not copy-paste: they're 5–9-line wrappers over one
shared 47-line engine, with the newest ~21 sites as one-liners. Adding a
marketplace costs 10–40 lines. Every probe fails independently to an empty
list — one hostile site can never hurt a sweep.

**Degradation engineering is excellent everywhere.** Exactly one hard
dependency (requests). Pillow missing → no thumbnails, app fine. curl_cffi
missing → plain transport with the same retry count. openpyxl missing → a
polite dialog offering CSV. Offline launch → status lines, never dialog
storms. Bot walls are correctly treated as "keep, unverified," not "dead."

**Durability discipline.** WAL + busy timeout on every connection; the
900-row catalog sync is one transaction (mid-write failure rolls back
cleanly); config saves are atomic; the log and image cache cap themselves;
listing history self-caps at 20k rows; corrupted thumbnails self-heal.

**The free search path costs zero verification requests** — everything
scraped is pre-verified at parse time, and the verifier only re-fetches
AI-sourced listings. Thread-pool sizing is right: all ~47 sites in one wave,
eBay overlapped with the sweep, Facebook opt-in and rate-limited (3/hour,
persisted).

**The test suite (8 files, 133+ checks in the harness alone, all green) is
real.** A stubbed tkinter lets the *actual* code run headless; a robustness
sweep feeds garbage to every parser — current and future — and asserts no
crash; the lock-context filter carries a 50+ title multilingual corpus grown
from real field regressions; rendering, dashboard math, batch-hunt baseline
isolation, and translation batching are all tested against real functions.

**The five tabs form a coherent loop** (find → catalog → track → compare →
source) with well-designed cross-tab jumps, a consistent visual idiom, and a
thoughtful first-run path (auto-sync, optional profile, API key deliberately
not requested until AI search is enabled).

## Weaknesses and risks, ranked

### 1. The unguarded-writers race (highest-severity correctness finding)
Three entry points — a live search, the wishlist hunt, and the batch hunt —
each start a worker that begins with `DELETE FROM listings`, and they do not
all check each other. The hunts disable each other's buttons but never the
Search button; worse, right-click → "Search for X" on the Locks tab starts a
search programmatically even mid-hunt. Concrete scenario: start a 270-lock
wishlist hunt, right-click-search one lock ten minutes in — the new search
**erases everything the hunt has accumulated**, the two writers interleave,
and each one's "done" signal re-enables the other's buttons while it still
runs. No crash, but corrupted results and a lying UI. (~15-line fix: one
shared busy-gate across all four entry points.)

### 2. One failed AI call discards a completed free sweep
In a combined search, eBay failures are isolated per-future but an AI-search
exception propagates — after the old results were already deleted. A single
Anthropic 529 throws away a multi-minute, 46-site sweep *and* the previous
table. (~5-line fix.)

### 3. `_refresh_table` rebuilds everything on every keystroke
The filter box and both price boxes trigger a full rebuild per keystroke with
no debounce, and each rebuild rescans the entire price history for deal
medians (up to 20,000 currency parses — hundreds of thousands of regex
operations), rebuilds the rarity map, and re-inserts every row into the
Treeview. At a few hundred rows it's a visible stutter; at the 10k ceiling
it's **multi-second UI freezes per keystroke**. There are also zero database
indexes — `listing_history(lock_name)` is the hot one. (Debounce + caching
the medians per-search + one index turns seconds into tens of ms.)

### 4. The README's privacy claim is no longer true
"…nothing is uploaded anywhere" coexists with a default-ON Translate titles
feature that sends up to 80 foreign listing titles per run to Google's
unofficial translate endpoint — documented nowhere (not in the README, not in
release notes). Also undisclosed: profile UIDs go to lpubelts' Firebase, and
the Owners tab bulk-downloads every leaderboard collector's public collection
into a local cache. None of this is nefarious — but the honest paragraph
should say: everything is stored locally, nothing goes to any server *of the
app's* (there is none), and the third parties contacted are the marketplaces
(your search terms), lpubelts (your profile ID), Google translate (listing
titles only — untick to stay offline), an exchange-rate service, and GitHub.
The API key sits in plaintext in cfg.json — normal for hobby tools, worth one
sentence.

### 5. Currency and dedup blind spots that skew real decisions
A bare "$" is always parsed as USD — so a Gumtree AU or Trade Me NZ "$45"
listing is over-valued ~50%, polluting the USD estimate, the price filter,
and the deal-score median (false "✓ deal" flags). Separately, when eBay API
keys are configured, the API keeps `ebay.de/itm/…` URLs while the scrape
canonicalizes to `ebay.com/itm/…` — the same item can appear twice on non-US
markets. (Both ~15-line fixes.)

### 6. The god class and its implicit invariants
`LockHunter` holds 159 attributes across 160 methods (5,650 lines, 42% of the
file), defended by 85 `getattr` + 30 `hasattr` guards against an unstated
construction order. `_wishlist_hunt_running` is one boolean shared by two
features and consulted at 8 sites — nothing enforces it. The config dict is
schema-less, and it shows: `cfg["lock_only"]` and `cfg["translate_titles"]`
are **written but never read** — those two checkboxes silently don't persist
(currently masked by the deliberate always-on defaults). The queue pump
dispatches 27 message kinds through one 190-line elif chain. Section banners
inside the class have drifted (Compare methods filed under Owners, etc.).

### 7. The risk surface is ~90% third parties honoring undocumented interfaces
Ranked most-fragile first: lpubelts' Firestore internals (profile import,
Compare, Owners — one security-rules change kills the entire "your
collection" half of the app at once, with zero test coverage); marketplace
HTML (any redesign silently zeroes that site — graceful but *undetectable*);
the Bazaar feed shape; the gtx translate endpoint (best-degrading of the
lot); the LPU dataset URLs; eBay's search pages. The test suite is inverted
relative to this ranking — the untested subsystems are precisely the most
likely to break. Honest coverage estimate: ~30–35% of code paths but only
~15–20% of the risk surface. A "canary" fixture set (one saved real results
page per marketplace, asserted to parse ≥1 listing) would turn silent parser
rot into a red test.

### 8. UX inconsistencies
Header sorting exists on Search (3-state, persisted), partially on Locks and
Compare, and **not at all** on Owners, Hunt next, or the Rarest tables — same
look, silent nothing. Right-click menus exist on four tables but not the
Collection tab's. Which settings persist across launches follows no visible
rule. Batch hunts depend on Ctrl/Shift-select knowledge explained nowhere
in-app; "Only new searches" greys out with no explanation; "Translate titles"
is one unexplained checkbox among six. eBay API keys are configurable only
via environment variables — advertised in the README yet effectively
unreachable for exe users.

### 9. Housekeeping debris
"Clear all" promises a complete reset but leaves the price history, owners
cache, image cache, and FB rate-limit stamps. A dead constant
(`_LOCK_CONTEXT_FILTER`) carries a misleading comment. Version-history
narration ("removed in 4.7.5…") is embedded through the code and several
instances are already stale. README.txt ships as a stale pre-5.1 duplicate of
README.md. The help report still opens with "Hi Ferf," and email phrasing
though it now files a GitHub issue. The DISCLAIMER self-describes as a
placeholder; the LICENSE copyright line is still unset. A search interrupted
by closing the app leaves a `searches` row stuck at 'running' forever.
Exchange rates go stale in sessions longer than 12 hours. Cancelling a hunt
takes up to one full lock's sweep to bite, and a single search can't be
cancelled at all.

## What the reviewers explicitly do NOT recommend

Splitting the file into a package (defeats the deliberate one-file
distribution and the audience), merging the two search workers (their control
flows differ enough that clarity would suffer), or adopting a GUI-testing
framework (cost far exceeds value; the pure logic is already well tested).
The single-file constraint is working — the discipline inside it is what
needs incremental care.

## Bottom line

This is a capable, genuinely well-engineered app for its context, with a
handful of concrete, cheap, high-value fixes waiting (the busy-gate, the AI
isolation, the refresh debounce, the privacy paragraph, the currency map) and
a longer maintainability tail that can be paid down opportunistically. The
paired Roadmap v4 turns every finding above into an actionable plan.
