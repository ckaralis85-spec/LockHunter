# Lock Hunter — Roadmap v2 (all-new ideas)

A fresh set of potential fixes and features, none of them from the earlier
roadmap (this deliberately excludes deal score, price/site filters, the
glossary, the four added marketplaces, background wishlist watch, settings
dialog, home-currency, inline thumbnails, keyboard shortcuts, cross-site dedup,
per-lock notes, bulk wishlist editing, light theme, search-health panel, etc. —
all already proposed or shipped).

Effort is relative to the single-file Tkinter app: **S** = an afternoon,
**M** = a day or two, **L** = a multi-day build. Each item notes what new data or
plumbing it needs, because several ideas depend on data the app does NOT capture
today — I've flagged those honestly rather than assume.

Grounding facts this roadmap relies on:
- `listing_history` keeps only the FIRST-seen price per URL (`INSERT OR IGNORE`),
  so anything about price *changes over time* needs a new per-URL price log.
- The `shipping` field is `yes/no/unknown` (does it ship at all) — NOT a shipping
  cost, so "landed cost" needs new parsing.
- The owners cache stores each collector's OWNED set (not their wishlist), so a
  trade matcher needs an extra per-candidate fetch for wants.
- `my_collection` (owned/wishlist) + `locks` (belt, owner_count) are all local,
  so collection analytics need no network.

---

## 1. Collection intelligence (the biggest untapped direction)

**Collection dashboard.** A new tab (or a panel on the Locks tab) that turns your
`my_collection` + catalog into insight: completion per belt ("Blue 12/40 owned"),
total owned vs wishlist counts, your rarest owned locks, and the rarest locks
you're still missing. All from local data — no network. This is the feature that
makes the app feel like it *knows* your collection, not just searches. *Effort:
M. Risk: low. Needs: nothing new (my_collection + locks).*

**"Hunt next" suggestions.** Rank your wishlist by how *gettable* each lock is —
how often and how cheaply it has actually shown up in your search history, cross-
referenced with rarity — so you can separate "grab it, it's common and cheap"
from "grail, pounce if you ever see it." *Effort: M. Risk: low. Needs: reuses
listing_history + rarity; no new data.*

**Per-lock price sparkline.** In the SELECTED LOCK panel, a tiny chart of prices
seen for that lock over time, so you get instant price context while browsing.
*Effort: M. Risk: low. Needs: a per-URL price log (see "price-drop tracking"),
since today's history is first-seen only — otherwise the sparkline is just the
current sweep's spread.*

## 2. Valuation & market data

**eBay SOLD comps.** Show what locks actually *sell* for (completed/sold prices),
not just asking prices — the single most-requested thing for valuing a trade.
**Honest constraint:** the eBay Browse API used today only returns ACTIVE
listings; sold data needs either eBay's Marketplace Insights API (requires a
special access grant) or scraping the web "Sold items" filter. So this is real
work and partly gated by eBay access. *Effort: L. Risk: medium (access/ToS).*

**Total landed cost (price + shipping).** Parse the actual shipping cost from
each listing and show a "≈ $X delivered" figure, since a cheap lock with $40
international shipping isn't cheap. **Needs new data:** the app currently only
records whether an item ships at all, not the cost, so this means adding
shipping-cost parsing to the probes (feasible for eBay and some marketplaces,
best-effort elsewhere). *Effort: M–L. Risk: medium.*

