# Lock Hunter on a Phone — the Honest Deep Dive

*Written 2026-08-03 against Lock Hunter 5.1.2. Every number below is measured
from your actual code and your actual hunt log, and every claim about the
mobile ecosystem was verified against current (2026) sources — listed at the
bottom. Nothing has been built; this is the decision document.*

---

## 1. What Lock Hunter actually is, in porting terms

Before choosing a path you need to know what would be moving. Measured from
the 5.1.2 source:

| What | Measured |
|---|---|
| Total code | 15,442 lines, one Python file |
| The engine (scrapers, parsers, matching, money, sqlite, hunts) | ~7,611 lines — **pure Python, no UI in it** |
| The user interface (windows, tables, tabs, dialogs) | ~7,831 lines — **all Tkinter** |
| Marketplace adapters | ~49 site sections (eBay ×9 domains, Kleinanzeigen, Marktplaats, Tradera, Yahoo JP, OLX, Allegro, Avito, DBA.dk … plus the LPU Bazaar feed and Facebook Marketplace) |
| Storage | sqlite3 (built into Python — also built into Android and iOS) |
| Concurrency | threads only (29 spawn sites) — no multiprocessing |
| Libraries | requests, openpyxl, Pillow; curl_cffi optional for eBay TLS |
| Windows-only bits | `os.startfile` (open in Excel) ×4, taskbar-icon ctypes call, the installer/build .bat files |

Two facts from your own running system that shape everything:

**Your hunts are heavy.** The log you sent covers 3.5 days: **9,834 eBay
pages totalling 23.3 GB, including 12.8 GB in a single day** (Aug 1). A
50-lock priority hunt is 8–16 minutes of continuous scraping; your 255-lock
wishlist hunts run for hours. On a phone that is a battery-and-data problem
no framework can wave away.

**The bot wall is softer than it looks — from your house.** Your installed
exe doesn't actually have curl_cffi (the install bat never installs it —
requirements.txt recommends it, the bat's pip line skips it). Your log
proves plain Python with browser headers got **9,828 of 9,834 eBay pages
(99.94%)** from your residential IP. On phone Wi-Fi at home you'd keep that
IP. On cellular you'd share carrier-grade NAT addresses with thousands of
strangers — how eBay treats those is genuinely unknowable without testing.

---

## 2. The four hard walls

These are the things that are true no matter which option you pick.

**Wall 1 — Tkinter does not exist on phones.** CPython officially supports
Android and iOS since 3.13 (PEP 738 / PEP 730, "Tier 3"), and the PEP
explicitly lists `tkinter` as unsupported on Android. All ~7,831 UI lines
are a rewrite in any mobile scenario — and not a mechanical one: your
9-column result tables, right-click menus, and hover panels have no place
on a 6-inch portrait screen. Phone UI means cards, taps, and drawers,
redesigned, not translated.

**Wall 2 — background execution.** iOS does not allow continuous background
work for arbitrary code: the system suspends the app and grants short,
system-scheduled refresh windows. A multi-hour wishlist hunt on an iPhone
means keeping the app open with the screen on. Android is the opposite: a
"foreground service" (the persistent notification pattern, like a music
player) may legitimately run a long hunt — at the battery cost the 23 GB
number implies.

**Wall 3 — the scraping stack.** curl_cffi (the real-Chrome TLS trick)
ships Windows/macOS/Linux wheels, has **Android ARM64 support in beta**
(v0.15.0, April 2026), and **no iOS support at all**. Your log softens this
wall for Android-at-home (99.94% success without curl_cffi), but cellular
IPs are untested territory, and the ~46 non-eBay marketplaces each have
their own tolerance.

**Wall 4 — getting it onto the phone.** Android: build an APK, copy it
over, done — free, no store, no review. iOS: a free Apple ID can put your
own app on your own iPhone **only via Xcode on a Mac, re-signed every 7
days**; doing it properly means the **$99/year Apple Developer Program**
(TestFlight builds expire after 90 days, Ad Hoc caps at 100 devices/year).
There is no practical US sideloading path. An app that scrapes marketplaces
would also face App Store review if you ever tried to publish — for
personal use you'd stay on TestFlight/Ad Hoc forever.

---

## 3. The four realistic options

### Option A — The phone watches, the PC hunts  *(smallest change, fastest win)*

Lock Hunter stays exactly what it is. We add a notifier: when a hunt finds
new listings for priority locks (or a Bazaar-watch hit), the app pushes an
alert to your phone through a push service (ntfy.sh is free and takes one
HTTP call — no phone app to write; Pushover is the polished $5-once
alternative). Optionally, each hunt also writes a phone-readable results
page (a simple HTML digest with photos and links) you can open from the
alert.

