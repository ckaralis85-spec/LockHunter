# Lock Hunter — Feature & Tweak Deep Dive

A grounded roadmap of potential additions, based on the current v5.0.4 code. Each
item notes what it is, why it helps a lock collector, rough effort, and risk.
Effort is relative to the single-file Tkinter architecture: **S** = an afternoon,
**M** = a day or two, **L** = a multi-day build. Everything here is optional — a
menu to pick from, not a to-do list.

Ordering favors value-per-effort. My top picks are called out at the end.

---

## 1. Quick wins (low effort, high daily value)

These reuse the display-filter pattern you already have (`_refresh_table` filters
that toggle without re-searching), so they're cheap and low-risk.

**Price range filter (min / max).** Two small boxes on the results strip that hide
listings outside a price band. Collectors constantly think "show me anything under
$X." The USD-normalized price is already computed for sorting, so the filter can
use it. *Effort: S. Risk: low.*

**Filter by site / country.** A dropdown to show only eBay, or only a chosen
marketplace/country. When a sweep returns 200 rows, narrowing to "just German
sites" or "just eBay" is a common need. The `site` column is already stored.
*Effort: S. Risk: low.*

**Remember column widths and window size.** The one polish item still open from
earlier — persist the user's column drags and window geometry to config and
restore them on launch. *Effort: S. Risk: low.*

**Home-currency choice (not just USD).** Today "Show USD estimate" is USD-only
(`open.er-api.com/v6/latest/USD`). Let the user pick their home currency; convert
via the USD cross-rate that's already fetched. A UK/EU collector wants "~£45," not
"~$57." *Effort: S–M. Risk: low.*

**"Copy row" / "Copy all links."** Right-click already exists; add "copy listing
URL" and "copy all visible URLs" so the user can paste a batch into a browser or
a message to a trading partner. *Effort: S. Risk: low.*

**CSV export always available.** The Excel export already offers CSV as a fallback
when openpyxl is missing; expose CSV as a first-class choice so people without
Excel aren't funneled through an error path. *Effort: S. Risk: low.*

---

## 2. High-value builds (medium effort, strong collector payoff)

**Deal score / price context.** You already keep `listing_history` (an append-only
record of every listing ever seen, with price + currency + first-seen date). Use
it to show, per lock, the typical price range and flag a current listing as a
**good deal** when it's meaningfully below the median you've seen. This turns a
list of listings into "which of these is actually worth buying" — the single most
collector-relevant feature on this list. *Effort: M. Risk: low (data already
captured; just needs aggregation + a column/badge).*

**Background wishlist watch + notifications.** Right now the "new on the Bazaar"
check runs once at startup and the full-marketplace wishlist hunt is manual. Add
an opt-in scheduled sweep (e.g. every N hours, or once daily) that runs the free
wishlist hunt across all marketplaces in the background and surfaces only the
*new* listings — reusing the wishlist baseline (`wishlist_seen.json`) you already
maintain. This makes the app work *for* the user passively, which is the natural
endgame of a hunting tool. Pair with a lightweight in-app notification (a Tk
toplevel toast — **not** an OS toast via PowerShell, since that's the antivirus
trigger we deliberately removed). *Effort: M–L. Risk: medium (background
scheduling + making sure it never hammers sites; the `self.after(...)` startup
scheduler and the bazaar-watch worker are good templates).*

**Auto-translate foreign listing titles.** The app searches 40+ countries, so a
lot of results are in languages the user can't read. A small built-in glossary
that annotates common lock/condition terms (e.g. "gebraucht → used", "neu → new",
"selten → rare", "mit Schlüssel → with key") next to foreign titles would make the
international coverage actually usable without paying for the AI. A fuller
machine-translation option could piggyback on the existing optional AI path for
those who want it. *Effort: M (glossary) / S to wire the AI option. Risk: low.*

