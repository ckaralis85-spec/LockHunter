# Lock Hunter — Phone Live Search (desktop v7.0.3 + phone v1.9.0)

Search eBay + top marketplaces from your phone — iPhone or Android — on your home
Wi-Fi, through your PC.
The phone page is already inside the v7.0.2 zip (and inside the built `.exe`), so there's
nothing to copy or wire up by hand.

## Roll it out — 2 steps

**1) Update Lock Hunter on your PC.**
Run the current `LockHunter.exe` (from the Releases page — see HOW-TO-INSTALL.md), or from
the source zip run `python lock_hunter.py` / build the `.exe` with the developer bat. The
phone page (`lockhunter_phone.html`) is included in the zip and is bundled into the `.exe`
automatically — you don't place any file anywhere.

**2) Turn on Phone link.**
Open Lock Hunter → **Settings…** (top-right of the **Search** tab toolbar) → section
**Phone link** → tick **"Phone link on this Wi-Fi"**, then click **"Set up…"** next to it.
- The first time, Windows may ask to **Allow access** — tick **Private networks** and Allow.
- The setup window ("Phone link — live search from your phone") shows the **address** to
  open on your phone (numeric and `lockhunter.local` forms, each with a Copy button —
  Android needs the numeric one), the
  **pairing code**, and a **Test connection** button.

That's the whole PC side. (Your existing GitHub Pages app is a *separate* thing — see the
note at the bottom. You do **not** need to touch it to use phone search.)

## On your phone — one time

Works the same on iPhone and Android; only the home-screen gesture differs.

1. On the **same Wi-Fi** as the PC, open your phone's browser and go to the **address**
   the setup window shows (e.g. `http://192.168.1.20:8761`).
   - The **numeric** address always works, on both.
   - The `lockhunter.local` name works on **iPhone** (iOS resolves `.local` itself).
     On **Android** it will not — Android has no built-in `.local` lookup, so use the
     numeric address there. Nothing is broken; it is a shortcut Android lacks.
2. Add it to your home screen so it opens like an app:
   - **iPhone (Safari):** Share → Add to Home Screen
   - **Android (Chrome):** ⋮ menu → Add to Home screen (may read "Install app")
3. Paste your **lpubelts.com profile link** on the first-run card (or later on the
   **Collection** tab) — your PC reads your owned locks and wishlist from LPU for you.
   If the PC already has a profile connected, a paired phone picks that link up by itself.
   Then tap the new **Search** tab and, if asked, paste the **pairing code** once and tap
   **Connect** — that part is only for live search. It's remembered after that.
4. Type a lock, or open any lock and tap **Search live**. Your PC runs the search and the
   results come back grouped by site, with links.

## Good to know

