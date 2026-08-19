# Lock Hunter — Roadmap v6 (2026-08-05, written against 6.0.1)

*Everything in here was verified against the 6.0.1 source and your real
field data (the Jul 31–Aug 3 log, the coverage-gap analysis, two rounds of
search-term review). Statuses of old roadmap items were checked by grep, not
memory.*

---

## 1. What shipped since Roadmap v5 (v5.1.1 → 6.0.1)

- **5.1.2** — export carries the photo URLs (feeds Lock Lister), _MEI
  temp-dir fix, desktop-shortcut fix, priority hunts sweep the whole view,
  custom "Not on LPU?" priorities, 31 audit fixes.
- **5.1.3** — "Never show again" (right-click, multi-select, canonical-URL
  identity, survives re-finds) + "Clear all" on the Locks tab; "LPU profile
  search" button on Compare; both READMEs deep-dived and corrected; easter
  egg; Boda 428/429 split + ABUS Brady custom term.
- **6.0.1** — 29 hand-curated search-term overrides from your review
  (54 total now live in `_CATALOG_OVERRIDES`), triple-checked: no duplicate
  keys, every key matches a live catalog entry, every term list equals your
  spec, 302-check harness + 12 suites + real-window suite green.
- **Shipped alongside:** the on-your-PC coverage tester (which locks return
  nothing under "Locks only") and the slash-name decision workbook.

## 2. Roadmap v5 leftovers — verified status

Still open (confirmed absent from the code): **A1/A2** cancel a running
search / make cancel bite mid-sweep · **A3** dialogs can freeze the pump
(the first-run modal proved it again during test-hang debugging) · **A4**
error dialogs can stack · **A5** hunt buttons restore after redraw · **A6**
cancel/finish race · **A7** horizontal scroll / column fitting · **A8**
keyboard access (`takefocus` still nowhere) · **A9** consistent sorting ·
**A10** empty states · **A11** Search-tab minimum-size layout · **A12**
Bazaar refresh flags · **A13** thumbnail thread touching Tk.

Done or overtaken since v5: **B4** results *already* survive a restart
(the table repopulates from the DB at launch — verified) · **B2** per-lock
search terms exists as the hand-curated override table (54 entries) but has
**no in-app editor** — promoted to N6 below · **B9** partial (Clear-all
restores hidden listings; no general undo) · **B5** watch-on-a-timer is
superseded by the scheduler (N3).

## 3. New items — earned from your real data

**N1 — Install bat doesn't install curl_cffi.** *(Tiny, do first.)* Found
during the mobile deep-dive: `Install LockHunter.bat` pip-installs
requests/pillow/openpyxl but not curl_cffi, so your exe runs on fallback
TLS. Your log shows 99.94% eBay success anyway from your home IP — but the
"Strongly recommended" line in requirements.txt is simply not happening on
installs. One line in the bat.

**N2 — One retry on eBay 503.** *(Small.)* Six isolated 503 bot-wall blips
in 9,840 pages over 3.5 days; each cost one site's page for one lock that
round. A single delayed retry closes the gap.

**N3 — Scheduled priority hunts + push notifications.** *(The headline —
full spec in section 4.)*

**N4 — Coverage-report importer.** *(Small-medium.)* When your overnight
coverage run finishes, let the app read `coverage_report.xlsx` back:
one click to mark every "ZERO under Locks only" lock as priority, and/or
queue them for a search-term review round like the one that produced the
6.0.1 overrides.

**N5 — "Never show again" manager.** *(Small.)* Today it's all-or-nothing
Clear. A small list view (lock, title, site, when hidden) with per-row
unhide would complete the feature.

**N6 — In-app per-lock search-term editor.** *(Medium.)* The override
table is now 54 entries and growing through chat rounds with me. A
right-click → "Edit search terms…" on the Locks tab (showing the current
automatic terms, letting you replace them) makes this self-serve. Stored in
the DB alongside the code table; code table remains the shipped defaults.

**N7 — Translation resilience.** *(Small.)* The Aug 2 outage (2.5 min, 4
fallbacks) was handled correctly, but translations aren't cached — the same
title re-translates on every view. A tiny cache removes repeat calls and
shrinks future outages to invisible.

