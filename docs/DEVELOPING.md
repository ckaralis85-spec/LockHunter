# Developing Lock Hunter

## Layout

```
lock_hunter.py        the entry point and the Tk GUI. 10547 lines; the rest of
                      the application is the 45 modules under lockhunter/
lockhunter/           the package the application is moving into
  version.py          the ONLY place the version number appears
  assets.py           the embedded LPU icon data (base64), moved out of the monolith
  paths.py            where files live: APP_DIR, DB_PATH, ... and resource_path
  config.py           load_cfg / save_cfg and the atomic side-file writer
  logging_setup.py    log(), _log_diag, _rotate_log, write_crash_log
  prefs.py            _SHIPTO — the ship-to country, mutated in place
  pricing.py          the currency tables
  net/transport.py    the hardened GET every scrape goes through
  text/normalise.py   folding, size seams, brand aliases, token matching
  text/html_extract.py  reading listings out of a marketplace's HTML
  errors.py           the exceptions more than one layer catches by name
  photo_scrub.py      the image-first sweep — its own db, thumbs, expiry
  text/lock_filter.py is this listing a LOCK, or a title with the word
  text/location.py    where a listing is, said one way
  text/search_terms.py  one catalogue entry -> the queries to run
  text/urls.py        one canonical URL per listing
  marketplaces/       the 48-site probe layer (probes.py)
  belts.py            LPU belt ranks, how they are said and coloured
  catalog.py          keeping the local lock list in step with LPU's
  database.py         schema, the migrations, and every read and write
  runtime.py          the socket lock, the bundle sweep, the shortcut
  search/ai.py        the optional AI pass
  services/           profile, owners, bazaar, translation, verify,
                      wishlist baseline, updates, diagnostics
  phone/              the LAN server, its search path, mDNS, and the
                      callbacks the desktop injects into it
  walled/             the localhost bridge the Chrome extension posts to
  gui/                the only part allowed to import tkinter
lockhunter_phone.html the phone page the desktop serves over the LAN
phonepage/index.html  the same page's source, also published to GitHub Pages
assets/               real icon files (primary source; lockhunter/assets.py is the fallback)
chrome-extension/     the walled-sites companion
tests/                the whole test estate + fixtures + golden files
docs/                 this file, the refactor plan, and historical notes
*.bat                 install, build, sign and package (Windows)
```

## Running the tests

```
python run_tests.py            # everything — ~2,900 checks, ~5 minutes
python run_tests.py --quick    # skip the browser suites, ~70 seconds
python run_tests.py --list     # every suite and what it needs
python run_tests.py --only profile
```

The runner finds an interpreter that has tkinter, starts Xvfb on Linux if
nothing is on `$DISPLAY`, and reports a missing node/playwright/display as
SKIP rather than as a failure. It exits non-zero if any check failed.

A single suite runs on its own too:

```
python tests/test_harness.py
```

Prerequisites: Python with tkinter (`python3-tk` on Debian/Ubuntu), and for
the browser suites, node with playwright. Everything else is standard library.

`tests/coverage_test.py` is NOT part of the run: it queries about 50 live
marketplaces for 547 lock names and takes all night.

`tests/differential.py` is not part of the run either, but it is the strongest
check the refactor has. It checks out a pre-refactor revision into a temporary
git worktree, runs the same probes in both trees and diffs the answers — 2,326
calls across the pure text and pricing layers, the 36 marketplace parsers
driven by the captured pages in `tests/fixtures`, every site adapter end to
end, and a database round trip. `move_audit` proves the code did not change;
this proves the behaviour did not.

```
python tests/differential.py            # against the pre-refactor tree
python tests/differential.py <git-ref>
```

## The three tripwires

These exist to catch what a refactor breaks silently.