- **Work:** small — a notification hook and a digest writer inside the
  existing app. No UI rewrite, no new platform.
- **What survives:** everything. The PC keeps its 99.94% scrape success,
  unlimited hunts, Excel exports, the whole Lock Lister pipeline.
- **What you gain:** the thing phones are actually good at — being tapped
  on the shoulder, anywhere, the minute a Grail lock surfaces, with a link
  that opens the listing in your phone browser to buy it on the spot.
- **What suffers:** nothing runs when the PC is off. You can't *start* a
  hunt from the beach (though "hunt every morning at 6" scheduling inside
  Lock Hunter would cover most of that).
- **Cost:** $0.

### Option B — A server hunts 24/7, the phone is the window  *(the real "Lock Hunter anywhere")*

Split the file at the seam it already has: the ~7,611-line engine becomes a
headless service on a small Linux VPS ($5–12/month); hunts run on schedule
around the clock; results land in the same sqlite; your phone (and your PC
browser, and any device) gets a mobile-shaped web app — searchable results,
priority board, photos, push alerts. Install it to the home screen as a PWA
and it looks and feels like an app with zero app-store involvement on
either platform.

- **Work:** the largest *refactor* (engine/UI split, a small web UI,
  scheduling, auth so only you can reach it) — but zero *rewrite* of the
  hard-won scraping and matching logic, which is portable pure Python and
  runs better on Linux than anywhere (curl_cffi fully supported there).
- **What survives:** everything except the Tk desktop windows — and the
  desktop app can stay alive alongside, pointed at the same server data.
- **What you gain:** hunts you never think about (your 12.8 GB day happens
  in a datacenter, not on your battery or cap), alerts everywhere, one
  shared brain across all devices, a stable residential-class... no —
  *datacenter* IP, which some marketplaces treat **worse** than home IPs.
  That's this option's honest risk: eBay et al. are typically harsher on
  VPS address ranges. Mitigation exists (running the fetcher at home on any
  always-on box — even a Raspberry-Pi-class machine — while the UI lives
  anywhere), but it must be field-tested, same as everything bot-wall.
- **What suffers:** offline use (none), and it's the option with real
  ongoing cost and real plumbing (backups, updates, auth).
- **Cost:** $5–12/month + the build effort.

### Option C — A true on-phone app in Python  *(Android: plausible. iOS: fights you everywhere)*

Package the engine into a phone app with a Python-mobile toolkit. The
current field, verified July 2026:

- **Flet** (Python UI on Flutter): `flet build apk` / `flet build ipa`,
  Python 3.12–3.14 bundled; the most modern-looking UI for the least code;
  iOS builds require a Mac.
- **Kivy + python-for-android**: oldest and most battle-tested Android
  packager (latest release May 2026); native-code deps need "recipes."
- **BeeWare (Toga/Briefcase)**: the most "native-widget" path, actively
  maturing — NumPy formally accepted Android/iOS as supported platforms
  this year on the back of BeeWare's work — but still Tier-3-grade polish.

What ports cleanly: the entire engine. Parsers, aliases, money, matching,
sqlite (built into both OSes), openpyxl exports, requests, Pillow, threads
— all pure-Python or mobile-wheeled. What doesn't: every Tk line (rewrite
~7,800 lines of UI, redesigned for a phone), `os.startfile` (becomes a
share-sheet), the .bat installer story (becomes APK sideload / TestFlight).

**Android reality:** workable. Foreground-service hunts are legitimate;
curl_cffi has a beta ARM64 wheel if the plain-requests path ever stops
being enough; sideloading is trivial; on home Wi-Fi you keep the IP your
log proves works. Expect the 50-lock hunt to cost real battery and, on
cellular, real data (your measured hunts: 0.4–3.5 GB each).

**iOS reality:** every wall at once — no curl_cffi at all, no long
background hunts ever, Mac + $99/year (or weekly re-signing) just to carry
it, TestFlight builds expiring every 90 days. An iPhone Lock Hunter would
be a *foreground* search tool, not a hunting machine.

- **Work:** the biggest genuine build short of D — full UI redesign +
  packaging + on-device testing of every marketplace's bot tolerance.
- **Cost:** $0 Android; Mac + $99/yr iOS.

### Option D — Full native rewrite (Kotlin/Swift/Flutter/React Native)

Rewriting all 15,442 lines — including the 49 scrapers, the alias/matching
brain, and the money parser that already survived four days of audits — in
another language. That's what a company does to sell an app. For one
hunter's own tool it buys you nothing Option C doesn't, at several times
the cost, with two codebases to keep in sync forever (every eBay layout
change would need fixing twice). Included for completeness; not a real
candidate.

