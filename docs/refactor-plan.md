# Lock Hunter — refactor inspection & plan (for review; nothing has been edited)

**Status: analysis only.** No file in `/home/claude/lockhunter/` or `/tmp/v611/` was modified. Scratch scripts and a throwaway prototype live in `/tmp`.

Every number below is **measured**, not estimated. Where a figure comes from a sub-agent audit that I did not independently re-run, it is marked *(reported, not re-verified)*.

---

## 0. First finding: "the repository" is two trees, and neither is under version control

| | path | contents |
|---|---|---|
| **Dev tree** | `/home/claude/lockhunter/` | `lock_hunter.py`, **16 test files**, `stubs/`, two frozen backups (`lock_hunter_5.0.2.py`, `lock_hunter_SCHEDULER_backup.py`), coverage spreadsheets, 7 roadmap/review `.md` files |
| **Release tree** | `/tmp/v611/` | the 26 files / 3 folders that become `LockHunterv7.0.3.zip` — `lock_hunter.py`, `lockhunter_phone.html`, 4 `.bat`, docs, `assets/`, `chrome-extension/` |

`git rev-parse` reports **not a git repository**. There is no VCS, no branch, no diff, no revert.

> **This is the single largest risk to the whole exercise and it is not a code risk.** A 21,870-line refactor with no version control has no undo. Recommendation before any code moves: `git init`, commit the current tree as the baseline, and tag it. I have not done this — it changes the repo, and you asked for a plan first.

---

## 1. Inventory of the monolith

### 1.1 Line accounting (exact, AST-derived)

```
lock_hunter.py                                21,870 lines   (1,080,824 bytes)
  317 top-level functions                      7,921  (36%)
  9 classes                                   10,035  (46%)
      LockHunter                               8,881         234 methods
      _PhoneServer                               716          14 methods
      _WalledBridge                              154           5
      FlatButton                                 105          10
      Tooltip                                    103           7
      _MDNSResponder                              57           4
      _SingleInstanceState                         9           1
      ProfileApiError / ProfileKeyRejected        10           0
  177 module-level assignments                 ~2,496
      of which _ICO_B64 + _PNG256_B64           1,177  (5.4% of the file is base64 icon)
  imports, __main__, comments, blanks          ~1,418
```

`LockHunter` alone is **41% of the file**. Its five largest methods: `_build_search_tab` 410, `_refresh_table` 255, `_worker` 252, `_build_locks_tab` 228, `_poll_once` 228.

### 1.2 State

- **0 `global` statements. 0 `nonlocal`.** Module state is mutated only through containers.
- **15 of 177 module-level names are mutated at runtime** *(reported; method independently sound)*. Four are pure memos (`_COMPACT_MEMO`, `_SEAM_PAT_MEMO`, `_SEAM_BOUND_MEMO`, `_SEARCH_LOCKWORD_MEMO`), six are single-owner caches (`_rates_cache`, `_bazaar_cache`, `_ebay_token_cache`, `_TRANSLATE_CACHE`, `_OTHER_PROFILE_CACHE`, `_LBC_SESS`). **`_SHIPTO` is the only genuinely cross-cutting one** — one writer, ten readers spanning eBay params, export and two table renderers.
- The real coupling is **`LockHunter` instance attributes**: `self.cfg` touched by 43 of 234 methods, `self.q` (worker→UI queue) by 26, and nine `self.C_*` theme colours by 11–21 each.

### 1.3 Persistence

11 `CREATE TABLE` (`listings`, `listing_history`, `hidden_listings`, `searches`, `site_health`, `locks`, `my_collection`, `priority_locks`, `custom_locks`, `locks_new`, `scrub_listings`), 4 indexes, **8 `ALTER TABLE` migrations**, all inside `init_db` (164 lines). `db()` is called from **60 sites across 56 functions**; `log()` from **103 sites across 48 functions** — together the true shared kernel.

### 1.4 Concurrency