| suite | what it holds |
|---|---|
| `tests/test_layering.py` | No top-level function in `lock_hunter.py` may reference tkinter or a GUI class — 317 checked, 0 offenders. Nothing outside `lockhunter/gui/` may import tkinter, and nothing in the package may import the root module. |
| `tests/test_entrypoints.py` | `--write-version-file` and `--extract-icon` produce byte-identical output to the golden files, with and without a GUI toolkit present. The version is declared exactly once and `package_release.bat` scrapes the file it lives in. |
| `tests/move_audit.py` | Every definition in the package compared, character for character, against the pre-refactor `lock_hunter.py`. 489 moved unchanged, 12 edited on purpose and pinned by content hash, 0 unexplained, 0 lost. |
| `tests/test_kernel.py` | `resource_path` still finds the shipped `assets/` now that it lives a folder down, and assigning to `lock_hunter.DB_PATH` still reaches the package. |
| `tests/test_public_surface.py` | All 503 public names still resolve, whether the module is imported normally or loaded by file path. |

## Things that will bite you

**The two argv helpers run before anything else.** `--write-version-file` and
`--extract-icon` fire from `if __name__ == "__main__"` blocks in the first ~130
lines of `lock_hunter.py` and exit the process. They must keep working on a
machine with no Tk, because the build calls them. Any test that imports the
module sets `sys.argv = ["lock_hunter.py"]` first for the same reason.

**`lock_hunter` is a live façade, not a copy.** Assigning to a re-exported
name — `lh.DB_PATH = tmp/t.db`, `lh._scrape_get = fake` — is a load-bearing
seam: it is how nineteen suites get a scratch database and how every probe
suite fakes the network. While the app was one module those assignments simply
worked. Now `lock_hunter.py` gives its module a `__setattr__` that writes each
name through to **every** package module holding that same object, walked at
assignment time so a module imported later is covered automatically.

The one thing the façade cannot preserve is restoring a patched function by
`del sys.modules["lock_hunter"]` and re-importing — the patch reached the
package, which the re-import does not reload. Keep the reference from before
the patch (`housekeeping_test` does).

**The version is scraped by the build.** `package_release.bat` reads it with
`findstr /b /c:"VERSION = " lockhunter\version.py`. Exactly one line may begin
that way.

**The phone page exists twice and must match.** `phonepage/index.html` is the
source; `lockhunter_phone.html` is the copy the desktop serves and the release
ships. Change one, copy it to the other — several suites compare them.

**`tests/stubs/` is a fake tkinter and PIL**, just enough for the GUI module to
import with no display. Suites that drive a real window call
`_bootstrap.use_real_tk()` to drop it.

## The refactor

`docs/refactor-plan.md` is the full inspection and phased plan.

Done: baseline imported and tagged `v7.0.3-monolith`; the estate repaired and
made machine-independent; the tripwires; Phase 0 (package + version); Phase 1
(embedded assets); Phase 2 (paths/config/logging); Phase 3 (transport, text,
`marketplaces/`); Phases 4-6 (the three headless servers, the pure leaves, the
photo scrub); Phases 7-8 (the database, the services, the AI pass).

Next: Phases 9-11, the GUI. `LockHunter`, `FlatButton` and `Tooltip` are still
in lock_hunter.py and are byte-identical to the shipped v7.0.3.

Every phase ends with the full estate green, the two build helpers still
byte-identical to their golden files, and `tests/move_audit.py` +
`tests/origin_audit.py` showing nothing changed that is not on a list with a
reason and a hash.

## What proves the moves

- `tests/origin_audit.py` — against `03d7f9532c6d`, Lock Hunter v7.0.3 exactly as
  shipped: no file deleted, no definition lost, no module-level statement
  gone, and every difference named. 482 of 503 definitions are byte-identical
  to the shipped file.
- `tests/move_audit.py` — against `9fa3aeb3db03`: every definition in the package,
  and every definition still in lock_hunter.py, compared character for
  character. Deliberate edits are whitelisted AND pinned by hash, so the
  whitelist cannot excuse a later change; an unpinned or dead entry fails.
- `tests/differential.py` — runs three probes in a worktree of the baseline
  and in this tree and diffs the output: ~2,300 calls.

## Not verified in this environment

The build targets Windows, and no Windows build of this tree has been produced
or run. PyInstaller builds have been made and booted here on Linux (all
modules bundled, the frozen binary starts and syncs the catalogue), which is
evidence but not the same thing. `curl_cffi` and `pystray` do not import in
the development sandbox, so the preferred scrape transport and all tray code
are unexercised by the numbers above.