- **The PC must be on and running Lock Hunter** — that's the design, and it goes further
  than the Search tab. This page is *served by your PC*, so with the PC off the home-screen
  icon has nothing to load from: you get the browser's "can't connect" page, not the app.
  A tab you already have open keeps working offline for browsing the catalog and your
  last-synced Collection (they live in the phone's own storage). Live search, Compare and
  syncing your collection all need the PC — the collection because a *browser* is not
  allowed to read LPU's profile service directly (see the note under v1.8.5 below), so
  your PC does that read on the phone's behalf. If you want a copy that always opens,
  host the page on GitHub Pages (below).
- **Private to your Wi-Fi.** The server listens only on your home network and the pairing
  code keeps other devices out. Nothing goes through any third party.
- **This is its own home-screen icon** (served from your PC) with its own saved profile —
  the trade-off you chose for keeping it all local. Since page v1.8.3 the address keeps its
  `#t=…` pairing code, so an icon you add from a paired page is paired from the start. If
  that code later stops working — you reset the PC's settings, or pointed the phone at a
  different PC — type the current one once; the page remembers the old one was refused and
  will not put it back over your new one at the next launch.
- **Scope:** the same **free** search the desktop runs (eBay + the same 48-marketplace sweep +
  the Lock Bazaar) — no AI, no Facebook. Roughly a minute per lock.
- **Turn it off** any time by unticking the box; the server stops.

## If Search says it can't reach your PC

1. Same Wi-Fi on both? (Not a "guest" network — some routers isolate guest devices.)
2. In the setup window, click **Test connection** — green ✓ means the PC side is fine and
   it's a phone/router issue; a ✗ usually means the Windows Firewall prompt was missed
   (allow Lock Hunter on **Private** networks).
3. Try the **numeric** address instead of the `.local` name. On Android this is not a
   fallback but the normal path — the `.local` name never resolves there.

## Optional: your GitHub Pages app

Your existing hosted app (the `https://…github.io/…` icon) is separate. You can upload the
new `index.html` (v1.8.5) there to keep both copies on the same version. The hosted copy
can **browse the catalog** and show your last-synced collection. It will also try to read
your profile from LPU directly, but browsers are only allowed to do that if LPU sends a
cross-origin header, and today it does not — so on the hosted copy that sync fails with a
message saying exactly that. Live search, Compare, "Never show again" and the collection
sync all work on the copy your PC serves, which is the one to use day to day.

*Built and verified 2026-08-12: desktop server core, mDNS wire-format, and the full
phone↔PC pairing/search flow tested against the real code. The on-device items — the
firewall click, the `.local` name, and the home-screen save — are what the setup window's
Test button is there to confirm.*

## Your PC's priority list, on the phone (v6.2.2)

When the phone is connected, the Search tab shows **"Your PC's priority
list"** — every lock you've starred on the desktop (plus hand-added custom
locks), with its belt. **Tap a lock to search it instantly**; the ↻ re-reads
the list from the PC, so starring or unstarring on the desktop shows up on
the phone right away. Searches from the phone always run DEEP — more pages
per site — with no checkbox to remember.

## Batch hunts from the phone (v6.2.3)

- **Hunt all ▶** on the priority card sweeps your whole PC priority list;
  the **PC wishlist: N locks** line below it does the same for the wishlist.
- The PC does the work lock by lock (always deep) — results appear on the
  phone AS they come in, grouped per lock, and the phone can sleep
  mid-hunt: the PC keeps going, reopen the page and it catches up.
- The same listing matching two locks is shown only once. Progress reads
  "3/12 locks · 47 listing(s) so far", and **Cancel batch** stops cleanly
  after the current lock, keeping everything found so far.
- One search at a time still applies: a running batch blocks single
  searches (and the desktop's own searches through the phone server) until
  it finishes or you cancel.

## "Never show again" carries over (v6.2.4)

Listings you dismiss on the PC (right-click → Never show again) are dropped
on the PC side before results ever reach the phone — single searches and
batch hunts alike, matched by the same canonical URL the desktop uses. The
"Clear all" button on the Locks tab un-hides them everywhere at once.

## Full parity: everything the PC shows, the phone shows (v6.2.5)

Phone results now carry the SAME intelligence as the desktop results table —
computed on the PC, from the PC's own data, per search:

- **Photo thumbnails** next to every listing that has one.
- **USD price** under every foreign-currency price ("SEK 400 · $44.44"),
  using the same cached exchange rates as the desktop.
- **✓ deal** (green) — the desktop's price-value flag: the asking price is at
  or below 80% of the median your PC's price history has learned for that
  lock (needs the same 4+ recorded prices the desktop needs).
- **Rarity stars** (★★★★☆) from the LPU owner counts, same as the Locks tab.
- **Location**, with the desktop's per-site defaults filled in when the
  listing doesn't say (eBay → USA, Tradera → Sweden, …).
- **"pickup only"** tag when the listing offers no shipping, and the
  **"desc match"** note when the lock name was found in the description
  rather than the title.
- **NEW badge** on wishlist batch hunts — same "new since your last wishlist
  sweep" logic the desktop uses, and phone hunts don't disturb the
  desktop's own new/seen bookkeeping.
- **Sort + filters** above the results, phone-side twins of the desktop
  toolbar: price ↑ / ↓ / newest sort, min-$ and max-$ boxes (compared in
  USD), "no pickup-only", and "hide older than 6 months" (listings with no
  date are never hidden on doubt). "Newest first" keeps the PC's own order
  of the groups — Lock Bazaar first, then newest found — and, since page
  v1.8.3, sorts by the listing date inside a group where the site gives one.
  Only a couple of the 48 marketplaces publish a date, which is why it is
  not used to re-order the whole list.
- **✕ on every row = "Never show again."** It's stored on the PC — the same
  list the desktop's right-click uses — so it's gone on both screens, and
  "Clear all" on the Locks tab un-hides phone-dismissed ones too.
- **Phone searches now count.** Phone and batch results are filed into the
  PC's price history (that's what teaches the ✓ deal flag — lock listings
  only, the exact same rule the desktop uses to keep noise out of the
  medians) and into the search log, marked "(phone)". Your desktop's
  CURRENT results table is left alone, so a phone search never wipes the
  results you have up on the PC screen.