32 `threading.Thread` (all `daemon=True`), 5 `ThreadPoolExecutor`, 5 `threading.Lock`, 2 `queue.Queue`, 33 `widget.after()` calls. The pattern is uniform: worker thread → `self.q` → `_poll_once` on the Tk thread.

### 1.5 External surface

74 distinct hosts in the shipped code. Services: LPU (`lpubelts.com`, `explore.lpubelts.com` profile API, `data.lpulocks.com`, `images.lpubelts.com`), eBay (scrape + OAuth API), Facebook Marketplace, ~46 international marketplaces, Claude (`api.anthropic.com`), GitHub Releases, Google Translate, `open.er-api.com` (FX). **No Firebase/Firestore anywhere** — enforced by a tripwire test.

### 1.6 Entry points — three, and two of them are the hazard

| mode | line | behaviour |
|---|---|---|
| `python lock_hunter.py` | 21,776 | single-instance socket → `_sweep_stale_bundle_dirs` → `LockHunter().mainloop()` → `os._exit` |
| `python lock_hunter.py --write-version-file [out]` | **80** | emits PyInstaller `VSVersionInfo`, `sys.exit(0)` |
| `python lock_hunter.py --extract-icon [out]` | **113** | writes the embedded `.ico`, `sys.exit(0)` |

Both helpers fire **before the tkinter import at line 128**, so they run on an interpreter with no Tk. I verified both work today (`--write-version-file` → correct `filevers=(7,0,3,0)`; `--extract-icon` → a valid 46,636-byte 6-resolution icon).

**`--extract-icon` reads its own source file and regex-scrapes the constant out of it:**
```python
_src = open(os.path.abspath(__file__), encoding="utf-8").read()
_m   = re.search(r"_ICO_B64 = \((.*?)\)", _src, re.S)
```
Move `_ICO_B64` and this silently returns `exit(1)` — the build then produces an .exe with no icon, and **nothing in the test estate would catch it** (§3.4).

### 1.7 The build contract

- `Install LockHunter.bat` and `DEVELOPER ONLY - Build EXE.bat` both call `python lock_hunter.py --extract-icon` and `--write-version-file`, then `pyinstaller --onefile --windowed --name LockHunter … lock_hunter.py` with `--add-data "assets;assets"`, `--add-data "lockhunter_phone.html;."` and hidden imports `openpyxl`, `openpyxl.cell._writer`, `pystray._win32`.
- **`package_release.bat` scrapes the version out of the source with `findstr /b /c:"VERSION = " lock_hunter.py`.** Exactly one line in the file begins that way. Any move of `VERSION` breaks packaging.
- Runtime resolves assets through `sys._MEIPASS` → `sys.executable` dir → `os.path.dirname(os.path.abspath(__file__))`. That third fallback is `__file__`-relative and must be preserved deliberately.
- 24 function-local (deferred) imports — `curl_cffi` ×5, `pystray`, `openpyxl`, `ctypes`, `http.server` — are PyInstaller-sensitive.

---

## 2. Proposed target architecture

**The central discovery is that the service/GUI seam already exists in the code.** Three independent measurements, which I re-ran myself:

- **0 of 317** top-level functions reference any tkinter name (after excluding two false positives — `_token_occurs` and `_match_tokens` take a *parameter* named `tk`).
- **0 of 317** name `LockHunter`, `FlatButton` or `Tooltip`.
- `_PhoneServer` (716 lines), `_WalledBridge` (154) and `_MDNSResponder` (57) have **zero** tkinter and zero `LockHunter` references. `_PhoneServer.__init__` already takes **16 injected callbacks**.

So the 7,921-line function layer plus 927 lines of server classes are *already* a headless service layer. This refactor mostly **writes down a boundary that exists**; it does not create one.

