# Lock Hunter v5.1.0 — What's new since v5.0.1

A huge release: two new tabs' worth of collection intelligence, batch hunting,
new search filters, smarter results, four more marketplaces, a faster and more
reliable search, quality-of-life polish, and a long list of bug fixes.

## ✨ New features

### Collection dashboard (new Collection tab)
- **Belt progress, lpubelts.com-style.** Every belt from White to Black in its
  official LPU colour, each with a completion bar ("Blue — 12 / 40 (30%)"),
  plus your Owned / Wishlist totals and an overall "% of the catalog owned"
  line. All from local data — no network.
- **Hunt next.** Your wishlist ranked by how *gettable* each lock is: how many
  times it has actually appeared in your search history, its typical price
  (median of what you've seen, in USD), and its rarity — boiled down to a
  plain verdict: **Grab it** / **Shows up often** for common locks you see a
  lot, **Keep hunting** for occasional ones, and **Grail — pounce** for rare
  locks you've never seen. Double-click a row to jump straight to a search for
  that lock.
- **Rarest you own / Rarest you're missing.** Two side-by-side lists surfacing
  your scarcest locks and the rarest catalog locks still absent from your
  collection. Black-belt locks show their exact sub-tier ("Black 3"), matching
  how LPU displays them.
- The dashboard refreshes automatically after every catalog sync, profile
  import, and reset.

### Batch hunts — "Hunt these locks" (Locks tab)
- Hunt **any set of locks**, not just your wishlist: Ctrl/Shift-select rows to
  hunt exactly those, or select nothing to hunt everything currently shown by
  the Show / Belt / Find filters. *"Every Purple I don't own" is just
  Belt: Purple + this button.*
- Locks you already own are skipped automatically (unless you're in the
  "Locks I own" view, where hunting your own locks is clearly the point) — and
  the confirmation tells you exactly what will run.
- Also available from the right-click menu when several rows are selected.
- Uses the same FREE search engine as the wishlist hunt (eBay + ~46
  marketplaces + Lock Bazaar, no API credits), warns before big hunts, can be
  cancelled mid-run, and **never disturbs the wishlist's "only new" baseline**.

### Smarter results
- **Deal score.** Listings priced at or below 80% of a lock's typical price
  (median across your search history) are flagged **✓ deal** and highlighted
  green, so real bargains stand out.
- **Price range filter.** Two boxes on the results strip hide listings outside
  a min–max band. Prices are normalized to USD so it compares fairly across
  currencies.
- **Site filter.** A dropdown to show only one marketplace/site from the
  current results.
- **Foreign-title glossary.** Foreign listing titles get a compact English
  gloss of common lock/condition terms appended in brackets (e.g. *… ·
  [padlock, used, with key]*) across German, French, Spanish, Italian, Dutch,
  Nordic, Polish and Cyrillic — so international results are readable at a
  glance.
- **Blank-key filter.** "Lock results only" now also hides multilingual
  "blank key / key blank / key-cutting" listings that sell a key *for* a lock
  rather than the lock itself — while keeping real locks that ship *with* keys.

### More coverage
- **Four new marketplaces** (now 45+ in 30+ countries): **Allegro** (Poland),
  **Mercado Libre** (Latin America), **Vinted**, and **Trade Me**
  (New Zealand).

### Quality of life
- **Remembers your window.** Size, position, maximized state, and your last
  results-sort choice are saved as they change and restored on the next
  launch — clamped back on-screen if the monitor they were on is gone
  (multi-monitor setups included).
- **Self-maintaining.** The app log and thumbnail cache now cap themselves at
  startup (≈2 MB / ≈200 MB, oldest first), so months of hunting never
  silently eat disk.

## 🔧 Improvements

- **All result filters now work AFTER a search — no re-search needed.** "Lock
  results only," "Only eBay that ships to me," and "Exclude pickup /
  meetup-only" are reversible display toggles you can flip while looking at
  results. The Excel export honors all on-screen filters, so it matches
  exactly what you see.
- **Faster searches.** Every marketplace is now queried in a single concurrent
  wave instead of two, roughly halving sweep time with identical results.
- **Much faster "Top Bazaar Sellers."** It now tries the known feed URL first
  and only falls back to scraping the site if that fails, and it warns you
  before the brief pause while it builds the list.
- **Fewer antivirus false positives.** The app no longer launches any
  background process (PowerShell / ie4uinit) at startup — the behavior that
  was triggering "Trojan:Win32/Wacatac" flags. The remaining flags are the
  generic PyInstaller-packaging heuristic, which clears as the signed build
  builds download reputation.
- **Crash-proof settings.** The config file is now written atomically, so a
  power cut or forced shutdown mid-write can never wipe your settings, API
  key, or country.
- **Defaults tuned.** "Lock results only" starts checked on every launch;
  "Exclude pickup / meetup-only" starts unchecked.
- **Cleaner layout.** "Clear results" and "Open log" moved onto the results
  heading line; the filter row sits directly beneath it for more table space.
- **Wishlist buttons.** "New Wishlist Search" is now **"Only new searches"**
  and the two wishlist buttons swapped positions.

## 🐞 Bug fixes

- Fixed the eBay "ships to me" check crashing on every run.
- Fixed a 10× price error on European-style decimals (e.g. "8,5" is now 8.50,
  not 85).
- Fixed "Sargent & Greenleaf" / "S & G" listings being dropped from results.
- Fixed dead result links from Finn.no and Taobao (the listing ID was being
  stripped from the URL).
- Fixed multi-word searches on OLX, Ricardo and Buyee (spaces were
  mis-encoded).
- Fixed a hard crash that could happen when hovering a result to preview its
  photo.
- Fixed the app popping a crash dialog every time you closed the window.
- Fixed the process staying alive in the background after the window was
  closed.
- Fixed a single background error being able to freeze all live updates until
  restart.
- Fixed the AI web search occasionally returning nothing when a listing's text
  contained square brackets.
- Fixed the Excel export including rows that were hidden on screen.
- Fixed Lock Bazaar seller matching so distinct sellers of the same lock
  aren't collapsed, and id-based matching works on all feed formats.
- Fixed the Owners tab being able to start two collection loads at once.
- Fixed a wishlist hunt silently reverting your "Lock results only" checkbox.
- Fixed an offline price-filter retry loop, corrupt-thumbnail caching, and
  made "reset everything" also clear the wishlist "already seen" baseline.

## Notes

- The four new marketplaces are best-effort: Allegro, Mercado Libre and
  especially Vinted actively block automated requests, so they'll return
  results when the site serves readable pages and quietly return nothing when
  it doesn't — they can only add coverage, never break existing results.
- "Hunt next" and the deal score get smarter over time: both are built on your
  own search history, so they start paying off after your first few sweeps.
- Antivirus/SmartScreen may still warn on first download; verify the SHA-256
  on this Releases page and choose Keep/Run anyway, or build the exe yourself
  from source.
