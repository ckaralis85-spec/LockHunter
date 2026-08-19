# Overnight Photo Scrub — design & feasibility (nothing built yet)

*The idea: a nightly generic search ("lock," translated) on Vinted + Tradera that
compiles a browsable wall of listing thumbnails — USD price under each, click to open
the listing — so unnamed locks ("gammalt hänglås," no brand in the title) stop being
invisible to name-based hunting. Verified 2026-08-12 against the real v6.2.0 code and
the live sites where possible.*

## What I verified (not guessed)

**The sites.** Vinted.se, checked live: a generic "hänglås" search returns **500+
results**, prices in SEK, no bot-wall on the search page — and the listings are exactly
the target genre ("Hänglås med 2 nycklar!", "Rosa hänglås med nyckel"). Tradera's search
page refused my sandbox fetch tool (robots policy — a tool restriction, not a site
verdict), so Tradera's result counts and pagination get confirmed on your PC during the
build; its parser is already-shipped working code (JSON-LD ItemList with prices, and
your site-health history shows it delivering).

**Your app is closer to ready than expected.** Four pieces already exist:

1. The probe pipeline **already supports images** — `_generic_probe` rows carry an
   optional image slot (`row[3]`); the Tradera/Vinted parsers just don't fill it yet
   (they return title/price/url only). Adding image extraction is a parser extension,
   not new architecture.
2. **Generic mode already works**: with an empty lock name, token filtering passes
   everything through. A "scrub" is the same probe with no name plus a pagination loop.
3. **USD conversion is solved** — the app fetches daily rates and has `_usd_estimate`;
   SEK→USD is the same path the results table's "Show USD estimate" uses.
4. **Thumbnail cache + dedupe patterns exist** — the images folder with its startup
   sweep, canonical-URL keys, and the "new since last visit" snapshot logic all extend
   naturally.

**Relevant history.** The scheduled-hunt subsystem was deliberately removed in 6.1.0 at
your request. So "overnight" here will NOT quietly rebuild that — the trigger mechanism
is an explicit decision below.

## How it would work

**Scrub engine** (headless, reusing the probe transport): for each site, run the
translated generic queries — Tradera `hänglås` (Swedish for padlock; plain `lås` is an
option but much noisier), Vinted.se `hänglås` (other Vinted countries, e.g. .de
`Vorhängeschloss`, can come later) — walking pages politely: one page every 6–10
seconds, hard caps per site per night, stop immediately on a 403/429 with backoff.
Each listing: title, price, link, image URL. New-vs-seen dedupe against a small
`scrub_listings` table; only NEW listings download a thumbnail (capped, auto-pruned by
age). Price parsed and converted to USD with the cached rates ("15,00 kr" → "$1.40").

**The gallery**: a self-contained HTML photo grid — thumbnail, USD price beneath, site
badge, "NEW" section on top, every thumbnail clickable straight to the listing. Opens
in your browser from a desktop button; and, because the phone-link server already
serves pages, the same gallery can be one more endpoint so you can flick through it on
the couch from the phone app.

**The trigger** (your decision): a manual "Scrub now" button; or a minimal "run tonight
at HH:MM while the app is open" one-shot (not the old scheduler subsystem); or a
Windows Task Scheduler entry running a headless `--scrub` mode. PC must be on in any
case.

## Potential issues — the honest list

1. **Noise is the price of admission.** A generic padlock query returns bike locks,
   luggage locks, chains, smart locks, novelty items. Expect well over half noise.
   The design leans into it: photo triage is fast for a human eye, plus a per-thumbnail
   "hide" (like never-show-again) and optional keyword mutes (cykellås…). Filtering
   harder would defeat the purpose — the gems are unlabeled.
2. **Blocking risk.** Overnight pagination is a different traffic profile than today's
   one-page probes. Too greedy → blocks that could also hurt your NORMAL searches from
   the same IP. Mitigation is built into the design: slow pacing, low page caps
   (start ~10–20 pages/site), jittered timing, one site at a time, instant stop on a
   block response. Vinted has the stronger bot-protection reputation — its caps start
   lower.
3. **Image extraction is new per-site code.** Tradera's JSON-LD usually carries image
   URLs (natural extension of its existing parser). Vinted's images live in embedded
   page JSON — my sandbox fetch can't confirm their exact shape (text conversion drops
   images — proves nothing either way), so that's a verify-during-build item on your
   machine.
4. **Tradera specifics unverified from here** (robots policy) — counts, pagination
   parameter, per-page size all get confirmed on-device, not assumed.
5. **Two-price listings.** Vinted shows item price and "inkl." buyer-protection price —
   we show the item price. Tradera has current-bid vs buy-now — shown as parsed, labeled.
6. **Storage.** Hundreds of thumbnails/night ≈ tens of MB/week. Cap + age-pruning from
   day one (the images folder already has a sweep to extend).
7. **Stale listings.** Sold items linger in the gallery. Simplest honest fix: age
   badges + auto-expiry after N days (re-checking each listing would multiply traffic).
8. **Politeness/ToS.** Same personal-use scraping the app already does, but bulk and
   scheduled — modest caps are the mitigation, and they're configurable.

## Pros

- Opens the one channel name-search can't reach: unnamed, misspelled, and mislabeled
  locks — precisely where underpriced rarities hide.
- Photo triage + USD-at-a-glance makes deal-spotting near-instant.
- Mostly reuses proven machinery (transport, rates, cache, dedupe) — a moderate build,
  not a new app.
- Free (no API keys), and it compounds: every night only the new listings surface.
- Phone-gallery synergy with the LAN server you already have.

## Cons

- A majority-noise stream that needs your eyeballs — that's inherent to the idea.
- Must stay modest to stay unblocked, which limits nightly coverage.
- Two more parsers to maintain against site redesigns (site-health tracking helps).
- PC must be on overnight (same constraint as phone link).
- Each additional site later is its own parser + pacing work.

## Decisions needed before building

1. **Trigger**: manual button / in-app nightly time / Windows Task Scheduler.
2. **Gallery surface**: browser HTML gallery (recommended), optionally also served to
   the phone.
3. **Caps + queries**: pages per site per night, and whether Tradera also runs plain
   "lås" (bigger, noisier) alongside "hänglås."