```
lock_hunter.py                  # thin shim: argv fast paths, re-exports, `python lock_hunter.py`
lockhunter/
  __init__.py                   # façade: re-exports every public name (test compatibility)
  __main__.py                   # `python -m lockhunter`
  version.py                    # VERSION — single source of truth
  paths.py                      # APP_DIR, DB_PATH, LOG_PATH, IMG_DIR, CFG_PATH, resource_path, _MEIPASS
  config.py                     # load_cfg / save_cfg (atomic)
  logging_setup.py              # log(), _rotate_log, write_crash_log
  assets/                       # lpu_icon.ico, lpu_icon_256.png as BINARY FILES (−1,177 lines)
  text/
    normalise.py                # _fold, _compact_spelling, glossary, context words, key-blank terms
    matching.py                 # _lock_tokens, _match_tokens, _token_occurs, seam patterns
    html_extract.py             # _jsonld_products, _anchor_scan, _script_json_blobs
  pricing.py                    # _parse_price, currency tables, _usd_rates, _usd_estimate
  net/
    transport.py                # _scrape_get, _scrape_transports, _looks_blocked, _verify_listing
  database/
    schema.py                   # init_db + the 8 migrations
    listings.py / locks.py / collection.py / site_health.py
  catalog/
    sync.py                     # sync_lpu_catalog, _sync_from_lpu_dataset, _sync_from_alllocks_html
  services/
    lpu_profile.py              # LPU_PROFILE_API, extract_profile_uid, fetch_profile_via_api, cache
    bazaar.py  translation.py  price_history.py  updates.py  diagnostics.py
  marketplaces/
    generic.py                  # _generic_probe — 47 sites route through it
    registry.py                 # the 47-entry label→adapter table + ThreadPoolExecutor fan-out
    international.py            # the 46 delegating search_* + their _parse_*
    ebay_scrape.py  ebay_api.py  facebook.py  lpu_bazaar.py   # the 4 hand-written adapters
  search/
    orchestrator.py             # _worker, _wishlist_hunt_worker, build_prompt, call_claude
    filters.py                  # _looks_like_lock_listing, _wrong_product_category, dedup
  photo_scrub/
  export/                       # xlsx writers
  phone/
    server.py  mdns.py          # _PhoneServer, _MDNSResponder — move verbatim
  walled/bridge.py              # _WalledBridge — move verbatim
  runtime/single_instance.py    # socket lock, bundle sweep (ORDER-SENSITIVE)
  gui/
    main_window.py  search_tab.py  locks_tab.py  collection_tab.py
    compare_tab.py  owners_tab.py  dialogs.py  widgets.py  theme.py
```

**Dependency rule (one direction only):** `gui/` → everything. Everything → `paths`/`config`/`logging_setup`. **Nothing outside `gui/` may import tkinter.** That rule is enforceable *today* by a test, before a single line moves (§5.1).

### 2.1 Marketplace adapters — recognition, not design

The interface already exists and is already enforced at runtime:

- `_generic_probe(site_name, url, parse_fn, lock_name, status_cb, note, fetch=None, stats_add=False)` — **47 distinct functions call it** (independently verified).
- The whole probe layer (92 functions) depends on only **16 symbols from outside the marketplaces package**, and they decompose cleanly by destination: **10 → `text/html_extract`** (`_anchor_scan`, `_jsonld_products`, `_ld_or_anchor`, `_offer_price`, `_mp_price_near`, `_first_image_url`, `_enrich_prices_from_html`, `_script_json_blobs`, `_img_near_link`, `_sanitize_title`), **4 → `text/`** (`_fold`, `_lock_tokens`, `_match_tokens`, `_norm_posted_at`), **2 → `net/transport`** (`_scrape_get`, `_looks_blocked`). The other 20 helpers it calls are the eBay/Facebook/Bazaar adapter internals, which live inside the same package.
- `run_extra_marketplace_probes` holds a **47-entry** literal `label → function` dict, fanned out over a `ThreadPoolExecutor`.
- Of **52 `search_*` functions, 47 share the exact signature** `(lock_name, status_cb, deep=False)` (independently verified). Of 39 `_parse_*`, 32 are `(html)`.
- Parsers return positional `list[tuple]`; `_generic_probe` reads `title, price, link` then optional `img, desc, posted`.

