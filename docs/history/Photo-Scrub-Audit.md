# Photo Scrub v6.3.0 — post-delivery double-check (no guessing)

*Re-audit done 2026-08-13 on the exact delivered artifact. Verdict up front: the
delivered `LockHunterv6.3.0.zip` stands as-is — every check passed, no code changes
needed. What remains unverifiable from here is listed plainly at the end with the
exact way each gets settled on night one.*

## What was re-verified, and how

**The artifact itself.** Unzipped the delivered zip fresh: `lock_hunter.py` md5
`a6480e0b…` (matches), phone page `d7e4ef1f…` (matches, untouched v1.2.0), compiles
clean, VERSION 6.3.0, both build scripts carry the phone-page bundling line, both
guides present.

**Checks I had NOT explicitly done before (new this audit):**
- **Name-collision sweep** — all 28 new scrub identifiers (functions, methods, Tk
  variables, cfg keys) grepped against the v6.2.0 baseline: zero pre-existing uses,
  so nothing in the dialed-in app is shadowed or repurposed.
- **AST duplicate-definition scan** of the whole shipped file, module scope and every
  class scope: none. (py_compile can't catch a duplicate `def` silently shadowing an
  existing method — this can.)
- **Test-harness fidelity** — the 42-check suite runs against helpers *extracted* from
  the shipped file; each of the 18 extracted function blocks was AST-compared to the
  real source segments: byte-faithful, so the tests tested exactly what ships.
- **Real-browser gallery render** (previously only syntax-checked): generated a
  gallery from the shipped core and drove it in Chromium — 11/11: cards render, real
  thumbnails load, the missing-image placeholder shows, USD prices display, the
  24-hour section separates, click-through links intact, ✕ hides a card, the hidden
  count updates, **hiding persists across reload** (localStorage), Show-hidden
  reveals, zero page/console errors.
- **Live Vinted pagination** — `vinted.se/catalog?search_text=hänglås&page=2` fetched
  live: a different result set than page 1 plus a pages-1-4 footer. The Vinted
  pagination assumption is now *verified fact*, not a candidate.

**Full regression tally, all green:**
scrub core 42/42 standalone AND 42/42 against the code extracted back out of the
shipped file (byte-identical); phone page md5 unchanged with logic 79, UI 47,
rigorous 17; phone↔PC end-to-end 16/16 — run against the phone server extracted from
the *shipped 6.3.0* file, which is confirmed byte-identical to the tested phone core
(the scrub splice didn't disturb it). Shipped-file spot checks: the wedge-guard,
`pathname2url`, magic-byte sniff, and paced-fetch code all present.

## What cannot be verified from here — and how each settles on night 1

1. **Tradera's pagination parameter.** The `&page=`/`&spage=` candidates are educated
   candidates, not verified (tradera.com refuses my fetch tool via robots rules, and
   no third-party evidence surfaced). The engine self-validates: a wrong parameter is
   detected by content-repeat and the walk stops cleanly — worst case is page 1 only
   per query until we know the real one. **10-second fix available:** on tradera.com,
   search anything, click page 2, and paste me the address-bar URL — I'll set the
   exact parameter.
2. **Vinted through the app's own transport.** My live checks prove the pages exist
   server-rendered for *some* fetchers; the app's comment notes logged-out Vinted
   sometimes serves a script-only shell. If night 1 shows Vinted contributing 0, save
   one search page from your browser (Ctrl+S) and I'll tune the parser to it.
3. **Vinted's two prices.** Real cards show item price and "inkl." buyer-protection
   price; the nearby-price picker could grab either. If gallery prices look ~15% high
   on Vinted cards, that's this — same one-saved-page fix.
4. **A midnight edge:** a nightly time of 23:51-23:59 whose 10-minute grace window is
   stalled across midnight skips that night (the default 02:30 is unaffected).
5. **Windows rendering** of the new settings row (patterns copied exactly from the
   adjacent rows, but Tk can't run in this sandbox).

None of these can corrupt data or wedge the app — each degrades to fewer results with
a clear status line saying so.
