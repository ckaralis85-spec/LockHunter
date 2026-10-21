============================================================
 LOCK HUNTER  -  README
============================================================

 Desktop app  : Lock Hunter v8.0.6         (lock_hunter.py)
 Phone page   : v1.9.0                     (lockhunter_phone.html)
 Chrome add-on: Walled Sites Companion 1.0.4 (chrome-extension\)
 This README  : 2026-10-21
 Source + releases: https://github.com/ckaralis85-spec/LockHunter

 Other documents in this zip (both the source zip and the
 release zip made by package_release.bat carry them):
   HOW-TO-INSTALL.md ................ download + run the .exe, step by step
   PHONE-LIVE-SEARCH.md ............. searching from your phone on your Wi-Fi
   PHOTO-SCRUB.md ................... the "photo wall" sweep for no-name locks
   chrome-extension\README-INSTALL.md the walled-sites Chrome extension
   DISCLAIMER.md, LICENSE ........... the legal bits (MIT licence)

 CONTENTS
   1.  What Lock Hunter is (and isn't)
   2.  Getting it running - the .exe, or from source
   3.  First run: the catalog and "Connect Lock Hunter to LPU"
   4.  The window: four tabs, the toolbar, Settings..., the status bar
   5.  SEARCH tab - the hunt screen, in detail
   6.  LOCKS tab - the catalog, your collection, priorities, hunts
   7.  COLLECTION tab - belts, rarest, "Hunt next"
   8.  COMPARE tab - two-way trade check with any collector
   9.  Cheat sheet - the different ways to search
  10.  Optional add-ons - phone, photo scrub, Chrome extension, AI, Facebook
  11.  Running in the background - the X, the tray icon, one copy at a time
  12.  What happens at startup, and what leaves your PC (privacy)
  13.  Where your data lives / if something breaks
  14.  For the developer - run from source, build the .exe, the .bat files
  15.  What's new


------------------------------------------------------------
 1. WHAT LOCK HUNTER IS (AND ISN'T)
------------------------------------------------------------

Lock Hunter is a Windows desktop app for lock collectors. It
finds locks for sale across eBay, the LPU Lock Bazaar and 46
national marketplaces in 30+ countries, all searched at the
same time, and it is built around the official LPU
(Lockpickers United) belt catalog from lpubelts.com: every
ranked lock with its photo, exact belt (Black 1-5 sub-tiers
included) and a rarity rating based on how many LPU members
own it. It tracks YOUR collection (Owned + Wishlist), hunts
your whole wishlist or your "priority" chase list in one
click, learns what a fair price is from what it has seen,
compares your collection with any other collector's for a
two-way trade check, and can hand searches to your phone on
your home Wi-Fi.

DISCLAIMER

Lock Hunter is a personal, hobbyist tool provided "as is",
without warranty of any kind. It is not affiliated with,
endorsed by, or officially connected to Lockpickers United
(LPU), lpubelts.com, eBay, or any of the marketplaces it
searches. It queries publicly reachable listing pages and
public LPU data on your behalf.

You are responsible for using it in line with the terms of
service of each website it accesses and with any applicable
laws in your location. Use it respectfully: don't hammer
sites, and stop if a site asks you to. The author accepts no
liability for how the tool is used. (Full text: DISCLAIMER.md)

OPEN SOURCE

Lock Hunter is open source (MIT licence, see LICENSE). The
full Python source (lock_hunter.py + lockhunter\) is in the source zip and
published on GitHub, so anyone can read exactly what it does,
run it from source, build the .exe themselves, or contribute.
(The release zip on the Releases page carries the ready-made
LockHunter.exe plus these guides instead of the source.)


------------------------------------------------------------
 2. GETTING IT RUNNING
------------------------------------------------------------

There are three ways. Pick one.

A) THE .EXE (no Python needed) - the normal way.
   Download LockHunter.exe from the Releases page:
       https://github.com/ckaralis85-spec/LockHunter/releases/latest
   and double-click it. That one file is the whole program;
   nothing gets installed. HOW-TO-INSTALL.md walks through it
   click by click, including the browser "keep this file?"
   prompt and the blue Windows SmartScreen box ("Windows
   protected your PC" -> More info -> Run anyway), which any
   small independent app gets until it has built up a
   download reputation. NOTE: the SOURCE zip does not contain
   the .exe - the .exe lives on the Releases page, on its own
   and inside the release zip LockHunter-v7.0.2.zip (or you
   build it yourself, see C).

B) FROM SOURCE (Windows, and it also runs on Linux/macOS).
   Needs Python 3.9 or newer with Tk (Windows/macOS Python
   include it; on Debian/Ubuntu: sudo apt install python3-tk).
       python -m pip install -r requirements.txt
       python lock_hunter.py
   requirements.txt: requests (required), pillow (photos and
   the tray icon), openpyxl (Excel export), pystray (the
   tray icon - without it the X simply closes the app),
   curl_cffi (strongly recommended - gives every marketplace
   probe a real Chrome TLS fingerprint so far fewer sites
   bot-wall the search; the app runs without it).

C) BUILD YOUR OWN .EXE on a Windows PC that has Python:
   double-click "DEVELOPER ONLY - Build EXE.bat" (see
   section 14). "Install LockHunter.bat" is the older
   build-and-install route (it also makes a Desktop shortcut).

UPDATING: just replace the old LockHunter.exe with the new
one. Everything you have (settings, collection, database,
logs) lives in  %USERPROFILE%\.lockhunter\  and
carries over. Lock Hunter checks the Releases page once a day
and tells you when a newer version exists (section 12).
If the old copy is still running in the tray when you start
the new one, the old window comes to the front and a message
tells you to Exit it first (section 11).


------------------------------------------------------------
 3. FIRST RUN
------------------------------------------------------------

THE CATALOG. On the very first start the status bar says
"First run - downloading the LPU lock catalog..." and the
catalog downloads by itself (10-20 seconds): every LPU lock
with photo, belt and sub-tier, and the owner counts behind
the rarity stars. It comes from the Belt Explorer's own
public dataset. On every later start the catalog is quietly
refreshed 1.5 s after launch, so new LPU locks show up on
their own; "Update LPU catalog" (Search-tab toolbar) does the
same on demand.

"CONNECT LOCK HUNTER TO LPU". About half a second after the
window opens, a dialog with that title asks for ONE thing,
stored only on this computer: your LPU profile link. On
lpubelts.com open your own profile and copy the address bar
- any collection view is fine; both of these work:
    https://lpubelts.com/#/profile/<your-id>?name=You
    https://lpubelts.com/#/profile/<your-id>?name=You&collection=Any
Lock Hunter pulls your member id out of the link and asks
LPU's PROFILE SERVICE for your Owned and Wishlist locks -
with Lock Hunter's own service token, so there is no key for
you to fetch or paste. That is the ONLY way Lock Hunter reads
your profile - at LPU's request it never reads their database
directly (section 12).

Press "Connect" and your collection loads straight away.
Press "Later" and nothing is saved; the app works fully for
searching, you just have no collection loaded. You won't be
nagged: the dialog comes back once per new version, and you
can connect any time from the LOCKS tab ("Update profile") or
Settings... -> "LPU profile" -> Connect/Change...  If you are
upgrading from a version that asked for a personal LPU API
key: that key is no longer needed and is forgotten on the
first start; your saved link keeps working.

Worth knowing:
  * If your LPU lists are genuinely empty, "Update profile"
    says so ("Profile loaded - empty") and your local lists
    become empty too. The silent startup refresh, on the other
    hand, never wipes a saved collection on an empty answer -
    it keeps what you have and says so in the status bar.
  * If LPU's profile service is down (or not switched on yet),
    "Update profile" says so (couldn't reach it, or an HTTP
    error) and the startup refresh just skips - your saved
    collection stays. Nothing falls back to reading LPU's
    database.
  * If LPU's service refuses a request (HTTP 401/403), the
    message says what to do: for every profile -> Lock
    Hunter's access changed, get a newer Lock Hunter (status
    bar -> Check for updates); for one profile only -> that
    member's collection isn't available through the service.
    The startup refresh reports it ONCE per session ("LPU
    profile service refused").


------------------------------------------------------------
 4. THE WINDOW
------------------------------------------------------------

Four tabs across the top: Search, Locks, Collection, Compare.
(The former OWNERS tab - who owns a lock - was retired in
v6.2.8: it worked by reading every collector's record from
LPU's database, which LPU has asked tools to stop doing. In
v7.0.1 that database-reading code was deleted from the
program altogether; the hidden Owners screen code remains,
with nothing left to feed it.)

The SEARCH tab has a small toolbar above the search card:
  * "Update LPU catalog" - re-download the lock catalog.
  * "Clear all" - the full reset (section 13).
  * "Settings..." (top-right) - opens the Settings dialog.

SETTINGS... has four sections:
  * AI web search - "Enter/Change API key" for your Anthropic
    (Claude) key. Optional; only for the AI search (sec. 10).
  * LPU profile - shows which profile is connected;
    "Connect/Change..." opens the same connect dialog to
    change your profile link (the new collection loads at
    once).
  * Walled sites - Chrome extension - "Search walled sites
    via my extension" + "Set up..." (section 10).
  * Phone link - "Phone link on this Wi-Fi" + "Set up..."
    (section 10 / PHONE-LIVE-SEARCH.md).

The STATUS BAR along the bottom shows what the app is doing
and, at the right: the version number, "Check for updates",
"Help" (builds a diagnostic report - section 13) and
"Export Lock Search" (the results table to Excel, sec. 5).

Ctrl/Shift-click picks several rows in any table. A sorted
column shows a small arrow in its header. The window
remembers its size, position and maximized state.


------------------------------------------------------------
 5. SEARCH TAB
------------------------------------------------------------

THE SEARCH CARD ("SEARCH A LOCK")

  Belt   - optional filter for the Lock picker (All belts,
           White ... Black, Unranked).
  Lock   - start typing; it auto-completes from the catalog
           (accent-blind: "wachter" finds "Burg Wächter"; the
           rest of the best match is filled in and selected,
           so just keep typing or press Enter). Locks YOU added
           by hand ("Not on LPU?" on the Locks tab) are offered
           too, at the top of the list - pick one and the card
           says "your own entry - not in the LPU catalog". They
           carry no belt, so setting the Belt filter hides them.
           You can also type anything at all that isn't in
           either list.
  Sales  - Both (default), "Auction / secondhand" or
           "Website sales". eBay and the marketplace sweep
           run for Both/Auction; "Website sales" alone runs
           only the Lock Bazaar (plus AI/Facebook if ticked).
  "Search live" - go. Searches always cover BOTH new and used
           items (there is no condition picker any more).

  Under the card:
  * "Also use AI web search" - OFF by default and OPTIONAL.
    Ticking it also asks Anthropic's Claude to web-search each
    lock, which can find listings the built-in sites miss. It
    uses YOUR OWN Anthropic API key (asked for when you tick
    the box, or Settings...) and a full search typically costs
    SEVERAL US DOLLARS of API credit. The normal search is
    completely free.
  * "Also search Facebook Marketplace (public listings,
    slower)" - OFF by default. Searches Facebook Marketplace
    for the single lock you search - up to 6 country markets
    picked from the lock's likely origin (out of a roster of
    12), public listings only, no Facebook login. It is slower
    (one market at a time, up to a minute) and capped at 3
    Facebook searches per hour; the box unticks itself at the
    cap. Hunts never use Facebook.
  * "My country" - pick yours. It sets the language listing
    titles are translated into (see THE TABLE), enables the
    "Only eBay that ships to me" toggle, and, if the developer
    eBay API keys are configured (section 10), filters eBay
    API results to items that deliver to you.
  * "Photo scrub:" row - "Scrub now", "nightly at [02:30]",
    "Open gallery": the photo-wall sweep for unnamed locks.
    See PHOTO-SCRUB.md.

  WHAT ONE SEARCH DOES. The LPU Lock Bazaar feed is read
  first (its rows always sit at the top of the table). Then,
  all at the same time: eBay (a direct page search; the eBay
  API too if the developer keys are set), and 46 marketplaces
  in their own languages - Catawiki, Leboncoin, Kleinanzeigen,
  Delcampe, Ricardo, Marktplaats, Tradera, Subito, Blocket,
  Willhaben, Etsy, 2dehands, Buyee, Yahoo Auctions JP, Mercari
  JP, Tori.fi, Huuto.net, Gumtree UK, Gumtree AU, Wallapop,
  Milanuncios, Finn.no, ShopGoodwill, GovDeals, LiveAuctioneers,
  Yad2, Avito, Taobao, Bland.is, DBA.dk, Osta.ee,
  SS.com, Kufar, Bazos (CZ and SK), Jofogas, Njuskalo,
  KupujemProdajem, Maltapark, Sahibinden, Bazaraki, Allegro,
  Mercado Libre, Vinted, Trade Me and OLX (in-app texts round
  this to "~46"). Then Facebook and/or the AI search if ticked.
  Five of the sites (Leboncoin, Etsy, Allegro, Gumtree AU and
  Mercari JP) answer only through the optional Chrome
  extension (section 10) and are otherwise simply empty. The
  first four wall off automated searches outright; Mercari
  answers every search with HTTP 200 and nothing readable in
  it, which comes to the same thing. Lock names are expanded (aliases,
  part numbers, "the same lock in three spellings"), matches
  are accepted from the title OR the description, dead/ended
  links are verified and dropped, and the whole result set
  replaces the previous one in the table.