Deliberate differences that remain — each is a choice, not a gap: AI search
and Facebook Marketplace stay desktop-only (paid credits / heavy
throttling don't belong on a casual phone tap), titles aren't
auto-translated on the phone (the desktop leans on a free endpoint that
needs supervision), the ships-to-me filter and the desktop's **Sales**
venue selector stay desktop-only (the phone always hunts Both — the widest
net — and covers new and used, exactly like the desktop), and walled sites
need the desktop's Chrome extension by nature.

## Nothing on the phone reads LPU's database anymore (v6.2.8 / page v1.7.0)

LPU asked third-party tools to stop reading their Firestore database directly (every
document read is billed to them). Lock Hunter now honours that on the phone as well as the
PC:

- **Collection** — your owned + wishlist come from **your own LPU profile link**. Your PC
  does the read (one request to LPU's profile service with Lock Hunter's own service
  token, the same call the desktop makes) because a browser is not allowed to call that
  service from a page. A paired phone still syncs by itself on connect, picking up the
  link the PC has if you have not given it one, and the **Collection** tab always shows
  the link box so you can change it. Tapping **Update profile** always asks LPU afresh —
  a lock you added on lpubelts.com a moment ago is there. If the PC can't be asked at all,
  the phone tries LPU itself, then falls back to the collection the PC already had saved
  (only when it is the same member), and the message always says which it used.
- **Compare** — paste another collector's profile link as before; the **PC** asks LPU's
  profile service for that member's collection (v7.0.1: with Lock Hunter's own service
  token — the same call that loads your own profile; no database read) and sends the
  result to the phone. The phone itself never touches LPU.
- **Owners tab — retired**, on the phone and on the PC. It read every collector's record
  from LPU's database, which is precisely what LPU asked tools to stop doing. The
  leaderboard feed that only fed it is no longer fetched either.
- **Verified:** across the full automated click-through of the phone page (LAN and web
  copies), zero requests to `firestore.googleapis.com` or `identitytoolkit.googleapis.com`
  from the phone. Since page v1.8.1 the direct-database helpers, the leaderboard feed and
  the unreachable Owners view are deleted from the page altogether (v1.7.0 had only
  switched them off). (On the PC side, since v7.0.1 Compare is one profile-service request
  per member, remembered for ten minutes — no database read of any kind; the code that
  once did that was deleted too.)

## v1.9.0 (desktop v7.0.3) — it stops asking for what your PC already knows

*"Why do you ask for a profile if you're pulling it from the PC anyway?"* — fair question.

- **Linked to your PC, the box is gone.** The card names the profile it is using and gives
  you one button, **Refresh from PC**. Underneath it, **use a different profile** opens the
  box if this phone should follow a different member than the desktop; once it is, **use my
  PC's profile** puts it back. A profile you chose on the phone still survives every
  reconnect — that has not changed.
