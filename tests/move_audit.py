"""Every name that moved out of lock_hunter.py must have moved UNCHANGED.

The tool that did the moves finds the end of a block from the AST. An earlier
version scanned for the next line that looked like a definition, which reads
the inside of a long triple-quoted string as code; it cut one function in half
that way. That failure was loud — both files stopped parsing — but the same
mistake is SILENT whenever the stranded lines happen to still parse on their
own.

So this compares the source text of every top-level definition now in the
package against the same definition in the pre-refactor monolith, and reports
anything that is not identical. Deliberate edits are expected and listed in
EXPECTED_EDITS with the reason; anything else is damage.

Run: python tests/move_audit.py [baseline-git-ref]
"""
import ast
import hashlib
import io
import os
import subprocess
import sys

import _paths

BASELINE = sys.argv[1] if len(sys.argv) > 1 else "9fa3aeb3db03"

# name -> why it legitimately differs from the baseline.
#
# Every entry must actually differ AND be pinned below. Seven entries here once
# described edits that were not made; they sat as standing permission for a
# future change to those functions, which is exactly what a whitelist must
# never be. A dead entry is now a failure.
EXPECTED_EDITS = {
    "search_vinted_direct": "walks page 2-3 on a deep hunt via _paged_probe (page parameter verified, self-checking)",
    "search_dba_direct": "walks page 2-3 on a deep hunt via _paged_probe (page parameter verified, self-checking)",
    "search_finn_direct": "walks page 2-3 on a deep hunt via _paged_probe (page parameter verified, self-checking)",
    "search_tori_direct": "walks page 2-3 on a deep hunt via _paged_probe (page parameter verified, self-checking)",
    "search_blocket_direct": "walks page 2-3 on a deep hunt via _paged_probe (page parameter verified, self-checking)",
    "search_tradera_direct": "walks page 2-3 on a deep hunt via _paged_probe (page parameter verified, self-checking)",
    "_PhoneServer": "the batch hunt arms/disarms the latch and is capped at MAX_BATCH_LOCKS",
    "_bazaar_cache": "gained a fail_at slot so a dead feed is not re-asked once per lock",
    "search_ebay_direct": "eBay reports to the probe stats and honours the batch latch",
    "_scrape_get": "429/503 are answered once, not retried on the alternate transport",
    "_WalledBridge": "CORS is echoed to an extension origin only, never '*'",
    "open_url": "refuses a URL that is not plain http(s) before ShellExecute sees it",
    "_insert_listing_row": "refuses a URL that is not plain http(s) before it can be stored",
    "sync_lpu_catalog": "a 304 is success, not a reason to fall back to scraping the HTML page",
    "_sync_from_lpu_dataset": "conditional GET (If-None-Match), and only when a catalogue is actually present locally",
    "_bazaar_fetch_one": "corrects a comment that called the feed's real `listings` key non-existent",
    "_bazaar_dataset": "no longer falls back to scraping the site for a feed URL",
    "BAZAAR_DATA_URLS": "three dead/guessed fallback URLs removed; one published feed remains",
    "search_njuskalo_direct": "asks /search/?keywords= — the old /?trazi= was the homepage and ignored the query",
    "run_extra_marketplace_probes": "skips sites latched off earlier in a batch hunt",
    "LockHunter": "the batch hunt arms and disarms the block latch; the phone-link window names both iPhone and Android; the reset clears hidden_listings and scrub_listings; spreadsheet cells are escaped against formula injection; a refused listing is not counted stored",
    "_probe_stats_note": "feeds the batch-hunt block latch",
    "_probe_summary_lines": "names the sites dropped earlier in the batch",
    "resource_path": "APP_ROOT replaces dirname(__file__) — the package sits a folder down; the package's own folder is NOT a search base",
    "_materialize_embedded_asset": "imports EMBEDDED_ASSETS lazily instead of using a module global; still writes to the literal ~/.lockhunter/assets, NOT APP_DIR",
    "log": "reads paths.LOG_PATH at call time so the estate's redirect still lands",
    "_rotate_log": "reads paths.LOG_PATH at call time",
    "write_crash_log": "reads paths.CRASH_LOG_PATH at call time",
    "load_cfg": "reads paths.CFG_PATH at call time",
    "save_cfg": "reads paths.CFG_PATH at call time",
    "_write_json_atomic": "tmp initialised before the try, so the failure handler cannot UnboundLocalError",
    "run_photo_scrub": "paths.APP_DIR / paths.DB_PATH read through the module",
    "write_scrub_gallery": "paths.APP_DIR read through the module",
    "_scrub_conn": "paths.APP_DIR read through the module",
    "_scrub_purge_all": "paths.APP_DIR read through the module",
}

