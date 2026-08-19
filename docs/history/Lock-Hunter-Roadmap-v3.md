# Lock Hunter — Roadmap v3 (all-new, post-v5.2.0)

Every idea here is new: nothing from Roadmap 1, nothing from Roadmap 2, and no
extensions of the Collection dashboard / Hunt next that just shipped. Each item
is grounded in what the code actually does today — I checked, and two ideas
died in research because the app already handles them (eBay already searches
the right regional domain per country, and the search history table already
caps itself at 20,000 rows). What's left is verified real.

Effort: **S** = an afternoon, **M** = a day or two, **L** = multi-day.

---

## 1. Search & results

**"Ending soon" on auctions.** Auction listings currently look identical whether
they end in 20 minutes or 6 days — the app never reads end times at all
(verified: nothing parses `itemEndDate` or "time left"). The eBay API returns
the exact end time on every listing, so eBay auctions could show "ends 2h 14m",
sort by it, and flag anything under a few hours in red — the difference between
sniping a grail and finding it ended. Scraped sites would be best-effort (many
show "time left" text that can be parsed; those that don't just show nothing).
*Effort: M. Risk: low for eBay, best-effort elsewhere.*

**Batch hunts beyond the wishlist.** The wishlist hunt engine already sweeps a
list of locks in one run — but the only list it accepts is your wishlist. Let it
take any set: **hunt a whole belt** ("search every Purple I don't own"), hunt
the current filtered view of the Locks tab, or a hand-picked selection. Same
engine, new entry points. *Effort: M. Risk: low — reuses the existing hunt
machinery unchanged.*

**Restore last results on launch.** Your last sweep's results are already
sitting in the local database when the app starts (the table is only cleared
when the *next* search begins) — but the app boots to an empty table anyway.
Load them back on startup with a "results from your last search — Tue 19:04"
note. Close the app mid-hunt, reopen, nothing lost. *Effort: S. Risk: low —
the data is already there; this just reads it.*

**North-America coverage gap: Craigslist & Kijiji.** The current 45+ sites are
strong in Europe and Asia but the only North-American local-classifieds
coverage is Facebook Marketplace. **Craigslist** (US) and **Kijiji** (Canada)
are the two big absences — Craigslist is even name-checked in the app's own
AI-search hints but has no direct probe. Honest caveat: Craigslist aggressively
blocks automation, so like Vinted it would be best-effort — returns results
when served a readable page, quietly returns nothing when not, never breaks
the rest of the sweep. **Todocoleccion** (Spain's collectibles marketplace,
also already named in the AI hints but never probed) is a natural third.
*Effort: S–M per site. Risk: medium on Craigslist (blocking), low on the rest.*

**Optional proxy for bot-walled sites.** Vinted, Allegro and (if added)
Craigslist block many datacenter/repeat requests. A single optional setting —
"route scraping through this proxy" — would let users who have a proxy or VPN
endpoint punch through the walls. The scraping transport is one shared function,
so it's one plumbing change, off by default, zero effect when unset. *Effort:
M. Risk: low technically; the user has to bring their own proxy.*

## 2. Catalog intelligence

**Rarity drift + catalog changelog.** Every catalog sync overwrites each lock's
owner count in place — the app keeps no history (verified: no snapshot of
owner_count anywhere). Snapshot the counts at each sync and the app can tell
you what *changed*: "Abloy 342 went 12 → 19 owners since June" (getting more
common — maybe don't overpay), locks whose count barely moves (permanently
rare), and a "what's new" note after each sync listing locks LPU added to the
catalog or whose belt changed. One small snapshot table, written on sync —
starts paying off from the second sync onward. *Effort: M. Risk: low.*

## 3. Quality of life

**Remember the window.** Size, position, maximized state, and your last sort
column are recomputed or reset on every launch (verified: the config file
stores filters and country, but no geometry or sort keys). Save them on close,
restore on open — the app opens exactly the way you left it. *Effort: S.
Risk: low.*

**UI scale / font size setting.** There is no scaling control at all today
(verified: no tk-scaling call anywhere). On a 4K laptop screen the app renders
small; for anyone who just wants bigger text there's no recourse. A single
"Interface size: 100% / 125% / 150%" setting that applies Tk's global scaling
at startup fixes both. *Effort: S–M. Risk: low.*

**Hunt-complete chime + taskbar flash.** A full wishlist hunt takes minutes,
and finishing silently means you alt-tab back to check. A quiet optional chime
(Python's built-in winsound — in-process, spawns no child process, so it
respects the antivirus fix) plus a taskbar flash when a sweep or hunt finishes.
*Effort: S. Risk: none.*

## 4. Housekeeping fixes (all verified in the code)

**Log rotation.** `lockhunter.log` is append-only forever — every search adds
lines and nothing ever trims it, so after months of use it silently grows
without bound. Cap it (e.g. keep the last 2 MB, rotating once on startup).
*Effort: S.*

**Image-cache cap.** Every thumbnail ever previewed is written to the
`images/` cache folder and nothing ever deletes them (verified: files are
written, never pruned). Years of hunting = an ever-growing folder. Prune
oldest-first past a size cap (e.g. 200 MB) at startup. *Effort: S.*

**Smoother updates.** The update check currently only tells you a new version
exists and links the Releases page. It could download the new exe for you —
with one honest caution: an app that replaces its own exe is exactly what
antivirus heuristics hate, so the safe version downloads the new file *next to*
the old one and opens the folder, rather than self-replacing. *Effort: M.
Risk: the self-replace variant would undo the antivirus work — do the
download-beside variant or not at all.*

---

## Suggested order

1. **The two S-tier housekeeping fixes + remember-the-window + chime** — one
   small batch, ships fast, makes daily use feel finished.
2. **Restore last results on launch** — cheapest real feature, data already
   present.
3. **"Ending soon" auctions** — the highest hunt-value item here; eBay first,
   best-effort elsewhere.
4. **Batch hunts (whole belt / missing locks)** — big power feature, low risk,
   reuses proven machinery.
5. **Rarity drift + catalog changelog** — start snapshotting early so the data
   exists; the UI can come later.
6. Then as appetite allows: Craigslist/Kijiji/Todocoleccion probes, the proxy
   setting, UI scaling, and the download-beside updater.

## Constraints carried forward

- No child processes, ever (chime uses in-process winsound; updater must not
  self-replace) — the antivirus fix depends on it.
- New probes degrade to nothing on failure, never slow or break the sweep.
- Rarity drift shows nothing until the second catalog sync — it should say
  "tracking started, check back after your next sync" rather than look broken.
