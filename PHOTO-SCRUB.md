# Photo Scrub (v7.0.2) — find the no-name locks

A generic sweep of **twelve marketplaces** that builds a **photo wall of
every listing** — including the unnamed, mislabeled locks a normal search
can never find. USD price under each photo; click a photo to open the
listing. 

The roster, each searched in its own language:

- **Tradera** (SE) — hänglås / lås
- **Vinted** (SE) — hänglås (the broad "lås" search was dropped — see below)
- **Leboncoin** (FR) — cadenas / serrure — *bot-walled; skips itself when blocked*
- **Finn.no** (NO) — hengelås / lås
- **DBA.dk** (DK) — hængelås / lås
- **Tori.fi** (FI) — riippulukko / lukko
- **Huuto.net** (FI) — riippulukko / lukko (via Huuto's public JSON API)
- **Osta.ee** (EE) — tabalukk / lukk
- **Kleinanzeigen** (DE) — vorhaengeschloss
- **Marktplaats** (NL) — hangslot
- **Blocket** (SE) — hänglås / lås
- **Skelbiu** (LT) — spyna — *bot-walled like Leboncoin: it often answers with a challenge
  page instead of results, and then contributes nothing that night. The Chrome extension
  (which does reach it for name searches) is not used by the scrub.*

## Using it

In the **Search a lock** area you'll find the **Photo scrub:** row.

- **Scrub now** — opens the **site chooser** first: every site the
  scrubber knows, each with a checkbox, plus **Select all**. Pick as many or
  as few as you want — fewer sites = a faster sweep and a smaller gallery.
  Each site adds roughly **8–10 minutes**; the start message quotes the
  estimate for your selection, and every status line ends with a live
  **percent complete** ("· 62%"). Each site is fetched gently, one page
  every 6–12 seconds, sites one after another. You can keep using the app —
  and you can open the gallery mid-run to watch it fill in.
- **nightly at [02:30]** — tick it, set a 24-hour time, and the same site
  chooser pops up: the selection you save there is what the nightly uses
  (the 02:30 run itself never shows a dialog). Your last selection is
  remembered and pre-checked next time, for both buttons. While Lock Hunter
  is open, the sweep runs itself once a day at that time. (The PC must be on
  with the app open — there is no background service, on purpose.)
- **Open gallery** — opens the photo wall in your browser. New listings from
  the last 24 hours are grouped on top. The ✕ on a card hides it (per
  browser). Listings not seen for 21 days age out automatically.

## Locks only — nothing else is saved

**Only listings whose title contains a lock word are kept, period.** A
listing with no lock word in its title is never saved, never thumbnailed,
and old ones are cleaned out on the next sweep. The gallery has two
buttons:

- **Padlocks only (N)** — titles that say padlock in any roster language
  (hänglås, riippulukko, Vorhängeschloss, bultlås, munlås …).
- **All locks (N)** — the default: padlocks plus every other lock-worded
  listing (mässingslås, old locks, keys, job lots).

**Known non-locks are also deleted outright**, even when they contain a
lock word:
Rauman Lukko ice-hockey merch, card sets and player cards, zippers
(lynlås/vetoketju/blixtlås), jewelry with lock charms, "lås" clasps and
pearl-strand clasps (incl. Ole Lynggaard pieces and karat-gold items),
designer bags sold by their lock (Hermès, Louis Vuitton, Kensington laptop
locks), bike / e-bike / moped / motorcycle / scooter locks (U-locks, frame
locks, chain locks, disc locks, helmet locks), trailer and caravan hitch
locks, outboard-motor locks, car-part locks (takaluukun lukko, door
mechanisms, central locking, seat latches…), door and window installation
hardware (mortise cases, cylinders, handles, thumbturns, strike plates),
purse clasps, seat belts, child cabinet locks, USB/SATA "locking"
accessories, parking barriers, plumbing traps, stickers,
"lockable" furniture, lock oil. Items that merely COME WITH a lock
("Dagbok med hänglås", "Metallschrank mit Vorhängeschloss") are dropped
too — the listing is the diary or the cabinet, not the lock ("Stort parti
med hänglås", a padlock LOT, stays; "Nycklar + hänglås" lots stay too —
with a "+" the lock is really for sale). Real padlocks always win: an
"Aisalukko + riippulukko" trailer bundle with a genuine padlock, the
Burg-Wächter *Karat* padlock line and Hermès's brass Vorhängeschloss all
stay. German plural titles (Vorhängeschlösser) and split Finnish forms
("RIIPPU/MUNA LUKKO", munalukko) now count as padlocks and sort into the
padlock tier. Old rows matching any junk family are cleaned out on the
next sweep — thumbnails too.
Vinted's broad "lås" search was dropped entirely — measured on a real
gallery it was 75% handbags.

**Photos:** the thumbnail cache now holds 12,000 photos (the old
4,000 cap blanked half a big gallery). If a card ever loses its local
thumbnail, the gallery shows the listing's own photo straight from the
site, and the next sweep re-downloads the local copy — a card with a known
photo is never blank again.

When a sweep finishes, the status bar prints a **by-site health line** —
"Finn.no 88 (82 priced) · Tradera 120 (0 priced) · …" — so a site whose
parser stops finding listings or prices is visible immediately, never silent.

## Good to know

- **Storage stays small by itself**: once you've OPENED the gallery, the next
  sweep (manual or nightly) clears the old listings and thumbnails and starts
  fresh. If you haven't opened it yet, sweeps keep adding so nothing you
  haven't seen is thrown away. Opening the gallery *while* a sweep is running
  does NOT count as viewing that sweep's results.
- Expect noise: bike locks, luggage locks, chains. That's inherent — the gems
  are unlabeled, so your eyes do the filtering. Hide what you never want to
  see again.
- It's polite by design: ~20 pages per search, one page every 6–12 seconds,
  and an instant stop for the night if a site pushes back (403/429/503) — so
  it can't jeopardize your normal searches.
- A manual "Scrub now" counts as that day's run — the nightly won't fire
  again the same day. "That day" is the day the run STARTED (v7.0.2): a run
  that starts at 23:00 and finishes after midnight does not eat the next
  night's nightly. The nightly fires within ten minutes of its set time (on
  the spring-forward night, at the next time that exists on the clock).
- One site's hiccup doesn't end the night (v7.0.2): a page that won't parse
  is a page with no rows, a site that errors is noted in the done message and
  the remaining sites still run; the prune and the gallery rewrite always
  happen. Thumbnails are downloaded before a page's rows are written, so
  searching, hiding or hunting during a scrub no longer waits on the database.
- Thumbnails live in `.lockhunter\scrub_thumbs` (auto-pruned, capped);
  the gallery is `.lockhunter\scrub_gallery.html`.
- Settings note: the Claude API key, your LPU profile link, the walled-sites
  extension and the Phone link live behind the **Settings…** link (top-right of
  the Search tab toolbar).