**Honest caveat:** four adapters — eBay scrape (109 lines), eBay API (69), Facebook (68), Bazaar (58) — have their own auth, pagination, session warm-up and rate limiting. Keep them as four hand-written adapters that satisfy the same *output* contract. **Forcing them into `_generic_probe`'s shape would be a rewrite, not a refactor.**

---

## 3. Dependency and risk findings

### 3.1 The five hard build/runtime constraints

| # | constraint | breaks if | mitigation |
|---|---|---|---|
| C1 | `--extract-icon` regex-scrapes `_ICO_B64` from `__file__` | the constant moves | replace the regex with a real import — **prototyped and proven** (§3.6) |
| C2 | `package_release.bat` does `findstr /b /c:"VERSION = " lock_hunter.py` | `VERSION` moves | see the decision you need to make, §3.5 |
| C3 | both argv helpers run before the tkinter import | the shim imports the GUI package eagerly | fast paths must precede all heavy imports — proven |
| C4 | PyInstaller is pointed at `lock_hunter.py`, `--onefile` | package not discovered / hidden imports missed | shim must use **absolute** imports; likely needs `--paths .`; **cannot be verified in this sandbox** (§6) |
| C5 | `resource_path` falls back to `dirname(abspath(__file__))` | `__file__` becomes a package module | pin the base to the shim's directory explicitly |

### 3.2 The test estate is the dominant risk, and it is worse than it looks

*(file-level detail reported by audit; the headline breakages below I ran myself)*

| hazard | count | what actually happens |
|---|---|---|
| **Regex-sliced + `exec`'d source blocks** | **125 named blocks** across 4 suites | `AssertionError: block not found` **at load** — the suite dies entirely |
| Source-text assertions (`"..." in SRC`, `.count()`, `inspect.getsource`) | **126** Python + 1 JS | `[FAIL]` — visible but noisy |
| `src.index("    def _foo")` slicing | 8 of the above | **`ValueError`, run aborts** — assumes 4-space indent *and* method ordering |
| Hard-coded `spec_from_file_location(..., "/home/claude/lockhunter/lock_hunter.py")` | 15 files | path edit needed |
| Implicit "module sits next to the test" import | 12 files | `ModuleNotFoundError` unless tests move with the shim |
| `del sys.modules["lock_hunter"]` + re-import | 1 (`housekeeping_test.py:216`) | breaks on any top-level rename |

I verified the exec-slicing counts directly: `test_scrub2.py` **68** blocks, `e2e_server2.py` **50**, plus `test_profile_api.py` and `parity_uid.py` which slice by *comment string*. All four read `lock_hunter.py` as text. Between them they carry ~300 checks that a package split invalidates **100%**.

### 3.3 Baseline: three dev-tree suites are already broken — I ran them

This corrects something I told you earlier. My "1,035 checks green" covered the `/tmp` suites only. The dev-tree estate, which I had never run, is **not** all green:

```
test_harness.py          RESULT: 424 passed, 2 failed
priority_test.py         ALL PASS      audit_fixes_test.py     ALL PASS
housekeeping_test.py     ALL PASS      collection_test.py      ALL PASS
collection_edge_test.py  ALL PASS      render_test.py          ALL PASS
translate_test.py        ALL PASS      probe_test.py           ALL PASS
bridge_test.py           ALL PASS
batch_hunt_test.py       CRASH  TypeError: _wishlist_hunt_worker() takes 3-7 args, 8 given
site_health_test.py      CRASH  AttributeError: 'SimpleNamespace' has no attribute '_dispatch_walled'
ui_test.py               1 FAIL + CRASH  AttributeError: app.walled_status_lbl is None
```

