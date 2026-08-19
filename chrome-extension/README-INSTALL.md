# Lock Hunter — Walled Sites Companion (Chrome extension)

This optional add-on lets Lock Hunter search marketplaces that block automated
searches — **Leboncoin, Etsy, Allegro, DoneDeal, Gumtree AU, Skelbiu** — by
running those searches in *your own Chrome* and dropping the results into Lock
Hunter's results table like any other source.

It is completely optional. If you don't install it (or you untick the box in
Lock Hunter), the app works exactly as before — these sites are simply skipped.

Everything stays on your machine: the extension talks only to Lock Hunter on
`127.0.0.1` (loopback) and to the marketplaces you would visit anyway. No
account login is used and nothing is sent anywhere else.

---

## Install (one time — no Chrome Web Store needed)

0. **Where this folder comes from:** it ships next to `README.txt` in the Lock
   Hunter zip — the release zip (`LockHunter-v7.0.2.zip`) and the source zip on
   the GitHub Releases page both carry it. If you only downloaded
   `LockHunter.exe`, download either zip as well and unpack this folder.
1. Keep this **`chrome-extension`** folder somewhere permanent (don't delete it
   after installing — Chrome loads it from where it sits).
2. Open Chrome and go to **`chrome://extensions`**.
3. Turn on **Developer mode** (top-right toggle).
4. Click **Load unpacked** and choose this **`chrome-extension`** folder.
5. The "Lock Hunter — Walled Sites Companion" card appears. Click the puzzle-
   piece icon in Chrome's toolbar and **pin** it so you can see it.

## Pair it with Lock Hunter (one time)

1. In Lock Hunter, open **Settings…** (top-right of the **Search** tab toolbar),
   find the section **"Walled sites — Chrome extension"** and tick
   **"Search walled sites via my extension."**
2. Click **"Set up…"** next to it — a window shows your **pairing code**.
3. Click the extension's icon in Chrome, **paste the pairing code**, and click
   **Save & connect**.
4. The extension's popup should show **"● Connected to Lock Hunter (port …)"**.
   Lock Hunter's little indicator next to the box turns to **"● extension
   connected."**

That's it. Now, whenever you search (or run a hunt) with the box ticked, the
walled sites are searched in your browser in the background and their listings
appear in the table. (A hunt hands the extension at most 25 locks at a time —
the walled sites are slow by nature, and this keeps the browser side sane.) If a site ever shows a "prove you're human" check, the
extension pops that tab open — solve it once and the search continues on its
own.

## Everyday use

- Keep Chrome open (the extension is your browser). Search in Lock Hunter as
  normal with the box ticked.
- Untick the box any time to go straight back to the normal search with the
  extension doing nothing.
- The walled results arrive on their own clock — a real browser has to load
  each page — sometimes before the rest of the sweep finishes, sometimes after;
  either way they never hold up your other results (and since v7.0.2 a search
  finishing after them no longer clears them from the table).

## Updating the extension

Because it isn't on the Web Store, updates are manual: replace this folder with
the new one, then open `chrome://extensions` and click the **Reload** ⟳ icon on
the card.

## Troubleshooting

- **"Not connected"** in the popup → make sure Lock Hunter is open with the box
  ticked, and that the pairing code matches (re-copy it from "Set up…").
- Chrome may show a **"Disable developer-mode extensions"** bubble on startup —
  just close it; the extension keeps working.
- If nothing comes back from a site, it may have changed its page layout (the
  readers are field-tuned, like Lock Hunter's own site probes) — let Ferf know
  which site and it can be updated.
