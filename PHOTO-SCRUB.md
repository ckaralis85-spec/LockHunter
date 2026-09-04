# Photo Scrub (v8.0.4) — find the no-name locks

A generic sweep of **twelve marketplaces plus twelve Facebook Marketplace
cities** that builds a **photo wall of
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

### Facebook Marketplace (v8.0.4) — twelve cities

Marketplace search is **per-city** — the city is in the URL, not the search box —
so it joins as twelve rows rather than one, each searching that city's own
**padlock** word:

| City | Query | City | Query |
|---|---|---|---|
| New York | padlock | Stockholm | hänglås |
| London | padlock | Copenhagen | hængelås |
| Berlin | vorhängeschloss | Helsinki | riippulukko |
| Zurich | vorhängeschloss | Milan | lucchetto |
| Paris | cadenas | Warsaw | kłódka |
| Amsterdam | hangslot | Sofia | катинар |

Each city searches its **padlock** word, and — where this roster has already
proved the generic word safe — the plain lock word too:

| City | Words | City | Words |
|---|---|---|---|
| New York, London | padlock, lock | Milan | lucchetto, serratura |
| Berlin, Zurich | vorhängeschloss | Warsaw | kłódka |
| Paris | cadenas, serrure | Stockholm | hänglås, lås |
| Amsterdam | hangslot | Copenhagen | hængelås, lås |
| Sofia | катинар, ключалка | Helsinki | riippulukko, lukko |

Berlin, Zurich, Amsterdam and Warsaw keep **one** word on purpose: German
*Schloss*, Dutch *slot* and Polish *zamek* all also mean castle or door, the
same trap the twelve-site roster fell into years ago. Inventing a second word
for them would be guesswork.

Three things are worth knowing about it:

- **Paging is a guess the engine is allowed to make — once.** Marketplace has
  no page URL, so the `&page=` / `&cursor=` candidates are unproven, unlike
  every other parameter in this file. The walk tests them: fetch page 2,
  compare with page 1, and if the site ignored the parameter, stop and log
  *"no page parameter works — one page per search from here"*. After that the
  whole group stops probing for the night, so a wrong guess costs **two
  requests, not forty**. If a candidate does work, each word walks up to
  **5 pages** (not the roster's 20).
- **Never the generic word where it means castle.** See the table above.
- **One host, three strikes.** All twelve cities share a pace clock. A single
  refusal no longer ends the group — it takes **three**, because one 403 is as
  likely to be one city having a moment as a real wall. (Before this, one
  refusal cost four cities in a live run.)

It is fetched with a browser TLS fingerprint (curl_cffi) and **deliberately
has no fallback**: plain requests get a login page that answers `200 OK` with
no listings in it, which is indistinguishable from a city that had nothing.
Without curl_cffi the cities are skipped and the log says so.

### v8.0.4c — four changes aimed at yield, not at asking harder

**Categories rescue the unnamed locks.** A listing whose *title* has no lock
word in it is exactly what this feature exists to find — "old brass thing from
grandpa's shed" — and until now it was thrown away at collection. The seller
still had to pick a category when they posted it, so that is read too: a
listing whose **category** says lock is kept, tiered as *lock*. The category
field is found generically (any key containing "categor"), so Facebook
renaming it does not silently switch this off. A category never overturns a
junk or jewellery verdict, never rescues an accompaniment ("diary *with*
padlock"), and never promotes to *padlock* — that tier means the title said so.

**Sort orders and price bands, but only the ones that are real.** Marketplace
returns the top ~24 for whatever order it is using, so changing the order
returns a different 24 from the same search. A **price band** is better still:
`0–25` and `25–100` cannot overlap, where two sorts can. The parameters are
**measured, never assumed** — a capability probe fetches a control page and one
page per candidate, keeps only the parameters whose results are mostly
*different* from the control, and records the verdict for 30 days. Bands are
preferred over sorts and at most three are used. A variant walk takes **one
page**: variants and paging are two routes to the same depth and doing both
multiplies.

**Facebook runs through the day, not at 3am.** The markets are split into four
slices at randomised times between 08:00 and 23:00, redrawn daily. Twenty
requests in one 20-minute block is a pattern that jitter inside the block
cannot hide; a few searches after breakfast and a few after lunch is what a
person looks like. The nightly pass no longer touches Facebook — **except**
that the last slice of the day sweeps up any slice that never ran, so a PC
asleep all day still gets its sweep instead of silently getting nothing. Set
`fb_spread` to `false` in the config to put Facebook back in the nightly block.

**A coherent request chain.** Each request now carries a `Referer` — the
Marketplace page actually fetched before it — so the trail reads like someone
clicking from page to page rather than twenty searches arriving from nowhere.
`Accept-Language` matches the market: Warsaw is asked in Polish, not en-US.

**How much traffic it is.** One session per sweep, and the sweep is now four
smaller ones spread across the day. Twenty search words; the plain walk pages
to 5, each verified variant takes one page. Worst case — paging works *and*
three parameters work — is **168 page loads across the whole day**, roughly 42
per slice, under a hard ceiling of **200**. The capability probe costs 7 more,
once a month. Gaps are randomised between **30 and 75 seconds**, the city order
is randomised, and the slice times are redrawn daily.

Be straight about the trade: this is more than the app's own Facebook *search
button* permits (18 requests an hour), and it went up because the first live
run returned only 88 listings. What holds the shape is per-request **spacing**
— half a minute to over a minute between page loads, where a person scrolling
Marketplace loads a screen every few seconds — plus the three-strike rule and
the ceiling. There is no published threshold to target: Meta's documented rate
limits are Graph API token limits, and this is an ordinary logged-out page
fetch.

Most Marketplace listings are local pickup. The distant cities are there for
the photos — knowing a lock exists has value even when you cannot buy it.
Automated collection is against Facebook's terms; the sweep is logged-out so
there is no account at risk, but it is your call — untick the Facebook cities
in the scrub chooser and nothing there is ever requested.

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
  If the PC sleeps at night, see **Waking the PC for the nightly sweep**
  below; a sleeping machine misses the window and the night is skipped.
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

## Waking the PC for the nightly sweep

The nightly sweep only fires inside a ten-minute window after its scheduled
time, and Lock Hunter has no background service. A PC asleep at 02:30 that
wakes at 08:00 has missed that window and the night is skipped, silently.

`WAKE-FOR-SCRUB.bat` in this folder fixes that. Double-click it and choose
**1**. It asks for your scrub time and registers a Windows scheduled task
that wakes the PC **five minutes early**, starts Lock Hunter if it is not
already running, and then **holds the PC awake** for as long as you say.

That last part is the half that is easy to get wrong. A wake task which
finishes in two seconds hands the machine straight back to the sleep timer —
you would wake at 02:25 and be asleep again well before 02:30. So the
launcher it writes is PowerShell, not a batch file: holding the machine
awake needs `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`,
which a `.bat` cannot call. The request is released in a `finally`, and
Windows clears it anyway if the process is killed. The **screen** is
deliberately not held on — it can still blank, which is what you want at
02:30.

**The default hold is 240 minutes, and going lower is usually a mistake.**
Facebook is paced at 30–75 s per request on purpose; a full global run is
20 walks of up to 8 requests — roughly 160 requests, about 2.5 hours —
before the other sites get a turn. If the hold expires mid-sweep the PC
sleeps and the rest of the night is lost, silently. Erring long only costs
an idle PC.

Menu option **2** removes the task and its launcher; option **3** shows the
task's state, next and last run.

### Verify it on your machine

```
schtasks /run /tn "Lock Hunter - wake for photo scrub"
```

Lock Hunter should open, and a hidden `powershell.exe` should appear in Task
Manager for the length of the hold. **That proves the task and the launcher.
It does not prove the wake** — the only way to test that is to let the PC
sleep. Then run the script again and pick **3**: if either power-plan line
reads `DISABLED` or `Important wake timers only`, the wake will never fire.
Fix it under Power Options → Change advanced power settings → Sleep → Allow
wake timers.

### Limits worth knowing

- It wakes from **sleep and hibernate**. Nothing can wake a PC that is shut
  down.
- You must still be logged in — normally true if the PC is sleeping.
- An apostrophe in the folder path is refused up front: the PowerShell it
  generates quotes that path with apostrophes.
- The hold is a **fixed timer**, not a signal from the app. A sweep that runs
  longer than the hold still gets cut off. Watching the sweep's own activity
  and releasing shortly after it goes quiet would be strictly better, and is
  not built yet.

`tests/wake_bat_test.py` covers this script: it lints it, rebuilds the four
PowerShell documents it generates and checks them, runs it through a small
cmd.exe interpreter across every menu path and input, and then breaks it
fifteen ways to prove those checks can actually fail. What it cannot test
without a Windows box is Task Scheduler, `powercfg` and `Add-Type` really
working — hence the verify steps above.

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