THE SELECTED-LOCK CARD (left)
  Photo, name, belt, and "Owned" / "Wishlist" if it's yours.
  "Open LPU page" opens the lock on lpubelts.com. "Open Lock
  Bazaar" opens the Bazaar searched for that lock; it lights
  up light-blue when the Bazaar feed currently has entries
  for it (and stays lit if the feed couldn't be checked), and
  goes grey when the feed was read and had none.

THE RESULTS CARD (right)
  Title row: the result count, "Filter:" (type part of a lock
  name), a "$ min - max" price band (in USD, so a euro price
  and a dollar price are compared alike; unreadable prices are
  kept), a "Site:" dropdown to show one site only (a site that
  used to deliver listings but has come back empty in 5 big
  hunts in a row - hunts of 20+ locks where the other sites
  did find things - is shown in RED as "not responding", and
  you get one warning dialog about it; one good result clears
  it), "Open log" (opens lockhunter.log) and "Clear results"
  (empties the table only - catalog, collection and price
  history are untouched).

  Toggles below it - all work on what is already on screen,
  no re-search:
  * "Show USD estimate" (off) - appends (~$N) to foreign
    prices using exchange rates fetched once per 12 hours.
  * "Lock results only" (ON) - hides same-name things that
    are not locks (sunglasses, games, "Love Story"), key
    blanks/cut keys sold FOR the lock, and parts-only listings
    (pins, wafers, springs). Bazaar rows are always kept.
    Turn it off only if you think it hid something real.
  * "Only eBay that ships to me" (needs "My country") - hides
    eBay listings that say they won't ship to you; a
    background check reads the listings' shipping sections.
  * "Exclude pickup / meetup-only" (off).
  * "Hide listings older than 6 months" (off) - listings whose
    site gave no date are never hidden.

THE TABLE
  Columns: [] (tick box), Lock, Title, Price, Site, Location,
  Rarity. Click a header to sort (ascending, descending, back
  to default); the default order is Lock Bazaar rows first,
  then newest first, and it is remembered between sessions.
  * PRIORITY locks (section 6) come back BLUE and pinned to the
    top whatever the sort.
  * "V deal" in GREEN after a price = the price is at or below
    80% of the median of every price Lock Hunter has recorded
    for that lock, once it has at least 4 recorded prices
    (compared in USD, so exchange rates must have loaded). A
    fresh install flags nothing - it needs your searches to
    build the evidence; "Clear price history" (Collection tab)
    resets it.
  * Rarity stars, same scale as the Locks tab: 5 stars = 0-5
    LPU owners, 4 = 6-15, 3 = 16-25, 2 = 26-35, 1 = 36+.
  * Location: normalized (USA, full country names); each
    site's home country is filled in when the listing doesn't
    say (eBay -> USA, Tradera -> Sweden, ...).
  * Titles are TRANSLATED automatically into your country's
    language (English if no country is set): after each scan
    the visible titles go, in batches, to Google Translate's
    free endpoint; if that isn't reachable you get the original
    with a compact glossary of the lock words instead. Only
    the titles are sent.
  * Hover a row for ~0.3 s to see the listing's own photo
    (when it has one). Double-click opens the listing. Delete
    or Backspace removes the selected rows from the table.
  * The [] column: click it to tick rows (the header ticks or
    unticks all). Ticked rows are what "Open Listings" opens.

  RIGHT-CLICK a result (or a Ctrl/Shift-picked group):
    Open listing - Copy link - Open Listings (N) (opens the
    ticked rows in your browser, 15 at most) - Clear checkboxes
    - Remove from results (gone until a future scan re-finds
    it) - NEVER SHOW AGAIN (hides those exact listings from
    every future search, hunt, phone result and export until
    you press "Clear all 'Never show again'" on the Locks tab).

  EXPORT: "Export Lock Search" in the status bar saves the
  results to an .xlsx (Excel) file you choose: Lock name,
  Rarity, Title, Price, Price (USD), Site, Seller, a clickable
  Listing link and the Image link. Hidden ("never show
  again") listings, the Filter box, the ships-to / pickup /
  lock-only toggles, the price band and the Site choice all
  apply. The Price (USD) column is filled once exchange rates
  have loaded (they load by themselves shortly after start;
  if they didn't, tick "Show USD estimate" to fetch them).


------------------------------------------------------------
 6. LOCKS TAB
------------------------------------------------------------

The full catalog ("LOCK DATABASE") and your collection.

  Show: All locks / Locks I own / My wishlist / My priorities.
  Belt: any belt (Black includes Black 1-5).   Find: type.
  "Update profile" (top right) re-imports your Owned +
  Wishlist through LPU's profile service (section 3). It uses
  the profile link you connected; to change the link go to
  Settings... -> LPU profile -> Connect/Change...

  "Not on LPU?" - type any lock name and press "Add to
  priority": locks that aren't in the LPU catalog at all join
  your priority list (they show only under Show: My
  priorities). If the name turns out to be a catalog lock,
  that real lock is made a priority instead.

  "Clear all 'Never show again' (N)" - brings back every
  listing you hid from the results (section 5); greyed out
  until you have hidden at least one.

  THE TABLE: [] Lock, Belt, Rarity, Owned, Wishlist,
  Priority. Owned/Wishlist show a check mark; Priority shows a
  star, and priority rows are BLUE. Sort by Lock, Belt or
  Rarity (rarest first). Click a row to see its photo, belt,
  owner count and rarity in the panel on the right;
  double-click opens its LPU page. The list shows at most 2000
  rows - narrow the filter if you need the rest.

  RIGHT-CLICK a lock (or a Ctrl/Shift-picked group):
    Search for "<name>" - a full live search straight from
      the catalog (switches to the Search tab).
    Hunt the N selected locks (when several are picked).
    Mark as priority / Remove from priorities - your PRIORITY
      list is your chase list: priority finds come back blue
      and pinned to the top of every search, "Show: My
      priorities" lists them, and the phone's Search tab shows
      the same list ("Your PC's priority list"). Marking a
      name marks all its catalog twins together; removing a
      "Not on LPU?" entry deletes it.
    Open LPU page.
    (Escape clears the picks; "Clear picks" appears while
    something is picked.)

  THE HUNT BUTTONS (bottom right):
  * "Search for Wishlist Locks" - live-searches EVERY lock on
    your wishlist in one run (needs Show = All locks or My
    wishlist; the Belt filter narrows it). It asks once to
    confirm, then hunts lock by lock with the FREE search
    (eBay + the marketplaces + Bazaar; no AI, no Facebook),
    always locks-only, results appearing on the Search tab as
    they arrive. It can take a while and return a lot.
  * "Only new searches" - the same wishlist hunt, but the
    results show only listings NOT seen in your previous
    wishlist hunt (each completed wishlist hunt sets the
    baseline; a cancelled one merges into it). Greyed out
    until a first wishlist hunt has run.
  * "Hunt these locks" - hunts your PICKED rows if any,
    otherwise everything currently shown in the list (minus
    locks you already own, unless you're viewing "Locks I
    own" or "My priorities"). The button always states its
    real scope ("Hunt 3 picked", "Hunt all 41"). More than 40
    locks gets a "BIG hunt" warning.
  While a hunt runs, the button you pressed reads "Cancel
  hunt": press it and the hunt stops after the current lock,
  keeping everything found so far. A hunt refuses to start
  while a single search is running, and vice versa.


------------------------------------------------------------
 7. COLLECTION TAB
------------------------------------------------------------

Your collection at a glance - all local, no network.

  MY COLLECTION: Owned / Wishlist / Catalog counts and the
  overall % of the catalog you own; belt-by-belt progress
  bars in the LPU belt colours (two columns; Black gets the
  dotted bar; Unranked in grey).

  HUNT NEXT - your wishlist, most gettable first: one row per
  wishlist lock with Belt, Rarity, "Times seen" (how many
  times a listing for it has turned up in YOUR searches),
  "Typical price" (the median of those, in USD, once rates are
  loaded) and a Verdict: "Grab it" (seen often and common),
  "Shows up often", "Keep hunting", "Grail - pounce" (never
  seen, and rare) or "Not seen yet". DOUBLE-CLICK a row to
  jump to the Search tab with that lock selected, ready to
  search. "Clear price history" on the card's title line
  deletes the recorded prices behind this and the "V deal"
  flag (your collection and results are untouched).

  RAREST YOU OWN / RAREST YOU'RE MISSING: the twelve rarest
  locks in each list, by LPU owner count.


------------------------------------------------------------
 8. COMPARE TAB
------------------------------------------------------------

A two-way trade check with any collector - just their link.

  Paste the other collector's lpubelts.com profile link
  (https://lpubelts.com/#/profile/<their-id>...) and press
  "Compare". You get TWO groups: their locks, and locks YOU
  own that are on THEIR wishlist - everything you need to
  build a trade offer, with belts (Black tiers included).

  "Show:" picks what their group lists:
    - Their locks on my wishlist - the trade view: only the
      ones you had already flagged as wanted.
    - Their locks I don't own - everything of theirs you are
      missing, wishlisted or not. Good for browsing a big
      collection for things you didn't know existed.
  Locks you ALREADY own never appear in either. Your own
  group is the same in both. Both views come out of the one
  answer, so switching is instant and never re-reads their
  profile, and the choice is remembered next time.

  Sort by Lock or Belt; DOUBLE-CLICK a lock (or right-click
  -> Open LPU page) to see it on lpubelts.com. "Export"
  offers Copy to clipboard, Save as CSV..., Save as Excel...
  (columns: Lock name, Belt, Who has it, On my wishlist) and
  exports the view you are looking at. Don't have someone's
  link? "LPU profile search" opens the LPU locks leaderboard
  - find the collector, open their profile, copy the address
  bar.

  How it reads them: the member id is pulled out of the link
  and LPU's profile service is asked for that member's Owned
  and Wishlist - the same call, with Lock Hunter's own token,
  that loads your own profile. Nothing reads LPU's database.
  A repeat compare of the same member within 10 minutes is
  served from memory (the status line says "read N min ago"),
  so re-sorting or trying again costs LPU nothing. Your own
  side comes from your last profile import, so connect your
  profile first (section 3);
  if both your lists are empty the tab tells you so.


------------------------------------------------------------
 9. CHEAT SHEET - THE DIFFERENT WAYS TO SEARCH
------------------------------------------------------------

1. Single lock, live: Search tab, pick or type the lock,
   press "Search live".
2. Whole wishlist at once: Locks tab, "Search for Wishlist
   Locks" ("Only new searches" repeats it but shows only what
   is new since last time).
3. THE PRIORITY HUNT - your daily driver: right-click the
   locks you're actively chasing -> "Mark as priority" (add
   off-catalog locks via the "Not on LPU?" box), then set
   Show to "My priorities" and press "Hunt these locks". One
   click sweeps your whole chase list - owned or not - and
   priority finds come back BLUE, pinned to the top.
4. Any set of locks: pick rows with Ctrl/Shift-click (any
   view, any belt filter) and press "Hunt these locks" - the
   button always states its real scope.
5. Straight from the catalog: Locks tab, right-click a lock,
   Search for "<name>".
6. From the phone: PHONE-LIVE-SEARCH.md - single locks, your
   PC's priority list, or your whole wishlist, always deep,
   with the PC doing the work.
7. The no-name locks: Photo scrub (PHOTO-SCRUB.md) - a
   generic padlock sweep of 12 marketplaces plus 12 Facebook
   Marketplace cities, building a photo wall of every
   listing, for the locks nobody labelled.
8. Compare a collector: Compare tab with their profile link -
   two-way, so you see what to offer them back.


------------------------------------------------------------
 10. OPTIONAL ADD-ONS
------------------------------------------------------------

Everything here is off until you turn it on. The core search
never needs any of it.

PHONE LINK  (Settings... -> Phone link)  - PHONE-LIVE-SEARCH.md
  Tick "Phone link on this Wi-Fi", press "Set up..." and open
  the shown address on your phone (same Wi-Fi), enter the
  pairing code once, add it to the home screen. iPhone and
  Android both work, from the same address. Your phone can
  then run live searches (single lock, your PC's priority
  list, batch hunts of the priority list or wishlist) with the
  PC doing the work and the results coming back with photos,
  USD prices, deal flags, rarity stars and "Never show again".
  Your Owned/Wishlist come from YOUR LPU PROFILE LINK, and
  THIS PC does the read for the phone (page v1.8.5) - one
  request to LPU's profile service with Lock Hunter's own
  service token, the same call this app makes. It has to be
  the PC: a browser is only allowed to read another site's
  service if that site sends a cross-origin header, and LPU's
  does not, so the phone cannot ask LPU itself. A paired phone
  picks up the link this PC has, so there is usually nothing
  to type, and "Update profile" on the phone always asks LPU
  afresh. The phone's Compare goes through the PC the same
  way, and neither ever touches LPU's database. The
  server listens only on your Wi-Fi (ports 8761-8765) and the
  pairing code keeps other devices out. Nothing goes through
  any third party.

PHOTO SCRUB  (Search tab, "Photo scrub:" row)  - PHOTO-SCRUB.md
  A generic padlock search, in each site's own language, of
  up to 12 marketplaces (Tradera, Vinted, Leboncoin, Finn.no,
  DBA.dk, Tori.fi, Huuto.net, Osta.ee, Kleinanzeigen,
  Marktplaats, Blocket, Skelbiu) plus 12 Facebook
  Marketplace cities (New York, London, Berlin, Zurich,
  Paris, Amsterdam, Milan, Warsaw, Stockholm, Copenhagen,
  Helsinki, Sofia - v8.0.4), building a photo wall of
  every lock-worded listing - the unnamed and mislabelled
  locks a normal search can never find. Tick the sites you
  want in the chooser; the Facebook cities are one page each
  and cost seconds, the others are paged and cost minutes. Runs on demand or
  nightly at a time you set (the PC must be on with Lock
  Hunter open - the tray icon is enough).

WALLED SITES - CHROME EXTENSION  (Settings...)  - see
  chrome-extension\README-INSTALL.md
  Leboncoin, Etsy, Allegro, Gumtree AU and Mercari JP
  block automated searches (Mercari answers, but with nothing
  a reader can use). The optional companion extension
  runs those searches inside your own Chrome and drops the
  listings into the results like any other site. WHERE THE
  FOLDER IS: chrome-extension\ sits next to this README in
  the release zip (LockHunter-v7.0.2.zip) and in the source
  zip - if you only downloaded LockHunter.exe, get either zip
  from the Releases page and unpack that folder anywhere.
  Load it in Chrome (chrome://extensions -> Developer mode ->
  Load unpacked), tick "Search walled sites via my extension"
  in Settings..., press "Set up..." for the pairing code,
  paste it into the extension. It talks only to Lock Hunter
  on your own machine (127.0.0.1) and to those sites. Hunts
  hand it at most 25 locks at a time.

AI WEB SEARCH  (Search tab checkbox / Settings...)
  Optional, paid by YOU: Anthropic's Claude web-searches each
  lock with your own API key (from console.anthropic.com).
  A full search typically costs several US dollars of API
  credit. Off by default; the free search doesn't need it.

FACEBOOK MARKETPLACE  (Search tab checkbox)
  Optional, single-lock searches only, public listings, no
  login, up to 6 country markets picked from the lock's likely
  origin, capped at 3 searches per hour, slower. Off by
  default.

EBAY API  (developer only)
  eBay is searched by reading its public search pages. If the
  environment variables EBAY_CLIENT_ID and EBAY_CLIENT_SECRET
  are set on the PC, the official eBay Browse API runs as
  well (with your "My country" as the delivery filter). There
  is no in-app setting for this.


------------------------------------------------------------
 11. RUNNING IN THE BACKGROUND
------------------------------------------------------------

THE TRAY ICON is there from the moment Lock Hunter opens
(the little icons near the clock; on Windows 11 it may land in
the hidden-icons area first - click the ^ chevron and drag it
out to pin it). Its menu: "Open Lock Hunter" and "Exit".

CLICKING THE X hides the window to the tray instead of closing
- so the phone link, a running hunt and the nightly photo
scrub keep going with nothing on your taskbar. The first time
this happens a small notification says so.
  * Double-click the tray icon (or "Open Lock Hunter") to
    bring the window back.
  * RIGHT-CLICK the tray icon -> "Exit" to really close.
  * While one of Lock Hunter's own dialogs is open (the
    connect dialog, Settings..., a text prompt) the X just
    beeps - close the dialog first.
  * If the tray isn't available on a machine (no pystray, or
    Windows refuses the icon), the X simply closes the app as
    it always did - the window is never hidden without an
    icon to get it back.

ONE COPY AT A TIME. Starting Lock Hunter while it is already
running - hidden or not - does NOT start a second copy: the
running window comes to the front and the new one quits.
This works from the very first moment the first copy starts.
If the running copy is a DIFFERENT VERSION (you double-clicked
a new LockHunter.exe while the old one sat in the tray), a
message tells you which version is running and how to switch:
right-click the tray icon -> Exit, then start the new one.

WHAT KEEPS RUNNING while hidden: the phone-link server, the
walled-sites bridge, a hunt or search in progress, the nightly
photo scrub timer, the once-a-day update check and Bazaar
watch. Nothing runs at all once you Exit - there is no
background service.


------------------------------------------------------------
 12. WHAT HAPPENS AT STARTUP, AND WHAT LEAVES YOUR PC
------------------------------------------------------------

STARTUP HOUSEKEEPING (all quiet, all local unless noted):
  * The log is trimmed to about 1 MB once it passes 2 MB; the
    photo cache is capped at 200 MB (oldest first); the window
    reopens where and how you left it.
  * Catalog auto-refresh (1.5 s), profile auto-refresh
    (2.6 s, with a saved link - never wipes a saved
    collection on an empty answer), exchange rates (3.5 s,
    cached 12 h), tray icon (0.9 s), phone link and extension
    bridge if you left them on.
  * Update check (4 s): once per day it asks GitHub for the
    latest release tag and, ONLY if it is newer, offers to open
    the download page. "Check for updates" in the status bar
    does the same on demand.
  * Bazaar watch (6 s): the Lock Bazaar feed is compared with
    your last visit; if NEW listings match your wishlist you
    get one small note ("New on the LPU Lock Bazaar").

WHAT LEAVES YOUR PC, AND TO WHOM (nothing else, ever):
  * The LPU catalog and owner counts: downloaded from the Belt
    Explorer's public dataset on GitHub (fallback:
    lpubelts.com). Lock photos: from lpubelts.com / Flickr.
  * Your profile: your member id (from your link) + Lock
    Hunter's own service token, to LPU's profile service
    (explore.lpubelts.com/API/profile/) - only when you
    connect, press "Update profile", or at the startup refresh.
  * Compare: the OTHER member's id (from the pasted link) +
    the same token, to the same service - only when you press
    Compare (or the phone does); repeats within 10 minutes are
    served from memory. Nothing - not for you, not for them -
    reads LPU's database any more: every line of code that
    once did was deleted in v7.0.1 (the only Google host the
    app ever contacts is Google Translate, for titles).
  * Searches: the lock name (and its expansions), to eBay, the
    marketplaces, the Lock Bazaar feed, and - only if ticked -
    Facebook and Anthropic (with your Claude key).
  * Listing titles: to Google Translate's free endpoint, for
    the automatic translation.
  * Exchange rates: one request to open.er-api.com.
  * Update check: one request to api.github.com per day.
  * Help: nothing is sent until you yourself post the GitHub
    issue it prepares (the report is on your clipboard).
  Nothing is uploaded anywhere else. Your Claude API key (if
  you use AI search) is stored on this PC only (config.json),
  shown only as "API key saved", and never goes into exports.
  Lock Hunter's LPU service token is part of the program (it
  is in the public source), not something of yours.