`test_harness.py`'s two failures are a stale `VERSION == "6.1.1"` pin and **a genuine unguarded-input bug**: `_parse_huuto_api('null')` raises `AttributeError` (I reproduced it, and found `'[]'` fails the same way). That is a real defect sitting in the shipped build, found by reading the baseline rather than the code.

**Fix or formally accept these three before touching anything**, or you cannot tell refactor breakage from pre-existing breakage.

### 3.4 What has no coverage at all *(reported by audit; not independently re-measured)*

Measured statement coverage across all runnable suites: **54.0%** (5,988 / 11,087). **156 callables never execute.** The un-covered set is almost exactly the layer this refactor touches first:

- the entire eBay stack, Facebook entirely, mDNS entirely, catalog sync, Lock Bazaar flattening
- **`_scrape_get` and `_scrape_transports`** — every network call in the app goes through these and neither is ever exercised
- 47 of the 52 per-site `search_*` functions (`probe_test.py` covers exactly 4: Allegro, MercadoLibre, TradeMe, Vinted)
- 97 of 234 `LockHunter` methods — all dialogs, exports, context menus
- **`--write-version-file` and `--extract-icon`: zero tests anywhere**
- `_PhoneServer` executes *only* as an `exec`'d text copy, never as the shipped class

### 3.5 A decision only you can make: where `VERSION` lives

`package_release.bat` reads the version by text-scraping the source. Two options:

- **(a) Single source in `lockhunter/version.py`**, and change one line of `package_release.bat` to `findstr /b /c:"VERSION = " lockhunter\version.py` (plus one line in `batfile_test.py`). No duplication; a documented, one-line build change. **My recommendation.**
- **(b) Keep the literal at column 0 in the root shim** and have the package read it from there. Zero `.bat` changes, but two places to bump, guarded by a tripwire test.

### 3.6 The entry-point shim — prototyped and proven, not proposed

I built a working prototype in `/tmp/shimproof` and ran it:

| check | result |
|---|---|
| `--write-version-file` on an interpreter with no tkinter | **works** |
| `--extract-icon` with `_ICO_B64` **moved out** of `lock_hunter.py`, via a real import | **works — output byte-identical to the monolith's**, md5 `18dd333e9705c842d6655b0c788a522e` |
| the *old* regex against the shim | finds nothing → `exit(1)`, silently iconless. **This is the trap.** |
| category-A `import lock_hunter as lh; lh.VERSION` | **works** via `__init__` re-export |
| category-B `spec_from_file_location(..., "lock_hunter.py")` | **works** |

That last row **corrects the audit**, which predicted category-B would die. It survives — *provided the shim uses absolute imports* (`from lockhunter.version import ...`), never relative. That is now a design constraint, established by experiment.

### 3.7 Where the code does *not* support a clean split

- **`self.cfg` (43 methods) and `self.q` (26)** are globals in disguise. No clustering makes them local; both must be injected into everything extracted.
- **The Owners/Bazaar feature is genuinely tangled** — 826 service lines against 783 GUI lines with ~40 edges crossing. Do it last, or not at all.
- **The GUI does not cleanly split by tab.** Cohesion 0.63–0.79; `search_tab ↔ chrome/compare` alone has ~28 edges each way. Splitting `LockHunter` into per-tab classes is defensible but not free.
- **`_worker` (252) and `_wishlist_hunt_worker` (214)** resist decomposition — they are where everything meets. Good news: **0 GUI lines each**, so they move to the service layer whole, still big.
- **97 methods use `getattr(self, "...")` at 169 sites**, defeating static move/rename tooling.
- **7 genuinely dead functions** and 4 dead data tables *(reported)*.

### 3.8 The good news, quantified