# Definitions DELETED on purpose. "lost entirely" is otherwise a hard failure,
# and it should be: the extractor removing lines from the monolith and failing
# to write them out anywhere is exactly the silent damage this suite exists to
# catch. A deliberate deletion is a different thing, and it has to be said out
# loud, here, with the reason.
REMOVED = {
    "_discover_bazaar_feed":
        "fetched lpulocks.com and up to 20 of its script bundles, with a "
        "browser User-Agent, hunting for the Bazaar JSON URL - ~21 requests at "
        "a community site whenever the feed hiccuped. Removed after an LPU "
        "moderator reviewed the code and confirmed the feed URL is static.",
}

# The exact text each whitelisted edit is expected to have. The whitelist says
# WHY a definition differs from the baseline; this stops it also excusing every
# LATER change to the same definition. Regenerate a line deliberately, from
# this suite's own output, when you mean to.
PINNED_EDITS = {
    "search_vinted_direct": "ffe7a62afa89",
    "search_dba_direct": "de9e11543400",
    "search_finn_direct": "6fed765429d8",
    "search_tori_direct": "d96db90384ca",
    "search_blocket_direct": "ca11c08ae4e8",
    "search_tradera_direct": "c9e8380ea6e1",
    "_PhoneServer": "e6abb16dc687",
    "_bazaar_fetch_one": "82ddd4ddf3f2",
    "_bazaar_dataset": "173e607a3a54",
    "_bazaar_cache": "3712c99b4e9a",
    "search_ebay_direct": "6518c12cf307",
    "_scrape_get": "2190796d54d2",
    "_WalledBridge": "be3c6e087645",
    "open_url": "4b321f75e65f",
    "_insert_listing_row": "c9a0714f2342",
    "sync_lpu_catalog": "25a06578d05f",
    "_sync_from_lpu_dataset": "5a87af509565",
    "BAZAAR_DATA_URLS": "85d0d686b238",
    "search_njuskalo_direct": "cb8ce4de3c26",
    "run_extra_marketplace_probes": "148ef40ee66b",
    "LockHunter": "9634cbcf221c",
    "_probe_stats_note": "b466da917c8b",
    "_probe_summary_lines": "e413548bbcb7",
    "_materialize_embedded_asset": "de651e0ebee9",
    "_rotate_log": "85f8f50c22da",
    "_scrub_conn": "87a643f66198",
    "_scrub_purge_all": "e8719cbb1b5d",
    "_write_json_atomic": "fda3c19d5c94",
    "load_cfg": "a3442e568151",
    "log": "2cdbef6a2583",
    "resource_path": "a6977bae927a",
    "run_photo_scrub": "42172b8c7fe1",
    "save_cfg": "33ccf88a8907",
    "write_crash_log": "c4621b6491e2",
    "write_scrub_gallery": "9b46f86b62dd",
}