------------------------------------------------------------
 13. WHERE YOUR DATA LIVES / IF SOMETHING BREAKS
------------------------------------------------------------

Everything is in   %USERPROFILE%\.lockhunter\
    lockhunter.db        catalog, collection, results, price
                         history, priorities, hidden listings,
                         photo-scrub listings
    config.json          settings, profile link, Claude key, window
    config.json.corrupt  only if config.json was unreadable on a
                         start - the old file, kept aside
    lockhunter.log       activity log ("Open log" opens it)
    crash_log.txt        written if something goes wrong
    help_report.txt      the report "Help" prepares
    wishlist_seen.json   baseline for "Only new searches"
    bazaar_seen.json     baseline for the Bazaar watch
    owners_cache.json    only if you have used the hidden Owners
                         screen - its last result, safe to delete
    images\              lock + listing photo cache
    scrub_thumbs\, scrub_gallery.html   photo scrub
    assets\              icons
That folder survives updates - replacing the .exe never
touches your collection.

* Something went wrong during an action: a dialog says so and
  a crash_log.txt is written. Click "Help" at the bottom of
  the window: it builds a full diagnostic report (version,
  counts, the last log lines - never your keys), copies it to
  your clipboard and opens a pre-filled GitHub issue page -
  describe the problem, Ctrl+V to paste the report, submit.