**156 of 234** `LockHunter` methods touch the GUI. The ones touching **both** a widget and sqlite/network number **37 (2,926 lines) by my measurement**, or **27** on the stricter definition that excludes trivial `open_url` link-launchers — the audit's figure. Either way they are **phase-separated, not interleaved** — only **3 leaf statements in the entire 8,881-line class** are simultaneously GUI and IO, and all three are trivial (a `log()` inside an f-string, a `status.set(log(...))`, a `command=lambda: open_url(...)`). The shape is uniformly *read Tk vars → query → transform → paint*, which splits mechanically into `read_filters → build_rows → paint`. `_worker` and `_wishlist_hunt_worker` contain **zero** GUI statements.

---

## 4. Phased migration plan

Preconditions (before Phase 0): **`git init` + baseline commit**, and fix-or-accept the three broken suites (§3.3).

| # | phase | moves | risk | gate |
|---|---|---|---|---|
| **0** | **Scaffolding, no logic moved.** Create `lockhunter/`, the shim, `__init__` re-exports. `lock_hunter.py` still holds all the code; the package re-exports from it. | 0 lines | very low | all suites at baseline; both argv modes byte-identical |
| **1** | **Assets.** `_ICO_B64`/`_PNG256_B64` → binary files; rewrite `--extract-icon` to import. | **−1,177** | low | extracted `.ico` **md5-identical** to the pre-refactor output |
| **2** | **Kernel.** `paths`, `config`, `logging_setup`, `version`. `db()`/`log()` land first — 104 call sites. | ~400 | low | `housekeeping_test`, `test_db_policy` |
| **3** | **`marketplaces/`.** ~96 functions, ~1,714 lines, behind **16 external symbols and one entry point**. The cleanest seam in the file. | ~1,714 | low | `probe_test`, `test_harness` robustness sweep |
| **4** | **The three headless classes** — `_PhoneServer`, `_WalledBridge`, `_MDNSResponder`. Already DI'd; move verbatim. | ~927 | low | `bridge_test`, LAN e2e (**must be rewritten first — it `exec`s 50 sliced blocks**) |
| **5** | **Pure leaves** — `text/`, `pricing`, `net/transport`, `html_extract`. Single-cluster tables and memos travel with their owner. | ~1,300 | low | `test_harness`, `parity_uid` (**rewrite first**) |
| **6** | **`photo_scrub/`** — self-contained, owns 5 of its own regex tables. | ~883 | medium | `test_scrub2` (**rewrite first — 68 sliced blocks**) |
| **7** | **`database/`, `catalog/`, `services/`.** | ~2,000 | medium | `collection_test`, `priority_test`, `site_health_test`, `test_profile_api` |
| **8** | **`search/orchestrator`** — `_worker`, `_wishlist_hunt_worker`, `build_prompt`, `call_claude` move whole. | ~1,045 | medium | `batch_hunt_test` (fix its crash first), `render_test` |
| **9** | **Split the 27 phase-separated GUI methods** into `read_filters → build_rows → paint`. Order: `_export_search_xlsx` (7 vars, 0 widgets — nearly pure), then `_run_owner_search`, then `_refresh_table`. | ~2,000 touched | **high** | `render_test`, `collection_test`, `ui_test` |
| **10** | **`gui/` split by tab.** Optional. | ~7,300 | **high** | `ui_test` (needs its crash fixed) |
| **11** | **Owners/Bazaar.** Last, or never. | ~1,600 | **highest** | `owners_tripwire` |

**Phases 1–5 remove ~5,500 lines with essentially no behavioural surface** — nothing in that set can see a widget, and nothing in it is reachable from one. If you want a natural stopping point, it is after Phase 5: the file drops to roughly 16,400 lines, the service layer is real and importable, and no GUI code has been touched at all.

Every phase ends with: full suite, both argv modes byte-compared, `python lock_hunter.py` smoke check, and a rebuilt zip verified at 26 files / 3 folders.

---

## 5. The tests to write **first** — before any code moves

### 5.1 Three new tripwires (these are the ones that make the refactor safe)

