# Lock Hunter — Phone Live Search (desktop v6.2.0 + phone v1.2.0)

Search eBay + top marketplaces from your iPhone, on your home Wi-Fi, through your PC.
The phone page is already inside the v6.2.0 zip, so there's nothing to copy or wire up
by hand.

## Roll it out — 2 steps

**1) Update Lock Hunter on your PC.**
Use `LockHunterv6.2.0.zip` exactly like you used the last one: extract it and run
`Install LockHunter.bat` (or, if you publish releases, build/attach the `.exe` as usual).
The phone page (`lockhunter_phone.html`) is included in the zip and is bundled into the
`.exe` automatically — you don't place any file anywhere.

**2) Turn on Phone link.**
Open Lock Hunter → in the **Search a lock** area tick
**"Phone link — live search from my phone on this Wi-Fi."**
- The first time, Windows may ask to **Allow access** — tick **Private networks** and Allow.
- A setup window opens with the **address** to open on your phone, a **pairing code**, and
  a **Test connection** button.

That's the whole PC side. (Your existing GitHub Pages app is a *separate* thing — see the
note at the bottom. You do **not** need to touch it to use phone search.)

## On your iPhone — one time

1. On the **same Wi-Fi** as the PC, open **Safari** and go to the **address** the setup
   window shows (e.g. `http://192.168.1.20:8761`). The numeric address always works; the
   `lockhunter.local` name works too if your network supports it.
2. **Share → Add to Home Screen** so it opens like an app.
3. Open it, tap the new **Search** tab, and if asked, paste the **pairing code** once and
   tap **Connect**. It's remembered after that. Your profile even arrives pre-filled from
   the PC.
4. Type a lock, or open any lock and tap **Search live**. Your PC runs the search and the
   results come back grouped by site, with links.

## Good to know

- **The PC must be on and running Lock Hunter** for search — that's the design. When it's
  off, the Search tab just says it can't reach your PC; everything else (browse, collection,
  compare, owners) keeps working.
- **Private to your Wi-Fi.** The server listens only on your home network and the pairing
  code keeps other devices out. Nothing goes through any third party.
- **This is its own home-screen icon** (served from your PC) with its own saved profile —
  the trade-off you chose for keeping it all local.
- **Scope:** the same **free** search the desktop runs (eBay + ~34 marketplaces + the Lock
  Bazaar) — no AI, no Facebook. Roughly a minute per lock.
- **Turn it off** any time by unticking the box; the server stops.

## If Search says it can't reach your PC

1. Same Wi-Fi on both? (Not a "guest" network — some routers isolate guest devices.)
2. In the setup window, click **Test connection** — green ✓ means the PC side is fine and
   it's a phone/router issue; a ✗ usually means the Windows Firewall prompt was missed
   (allow Lock Hunter on **Private** networks).
3. Try the **numeric** address instead of the `.local` name.

## Optional: your GitHub Pages app

Your existing hosted app (the `https://…github.io/…` icon) is separate and unchanged. You
can upload the new `index.html` (v1.2.0) there to keep both copies on the same version —
it makes **no visible change** on GitHub Pages (live search only runs on the PC-served
copy, over http). Purely optional; skip it if you like.

*Built and verified 2026-08-12: desktop server core, mDNS wire-format, and the full
phone↔PC pairing/search flow tested against the real code. The on-device items — the
firewall click, the `.local` name, and the home-screen save — are what the setup window's
Test button is there to confirm.*