* Black locks show plain "Black" instead of Black 1-5, photos
  or owner counts are missing, a lock is missing: press
  "Update LPU catalog" once.
* "Profile not loaded ...": the message says why - a link
  without a profile id, LPU's profile service unreachable /
  not live yet, or a profile LPU doesn't know. Check the link
  under Settings... -> LPU profile.
* A site is shown red as "not responding" in the Site
  dropdown: a site that used to deliver has come back empty
  in 5 big hunts in a row - please report it via Help.
* Everything is broken / start over: "Clear all" on the
  Search-tab toolbar. After two confirmations it deletes the
  local database (catalog, collection, results, price
  history, priorities and custom locks), the log, the crash
  log, the two baselines, the photo cache and every setting
  except the window size - your LPU profile link and Claude
  API key included. (The "Never show again" list
  has its own button on the Locks tab.) It refuses while a
  search, hunt, catalog update or profile import is running.
* The database file is corrupt: Lock Hunter offers to move it
  aside (lockhunter.db.broken-<date>) and start fresh; the
  collection re-imports in seconds.


------------------------------------------------------------
 14. FOR THE DEVELOPER
------------------------------------------------------------

(End users can ignore this section.)

RUN FROM SOURCE - see section 2 B. The program is
lock_hunter.py PLUS the lockhunter\ folder beside it, WITH all
of its sub-folders (v8.0.3 moved most of the program in there;
lock_hunter.py is now the window and the entry point) - keep
them together, the .py alone will not run. lockhunter_phone.html is the phone page it serves;
assets\ holds the icons; chrome-extension\ is the Chrome
add-on.

THE .BAT FILES in this zip:
  * "DEVELOPER ONLY - Build EXE.bat" - freezes a standalone
    dist\LockHunter.exe with PyInstaller (bundles Python, the
    phone page, the assets and curl_cffi). This single-file
    exe is what the Releases page, Sign EXE.bat and
    package_release.bat expect. Run it as
      "DEVELOPER ONLY - Build EXE.bat" onedir
    for the OPTIONAL folder build (dist\LockHunter\), which
    unpacks nothing at run time - handy for local use, but the
    Sign/package scripts do not take it.
  * "Install LockHunter.bat" - the older route: builds AND
    installs on a machine that already has Python, with a
    Desktop shortcut (since v7.0.2 it bundles curl_cffi like
    Build EXE.bat does).
  * "DEVELOPER ONLY - Sign EXE.bat" - code-signs the built exe
    with your certificate.
  * "package_release.bat" - makes LockHunter-v#.#.#.zip for a
    GitHub Release: the built exe + all the guides + LICENSE +
    the chrome-extension folder, and prints/saves the exe's
    SHA-256 for the release notes (run the build first).
  Only the BUILD machine needs Python; the people you give
  LockHunter.exe to need nothing.

COMMAND-LINE FLAGS: "--write-version-file [out.txt]" writes
the PyInstaller version-info file; "--extract-icon [out.ico]"
writes the embedded icon. Neither starts the app.

TESTING NOTE: the marketplace parsers, the phone server, the
tray/single-instance logic and the LPU policy (no database
reads at all - the checks fail if that code ever comes
back) each have automated checks the maintainer
runs before a release; if you change a probe, please keep its
label unique - the site-health tracking keys on it.


------------------------------------------------------------
 15. WHAT'S NEW
------------------------------------------------------------

