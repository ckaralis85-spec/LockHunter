# Lock Hunter — Roadmap v4 (review-driven fixes + all-new features)

Built directly from the full neutral review (see Lock-Hunter-Code-Review.md).
Nothing here repeats Roadmaps 1–3. Part A is "fix what the review found" —
each item is a verified, concrete issue with a known cost. Part B is new
features. Effort: **S** = an afternoon, **M** = a day or two, **L** =
multi-day.

---

## Part A — Fix first (every item verified in the review)

**A1. One busy-gate for every search writer.** The highest-severity finding:
a live search, wishlist hunt, and batch hunt can run at once and wipe each
other's results (right-click → "Search for X" during a hunt is the easy
trigger). One shared "a search is running" gate across all four entry
points, with a status message when refused. *Effort: S. The single most
important item on this page.*

**A2. Don't let a failed AI call discard the sweep.** Isolate AI-search
failures like eBay failures already are — one Anthropic hiccup currently
throws away a completed 46-site sweep and the previous results. *Effort: S.*

**A3. Make the results table fast.** Debounce the filter/price keystroke
refresh (~250 ms), compute deal medians and rarity maps once per search
instead of on every refresh, and add the missing `listing_history(lock_name)`
index. Turns multi-second freezes at large result sets into tens of
milliseconds. *Effort: S–M.*

**A4. Honest privacy paragraph + document "Translate titles."** The README
still says "nothing is uploaded anywhere" — no longer true with translation
on by default (titles go to a free Google endpoint) and profile IDs going to
lpubelts' Firebase. One truthful paragraph, one line in the release notes,
one tooltip on the checkbox ("titles are sent to a free Google service —
untick to keep everything offline"). Converts the project's one honesty
problem into a strength. *Effort: S. Highest value per minute.*

**A5. Currency sanity for bare "$" prices.** "$45" on Gumtree AU / Trade Me
NZ is parsed as US$45 (~50% over-valued), skewing USD estimates, the price
filter, and deal flags. A small site→currency default map fixes false
"✓ deal"s. *Effort: S.*

**A6. eBay duplicate rows on non-US markets.** With API keys configured, the
API keeps `ebay.de/itm/…` while the scrape canonicalizes to `ebay.com/itm/…`
— same item, two rows. Canonicalize both paths identically. *Effort: S.*

**A7. Settings that actually persist.** `cfg["lock_only"]` and
`cfg["translate_titles"]` are written but never read back. Decide per
checkbox: honor the saved value, or stop writing it — and state the rule.
*Effort: S.*

**A8. Faster, fuller cancellation.** Hunt cancel currently bites only
between locks (1–3 min latency); a single search can't be cancelled at all.
A cooperative cancel flag checked inside the sweep loop + a cancel affordance
on live searches. *Effort: M.*

**A9. "Clear all" that clears all.** It leaves price history, the owners
cache, the image cache, and FB rate stamps. Either wipe them or list what's
kept in the confirm dialog. Also: reconcile `searches` rows stuck at
'running' after a force-close, and refresh exchange rates in >12h sessions.
*Effort: S.*

**A10. Consistent tables.** Header sorting for Owners, Hunt next, and the
two Rarest tables (the pattern already exists to copy); right-click menus on
the Collection tables; one visible rule for what persists. *Effort: S–M.*

**A11. In-app eBay API key entry.** The README advertises eBay API support,
but keys can only be set via environment variables — unreachable for exe
users. A small dialog like the existing Claude-key one. *Effort: S.*

**A12. Export = screen, guaranteed.** The Excel export re-implements the
table's whole filter pipeline against a *different* column layout — the
file's most likely future bug ("export doesn't match screen"). Extract one
shared filtered-rows function both consume. *Effort: S–M.*

**A13. Parser canaries + Firestore tests.** One saved real results page per
marketplace asserted to parse ≥1 listing (turns silent parser rot into a red
test), and canned-JSON tests for the profile-import/Firestore pipeline — the
app's #1 fragility with 0% coverage today. *Effort: M, ongoing payoff.*

**A14. Doc and debris sweep.** Delete stale README.txt; fix the help
template ("Hi Ferf" + email phrasing → GitHub issue wording); finalize
DISCLAIMER/LICENSE; delete the dead `_LOCK_CONTEXT_FILTER`; trim stale
"removed in X.Y.Z" comment narration; one cfg-schema comment block; a
one-line note stating the "one hunt at a time" invariant. *Effort: S.*

## Part B — New features (nothing from Roadmaps 1–3)

**B1. Per-site switchboard.** A checklist of all ~46 marketplaces — untick
the ones you never buy from and every search and hunt skips them: faster
sweeps, less junk, fewer requests. Persisted; one "reset to all" button.
*Effort: M. Big daily payoff for focused hunters.*

**B2. Data & maintenance panel.** One small screen showing what the app is
storing — database size, price-history rows, image-cache size, log size,
owners-cache age — with the clear buttons in one place (including the
existing Clear price history) and each one's consequences stated. Turns the
invisible housekeeping into something the user can see and control.
*Effort: M.*

**B3. Persistent translation cache.** Translations are currently
per-session; store them in a small table so a title is only ever sent to the
translation endpoint once, ever — fewer requests, instant redisplay on
relaunch, and it makes the (free) endpoint last longer. *Effort: S.*

**B4. Tooltips for the dense controls.** Hover explanations for the six
results checkboxes, the greyed-out "Only new searches" (say *why*: "run a
wishlist search first to set a baseline"), and Ctrl/Shift-select on the
Locks tab. The features exist; this makes them discoverable. *Effort: S–M.*

**B5. "What's new" on first launch after an update.** One dialog showing
that version's changes (from a bundled note), once. Users discover features
like batch hunts and translation without reading GitHub. *Effort: S.*

**B6. Country auto-detect on first run.** Read the Windows locale to preset
"My country" instead of defaulting blind — one less setup step, better
ships-to results from minute one. *Effort: S.*

**B7. Multi-open results.** Ctrl/Shift-select result rows → right-click
"Open N listings in browser" (and Delete already hides rows — make it work
on the multi-selection too). Small change, real time-saver during a hot
sweep. *Effort: S.*

## Suggested order

1. **A1 + A2 + A5** in one patch — the correctness batch; small diffs, big
   trust payoff.
2. **A4 + A14** — the honesty/docs batch, an afternoon total.
3. **A3 + A12** — the performance/consistency batch.
4. **B1 + B3 + B4** — the daily-quality-of-life batch.
5. **A13** started early (canaries pay compound interest), the rest of Part
   A opportunistically, then B2/B5/B6/B7 as appetite allows.

Still available from Roadmap v3 (never built, not re-pitched here): "ending
soon" auction flag, restore last results on launch, Craigslist/Kijiji/
Todocoleccion probes, optional proxy, rarity-drift tracking, UI scaling,
hunt-complete chime, download-beside updater.

## Explicitly not recommended (from the review)

Splitting the single file into a package, merging the two search workers, or
adopting a GUI-test framework — in this project's context each costs more
than it returns.
