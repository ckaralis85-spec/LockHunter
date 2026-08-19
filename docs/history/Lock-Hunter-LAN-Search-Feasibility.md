# Lock Hunter — LAN Phone-Search Feasibility Report

*You asked for a deep dive to confirm every assumption behind the LAN option before any
design or code. Done 2026-08-12, three ways: platform research with quoted primary
sources (Apple documentation, WebKit release notes, Microsoft Learn), verification
against the actual `lock_hunter.py` v6.1.1 code, and live tests — the real bridge server
code bound to a LAN-style address, and the real phone page booted from a genuine
insecure HTTP origin in a mobile-sized browser. Nothing below is guessed; anything I
could not prove from here is explicitly listed as an on-device check with exact steps.*

## Verdict: GO — no blockers found

Every load-bearing assumption checked out. Five small items can only be confirmed on
your actual iPhone/PC/router (about 10 minutes total, listed at the end), and the design
includes a built-in self-test so any of them failing is visible instead of silent.

---

## 1. iPhone side — verified against Apple's own documentation

**HTTP pages from a LAN address load fine in current iOS Safari.** Safari 18.2+ prefers
HTTPS but Apple's release notes state it "added support for automatic fallback to HTTP
if an HTTPS connection or request fails," and typed `http://` addresses aren't upgraded
at all. You'll see a "Not Secure" label in the address bar — cosmetic. (Safari 18.2
release notes; WebKit blog; unchanged through Safari 26.6.)

**No local-network permission stands in the way.** This was my biggest worry — Apple
has been tightening local-network access — but Apple's own technote TN3179 settles it,
verbatim: *"Traffic originating from WKWebView, SFSafariViewController, and Safari
doesn't require local network access."* The permission prompts apply to native apps,
not Safari pages. A 2025 Apple forums thread confirms it in practice (Safari reached a
LAN HTTP server while a native app was blocked).

**Add to Home Screen works for any site — including HTTP.** iOS 26 release notes:
"Added support for any website to become a web app on iOS or iPadOS," standalone by
default. On older iOS the page's existing `apple-mobile-web-app-capable` meta tag does
it. No HTTPS requirement is documented anywhere for iOS home-screen apps.

**Saved data persists.** localStorage has no HTTPS requirement, and WebKit's current
tracking-prevention documentation states home-screen web apps are "exempt from ITP's
7-day cap on all script-writeable storage" — with no scheme qualifier.