v8.0.6 (desktop) + phone page v1.9.0 - 2026-10-21

  The LPU service Lock Hunter reads from moved to a new
  address - updated here before the old one is switched off.

  LPU is upgrading its sites, and the API that serves your
  collection, the owner/rarity counts and the leaderboard is
  changing host:

    old   explore.lpubelts.com/services/api/v1/...
    new   api.lpubelts.com/api/v1/...
    (the leaderboard moves to assets.lpubelts.com)

  The old address still answers for now. This release reads
  the NEW one first and falls back to the old one, so the
  change-over breaks nothing and the app keeps working once
  LPU turns the old address off. Nothing you do changes -
  your profile link, imports, Compare, rarity stars and name
  search all behave exactly as before.

  The phone page does the same. One thing for the LPU side to
  settle: a browser may only read the new api.lpubelts.com
  from an address LPU has allow-listed, so a phone copy served
  from elsewhere keeps reading your collection through your PC
  (as it already does whenever it can't reach LPU directly);
  the leaderboard's new host is readable from anywhere.


v8.0.4 (desktop) + phone page v1.9.0 - 2026-09-01

  Two owned locks went missing on import, and it was Lock
  Hunter losing them.

  The import dialog said "Owned locks: 708, Wishlist locks:
  210". The header underneath then read "Owned 706". No
  error, nothing in the log, and the CSV exported from
  lpubelts.com had 708 rows with no duplicates and no ids
  the catalog was missing - every explanation outside the
  app was eliminated before the app was suspected.

  save_profile() was the culprit. my_collection is keyed on
  lock_id, and it wrote every owned id, then every
  wishlisted id, with INSERT OR REPLACE. Anything on BOTH
  lists got overwritten by the second pass. LPU lets a lock
  be owned and wishlisted at once; two of them were, and
  they were quietly relabelled as wishlist.

  A lock on both lists is now stored as 'both', and every
  reader - twenty queries, the Owned and Wishlist ticks, the
  selected-lock badge, the phone hand-off - counts it in
  each list. Owned reads 708 and Wishlist reads 210, both
  matching LPU exactly.

  'both' rather than a second row per lock on purpose: the
  Locks tab JOINs my_collection, and a row per lock+status
  would draw such a lock twice in the table. One row per
  lock keeps that join honest.

  A test now imports 708 owned and 210 wishlisted with 2 on
  both lists - the exact reported shape - and asserts both
  totals, that the two are stored as 'both', that there is
  still one row per lock, and that the phone receives them
  in both lists. It also fails the build if any query
  anywhere goes back to testing status by exact equality,
  which is the form the bug took.


  New: CSV-COMPARE.bat - names the locks behind a count
  mismatch.

  "lpubelts says 708, Lock Hunter says 706" cannot be
  answered by counting harder. Export your collection to
  CSV on lpubelts.com, drag the file onto CSV-COMPARE.bat,
  and it lists every row the two disagree about, by id and
  name. Read-only.

  It separates three differences that have three different
  causes, because treating them as one sends you hunting
  for a sync bug that may be a schema limit:

    * in the export, not in the database - the app never
      stored it. Either the profile service returned a
      shorter list than the website holds, or "Update
      profile" has not been run since the change.
    * in the database, not in the export - the app is
      holding something the site no longer lists.
    * filed under a different status - both have it, filed
      differently. my_collection keys on lock_id with ONE
      status column and save_profile writes own first,
      wishlist second, so a lock LPU has flagged BOTH ways
      is stored as wishlist and drops out of the owned
      count. LPU permits both flags at once; this table
      does not. Worth knowing, and not a sync problem.


  "199 locks - 29 already owned" on a wishlist where you
  own none of them. The Owned column was blank on every
  row, and it was right; the sentence was wrong.

  That line printed rows-on-screen MINUS locks-that-would-
  be-hunted. Those two count different things. Hunting
  works on distinct NAMES, because the catalog lists one
  name several times - seven "Australian Lock Co. BiLock"
  entries, four "ASSA 500 / Ruko 500", four "ALPHA 1000" -
  and hunting the same name seven times is seven times the
  requests for one set of results. 117 of the 967 catalog
  entries repeat a name already in the list, about 12% of
  any view. Subtracting names from rows therefore counts
  every repeat as though you owned it, and the label said
  so out loud.

  The label now reports one thing, and reports it exactly:

    964 locks  -  708 owned
    199 locks

  "owned" = rows carrying the Owned tick - counted per
  ROW, exactly the way the tick itself is, so it agrees
  with the Owned total in the top-right corner. (Counting
  distinct NAMES there instead would have said 709 up top
  and 631 down here, which is the same kind of mismatch
  wearing a different hat.)

  A repeat count sat here briefly as well - "115 repeated"
  - to explain why "Hunt all N" is smaller than the row
  count. It was true, but explaining the Hunt button is the
  Hunt button's job, and a third figure on this line cost
  more attention than it gave back. Removed.

  Nothing about hunting changed - "Hunt all N" searched
  the right locks the whole time. Only the sentence above
  it was lying.

  (The wording is terse because that label shares its row
  with the Clear picks and Hunt buttons. A longer draft
  pushed "Clear picks" off the edge at 900x560, which
  ui_test caught.)



  The phone's "on Lock Bazaar" link now opens the right
  lock. Tapping a listing under ASSA 500 / Ruko 500 opened
  a Bazaar search with nothing in it - "No matching
  listings were found" - even though the sheet was showing
  nine listings for sale.

  The link format was never the problem; it is the one
  LPU's own belt explorer uses. The ID being handed to it
  was. The catalog holds FIVE ASSA 500 entries, four of
  them named identically and telling apart only by their
  version line:

    e84582aa  ASSA 500 / Ruko 500   graduated spools
    0b82681f  ASSA 500 / Ruko 500   tapered drivers
    b89d9e11  ASSA 500 / Ruko 500   barrel drivers, no
                                    countermilling
    ef221c67  ASSA 500 / Ruko 500   gin drivers + sleeve
    d9e3829f  ASSA 500 / ASSA Flexcore/Flexcore Plus

  Listings are attached to a lock by NAME TOKENS, and
  "ASSA 500" is in all five - so every ASSA 500 listing
  showed under every one of them, the Flexcore entry
  included. The link then used whichever entry you happened
  to be looking at. You were on b89d9e11, which appears
  nowhere in the Bazaar feed. The Bazaar was answering
  honestly.

  The nine listings on that sheet really belong to
  d9e3829f (the Flexcore) and 0b82681f.

  Each listing now links by its OWN lock id, read from the
  share url the seller's post carries. Tap the Flexcore
  listing and you get the Flexcore lock.

  The same id, on the desktop side. _bz_lock_id read a
  field called "id" on each feed row. The live feed's rows
  do not have one - the id survives only inside the row's
  share url - so it returned nothing for every row, and
  bazaar_entries_for_lock_id was dead for every lock.
  Silently, because all three of its callers union a
  name-token match on top of it. It reads the url now.
  Nothing is hidden that was not hidden before; the id
  match only ever added to the name match.

  Still true, and worth knowing: a lock's sheet counts
  every listing whose NAME TOKENS match, so all five ASSA
  500 entries say nine. Say the word if you would rather
  each one counted only its own.

  One test was passing for the wrong reason.
  tests/e2e_phone2.cjs read its fixtures from
  /home/claude/phonepage/ - an absolute path pointing at
  the PARENT of wherever the repo sits. A stale folder of
  that name happened to exist on the build machine, so for
  a long time the suite read a DIFFERENT tree's data and
  passed. On a clean checkout it died, and on Windows it
  could never have run. Fixed, and test_layering now fails
  the build if any suite hard-codes a machine path again.


v8.0.4 (desktop) - 2026-08-29

  FOUR changes aimed at how MUCH Facebook returns, rather
  than at asking it harder. The first night produced 88
  listings; these are the levers that do not cost more
  requests, plus one that costs a few and buys a lot.

  Locks nobody labelled are no longer thrown away. A
  listing whose TITLE has no lock word in it is exactly
  what the photo scrub exists to find - "old brass thing
  from grandpa's shed" - and until now it was binned at
  collection. The seller still picked a CATEGORY when they
  posted it, so that is read too, and a listing filed under
  locks is kept even when the title says nothing. The field
  is found whatever Facebook calls it. A category never
  overrules a junk or jewellery verdict, never rescues a
  diary that merely comes WITH a padlock, and never
  promotes something to the padlock tier - that tier means
  the title said padlock, and it keeps meaning that.

  Sort orders and price bands, but only the real ones.
  Marketplace hands back the top two dozen for whatever
  order it is using, so a different order is a different
  two dozen from the same search. A price band is better
  still: nothing under $25 is also over $25, where two
  sorts overlap. None of these parameters is assumed. A
  probe fetches a control page and one page per candidate,
  keeps only the ones whose results really are different,
  and remembers the answer for a month. Bands are preferred
  over sorts, at most three are used, and a variant takes
  one page - variants and paging are two roads to the same
  depth and doing both multiplies.

  Facebook now runs through the day instead of at 3am. Its
  markets are split into four sweeps at random times
  between 08:00 and 23:00, redrawn every day. Twenty
  requests inside one 20-minute block is a pattern that no
  amount of jitter inside the block can hide; a few
  searches after breakfast and a few after lunch is what a
  person looks like. If the PC was asleep all day, the last
  sweep of the evening catches up whatever was missed, so
  you never silently get nothing. Set fb_spread to false in
  the config file to put Facebook back in the nightly run.

  The requests look like a person browsing. Each one now
  carries a Referer - the Marketplace page actually fetched
  before it - so the trail reads like someone clicking from
  one page to the next rather than twenty searches arriving
  out of nowhere. And each city is asked in its own
  language: Warsaw in Polish, Milan in Italian, not
  everything in American English.

  Traffic: one session per sweep, four sweeps a day. Worst
  case - paging works AND three parameters work - is 168
  page loads across a whole day, about 42 per sweep, under
  a hard ceiling of 200. The monthly probe costs 7 more.


v8.0.4 (desktop) - 2026-08-28 (first cut)

  Facebook Marketplace joined the nightly photo scrub.
  There are a lot of locks there and nobody was looking at
  them. It goes in as TWELVE rows, one per city - New York,
  London, Berlin, Paris, Amsterdam, Milan, Warsaw,
  Stockholm, Copenhagen, Helsinki, Zurich, Sofia - because
  Marketplace search is per-city: the city is in the web
  address, not in the search box. One row per city also
  means each gets its own currency, its own language, and
  its own bad night: Warsaw being refused does not cost you
  New York.

  Each city searches its own PADLOCK word, never the
  generic one. This roster learned that twice already -
  German "Schloss" fills up with castles, Dutch "slot" with
  doors, and one Vinted run came back three-quarters
  handbags. So Milan gets "lucchetto", Warsaw "kłódka",
  Sofia "катинар", and the Italian, Polish and Bulgarian
  words were taught to the sorter first, because a listing
  whose words it does not recognise is thrown away before
  it is ever stored. Polish "zamek" is deliberately not
  used: it means castle too.

  More words, and five pages a search. The first live run
  came back with 88 listings and Ferf's reply was the right
  one: there are more locks on Facebook than anywhere. Two
  reasons it was so thin - one search word per city, and one
  page per word. Both are lifted. Cities now search the
  padlock word AND the plain lock word, except Berlin,
  Zurich, Amsterdam and Warsaw, where the plain word also
  means castle or door and a second word would be guesswork.

  Paging on Facebook is a guess the program is allowed to
  make once. Marketplace scrolls rather than paging, so
  there is no page 2 web address to ask for - but rather
  than assume that, the sweep tries a page parameter, checks
  whether page 2 is actually different from page 1, and if
  it is not, says "no page parameter works - one page per
  search from here" and stops trying for the rest of the
  night. A wrong guess therefore costs two requests, not
  forty. If a parameter does work, each word walks up to
  five pages.

  One refusal no longer ends the night. The first run
  returned eight cities and then nothing, because a single
  403 stopped the whole of Facebook - four cities' worth of
  locks lost to one bad answer. It now takes three refusals.
  And a city that was asked and found nothing now says so,
  instead of looking identical to one that was never asked.

  Facebook is asked through a real browser fingerprint,
  and if that is unavailable the site is skipped rather
  than guessed at. Plain requests get a login page that
  answers "200 OK" with no listings in it - which looks
  exactly like a city that had nothing tonight. There is
  deliberately no fallback: a wrong answer that looks like
  a right one is worse than no answer.

  Sites that share a web address now share a pace and a
  verdict. Every site in the roster used to be a different
  address, so pacing them one at a time was enough.
  Facebook's twelve cities are one address, and the gap
  between two cities was zero. They now wait for each
  other, and if one is refused the rest are not asked
  again that night.

  How much traffic this is: ONE browser session, 23 page
  loads a night if the page guess fails (about 20 minutes),
  or 101 if it works (about 85 minutes). Gaps are randomised
  between 30 and 75 seconds, the city order is randomised,
  and a hard ceiling of 140 requests a run holds even if the
  city or word list grows. Straight about the trade: that is
  more than the app's own Facebook search button allows (18
  an hour), and it went up because you asked for the volume.
  What keeps the shape reasonable is the SPACING - half a
  minute to over a minute between page loads, where a person
  scrolling Marketplace loads a screen every few seconds -
  plus the three-strike rule and the ceiling. There is no
  published limit to sit under: Facebook documents rate
  limits for developer API calls against a token, and this
  is an ordinary logged-out page fetch.

  Note: Marketplace is mostly local pickup. Distant cities
  are there for the photos - seeing that a lock exists is
  worth something even when you cannot buy it. Automated
  collection is against Facebook's terms; the sweep is
  logged-out and there is no account to lose, but it is your
  call - untick the Facebook cities in the scrub chooser and
  nothing there is ever requested.