1. **`test_layering.py` — the architectural rule, enforced.** Parse the tree with AST; assert **no module outside `lockhunter/gui/` imports or references tkinter**, and no service module names `LockHunter`. This passes *today* against the monolith (0 of 317 functions), so it is a true regression guard from minute one, not an aspiration.
2. **`test_entrypoints.py` — the untested build contract.** Run `python lock_hunter.py --write-version-file` and `--extract-icon` in a temp dir; assert the `VSVersionInfo` text matches the current output exactly and the icon is **md5-identical** to a golden file. This covers C1/C2/C3, which **nothing tests today** and which fail silently.
3. **`test_public_surface.py` — the façade contract.** Snapshot every public top-level name in `lock_hunter.py` today; after each phase assert `import lock_hunter` still exposes all of them, plus that `spec_from_file_location` loading still works. This is what keeps the 27 existing (A)/(B) suites alive.

### 5.2 Characterization tests for behaviour with no coverage today

Written against the **monolith**, so they pin current behaviour before it moves. Network mocked at `_scrape_get` — never live.

| area | why first | pins |
|---|---|---|
| **`_scrape_get` / `_scrape_transports`** | every network call routes through them; **0% covered** | transport fallback order, `PROBE_TIMEOUT=(12,30)`, `_looks_blocked`, header/UA selection |
| **Marketplace round-trip, all 47 sites** | Phase 3 moves them; only 4 tested | URL built → mocked HTML → parsed tuples → filtered rows, per site, from recorded fixtures |
| **eBay scrape + API** | 178 lines, 0% covered, moves in Phase 3 | `_canon_ebay_url`, `_ebay_api_params`, `_ebay_ships_to`, token cache, both parsers |
| **URL canonicalisation & dedup** | explicitly named in your brief | `_canon_ebay_url`, `_pkey`, cross-site duplicate collapse |
| **Name normalisation / accents** | `text/` moves in Phase 5 | `_fold`, `_compact_spelling`, glossary, `_has_lock_context`, `_is_key_blank` — extend `gen_expected.py` so the **Python↔JS parity fixture regenerates** |
| **Price history / deal detection** | `services/price_history` | `_parse_price`, FX conversion, `_usd_estimate`, deal thresholds |
| **DB schema + all 8 migrations** | Phase 7 | open a v6-era DB file, migrate, assert every column and index |
| **Export columns** | Phase 9 splits the writer | exact `.xlsx` header row and cell types for search + compare exports |
| **Failure isolation** | your brief asks for it | one adapter raising / timing out / returning `[]` / returning duplicates must not affect the other 46 |
| **`_parse_huuto_api` on `'null'` and `'[]'`** | **two real bugs the baseline just exposed** | both raise `AttributeError` today (JSON `null` → `None.get`; `[]` → `list.get`). `None` and `'{}'` are handled. Decide fix-now or pin-as-is |

### 5.3 Rewrite before their phase (they cannot survive a move)

`test_scrub2.py` (68 sliced blocks) → before Phase 6. `e2e_server2.py` (50) → before Phase 4. `test_profile_api.py` + `parity_uid.py` → before Phase 5. Convert all four from *slice-and-exec* to a normal import against the façade. Separately, the ~126 source-text assertions need triage: keep the ones asserting a genuine invariant (rewrite as behavioural tests), delete the ones asserting incidental phrasing.

---

## 6. What I could not verify in this sandbox

- **PyInstaller is not installed and the build is Windows-only.** C4 — that `--onefile` still discovers the package and the three hidden imports — **cannot be proven here**. It needs one real Windows build before Phase 2 is accepted.
- `curl_cffi` and `pystray` do not import here (no module / no GTK), so the preferred scrape transport and all tray code are unexercised in every measurement above.
- The **54% coverage figure and the 156-uncovered-callable list** come from the audit's tracer run; I did not re-measure them. The specific breakages in §3.3 I ran myself.
- Real marketplace HTML shapes: fixtures must be captured on a machine with live network access before §5.2 can be completed.