def sha(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


DUPES = []


def defs_of(src, rel="?"):
    """{name: exact source text} for every top-level definition.

    A name defined TWICE in one file used to be recorded once, from the first
    definition — while Python runs the second. A duplicated block from a bad
    merge could therefore be certified as "moved unchanged" while the live
    object was something else entirely. Duplicates are now collected and
    failed on."""
    lines = src.split("\n")
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = n.name
        elif isinstance(n, ast.Assign):
            names = [t.id for t in n.targets if isinstance(t, ast.Name)]
            if not names:
                continue
            name = names[0]
        else:
            continue
        s = (min(d.lineno for d in n.decorator_list)
             if getattr(n, "decorator_list", None) else n.lineno) - 1
        text = "\n".join(lines[s:n.end_lineno]).rstrip()
        if name in out:
            DUPES.append((rel, name))
        out[name] = text            # what Python actually ends up with
    return out


def package_files():
    root = os.path.join(_paths.REPO_ROOT, "lockhunter")
    for r, d, f in os.walk(root):
        d[:] = [x for x in d if x != "__pycache__"]
        for n in sorted(f):
            if n.endswith(".py"):
                yield os.path.join(r, n)


base_src = subprocess.run(["git", "show", "%s:lock_hunter.py" % BASELINE],
                          capture_output=True, text=True,
                          cwd=_paths.REPO_ROOT).stdout
if not base_src:
    print("could not read lock_hunter.py at %s" % BASELINE)
    raise SystemExit(2)
base = defs_of(base_src, "%s:lock_hunter.py" % BASELINE)
print("baseline %s: %d top-level definitions" % (BASELINE, len(base)))

same = changed = new = 0
problems, unpinned = [], []
for path in package_files():
    rel = os.path.relpath(path, _paths.REPO_ROOT)
    if rel.endswith(("version.py", "assets.py")):
        continue                      # phase 0/1, generated and separately pinned
    for name, text in defs_of(io.open(path, encoding="utf-8").read(), rel).items():
        if name not in base:
            new += 1
        elif text == base[name]:
            same += 1
        elif name in EXPECTED_EDITS:
            want = PINNED_EDITS.get(name)
            if want is None:
                # A whitelist entry with no pin says "this may differ" and
                # never says how, so every FUTURE edit to it is waved through
                # too. That is the whole failure mode the pins exist to close,
                # so a missing pin is a failure, not a note.
                unpinned.append((name, sha(text)))
            elif want == sha(text):
                changed += 1
            else:
                problems.append((rel, name, base[name], text))
        else:
            problems.append((rel, name, base[name], text))

# The other silent failure: a definition that is in NEITHER place. The
# extractor removes lines from the monolith and writes them to the module, so
# a bad span could drop something entirely.
mono_now = defs_of(io.open(_paths.LOCK_HUNTER, encoding="utf-8").read(),
                   "lock_hunter.py")
pkg_now = {}
for _p in package_files():
    pkg_now.update(defs_of(io.open(_p, encoding="utf-8").read(),
                           os.path.relpath(_p, _paths.REPO_ROOT)))
lost = sorted(n for n in base if n not in mono_now and n not in pkg_now
              and n not in REMOVED)
removed_ok = sorted(n for n in REMOVED if n in base)
# A REMOVED entry for something still present is standing permission to
# delete it later. Same rule as the whitelist: it must be true today.
stale_removed = sorted(n for n in REMOVED
                       if n in mono_now or n in pkg_now)

# And the definitions that did NOT move. package_files() only walks lockhunter/,
# so the 8,881-line LockHunter class, FlatButton and Tooltip - everything the
# split left behind - were never compared to the baseline at all. An edit to any
# of them was invisible to this audit by construction.
stayed_same = 0
stayed_changed = []
for name, text in sorted(mono_now.items()):
    if name not in base:
        continue
    if text == base[name]:
        stayed_same += 1
    elif name in EXPECTED_EDITS and PINNED_EDITS.get(name) == sha(text):
        stayed_same += 1
    else:
        stayed_changed.append(("lock_hunter.py", name, base[name], text))
problems.extend(stayed_changed)

# A whitelist entry for something that does not differ is standing permission
# for a future edit. Names that are identical to the baseline everywhere must
# not be listed.
_all_now = dict(pkg_now)
_all_now.update(mono_now)
dead_whitelist = sorted(n for n in EXPECTED_EDITS
                        if n in base and n in _all_now
                        and _all_now[n] == base[n])

if unpinned:
    print("\nFAILED - whitelisted but NOT PINNED (add these to PINNED_EDITS):")
    for n, h in sorted(unpinned):
        print('    "%s": "%s",' % (n, h))
if stale_removed:
    print("\nFAILED - listed in REMOVED but still defined:")
    for n in stale_removed:
        print("    %s" % n)
if dead_whitelist:
    print("\nFAILED - EXPECTED_EDITS names that do NOT differ from the baseline;")
    print("         delete them, or they excuse a future edit:")
    for n in dead_whitelist:
        print("    %s" % n)
if DUPES:
    print("\nFAILED - defined more than once in one file:")
    for rel, n in sorted(set(DUPES)):
        print("    %s :: %s" % (rel, n))
print("stayed in lock_hunter.py, unchanged : %d" % stayed_same)
print("removed on purpose     : %d" % len(removed_ok))
print("lost entirely          : %d" % len(lost))
if lost:
    print("   " + ", ".join(lost))
print("moved unchanged        : %d" % same)
print("changed on purpose     : %d" % changed)
print("new since the baseline : %d" % new)
print("UNEXPLAINED DIFFERENCES: %d" % len(problems))
for rel, name, b, a in problems:
    bl, al = b.split("\n"), a.split("\n")
    print("\n  === %s :: %s   (%d lines -> %d) ===" % (rel, name, len(bl), len(al)))
    for i in range(max(len(bl), len(al))):
        x = bl[i] if i < len(bl) else "<absent>"
        y = al[i] if i < len(al) else "<absent>"
        if x != y:
            print("    baseline %4d| %s" % (i + 1, x[:100]))
            print("    now      %4d| %s" % (i + 1, y[:100]))
            break

print()
_checks = same + changed + stayed_same + len(removed_ok)
_fails = (len(problems) + len(lost) + len(unpinned) + len(set(DUPES))
          + len(dead_whitelist) + len(stale_removed))
print("RESULT: %d passed, %d failed" % (_checks, _fails))
raise SystemExit(1 if _fails else 0)