---

## 4. Feature-by-feature: what changes or suffers

| Feature (today, on PC) | A — PC + alerts | B — server + web app | C — Android app | C — iOS app |
|---|---|---|---|---|
| Manual lock search | unchanged | same results, new UI | works, new UI | works, foreground only |
| Priority/wishlist hunts (50–265 locks) | unchanged | **better** — 24/7, scheduled | foreground or battery-hungry service | screen-on only; effectively lost |
| The 9-column results table | unchanged | redesigned as cards/filters | redesigned, smaller | redesigned, smaller |
| Right-click / hover / dense-info UI | unchanged | gone → taps and detail pages | gone → taps | gone → taps |
| New-listing alerts | **gained** (push) | **gained** (push) | gained (local notifications) | partial (no reliable background checks) |
| Collection / belts / owner counts | unchanged | works (same data) | works | works |
| Excel export → Lock Lister → Bazaar sheet | unchanged | export downloads to phone; you'd still finish selling work on the PC | xlsx opens read-mostly in phone Excel/Sheets; clunky | same, clunkier |
| Photos in results | unchanged | works | works | works |
| Foreign-title glossary/translation | unchanged | works | works | works |
| Bazaar watch | unchanged | **better** (always on) | app-open only | app-open only |
| eBay/marketplace scrape success | your measured 99.94% | **at risk** — datacenter IPs; needs testing | likely fine on home Wi-Fi; cellular untested | worst tools for it (no curl_cffi) |
| AI search (API key) | unchanged | works | works | works |
| Where the 23 GB lands | your PC + home internet | the server's problem | your battery / data cap | your battery / data cap |
| Install / updates | the bats, as now | you update one server | sideload APKs yourself | Mac + $99/yr or 7-day re-signs |

---

## 5. Recommendation

Phones are for *knowing*, PCs and servers are for *hunting*. The measured
numbers say a phone should never be the machine doing 12.8 GB days.

1. **Do Option A soon regardless** — it's a feature, not a port: push
   alerts (+ optionally a phone-readable digest) bolted onto the app you
   already trust. Near-zero risk, immediate daily value.
2. **If you want hunting while the PC is off, Option B is the real answer**
   — the engine was accidentally built for it (headless pure Python), and
   every future feature (undercut alerts, price history, the seller-side
   tooling) gets better with an always-on brain. Decide after A whether you
   still feel the gap; test the datacenter-IP question with a $5 VPS for
   one month before committing.
3. **Option C only if you specifically want on-device, offline-capable
   hunting** — then Android first (Flet or Kivy), never iOS-first. Budget
   for the full UI redesign and for field-testing every marketplace from
   mobile networks.
4. **Option D — no.**

*(One unrelated find from this dig, flagged for later, changing nothing
today: "Install LockHunter.bat" pip-installs requests/pillow/openpyxl but
not curl_cffi, so your exe runs on the fallback path. Your log shows that's
been fine from your IP — but it means the "Strongly recommended" line in
requirements.txt isn't actually happening on installs.)*

---

## 6. Option B at 200 users — what it costs monthly

*(Added 2026-08-03 after Ferf asked. All prices verified August 2026;
workload numbers are his measured per-user load.)*

### The trap first: naive scaling is dead on arrival

One Ferf-class user, measured: **2,810 pages / 6.66 GB per day**. If each of
200 users got their own scraping the way the PC app does it, that's 40 TB a
month — and 200 users can't share one home IP, so it all goes through paid
residential proxies. At 2026 proxy prices ($1/GB entry, $0.50–0.80/GB deep
bulk, $2.50–8/GB mainstream) that is **$26,000–160,000 a month**. Nobody
builds it that way. The number matters because it dictates the architecture.

### The architecture that makes 200 users cheap

Two-hundred lock collectors hunt the **same catalog**. The server searches
per *lock*, once per refresh cycle, and every user reads from the shared
result pool — 200 users cost barely more scraping than one. Three levers:

1. **eBay moves to eBay's own API.** Your page volume is ~95% eBay. eBay's
   Browse API default is 5,000 calls/day, but passing their Compatible App
   Check (a form; 3–5 business days) typically raises it to **~1.5 million
   calls/day — free**. A 5,000-lock shared catalog refreshed 6×/day across
   4 marketplaces is ~120k calls/day: 8% of that allowance, JSON instead of
   2.4 MB pages, legal instead of scraped, and no bot wall ever again on
   the site that matters most.
2. **Tiered refresh for the ~46 scraped marketplaces.** Priority locks
   hourly, common belts daily, the long tail weekly; datacenter IPs where
   tolerated, paid residential proxies only for the hostile few (Vinted,
   Avito, Taobao are already marked hostile in the code). Realistic proxy
   spend: $50–500/month depending on how hot you run it.
3. **Ingress is free.** Hetzner-class hosts meter *outgoing* traffic only —
   scraping is *incoming*. The 200 users' web/app traffic (results JSON,
   thumbnails) is small and fits included allowances.