**`.local` names resolve on iPhones by design** (Bonjour/mDNS is Apple's own tech), and
**iCloud Private Relay explicitly excludes local-subnet traffic** (Apple's Private Relay
overview: it "will not attempt to proxy traffic that the device knows is specific to the
local network").

**The page itself is HTTP-safe — live-tested.** I booted the real v1.1.1 page from a
genuine insecure origin (`isSecureContext: false`) in a phone-sized browser: full boot,
all 943 catalog rows, onboarding taps, localStorage — zero errors. A code sweep confirms
the page uses no HTTPS-only browser APIs (no service worker, clipboard, web-crypto,
share, notifications). And the page's outbound feeds still work from an HTTP origin: an
HTTPS fetch from an HTTP page is not "mixed content" (that rule only blocks the reverse),
and GitHub's raw CDN was live-verified to answer CORS `*` to a LAN-style HTTP origin.

## 2. Windows side — verified against Microsoft documentation

**The firewall behavior is documented and manageable.** First time the app listens on
the LAN, Windows shows its per-program "Allow access" prompt. Two traps are documented
by Microsoft: clicking Cancel creates *persistent silent block rules*, and the allow is
per network profile (an allow on Private does nothing on a network Windows classified
as Public). The design mitigates both: a connectivity self-test in the desktop UI that
detects the blocked state and shows exactly how to fix it.

**`.local` naming: likely, with a built-in fallback.** Windows 10/11 ships an mDNS
responder (on by default — Microsoft's own hardening guidance tells admins how to turn
it *off*, and a Windows 11 24H2 test box was shown answering for its name), but
Microsoft never documents the answering side, so I won't rely on it. The design
sidesteps it entirely: the desktop app advertises its own name (e.g. `lockhunter.local`)
via its own mDNS announcer, and always shows the numeric address plus a QR code — the
zero-dependency path.

**Serving basics verified.** Bind IPv4, advertise the IPv4 record, one port — avoids
the one IPv6 edge case found in research. Third-party antivirus firewalls (Norton/McAfee)
replace Windows Firewall and would need their own allow — documented in setup help.

## 3. Desktop code — verified against the actual v6.1.1 source

**The server pattern already exists and works on a LAN bind — live-tested.** The
extension bridge (`_WalledBridge`) is a token-gated, threaded HTTP server with
constant-time auth, CORS headers, port fallback, and clean shutdown. I extracted the
real class, bound it to a non-loopback address, and exercised it: bad token → 401, good
token → 200 JSON, POST accepted, clean stop. The new phone server is this proven
pattern on a new port — the loopback-only extension bridge stays untouched.

**The search machinery is fully callable without the GUI.** The desktop's own search
worker decomposes into module-level functions taking a status callback: catalog query
expansion (`_search_terms`), origin steering (`_origin_for_lock`), the Bazaar feed
(`search_bazaar_direct`), eBay (`search_ebay_api` + `search_ebay_direct`), and — the
piece that makes "eBay + top marketplaces" a one-call story — 
`run_extra_marketplace_probes`, a single function bundling 34 no-key marketplace probes
(Catawiki, Leboncoin, Kleinanzeigen, Marktplaats, Tradera, Finn.no, DBA.dk, Yahoo JP…)
with per-site failure isolation and URL dedup. A phone search = exactly the desktop's
free-search path minus AI/Facebook, run in a server thread.

**Thread safety is by design, not hope.** The database layer opens a fresh connection
per call with WAL journaling and a 30s busy timeout — the code's own comment: "WAL +
busy timeout let the background sync/import threads and the UI touch the database
concurrently." Phone-triggered searches run read-only against it.

**Bonus verified:** the desktop already stores your LPU profile URL *and* uid in its
config — so the PC-served copy of the phone page can arrive with your profile pre-filled.
The one iPhone-side caveat that stands: the home-screen copy's storage is separate from
Safari's and from the GitHub Pages icon (per-origin rule), which is exactly the
two-icon trade-off you accepted.

## 4. What can only be confirmed on your devices (~10 minutes, during rollout)

1. **Add to Home Screen on the HTTP LAN address** shows standalone (no Safari bars) —
   2 minutes. Apple documents "any website"; the specific HTTP+LAN combo just isn't
   explicitly written anywhere.
2. **The Windows firewall prompt** appears and you click Allow with "Private networks"
   checked — the desktop self-test screen will confirm reachability either way.
3. **Your router doesn't isolate Wi-Fi clients** (some mesh/guest networks block
   phone↔PC). The self-test detects this immediately.
4. **`lockhunter.local` resolves from the iPhone** — and if not, the numeric-IP/QR path
   works regardless.
5. **Your LPU profile sync from the HTTP origin** (Firestore CORS from an insecure
   origin — GitHub's CDN verified live; Google's endpoint almost certainly identical
   but my sandbox's network can't reach it to prove).

None of these is a design risk: each has a built-in fallback or is detected by the
self-test rather than failing silently.

## 5. What the design will be (pending your go)

Desktop **6.2.0**: a second, LAN-facing server (new port, own pairing token, the proven
bridge pattern) that (a) serves the phone page itself, pre-provisioned with your profile
and the pairing token, (b) exposes `POST /api/search` + `GET /api/status` running the
eBay + top-marketplaces pipeline in a worker thread, (c) advertises `lockhunter.local`,
and (d) a small "Phone link" settings panel: on/off, QR code with the exact address,
and the connectivity self-test. Phone **1.2.0**: when served from the PC (it detects
its own origin), a Search tab appears — type a lock name or search any lock from its
detail sheet, results stream in with title/price/site/link grouped like the desktop
results table. The GitHub Pages copy is unchanged except it hides the Search tab.

*Full source list: Safari 18.2/26.0 release notes, WebKit blog (18.2 features, WWDC25,
tracking prevention), Apple TN3179, Apple support 101903/102229/102279, Apple Private
Relay overview, Apple Developer Forums 788044/811690, MDN (localStorage, secure
contexts, PWA install), Microsoft Learn (firewall rules/profiles, dual-stack sockets),
Microsoft "mDNS in the Enterprise," Python http.server docs, and lock_hunter.py v6.1.1
lines cited throughout the session record.*
