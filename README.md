# Lock Hunter

A Windows desktop app for lock collectors. It finds locks for sale across eBay,
the LPU Lock Bazaar and 46 national marketplaces worldwide — all searched at the
same time — built around the official
[LPU (Lockpickers United) belt catalog](https://lpubelts.com).

**Desktop v8.0.3 · phone companion page v1.9.0 · Chrome companion 1.0.1**

> ⚠️ **Please read the [Disclaimer](DISCLAIMER.md).** Lock Hunter is a personal,
> hobbyist tool, not affiliated with LPU, lpubelts.com, eBay, or any marketplace.
> You are responsible for using it in line with each site's terms of service.

**The full manual is [README.txt](README.txt)** — every control, dialog and
behaviour, written from the code. This page is the overview. The other guides:
[How to Install](HOW-TO-INSTALL.md) (download + run the `.exe`, step by step),
[Phone Live Search](PHONE-LIVE-SEARCH.md) (search from your phone — iPhone or
Android — on your Wi-Fi), [Photo Scrub](PHOTO-SCRUB.md) (the photo-wall sweep for no-name locks)
and the [Chrome extension](chrome-extension/README-INSTALL.md) (walled sites).

## What it does

Four tabs — **Search**, **Locks**, **Collection**, **Compare** — around the
900+ lock LPU belt catalog and your own lpubelts.com collection. (The former
**Owners** tab was retired in v6.2.8 — it read every collector's record from
LPU's database, which LPU has asked tools to stop doing.)

### Live search (Search tab)

Pick or type a lock (autocomplete from the catalog, accent-blind — or anything
that isn't in the catalog), press **Search live**, and Lock Hunter queries, all
at once:

- **The LPU Lock Bazaar** — always included, its rows sit first in the table.
- **eBay** — a direct search of its public pages (plus the official eBay Browse
  API when the developer's `EBAY_CLIENT_ID` / `EBAY_CLIENT_SECRET` environment
  variables are set — there is no in-app setting for that).
- **46 marketplaces in 30+ countries, each in its own language** — Catawiki,
  Leboncoin, Kleinanzeigen, Delcampe, Ricardo, Marktplaats, Tradera, Subito,
  Blocket, Willhaben, Etsy, 2dehands, Buyee, Yahoo Auctions Japan, Mercari Japan,
  Tori.fi, Huuto.net, Gumtree UK, Gumtree AU, Wallapop, Milanuncios, Finn.no,
  ShopGoodwill, GovDeals, LiveAuctioneers, Yad2, Avito, Taobao, Bland.is,
  DBA.dk, Osta.ee, SS.com, Kufar, Bazoš (CZ + SK), Jófogás,
  Njuškalo, KupujemProdajem, Maltapark, Sahibinden, Bazaraki, Allegro, Mercado
  Libre, Vinted, Trade Me and OLX (its country domain follows the lock's origin).
  No API keys — public search pages. Four of them (Leboncoin, Etsy, Allegro,
  Gumtree AU) wall off automated searches and answer only through the optional
  [Chrome extension](chrome-extension/README-INSTALL.md), and Mercari JP was
  added to that list in v8.0.3 — it answers HTTP 200 on every search and no
  reader can get a single row out of it, so a real browser is the fallback.
  DoneDeal and Skelbiu were dropped in v8.0.3 for the opposite reason: both
  refused the direct probe outright and returned nothing at all through the
  extension, so each cost a request per lock and a browser tab per lock for
  no result.
- **Facebook Marketplace** — optional, opt-in, single-lock searches only, public
  listings, no login, up to 6 country markets picked from the lock's likely
  origin, capped at 3 searches per hour.
- **AI web search** — optional and **paid by you**: Anthropic's Claude web-searches
  each lock with your own API key; a full search typically costs several US
  dollars of API credit. Off by default; the normal search is free.

Lock names are expanded (aliases, part numbers, spellings), matches are accepted
from the title **or** the description, dead/ended links are verified and dropped,
and everything runs concurrently so a sweep takes seconds rather than the sum of
every site. A **Sales** selector limits a run to auction/second-hand or website
sales; searches always cover both new and used.

### Results you can filter after the search

The table (☐ · Lock · Title · Price · Site · Location · Rarity) filters what's
already on screen — no re-search:

- **Lock results only** (on) — hides same-name non-locks, key blanks / cut keys
  sold *for* the lock, and parts-only listings (pins, wafers, springs).
- **Only eBay that ships to me** — set **My country** first.
- **Exclude pickup / meetup-only**, **Hide listings older than 6 months** (listings
  with no date are never hidden), **Show USD estimate** (`(~$…)` next to foreign
  prices, exchange rates cached 12 h).
- A **Filter** box (lock name), a **$ min–max** band compared in USD, and a **Site**
  dropdown — a site that used to deliver but has come back empty in five big
  hunts in a row (20+ locks, other sites finding things) is shown in **red** as
  "not responding".

And the table does a few things by itself:

- **✓ deal** (green) — every search files prices into a local history; once a lock
  has at least **4** recorded prices, a listing at or below **80 % of the median**
  (compared in USD) is flagged. Fresh installs flag nothing — it builds with use.
  *Clear price history* (Collection tab) resets it.
- **Priority locks are blue and pinned to the top**, whatever the sort.
- **Rarity stars** from the LPU owner counts (5★ = 0–5 owners … 1★ = 36+).
- **Titles are auto-translated** into your country's language (English if unset)
  through Google Translate's free endpoint after each scan; when that isn't
  reachable you get the original with a compact glossary of the lock words.
- Hover a row for the listing's photo; double-click opens it; the **☐** column
  ticks rows for **Open Listings (N)** (up to 15 at once).
- **Right-click**: Open listing · Copy link · Open Listings · Clear checkboxes ·
  Remove from results · **Never show again** (hidden from every future search,
  hunt, phone result and export; undo with *Clear all 'Never show again'* on the
  Locks tab).
- **Export Lock Search** (status bar) → an `.xlsx` with Lock name, Rarity, Title,
  Price, Price (USD), Site, Seller, a clickable listing link and the image link.

### Full belt catalog (Locks tab)

The complete catalog with photos, Black 1–5 sub-tiers and a sortable **Rarity**
column; views **All locks / Locks I own / My wishlist / My priorities**, a belt
filter and a Find box. **Click** a lock to preview it, **double-click** for its
LPU page, **right-click** (one lock or a Ctrl/Shift-picked group) for **Search
for "‹name›"**, **Hunt the N selected locks**, **★ Mark as priority** / remove,
and **Open LPU page**.

**Update profile** loads your Owned + Wishlist through **LPU's own profile
service** from your profile link (see *Connecting to LPU* below).

### Priority locks

Your chase list. Right-click locks → **Mark as priority** (marking a name marks
its catalog twins together); **Show: My priorities** lists them; **Hunt these
locks** sweeps exactly that list — owned or not — and priority finds come back
blue and pinned to the top of the results. Locks that aren't in the LPU catalog
at all join the list through the **"Not on LPU?"** box (**Add to priority**);
they show only under *My priorities*, carry no belt, count in no collection
number, and are deleted when you remove them from the list — and if the name
turns out to be a real catalog lock, that lock is prioritised instead. The phone
companion shows the same list ("Your PC's priority list") for one-tap searches.

### Hunt your wishlist — or any set of locks

Three buttons on the Locks tab run the free search (eBay + the marketplaces +
Bazaar; no AI, no Facebook), lock by lock, results appearing on the Search tab
as they arrive:

- **Search for Wishlist Locks** — every wishlist lock in one run (locks only).
- **Only new searches** — the same hunt, showing only listings not seen in your
  previous wishlist hunt (greyed out until a first run sets the baseline).
- **Hunt these locks** — your Ctrl/Shift-picked rows, or everything currently
  shown by the filters (already-owned locks skipped unless you're viewing *Locks
  I own* or *My priorities*). The button always states its real scope — *Hunt 3
  picked*, *Hunt all 41* — and more than 40 locks gets a "BIG hunt" warning.

While a hunt runs the button reads **Cancel hunt**: it stops after the current
lock and keeps everything found so far.

### Collection dashboard (Collection tab)

Local, no network: Owned / Wishlist / Catalog counts and % owned, belt-by-belt
progress bars in the LPU colours, **Rarest you own** and **Rarest you're
missing**, and **Hunt next** — your wishlist ranked by how often each lock has
actually turned up in your searches (*Times seen*, *Typical price* in USD, and a
verdict from *Grab it* to *Grail — pounce* / *Not seen yet*). Double-click a row
to jump to the Search tab with that lock selected.

### Compare tab

Paste any collector's lpubelts.com profile link and press **Compare** for a
**two-way** trade check. **Show:** switches what their half of the table lists —
**their locks on my wishlist** (the trade view) or **their locks I don't own**
(everything of theirs you're missing, whether or not you'd wishlisted it).
Either way the second group is unchanged: locks **you own that are on their
wishlist**. Locks you already own never appear. The two views are the same
answer filtered two ways, so switching between them is instant and never
re-reads their profile — and the choice is remembered. Export as CSV / Excel /
clipboard (Lock name, Belt, Who has it, On my wishlist) — you get the view
you're looking at; **LPU profile search** opens the LPU leaderboard so you can
find a collector's link. **Nothing to set up**: the other
member's id is pulled out of the pasted link and LPU's profile service is asked
for their collection — the same call, with Lock Hunter's own service token, that
loads your own profile (no database read; a repeat within 10 minutes is served
from memory). Your own side comes from your last profile import.

### Connecting to LPU (your own profile)

On first run a **"Connect Lock Hunter to LPU"** dialog asks for one thing, stored
only on your PC: your **lpubelts.com profile link** (open your profile, copy the
address bar — `https://lpubelts.com/#/profile/<your-id>?name=…` in any collection
view). Lock Hunter pulls your member id out of it and loads your Owned/Wishlist
through **LPU's own profile service** using **Lock Hunter's own service token** —
there is no key for you to fetch (v7.0.1; the personal API key that v6.2.7–v6.2.11
asked for is gone and is forgotten on first start). At LPU's request nothing reads
their database directly any more. Choose *Later* and you're asked again only once
per new version; connect any time from **Update profile** (Locks tab) or
**Settings… → LPU profile** (Connect/Change…).

### Optional add-ons

- **Phone link** ([guide](PHONE-LIVE-SEARCH.md)) — *Settings… → Phone link*: run
  live searches, your PC's priority list or whole-wishlist hunts from your phone
  on your home Wi-Fi, with the PC doing the work; your collection loads onto the
  phone from the PC and the phone's Compare goes through the PC — the phone never
  touches LPU's database. LAN only (ports 8761–8765) with a pairing code.
- **Photo Scrub** ([guide](PHOTO-SCRUB.md)) — a generic padlock sweep of up to 12
  marketplaces, in each site's language, that builds a photo wall of every
  lock-worded listing: the unnamed and mislabelled locks a normal search can't
  find. On demand or nightly at a time you set.
- **Walled sites — Chrome extension** ([guide](chrome-extension/README-INSTALL.md))
  — searches Leboncoin, Etsy, Allegro, Gumtree AU and Mercari JP inside
  your own Chrome and drops the listings into the results; loopback only.
- **AI web search** and **Facebook Marketplace** — see above; both off by default.

### Running in the background

The tray icon is there from launch. **The X hides the window to the tray** (the
phone link, a running hunt and the nightly scrub keep going); double-click the
icon to reopen, **right-click → Exit** to really close. **Only one copy runs at a
time**: starting Lock Hunter again brings the running window to the front — and
if the running copy is a different version, a message says so and how to switch.

### Startup housekeeping & privacy

Returning users get a quiet catalog refresh, a profile refresh (with a saved
link; it never wipes a saved collection on an empty answer), exchange rates, a
once-a-day update check against the GitHub Releases page, and a Bazaar watch that
tells you when **new** Bazaar listings match your wishlist. What leaves your PC,
and to whom: the catalog download (GitHub / lpubelts.com), lock photos
(lpubelts.com / Flickr), your member id + Lock Hunter's service token (LPU's
profile service), the other member's id + the same token (same service, Compare
only — no database read anywhere any more; that code was deleted in v7.0.1), the lock names you
search (eBay, the marketplaces, the Bazaar feed, and — only if ticked — Facebook
and Anthropic), listing titles (Google Translate), one rates request
(open.er-api.com), one update check per day (api.github.com). Nothing else. Your
settings, Claude key, imported collection, search history and image cache live locally
in `%USERPROFILE%\.lockhunter\` (see README.txt §13).

## Install (the easy way — no Python)

**New to this? See the step-by-step [How to Install](HOW-TO-INSTALL.md) guide.**

Grab `LockHunter.exe` from the [Releases](../../releases) page and run it. The
single file is the whole program; there's nothing to install. The first launch
may show a Windows SmartScreen "Windows protected your PC" warning — normal for
any small independent app that hasn't built up download reputation yet: click
**More info → Run anyway**. (Prefer not to trust a downloaded `.exe`? Run from
source or build it yourself — below.) The source zip on the Releases page does
**not** contain the `.exe`.

## Run from source

```bash
git clone https://github.com/ckaralis85-spec/LockHunter.git
cd LockHunter
python -m pip install -r requirements.txt
python lock_hunter.py
```

Python 3.9+ with Tk (on Debian/Ubuntu also `sudo apt install python3-tk`; Windows
and macOS Pythons include it). Dependencies (`requirements.txt`): `requests`
(required), `pillow` (photos + tray icon), `openpyxl` (Excel export), `pystray`
(the tray icon — without it the X simply closes the app), and `curl_cffi`
(strongly recommended — gives every scraping probe a real Chrome TLS fingerprint
so marketplaces serve results instead of bot-walling; the app still runs without
it).

## Checking the marketplaces (`CHECK-SITES.bat`)

A hunt's log can say a site returned nothing. It cannot say *why*, and the
three reasons need opposite responses: the site refused us (nothing to fix),
the site had no results (nothing to fix), or the site had results our parser
could no longer read (**our** bug, and the only one that stays broken until
someone acts). Mercari JP sat in the third bucket across two entire hunts —
HTTP 200 on every search, zero rows out of every one — and nothing in the log
told it apart from a quiet day.

Run **`CHECK-SITES.bat`** from the source folder (it needs `lock_hunter.py`, so
not an exe-only install). It asks every marketplace once, using the app's own
URLs, transports and parsers, and writes `site-check-report.txt`:

```
scope: direct adapters only; Chrome extension/browser bridge not tested
started: 2026-08-29T12:18:53Z
build: Lock Hunter 8.0.3 | source | git 98ecd6628a0c (clean)
runtime: Windows 11 (AMD64) | CPython 3.14.6
transport: curl_cffi browser-TLS first; requests fallback
network libraries: curl_cffi 0.16.1 (active) | requests 2.34.2 | ...
SITE                     VERDICT        HTTP    BYTES  PARSED  WHY
Mercari JP               STALE PARSER    200   184220       0  page HAS listings (38 item-shaped link(s)) but our parser read 0
Tradera                  BLOCKED         403     1024       0  HTTP 403
Catawiki                 EMPTY           200    91043       0  page says "no results" — no results for this query
Etsy                     OK              200   210881      48  48 parsed, 3 matched the query
```

The report header makes results from different computers comparable: it names
the app revision, tracked-file state, source/packaged runtime, OS family and
architecture, Python, and the HTTP/TLS library builds. It deliberately does
not collect IP or MAC addresses, Wi-Fi names, hostnames, usernames, filesystem
paths, locale, or the computer's local timezone; the timestamp is UTC.
The scope line also makes explicit that this checker does not exercise the
optional Chrome extension.

| Verdict | Meaning |
|---|---|
| `OK` | the adapter read listings and some matched |
| `NO MATCH` | it read listings, none matched. Normal for one narrow query |
| `EMPTY` | the site said "no results" in its own words. Healthy |
| `BLOCKED` | non-200 — the site refused us |
| `WALLED` | a captcha / consent / sign-in page instead of results |
| `JS SHELL` | 200, but nothing on the page to read. Needs the extension |
| `STALE PARSER` | 200, the page **has** listings, our parser read none |

Double-click it and it asks which lock to search with (Enter takes the default,
`padlock`); from a prompt you can pass one instead —
`CHECK-SITES.bat "Abloy PL 350"`. Add `--save-html pages` to keep the raw pages
beside the report.

Anything in the last bucket is printed again at the bottom with the URL and the
link shapes the parser should now be matching — enough to fix an adapter from
the report alone.

## Build the .exe yourself

On a Windows PC with Python installed, run **`DEVELOPER ONLY - Build EXE.bat`**
(add `onedir` for the folder build). It freezes a standalone `dist\LockHunter.exe`
with PyInstaller. `Install LockHunter.bat` is the older build-and-install route;
`DEVELOPER ONLY - Sign EXE.bat` and `package_release.bat` are for publishing.

## Data sources

The public LPU belt-explorer dataset (catalog, photos, owner counts), the public
LPU Lock Bazaar feed, LPU's profile service (with Lock Hunter's own service
token) for your own profile and for any profile you explicitly compare against,
and public listing pages on the marketplaces it searches.

## License

[MIT](LICENSE).

## Antivirus & browser download warnings

Chrome, SmartScreen, or an antivirus may flag the downloaded `LockHunter.exe`.
This is a **false positive** that affects most small open-source Windows apps
packed with PyInstaller: the machine-learning heuristics recognize the
PyInstaller packaging pattern (a Python app bundled into one self-extracting exe)
rather than anything in the code, and treat it with suspicion until the file
builds download reputation.

What you can do:

- **Verify, then keep.** Each release lists the exe's SHA-256 on the GitHub
  Releases page — compare it after downloading, then choose *Keep / Download
  anyway* in your browser.
- **Build it yourself.** Run `DEVELOPER ONLY - Build EXE.bat` (or `Install
  LockHunter.bat`) from the source zip — the exe is compiled on your own PC from
  the code in this repo, so nothing is downloaded that a browser could flag.
- Reputation with Google/Microsoft builds automatically as the same app is
  downloaded over time; the exe carries proper Windows version metadata.

If your scanner still flags it, it can be reported as a false positive to
[Google Safe Browsing](https://safebrowsing.google.com/safebrowsing/report_error/)
and [Microsoft](https://www.microsoft.com/en-us/wdsi/filesubmission).

---

*Still reading? Good. 🍌 The first five people who read this README and tag
me in Discord with "@Ferf Lockhunter is bananas! B-A-N-A-N-A-S!" get a free
mystery lock.*