v8.0.3 (desktop) + phone page v1.9.0 - 2026-08-25

  (8.0.1 and 8.0.2 were prepared but never released, so
  everything below is new since 8.0.0.)

  "Open gallery" opens again. From v8.0.2 it did nothing
  at all - no browser, no error, nothing. That release
  taught the link opener to refuse anything that is not a
  normal web address, so a lock listing could never talk
  the browser into running something local. The gallery is
  a page Lock Hunter writes on your own machine, so it got
  refused along with everything else, and because the
  refusal was not an error nothing was shown to say so.
  There are now two doors: web links still go through the
  strict one, and files Lock Hunter itself wrote open with
  whatever program you normally use for them - so a saved
  spreadsheet lands in Excel instead of a browser tab. If
  an open ever fails now it says so and tells you where
  the file is.

  Results from the browser extension are checked against
  the lock name now. The six sites that answer through the
  Chrome extension were the only ones whose listings went
  into your table WITHOUT being checked against the lock
  you searched for - every other site parses a page, keeps
  the rows whose title names the lock, and throws the rest
  away. So a hunt for "abloy 260" could come back with a
  Cliq Go cylinder and a LOB combination lock sitting under
  it, and Gumtree Australia's default page - the same 32
  listings no matter what you searched - went in whole.
  "Locks only" did not save you from it: that filter asks
  "is this a lock", not "is this THE lock". Both filters
  run now, and the status line tells you what was dropped:
  "Allegro - 64 listing(s) (12 new, 52 didn't match)".

  A site that keeps answering strangely is left alone. A
  batch hunt already drops a site that refuses twice in a
  row. But some sites answer with something that is neither
  a refusal nor a result - Gumtree UK returns a made-up
  "247", Buyee an empty "202" - and those were not on the
  list, so they were asked once per lock for the whole
  hunt. They now get dropped after ten in a row. Ten, not
  two, because a few sites answer a no-results search with
  "404" and one of them alternates: any single real answer
  clears the count, so a site that still works is never
  dropped.

  One-word lock names stop dragging in the world. "Keil" is
  a lock maker; it is also the German word for wedge. One
  hunt came back with 331 wedges, wedge cushions and canvas
  stretchers out of 387 results - every one of them a
  correct match on the word. A name with a model number
  ("Abloy 260") has something to hold on to; a single plain
  word does not, so for those - and only those - the
  listing has to read like a lock as well. This is not the
  "Lock results only" box, which still shows and hides what
  was already collected.

  ...and that rule then went too far, so it now counts
  first. "Maglok" is one plain word too - and it is a word
  in no language at all, so every title carrying it is
  evidence. Titles like "MAGLOK", "Vintage Maglok" and
  "Maglok 3005" were being thrown away for lacking wording
  they had no reason to carry, on a lock you own, without a
  word in the log. Keil and Maglok cannot be told apart by
  the title. What tells them apart is how MANY: an ordinary
  word fills a marketplace's first page, a coined brand name
  returns a handful. So the rule now applies per site and
  only above a flood mark - a few matches are kept, a page
  full are dropped - and when it does drop them the log says
  which site and how many. Keeping some junk is undoable
  with one checkbox; losing a real listing is not.

  Two adapters fixed from the first live site check.
  Maltapark had moved its listing id out of the query
  string and into the path (?adid=123 became
  /item/details/123), so a search page with 73 listings on
  it read as zero. Bazos asked for a relative link and the
  page has none - its cross-category search links straight
  out to the category subdomains (pc.bazos.cz,
  sport.bazos.cz), absolute. Both now read what the page
  actually contains, and neither mistakes a category or
  section link for a listing.

  MAGLOK is what is printed on the box. The listings call it
  something else. The Mercari listing that started all of
  this is titled "Toyo Tetsusen Kogyo Magic Lock DOM-500K" -
  a magnetic knob lock with no keyhole, which is the
  catalogue's Maglok down to the mechanism - and the word
  "maglok" appears nowhere in its text. It is on the box, in
  the photograph. So Mercari was right to say it had no
  matching products, and the matcher was right to reject the
  title. Nothing was broken.

  Teaching it that "Magic Lock" means Maglok was tried, and
  undone the same day. "Magic lock" is a magic trick. eBay
  answered with 120 rows and one search went from 5 results
  to 12 - pocket magic boxes, a wooden puzzle, a gun case, a
  chastity cage - every one a correct match on the words,
  and every one past "Lock results only" too, because "Magic
  Lock Box" contains the word lock. Seven pieces of junk is
  not worth one listing on a Japanese site. The alias is
  gone and the reason is written where the next person will
  find it.

  The phone link shows ONE address. It used to offer the
  numeric one and http://lockhunter.local:8761 side by side,
  with a paragraph explaining that the second silently does
  not work on Android. Two addresses for one thing, one of
  which fails on half the phones, is a choice you should
  never have been asked to make. The numeric address works
  everywhere and is now the only one shown. If you already
  added the lockhunter.local form to your home screen it
  keeps working - the name is still answered, it is just no
  longer offered.

  The results count says less, and the SELECTED LOCK panel
  says more. "0 of 7 stored - 7 hidden by 'Never show
  again'" was correct but it sat beside the word RESULTS and
  pushed the filter row off the right edge of the window.
  The count is a count again; the explanation moved to the
  left-hand panel under "Open Lock Bazaar", where there is
  room for it to wrap, and it names the Locks tab when the
  hidden list is what did it.

  Mercari JP is not broken, and has been taken back off the
  extension. The site check answered the question two rounds
  of guessing could not: it replies in Japanese that there
  are no matching products - to "padlock" and to "Maglok"
  alike. It is answering correctly, so a browser tab per
  lock bought the same empty answer, which is what got
  DoneDeal and Skelbiu removed. The extension is back to
  four sites. Update it in Chrome (chrome://extensions,
  Reload on Lock Hunter Companion).

  Fourteen other sites cannot be read by any parser at all -
  six show a captcha or consent wall and eight draw their
  listings with JavaScript after the page arrives - and the
  report names every one, so putting a site on the extension
  is now a decision with evidence behind it.

  One thing the site check cannot tell you from a single
  search: a site with NO results, that does not say so in
  words the checker knows, looks exactly like a site whose
  page is empty for any other reason. The report says so at
  the bottom. Re-run with a word that has results
  everywhere ("padlock") and anything that answers is fine.

  "0 results" now says why. A search could store listings
  and show none of them, because every display filter is
  reversible and one of them - the right-click "Never show
  again" - has no control anywhere near the results table.
  "0 results" under a log line reading "5 listing(s) stored"
  was a dead end. The count now reads "0 of 5 stored - 5
  hidden by 'Never show again'", naming whichever filter
  did it (the Filter box, Lock results only, older than 6
  months, the price range, the site filter, ships-to-me,
  pickup-only). Clear the hides with the button on the
  Locks tab.

  Safe locks are no longer counted as locks you own. If
  your lpubelts profile has any, Lock Hunter was adding
  them to your owned total - so the header said 670 where
  lpubelts.com said 668. LPU keeps safes on their own
  track, with their own list of models that Lock Hunter
  does not download, so those entries had no name, no belt
  and no page: they could not be shown on the Locks tab,
  did not count towards a belt, were skipped by Compare,
  and could not be searched for. They only moved the
  number. Your owned count now matches lpubelts exactly.
  Nothing to clean up - the next "Update profile" rewrites
  the list and they drop out. The phone page does the same.

  DoneDeal and Skelbiu are gone. They returned nothing at
  all on every search of a recent 56-lock hunt - refused
  outright when asked directly, and empty through the
  browser extension, which was their only other route. That
  is one wasted request and one wasted browser tab per lock
  each. The search now covers 46 marketplaces. Skelbiu stays
  in the nightly photo scrub, which reads it a different way
  and still gets pages back.

  Mercari JP was added to the extension, for the opposite
  reason. It is not refusing us: it answers HTTP 200 on
  every search, and no reader gets a single row out of it -
  56 locks across two hunts, no exceptions. A site that is
  up and talking but unreadable is exactly what a real
  browser fixes, whatever the cause turns out to be. The
  extension now covers five sites (Leboncoin, Etsy, Allegro,
  Gumtree AU, Mercari JP), still capped at 25 locks a hunt,
  so it opens fewer tabs than the six it started with.
  Update the extension in Chrome to pick this up - it needs
  a new site permission and will not read Mercari without
  it (chrome://extensions, Reload on Lock Hunter Companion).

  When a walled site comes back empty it now says why.
  "0 listing(s)" is also what a genuinely empty search
  looks like, so there was no way to tell a site that had
  changed its layout from one that was refusing us. The log
  now adds what the page held: "0 listing(s) - page had 412
  links, 9k chars" points at a layout change, while a short
  page or "sign-in/consent wording" points at a block.

  The browser extension stops when Lock Hunter does. A
  batch hunt hands the extension up to a hundred pages to
  open (25 locks across its four sites), which takes longer
  than the hunt itself. Nothing ever told it to stop: if
  you closed Lock Hunter, it carried on opening tabs for
  another quarter of an hour, and starting a second hunt
  left the first one running as well. It now checks, in
  between tabs, that the program is still there and still
  wants that hunt - and stops the moment either is untrue.
  UPDATE THE EXTENSION for this one: Chrome → Extensions →
  Reload on Lock Hunter Companion (it becomes 1.0.1).

  "Open log" was broken the same way as the gallery and is
  fixed too. It
  hands over a plain Windows file path rather than a web
  address, so the same rule refused it and the button did
  nothing. Every place in the program that opens something
  has now been checked one by one - there are eighteen,
  six of them open a file rather than a web page, and all
  six go through the file opener now. A test walks that
  list on every run and fails the build if a new one ever
  points the wrong way.

  The same click was also quietly throwing away your
  finds. Opening the gallery marks it "seen", which is
  what lets the next scrub clear out the old photos - and
  it was marking it seen even when nothing had opened. So
  a night's finds could be deleted by the next run without
  anyone ever having looked at them. It only counts as
  seen now if the gallery actually opened. The same
  problem affected "Open the file now?" after an export on
  Mac and Linux; that is fixed too.

  Compare can now show you everything a collector owns
  that you do not - not just the overlap with your wish
  list. "Show:" above the table picks between the two:
    - Their locks on my wishlist - the trade view, and
      what Compare has always done.
    - Their locks I don't own - the whole of their
      collection minus yours, whether or not you had
      thought to wishlist it. Useful for browsing a big
      collector for things you did not know existed.
  Locks you already own never appear in either. The second
  group - locks YOU own that are on THEIR wish list - is
  the same in both, because that is your half of a trade.
  Switching between the two is instant and does not read
  their profile again: both views come out of the one
  answer Compare already has, so you can flip back and
  forth as often as you like without another request to
  LPU. Your choice is remembered, and Export gives you
  whatever you are looking at, with a new "On my wishlist"
  column so the wider list still tells you which ones you
  actually wanted. The phone's Compare has the same two
  buttons and behaves the same way.

  The phone stopped hiding the profile box. On a phone
  paired to your PC, the first-run card opened and then
  shut itself about three-quarters of a second later - the
  moment the PC answered and your collection loaded - so
  there was no time to type a profile link into it. Using
  "Clear local data" to start over hit the same wall: the
  address still carries the pairing code, so the phone
  re-paired on reload and the card closed again. The card
  now says what it loaded and waits for you: "Continue"
  keeps the profile your PC uses, or you can paste a
  different one. On the Collection tab, "use a different
  profile" is a proper button instead of a line of small
  print. Reported on Android; it happened on iPhone too -
  a phone that already has a profile never sees the card
  at all, which is why an iPhone set up months ago never
  ran into it.

  Wishlist and priority hunts now look past page one.
  Marketplace search pages are sorted by relevance or how
  recently something was listed - not by how interesting it
  is to a collector - so on a busy site the lock you want
  can sit on page three. Lock Hunter only ever asked for
  page one, so those listings were not missed, they were
  never requested. A hunt now walks up to three pages on
  Tradera, Blocket, Tori.fi, Finn.no, DBA.dk and Vinted,
  and stops the moment a page adds nothing new. A single
  search is unchanged - one page, same speed as before -
  because that is the search you sit and wait for.

  The six sites were not guessed. Each one uses the page
  address the nightly photo sweep has been walking for
  months, and Lock Hunter checks its own work: if a page
  comes back with the same listings as the one before it,
  that site is left on one page for the rest of the run.

  Lock Hunter asks other people's servers for a lot less.
  A code review measured what a 250-lock hunt actually
  sends when sites are unhappy, and the numbers were bad.
  If a site answered "503 - too busy", Lock Hunter treated
  that as a bot wall, immediately retried on a second
  connection, and never stopped asking for the rest of the
  hunt: 27,750 requests in the worst case. It now takes a
  503 at its word - one request, and that site is set aside
  for the rest of the batch. eBay was exempt from that rule
  entirely and is not any more. A hunt started from your
  phone never applied the rule at all, and now does, with a
  400-lock ceiling so one tap cannot start a five-figure
  sweep with the screen off. If the Lock Bazaar feed is
  down, it is asked once and the answer remembered, instead
  of being asked again for every lock. And the LPU catalogue
  - 2.6 MB, downloaded at every single launch - is now
  fetched only when it has actually changed.

  Two things a hostile listing could do, it cannot now.
  A Lock Bazaar seller writes their own link, and Bazaar
  rows skip the usual link check and sort to the top of your
  results. A link that was not an ordinary web address -
  something pointing at a file on your PC or a network share
  - is now refused before it is ever stored, and refused
  again if anything tries to open it. Separately, a listing
  title starting with "=" was being written into exported
  spreadsheets as a live formula; exports now escape it.

  "Clear all" really does clear everything. Listings you had
  dismissed with "never show again" survived a reset and
  went on quietly filtering your searches - which looked
  exactly like a search finding nothing. The photo-scrub
  table survived too. Both are cleared now.

  "Clear local data" on the phone now un-pairs it. It wiped
  your collection and caches but left the pairing token, so
  a phone you had wiped could still search your PC, read
  your collection and hide listings on it.

  The Chrome extension bridge no longer answers every web
  page. It replied to any origin that asked, which let any
  site you happened to be visiting see that you run Lock
  Hunter. Only the extension gets an answer now.

  The phone page works on Android as well as iPhone. It
  always did - nothing in it was iPhone-only - but every
  instruction said "iPhone" and "Safari", so Android owners
  had no reason to think so. The setup window and the guides
  now name both, with each one's Add-to-Home-Screen step. One
  real difference: the lockhunter.local shortcut only works
  on iPhone, because Android has no built-in way to look that
  name up. Android should use the numeric address, which the
  setup window has always shown next to it.

  The Lock Bazaar feed is now read from its published
  address and nothing else. If that address ever stopped
  answering, Lock Hunter used to go looking for a new one by
  downloading lpulocks.com and reading through the site's
  own program files - about twenty extra requests aimed at a
  community-run site at the exact moment it was already
  struggling. An LPU moderator reviewing the code pointed
  out that the address should simply be fixed, and confirmed
  it is. If the feed does not answer now, Lock Hunter says
  so and carries on without it.

  The program was reorganised. Everything it does now
  lives in the lockhunter\ folder next to lock_hunter.py,
  which keeps the window and the start-up. Nothing about
  using Lock Hunter changes, and your saved locks, wish
  list, settings and API key are untouched - they live in
  your user folder, not in the program. Two things to know:
  extract the WHOLE zip, not just the .py file, and if you
  build the .exe yourself, run the build from the folder
  that has both. Both build scripts now refuse to start
  without the folder and check the program loads before
  spending two minutes building it, so a half-extracted
  copy says so instead of producing an .exe that will not
  open. The major version number changed because the
  program's shape did, not because the features did.

  The Lock Bazaar feed is now read from its published
  address and nowhere else. It used to keep three spare
  addresses behind that one and, if all four failed, go
  and read the Lock Bazaar website's own program files
  to work out where the data had moved to - about
  twenty extra requests aimed at a community-run site,
  from every copy of Lock Hunter, at the exact moment
  that site was already struggling. An LPU moderator
  reviewing the code pointed at it, and has since
  confirmed the address is fixed. If the feed ever does
  go quiet, Lock Hunter now says so and carries on
  without the Bazaar results instead of going looking.

  Two things a live 185-lock batch hunt turned up.
  * Njuskalo (Croatia) was never actually searching.
    Lock Hunter was asking the site's front page with the
    search word tacked on, which Njuskalo ignores - so it
    answered every single search with the same 43 promoted
    ads, and none of them ever matched. It now uses the
    site's real search page.
  * Sites that block us no longer slow the whole run down.
    A dozen marketplaces refuse Lock Hunter outright, and
    a batch hunt was politely asking each of them again for
    every lock in the list - 185 times each, every one of
    them costing a connection and a timeout. Now, when a
    site refuses twice in a row, it is dropped for the rest
    of THAT batch and the log says which ones and how many
    lookups it saved. A single search still tries every
    site, so nothing is hidden from you permanently, and a
    site that simply has nothing this time is never
    dropped - only ones actively turning us away.

  Two search faults found in a live batch hunt.
  * Brand nicknames were being matched INSIDE other words.
    "Dekaba Guard" contains the letters k-a-b-a, so Lock
    Hunter helpfully searched for "dedormakaba guard"; the
    two-letter Zeiss Ikon nickname turned "Zieher 5" into
    "zeisseher 5". A nickname now only counts when it stands
    on its own. The real swaps (Kaba to dormakaba, CAWI to
    Wittkopp, S&G to Sargent & Greenleaf) are unchanged, and
    when a brand has more spellings than there is room for,
    the full ones are kept instead of the initials.
  * eBay never returns an empty page. When it has nothing for
    your lock it fills the page with OTHER items under a
    "0 results - here are some suggestions" banner, and Lock
    Hunter was reading all 120 of them as if they were finds.
    Harmless for a lock with a distinctive name; for a lock
    called "Bond" or "Eclipse" it was most of what you saw.
    Those suggestion grids are now ignored. Real results on a
    page that has some are still kept.

v7.0.3 (desktop) + phone page v1.9.0 - 2026-08-19

  Your member id, three ways - and the phone stops asking
  for something it already has.
  * The profile box now takes ANY of three things: your
    lpubelts.com profile link, the profile service address
    (the one with ?token=...&id=... in it), or just your
    member id on its own. Before, only the first worked -
    pasting the service address, which is the very address
    Lock Hunter builds for you, came back "that doesn't look
    like an LPU profile link" without ever asking LPU. This
    applies to the desktop connect dialog, the desktop
    Compare box and the phone.
  * Whatever you paste is stored as one tidy link, so the
    "open profile" tap always works.
  * On the phone, when it is linked to this PC, the profile
    box is gone: the card simply says which profile it is
    using and offers Refresh. A "use a different profile"
    link is there if this phone should follow a different
    member than the PC - and "use my PC's profile" puts it
    back. A profile you chose on the phone still survives
    every reconnect, exactly as before.
  * If the desktop later connects a different member, a
    phone that was only following the PC now follows it
    there instead of quietly staying on the old one.
  * Your phone pairing code is refused if you paste it into
    the profile box by mistake, rather than being sent to
    LPU.
  * Names with an "&" in them no longer cut the Owners
    profile links short.

v7.0.2 (desktop) + phone page v1.8.5 - 2026-08-19

  The phone's collection comes from your LPU profile link,
  and THIS PC does the read.
  * A browser is only allowed to read another site's service
    if that site sends a cross-origin header, and LPU's does
    not - so the phone cannot ask LPU's profile service
    itself. (Nothing is wrong with the link or the token: the
    same address opened in the phone's browser answers. A *page* asking is
    what the browser blocks.) Lock Hunter has no such
    restriction, so the phone hands this PC the member id from
    your link and the PC does the read, through the endpoint
    it already used for Compare.
  * "Update profile" on the phone always asks LPU afresh. This
    PC keeps a ten-minute cache for Compare; your own
    collection skips it, so a lock you added on lpubelts.com a
    moment ago shows up. The quiet sync that runs when the
    phone connects may still use it.
  * The two kinds of failure are told apart: this PC failing
    to REACH LPU is not the same as LPU saying "no such
    profile", and only the second stops the sync - the first
    tries the other routes. Whatever LPU says reaches the
    phone in LPU's own words; this PC's raw connection errors
    (which contain the service URL and the token) do not.
  * The hosted GitHub Pages copy still tries the direct read,
    so it will start working on its own if LPU ever allows it.
    Until then it says exactly that instead of failing
    silently.

v7.0.2 (desktop) + phone page v1.8.4 - 2026-08-19

  Phone page only; the desktop was unchanged in this one.
  * YOUR COLLECTION NOW COMES FROM YOUR PROFILE LINK. Paste
    your lpubelts.com profile link on the phone and it loads
    your owned locks and wishlist itself - one request to
    LPU's profile service with Lock Hunter's own service
    token, the same call this app makes, so LPU's database is
    still never touched. It works with the PC switched off,
    and it works on the hosted GitHub Pages copy, which until
    now could not sync a collection at all and just told you
    to open the copy your PC serves.
  * THE LINK BOX NO LONGER DISAPPEARS. It used to exist only
    until the first sync - after that the card showed a count
    and an Update button, so anyone who left the page to go
    and copy their profile link came back to find nowhere to
    put it. It is now always on the phone's Collection tab,
    prefilled with the link in use, and a half-typed link
    survives a background redraw.
  * A paired phone still syncs by itself on connect, using the
    link this PC has if the phone hasn't been given one - and
    a profile chosen on the phone is no longer replaced by the
    PC's at the next connect.
  * Guardrails: LPU answering "no such profile", "that's a
    different member" or "refused" is reported as that, and
    the PC's saved collection is only used when the LPU call
    did not get through AND the PC holds the same member, so
    one member's locks can never be saved under another's. A
    background sync that comes back empty keeps what is saved
    (the same rule the desktop uses); an explicit Update
    applies it. The call is bounded at 20 seconds, body
    included.
  * Live search, Compare and "Never show again" still need the
    PC, and the phone says so.

v7.0.2 (desktop) + phone page v1.8.3 - 2026-08-18 - bug update
  Nineteen items from the v7 code review, plus one small
  addition to the Search box.

  The second round (phone page v1.8.3):
  * Phone, live results: the PC now sends only the rows you
    have not seen yet instead of re-sending the whole table
    every second, and the page appends them. A 40-lock batch
    used to re-download hundreds of rows a second and reset
    your scroll position with it; now it stays where you put
    it and the phone stops warming up in your hand. A search
    started the moment the previous one finished (or while the
    phone was waking up) can no longer end up showing the
    PREVIOUS search's listings; the results list is cleared
    only once the PC has accepted the new hunt, so a "already
    running" answer no longer blanks the one you are watching.
  * Phone, after a batch hunt: ticking "Locks only" keeps the
    results grouped BY LOCK (it used to silently regroup them
    by site), and if it hides everything the screen now says
    so instead of "Nothing yet…". "Newest first" really uses
    the listing date now, inside each group - only a couple of
    the 46 marketplaces publish one, so sorting the whole list
    by it would push a months-old ad from those sites above
    everything found today, and above the Lock Bazaar. Groups
    stay in the PC's order; undated listings keep it too.
  * Phone: the pairing code in the address is no longer wiped
    from it, so a page you add to your Home screen opens
    already paired - before, the icon started asking for the
    code again. If that saved code later stops working (the
    PC's settings were reset, you re-pointed the phone at
    another PC), the page remembers that it was refused and
    stops overwriting the working one you typed in. Leftover
    bookkeeping from the old Bazaar snapshot is gone (and
    cleared from the phone's storage).
  * Batch and wishlist hunts: the confirmation now tells you
    what will actually happen - if "Lock results only" is
    unticked it says the run shows EVERY matching listing,
    instead of promising "locks only" either way. A hunt
    limited to a belt now limits its Lock Bazaar step to that
    belt too (it searched all belts there before).
  * Titles that arrive HTML-escaped read normally again:
    "Las &amp; nycklar" shows as "Las & nycklar", &quot; and
    &#039; likewise - in results, the photo-scrub page and
    anywhere a title is shown.
  * Settings: "Show USD estimate" is remembered between runs
    like every other checkbox (it reset to on each start).
  * The hidden Owners screen no longer reads its cache file
    or re-indexes its lock list at startup or after each LPU
    sync - it only wakes up if you open it. Slightly faster
    start, one less file touched.
  * NEW: locks you added by hand ("+ Add lock") are offered
    in the Search box's suggestions, marked "your own entry",
    so you no longer have to retype them exactly.
  * The phone guide no longer claims browsing and Collection
    "keep working" with the PC switched off - the page the PC
    serves cannot even load then; what survives is a tab you
    already had open, and the GitHub Pages copy of the page.
    The photo-scrub guide marks Skelbiu as bot-walled.

  The first round (eleven items, no new features):
  * Walled-site results (Chrome extension) no longer vanish
    at "Search done": a single search's end-of-search table
    swap now removes only rows OLDER than that search, so the
    extension's rows for it stay (they usually arrive before
    the sweep finishes).
  * Relaunching while a copy has sat in the tray for a day can
    no longer damage that copy: the leftover-temp-folder sweep
    runs only in the copy that won the single-instance lock,
    and only deletes a folder it could first RENAME (in-use
    folders refuse). Before, a second launch could strip the
    running copy's certificate bundle and every HTTPS call
    failed until a restart.
  * Matching: accented catalog names (Burg Waechter, Semag,
    Deny, Borkey, Bruder Mannesmann, Supersurete, Metal, Keso
    8000...) now match plain-ASCII titles and the Bazaar feed
    (they matched only the exact accented spelling before);
    and a model number or brand must stand on its own - "ASSA
    600" no longer matches "ASSA Twin 6000", "Yale 500" not
    "Yale 5000", "ABUS 65/40" not "165/40", "Titan" not
    "Titanium", "DOM" not "random". Compact spellings
    ("Masterlock 150", "abus8345", "RUKO600") and plurals
    still match. New aliases: Burg-Waechter/Burgwaechter,
    AssaAbloy.
  * Photo scrub: thumbnails are downloaded BEFORE the page's
    rows are written, in one short transaction - a search,
    "Never show again", a hunt or the phone no longer wait
    30 s and fail "database is locked" while a scrub runs.
    Also: the "ran today" stamp is set when a run STARTS (a
    late-evening nightly whose run crossed midnight used to
    fire only every other night); one site's error no longer
    ends the whole sweep (recorded per site, the rest run;
    prune + gallery always happen); no second worker if the
    nightly fires while the site chooser is open; a photo
    that can't be decoded is not stored as a broken thumbnail;
    the DST spring-forward night fires at the next existing
    time instead of being skipped.
  * AI web search: an AI failure (bad key, rate limit,
    timeout, odd answer) no longer throws away the free eBay
    + marketplace results - they are stored, the status says
    "AI search failed - free results only". A stray value in
    the model's list is dropped instead of failing the search.
  * Phone: prices are converted with the SITE's currency like
    the desktop ("$45" on Gumtree AU is AUD, "¥" on Taobao is
    CNY, "kr" on Tradera is SEK) - USD estimates, the price
    filter and the deal tick were wrong or missing for those;
    the USD line shows unless the price really is USD.
  * Marketplace parsers: a "/" inside a search term ("ABUS
    83/45") is percent-encoded on Ricardo, Buyee, OLX and
    Mercado Libre instead of splitting the URL path;
    Marktplaats/2dehands read their structured results again
    (the JSON block was mis-located whenever another script
    came first); Kleinanzeigen prices read past the price
    wrapper; DBA/Tori/Finn/Blocket accept "1.200 kr." and use
    a card-wide price scan as fallback; a Leboncoin bot wall
    that answers HTTP 200 now counts as a failure (fallback
    GET runs, session re-warmed); the lock-word filter learned
    Nordic/Dutch/Czech/Slovak/Polish/Finnish/Estonian/
    Hungarian/Turkish compounds and plurals (dorrlas, lashus,
    laskista, insteekslot, deurslot, bezpecnostni vlozka,
    klodki, lukot, avaimet, kilitler...).
  * Settings...: opens once (a second click raises it); the
    AI-key line updates after you enter a key; the AI blurb
    says single-lock searches (hunts never use it); the grab
    comes back to Settings after a nested dialog so the main
    X can't hide the app under it; a pasted key that doesn't
    start with sk-ant- is confirmed before saving; the key
    guide names the real buttons.
  * Packaging: package_release.bat now zips the exe WITH the
    guides, LICENSE and the chrome-extension folder and prints
    the exe's SHA-256; Install LockHunter.bat bundles
    curl_cffi like Build EXE.bat; Build EXE.bat's Python
    fallback survives paths with spaces; the .bat files are
    CRLF; the docs and the walled-sites setup dialog say where
    the extension folder comes from.

v7.0.1 (desktop) - 2026-08-17 - no more personal API key
  * Connecting to LPU is one step again: paste your
    lpubelts.com profile link. Lock Hunter pulls your member
    id out of it and reads your Owned/Wishlist from LPU's
    profile service with Lock Hunter's OWN service token -
    the "get your personal API key at lpulocks.com" step is
    gone, and a key saved by v6.2.7-v6.2.11 is forgotten on
    the first start.
  * Compare uses the same service call for the other member
    (from the link you paste), so nothing in Lock Hunter reads
    LPU's database any more - and every line of code that once
    did (the readers, the anonymous sign-in, the Firebase
    config, the policy switches) has been DELETED from the
    program, desktop and phone page alike (about 930 lines
    between the two). The hidden Owners screen code stays, its
    data loader retired.
  * Settings... section is now "LPU profile" (which profile
    is connected + Connect/Change...); "Remove key" and "Get
    my key..." are gone with the key.
  * If the profile service is unreachable (or not live yet),
    imports say so and the startup refresh skips - nothing
    falls back to the database.
  * Phone page v1.8.1: the same clean-out - its unreachable
    Owners view, the leaderboard feed and the direct-database
    helpers are gone from the page (they were already switched
    off since v1.7.0).

v6.2.11 (desktop) + phone page v1.8.0 - 2026-08-17
  * Startup: a second launch during the first seconds of
    startup no longer opens a duplicate copy; a different
    version already running is now named in a message with
    the way to switch.
  * Tray: no more ghost icons after Exit or a crash; the X is
    refused (beep) while one of the app's own dialogs is
    open; the icon is always double-checked with the shell
    before the window hides.
  * Profile: an EMPTY LPU collection is no longer treated as
    an error (new members can connect); a refused API key is
    reported once per session instead of vanishing from the
    status bar; two imports can never overlap; the connect
    dialog is asked once per version, not every launch;
    Settings... "LPU profile & API key" said it was also
    where you change the profile link, and gained "Remove
    key" (both superseded by v7.0.1's link-only flow).
  * Compare: the same member is not re-read from LPU within
    10 minutes; the phone can run one compare at a time.
  * Phone page: pairing box inside the first-run card and
    clear messages before pairing (a rejected code is called
    that); every call to the PC has a timeout, and a lost link
    reconnects by itself when you sync or compare again; a
    search whose job the PC no longer has stops polling at
    once ("was Lock Hunter restarted?"); the Compare heading
    is HTML-escaped; the web (GitHub Pages) copy says up front
    what it cannot do instead of failing; stale Owners data is
    deleted from the phone; the PC now reports a failed
    collection read as such.
  * This README rewritten from the code; the other guides
    corrected (Settings lives on the Search tab; the phone
    runs the same 46-site sweep as the desktop; Vinted scrub
    uses "hänglås" only; the extension is set up in
    Settings...; first-run and tray notes in HOW-TO-INSTALL).

v6.2.8 - v6.2.10 (recap)
  * LPU database policy: no more direct database reads for
    your own profile - LPU's profile service + your personal
    API key (Connect dialog, lpulocks.com -> Import); Owners
    tab retired; the phone's collection and Compare go
    through the PC; Compare reads other members from their
    public link (one read, no key). Tray icon from launch;
    single instance.

Happy hunting!

- - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
Still reading? Good. The first five people who read this
README and tag me in Discord with "@Ferf Lockhunter is
bananas! B-A-N-A-N-A-S!" get a free mystery lock.
