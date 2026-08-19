# Lock Hunter v5.1.1 — What's new since v5.0.1

A big release: new search filters, smarter results, four more marketplaces, a
faster and more reliable search, and a long list of bug fixes.

## ✨ New features

- **Deal score.** Listings priced at or below 80% of a lock's typical price
  (median of what you've seen across your search history) are flagged **✓ deal**
  and highlighted green, so real bargains stand out.
- **Price range filter.** Two boxes on the results strip hide listings outside a
  min–max band. Prices are normalized to USD so it compares fairly across
  currencies.
- **Site filter.** A dropdown to show only one marketplace/site from the current
  results.
- **Foreign-title glossary.** Foreign listing titles get a compact English gloss
  of common lock/condition terms appended in brackets (e.g. *… · [padlock, used,
  with key]*) across German, French, Spanish, Italian, Dutch, Nordic, Polish and
  Cyrillic — so international results are readable at a glance.
- **Blank-key filter.** "Lock results only" now also hides multilingual
  "blank key / key blank / key-cutting" listings that sell a key *for* a lock
  rather than the lock itself — while keeping real locks that ship *with* keys.
- **Four new marketplaces** (now 45+ in 30+ countries): **Allegro** (Poland),
  **Mercado Libre** (Latin America), **Vinted**, and **Trade Me** (New Zealand).

## 🔧 Improvements

- **All result filters now work AFTER a search — no re-search needed.** "Lock
  results only," "Only eBay that ships to me," and "Exclude pickup / meetup-only"
  are reversible display toggles you can flip while looking at results. The Excel
  export honors all on-screen filters, so it matches exactly what you see.
- **Faster searches.** Every marketplace is now queried in a single concurrent
  wave instead of two, roughly halving sweep time with identical results.
- **Much faster "Top Bazaar Sellers."** It now tries the known feed URL first and
  only falls back to scraping the site if that fails, and it warns you before the
  brief pause while it builds the list.
- **Fewer antivirus false positives.** The app no longer launches any background
  process (PowerShell / ie4uinit) at startup — the behavior that was triggering
  "Trojan:Win32/Wacatac" flags. The remaining flags are the generic
  PyInstaller-packaging heuristic, which clears as the signed build builds
  download reputation.
- **Defaults tuned.** "Lock results only" starts checked on every launch;
  "Exclude pickup / meetup-only" starts unchecked.
- **Cleaner layout.** "Clear results" and "Open log" moved onto the results
  heading line; the filter row sits directly beneath it for more table space.
- **Wishlist buttons.** "New Wishlist Search" is now **"Only new searches"** and
  the two wishlist buttons swapped positions.

## 🐞 Bug fixes

- Fixed the eBay "ships to me" check crashing on every run.
- Fixed a 10× price error on European-style decimals (e.g. "8,5" is now 8.50, not
  85).
- Fixed "Sargent & Greenleaf" / "S & G" listings being dropped from results.
- Fixed dead result links from Finn.no and Taobao (the listing ID was being
  stripped from the URL).
- Fixed multi-word searches on OLX, Ricardo and Buyee (spaces were mis-encoded).
- Fixed a hard crash that could happen when hovering a result to preview its
  photo.
- Fixed the app popping a crash dialog every time you closed the window.
- Fixed the process staying alive in the background after the window was closed.
- Fixed a single background error being able to freeze all live updates until
  restart.
- Fixed the AI web search occasionally returning nothing when a listing's text
  contained square brackets.
- Fixed the Excel export including rows that were hidden on screen.
- Fixed Lock Bazaar seller matching so distinct sellers of the same lock aren't
  collapsed, and id-based matching works on all feed formats.
- Fixed the Owners tab being able to start two collection loads at once.
- Fixed a wishlist hunt silently reverting your "Lock results only" checkbox.
- Fixed an offline price-filter retry loop, corrupt-thumbnail caching, and made
  "reset everything" also clear the wishlist "already seen" baseline.

## Notes

- The four new marketplaces are best-effort: Allegro, Mercado Libre and
  especially Vinted actively block automated requests, so they'll return results
  when the site serves readable pages and quietly return nothing when it doesn't
  — they can only add coverage, never break existing results.
- Antivirus/SmartScreen may still warn on first download; verify the SHA-256 on
  this Releases page and choose Keep/Run anyway, or build the exe yourself from
  source.