- **If the desktop moves to another member, a phone that was only following it follows it
  there.** Before, the phone kept re-syncing the old member for ever and called it your
  choice. A profile you actually chose on the phone is left alone.
- **Three ways to say who you are.** The box (and the desktop's connect dialog, and both
  Compare boxes) now take your lpubelts.com profile link, the profile service address with
  `&id=` in it, **or just your member id**. Pasting the service address used to be refused
  outright — which was odd, since that is the address Lock Hunter builds for you. Whatever
  you paste is saved as one tidy link.
- **Your pairing code is not your profile.** Paste it into the wrong box and you are told
  so, rather than having it sent to LPU.
- **The box is never taken away while you are using it** — including while you have emptied
  it to retype, and including when a background sync lands mid-edit. That was the original
  complaint and it now has tests on both copies of the page.

## v1.8.5 (desktop v7.0.2) — your PC does the LPU read

v1.8.4 had the phone call LPU's profile service itself. On a real phone that fails:
browsers only allow a page to read another site's service if that site sends an
`Access-Control-Allow-Origin` header, and LPU's does not. (Nothing is wrong with the
link or the token — open the same address in Safari and it answers. A *page* asking is
what the browser blocks.) Lock Hunter on your PC has no such restriction, so:

- **The PC does the read.** The phone hands it the member id from your link and the PC
  asks LPU, using the endpoint it already had for Compare. Nothing on the PC side needed
  a new feature; if you are running an older Lock Hunter the phone just falls back.
- **"Update profile" always asks LPU afresh** — the PC keeps a ten-minute cache for
  Compare, and your own collection now skips it, so a lock added on lpubelts.com a moment
  ago shows up. The quiet sync that runs when the phone connects may still use it.
- **The routes are told apart properly.** Your PC failing to reach LPU is not the same as
  LPU saying "no such profile", and only the second stops the sync; the first tries the
  other routes. Whatever LPU says comes through in LPU's own words, and the PC's raw
  connection errors (which contain the service URL and the token) never reach the phone.
- **The hosted GitHub Pages copy** still tries the direct read, so it will start working
  by itself if LPU ever allows it. Until then it says so plainly rather than failing
  silently.

## v1.8.4 (desktop v7.0.2) — your collection comes from your profile link

- **Paste your lpubelts.com profile link and the page loads your owned + wishlist itself.**
  One request to LPU's profile service with Lock Hunter's own service token — the same call
  the desktop makes. It works with the PC switched off, and it works on the hosted GitHub
  Pages copy, which until now could not sync a collection at all and told you to open the
  copy your PC serves. LPU's database is still never touched.
- **The link box no longer disappears.** It used to exist only until the first sync; after
  that the card showed a count and an Update button, so anyone who left the page to go and
  copy their profile link came back to find nowhere to put it. It is now always on the
  **Collection** tab, prefilled with the link in use, and a half-typed link survives a
  background redraw.
- **A paired phone still syncs by itself** on connect, using the link the PC has if you
  have not given the phone one — and a profile you choose on the phone is no longer
  replaced by the PC's at the next connect.
- **Guardrails.** LPU answering "no such profile", "that's a different member" or
  "refused" is reported as that; the PC's collection is only ever used when the LPU call
  did not get through AND the PC holds the same member, so one member's locks can never be
  saved under another's. A background sync that comes back empty keeps what is saved (the
  desktop's rule); an explicit Update applies it. The call is bounded at 20 s, body
  included.
- Compare and live search still go through the PC.

## v1.8.3 (desktop v7.0.2) — live results, and four things that lied

- **Only the new rows come down.** The PC used to re-send the entire result table on
  every one-second poll; on a 40-lock batch that was hundreds of rows a second, it reset
  your scroll position each time, and it warmed the phone up. The page now asks for the
  rows it hasn't seen and appends them. A poll belonging to a search you've already
  replaced is discarded, so a hunt started the moment the last one finished can't end up
  showing the previous one's listings; and the results list is emptied only once the PC
  has accepted the new hunt, so an "already running" answer no longer blanks the list
  you're watching.