**N8 — Price-value inspector.** *(Small.)* The ✓ deal flag now has real
machinery behind it (median of ≥4 sightings, 80% threshold). Hover/click
should show *why*: "median $62 over 9 sightings — this one is $41 (66%)."
Builds trust in the flag and catches bad medians early.

**N9 — Slash-pair review, round 2.** *(Process, not code.)* 22 numeric-pair
entries kept-whole remain size-format by your call; the decision workbook
can be re-run any time LPU adds entries. Also: 5 entries you asked about
(ASSA H5/H7, Federal Super F50/F60, M&C Color family, M&C Condor/Move,
Rosengrens 32A81S/32C81P) verified splitting correctly — no action.

**N10 — Site-health digest.** *(Small.)* The per-site zero-streak tracking
exists; surface it: a weekly one-line status ("Tradera quiet for 9 runs")
instead of only the one-time broken-site popup.

## 4. N3 in detail — scheduled priority hunts + notifications

### What it is
A settings row: **"Hunt my priorities every day at [06:00] ▢Mon–Sun"**
(pick the hunt: My priorities / Wishlist / Only-new wishlist). At the
scheduled time, if the app is running, it fires the exact batch-hunt path
you use today — one writer at a time via the existing busy-gate, never
colliding with a manual hunt (it skips and logs if one is running).

### Design decisions that matter
- **Its own "new since last scheduled run" baseline** — reuses the
  only-new machinery but tracked separately, so scheduled runs report only
  genuinely new listings and never disturb your manual wishlist baseline.
- **Missed-run catch-up:** if the PC was off at 6:00, the next launch
  offers "run the missed hunt now?" (once, not a pile-up of every missed
  day).
- **Failure alert is mandatory:** a hunt that dies must notify as a
  failure — silence must never read as "no new locks."
- **The honest limit:** the PC must be on, awake, and the app running.
  A tray-resident mode or Task-Scheduler launch is a follow-on decision;
  the server option (mobile deep-dive Option B) is the only true always-on.

### Notification channel — the real trade-offs

**ntfy.sh (recommended default).** One `requests.post()` per alert to a
secret topic; free app on iOS/Android; tap opens the listing URL directly;
priority levels (loud for priority-lock finds, quiet for summaries); no
account, no credentials in the app, no spam folder; self-hostable later.
Cons: one more app on your phone; the public server is fair-use (your
volume is trivial); topic name is the only secret — make it long.

**Email (optional digest, not the default).** Pros: universal, no new app,
a digest can carry photos and many links in one message. Cons, concretely:
the app must hold SMTP credentials — for Gmail that means a Google
"app password" stored in config (a real security wart, and a support
headache when it expires or 2FA changes); self-sent mail from residential
IPs lands in **spam** often enough that a Grail alert can silently vanish;
delivery latency is seconds-to-minutes vs instant push; and the tap-through
experience (email → open → click link) is the worst of the options. If you
want email anyway, the sane shape is a **daily digest** (one morning email
with everything new, photos inline) rather than per-find alerts.

**Pushover ($4.99 once per platform).** Polished, reliable, dead simple
API. Costs money, needs an account + API token in config.

**Telegram bot.** Free, instant, rich messages. Requires Telegram and a
one-time bot-token dance.

**Recommendation:** scheduler + ntfy for instant finds, with an optional
email daily digest for the archive-and-read-over-coffee use case. Email as
the *only* channel is the weakest build.

### Effort, honestly
Scheduler + ntfy + failure alerts + settings row: a normal feature round
(same scale as never-show-again), all engine-side plus one settings strip —
no UI redesign. Email digest adds SMTP config UI, credential storage,
send path and its failure modes — roughly the same amount of work AGAIN,
which is why it's optional-second, not first.

## 5. Suggested order

1. **N1** (bat one-liner) + **N2** (503 retry) — minutes each, real wins.
2. **N3** scheduler + ntfy (headline), with **N5** never-show manager
   riding along (small, same menus).
3. **N4** coverage importer once your overnight run produces its first
   report.
4. **N6** in-app term editor (ends the override-by-chat era).
5. **N8**, **N7**, **N10** small quality items in any order.
6. The A-list UI debt (A3/A4/A5/A6 first — they're the freeze/race class),
   then A7–A13 as polish rounds.