**Saved specific-listing watchlist.** Beyond watching *locks*, let the user pin a
*specific listing* and get told if it drops in price or disappears. The verify
machinery (`_verify_listing`) and `listing_history` already have most of what's
needed. *Effort: M. Risk: low–medium.*

**Search-health panel.** After a sweep, show a small per-site status line ("38 of
44 sites responded; Kleinanzeigen and Wallapop bot-walled"). The diagnostic log
already records this; surfacing it builds trust and tells the user when coverage
was degraded (so they know to retry) rather than silently returning fewer results.
*Effort: M. Risk: low.*

---

## 3. Coverage & reach (medium effort each, expands the catch)

**More marketplaces.** The biggest gaps by collector traffic:
- **Allegro** (Poland) — huge for Eastern European locks; OLX.pl is covered but
  Allegro isn't.
- **Mercado Libre** (Latin America) — large untapped region.
- **Vinted** — increasingly used for small collectibles across the EU.
- **Trade Me** (New Zealand) — the eBay of NZ.
Each is a `_parse_*` + `search_*_direct` in the same mold as the existing 44, added
to the sweep's dispatch. *Effort: M per site. Risk: low (isolated; a failing probe
already degrades to []).*

**Facebook groups / Marketplace depth.** FB Marketplace is opt-in and single-lock
only today. Collector activity also lives in FB *groups*, which are harder to read
but high-signal. *Effort: L. Risk: medium (FB is hostile to automation).*

---

## 4. Polish & UX tweaks (mostly small)

- **Consolidated Settings dialog.** Country, home currency, API key, watch
  schedule, and the AV/update preferences are scattered; one panel would tidy it.
  *S–M.*
- **Result thumbnails inline** (small image column) instead of hover-only, for
  faster visual scanning. *S–M.*
- **"New since last search" highlighting** on rows, so repeat searches show what
  changed at a glance. *S.*
- **Per-lock notes / priority flag** ("grail") so a user can mark the few locks
  they care most about and sort by it. *S–M.*
- **Bulk/manual wishlist editing** — add or remove wishlist locks without going
  through an lpubelts.com import. *M.*
- **Light theme option** for users who don't want the dark UI. *S.*
- **Keyboard shortcuts** (Enter to search, Ctrl+F to focus filter, Del to remove a
  row — some exist; document and round out). *S.*

---

## 5. Reliability / under-the-hood

- **Per-site adaptive timeouts / backoff.** Sites that reliably bot-wall could be
  tried last or less often, trimming wall-clock without losing the ones that work.
  *M. Risk: medium — must not silently drop coverage.*
- **Result de-duplication across sites** (same seller cross-posting the same lock
  on eBay + a local site). Currently de-duped by URL only. *M.*
- **Structured crash/telemetry opt-in** so real-world failures surface without the
  user manually sending the log. *M.*

---

## Recommended first slice

If you want the highest impact for the least risk, in order:

1. **Deal score / price context** — you're already sitting on the data; it makes
   the results genuinely smarter.
2. **Price-range + site/country filters** and **remember column/window layout** —
   a batch of quick wins that improve every single search.
3. **Home-currency choice** — small, and immediately useful for the international
   user base.
4. **Background wishlist watch + in-app notifications** — the feature that turns
   Lock Hunter from a search box into a hunting assistant. Bigger, but it's the one
   with the most "wow."

Then, as appetite allows, expand coverage (Allegro, Mercado Libre, Vinted, Trade
Me) and add the search-health panel.

## Things I'd be cautious about

- Anything that spawns OS-level notifications or shell processes — keep it in-app
  (Tk) to avoid re-introducing the antivirus false-positive we just fixed.
- Lowering timeouts or dropping "slow" sites to speed things up — that trades away
  results, which cuts against the tool's whole point.
- Persisting more filter states as "sticky" — the recent decision was that "Lock
  results only" should reset to on each launch; apply that same judgment
  deliberately per-setting rather than making everything remembered.