- **"Locks only" after a batch** used to quietly regroup the results by site instead of
  by lock. It now redraws them the way they were. If the box hides everything, the screen
  says so and tells you to untick it, instead of "Nothing yet…".
- **"Newest first" now uses the listing date** — inside each group. Only a couple of the
  48 marketplaces publish one, so re-ordering the whole list by it would lift a
  months-old ad from those few sites above everything found today and above the Lock
  Bazaar. Group order stays the PC's; undated listings keep it too.
- **The pairing code stays in the address** (`#t=…`), so a Home-screen icon opens paired.
  A code the PC has refused is remembered as refused, so a stale one frozen into an icon's
  address can't overwrite the working code you typed in.
- Dead bookkeeping from the retired Bazaar snapshot removed, and its two leftover keys
  cleared from the phone's storage at boot.

## v1.8.2 (desktop v7.0.2) — currency + matching parity

- USD estimates, the min/max-$ filter and the ✓ deal tick on phone results now use
  the SITE's currency exactly like the desktop ("$45" on Gumtree AU is AUD, "¥1200"
  on Taobao is CNY, "450 kr" on Tradera is SEK) — before, those rows had the wrong
  USD figure or none. The PC now sends the resolved currency code and the page shows
  the USD line unless the price really is USD ("AU $40" gets one now).
- The page's lock-name matcher mirrors the desktop's v7.0.2 rules (accented names,
  word-boundary model numbers) — verified identical over 45,000 desktop-vs-page cases.

## v1.8.1 (desktop v7.0.1) — clean-out

The unreachable Owners view, the leaderboard feed and the direct-database helpers were
removed from the page (they had been switched off since v1.7.0). Nothing you can use
changed; the page just no longer carries that code. (The "Top Bazaar sellers" button that
lived inside that hidden view went with it — say so if you want it back somewhere
reachable.)

## Small things made right in v1.8.0 (desktop v6.2.11)

- **First run on the PC-served copy:** if the page isn't paired yet, the pairing box is
  right there in the first-run card (no need to close it to reach the Search tab). Before
  pairing, "Sync from my PC" now tells you to enter the pairing code; once paired, the
  connect-and-sync closes the card by itself. If the PC doesn't answer, the message says
  so ("Can't reach your PC right now…") instead of blaming the address you opened.
- **Timeouts everywhere:** every call to the PC gives up on its own — the connect check
  after 8 s, ordinary calls after 10 s, Compare after 45 s (its message says "up to ~30 s") —
  so a sleeping PC or a wrong address can't leave a button stuck. The connection line shows
  "Connecting to your PC…" while it waits. And if the link was lost (the page was opened
  while the PC slept, or a search lost contact), Sync and Compare quietly reconnect first
  instead of refusing until you reload; a rejected pairing code is reported as exactly that.
- **Lost contact:** a search or batch whose job the PC no longer has (Lock Hunter was
  restarted) stops polling at once with "The PC no longer has this search — was Lock
  Hunter restarted?"; 25 straight failed polls end with "Lost contact with the PC".
- **Compare:** the other member's name from the pasted link is HTML-escaped in the
  headings; the PC runs one compare at a time (a second one gets "the PC is already
  running a compare — try again in a moment") and remembers a member for 10 minutes so
  repeat compares don't cost LPU another read.
- **Collection:** the PC now reports a failed collection read as what it is (the message
  names the error) instead of "import your profile first"; the "open profile" link is only
  shown when there is a real web link to open (the PC's saved link first, else one you
  typed on the phone) — never an empty link; a link changed in the PC's Settings shows on
  the phone at the next sync; a manual "Update profile" now shows its "Synced from your PC:
  N owned, M wishlist" confirmation.
- **Housekeeping:** the pre-1.7.0 Owners cache (other collectors' owned-lock lists, data
  from LPU's database) is deleted from the phone's storage when v1.8.0 starts.