**Price-drop tracking.** Flag a listing you've seen before whose price has
**dropped** since last time ("↓ was $120"). **Needs new data:** record price per
URL over time in a small new table (today's history is first-seen only). Once
that log exists, it also powers the price sparkline above and a "biggest drops"
view. *Effort: M (incl. the new log). Risk: low.*

## 3. Trading workflow

**Trade-partner finder.** Beyond the one-to-one Compare tab: scan the whole
owners list and rank the *best* mutual-trade partners — people who own multiple
locks from your wishlist AND want locks you'd part with — so you find the person
worth messaging, not just check one profile at a time. **Needs:** each
candidate's wishlist (the owners cache has their owned set but not their wants),
so it fetches wishlists for the top candidates. *Effort: L. Risk: medium
(fetch volume / politeness).*

**"Haves for trade" list + duplicate manager.** Let you mark locks you own in
duplicate or would trade, kept as a separate list, and generate a clean "haves"
summary to paste into trade threads. Pairs naturally with the trade-partner
finder. *Effort: M. Risk: low. Needs: one small table + UI.*

**Listing workflow tags.** Mark an individual listing **seen / messaged /
bought / passed**, with a short note, persisted across sessions — so a long hunt
becomes a tracked pipeline instead of re-scanning the same rows. (This is
per-LISTING state, distinct from per-lock notes.) *Effort: M. Risk: low. Needs:
a small listing-state table keyed by URL.*

**Follow a seller.** Track every current listing from a specific Bazaar or eBay
seller you trust (or want to watch), on one screen. The Bazaar feed already
carries a sellerId; eBay listings carry the seller too. *Effort: M. Risk: low.*

## 4. Search power

**Saved custom searches.** Save arbitrary search terms (not just wishlist locks)
— e.g. "Abloy protec2 prototype", "vintage Chubb" — and re-run any of them in a
click. Different from the wishlist hunt, which is tied to catalog locks. *Effort:
S–M. Risk: low.*

**Negative-keyword & seller blocklist.** A user-editable list of words that
permanently hide junk you never want ("replica", "reproduction", "3d printed",
"sticker", "poster") and specific sellers to mute. Distinct from the built-in
lock/blank-key filters — this is *your* personal denylist. *Effort: S. Risk:
low. High daily-annoyance payoff.*

**Belt & rarity filters on results.** Two more result-strip controls: show only a
chosen belt, or only rare locks (e.g. 4★–5★). The results table already computes
each row's rarity and can look up its belt, so this is cheap and immediately
useful for focusing a big sweep on the good stuff. *Effort: S. Risk: low.*

**Condition filter (new / used).** Infer condition from title keywords (the app
already has a multilingual sense of "used/new" from the glossary work) and let
you filter to one or the other — re-introducing the condition control that was
removed in 4.7.5, but this time as a smart, reversible display filter. *Effort:
S–M. Risk: low.*

**Broader / fuzzy match toggle.** An optional "loosen matching" switch that
tolerates misspellings and model-number variants (relaxing the strict all-tokens
rule), for when an exact search comes up dry. *Effort: M. Risk: medium (can add
noise — make it opt-in and clearly labelled).*

## 5. Portability & sharing

**Backup & restore.** One button to export your collection, wishlist, saved
searches and settings to a single file, and another to import it — so moving to a
new PC (or recovering after a reinstall) is painless. *Effort: S–M. Risk: low.*

**Shareable wishlist / haves card.** Generate a clean image or PDF of your
wishlist (or haves) — names, belts, rarity — to post in trade forums or Discord.
*Effort: M. Risk: low.*

**UI localization.** Translate the app's own interface (menus, buttons, labels)
for its heavily international user base — starting with a couple of languages and
a simple string table. *Effort: L. Risk: low but ongoing (maintenance).*

---

## Recommended first slice

1. **Collection dashboard** — highest "wow," pure local data, no network risk;
   makes the app feel like it understands *your* collection.
2. **Belt & rarity result filters + negative-keyword blocklist** — a batch of
   quick, low-risk wins that improve every search and cut daily annoyance.
3. **Listing workflow tags ("seen / messaged / bought")** — turns hunting into a
   tracked pipeline; modest new table, big workflow payoff.
4. **Price-drop tracking + per-lock sparkline** — do these together, since both
   ride on the same new per-URL price log; they add real market intelligence.

Then, as appetite allows: the trade-partner finder and "haves" list (the social/
trading layer), and the bigger bets — eBay sold comps and landed cost — where the
value is high but the data is partly gated by eBay access and extra parsing.

## Cautions carried over

- Keep any new background work in-app (Tk), never OS-level shell/PowerShell — the
  antivirus fix depends on the app spawning no child processes.
- Anything that fetches *more* per search (trade matcher, sold comps, shipping
  cost) must stay polite and degrade to nothing on failure, exactly like the
  existing probes — never block or slow the core search.
- Features that need new data (sold comps, landed cost, price-drop history) can't
  show anything for locks searched *before* the data starts being captured — so
  they get better over time, and should say so rather than look empty.