### The monthly bill (200 users)

| Line item | Lean | Comfortable |
|---|---|---|
| Server (Hetzner AX42 dedicated 8c/64GB €49, or CCX33 cloud €48.49; comfortable adds a second node) | ~$55 | ~$120 |
| Postgres/backups/object storage for photos | ~$10 | ~$30 |
| Residential proxies (hostile sites only vs broad coverage, $1–4/GB) | $50–150 | $200–500 |
| eBay API (post-approval) | $0 | $0 |
| Push notifications (self-hosted ntfy / FCM+APNs) | $0 | $0 |
| Domain, TLS, monitoring | ~$5 | ~$15 |
| **Total** | **≈ $120–220/mo** | **≈ $370–670/mo** |

**Per user: roughly $0.60–3.50/month.** A $3–5/month subscription covers it
with margin — which connects straight back to the Seller-Playbook thinking:
at 200 users this is a product, not a tool.

### The costs that aren't on the invoice

- **The eBay API application** — a form and a wait, but until approved
  you're at 5,000 calls/day (enough for ~1 refresh/day of a 1,200-lock
  catalog; fine for a beta).
- **ToS exposure** — 200 users makes the scraped-45 a service, not personal
  use. eBay-via-API is clean; the rest is the same gray zone every price
  tracker lives in, now with your name on the server.
- **EU users, EU data** — accounts + stored wishlists for Europeans (and
  lock collectors are heavily European) brings GDPR-class housekeeping.
- **AI search** — per-user API keys (pass-through) or you eat token costs;
  pass-through is the sane default.
- **Your time** — accounts, abuse handling, parser breakage (an eBay layout
  change now breaks 200 people at once), backups, updates. The invoice
  above buys machines, not maintenance.

### Sanity anchors

- One AX42-class box comfortably parses the whole shared catalog: your PC
  already parses 120-listing pages in milliseconds; 200 users reading
  cached results is web-app traffic a Raspberry Pi could serve.
- The shared-catalog design also makes you a *politer* scraper than 200
  individuals ever would be — one fetch per lock per cycle instead of 200.

---

## Sources

- [PEP 738 — Adding Android as a supported platform](https://peps.python.org/pep-0738/) (Tier 3 since Python 3.13; tkinter/multiprocessing unsupported)
- [PEP 730 — Adding iOS as a supported platform](https://peps.python.org/pep-0730/)
- [PyPI now supports iOS and Android wheels](https://socket.dev/blog/pypi-now-supports-ios-and-android-wheels-for-mobile-python-development)
- [curl-cffi on PyPI — v0.15.0, Android ARM64 beta, no iOS](https://pypi.org/project/curl-cffi/)
- [Flet — publishing/building mobile apps](https://flet.dev/docs/publish/) and [flet build CLI](https://flet.dev/docs/cli/flet-build/)
- [python-for-android — releases (v2026.05.09)](https://github.com/kivy/python-for-android/releases)
- [BeeWare July 2026 status update](https://beeware.org/news/buzz/2026/july-2026-status-update/)
- [iOS distribution guide 2026 — TestFlight/Ad Hoc/$99 numbers](https://foresightmobile.com/blog/ios-app-distribution-guide-2026)
- [iOS background execution limits (2026)](https://www.appsonair.com/blogs/background-execution-limits-in-ios-what-every-developer-must-know)
- Your own artifacts: `lock_hunter.py` v5.1.2 (line/dependency census) and `lockhunter.log` Jul 31–Aug 3 (page counts, GB totals, block rate).

**Section 6 (200-user costing):**

- [Residential proxy pricing 2026 — per-GB comparison](https://proxidize.com/blog/residential-proxy-pricing/) ($1/GB entry, $0.50–0.80 bulk, $2.50–8 mainstream)
- [Hetzner server comparison — cloud + AX dedicated prices](https://www.achromatic.dev/blog/hetzner-server-comparison) (AX42 €49/mo, CCX33 €48.49/mo)
- [Hetzner 2026 price changes overview](https://northflank.com/blog/hetzner-cloud-server-price-increases)
- [eBay API rate limits and the Compatible App Check](https://www.uvdesk.com/en/blog/increase_ebay_api_usage_limit/) (5K/day default → ~1.5M/day after approval)
