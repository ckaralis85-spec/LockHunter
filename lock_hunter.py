"""
Lock Hunter — AI-powered lock sourcing desktop app
- Live marketplace searches via Claude API (web search tool)
- Full LPU Belt Explorer catalog (~900 locks) synced from lpubelts.com
- Lock thumbnails pulled from each lock's LPU page (Flickr CC media)
- SQLite database, search log, new/used + shipping filters
- Two tabs: Search and Locks (browse by owned / wishlist / all + belt)

Install: "Install LockHunter.bat"  ->  dist/LockHunter.exe (+ Desktop shortcut)
Dev run: python lock_hunter.py
"""

# Version scheme (MAJOR.MINOR.PATCH): each update bumps PATCH by 1, but PATCH
# and MINOR only run 1-9. So the sequence rolls over like this:
#   ... 3.1.8 -> 3.1.9 -> 3.2.1 -> 3.2.2 ... 3.9.9 -> 4.1.1 -> 4.1.2 ...
# i.e. after x.N.9 go to x.(N+1).1, and after x.9.9 go to (x+1).1.1.
# (v7.0.1, 2026-08-17: Ferf chose 7.0.1 for the switch to LPU's profile
# service with Lock Hunter's own token — no more per-member key.
#  v7.0.2, 2026-08-18: bug update from the v7 deep-dive review — A1 A2 A3 A4
#  A6 A7 B6 B11 B19 B22 B26; phone page 1.8.2.)
#
# v7.0.3: the number itself now lives in lockhunter/version.py so there is
# exactly one of it. package_release.bat reads it from there.
import os as _os
import sys as _sys

# Make the package importable however this file is reached: run as a script,
# loaded by path with importlib, or unpacked by PyInstaller. Absolute imports
# only — a module loaded by spec_from_file_location has no package context, so
# a relative import here would raise before anything else could run.
_here = _os.path.dirname(_os.path.abspath(__file__))
if _here not in _sys.path:
    # Only once. Running as a script this is already sys.path[0] and the
    # insert is a no-op; the guard matters when the module is loaded by path
    # repeatedly (the test estate does this), where an unguarded insert would
    # grow sys.path on every load.
    _sys.path.insert(0, _here)

def _incomplete_install(_e):                         # pragma: no cover
    """Say which part of Lock Hunter is missing or damaged, and stop.

    Called from BOTH import guards — the one around the module imports and the
    one around the re-exports. Everything here is best-effort: the point is
    that the user sees a sentence instead of a traceback, and the .exe has no
    console for a traceback to land in anyway.

    Two different failures reach this. A missing third-party dependency used
    to have its own handler further down ("Missing dependency: pip install
    requests"); now that the package imports requests on this path, the
    packaging message would fire first and send someone whose pip install
    failed off to re-extract a zip that was never the problem. So say which
    it is.

    BOTH messages go through _say(). A PyInstaller --windowed build has no
    console, and on Windows that means sys.stderr is None, not a sink: an
    unguarded sys.stderr.write() there raises AttributeError from inside the
    handler and the user gets the crash dialog this function exists to
    prevent, with exit code 1 instead of 2. So the dialog is tried first and
    the stderr write is guarded.
    """
    def _say(_text, _title):
        # LH_NO_DIALOG is set by the build scripts around their
        # `python -c "import lock_hunter"` preflight. Without it a damaged
        # install stops that check on a MODAL message box: the .bat has
        # redirected all output to the log, so the console shows only
        # "Checking the app imports before building..." and the build looks
        # frozen — the dialog can even open behind the console window. A
        # person double-clicking the .exe still gets the dialog, which is the
        # case it exists for.
        if not _os.environ.get("LH_NO_DIALOG"):
            try:
                import tkinter as _tk_err
                from tkinter import messagebox as _mb_err
                _r = _tk_err.Tk()
                _r.withdraw()
                _mb_err.showerror(_title, _text)
                _r.destroy()
            except Exception:
                pass
        try:
            if _sys.stderr is not None:
                _sys.stderr.write(_text + "\n")
        except Exception:
            pass
        raise SystemExit(2)

    _missing = getattr(_e, "name", "") or ""
    if _missing and _missing.split(".")[0] != "lockhunter":
        _say("Lock Hunter needs a package that is not installed: %s\n\n"
             "    pip install -r requirements.txt\n\n"
             "(python: %s)" % (_missing, _e),
             "Lock Hunter - missing dependency")
    # v7.0.3: lock_hunter.py is no longer self-contained. If the lockhunter\
    # folder is not beside it, say so in words. The bare ModuleNotFoundError
    # this replaces reached a real user as a PyInstaller crash dialog reading
    # "No module named 'lockhunter'" over a traceback, from an .exe that had
    # been built and reported as a success. Both build scripts now refuse to
    # start without the folder; this is the last line of defence, and it also
    # covers a frozen exe that was built without it.
    _msg = (
        "Lock Hunter is missing part of itself.\n\n"
        "The 'lockhunter' folder must sit next to lock_hunter.py, WITH\n"
        "all of its sub-folders:\n\n"
        "    lock_hunter.py\n"
        "    lockhunter\\version.py\n"
        "    lockhunter\\assets.py\n"
        "    lockhunter\\paths.py, config.py, logging_setup.py, prefs.py,\n"
        "                pricing.py, errors.py, photo_scrub.py,\n"
        "                database.py, catalog.py, belts.py, runtime.py\n"
        "    lockhunter\\net\\   lockhunter\\text\\   lockhunter\\gui\\\n"
        "    lockhunter\\phone\\ lockhunter\\walled\\ lockhunter\\search\\\n"
        "    lockhunter\\services\\  lockhunter\\marketplaces\\\n\n"
        "If you unzipped the download, extract ALL of it, not just the .py\n"
        "file. If you are building the .exe, run the build from the folder\n"
        "that contains both - a build without it produces an .exe that\n"
        "cannot start and carries no version information.\n\n"
        "(python: %s)" % _e
    )
    _say(_msg, "Lock Hunter - incomplete installation")


# The version number, and NOTHING else. This import is deliberately narrow and
# deliberately first, because the two argv fast paths below it are build
# helpers that run BEFORE the .exe exists, on a machine that may have no
# third-party packages installed at all. "DEVELOPER ONLY - Build EXE.bat" calls
#
#     python lock_hunter.py --write-version-file "version_info.txt"
#     python lock_hunter.py --extract-icon "_built_icon.ico"
#
# and both must succeed with nothing but the standard library. Importing the
# whole package up here instead dragged requests / curl_cffi / PIL in with it,
# so a machine that only needed to write a text file got "missing a required
# library" and exit 2, and the build stopped on a message about a broken
# install. lockhunter.version, lockhunter.assets and lockhunter.config are
# stdlib-only by design; tests/test_entrypoints.py runs both fast paths with
# every third-party import blocked, so this cannot quietly regress again.
try:
    from lockhunter.version import VERSION
except Exception as _e:                         # pragma: no cover
    _incomplete_install(_e)


import json
import os
import platform
import re
import shutil
import socket
import sqlite3
import sys
import threading
import time
import traceback
import queue
import datetime
import webbrowser
import urllib.parse
import concurrent.futures

# Headless build helper: `python lock_hunter.py --write-version-file [out.txt]`
# emits a PyInstaller VSVersionInfo file so the built .exe carries proper
# Windows version metadata (CompanyName / ProductName / FileVersion). Bare
# PyInstaller onefile exes with NO version resource are a classic antivirus /
# Safe-Browsing heuristic trigger; embedding real metadata (plus code signing)
# is one of the main mitigations.
if __name__ == "__main__" and len(sys.argv) > 1 \
        and sys.argv[1] == "--write-version-file":
    _out = sys.argv[2] if len(sys.argv) > 2 else "version_info.txt"
    _p = (VERSION.split(".") + ["0", "0", "0"])[:3]
    _t = "({0}, {1}, {2}, 0)".format(*(int(x or 0) for x in _p))
    _vi = (
        "VSVersionInfo(\n"
        "  ffi=FixedFileInfo(\n"
        "    filevers=" + _t + ", prodvers=" + _t + ",\n"
        "    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,\n"
        "    subtype=0x0, date=(0, 0)),\n"
        "  kids=[\n"
        "    StringFileInfo([StringTable('040904B0', [\n"
        "      StringStruct('CompanyName', 'Lock Hunter (open source)'),\n"
        "      StringStruct('FileDescription',\n"
        "                   'Lock Hunter - LPU lock marketplace search'),\n"
        "      StringStruct('FileVersion', '" + VERSION + "'),\n"
        "      StringStruct('InternalName', 'LockHunter'),\n"
        "      StringStruct('OriginalFilename', 'LockHunter.exe'),\n"
        "      StringStruct('ProductName', 'Lock Hunter'),\n"
        "      StringStruct('ProductVersion', '" + VERSION + "'),\n"
        "      StringStruct('LegalCopyright',\n"
        "                   'MIT License - "
        "github.com/ckaralis85-spec/LockHunter')])]),\n"
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n")
    with open(_out, "w", encoding="ascii") as _f:
        _f.write(_vi)
    sys.exit(0)

# Headless build helper: `python lock_hunter.py --extract-icon [out.ico]` writes
# the embedded LPU icon to a file and exits, WITHOUT importing tkinter or
# starting the GUI. "Install LockHunter.bat" uses this so the built .exe gets the
# proper file icon even when no external assets folder is present.
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--extract-icon":
    # v7.0.3: ask the module that owns the data. This used to open its OWN
    # source file and regex-scrape `_ICO_B64 = (...)` out of it, which meant
    # that moving the constant anywhere broke the build SILENTLY: the regex
    # matched nothing, this handler exited 1, and "Install LockHunter.bat"
    # carried on and produced an .exe with no icon. tests/test_entrypoints.py
    # now compares the output against a golden file byte for byte.
    _out = sys.argv[2] if len(sys.argv) > 2 else "_built_icon.ico"
    try:
        from lockhunter.assets import asset_bytes as _asset_bytes
        _data = _asset_bytes("lpu_icon.ico")
        if not _data:
            raise RuntimeError("no embedded lpu_icon.ico")
        with open(_out, "wb") as _f:
            _f.write(_data)
        sys.exit(0)
    except Exception as _ex:
        sys.stderr.write(f"icon extract failed: {_ex}\n")
        sys.exit(1)


try:
    # EVERY OTHER part of the package is imported here — not just the version
    # number above — so that
    # a half-extracted folder is caught by the message below instead of by a
    # raw ModuleNotFoundError traceback.
    #
    # It catches Exception, not ImportError. A file that is present but
    # CORRUPT — zero bytes from a half-written extraction, or truncated by
    # an interrupted download — raises SyntaxError, and an ImportError-only
    # handler let that through as the same raw traceback this guard exists
    # to replace.
    import lockhunter.assets  # noqa: F401
    import lockhunter.belts  # noqa: F401
    import lockhunter.catalog  # noqa: F401
    import lockhunter.config  # noqa: F401
    import lockhunter.database  # noqa: F401
    import lockhunter.errors  # noqa: F401
    import lockhunter.logging_setup  # noqa: F401
    import lockhunter.paths  # noqa: F401
    import lockhunter.photo_scrub  # noqa: F401
    import lockhunter.prefs  # noqa: F401
    import lockhunter.pricing  # noqa: F401
    import lockhunter.runtime  # noqa: F401
    import lockhunter.version  # noqa: F401
    import lockhunter.walled.bridge  # noqa: F401
    import lockhunter.net.transport  # noqa: F401
    import lockhunter.text.html_extract  # noqa: F401
    import lockhunter.text.location  # noqa: F401
    import lockhunter.text.lock_filter  # noqa: F401
    import lockhunter.text.normalise  # noqa: F401
    import lockhunter.text.search_terms  # noqa: F401
    import lockhunter.text.urls  # noqa: F401
    import lockhunter.services.bazaar  # noqa: F401
    import lockhunter.services.diagnostics  # noqa: F401
    import lockhunter.services.lpu_profile  # noqa: F401
    import lockhunter.services.owners  # noqa: F401
    import lockhunter.services.translation  # noqa: F401
    import lockhunter.services.updates  # noqa: F401
    import lockhunter.services.verify  # noqa: F401
    import lockhunter.services.wishlist_baseline  # noqa: F401
    import lockhunter.gui.dialogs  # noqa: F401
    import lockhunter.search.ai  # noqa: F401
    import lockhunter.marketplaces.probes  # noqa: F401
    import lockhunter.phone.api  # noqa: F401
    import lockhunter.phone.mdns  # noqa: F401
    import lockhunter.phone.search  # noqa: F401
    import lockhunter.phone.server  # noqa: F401
except Exception as _e:                         # pragma: no cover
    _incomplete_install(_e)

import types as _types                             # noqa: E402

# The kernel every other part of the app stands on: where files live, how the
# log is written, how config is read and saved. Imported here — before any
# other application code — because module-level statements further down build
# paths out of APP_DIR, and because the two argv fast paths above run on
# machines with no Tk and must reach resource_path without pulling in the GUI.
# The same guard as above, around the re-exports. Every one of these is a
# name from a module that has already imported cleanly — but "imported
# cleanly" is not the same as "is complete". A ZERO-LENGTH file (a
# half-written extraction, a file an antivirus emptied) imports perfectly
# and defines nothing, so the failure lands here, on a `from ... import`
# that cannot find its name. Outside a guard that reached the user as
# "ImportError: cannot import name ..." over a traceback.
try:
    from lockhunter import assets as _lh_assets          # noqa: E402
    from lockhunter import config as _lh_config          # noqa: E402
    from lockhunter import logging_setup as _lh_logging  # noqa: E402
    from lockhunter import paths as _lh_paths            # noqa: E402
    from lockhunter.net import transport as _lh_transport       # noqa: E402
    from lockhunter.text import html_extract as _lh_html        # noqa: E402
    from lockhunter import prefs as _lh_prefs            # noqa: E402
    from lockhunter import pricing as _lh_pricing        # noqa: E402
    from lockhunter.marketplaces import probes as _lh_probes    # noqa: E402
    from lockhunter.text import normalise as _lh_normalise      # noqa: E402
    from lockhunter.text import lock_filter as _lh_lockfilter  # noqa: E402
    from lockhunter.text import location as _lh_location        # noqa: E402
    from lockhunter.text import urls as _lh_urls                # noqa: E402
    from lockhunter.text import search_terms as _lh_terms       # noqa: E402
    from lockhunter import errors as _lh_errors          # noqa: E402
    from lockhunter import photo_scrub as _lh_scrub      # noqa: E402
    from lockhunter.phone import mdns as _lh_mdns        # noqa: E402
    from lockhunter.phone import search as _lh_psearch   # noqa: E402
    from lockhunter.phone import server as _lh_pserver   # noqa: E402
    from lockhunter.walled import bridge as _lh_walled   # noqa: E402
    from lockhunter import belts as _lhm_0  # noqa: E402
    from lockhunter import catalog as _lhm_1  # noqa: E402
    from lockhunter import database as _lhm_2  # noqa: E402
    from lockhunter.gui import dialogs as _lhm_3  # noqa: E402
    from lockhunter.phone import api as _lhm_4  # noqa: E402
    from lockhunter import runtime as _lhm_5  # noqa: E402
    from lockhunter.search import ai as _lhm_6  # noqa: E402
    from lockhunter.services import bazaar as _lhm_7  # noqa: E402
    from lockhunter.services import diagnostics as _lhm_8  # noqa: E402
    from lockhunter.services import lpu_profile as _lhm_9  # noqa: E402
    from lockhunter.services import owners as _lhm_10  # noqa: E402
    from lockhunter.services import translation as _lhm_11  # noqa: E402
    from lockhunter.services import updates as _lhm_12  # noqa: E402
    from lockhunter.services import verify as _lhm_13  # noqa: E402
    from lockhunter.services import wishlist_baseline as _lhm_14  # noqa: E402
    from lockhunter.paths import (                       # noqa: E402
        APP_DIR, APP_ROOT, CFG_PATH, CRASH_LOG_PATH, DB_PATH, IMG_DIR, LOG_PATH,
        _materialize_embedded_asset, ensure_dirs, resource_path,
    )
    from lockhunter.logging_setup import (               # noqa: E402
        _log_diag, _rotate_log, log, write_crash_log,
    )
    from lockhunter.config import (                      # noqa: E402
        _CFG_LOCK, _write_json_atomic, load_cfg, save_cfg,
    )
    from lockhunter.prefs import _SHIPTO                  # noqa: E402
    from lockhunter.marketplaces.probes import (           # noqa: E402
        BAZAAR_DATA_URLS, EBAY_BROWSE_URL, EBAY_OAUTH_URL, EBAY_SCOPE,
        ORIGIN_EBAY, ORIGIN_EBAY_MKT, _EBAY_GLOBAL,
        _EBAY_MKT_GLOBAL, _EBAY_MKT_META, _EBAY_REWRITE_MARKERS,
        _EBAY_ZERO_COUNT_RE, _FB_CORE, _FB_HEADERS, _FB_MARKETS,
        _FB_MAX_MARKETS, _FB_MAX_PER_HOUR, _FB_ORIGIN_PREF, _FB_TIMEOUT,
        _FB_WINDOW_MIN, _LBC_MAX_PAGES, _LBC_PAGE_PAUSE, _LBC_SESS,
        _NATIVE_LOCK_WORD, _OLX_CUR, _OLX_DOMAINS, _ORIGIN_NATIVE,
        _PROBE_STATS, _PROBE_STATS_LOCK, _YJP_SESS, _bazaar_cache,
        _bazaar_dataset, _bazaar_fetch_one, _bz_belt, _bz_lock_id,
        _bz_lockname, _bz_make, _bz_model, _bz_price, _bz_profile_url,
        _bz_seller, _bz_url,
        _ebay_api_params, _ebay_credentials, _ebay_cut_rewrite, _ebay_get,
        _ebay_session, _ebay_ships_to, _ebay_token, _ebay_token_cache,
        _ebay_zero_results, _fb_extract, _fb_markets_for, _fb_photo,
        _fb_session, _fb_walk_listings, _flatten_bazaar_entries,
        _generic_probe, _lbc_fetch, _lbc_reset_session, _parse_2dehands,
        batch_block_arm, batch_block_disarm, batch_block_drop_reason,
        batch_block_dropped,
        _parse_avito, _parse_blocket, _parse_buyee, _parse_catawiki,
        _parse_delcampe, _parse_ebay_api_items, _parse_ebay_search,
        _parse_ebay_search_diag, _parse_ebay_search_loose,
        _parse_ebay_search_strict, _parse_etsy, _parse_finn, _parse_govdeals,
        _parse_gumtree, _parse_huuto, _parse_huuto_api, _parse_kleinanzeigen,
        _parse_leboncoin, _parse_liveauctioneers, _parse_maltapark,
        _parse_marktplaats, _parse_mercari_jp, _parse_milanuncios, _parse_olx,
        _parse_recommerce, _parse_ricardo, _parse_shopgoodwill,
        _parse_skelbiu, _parse_subito, _parse_taobao, _parse_tori,
        _parse_tradera, _parse_wallapop, _parse_willhaben, _parse_yad2,
        _parse_yahoo_jp, _probe_stats_note, _probe_stats_reset,
        _probe_summary_lines, _query_variants, _search_bazos,
        _warm_session_fetch, _yjp_fetch, ebay_api_enabled,
        run_extra_marketplace_probes, search_2dehands_direct,
        search_allegro_direct, search_avito_direct, search_bazaar_direct,
        search_bazaraki_direct, search_bazos_cz_direct,
        search_bazos_sk_direct, search_bland_direct, search_blocket_direct,
        search_buyee_direct, search_catawiki_direct, search_dba_direct,
        search_delcampe_direct, search_ebay_api,
        search_ebay_direct, search_etsy_direct, search_facebook_marketplace,
        search_finn_direct, search_govdeals_direct, search_gumtree_au_direct,
        search_gumtree_uk_direct, search_huuto_direct, search_jofogas_direct,
        search_kleinanzeigen_direct, search_kufar_direct,
        search_kupujem_direct, search_leboncoin_direct,
        search_liveauctioneers_direct, search_maltapark_direct,
        search_marktplaats_direct, search_mercadolibre_direct,
        search_mercari_jp_direct, search_milanuncios_direct,
        search_njuskalo_direct, search_olx_direct, search_osta_direct,
        search_ricardo_direct, search_sahibinden_direct,
        search_shopgoodwill_direct,
        search_sscom_direct, search_subito_direct, search_taobao_direct,
        search_tori_direct, search_trademe_direct, search_tradera_direct,
        search_vinted_direct, search_wallapop_direct, search_willhaben_direct,
        search_yad2_direct, search_yahoo_jp_direct,
    )
    from lockhunter.pricing import (                      # noqa: E402
        RATES_URL, _AMBIGUOUS_CUR_SYMBOLS, _CUR_CODES, _CUR_SYMBOLS,
        _DEAL_FACTOR, _DEAL_MIN_POINTS, _EBAY_TLD_CURRENCY, _OLX_TLD_CURRENCY,
        _SITE_CURRENCY, _median, _parse_price, _parse_price_bound,
        _rates_cache, _resolve_currency, _site_currency, _usd_estimate,
        _usd_rates,
    )
    from lockhunter.errors import (                       # noqa: E402
        ProfileApiError, ProfileKeyRejected,
    )
    from lockhunter.phone.mdns import (                   # noqa: E402
        _MDNSResponder, _dns_decode_name, _dns_encode_name,
        _mdns_build_response, _mdns_query_names,
    )
    from lockhunter.phone.search import _run_phone_search  # noqa: E402
    from lockhunter.photo_scrub import (                  # noqa: E402
        _SCRUB_EXPIRE_DAYS, _SCRUB_JEWELRY_RE, _SCRUB_JUNK_RE, _SCRUB_LOCKANY_RE,
        _SCRUB_LOCKISH_RE, _SCRUB_PAD_RE, _SCRUB_PAGE_CAP, _SCRUB_QTY_RE,
        _SCRUB_QUERIES, _SCRUB_SITES, _SCRUB_STOP_STATUSES, _SCRUB_THUMB_CAP,
        _SCRUB_WITH_RE, _looks_like_image, _scrub_classify, _scrub_conn,
        _scrub_img_for_link, _scrub_is_accompaniment, _scrub_parse,
        _scrub_price_for_link, _scrub_prune, _scrub_purge_all, _scrub_rows,
        _scrub_save_thumb, _scrub_should_purge, _scrub_thumb_name,
        _valid_scrub_time, fb_slice_due, fb_slice_plan, fb_slice_sites,
        run_photo_scrub,
        scrub_due, write_scrub_gallery,
    )
    from lockhunter.phone.server import _PhoneServer      # noqa: E402
    from lockhunter.walled.bridge import (                # noqa: E402
        _WALLED_HUNT_CAP, _WALLED_SEARCHES, _WalledBridge,
        _walled_sites_phrase, _walled_targets,
    )
    from lockhunter.belts import (                # noqa: E402
        BELT_RANK, CANONICAL_BELTS, _BELT_COLORS, _UNRANKED_GREY,
        _belt_bar_color, _belt_rank, _belt_swatch_color, _canonical_belt,
        _compare_display_row, _compare_filter, _compare_mode_ok, _disp_belt,
        _lock_id_from_page, _rarity_level, _rarity_stars, COMPARE_MODES,
        COMPARE_MODE_DEFAULT,
    )
    from lockhunter.catalog import (                # noqa: E402
        LPU_DATASET_URLS, LPU_OWNERCOUNT_URLS, _CATALOG_PRUNE_FLOOR,
        _lpu_slug, _parse_owncounts, _sync_from_lpu_dataset,
        _upsert_catalog_rows, sync_lpu_catalog,
    )
    from lockhunter.database import (                # noqa: E402
        CUSTOM_ID_PREFIX, _HEALTH_MIN_FRAC, _HEALTH_MIN_LOCKS, _HEALTH_MIN_OK,
        _HEALTH_MIN_RATE, _HEALTH_MIN_SITES, _HEALTH_ZERO_STREAK,
        _POSTED_MONTHS, _insert_listing_row, _posted_cutoff_iso,
        _prune_image_cache, _prune_listing_history, _row_is_old,
        _same_name_lock_ids, add_custom_lock, broken_sites,
        catalog_ids_for_name, clear_hidden, custom_lock_rows, db,
        hidden_count, hide_listings, init_db, priority_lock_ids,
        priority_lock_names, purge_junk_price_history, reconcile_custom_locks,
        record_site_health, remove_custom_locks, set_priority_locks,
        take_newly_broken_sites,
    )
    from lockhunter.gui.dialogs import (                # noqa: E402
        _single_instance_notice,
    )
    from lockhunter.phone.api import (                # noqa: E402
        _phone_collection, _phone_fetch_profile, _phone_hidden_urls,
        _phone_hide_url, _phone_medians, _phone_priority_list, _phone_rarity,
        _phone_record_results, _phone_wishlist_list,
    )
    from lockhunter.runtime import (                # noqa: E402
        _OPEN_LISTINGS_MAX, _SINGLE, _SINGLE_HELLO, _SINGLE_HELLO_V,
        _SINGLE_OK, _SINGLE_OK_V, _SINGLE_PORT, _SingleInstanceState, _lan_ip,
        _leave_bundle_dir, _refresh_desktop_shortcuts, _refresh_stable_icons,
        _single_instance_acquire, _single_instance_serve,
        _single_instance_signal, _single_knock, _sweep_stale_bundle_dirs,
        open_local_file, open_url,
    )
    from lockhunter.search.ai import (                # noqa: E402
        API_URL, API_VERSION, COUNTRY_MARKETS, GLOBAL_MARKET_URLS,
        MARKET_SEARCH_URLS, MODEL, SECONDHAND_SITES, _LOCK_CONTEXT_FILTER,
        _looks_like_claude_key, _market_urls, _offer_image,
        _parse_listings_json, build_prompt, call_claude,
    )
    from lockhunter.services.bazaar import (                # noqa: E402
        BAZAAR_URL, _BZ_SNAP_VER, _THUMB_CACHE_MAX, _bazaar_entry_key,
        _lru_put, bazaar_entries_for_lock, bazaar_entries_for_lock_id,
    )
    from lockhunter.services.diagnostics import (                # noqa: E402
        build_help_report,
    )
    from lockhunter.services.lpu_profile import (                # noqa: E402
        LPU_APP_TOKEN, LPU_PROFILE_API, LPU_USER_API, _OTHER_PROFILE_CACHE,
        _OTHER_PROFILE_CACHE_LOCK, _OTHER_PROFILE_CACHE_TTL, _PROFILE_TRIM,
        _RE_BARE_UID, _RE_ID_PARAM, _RE_PROFILE_PATH, _lpu_api_ids,
        _lpu_api_payload, _other_profile_cached, _profile_ids_new,
        _set_shipto_country, canonical_profile_url, extract_profile_uid,
        fetch_other_profile, fetch_profile_via_api, import_lpu_profile,
        resolve_collector, save_profile,
    )
    from lockhunter.services.owners import (                # noqa: E402
        LEADERBOARD_URL, _is_no_display_name, _owners_cache_path,
        fetch_leaderboard, load_owners_cache, load_top_owners,
        save_owners_cache,
    )
    from lockhunter.services.translation import (                # noqa: E402
        _COUNTRY_LANG, _TRANSLATE_CACHE, _TRANSLATE_FAILED, _TRANSLATE_TARGET,
        _TRANSLATE_URL, _extract_gtx, _needs_translation,
        _set_translate_target, _translate_batch_request,
        translate_titles_free,
    )
    from lockhunter.services.updates import (                # noqa: E402
        GITHUB_ISSUES_URL, GITHUB_LATEST_API, GITHUB_RELEASES_PAGE,
        GITHUB_REPO, LPU_LEADERBOARD_URL, _latest_from_text, _version_tuple,
        bump_version, find_latest_version,
    )
    from lockhunter.services.verify import (                # noqa: E402
        _DEAD_MARKERS, _EBAY_LIVE_SIGNALS, _ENDED_MARKERS, _verify_listing,
        verify_listings,
    )
    from lockhunter.services.wishlist_baseline import (                # noqa: E402
        _WL_SEEN_VER, _wl_has_baseline, _wl_load_seen, _wl_record_run,
        _wl_save_seen, _wl_seen_path,
    )
    from lockhunter.text.lock_filter import (             # noqa: E402
        _KEYBLANK_RAW, _KEYBLANK_TERMS, _KEY_ACCESSORY_PHRASES,
        _KEY_INCL_PADDED, _KEY_INCL_RAW, _KEY_INCL_SUB, _LOCK_COMPOUND_STEMS,
        _LOCK_CONTEXT_WORDS, _LOCK_GENERIC_WORDS, _LOCK_JUNK_PHRASES,
        _LOCK_PREFIX_STEMS, _LOCK_WORDS_CYRILLIC, _MODEL_NAME_RE,
        _NORDIC_MARKERS, _PARTS_ONLY_TERMS, _PARTS_WITH_LOCK,
        _SAFE_LOCK_PHRASES, _SEARCH_LOCKWORD_MEMO, _TITLE_GLOSSARY,
        _TITLE_GLOSSARY_RAW, _WRONG_CATEGORY_STEMS, _WRONG_CATEGORY_TERMS,
        _glossed_title, _has_lock_context, _is_key_blank, _is_parts_only,
        _looks_like_lock_listing, _search_has_lock_word,
        _title_is_the_named_lock, _wrong_product_category,
    )
    from lockhunter.text.location import (                # noqa: E402
        _COUNTRY_META, _ISO2_DISPLAY, _SITE_DEFAULT_LOCATION,
        _UK_LOCATION_FORMS, _US_LOCATION_FORMS, _default_location,
        _display_location,
    )
    from lockhunter.text.urls import (                    # noqa: E402
        _EBAY_ITM_RE, _TRACKING_PARAMS, _canon_ebay_url, _canon_listing_url,
        _pkey,
    )
    from lockhunter.text.search_terms import (            # noqa: E402
        _CATALOG_OVERRIDES, _broaden_lock_name, _search_terms,
        _split_catalog_names,
    )
    from lockhunter.text.normalise import (               # noqa: E402
        _ALIAS_CANON, _ALIAS_INDEX, _BRAND_ALIASES, _COMPACT_FILLER,
        _COMPACT_FILLER_SET, _COMPACT_LENS, _COMPACT_MAX_WORD, _COMPACT_MEMO,
        _LOOSE_TOKENS, _SEAM_BOUND_MEMO, _SEAM_PAT_MEMO, _SIZE_DELIM_RE,
        _SIZE_SEAM, BRAND_ORIGINS, _alias_variants, _canon_aliases,
        _compact_spelling, _fold, _lock_tokens, _match_tokens, _norm_posted_at,
        _norm_sizes, _only_in_part_number, _origin_for_lock, _plain_finditer,
        _seam_bounded, _seam_bounded_spans, _seam_finditer, _seam_pattern,
        _title_words, _token_occurs,
    )
    from lockhunter.text.html_extract import (            # noqa: E402
        _ATTR_VAL, _IMG_JUNK, _MP_AMT, _MP_CUR_PRE, _MP_CUR_SUF, _anchor_scan,
        _attr_val, _clean_img_url, _enrich_prices_from_html,
        _find_listing_link_pos, _first_image_url, _img_near_link,
        _jsonld_products, _ld_or_anchor, _mp_price_near, _mp_price_scan,
        _offer_price, _sanitize_title, _script_json_blobs, _strip_css_junk,
        _unescape_entities,
    )
    from lockhunter.net.transport import (               # noqa: E402
        PROBE_TIMEOUT, _BLOCK_PHRASES, _BROWSER_UA, _MP_UA, _SCRAPE_HEADERS,
        _curl_cffi_active, _looks_blocked, _scrape_get, _scrape_transports,
    )
except Exception as _e:                              # pragma: no cover
    _incomplete_install(_e)

# --- the façade ------------------------------------------------------------
#
# Everything above is re-exported: the application and 27 test suites refer to
# these names as lock_hunter.log, lock_hunter.DB_PATH and so on, and
# tests/test_public_surface.py holds that contract.
#
# Re-exporting by value is not enough, because assigning to one of these names
# is a load-bearing seam. `lh.DB_PATH = tmp/t.db` is how nineteen suites get a
# scratch database instead of the developer's real ~/.lockhunter, and
# `lh._scrape_get = fake` is how every probe suite fakes the network. While
# all of this lived in one module those assignments simply worked: one
# namespace, one copy of each name. Split across a package, an assignment
# updates lock_hunter's copy and nothing else — the app goes on using the real
# database and the real network, the test still passes its own assertions
# about the value it just set, and the estate quietly stops testing anything.
#
# So an assignment here is written through to every package module that is
# currently holding the SAME object under that name. Matching on identity is
# what makes it precise: a module that has its own unrelated `_fold` is left
# alone, and a module imported later is picked up automatically, because the
# walk happens at assignment time rather than once at import.
#
# Module objects are skipped: rebinding `lh.os` across the package is never
# what anyone means.
#
# The one thing this cannot preserve is the trick of restoring a patched
# function by `del sys.modules["lock_hunter"]` and re-importing: the patch now
# reaches the package, which the re-import does not reload. Keep the reference
# from before the patch instead.
_MISSING = object()


def _package_modules():
    """Every lockhunter.* module currently imported."""
    return [m for n, m in list(_sys.modules.items())
            if m is not None
            and (n == "lockhunter" or n.startswith("lockhunter."))]


def _package_home():
    """{name: [modules holding the same object this module does]} — the
    write-through map, computed on demand. tests/test_kernel.py asserts it
    covers everything, which is how a name that stopped being reachable would
    be noticed."""
    home = {}
    for m in _package_modules():
        for n, v in list(vars(m).items()):
            if n.startswith("__") or isinstance(v, _types.ModuleType):
                continue
            if globals().get(n, _MISSING) is v:
                home.setdefault(n, []).append(m)
    return home


class _FacadeModule(_types.ModuleType):
    """lock_hunter.X = v also sets X on every package module holding that X.

    Reads inside this file stay ordinary global lookups — fast, and they work
    from inside functions, which a module-level __getattr__ would not."""

    def __setattr__(self, name, value):
        old = self.__dict__.get(name, _MISSING)
        if old is not _MISSING and not isinstance(old, _types.ModuleType):
            for m in _package_modules():
                if m.__dict__.get(name, _MISSING) is old:
                    setattr(m, name, value)
        object.__setattr__(self, name, value)


# Loaded normally this module is always registered. Loaded by
# spec_from_file_location WITHOUT being put in sys.modules first — which the
# stdlib allows — it is not, and indexing sys.modules raised KeyError while
# the module was still executing. Degrade to a plain module: every name is
# still re-exported and readable, only the write-through seam is absent.
_self = _sys.modules.get(__name__)
if _self is not None:
    _self.__class__ = _FacadeModule

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
    from tkinter import font as tkfont
except ImportError:
    # The shipped .exe always bundles Tk; this only helps someone running from
    # source on a Python built without it (some minimal Linux installs).
    raise SystemExit(
        "Missing Tk GUI toolkit. On most systems it ships with Python; on "
        "Debian/Ubuntu install it with:  sudo apt install python3-tk")

try:
    import requests
except ImportError:
    raise SystemExit("Missing dependency: pip install requests")

try:
    from PIL import Image, ImageTk
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False   # app still works, just no thumbnails



















































































































































































                           # target language (per session; dropped when the
                           # target language changes — see _set_translate_target)
                           # refreshes (prevents a retry loop hammering the
                           # endpoint); cleared when the target language changes

















































































































































# LPU DATA RULE (v7.0.1): Lock Hunter does not talk to lpubelts.com's database
# backend at all — LPU asked third-party tools to stop reading it, and every
# reader that once did (single-document, batch, query, collection listing,
# anonymous sign-in, config discovery) was removed from this file in v7.0.1.
# Member collections come ONLY from LPU's own service — v8.0.4: the new user
# API (LPU_USER_API, open) with the old token'd LPU_PROFILE_API as the
# transition fallback, both further down. Never LPU's database. Keep it so.

# ---------------------------------------------------------------- storage











                                # every row of a lock, and this runs per row















#                           it must have produced something in at least this
#                           share of the sweeps where it was judged







































# ---------------------------------------------------------------- LPU sync























# ---------------------------------------------------------------- Lock Bazaar



















                   # snapshot is re-baselined silently instead of mis-diffed.














# ------------------------------------------------------- LPU profile import






























































# ---------------------------------------------------------------- Claude










# ---------------------------------------------------------------- GUI

def _xl_safe(value):
    """Stop a scraped string being read back as a FORMULA by Excel.

    openpyxl stores a leading "=" as data_type "f" — a real formula, not text
    — and the app offers to open the file straight afterwards. A marketplace
    title is attacker-controlled free text, so =HYPERLINK(...) and
    =WEBSERVICE(...) in a listing name become live cells in the user's
    spreadsheet. A leading apostrophe is Excel's own escape and is not shown
    in the cell. + - @ and the two tab/CR forms are included because Excel
    treats them as formula starts too."""
    if not isinstance(value, str):
        return value
    if value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value

class FlatButton(tk.Frame):
    """A modern flat button drawn with a tk.Label so we fully control the
    look (rounded feel via padding, hover/press states, disabled styling).
    ttk buttons can't be styled this cleanly across platforms."""
    def __init__(self, master, text, command=None, kind="primary", **kw):
        # Resolve the palette. Normally the enclosing toplevel is the main
        # LockHunter window (which carries the C_* colors). But when a button
        # is placed inside a secondary Toplevel dialog, that toplevel does NOT
        # have the C_* attributes — so fall back to the LockHunter class, which
        # defines them. This is what makes buttons render inside dialogs.
        colors = master.winfo_toplevel()
        if not hasattr(colors, "C_ACCENT"):
            colors = LockHunter
        self._top = colors
        self._c = {
            "primary": (colors.C_ACCENT, "#20140a", colors.C_ACCENT2),
            "ghost":   (colors.C_PANEL2, colors.C_TEXT, colors.C_LINE),
            "subtle":  (colors.C_PANEL2, colors.C_TEXT, colors.C_LINE),
            # outline: transparent-ish body with amber text — used for the
            # action buttons that toggle enabled/disabled, so the enabled
            # state reads clearly as "active" (amber) vs greyed when off.
            "outline": (colors.C_PANEL2, colors.C_ACCENT, colors.C_LINE),
        }[kind]
        bg, fg, hover = self._c
        super().__init__(master, bg=bg, highlightthickness=1,
                         highlightbackground=colors.C_LINE,
                         highlightcolor=colors.C_LINE, bd=0, **kw)
        self._bg, self._fg, self._hover = bg, fg, hover
        self._kind = kind
        self._enabled = True
        self.command = command
        self.lbl = tk.Label(self, text=text, bg=bg, fg=fg,
                            font=("Segoe UI Semibold", 10), padx=16, pady=7,
                            cursor="hand2")
        self.lbl.pack(fill="both", expand=True)
        for w in (self, self.lbl):
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
            w.bind("<Button-1>", self._on_press)
            w.bind("<ButtonRelease-1>", self._on_release)

    def _on_enter(self, _=None):
        if self._enabled:
            self.configure(bg=self._hover); self.lbl.configure(bg=self._hover)
    def _on_leave(self, _=None):
        if self._enabled:
            self.configure(bg=self._bg); self.lbl.configure(bg=self._bg)
    def _on_press(self, _=None):
        if self._enabled:
            self._pressed = True
            self.lbl.configure(padx=16, pady=8)
    def _on_release(self, evt=None):
        was = getattr(self, "_pressed", False)
        self._pressed = False
        if not (self._enabled and self.command and was):
            return          # stray release, or the press happened elsewhere
        self.lbl.configure(padx=16, pady=7)
        # Dragging off a button before letting go is how every real button is
        # cancelled. Tk's implicit grab still delivers the release here, with
        # coordinates outside the widget — so check them.
        try:
            w, h = self.winfo_width(), self.winfo_height()
            x, y = evt.x, evt.y
            if evt.widget is self.lbl:
                x += self.lbl.winfo_x()
                y += self.lbl.winfo_y()
            if not (0 <= x < w and 0 <= y < h):
                return
        except Exception:
            pass
        self.command()

    def set_enabled(self, on):
        self._enabled = bool(on)
        top = self._top
        if self._enabled:
            self.configure(bg=self._bg, highlightbackground=top.C_ACCENT
                           if self._kind == "outline" else top.C_LINE)
            self.lbl.configure(bg=self._bg, fg=self._fg, cursor="hand2")
        else:
            # dimmer than the panel so it clearly reads as inactive
            self.configure(bg=top.C_PANEL, highlightbackground=top.C_LINE)
            self.lbl.configure(bg=top.C_PANEL, fg=top.C_MUTE, cursor="arrow")

    def set_highlight(self, color):
        """Enable the button and colour its text/border with `color`
        (e.g. light blue when a Lock Bazaar match is found)."""
        self._enabled = True
        self._fg = color
        self.configure(bg=self._bg, highlightbackground=color)
        self.lbl.configure(bg=self._bg, fg=color, cursor="hand2")
    # ttk-compatible shims so existing enable/disable calls keep working
    def config(self, **kw):
        if "state" in kw:
            self.set_enabled(kw.pop("state") != "disabled")
        if "text" in kw:
            self.lbl.configure(text=kw.pop("text"))
        if kw:
            super().configure(**kw)
    configure = config
    def __setitem__(self, k, v): self.config(**{k: v})
    def __getitem__(self, k):
        if k == "state":
            return "normal" if self._enabled else "disabled"
        return super().__getitem__(k)


class Tooltip:
    """A lightweight hover tooltip: a borderless Toplevel that appears after a
    short delay when the pointer enters a widget and hides when it leaves.

    It binds with add="+" so it never clobbers a widget's own <Enter>/<Leave>
    handlers, and it deliberately works on DISABLED widgets too — a greyed-out
    FlatButton still receives the crossing events, which is the whole point:
    several of these explain a button precisely while it is greyed out. Because
    a FlatButton is a frame with a child label, the enter/leave handlers are
    bound across the whole widget subtree and the hide is debounced, so moving
    between the frame and its label doesn't make the tip flicker."""
    def __init__(self, widget, text, wraplength=360, delay=450):
        self.widget = widget
        self.text = text
        self.wraplength = wraplength
        self.delay = delay
        self._show_after = None
        self._hide_after = None
        self._tip = None
        self._bind(widget)

    def _bind(self, w):
        w.bind("<Enter>", self._on_enter, add="+")
        w.bind("<Leave>", self._on_leave, add="+")
        # dismiss on any click. <Button-1> is bound explicitly as well as the
        # generic <ButtonPress> because a FlatButton binds its own <Button-1>,
        # and Tk's most-specific-match rule would otherwise let that shadow the
        # generic one — so a left-click on a button wouldn't hide the tip.
        w.bind("<ButtonPress>", self._force_hide, add="+")
        w.bind("<Button-1>", self._force_hide, add="+")
        for ch in w.winfo_children():
            self._bind(ch)

    def set_text(self, text):
        """Update the tip text (e.g. when a button's meaning changes)."""
        self.text = text

    def _on_enter(self, _e=None):
        # cancel a pending hide first — this is what makes crossing from the
        # frame onto its child label (or back) not flicker the tip
        if self._hide_after is not None:
            try:
                self.widget.after_cancel(self._hide_after)
            except Exception:
                pass
            self._hide_after = None
        if self._tip is None and self._show_after is None:
            self._show_after = self.widget.after(self.delay, self._show)

    def _on_leave(self, _e=None):
        if self._show_after is not None:
            try:
                self.widget.after_cancel(self._show_after)
            except Exception:
                pass
            self._show_after = None
        # small grace period so a crossing into a child widget doesn't hide it
        if self._hide_after is None:
            self._hide_after = self.widget.after(120, self._force_hide)

    def _force_hide(self, _e=None):
        for attr in ("_show_after", "_hide_after"):
            v = getattr(self, attr)
            if v is not None:
                try:
                    self.widget.after_cancel(v)
                except Exception:
                    pass
                setattr(self, attr, None)
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None

    def _show(self):
        self._show_after = None
        if self._tip is not None or not self.text:
            return
        try:
            if not self.widget.winfo_ismapped():
                return
            x = self.widget.winfo_rootx() + 14
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except Exception:
            return
        colors = self.widget.winfo_toplevel()
        bg = getattr(colors, "C_PANEL2", "#272e35")
        fg = getattr(colors, "C_TEXT", "#eceef0")
        line = getattr(colors, "C_LINE", "#3a444d")
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.configure(bg=line)          # 1px border = the line colour showing through
        try:
            tip.wm_attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(tip, text=self.text, bg=bg, fg=fg, font=("Segoe UI", 9),
                 justify="left", wraplength=self.wraplength,
                 padx=10, pady=7).pack(padx=1, pady=1)
        tip.wm_geometry(f"+{x}+{y}")
        self._tip = tip








# ============================================================================
# Phone companion LAN server (Option: home-Wi-Fi live search) — v6.2.0
# ----------------------------------------------------------------------------
# ADDITIVE. Nothing here touches the existing loopback extension bridge
# (_WalledBridge, 127.0.0.1) or any existing search path. This is a SECOND
# server, bound to the LAN, that (a) serves the phone companion page and
# (b) runs the desktop's own free-search pipeline (eBay + top marketplaces,
# no AI, no Facebook) on behalf of the phone. Token-gated on every /api/*.
#
# This block is developed and tested standalone, then spliced verbatim into
# lock_hunter.py. In lock_hunter.py the names it calls (_search_terms,
# search_bazaar_direct, search_ebay_api, ebay_api_enabled, search_ebay_direct,
# run_extra_marketplace_probes, _origin_for_lock, _canon_listing_url, log)
# are module-level and already defined above it.
# ============================================================================

























# ---- minimal mDNS (Bonjour) responder: advertise ONE A record for a .local
# name so the phone can use http://lockhunter.local:<port> instead of the IP.
# Best-effort and fully guarded — if multicast can't be joined (locked-down
# network, another responder, no permission) it silently does nothing and the
# numeric IP path is unaffected. Pure build/parse functions are unit-tested.











# ============================================================================
# Photo scrub (v6.4.0) — nightly/manual GENERIC sweep of Tradera + Vinted +
# Leboncoin
# ----------------------------------------------------------------------------
# ADDITIVE. Searches a generic translated term ("hänglås", "lås") instead of a
# lock name, so listings with NO recognizable name — where the underpriced
# rarities hide — get collected as a browsable photo wall: thumbnail, USD
# price underneath, click-through to the listing. Results live in their own
# scrub_listings table (never touches the search-results `listings` table),
# thumbnails in their own capped cache folder, output is a self-contained
# HTML gallery.
#
# Reuses the app's proven machinery: _scrape_get transport, _parse_tradera /
# _ld_or_anchor parsers, _img_near_link thumbnail finder, _sanitize_title,
# _canon_listing_url dedupe keys, and _usd_rates/_usd_estimate conversion.
# Every network-ish dependency is injectable so the whole engine is testable
# offline (fetch=, sleep=, rates=, db_path=, thumbs_dir=, img_get=).
#
# Politeness is a design rule, not an option: one page every PACE seconds
# (jittered), a hard page cap per query, and an immediate stop for the whole
# site on any bot-wall status (403/429/503). Pagination is SELF-VALIDATING:
# candidate page parameters are tried and confirmed by content change — a
# page that repeats the previous page's listings ends the walk instead of
# looping on a wrong guess.
# ============================================================================

                                           # for the 12-site roster (the old
                                           # 4000 stripped photos from half
                                           # of Ferf's 8.5k-card gallery)















































class LockHunter(tk.Tk):
    # LPU Belt Explorer palette (deep slate + warm belt-buckle amber)
    C_BG = "#161a1e"      # app background (deeper for contrast with cards)
    C_PANEL = "#1e2429"   # cards / raised surfaces
    C_PANEL2 = "#272e35"  # card header / hover
    C_FIELD = "#0f1317"   # inputs / table body
    C_TEXT = "#eceef0"    # primary text
    # secondary text. Lightened from #8b939b, which measured 4.41:1 on the
    # C_PANEL2 header/status-bar surface — under the 4.5:1 WCAG AA floor for
    # text this small. #969ea6 clears it on every surface the app uses.
    C_MUTE = "#969ea6"    # secondary text
    C_ACCENT = "#e0a231"  # belt-buckle amber
    C_ACCENT2 = "#f0b445" # accent hover (brighter)
    C_LINE = "#333b43"    # borders / separators
    C_SEL = "#2f3841"     # selection
    C_BAZAAR = "#5cc8ff"  # light blue — Lock Bazaar "found" highlight
    C_DEAL = "#3fb950"    # green — "good price" (deal) row highlight
    C_BAD = "#f2545b"     # red — a marketplace that has stopped responding
    C_PRIORITY = "#5cc8ff"  # blue — locks you flagged as a priority

    def report_callback_exception(self, exc_type, exc_value, exc_tb):
        """Tk calls this when an exception escapes an event callback (a button
        click, a menu item, etc.). Instead of failing silently — the built .exe
        has no console — write a copy-pasteable crash log and tell the user
        where it is, then keep the app running."""
        path = write_crash_log(exc_type, exc_value, exc_tb, where="event callback")
        try:
            msg = "Something went wrong during that action.\n\n"
            if path:
                msg += ("A crash log was saved so it can be sent for a fix:\n"
                        f"{path}\n\n"
                        "Please open that file, copy everything in it, and send "
                        "it over.")
            else:
                msg += "Sorry — the details couldn't be saved this time."
            messagebox.showerror("Lock Hunter — unexpected error", msg)
        except Exception:
            pass

    def __init__(self):
        super().__init__()
        # On Windows, give the app its own taskbar identity so the taskbar
        # shows OUR icon (not the generic Python/host icon). Must be set before
        # the window is shown. Harmless / ignored on other platforms.
        try:
            if sys.platform.startswith("win"):
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "LockHunter.App")
        except Exception:
            pass
        self.title(f"Lock Hunter v{VERSION} — AI lock sourcing")
        # One startup line that settles "which transport did a walled site
        # see?" — without it, a 403/404 in the probe summary can't be told
        # apart between browser-TLS-refused and plain-requests-refused.
        try:
            log("Transport: curl_cffi "
                + ("ACTIVE (browser-TLS fingerprint)" if _curl_cffi_active()
                   else "NOT installed — plain-requests TLS only (bot walls "
                        "more likely; the installer normally adds it)"))
        except Exception:
            pass
        # Pick a window size that shows the whole UI, but never taller/wider
        # than the screen (leave room for the taskbar + title bar), then centre
        # it. This stops the bottom of the window (status bar, buttons) from
        # being pushed off the bottom of smaller screens, e.g. 1366x768 laptops.
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
        except Exception:
            sw, sh = 1280, 800
        want_w, want_h = 1200, 820
        w = min(want_w, max(900, sw - 60))
        h = min(want_h, max(560, sh - 96))   # keep clear of taskbar/title bar
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h - 48) // 2)        # bias slightly above dead-centre
        self.geometry(f"{w}x{h}+{x}+{y}")
        # Allow shrinking on small screens; keep a floor so it stays usable.
        self.minsize(900, min(560, max(480, sh - 120)))
        self._set_window_icon()
        ensure_dirs()
        _rotate_log()      # cap the log once per launch (atomic, best-effort)
        # cap the thumbnail cache in the background so startup stays snappy
        threading.Thread(target=_prune_image_cache, daemon=True).start()
        # A corrupt lockhunter.db used to raise straight out of __init__ and
        # show a generic "fatal error" dialog on EVERY launch, with no hint of
        # what was wrong. Name the problem and offer to move the bad file
        # aside so the app can start (collection re-imports in seconds).
        try:
            init_db()      # create tables + run migrations once
        except sqlite3.DatabaseError as e:
            self._recover_broken_db(e)
        self.cfg = load_cfg()
        # v7.0.1: the per-member LPU API key (v6.2.7 – v6.2.11) is not used
        # any more — Lock Hunter's own service token does the reading — so a
        # saved one is forgotten (it was the member's personal secret).
        if any(k in self.cfg for k in ("lpu_token", "lpu_key_prompted")):
            for k in ("lpu_token", "lpu_key_prompted"):
                self.cfg.pop(k, None)
            save_cfg(self.cfg)
            log("Forgot the saved per-member LPU API key (not used since "
                "v7.0.1)")
        # One-time: scrub non-lock rows collected into the price history by
        # older builds, so "Times seen" / "Typical price" / the deal median
        # start from clean data instead of hair products and film posters.
        if not self.cfg.get("history_purged_v511"):
            try:
                _c = db()
                _n = purge_junk_price_history(_c)
                _c.close()
                if _n:
                    log(f"Price history cleanup: removed {_n:,} non-lock "
                        "row(s) collected by earlier versions.")
            except Exception:
                pass          # never block startup on housekeeping
            self.cfg["history_purged_v511"] = True
            save_cfg(self.cfg)
        self._restore_window_geometry()   # reopen the way it was left
        _set_shipto_country(self.cfg.get("user_country") or "")
        self.q = queue.Queue()
        self._thumb_ref = None
        # One-time cleanup: remove the old 83-lock "sheet" seed that earlier
        # versions inserted, so the picker shows only real LPU catalog locks.
        # Guarded: a second instance holding a write lock past the busy_timeout
        # must not crash startup over a cosmetic cleanup.
        _conn = None
        try:
            _conn = db()
            _conn.execute("DELETE FROM locks WHERE source='sheet'")
            _conn.commit()
        except sqlite3.Error as _e:
            log(f"Startup sheet-seed cleanup skipped: {_e}")
        finally:
            if _conn is not None:
                try:
                    _conn.close()
                except sqlite3.Error:
                    pass
        self._apply_theme()
        self._build_ui()
        self._restore_results_sort()   # _build_ui reset the sort; reapply last
        self._reload_lock_names()
        self._refresh_table()
        self.after(150, self._poll)
        self.after(200, self._reapply_window_icon)   # re-assert icon once mapped
        # remember-the-window: the app exits hard (os._exit) after mainloop,
        # so window state is saved EAGERLY as it changes (debounced), plus one
        # final flush on close — a move made <1s before closing still sticks.
        self._win_save_after = None
        self.bind("<Configure>", self._on_window_configure)
        self.protocol("WM_DELETE_WINDOW", self._on_close_to_tray)
        self.after(700, self._tray_poll)   # tray-menu request consumer
        # v6.2.8: the tray icon is there from launch (Ferf), not only after
        # the first X — the phone link / nightly scrub / second-launch wake-up
        # all have a visible home from the start.
        self.after(900, self._tray_start_at_launch)
        log("App started")
        conn = db()
        lpu_count = conn.execute(
            "SELECT COUNT(*) FROM locks WHERE source='lpu'").fetchone()[0]
        conn.close()
        # First run (or after a failed/empty sync): automatically download the
        # LPU catalog, then walk the user through API key + profile setup.
        if not lpu_count:
            self.status.set("First run — downloading the LPU lock catalog…")
            self.after(300, self._start_sync)
            self.after(500, self._first_run_setup)
        else:
            self.after(400, self._first_run_setup)
            # Returning user (catalog exists): auto-refresh the catalog and
            # profile, staggered so startup stays snappy.
            self._auto_synced = True
            self.after(1500, self._start_sync)
            self.after(2600, self._auto_profile_refresh)
        # quiet background chores, staggered so startup stays snappy:
        self.after(4000, self._auto_update_check)      # once/day, silent
        self.after(6000, self._start_bazaar_watch)     # "new on the Bazaar?"
        # Walled-sites companion (Option 2): if it was left enabled, bring the
        # loopback bridge up so the extension can reconnect; and start the tiny
        # connection-status poll either way (it just shows "(off)" when unused).
        if self.cfg.get("walled_ext_enabled"):
            self.after(900, self._bridge_start)
        self.after(2500, self._walled_status_poll)   # one perpetual poll
        if self.cfg.get("phone_enabled"):
            self.after(1100, self._phone_start)
        self.after(2600, self._phone_status_poll)  # phone-link status
        self.after(3000, self._scrub_timer_poll)  # photo-scrub nightly/status
        # Load exchange rates in the background so the price filter and deal
        # score work from the first view without waiting on a click.
        self.after(3500, self._ensure_rates_async)

    def _first_run_setup(self):
        # The Claude API key is ONLY needed for the optional AI web search, so
        # it isn't requested at startup. It's prompted when the user enables AI
        # web search, or via the "Enter/Change API key" link. Here we only set
        # up the profile.
        self._prompt_profile(force=False)
        # v6.2.11 (review C12): safety net — a tray Exit while the connect
        # dialog was up closes that dialog first and finishes the exit on a
        # later poll, but if the window is ever gone by the time we get here,
        # don't go on to open another dialog on it.
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self._maybe_offer_tier_sync()

    def _maybe_offer_tier_sync(self):
        """If the catalog has Black-belt locks but none carry a sub-tier
        (Black 1..5) — i.e. it was last synced by an older version — offer once
        to update it so the sub-tiers show up. Declining sets a flag so we don't
        nag; a successful update makes the check stop firing on its own."""
        if getattr(self, "_auto_synced", False):
            return   # a full catalog sync is already running automatically
        if self.cfg.get("tier_sync_offered"):
            return
        try:
            conn = db()
            n_black = conn.execute(
                "SELECT COUNT(*) FROM locks WHERE belt='Black'").fetchone()[0]
            n_tiered = conn.execute(
                "SELECT COUNT(*) FROM locks WHERE belt='Black' AND belt_full "
                "IS NOT NULL AND belt_full <> '' AND belt_full <> 'Black'"
            ).fetchone()[0]
            conn.close()
        except Exception:
            return
        if n_black and not n_tiered:
            if messagebox.askyesno(
                    "Update lock catalog?",
                    "Your lock catalog is a little out of date: Black-belt "
                    "locks aren't split into their sub-tiers (Black 1\u20135) "
                    "yet, so they all just show as \u201cBlack\u201d.\n\n"
                    "Update the catalog now to add the sub-tiers? It takes "
                    "about 10\u201320 seconds."):
                self._start_sync()
            else:
                self.cfg["tier_sync_offered"] = True
                save_cfg(self.cfg)

    def _ask_text(self, title, message, initial="", mask=False):
        """A self-contained modal text prompt. Built explicitly (not via
        tkinter.simpledialog) so nothing leaks between dialogs and so we fully
        control masking. Returns the entered string, or None if cancelled.
        When mask=True the entry shows dots (for secrets like the API key)."""
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=self.C_PANEL)
        win.transient(self)
        win.resizable(False, False)
        try:
            win.grab_set()          # modal
        except tk.TclError:
            pass

        tk.Label(win, text=message, bg=self.C_PANEL, fg=self.C_TEXT,
                 justify="left", font=("Segoe UI", 10), wraplength=520
                 ).pack(anchor="w", padx=16, pady=(16, 10))

        var = tk.StringVar(value=initial or "")
        entry = tk.Entry(win, textvariable=var, width=64,
                         bg=self.C_FIELD, fg=self.C_TEXT,
                         insertbackground=self.C_ACCENT, insertwidth=2,
                         relief="flat", font=("Consolas", 10),
                         show="•" if mask else "")
        entry.pack(fill="x", padx=16)
        entry.focus_set()

        result = {"value": None}

        def ok(_=None):
            result["value"] = var.get()
            win.destroy()

        def cancel(_=None):
            result["value"] = None
            win.destroy()

        # a "Show" toggle for the masked (API key) case, so the user can verify
        # what they typed without the value ever leaking into another dialog
        if mask:
            show_var = tk.BooleanVar(value=False)
            def toggle():
                entry.config(show="" if show_var.get() else "•")
            tk.Checkbutton(win, text="Show characters", variable=show_var,
                           command=toggle, bg=self.C_PANEL, fg=self.C_MUTE,
                           selectcolor=self.C_FIELD, activebackground=self.C_PANEL,
                           activeforeground=self.C_TEXT, font=("Segoe UI", 9)
                           ).pack(anchor="w", padx=14, pady=(6, 0))

        # Button row. Use FlatButton for the themed look, but fall back to
        # plain tk.Button if anything goes wrong building them — the dialog must
        # ALWAYS have working OK / Cancel buttons.
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(fill="x", padx=16, pady=(10, 16))
        try:
            FlatButton(btns, "OK", command=ok, kind="primary"
                       ).pack(side="right", padx=(8, 0))
            FlatButton(btns, "Cancel", command=cancel, kind="ghost"
                       ).pack(side="right")
        except Exception:
            tk.Button(btns, text="OK", command=ok, width=10,
                      bg=self.C_ACCENT, fg="#20140a", relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right", padx=(8, 0))
            tk.Button(btns, text="Cancel", command=cancel, width=10,
                      bg=self.C_PANEL2, fg=self.C_TEXT, relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right")

        win.bind("<Return>", ok)
        win.bind("<Escape>", cancel)
        # size + center over the parent, with a sane minimum so the buttons are
        # always on screen even if content is short.
        win.update_idletasks()
        try:
            need_w = max(560, win.winfo_reqwidth())
            need_h = max(230, win.winfo_reqheight())
            px, py = self.winfo_rootx(), self.winfo_rooty()
            pw, ph = self.winfo_width(), self.winfo_height()
            x = px + max(0, (pw - need_w) // 2)
            y = py + max(0, (ph - need_h) // 3)
            win.geometry(f"{need_w}x{need_h}+{x}+{y}")
        except Exception:
            pass
        self.wait_window(win)
        return result["value"]

    def _lpu_connect_dialog(self, url_prefill="", reason=""):
        """v6.2.9 / v7.0.1: the ONE modal that connects Lock Hunter to LPU —
        it asks only for the member's lpubelts.com profile link (the id is
        pulled out of it; the profile service is then asked with Lock
        Hunter's own token — no per-member key any more). Used at first
        run, by “Update profile” when nothing is saved, and by Settings….
        Returns the link (non-empty, containing a profile id) or None if the
        user chose Later/Escape."""
        win = tk.Toplevel(self)
        win.title("Connect Lock Hunter to LPU")
        win.configure(bg=self.C_PANEL)
        win.transient(self)
        win.resizable(False, False)
        try:
            win.grab_set()
        except tk.TclError:
            pass
        F = ("Segoe UI", 10)
        if reason:
            tk.Label(win, text=reason, bg=self.C_PANEL, fg=self.C_ACCENT,
                     justify="left", font=("Segoe UI Semibold", 10),
                     wraplength=560).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(win, bg=self.C_PANEL, fg=self.C_TEXT, justify="left",
                 font=F, wraplength=560, text=(
                     "Lock Hunter loads the locks you own and want from LPU's "
                     "profile service. It needs just one thing, stored only "
                     "on this computer:")
                 ).pack(anchor="w", padx=16, pady=(12 if not reason else 2, 8))
        tk.Label(win, bg=self.C_PANEL, fg=self.C_TEXT, justify="left",
                 font=("Segoe UI Semibold", 10),
                 text="Your name, or your LPU profile link").pack(anchor="w", padx=16)
        tk.Label(win, bg=self.C_PANEL, fg=self.C_MUTE, justify="left", font=F,
                 wraplength=560, text=(
                     "Type your collector name (e.g. Ferf) — it's matched on the "
                     "LPU leaderboard. Or open your profile on lpubelts.com and "
                     "copy the address bar (any collection view is fine); it looks "
                     "like  https://lpubelts.com/#/profile/<your-id>\n"
                     "Your member id on its own works too, as does the profile "
                     "service URL. If your name isn't on the leaderboard yet, "
                     "paste the link instead.")
                 ).pack(anchor="w", padx=16, pady=(0, 4))
        url_var = tk.StringVar(value=url_prefill or "")
        url_entry = tk.Entry(win, textvariable=url_var, width=70,
                             bg=self.C_FIELD, fg=self.C_TEXT,
                             insertbackground=self.C_ACCENT, insertwidth=2,
                             relief="flat", font=("Consolas", 10))
        url_entry.pack(fill="x", padx=16)
        err = tk.Label(win, text="", bg=self.C_PANEL, fg="#e0705a",
                       justify="left", font=("Segoe UI", 9), wraplength=560)
        err.pack(anchor="w", padx=16, pady=(4, 0))

        result = {"value": None}

        def ok(_=None):
            url = url_var.get().strip()
            # v7.0.3: a bare id is accepted now, and this PC's phone pairing
            # code is the same shape (32 hex characters). Pasted into the
            # wrong box it would be sent to LPU's profile service, whose own
            # notice says every request is logged. Refuse the one value we
            # can actually recognise.
            try:
                tok = str(self._phone_token() or "")
            except Exception:
                tok = ""
            if tok and url.strip(_PROFILE_TRIM) == tok.strip(_PROFILE_TRIM):
                err.config(text="That's your phone pairing code, not your "
                                "profile. Your profile link comes from "
                                "lpubelts.com and has /profile/<id> in it.")
                url_entry.focus_set()
                return
            # v8.0.4: a NAME is accepted here too (same as Compare), resolved to
            # a uid by the import worker (a leaderboard read, off this thread).
            # But a value that is clearly a LINK yet carries no /profile/<id> is
            # a malformed paste, not a name — reject THAT inline rather than hand
            # a leaderboard/settings URL to the worker to be looked up as a
            # person. A plain word ("Ferf") has none of these markers and passes.
            looks_like_link = ("://" in url or "lpubelts" in url.lower()
                               or url.lower().startswith("http"))
            if not url:
                err.config(text="Type your name (e.g. Ferf), or paste your "
                                "lpubelts.com profile link, the profile service "
                                "URL, or your member id.")
                url_entry.focus_set()
                return
            if looks_like_link and not extract_profile_uid(url):
                err.config(text="That doesn't look like an LPU profile link — it "
                                "has no /profile/<id> in it. Paste your profile "
                                "link, or just type your name.")
                url_entry.focus_set()
                return
            result["value"] = url
            win.destroy()

        def later(_=None):
            result["value"] = None
            win.destroy()

        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(fill="x", padx=16, pady=(12, 16))
        try:
            FlatButton(btns, "Connect", command=ok, kind="primary"
                       ).pack(side="right", padx=(8, 0))
            FlatButton(btns, "Later", command=later, kind="ghost"
                       ).pack(side="right")
        except Exception:
            tk.Button(btns, text="Connect", command=ok, width=10,
                      bg=self.C_ACCENT, fg="#20140a", relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right", padx=(8, 0))
            tk.Button(btns, text="Later", command=later, width=10,
                      bg=self.C_PANEL2, fg=self.C_TEXT, relief="flat",
                      font=("Segoe UI Semibold", 10), cursor="hand2"
                      ).pack(side="right")
        win.bind("<Return>", ok)
        win.bind("<Escape>", later)
        url_entry.focus_set()
        win.update_idletasks()
        try:
            need_w = max(600, win.winfo_reqwidth())
            need_h = max(220, win.winfo_reqheight())
            px, py = self.winfo_rootx(), self.winfo_rooty()
            pw, ph = self.winfo_width(), self.winfo_height()
            win.geometry(f"{need_w}x{need_h}+{px + max(0, (pw - need_w) // 2)}"
                         f"+{py + max(0, (ph - need_h) // 3)}")
        except Exception:
            pass
        self.wait_window(win)
        return result["value"]

    def _lpu_connect(self, reason="", run_import=True):
        """Show the connect dialog pre-filled from config; on Connect save the
        link and (optionally) start the import. Returns True when the user
        connected."""
        cur_url = str(self.cfg.get("profile_url") or "")
        url = self._lpu_connect_dialog(cur_url, reason=reason)
        if url is None:
            return False
        # v7.0.3: whatever shape was accepted (link / service URL / bare
        # id), store ONE shape. Must happen BEFORE collection= is glued on -
        # see canonical_profile_url for what that would otherwise do to a
        # bare id.
        # v8.0.4: the dialog accepts a NAME now too. A name can't be
        # canonicalised until it's resolved against the leaderboard (a network
        # read), so only a link/id is saved here; a bare name is just put in the
        # box and the import worker resolves it and saves the canonical link.
        # Never persist an unresolved name — it would become a dead saved link.
        if extract_profile_uid(url):
            url = canonical_profile_url(url) or url
            # normalize the saved link (the import ignores collection=; this
            # only keeps it consistent)
            url = re.sub(r"[?&]collection=[^&]*", "", url)
            url = url + ("&collection=Any" if "?" in url else "?collection=Any")
            self.cfg["profile_url"] = url
            save_cfg(self.cfg)
        try:
            self.profile_var.set(url)
        except Exception:
            pass
        if getattr(self, "_lpu_link_lbl", None) is not None:
            try:
                self._lpu_link_lbl.config(text=self._lpu_link_status())
            except tk.TclError:
                pass
        if run_import:
            self._start_profile_import()
        return True

    def _lpu_link_status(self):
        """Settings… label: which profile is connected (its id) and whether
        its collection has actually been loaded at least once, or none."""
        uid = extract_profile_uid(str(self.cfg.get("profile_url") or ""))
        if not uid:
            return "no profile link saved"
        if self.cfg.get("profile_uid") == uid:
            return f"connected: profile {uid}"
        return f"profile {uid} — not loaded yet"

    def _prompt_profile_link(self):
        """Settings… → LPU profile → Connect/Change…. Same connect dialog,
        pre-filled; a new link loads that collection right away."""
        if self._lpu_connect():
            if getattr(self, "_profile_rerun", False):
                self.status.set("LPU profile link saved — it loads as soon "
                                "as the running import finishes.")
            else:
                self.status.set("LPU profile link saved — loading your "
                                "collection…")
        elif not self.cfg.get("profile_url"):
            self.status.set("No LPU profile link saved.")

    def _prompt_api_key(self, force=False):
        """Ask for the Claude API key. If force=False, skips when one is saved.
        The value is stored in config + key_var. Masked with dots; a 'Show
        characters' toggle lets the user verify it.

        When a key is already saved (startup re-prompt), the field is pre-filled
        (masked) so the user can just press OK to keep it, change it, or clear
        it. Cancelling keeps whatever was already saved."""
        if not force and self.cfg.get("api_key"):
            return
        current = self.cfg.get("api_key", "")
        if current:
            msg = ("Confirm your Claude API key (needed to run live searches).\n\n"
                   "Your saved key is filled in below (hidden). Press OK to keep "
                   "it, type a new one to change it, or clear the box and press "
                   "OK to remove it. Cancel keeps your current key.\n\n"
                   "Keys start with  sk-ant-  and come from console.anthropic.com "
                   "(Settings → API keys). Your key is stored locally only.")
        else:
            msg = ("Enter your Claude API key so Lock Hunter can run live searches.\n\n"
                   "It starts with  sk-ant-  and comes from console.anthropic.com "
                   "(Settings → API keys). Click Cancel to open the setup guide.\n\n"
                   "Your key is stored locally on this computer only.")
        ans = self._ask_text("Claude API key", msg, initial=current, mask=True)
        if ans is None:
            # Cancel: keep whatever was already saved. Only open the setup guide
            # when there's no key at all to keep.
            if not self.cfg.get("api_key"):
                self._show_api_key_help()
            return
        ans = ans.strip()
        if ans:
            # v7.0.2 (B22): a wrong paste (an LPU link, a password…) used to
            # be saved without a word and then failed every AI-ticked search
            # ("API error 401"). Claude keys start with sk-ant-; anything
            # else is confirmed first, never refused.
            if not _looks_like_claude_key(ans) and not messagebox.askyesno(
                    "Claude API key",
                    "That doesn't look like a Claude API key — they start "
                    "with  sk-ant-  (console.anthropic.com → API keys).\n\n"
                    "Save it anyway?", parent=self):
                if hasattr(self, "status"):
                    self.status.set("API key not changed.")
                return
            self.key_var.set(ans)
            self.cfg["api_key"] = ans
            save_cfg(self.cfg)
            if hasattr(self, "status"):
                self.status.set("API key saved.")
            log("API key saved")
        else:
            # Box submitted empty -> user chose to remove the saved key.
            if self.cfg.get("api_key"):
                self.cfg.pop("api_key", None)
                save_cfg(self.cfg)
                self.key_var.set("")
                if hasattr(self, "status"):
                    self.status.set("API key removed.")
                log("API key removed by user")

    def _prompt_profile(self, force=False):
        """First-run / “Update profile with nothing saved” entry point:
        shows the connect dialog (profile link). With force=False it is
        silent when a link is already saved; with NOTHING saved it asks once
        per version (v6.2.11, review C2) — a member who chose Later isn't
        nagged daily; the Locks tab's “Update profile” (while nothing is
        saved) and Settings… → LPU profile (any time) open the same dialog.
        On Connect, the import runs."""
        if not force:
            if self.cfg.get("profile_url"):
                return
            if self.cfg.get("lpu_connect_prompted") == VERSION:
                try:
                    self.status.set(
                        "Not connected to LPU yet — “Update profile” on the "
                        "Locks tab (or Settings…) connects your profile "
                        "whenever you like.")
                except Exception:
                    pass
                return
            self.cfg["lpu_connect_prompted"] = VERSION
            save_cfg(self.cfg)
        self._lpu_connect()

    def _set_window_icon(self):
        """Set the taskbar / title-bar icon. Uses the .ico on Windows and a
        PNG via iconphoto as a cross-platform fallback. Kept on self so the
        PhotoImage isn't garbage-collected. Records what it found so the
        problem is diagnosable from the log if an icon doesn't appear."""
        # First, keep the STABLE icon copies (the ones desktop shortcuts point
        # their icon at) in sync with what THIS build ships — so an icon
        # change reaches every existing shortcut the moment the new build
        # runs once, without re-running any installer.
        _refresh_stable_icons()
        # Prefer the STABLE copies under ~/.lockhunter/assets over the ones in
        # the PyInstaller unpack folder. Tk keeps the icon file open for the
        # life of the window, and a handle inside %TEMP%\\_MEIxxxxxx is exactly
        # what stops the bootloader deleting that folder on exit ("Failed to
        # remove temporary directory"). _refresh_stable_icons has just written
        # this build's icons there, so they are always current.
        stable = os.path.join(os.path.expanduser("~"), ".lockhunter", "assets")
        def _icon(name):
            local = os.path.join(stable, name)
            if os.path.exists(local):
                return local
            return resource_path("assets", name)
        ico = _icon("lpu_icon.ico")
        png = _icon("lpu_icon_256.png")
        self._icon_paths = (ico, png)
        found = []
        # .ico for the Windows title bar / taskbar
        try:
            if os.path.exists(ico):
                self.iconbitmap(default=ico)
                found.append("ico")
        except Exception:
            pass
        # PNG via iconphoto (works on all platforms; on Windows this also feeds
        # the taskbar icon and is more reliable than iconbitmap alone).
        try:
            if os.path.exists(png):
                if HAVE_PIL:
                    with Image.open(png) as _im:      # close the file handle
                        self._app_icon = ImageTk.PhotoImage(_im.copy())
                else:
                    self._app_icon = tk.PhotoImage(file=png)
                self.iconphoto(True, self._app_icon)
                found.append("png")
        except Exception:
            pass
        try:
            if found:
                log(f"Window icon set from: {', '.join(found)}")
            else:
                log(f"Window icon NOT set — assets missing. Looked for: {ico}")
        except Exception:
            pass

    def _reapply_window_icon(self):
        """Re-assert the icon after the window is mapped. Some Windows/Tk
        combinations drop the title-bar icon set during __init__, so we set it
        again once the window actually exists on screen."""
        try:
            ico = resource_path("assets", "lpu_icon.ico")
            if os.path.exists(ico):
                self.iconbitmap(default=ico)
            if getattr(self, "_app_icon", None) is not None:
                self.iconphoto(True, self._app_icon)
        except Exception:
            pass

    def _load_header_logo(self):
        """Return a small PhotoImage of the LPU logo for the header, or None.
        Prefers PIL (clean resize + flatten onto the panel color); falls back
        to Tk's PhotoImage subsample if PIL isn't available."""
        png = resource_path("assets", "lpu_icon_256.png")
        if not os.path.exists(png):
            return None
        target = 36
        if HAVE_PIL:
            try:
                im = Image.open(png).convert("RGBA")
                # flatten onto the header panel color so the black art blends
                bg = Image.new("RGBA", im.size, self._hex_to_rgba(self.C_PANEL2))
                im = Image.alpha_composite(bg, im).convert("RGB")
                im = im.resize((target, target), Image.LANCZOS)
                return ImageTk.PhotoImage(im)
            except Exception:
                pass
        try:
            img = tk.PhotoImage(file=png)
            factor = max(1, img.width() // target)
            return img.subsample(factor, factor)
        except Exception:
            return None

    @staticmethod
    def _hex_to_rgba(h):
        h = h.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)

    def _apply_theme(self):
        self.configure(bg=self.C_BG)
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        f_body = ("Segoe UI", 10)
        style.configure(".", background=self.C_BG, foreground=self.C_TEXT,
                        fieldbackground=self.C_FIELD, bordercolor=self.C_LINE,
                        lightcolor=self.C_LINE, darkcolor=self.C_LINE,
                        troughcolor=self.C_FIELD, focuscolor=self.C_ACCENT,
                        font=f_body)
        style.configure("TFrame", background=self.C_BG)
        style.configure("Card.TFrame", background=self.C_PANEL)
        style.configure("TLabel", background=self.C_BG, foreground=self.C_TEXT, font=f_body)
        style.configure("Card.TLabel", background=self.C_PANEL, foreground=self.C_TEXT)
        style.configure("CardTitle.TLabel", background=self.C_PANEL,
                        foreground=self.C_ACCENT, font=("Segoe UI Semibold", 10))
        style.configure("Muted.TLabel", background=self.C_PANEL, foreground=self.C_MUTE,
                        font=("Segoe UI", 9))
        style.configure("Field.TLabel", background=self.C_PANEL, foreground=self.C_MUTE,
                        font=("Segoe UI", 9))
        style.configure("TCheckbutton", background=self.C_PANEL, foreground=self.C_TEXT,
                        font=f_body, focuscolor=self.C_PANEL)
        style.map("TCheckbutton",
                  background=[("active", self.C_PANEL)],
                  indicatorcolor=[("selected", self.C_ACCENT), ("!selected", self.C_FIELD)],
                  foreground=[("active", self.C_ACCENT)])
        # v8.0.2: the Compare view toggles. Radio, not check, because the two
        # views are mutually exclusive — "on my wishlist" is a strict subset
        # of "they own it, I don't". Same colours as TCheckbutton so the two
        # kinds of control don't look like they come from different apps.
        style.configure("TRadiobutton", background=self.C_PANEL, foreground=self.C_TEXT,
                        font=f_body, focuscolor=self.C_PANEL)
        style.map("TRadiobutton",
                  background=[("active", self.C_PANEL)],
                  indicatorcolor=[("selected", self.C_ACCENT), ("!selected", self.C_FIELD)],
                  foreground=[("active", self.C_ACCENT)])
        # inputs: flat, padded, subtle border that turns amber on focus
        style.configure("TEntry", fieldbackground=self.C_FIELD, foreground=self.C_TEXT,
                        insertcolor=self.C_ACCENT, insertwidth=2,
                        bordercolor=self.C_LINE,
                        lightcolor=self.C_LINE, darkcolor=self.C_LINE,
                        padding=6, relief="flat")
        style.map("TEntry", bordercolor=[("focus", self.C_ACCENT)],
                  lightcolor=[("focus", self.C_ACCENT)])
        style.configure("TCombobox", fieldbackground=self.C_FIELD, background=self.C_PANEL2,
                        foreground=self.C_TEXT, arrowcolor=self.C_ACCENT,
                        insertcolor=self.C_ACCENT, insertwidth=2,
                        bordercolor=self.C_LINE, lightcolor=self.C_LINE,
                        darkcolor=self.C_LINE, padding=5, relief="flat")
        style.map("TCombobox", fieldbackground=[("readonly", self.C_FIELD)],
                  foreground=[("readonly", self.C_TEXT)],
                  selectbackground=[("readonly", self.C_FIELD),
                                    ("!focus", self.C_FIELD)],
                  selectforeground=[("readonly", self.C_TEXT),
                                    ("!focus", self.C_TEXT)],
                  bordercolor=[("focus", self.C_ACCENT)],
                  arrowcolor=[("active", self.C_ACCENT2)])
        self.option_add("*TCombobox*Listbox.background", self.C_FIELD)
        self.option_add("*TCombobox*Listbox.foreground", self.C_TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", self.C_ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#20140a")
        self.option_add("*TCombobox*Listbox.font", f_body)
        self.option_add("*TCombobox*Listbox.borderWidth", 0)
        # Make the blinking text caret clearly visible on the dark theme in any
        # plain tk widgets too (amber, 2px), matching the ttk styles above.
        self.option_add("*Entry.insertBackground", self.C_ACCENT)
        self.option_add("*Entry.insertWidth", 2)
        self.option_add("*Text.insertBackground", self.C_ACCENT)
        self.option_add("*Text.insertWidth", 2)
        # results table
        style.configure("Treeview", background=self.C_FIELD, fieldbackground=self.C_FIELD,
                        foreground=self.C_TEXT, bordercolor=self.C_LINE,
                        rowheight=26, font=("Segoe UI", 9))
        style.map("Treeview", background=[("selected", self.C_SEL)],
                  foreground=[("selected", self.C_ACCENT)])
        style.configure("Treeview.Heading", background=self.C_PANEL2,
                        foreground=self.C_MUTE, relief="flat",
                        font=("Segoe UI Semibold", 9), padding=6)
        style.map("Treeview.Heading",
                  background=[("active", self.C_LINE)],
                  foreground=[("active", self.C_ACCENT)])
        # Scrollbars must be SEEN on the dark theme: a wide bar with a
        # clearly lighter thumb (amber when hovered/dragged), not the old
        # panel-on-background camouflage that made them invisible.
        style.configure("Vertical.TScrollbar", background=self.C_MUTE,
                        troughcolor=self.C_PANEL, arrowcolor=self.C_TEXT,
                        bordercolor=self.C_PANEL, relief="flat",
                        width=16, arrowsize=16)
        style.map("Vertical.TScrollbar",
                  background=[("active", self.C_ACCENT),
                              ("pressed", self.C_ACCENT)])

    # ---- UI construction
    # ---------- remember-the-window ----------
    # Tk reports geometry as WxH+X+Y where a NEGATIVE coordinate (a window on
    # a monitor left of / above the primary) appears as "+-880" — the "+" is
    # the separator, the "-" belongs to the number. (A bare "-880" would mean
    # "measured from the right screen edge" — different thing entirely.)
    _GEOM_RE = re.compile(r"^(\d{3,5})x(\d{3,5})\+(-?\d+)\+(-?\d+)$")

    def _recover_broken_db(self, err):
        """lockhunter.db could not be opened. Explain it, and offer the one
        repair a user can actually perform: set the damaged file aside and
        start fresh. Everything in it re-downloads (catalog, profile); only
        local price history and priorities are lost, so this is never done
        without asking."""
        log(f"Database unreadable: {err}")
        keep = f"{DB_PATH}.broken-{datetime.datetime.now():%Y%m%d-%H%M%S}"
        if not messagebox.askyesno(
                "Lock Hunter — database problem",
                f"Lock Hunter's database can't be opened:\n\n{err}\n\n"
                "This usually means the file was damaged by a power cut or a "
                "disk problem.\n\nSet the damaged file aside and start with a "
                "fresh one? Your catalog and collection re-download on their "
                "own; locally-stored price history and priority flags would "
                "be lost.\n\nThe old file is kept, not deleted, so it can "
                "still be recovered by hand:\n"
                f"{os.path.basename(keep)}"):
            messagebox.showinfo(
                "Lock Hunter",
                "Leaving the database alone. Lock Hunter can't run until it "
                "is repaired or removed — it lives in:\n\n" + APP_DIR)
            raise SystemExit(1)
        try:
            for suffix in ("", "-wal", "-shm"):
                src = DB_PATH + suffix
                if os.path.exists(src):
                    os.replace(src, keep + suffix)
            init_db()
            log(f"Started a fresh database; the damaged one is at {keep}")
            messagebox.showinfo(
                "Lock Hunter",
                "Started with a fresh database. The damaged one was kept as\n"
                f"{os.path.basename(keep)}\n\nin " + APP_DIR)
        except Exception as e2:
            messagebox.showerror(
                "Lock Hunter",
                f"Couldn't replace the damaged database: {e2}\n\n"
                f"Please delete or rename this file by hand:\n{DB_PATH}")
            raise SystemExit(1)

    def _restore_window_geometry(self):
        """Reapply the last session's window size/position/maximized state
        (saved eagerly by _save_window_state). Off-screen or nonsense values
        are clamped so the window always comes back reachable — e.g. after
        unplugging the monitor it was last on."""
        m = self._GEOM_RE.match(str(self.cfg.get("win_geometry") or ""))
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            x, y = int(m.group(3)), int(m.group(4))
            try:
                sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            except Exception:
                sw, sh = 1280, 800
            w = max(900, min(w, sw))
            h = max(560, min(h, sh - 90))   # keep clear of the taskbar,
            # same reserve as the default first-launch geometry
            # keep enough of the title bar on-screen to grab with the mouse
            x = max(120 - w, min(x, sw - 120))
            y = max(0, min(y, sh - 80))
            # "+{x}" yields "+-880" for negative coords — that IS Tk's valid
            # form for a negative coordinate (see _GEOM_RE note above)
            self.geometry(f"{w}x{h}+{x}+{y}")
        if self.cfg.get("win_zoomed"):
            try:
                self.state("zoomed")       # maximized (Windows)
            except tk.TclError:
                pass                       # not supported on this platform

    def _restore_results_sort(self):
        """Reapply the results table's last sort choice. Runs after _build_ui
        (which resets _sort_col) and before the first _refresh_table."""
        col = self.cfg.get("results_sort_col")
        if col in ("lock", "title", "price", "site", "loc", "rarity"):
            self._sort_col = col
            self._sort_rev = bool(self.cfg.get("results_sort_rev"))
            for c, base in self._res_heads.items():
                mark = ""
                if c == self._sort_col:
                    mark = "  ▼" if self._sort_rev else "  ▲"
                self.tree.heading(c, text=base + mark)

    def _on_window_configure(self, evt=None):
        # A binding on a toplevel fires for its DESCENDANT widgets too — only
        # the window's own moves/resizes matter here.
        if evt is not None and evt.widget is not self:
            return
        if getattr(self, "_win_save_after", None) is not None:
            try:
                self.after_cancel(self._win_save_after)
            except Exception:
                pass
        self._win_save_after = self.after(750, self._save_window_state)

    def _on_close_window(self):
        """The real close (tray → Exit, or the X when no tray icon could be
        shown): flush the (debounced) window state, take every tray icon
        down synchronously (v6.2.11, review B11 — no ghost icons), then
        destroy(). destroy() ends mainloop, after which the existing
        hard-exit path (os._exit) runs unchanged."""
        try:
            self._save_window_state()
        except Exception:
            pass
        try:
            self._tray_shutdown()
        except Exception:
            pass
        self.destroy()

    def _save_window_state(self):
        """Debounced <Configure> target: persist zoomed state and (when not
        maximized) the normal geometry, so the next launch reopens the same."""
        self._win_save_after = None
        try:
            # Never sample from a WITHDRAWN (tray-hidden) or iconic window:
            # state() would read "withdrawn", flipping the saved maximized
            # flag off and clobbering the real geometry (tray Exit, an
            # orphaned debounce timer, or a queued second X-click). The state
            # was already flushed pre-withdraw by the tray hide.
            if self.state() not in ("normal", "zoomed"):
                return
            zoomed = (self.state() == "zoomed")
            geom = self.geometry()
        except Exception:
            return
        changed = False
        if zoomed != bool(self.cfg.get("win_zoomed")):
            self.cfg["win_zoomed"] = zoomed
            changed = True
        # While maximized, keep the last NORMAL geometry saved so
        # un-maximizing next session restores a sensible size.
        if (not zoomed and self._GEOM_RE.match(geom)
                and geom != self.cfg.get("win_geometry")):
            self.cfg["win_geometry"] = geom
            changed = True
        if changed:
            save_cfg(self.cfg)

    def _card(self, parent, title):
        """A raised panel with a title strip — the building block of the UI."""
        outer = tk.Frame(parent, bg=self.C_LINE, bd=0, highlightthickness=0)
        inner = tk.Frame(outer, bg=self.C_PANEL)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        outer.title_bar = None
        if title:
            bar = tk.Frame(inner, bg=self.C_PANEL)
            bar.pack(fill="x", padx=14, pady=(10, 0))
            tk.Frame(bar, bg=self.C_ACCENT, width=3, height=14).pack(side="left", padx=(0, 8))
            tk.Label(bar, text=title, bg=self.C_PANEL, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 10)).pack(side="left")
            # expose the title strip so a caller can drop an extra widget (an
            # (i) help icon, a button) right next to the title text
            outer.title_bar = bar
        body = tk.Frame(inner, bg=self.C_PANEL)
        body.pack(fill="both", expand=True, padx=14, pady=12)
        return outer, body

    def _field_label(self, parent, text):
        return tk.Label(parent, text=text, bg=self.C_PANEL, fg=self.C_MUTE,
                        font=("Segoe UI", 9))

    def _build_ui(self):
        # ---- header bar
        header = tk.Frame(self, bg=self.C_PANEL2, height=52)
        header.pack(fill="x"); header.pack_propagate(False)
        # LPU logo at the top-left (falls back to a lock glyph if unavailable)
        logo = self._load_header_logo()
        if logo is not None:
            self._header_logo = logo
            tk.Label(header, image=logo, bg=self.C_PANEL2).pack(side="left", padx=(16, 8))
            tk.Label(header, text="LOCK HUNTER", bg=self.C_PANEL2, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 15)).pack(side="left")
        else:
            tk.Label(header, text="🔒  LOCK HUNTER", bg=self.C_PANEL2, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 15)).pack(side="left", padx=18)
        self.count_var = tk.StringVar(value="")
        header_right = tk.Frame(header, bg=self.C_PANEL2)
        header_right.pack(side="right", padx=18)
        tk.Label(header_right, textvariable=self.count_var, bg=self.C_PANEL2,
                 fg=self.C_MUTE, font=("Segoe UI", 9),
                 justify="right").pack(side="top", anchor="e")
        # ---- tab bar
        tabbar = tk.Frame(self, bg=self.C_PANEL2)
        tabbar.pack(fill="x")
        self._tabs = {}
        self._tab_name = tk.StringVar(value="Search")
        self._tab_history = []          # for the mouse "back" button
        # Mouse back button → previous tab. Different platforms/mice report the
        # extra buttons differently, so bind the common candidates. (On Windows
        # the wheel is <MouseWheel>, so Button-4/5 don't conflict with scroll.)
        for seq in ("<Button-8>", "<Button-4>"):
            try:
                self.bind_all(seq, self._go_back_tab)
            except tk.TclError:
                pass
        # v6.2.8: the Owners tab is no longer offered. Its page and code are
        # still built below (nothing else in the app changes), but there is
        # no tab for it and _show_tab refuses the name — the feature read
        # every collector's document from LPU's database, which LPU has
        # asked tools to stop doing.
        for name in ("Search", "Locks", "Collection", "Compare"):
            b = tk.Label(tabbar, text=name, bg=self.C_PANEL2, fg=self.C_MUTE,
                         font=("Segoe UI Semibold", 11), padx=22, pady=10,
                         cursor="hand2")
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, n=name: self._show_tab(n))
            self._tabs[name] = b
        tk.Frame(self, bg=self.C_ACCENT, height=2).pack(fill="x")

        # ---- tab body container (pages stack in the same spot)
        # NOTE: packed LAST (below), after the status bar has claimed its strip
        # at the bottom. Pack hands out space in pack order, so if the page
        # area went first it would take the whole window on a short screen and
        # push the status bar (and Export / Help / version) off the display.
        self._pages = tk.Frame(self, bg=self.C_BG)
        self.page_search = tk.Frame(self._pages, bg=self.C_BG)
        self.page_locks = tk.Frame(self._pages, bg=self.C_BG)
        self.page_collection = tk.Frame(self._pages, bg=self.C_BG)
        self.page_compare = tk.Frame(self._pages, bg=self.C_BG)
        self.page_owners = tk.Frame(self._pages, bg=self.C_BG)

        self._build_search_tab(self.page_search)
        self._build_locks_tab(self.page_locks)
        self._build_collection_tab(self.page_collection)
        self._build_compare_tab(self.page_compare)
        self._build_owners_tab(self.page_owners)

        # ---- status bar (with version on the right)
        # Packed to the BOTTOM before the page area, so it is never the thing
        # that gets clipped when the window is short.
        statusbar = tk.Frame(self, bg=self.C_PANEL2)
        statusbar.pack(side="bottom", fill="x")
        tk.Frame(self, bg=self.C_LINE, height=1).pack(side="bottom", fill="x")
        self.status = tk.StringVar(value="Ready — pick a lock and click Search live. Double-click a result to open it.")
        # width=1 and no textvariable: with either, the label REQUESTS as much
        # room as its text needs, so pack hands it the whole bar and a long
        # message runs straight over the Export / Help / updates links. The
        # text is set by _fit_status_text, trimmed to the space left over.
        self.status_label = tk.Label(
            statusbar, text=self.status.get(), bg=self.C_PANEL2, width=1,
            fg=self.C_MUTE, font=("Segoe UI", 9), anchor="w", padx=14, pady=7)
        # Packed LAST (below), after the right-hand links have claimed their
        # space: a long status line — an image-fetch error carries a whole
        # urllib3 repr — used to take the entire bar and push Export, Help,
        # Check for updates and the version number off the window.
        tk.Label(statusbar, text=f"v{VERSION}", bg=self.C_PANEL2, fg=self.C_MUTE,
                 font=("Segoe UI", 9), padx=14, pady=7).pack(side="right")
        upd = tk.Label(statusbar, text="Check for updates", bg=self.C_PANEL2,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2", pady=7)
        upd.pack(side="right")
        upd.bind("<Button-1>", lambda _e: self._check_for_updates())

        # Help: builds a diagnostic report, copies it to the clipboard, and
        # opens a pre-filled GitHub issue page (the report pastes with Ctrl+V;
        # the full report is also saved to a file as a fallback).
        hlp = tk.Label(statusbar, text="Help", bg=self.C_PANEL2,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2", pady=7)
        hlp.pack(side="right", padx=(0, 16))
        hlp.bind("<Button-1>", lambda _e: self._open_help_email())

        # Export the current Search results to an Excel file.
        exp = tk.Label(statusbar, text="Export Lock Search", bg=self.C_PANEL2,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2", pady=7)
        exp.pack(side="right", padx=(0, 16))
        exp.bind("<Button-1>", lambda _e: self._export_search_xlsx())
        # the message gets whatever is left, and is trimmed to fit
        self.status_label.pack(side="left", fill="x", expand=True)
        self.status_label.bind(
            "<Configure>", lambda _e: self._fit_status_text())
        self.status.trace_add("write", lambda *_a: self._fit_status_text())

        # now the pages take whatever height is left over
        self._pages.pack(side="top", fill="both", expand=True)

        self._show_tab("Search")


    def _show_tab(self, name, record=True):
        if name == "Owners":                 # v6.2.8: tab retired (see tabbar)
            name = "Search"
        cur = self._tab_name.get()
        if record and cur and cur != name:
            # remember where we came from for the mouse "back" button
            self._tab_history.append(cur)
        self._tab_name.set(name)
        for n, b in self._tabs.items():
            if n == name:
                b.config(fg=self.C_ACCENT, bg=self.C_PANEL)
            else:
                b.config(fg=self.C_MUTE, bg=self.C_PANEL2)
        self.page_search.pack_forget()
        self.page_locks.pack_forget()
        self.page_collection.pack_forget()
        self.page_compare.pack_forget()
        self.page_owners.pack_forget()
        page = {"Search": self.page_search, "Locks": self.page_locks,
                "Collection": self.page_collection,
                "Compare": self.page_compare,
                "Owners": self.page_owners}.get(name, self.page_search)
        page.pack(fill="both", expand=True)
        if name == "Locks":
            self._refresh_locks_table()
        elif name == "Collection":
            self._refresh_collection_tab()
        # mouse-wheel scrolls the Collection dashboard while it's the visible
        # tab (bound app-wide there because wheel events land on whichever
        # child widget is under the pointer); unbound on every other tab
        if name == "Collection":
            self.bind_all("<MouseWheel>", self._coll_wheel)
        else:
            self.unbind_all("<MouseWheel>")

    def _coll_scroll_sync(self):
        """Keep the Collection dashboard from scrolling past its content.

        Pins the scrollregion to exactly the content height, then compares that
        to the viewport: if everything fits, the scrollbar is removed and the
        view is snapped to the top (nothing to scroll into empty space);
        otherwise the scrollbar is shown. Loop-safe — the dashboard's wrap
        widths are fixed, so hiding/showing the ~16px scrollbar never changes
        the content height, and the shown/hidden flag is only touched when the
        state actually flips."""
        cv = getattr(self, "_coll_canvas", None)
        vs = getattr(self, "_coll_scrollbar", None)
        if cv is None or vs is None:
            return
        bbox = cv.bbox("all")
        if not bbox:
            return
        cv.configure(scrollregion=(0, 0, bbox[2], bbox[3]))
        try:
            view_h = cv.winfo_height()
        except Exception:
            return
        need = bbox[3] > view_h + 1
        if need and self._coll_sb_shown is not True:
            vs.pack(side="right", fill="y")
            self._coll_sb_shown = True
        elif not need and self._coll_sb_shown is not False:
            vs.pack_forget()
            cv.yview_moveto(0)     # everything fits — sit at the top
            self._coll_sb_shown = False

    def _coll_wheel(self, e):
        """Wheel-scroll the Collection dashboard — except over its Treeviews,
        which scroll themselves (avoids double-scrolling), and except when the
        whole dashboard already fits (so the wheel can't drag it into empty
        space)."""
        w = None
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except Exception:
            pass
        while w is not None:
            if isinstance(w, ttk.Treeview):
                return
            w = getattr(w, "master", None)
        cv = getattr(self, "_coll_canvas", None)
        if cv is None:
            return
        bbox = cv.bbox("all")
        # +1 to match the scrollbar-visibility threshold in _coll_scroll_sync,
        # so "bar hidden" and "wheel inert" flip at exactly the same point
        if bbox and bbox[3] <= cv.winfo_height() + 1:
            return          # content fits — nothing to scroll
        try:
            cv.yview_scroll(-1 if e.delta > 0 else 1, "units")
        except Exception:
            pass

    def _go_back_tab(self, _e=None):
        """Mouse 'back' button: return to the previously-viewed tab."""
        hist = getattr(self, "_tab_history", None)
        if hist:
            prev = hist.pop()
            self._show_tab(prev, record=False)
        return "break"

    # ---------- COLLECTION TAB (LPU-belt-styled dashboard) ----------
    def _build_collection_tab(self, wrap):
        """Static structure of the Collection dashboard; data is filled by
        _refresh_collection_tab (on tab show, and after a profile import).
        Styled after lpubelts.com: belts in White→Black order, each in its
        official LPU belt colour, with a completion bar.

        The whole tab is VERTICALLY SCROLLABLE (canvas + inner frame): the
        dashboard is taller than smaller windows, and without this the
        RAREST YOU OWN / RAREST YOU'RE MISSING cards at the bottom were
        simply pushed off-screen."""
        holder = tk.Frame(wrap, bg=self.C_BG)
        holder.pack(fill="both", expand=True)
        cv = tk.Canvas(holder, bg=self.C_BG, highlightthickness=0, bd=0)
        vs = ttk.Scrollbar(holder, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(cv, bg=self.C_BG)
        win = cv.create_window((0, 0), window=inner, anchor="nw")
        self._coll_canvas = cv
        self._coll_scrollbar = vs
        self._coll_sb_shown = None
        # Keep the scrollregion hugging the content, and — the actual fix for
        # "the page still scrolls even though everything fits" — only show the
        # scrollbar (and only let the wheel move) when the content is genuinely
        # taller than the viewport. When it fits, the bar is hidden and the view
        # is pinned to the top, so there is nothing to scroll into empty space.
        inner.bind("<Configure>", lambda e: self._coll_scroll_sync())
        cv.bind("<Configure>",
                lambda e: (cv.itemconfigure(win, width=e.width),
                           self._coll_scroll_sync()))
        pad = tk.Frame(inner, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=(10, 12))

        # Top card: summary + belt-progress bars
        top_card, top = self._card(pad, "MY COLLECTION")
        top_card.pack(fill="x")
        self.coll_summary_var = tk.StringVar(value="")
        tk.Label(top, textvariable=self.coll_summary_var, bg=self.C_PANEL,
                 fg=self.C_TEXT, font=("Segoe UI", 11), justify="left",
                 anchor="w").pack(fill="x", pady=(0, 8))
        tk.Label(top, text="Belt progress", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI Semibold", 9)).pack(anchor="w")
        # Container the belt rows get (re)built into on refresh. The rows are
        # split across TWO side-by-side columns (see _refresh_collection_tab):
        # ten belts in one column left a wide empty gutter and pushed
        # everything below it down the page.
        self.coll_belts = tk.Frame(top, bg=self.C_PANEL)
        self.coll_belts.pack(fill="x", pady=(4, 0))
        self.coll_empty_var = tk.StringVar(value="")
        tk.Label(top, textvariable=self.coll_empty_var, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=("Segoe UI", 10), justify="left",
                 wraplength=900, anchor="w").pack(fill="x")

        # Middle: "Hunt next" ranked wishlist. Custom title bar (same style
        # _card draws) so the "Clear price history" button can sit on the
        # heading line, to the right of the title.
        hn_card, hn = self._card(pad, "")
        hn_card.pack(fill="both", expand=True, pady=(10, 0))
        hn_bar = tk.Frame(hn, bg=self.C_PANEL)
        hn_bar.pack(fill="x", pady=(0, 6))
        tk.Frame(hn_bar, bg=self.C_ACCENT, width=3, height=14).pack(
            side="left", padx=(0, 8))
        tk.Label(hn_bar, text="HUNT NEXT  —  your wishlist, most gettable first",
                 bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 10)).pack(side="left")
        # Wipes listing_history (the data behind ✓ deal, Times seen, Typical
        # price) so it rebuilds from scratch on future searches.
        FlatButton(hn_bar, "Clear price history",
                   command=self._clear_price_history,
                   kind="subtle").pack(side="right")
        tk.Label(hn, text=("Ranked by how often each wishlist lock has actually "
                           "shown up in your searches, then by how common it is. "
                           "“Grab it” = shows up often; “Grail” "
                           "= rarely seen and rare."),
                 bg=self.C_PANEL, fg=self.C_MUTE, font=("Segoe UI", 9),
                 justify="left", wraplength=900, anchor="w").pack(
            fill="x", pady=(0, 6))
        hn_tbl = tk.Frame(hn, bg=self.C_PANEL)
        hn_tbl.pack(fill="both", expand=True)
        hn_cols = ("lock", "belt", "rarity", "seen", "price", "verdict")
        hn_heads = ("Lock", "Belt", "Rarity", "Times seen", "Typical price",
                    "Verdict")
        hn_w = (200, 90, 90, 90, 110, 130)
        # Lock/Belt/Verdict read as text (left); the three DATA columns —
        # rarity, times seen, typical price — are centred, headings included,
        # so each number sits under its own title instead of drifting away
        # from it.
        hn_anchor = ("w", "w", "center", "center", "center", "w")
        self.huntnext_tree = ttk.Treeview(hn_tbl, columns=hn_cols,
                                          show="headings", height=8)
        for c, h, w, a in zip(hn_cols, hn_heads, hn_w, hn_anchor):
            self.huntnext_tree.heading(c, text=h, anchor=a)
            self.huntnext_tree.column(c, width=w, anchor=a)
        hn_vs = ttk.Scrollbar(hn_tbl, orient="vertical",
                              command=self.huntnext_tree.yview)
        self.huntnext_tree.configure(yscrollcommand=hn_vs.set)
        hn_vs.pack(side="right", fill="y")
        self.huntnext_tree.pack(side="left", fill="both", expand=True)
        self.huntnext_tree.tag_configure("odd", background=self.C_PANEL)
        self.huntnext_tree.tag_configure("even", background=self.C_FIELD)
        # Hunt Next rows read in the normal primary text colour (Ferf's
        # request — the green was reserved-looking); the "grab" tag is kept
        # so the row-tagging code path is unchanged, just no longer green.
        self.huntnext_tree.tag_configure("grab", foreground=self.C_TEXT)
        self.huntnext_tree.bind("<Double-1>", self._huntnext_open)
        self._huntnext_names = {}   # iid -> lock name (for double-click search)

        # Bottom: rarest owned | rarest missing, side by side
        rare_row = tk.Frame(pad, bg=self.C_BG)
        rare_row.pack(fill="x", pady=(12, 0))
        own_card, own = self._card(rare_row, "RAREST YOU OWN")
        own_card.pack(side="left", fill="both", expand=True, padx=(0, 7))
        self.rarest_own_tree = self._mk_rarest_tree(own)
        miss_card, miss = self._card(rare_row, "RAREST YOU'RE MISSING")
        miss_card.pack(side="left", fill="both", expand=True, padx=(7, 0))
        self.rarest_miss_tree = self._mk_rarest_tree(miss)

    def _mk_rarest_tree(self, parent):
        holder = tk.Frame(parent, bg=self.C_PANEL)
        holder.pack(fill="both", expand=True)
        cols = ("lock", "belt", "rarity")
        heads = ("Lock", "Belt", "Rarity")
        tree = ttk.Treeview(holder, columns=cols, show="headings", height=7)
        # Rarity centred (heading included) to match the Hunt next table
        for c, h, w, a in zip(cols, heads, (190, 90, 90),
                              ("w", "w", "center")):
            tree.heading(c, text=h, anchor=a)
            tree.column(c, width=w, anchor=a)
        vs = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.tag_configure("odd", background=self.C_PANEL)
        tree.tag_configure("even", background=self.C_FIELD)
        return tree

    def _collection_stats(self):
        """Compute the dashboard's data from LOCAL tables only (no network):
        per-belt owned/total, owned/wishlist totals, rarest owned/missing.
        Returns a dict."""
        conn = db()
        try:
            total_by_belt = {b: 0 for b in CANONICAL_BELTS}
            for belt, n in conn.execute(
                    "SELECT belt, COUNT(*) FROM locks GROUP BY belt"):
                cb = _canonical_belt(belt or "")
                total_by_belt[cb] = total_by_belt.get(cb, 0) + n
            owned_by_belt = {b: 0 for b in CANONICAL_BELTS}
            for belt, n in conn.execute(
                    "SELECT l.belt, COUNT(*) FROM my_collection m"
                    " JOIN locks l ON l.id=m.lock_id"
                    " WHERE m.status IN ('own','both') GROUP BY l.belt"):
                cb = _canonical_belt(belt or "")
                owned_by_belt[cb] = owned_by_belt.get(cb, 0) + n
            n_own = conn.execute(
                "SELECT COUNT(*) FROM my_collection WHERE status IN ('own','both')"
            ).fetchone()[0]
            n_wish = conn.execute(
                "SELECT COUNT(*) FROM my_collection WHERE status IN ('wishlist','both')"
            ).fetchone()[0]
            n_cat = conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
            rarest_own = list(conn.execute(
                "SELECT l.name, l.belt, l.owner_count, l.belt_full"
                " FROM my_collection m"
                " JOIN locks l ON l.id=m.lock_id"
                " WHERE m.status IN ('own','both') AND l.owner_count IS NOT NULL"
                " ORDER BY l.owner_count ASC, l.name LIMIT 12"))
            rarest_miss = list(conn.execute(
                "SELECT name, belt, MIN(owner_count), belt_full FROM locks"
                " WHERE owner_count IS NOT NULL AND id NOT IN"
                " (SELECT lock_id FROM my_collection WHERE status IN ('own','both'))"
                " GROUP BY name ORDER BY MIN(owner_count) ASC, name LIMIT 12"))
        finally:
            conn.close()
        return {
            "total_by_belt": total_by_belt, "owned_by_belt": owned_by_belt,
            "n_own": n_own, "n_wish": n_wish, "n_cat": n_cat,
            "rarest_own": rarest_own, "rarest_miss": rarest_miss,
        }

    def _refresh_collection_tab(self):
        """Repopulate the whole dashboard from current local data."""
        st = self._collection_stats()
        # summary line
        cat = st["n_cat"] or 0
        owned_cat = sum(st["owned_by_belt"].values())
        pct = (100.0 * owned_cat / cat) if cat else 0.0
        self.coll_summary_var.set(
            f"Owned: {st['n_own']:,}     ·     Wishlist: {st['n_wish']:,}"
            f"     ·     Catalog: {cat:,} locks"
            f"     ·     Overall: {pct:.0f}% of the catalog owned")
        if not cat:
            self.coll_empty_var.set(
                "The lock catalog is empty. Update the LPU catalog on the "
                "Locks tab, then import your profile, and your belt progress "
                "will appear here.")
        elif not st["n_own"] and not st["n_wish"]:
            self.coll_empty_var.set(
                "No collection imported yet. On the Locks tab, click "
                "“Update profile” to load your Owned and Wishlist "
                "locks from lpubelts.com.")
        else:
            self.coll_empty_var.set("")
        # belt progress bars (rebuild) — TWO columns, filled top-to-bottom
        # down the left column then the right, so the card is half as tall
        # and everything below it sits higher up the page.
        for w in self.coll_belts.winfo_children():
            w.destroy()
        belts = [b for b in CANONICAL_BELTS if b != "Unranked"]
        if any(st["total_by_belt"].get(b) for b in CANONICAL_BELTS
               if b == "Unranked"):
            belts.append("Unranked")   # only show Unranked if it has locks
        shown = [b for b in belts
                 if st["total_by_belt"].get(b, 0) or st["owned_by_belt"].get(b, 0)]
        half = (len(shown) + 1) // 2          # left column gets the extra row
        col_l = tk.Frame(self.coll_belts, bg=self.C_PANEL)
        col_l.pack(side="left", anchor="n")
        col_r = tk.Frame(self.coll_belts, bg=self.C_PANEL)
        col_r.pack(side="left", anchor="n", padx=(14, 0))
        for i, belt in enumerate(shown):
            self._build_belt_row(col_l if i < half else col_r, belt,
                                 st["owned_by_belt"].get(belt, 0),
                                 st["total_by_belt"].get(belt, 0))
        # hunt next
        self._refresh_hunt_next()
        # rarest lists
        self._fill_rarest(self.rarest_own_tree, st["rarest_own"])
        self._fill_rarest(self.rarest_miss_tree, st["rarest_miss"])

    def _build_belt_row(self, parent, belt, owned, total):
        """One belt's progress row: swatch + name + LPU-coloured completion bar."""
        row = tk.Frame(parent, bg=self.C_PANEL)
        row.pack(fill="x", pady=1)
        # belt swatch (true LPU colour; light border so black/white both read)
        sw = tk.Frame(row, bg=_belt_swatch_color(belt),
                      width=16, height=18,
                      highlightthickness=1, highlightbackground="#555a60")
        sw.pack(side="left", padx=(0, 6)); sw.pack_propagate(False)
        tk.Label(row, text=belt, bg=self.C_PANEL, fg=self.C_TEXT,
                 font=("Segoe UI", 10), width=8, anchor="w").pack(side="left")
        # Progress bar on a Canvas. Sized so TWO belt columns still fit at the
        # app's 900px minimum window width: per column ≈ 16 swatch + 6 + 56
        # name + 4 + 190 bar + 8 + ~105 count ≈ 385px, ×2 + 14px gutter ≈ 784px
        # against ~826px available inside the card.
        bw, bh = 190, 16
        cv = tk.Canvas(row, width=bw, height=bh, bg=self.C_FIELD,
                       highlightthickness=1, highlightbackground=self.C_LINE)
        cv.pack(side="left", padx=(4, 8))
        frac = (owned / total) if total else 0.0
        frac = max(0.0, min(1.0, frac))
        if frac > 0:
            fw = max(2, int(bw * frac))
            cv.create_rectangle(0, 0, fw, bh,
                                fill=_belt_bar_color(belt), width=0)
            if belt == "Black":
                # true-black bar on a dark UI needs help: overlay a staggered
                # white-dot pattern across the filled part, so the Black belt
                # keeps its real colour AND stays clearly visible. Dots are
                # clipped to the fill (none drawn on the empty track).
                for yy, x0 in ((4, 4), (11, 8)):
                    for xx in range(x0, fw - 3, 9):
                        cv.create_oval(xx, yy, xx + 2, yy + 2,
                                       fill="#ffffff", width=0)
        pct = (100.0 * frac)
        tk.Label(row, text=f"{owned} / {total}  ({pct:.0f}%)",
                 bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9)).pack(side="left")

    def _fill_rarest(self, tree, rows):
        for r in tree.get_children():
            tree.delete(r)
        for i, (name, belt, cnt, belt_full) in enumerate(rows):
            stars = _rarity_stars(cnt)
            tree.insert("", "end",
                        values=(name or "", _disp_belt(belt, belt_full),
                                stars),
                        tags=("even" if i % 2 else "odd",))

    def _refresh_hunt_next(self):
        """Rank the wishlist by 'gettability': how often each lock has appeared
        in listing_history (availability), then by how common it is (owner
        count). Shows the typical USD price when rates are loaded."""
        tree = self.huntnext_tree
        for r in tree.get_children():
            tree.delete(r)
        self._huntnext_names = {}
        conn = db()
        try:
            wish = list(conn.execute(
                "SELECT l.name, l.belt, MIN(l.owner_count), l.belt_full"
                " FROM my_collection m"
                " JOIN locks l ON l.id=m.lock_id"
                " WHERE m.status IN ('wishlist','both') GROUP BY l.name"))
            rates = _rates_cache.get("rates")
            items = []
            for name, belt, owner_count, belt_full in wish:
                seen, usd_prices = 0, []
                for pr, cur in conn.execute(
                        "SELECT price, currency FROM listing_history"
                        " WHERE lock_name=?", (name,)):
                    seen += 1
                    if rates:
                        u = _usd_estimate(pr, cur, rates)
                        if u is not None:
                            usd_prices.append(u)
                typ = _median(usd_prices) if usd_prices else None
                items.append((name, belt, owner_count, seen, typ, belt_full))
        finally:
            conn.close()
        # sort: most-seen first (most available), then most common (higher
        # owner_count), then name.
        items.sort(key=lambda t: (-t[3], -(t[2] or 0), (t[0] or "").lower()))
        for i, (name, belt, owner_count, seen, typ, belt_full) in enumerate(items):
            stars = _rarity_stars(owner_count)
            price_s = f"~${typ:,.0f}" if typ is not None else "—"
            # verdict. Derive "common"/"rare" from the rarity TIER, not a
            # hardcoded owner count, so the recalibrated v8.0.4 bands stay in
            # sync here automatically. Unknown owner count (None) is neither.
            _lvl = None if owner_count is None else _rarity_level(owner_count)
            common = _lvl is not None and _lvl <= 2   # 1-2 stars = common
            rare = _lvl is not None and _lvl >= 4      # 4-5 stars = rare
            if seen >= 3:
                verdict = "Grab it" if common else "Shows up often"
            elif seen >= 1:
                verdict = "Keep hunting"
            else:
                verdict = "Grail — pounce" if rare else "Not seen yet"
            tags = ["even" if i % 2 else "odd"]
            if verdict in ("Grab it", "Shows up often"):
                tags.append("grab")
            iid = tree.insert("", "end",
                              values=(name or "", _disp_belt(belt, belt_full),
                                      stars, seen, price_s, verdict),
                              tags=tuple(tags))
            self._huntnext_names[iid] = name or ""
        # the dashboard's height just changed — re-decide whether it needs to
        # scroll (after layout settles), so a now-fitting page loses its bar.
        # Guarded so the headless tests that drive this with a fake `self`
        # (no Tk event loop) skip it cleanly.
        _after_idle = getattr(self, "after_idle", None)
        if _after_idle is not None:
            _after_idle(self._coll_scroll_sync)

    def _huntnext_open(self, _e=None):
        """Double-click a Hunt-next row -> run a search for that lock."""
        sel = self.huntnext_tree.selection()
        if not sel:
            return
        name = self._huntnext_names.get(sel[0], "")
        if name:
            self._show_tab("Search")
            try:
                self.lock_var.set(name)
                self._on_lock_selected()
            except Exception:
                pass

    def _clear_price_history(self):
        """Wipe the stored price history (listing_history) after a confirm.
        This resets everything built from it — ✓ deal flags, Hunt-next
        'Times seen' and 'Typical price' — and it rebuilds naturally as
        future searches run. Collection, wishlist, current results, and the
        wishlist 'only new' baseline are untouched."""
        if not messagebox.askyesno(
                "Clear price history",
                "Delete ALL stored price history?\n\n"
                "This resets the data behind the ✓ deal flags and Hunt "
                "next's “Times seen” / “Typical price” — "
                "they'll rebuild over time as your future searches run.\n\n"
                "Your collection, wishlist, and current results are NOT "
                "affected."):
            return
        try:
            conn = db()
            n = conn.execute(
                "SELECT COUNT(*) FROM listing_history").fetchone()[0]
            conn.execute("DELETE FROM listing_history")
            conn.commit()
            conn.close()
        except sqlite3.Error as ex:
            messagebox.showerror(
                "Lock Hunter", f"Couldn't clear the price history: {ex}")
            return
        self.status.set(log(
            f"Price history cleared ({n:,} rows) — it rebuilds as you "
            "search."))
        if hasattr(self, "coll_belts"):
            self._refresh_collection_tab()   # Times seen/Typical price reset
        self._refresh_table()                # deal flags disappear

    # ---------- COMPARE TAB ----------
    def _build_compare_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        card, body = self._card(pad, "COMPARE COLLECTIONS")
        card.pack(fill="both", expand=True)

        # Description on the left, "LPU profile search" on the right — the
        # helper button lives up HERE because the entry row below is already
        # full at the 900px minimum window width (measured: 833px of 842px
        # used) and packing it there clipped it, exactly like the hunt
        # buttons once clipped on the Locks tab.
        desc = tk.Frame(body, bg=self.C_PANEL)
        desc.pack(fill="x", pady=(0, 10))
        tk.Label(
            desc,
            text=("Enter a collector's name (e.g. Ferf) or paste their LPU "
                  "profile link, then choose what to show: only the locks they "
                  "own that are on your wishlist, or every lock they own that "
                  "you don't. Switching between the two never re-reads their "
                  "profile."),
            bg=self.C_PANEL, fg=self.C_MUTE, font=("Segoe UI", 10),
            justify="left", wraplength=620).pack(side="left", anchor="w")
        # Where to FIND a profile link to paste: the LPU locks leaderboard
        # lists every collector — open it, click a name, copy the URL.
        self.compare_lpu_btn = FlatButton(
            desc, "LPU profile search",
            command=lambda: open_url(LPU_LEADERBOARD_URL), kind="outline")
        self.compare_lpu_btn.pack(side="right")

        LF = ("Segoe UI", 10)
        ctrl = tk.Frame(body, bg=self.C_PANEL)
        ctrl.pack(fill="x", pady=(0, 10))
        tk.Label(ctrl, text="Their LPU profile URL:", bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="left", padx=(0, 6))
        self.compare_url_var = tk.StringVar()
        ce = ttk.Entry(ctrl, textvariable=self.compare_url_var, width=50)
        ce.pack(side="left", padx=(0, 10))
        ce.bind("<Return>", lambda *_: self._start_compare())
        self.compare_btn = FlatButton(ctrl, "Compare",
                                      command=self._start_compare, kind="primary")
        self.compare_btn.pack(side="left")
        self.compare_export_btn = FlatButton(
            ctrl, "Export", command=self._compare_export_choose, kind="outline")
        self.compare_export_btn.pack(side="left", padx=(10, 0))
        self.compare_count_var = tk.StringVar(value="")
        tk.Label(ctrl, textvariable=self.compare_count_var, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="right", padx=(0, 12))

        # v8.0.2: the two views. The worker keeps every lock of theirs you
        # don't own and tags each row with whether it's on your wishlist, so
        # both of these are a pure redraw — no network, no second LPU read.
        self._compare_mode = _compare_mode_ok(
            self.cfg.get("compare_mode", COMPARE_MODE_DEFAULT))
        self.compare_mode_var = tk.StringVar(value=self._compare_mode)
        modes = tk.Frame(body, bg=self.C_PANEL)
        modes.pack(fill="x", pady=(0, 8))
        tk.Label(modes, text="Show:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 8))
        ttk.Radiobutton(modes, text="Their locks on my wishlist",
                        value="wish", variable=self.compare_mode_var,
                        command=self._set_compare_mode).pack(side="left",
                                                             padx=(0, 14))
        ttk.Radiobutton(modes, text="Their locks I don't own",
                        value="notmine", variable=self.compare_mode_var,
                        command=self._set_compare_mode).pack(side="left")

        self.compare_who_var = tk.StringVar(value="")
        tk.Label(body, textvariable=self.compare_who_var, bg=self.C_PANEL,
                 fg=self.C_TEXT, font=("Segoe UI Semibold", 12),
                 anchor="w").pack(fill="x", pady=(0, 6))

        table = tk.Frame(body, bg=self.C_PANEL)
        table.pack(fill="both", expand=True)
        cols = ("name", "belt", "pad")
        heads = ("Lock", "Belt", "")
        style = ttk.Style(self)
        style.configure("Compare.Treeview", font=("Segoe UI", 11), rowheight=26)
        style.configure("Compare.Treeview.Heading", font=("Segoe UI Semibold", 10))
        self.compare_tree = ttk.Treeview(table, columns=cols, show="headings",
                                         style="Compare.Treeview")
        specs = [("name", 380, "w", False), ("belt", 110, "center", False),
                 ("pad", 20, "w", True)]
        self._compare_sort = ("name", False)   # (column, reverse)
        self._compare_total = 0
        for (c, w, anchor, stretch), h in zip(specs, heads):
            if c in ("name", "belt"):
                self.compare_tree.heading(
                    c, text=h, command=lambda col=c: self._sort_compare(col))
            else:
                self.compare_tree.heading(c, text=h)
            self.compare_tree.column(c, width=w, anchor=anchor, stretch=stretch)
        vs = ttk.Scrollbar(table, orient="vertical", command=self.compare_tree.yview)
        self.compare_tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.compare_tree.pack(side="left", fill="both", expand=True)
        self.compare_tree.tag_configure("odd", background=self.C_PANEL)
        self.compare_tree.tag_configure("even", background=self.C_FIELD)
        self.compare_tree.tag_configure(
            "grp", background=self.C_PANEL2, foreground=self.C_ACCENT,
            font=("Segoe UI Semibold", 10))
        self.compare_tree.bind("<Double-1>", self._compare_open_page)
        self.compare_tree.bind("<Button-3>", self._compare_context_menu)
        self._compare_pages = {}
        self._compare_names = {}
        self._compare_ids = {}
        self._compare_rows = []      # last results, for Export
        self._compare_who = ""

        tk.Label(
            body,
            text=("Double-click a match to open its LPU page.  "
                  "Tip: import your own profile first (Locks tab → Update "
                  "profile) so your wishlist is loaded."),
            bg=self.C_PANEL, fg=self.C_MUTE,
            font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))

    def _start_compare(self):
        # Guard against a second run while one is in flight. Disabling the
        # button isn't enough: the URL entry's <Return> binding still fires,
        # which could launch overlapping workers whose results race and
        # overwrite each other (showing URL A's data while the box says B).
        if getattr(self, "_compare_running", False):
            return
        url = self.compare_url_var.get().strip()
        if not url:
            messagebox.showinfo(
                "Compare",
                "Enter a collector's name (e.g. Ferf) or paste their LPU "
                "profile link first.\n\nThe link looks like:\n"
                "   https://lpubelts.com/#/profile/<their-id>?collection=Own")
            return
        # v8.0.4d: the box accepts a NAME as well as a link/id (twin of the
        # phone's resolveCollector). A link/id parses up front; a bare name can
        # only be resolved with a leaderboard fetch, so that — and its "no such
        # collector" message — happens in the worker, off the UI thread. No
        # link-shape guard here any more, or it would reject every name.
        # (v6.2.10/v7.0.1: nothing to enter here — the other member's
        # collection is read from the link itself through LPU's profile
        # service; your side comes from your last import)
        # need a wishlist to compare against
        conn = db()
        n_mine = conn.execute(
            "SELECT COUNT(*) FROM my_collection "
            "WHERE status IN ('wishlist','own')").fetchone()[0]
        conn.close()
        if not n_mine:
            messagebox.showinfo(
                "Compare",
                "Your wishlist and owned list are both empty, so there's "
                "nothing to compare against yet.\n\nImport your own LPU "
                "profile first: go to the Locks tab and click "
                "\u201cUpdate profile\u201d.")
            return
        self._compare_running = True
        self.compare_btn.config(state="disabled")
        self.compare_btn.config(text="Comparing\u2026")
        self.compare_who_var.set("")
        for r in self.compare_tree.get_children():
            self.compare_tree.delete(r)
        self.compare_count_var.set("")
        self.status.set("Reading their LPU profile\u2026 this can take a few seconds.")
        threading.Thread(target=self._compare_worker, args=(url,),
                         daemon=True).start()

    def _compare_worker(self, raw):
        try:
            cb = lambda s: self.q.put(("status", s))
            # v8.0.4d: the box accepts a NAME or a link. A link/id parses
            # directly; a name is resolved to a uid via the LPU leaderboard
            # (resolve_collector — twin of the phone's resolveCollector). This
            # network resolve runs HERE, off the UI thread.
            try:
                uid, lb_name = resolve_collector(raw, cb)
            except Exception as ex:
                self.q.put(("compare_error",
                            ("Couldn't find that collector", str(ex))))
                return
            # who is this? the leaderboard name for a typed name, else the
            # link's name= param, else a neutral "They".
            m = re.search(r"[?&]name=([^&]+)", raw)
            who = lb_name or (urllib.parse.unquote(m.group(1)) if m else "They")
            link = canonical_profile_url(uid) if lb_name else raw
            # import_lpu_profile returns (own, wish, uid) and does NOT write to
            # my_collection, so this never disturbs the user's own wishlist.
            own, wish, uid = import_lpu_profile(link, cb, other=True)
            if not own and not wish:
                self.q.put(("compare_error",
                            ("Nothing found in that profile",
                             "Couldn't find any locks in that person's Owned "
                             "or Wishlist collections. Double-check the link "
                             "— it should be their profile.")))
                return
            conn = db()
            my_wish = {r[0] for r in conn.execute(
                "SELECT lock_id FROM my_collection WHERE status IN ('wishlist','both')")}
            my_own = {r[0] for r in conn.execute(
                "SELECT lock_id FROM my_collection WHERE status IN ('own','both')")}
            # v8.0.2: keep EVERY lock of theirs you don't already own, not
            # just the wishlist hits. The two view toggles filter these rows
            # in place; the old code computed `own & my_wish` and threw the
            # rest away, so "everything they own that I don't" wasn't a filter
            # of anything kept — it was data that had already been discarded,
            # and switching to it would have meant reading LPU a second time.
            # Locks you ALREADY own are dropped here and never shown: neither
            # view is about those.
            they_side = own - my_own     # their owned locks you don't have
            you_have = my_own & wish     # MY owned locks on THEIR wishlist
            rows = []
            wanted = they_side | you_have
            if wanted:
                # Chunked, because `wanted` is now the size of their whole
                # collection (hundreds of locks) rather than a handful of
                # matches. SQLite caps host parameters per statement —
                # 999 on builds older than 3.32 — and one oversized IN(...)
                # would raise OperationalError for exactly the big collectors
                # this view is most useful on.
                info = {}
                wanted_list = list(wanted)
                for i in range(0, len(wanted_list), 400):
                    part = wanted_list[i:i + 400]
                    qmarks = ",".join("?" * len(part))
                    for r in conn.execute(
                            f"SELECT id, name, belt, belt_full, page_url "
                            f"FROM locks WHERE id IN ({qmarks})", tuple(part)):
                        info[r[0]] = (r[1], r[2], r[3], r[4])
                for lid in they_side:
                    r = _compare_display_row(lid, info, "they",
                                             lid in my_wish)
                    if r is not None:
                        rows.append(r)
                for lid in you_have:
                    r = _compare_display_row(lid, info, "you")
                    if r is not None:
                        rows.append(r)
            conn.close()
            rows.sort(key=lambda x: (x[3], (x[0] or "").lower()))
            self.q.put(("compare_results",
                        (who, len(own), len(wish), rows)))
        except Exception as ex:
            self.q.put(("compare_error",
                        ("Compare failed",
                         "Couldn't compare that profile:\n\n" + str(ex))))

    def _populate_compare(self, who, their_total, their_wish_total, rows):
        self._compare_who = who
        self._compare_total = their_total
        self._compare_wish_total = their_wish_total
        self._compare_rows = list(rows)     # keep for Export + re-sort
        self._render_compare()

    def _render_compare(self):
        """Draw the Compare results as TWO groups — locks they own that are on
        your wishlist (or every lock of theirs you don't own, depending on the
        view), then locks you own that are on their wishlist — each under a
        header row, honoring the current header sort within groups.

        v8.0.2: the view toggle is applied HERE, to rows already in memory."""
        rows = self._compare_visible_rows()
        wide = (getattr(self, "_compare_mode", COMPARE_MODE_DEFAULT)
                == "notmine")
        scol, srev = getattr(self, "_compare_sort", ("name", False))
        if scol == "belt":
            keyf = lambda r: (_belt_rank(r[1]), r[1] or "",
                              (r[0] or "").lower())
        else:
            keyf = lambda r: (r[0] or "").lower()
        for r in self.compare_tree.get_children():
            self.compare_tree.delete(r)
        self._compare_pages = {}
        self._compare_names = {}
        self._compare_ids = {}
        who = self._compare_who
        they_rows = sorted([r for r in rows if r[3] == "they"],
                           key=keyf, reverse=srev)
        you_rows = sorted([r for r in rows if r[3] == "you"],
                          key=keyf, reverse=srev)
        i = 0
        # "They" is the fallback when the pasted link carries no ?name=, and
        # it takes the plural — "They HAS" read like a bug.
        has = "HAVE" if who == "They" else "HAS"
        they_head = (f"{who} {has} \u2014 that you don't own ({len(they_rows)})"
                     if wide else
                     f"{who} {has} \u2014 on your wishlist ({len(they_rows)})")
        for header, group in (
                (they_head, they_rows),
                (f"YOU HAVE \u2014 on {who}'s wishlist ({len(you_rows)})",
                 you_rows)):
            self.compare_tree.insert("", "end", values=(header, "", ""),
                                     tags=("grp",))
            for name, belt, page, _side, _wish in group:
                iid = self.compare_tree.insert(
                    "", "end", values=(f"    {name}", belt, ""),
                    tags=("even" if i % 2 else "odd",))
                self._compare_pages[iid] = page
                self._compare_names[iid] = name
                self._compare_ids[iid] = _lock_id_from_page(page)
                i += 1
        total = getattr(self, "_compare_total", 0)
        n1, n2 = len(they_rows), len(you_rows)
        if n1 or n2:
            owns = "own" if who == "They" else "owns"
            lead = (f"{who} {owns} {n1} lock(s) you don't have"
                    if wide else
                    f"Trade check with {who}: they have {n1} lock(s) you want")
            self.compare_who_var.set(
                f"{lead} \u00b7 you have {n2} they want.")
        elif wide:
            self.compare_who_var.set(
                f"Nothing new: you already own every one of {who}'s "
                f"{total} locks, and nothing you own is on their wishlist.")
        else:
            self.compare_who_var.set(
                f"No overlap: none of {who}'s {total} owned locks are on "
                f"your wishlist, and nothing you own is on their wishlist.")
        self.compare_count_var.set(f"{n1} + {n2} match(es)")
        self._update_compare_sort_indicator()

    def _set_compare_mode(self):
        """Switch Compare view. A REDRAW, never a re-run: the results already
        in hand hold every lock they own that you don't, so this costs one
        table repaint and no request to LPU or to the PC."""
        self._compare_mode = _compare_mode_ok(self.compare_mode_var.get())
        self.cfg["compare_mode"] = self._compare_mode
        save_cfg(self.cfg)
        self._render_compare()

    def _compare_visible_rows(self):
        """The rows the current view shows. ONE source of truth for the table
        and for every export, so what you save is what you're looking at."""
        return _compare_filter(getattr(self, "_compare_rows", []),
                               getattr(self, "_compare_mode",
                                       COMPARE_MODE_DEFAULT))

    def _sort_compare(self, col):
        cur_col, rev = getattr(self, "_compare_sort", ("name", False))
        rev = (not rev) if cur_col == col else False
        self._compare_sort = (col, rev)
        self._render_compare()

    def _update_compare_sort_indicator(self):
        col, rev = getattr(self, "_compare_sort", ("name", False))
        arrow = " \u25BC" if rev else " \u25B2"
        if hasattr(self, "compare_tree"):
            self.compare_tree.heading(
                "name", text="Lock" + (arrow if col == "name" else ""))
            self.compare_tree.heading(
                "belt", text="Belt" + (arrow if col == "belt" else ""))

    def _compare_open_page(self, _e):
        sel = self.compare_tree.selection()
        if not sel:
            return
        page = self._compare_pages.get(sel[0])
        if page:
            open_url(page)

    def _compare_export_choose(self):
        """Ask how to export the current Compare results: copy to clipboard,
        save as CSV, or save as Excel."""
        rows = self._compare_visible_rows()
        who = getattr(self, "_compare_who", "") or "them"
        if not rows:
            messagebox.showinfo(
                "Export",
                "No comparison results to export yet. Paste a profile link and "
                "click Compare first.")
            return
        win = tk.Toplevel(self)
        win.title("Export comparison")
        win.configure(bg=self.C_PANEL)
        win.geometry("400x290")
        win.transient(self)
        try:
            win.grab_set()   # modal
        except Exception:
            pass
        tk.Label(win, text="Export the matching locks", bg=self.C_PANEL,
                 fg=self.C_ACCENT, font=("Segoe UI Semibold", 13)).pack(
                     anchor="w", padx=20, pady=(18, 2))
        tk.Label(win,
                 text=(f"{len(rows)} lock(s) in the view you're looking at "
                       f"(you and {who}, both directions). Choose a format:"),
                 bg=self.C_PANEL, fg=self.C_TEXT, font=("Segoe UI", 10),
                 justify="left", wraplength=360, anchor="w").pack(
                     anchor="w", padx=20)
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(anchor="w", padx=20, pady=(14, 0), fill="x")

        def pick(fn):
            win.destroy()
            fn()
        FlatButton(btns, "Copy to clipboard", kind="primary",
                   command=lambda: pick(self._compare_copy_clipboard)).pack(
                       anchor="w", pady=3)
        FlatButton(btns, "Save as CSV\u2026", kind="outline",
                   command=lambda: pick(self._compare_export_csv)).pack(
                       anchor="w", pady=3)
        FlatButton(btns, "Save as Excel\u2026", kind="outline",
                   command=lambda: pick(self._export_compare_xlsx)).pack(
                       anchor="w", pady=3)
        FlatButton(btns, "Cancel", kind="subtle",
                   command=win.destroy).pack(anchor="w", pady=3)

    def _compare_table_rows(self):
        """(headers, rows) for text export — lock name, belt, and which side
        of the trade has it (no link, per request)."""
        who = getattr(self, "_compare_who", "") or "They"
        headers = ["Lock name", "Belt", "Who has it", "On my wishlist"]
        out = []
        # v8.0.2: export the VIEW, not the whole set — someone who switched to
        # "their locks I don't own" and hit Export got the wishlist-only rows
        # back otherwise. The wishlist column keeps the wide view useful: it
        # is what separates "I want this" from "I merely lack it".
        for name, belt, page, side, wish in self._compare_visible_rows():
            out.append([name or "", belt or "",
                        who if side == "they" else "You",
                        "yes" if (side == "they" and wish) else ""])
        return headers, out

    def _compare_copy_clipboard(self):
        """Copy the current Compare results to the clipboard as tab-separated
        text (pastes cleanly into Excel / Google Sheets / any text box)."""
        headers, data = self._compare_table_rows()
        lines = ["\t".join(headers)]
        for row in data:
            lines.append("\t".join(row))
        text = "\n".join(lines)
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()   # keep it on the clipboard after focus moves on
        except Exception as ex:
            messagebox.showerror("Copy", f"Couldn't copy to clipboard: {ex}")
            return
        self.status.set(f"Copied {len(data)} lock(s) to the clipboard.")
        messagebox.showinfo(
            "Copied",
            f"Copied {len(data)} matching lock(s) to the clipboard.\n\n"
            "Paste into Excel, Google Sheets, or any text box.")

    def _compare_export_csv(self):
        """Export the current Compare results to a CSV file."""
        import csv
        rows = getattr(self, "_compare_rows", [])
        who = getattr(self, "_compare_who", "") or "them"
        if not rows:
            messagebox.showinfo(
                "Export", "No comparison results to export yet.")
            return
        safe_who = re.sub(r"[^A-Za-z0-9_-]+", "_", who).strip("_") or "profile"
        default_name = ("lock_compare_" + safe_who + "_" +
                        datetime.datetime.now().strftime("%Y%m%d_%H%M") + ".csv")
        path = filedialog.asksaveasfilename(
            title="Export Comparison (CSV)",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV file", "*.csv")])
        if not path:
            return   # cancelled
        headers, data = self._compare_table_rows()
        try:
            # utf-8-sig so Excel shows accented lock names correctly
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(headers)
                # same formula-injection guard as the .xlsx path: a CSV
                # opened in Excel evaluates a leading = just the same
                w.writerows([[_xl_safe(c) for c in row] for row in data])
        except Exception as ex:
            messagebox.showerror("Export", f"Couldn't write the file: {ex}")
            return
        if messagebox.askyesno(
                "Export complete",
                f"Exported {len(data)} matching lock(s) between you and "
                f"{who} to:\n{path}\n\nOpen the file now?"):
            # v8.0.3: one opener. The old fallback handed a file:// URL to
            # open_url, which refuses non-http(s) — so on anything without
            # os.startfile this button did nothing at all.
            # And SAY SO when it fails: throwing the answer away is what
            # turned the same problem into a silent one everywhere else.
            if not open_local_file(path):
                messagebox.showwarning(
                    "Export",
                    "The file was saved, but couldn't be opened from here."
                    "\n\nIt is at:\n" + str(path))

    def _export_compare_xlsx(self):
        """Export the current Compare results (both trade directions) to an
        Excel file."""
        rows = self._compare_visible_rows()
        who = getattr(self, "_compare_who", "") or "them"
        if not rows:
            messagebox.showinfo(
                "Export",
                "No comparison results to export yet. Paste a profile link and "
                "click Compare first.")
            return
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment
        except Exception:
            messagebox.showerror(
                "Export",
                "The Excel export needs the 'openpyxl' library, which isn't "
                "available in this build. Rebuild with the updated "
                "requirements, or let me know and I can switch export to CSV.")
            return
        safe_who = re.sub(r"[^A-Za-z0-9_-]+", "_", who).strip("_") or "profile"
        default_name = ("lock_compare_" + safe_who + "_" +
                        datetime.datetime.now().strftime("%Y%m%d_%H%M") + ".xlsx")
        path = filedialog.asksaveasfilename(
            title="Export Comparison",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel workbook", "*.xlsx")])
        if not path:
            return   # cancelled
        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Compare"
            headers = ["Lock name", "Belt", "Who has it", "On my wishlist"]
            ws.append(headers)
            hdr_font = Font(bold=True, color="FFFFFF")
            hdr_fill = PatternFill("solid", fgColor="C58A2E")
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=1, column=c)
                cell.font = hdr_font
                cell.fill = hdr_fill
                cell.alignment = Alignment(vertical="center")
            for name, belt, page, side, wish in rows:
                r = ws.max_row + 1
                ws.cell(row=r, column=1, value=_xl_safe(name or ""))
                ws.cell(row=r, column=2, value=_xl_safe(belt or ""))
                ws.cell(row=r, column=3,
                        value=(who if side == "they" else "You"))
                ws.cell(row=r, column=4,
                        value=("yes" if (side == "they" and wish) else ""))
            for i, w in enumerate([40, 14, 22, 16], 1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
            ws.freeze_panes = "A2"
            wb.save(path)
        except Exception as ex:
            messagebox.showerror("Export", f"Couldn't write the file: {ex}")
            return
        n = len(rows)
        if messagebox.askyesno(
                "Export complete",
                f"Exported {n} matching lock(s) between you and {who} to:\n"
                f"{path}\n\nOpen the file now?"):
            # v8.0.3: one opener. The old fallback handed a file:// URL to
            # open_url, which refuses non-http(s) — so on anything without
            # os.startfile this button did nothing at all.
            # And SAY SO when it fails: throwing the answer away is what
            # turned the same problem into a silent one everywhere else.
            if not open_local_file(path):
                messagebox.showwarning(
                    "Export",
                    "The file was saved, but couldn't be opened from here."
                    "\n\nIt is at:\n" + str(path))

    # ---------- OWNERS TAB ----------












    def _bazaar_data_fresh(self):
        """The Lock Bazaar dataset if it was downloaded in the last 10 minutes,
        else None (module-level cache filled by _bazaar_dataset)."""
        d, at = _bazaar_cache.get("data"), _bazaar_cache.get("at")
        if d is not None and at and (
                (datetime.datetime.now() - at).total_seconds() < 600):
            return d
        return None

    def _kick_bazaar_refresh(self, q, lock_id):
        """Download the Lock Bazaar feed in the background, then re-run the
        owner search once so the ★ for-sale marks appear. No-op if a fetch is
        already in flight; the re-run never re-triggers a fetch."""
        if getattr(self, "_bazaar_fetching", False):
            return
        self._bazaar_fetching = True

        def w():
            try:
                _bazaar_dataset(lambda s: self.q.put(("status", s)))
            except Exception:
                pass
            finally:
                self._bazaar_fetching = False
                self.q.put(("owners_rerun", (q, lock_id)))
        threading.Thread(target=w, daemon=True).start()



    def _start_bazaar_watch(self):
        """Startup chore: quietly fetch the Lock Bazaar feed, diff it against
        the snapshot from the previous run, and pop a note if anything NEW
        matches the wishlist. First ever run just saves a baseline."""
        threading.Thread(target=self._bazaar_watch_worker, daemon=True).start()

    def _bazaar_watch_worker(self):
        try:
            data = _bazaar_dataset(lambda s: None)   # silent fetch
            if not data:
                return   # feed unreachable — keep the old snapshot untouched
            entries = [e for e in data if isinstance(e, dict)]
            cur_keys = {_bazaar_entry_key(e) for e in entries}
            snap_path = os.path.join(APP_DIR, "bazaar_seen.json")
            old_keys = set()
            try:
                with open(snap_path, "r", encoding="utf-8") as f:
                    snap = json.load(f)
                # Versioned format {"v":N,"keys":[...]}. A bare list (older
                # builds) or a mismatched version means the key format has
                # changed, so treat this as a fresh baseline: leave old_keys
                # empty -> no diff, no popup, just re-save in the new format.
                if isinstance(snap, dict) and snap.get("v") == _BZ_SNAP_VER:
                    old_keys = set(snap.get("keys") or [])
            except Exception:
                old_keys = set()
            lines = []
            new_entries = []
            if old_keys:                      # not the first ever run
                new_entries = [e for e in entries
                               if _bazaar_entry_key(e) not in old_keys]
                # If MOST of the feed looks "new", the snapshot key format or
                # the feed shape changed — re-baseline silently instead of
                # spamming a huge false alert.
                if len(new_entries) > max(20, len(entries) // 2):
                    new_entries = []
                if new_entries:
                    conn = db()
                    wish = conn.execute(
                        "SELECT l.id, l.name, l.belt, l.belt_full"
                        " FROM my_collection"
                        " m JOIN locks l ON l.id=m.lock_id"
                        " WHERE m.status IN ('wishlist','both')").fetchall()
                    conn.close()
                    seen = set()
                    for lid, nm, belt, bf in wish:
                        dbelt = _disp_belt(belt, bf)
                        ents = list(bazaar_entries_for_lock_id(lid,
                                                               new_entries))
                        have = {_bazaar_entry_key(x) for x in ents}
                        for x in bazaar_entries_for_lock(nm, dbelt,
                                                         new_entries):
                            if _bazaar_entry_key(x) not in have:
                                ents.append(x)
                        for e in ents:
                            k = (nm, _bazaar_entry_key(e))
                            if k in seen:
                                continue
                            seen.add(k)
                            seller = _bz_seller(e)
                            price = _bz_price(e)
                            bit = nm
                            if seller:
                                bit += f" \u2014 {seller}"
                            if price:
                                bit += f" ({price})"
                            lines.append(bit)
            # Persist a visible line so it's clear the watch ran and what it
            # saw, even when nothing pops up (it only alerts on WISHLIST
            # matches — by design).
            log(f"Bazaar watch: feed has {len(entries)} listing(s); "
                f"{len(new_entries)} new since last login; "
                f"{len(lines)} on your wishlist"
                + ("" if old_keys else " — first run, baseline saved"))
            _write_json_atomic(snap_path,
                               {"v": _BZ_SNAP_VER, "keys": sorted(cur_keys)})
            if lines:
                self.q.put(("bazaar_news", lines))
        except Exception:
            pass   # a startup nicety must never crash or nag






    def _compare_context_menu(self, evt):
        iid = self.compare_tree.identify_row(evt.y)
        if not iid:
            return
        self.compare_tree.selection_set(iid)
        name = getattr(self, "_compare_names", {}).get(iid)
        if not name:
            return
        menu = tk.Menu(self, tearoff=0, bg=self.C_PANEL2, fg=self.C_TEXT,
                       activebackground=self.C_ACCENT, activeforeground="#20140a",
                       bd=0)
        menu.add_command(label="Open LPU page",
                         command=lambda: self._compare_open_page(None))
        try:
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            menu.grab_release()

    def _build_owners_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        card, body = self._card(pad, "WHO OWNS A LOCK")
        card.pack(fill="both", expand=True)

        LF = ("Segoe UI", 10)
        # The full how-it-works text used to sit here as a multi-paragraph
        # block plus a rarity legend — too much noise on the page. It now lives
        # behind a single (i) on the card's title bar (next to "WHO OWNS A
        # LOCK") that reveals it on hover; the rarity legend was dropped
        # entirely (it is not needed on this tab).
        owners_help = (
            "Search a lock by name (or pick a belt) to see which collectors on "
            "the LPU leaderboard own it. The first search loads every listed "
            "collection, which can take a few minutes; after that, searches are "
            "instant until you refresh.\n\n"
            "“Top wishlist owners” — the 10 collectors who own the "
            "most locks on your wishlist (handy for spotting who to approach "
            "for a trade). It reads the loaded collections, so it shares that "
            "same first-time load.\n\n"
            "“Top Bazaar sellers” — the sellers who currently have "
            "the most of your wishlist locks listed for sale on the LPU Lock "
            "Bazaar. This reads the live Bazaar feed rather than collections, "
            "so it’s instant and needs no load.\n\n"
            "A ★ after a lock or seller means it’s for sale on the LPU "
            "Lock Bazaar.\n\n"
            "Double-click an owner to open their LPU profile. Right-click an "
            "owner to compare trades — locks they own on your wishlist, and "
            "locks YOU own on theirs. Anonymous collectors are shown but "
            "can’t be opened.")
        # the (i) sits on the card's title bar, right next to "WHO OWNS A LOCK"
        _info_parent = getattr(card, "title_bar", None) or body
        self.owners_info_icon = tk.Label(
            _info_parent, text="ⓘ", bg=self.C_PANEL, fg=self.C_ACCENT,
            font=("Segoe UI", 12), cursor="hand2")
        self.owners_info_icon.pack(side="left", padx=(8, 0))
        self.owners_info_tip = Tooltip(self.owners_info_icon, owners_help,
                                       wraplength=470)
        # a slim row keeps the results count on the right, where it's always been
        ctrl = tk.Frame(body, bg=self.C_PANEL)
        ctrl.pack(fill="x", pady=(0, 10))
        tk.Label(ctrl, text="Find lock:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.owners_find_var = tk.StringVar()
        self.owners_find_box = ttk.Combobox(
            ctrl, textvariable=self.owners_find_var, width=30)
        self.owners_find_box.pack(side="left", padx=(0, 10))
        self.owners_find_box.bind("<KeyRelease>", self._filter_owner_locks)
        self.owners_find_box.bind("<Return>",
                                  lambda *_: self._start_owner_search())
        self.owners_find_box.bind("<<ComboboxSelected>>",
                                  self._clear_combo_highlight)
        tk.Label(ctrl, text="Belt:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.owners_belt_var = tk.StringVar(value="All belts")
        self.owners_belt_box = ttk.Combobox(
            ctrl, textvariable=self.owners_belt_var, width=11, state="readonly",
            values=["All belts", "White", "Yellow", "Orange", "Green", "Blue",
                    "Purple", "Brown", "Red", "Black", "Unranked"])
        self.owners_belt_box.pack(side="left", padx=(0, 10))
        self.owners_belt_box.bind(
            "<<ComboboxSelected>>", lambda *_: self._on_owners_belt_changed())
        self.owners_btn = FlatButton(ctrl, "Search owners",
                                     command=self._start_owner_search,
                                     kind="primary")
        self.owners_btn.pack(side="left")
        # the results count shares this controls row (it used to sit on its own
        # row above, which only added a gap) — flush right, clipping gracefully
        # on a narrow window
        self.owners_count_var = tk.StringVar(value="")
        tk.Label(ctrl, textvariable=self.owners_count_var, anchor="e",
                 bg=self.C_PANEL, fg=self.C_MUTE, font=LF).pack(
            side="right", fill="x", expand=True, padx=(12, 0))
        # The other four buttons get their OWN row. On one row with the Find
        # box and the belt filter they needed ~1290px, so at the app's default
        # 1200px window "Export CSV" was never drawn at all and "Top Bazaar
        # sellers" was clipped mid-word — three of five features unreachable
        # with no keyboard alternative.
        ctrl2 = tk.Frame(body, bg=self.C_PANEL)
        ctrl2.pack(fill="x", pady=(0, 10))
        self.owners_refresh_btn = FlatButton(ctrl2, "Refresh all",
                                             command=self._refresh_owners,
                                             kind="outline")
        self.owners_refresh_btn.pack(side="left")
        self.wishtop_btn = FlatButton(
            ctrl2, "Top wishlist owners",
            command=self._start_wishlist_top_owners, kind="outline")
        self.wishtop_btn.pack(side="left", padx=(10, 0))
        self.bztop_btn = FlatButton(
            ctrl2, "Top Bazaar sellers",
            command=self._start_bazaar_top_sellers, kind="outline")
        self.bztop_btn.pack(side="left", padx=(10, 0))
        self.owners_export_btn = FlatButton(
            ctrl2, "Export CSV", command=self._export_owners_csv,
            kind="outline")
        self.owners_export_btn.pack(side="left", padx=(10, 0))

        table = tk.Frame(body, bg=self.C_PANEL)
        table.pack(fill="both", expand=True)
        cols = ("lock", "belt", "rarity", "owner", "owned", "pad")
        heads = ("Lock", "Belt", "Rarity", "Owner", "Their collection", "")
        style = ttk.Style(self)
        style.configure("Owners.Treeview", font=("Segoe UI", 11), rowheight=26)
        style.configure("Owners.Treeview.Heading", font=("Segoe UI Semibold", 10))
        self.owners_tree = ttk.Treeview(table, columns=cols, show="headings",
                                        style="Owners.Treeview")
        specs = [("lock", 250, "w", False), ("belt", 78, "w", False),
                 ("rarity", 90, "w", False), ("owner", 200, "w", False),
                 ("owned", 120, "center", False), ("pad", 20, "w", True)]
        for (c, w, anchor, stretch), h in zip(specs, heads):
            self.owners_tree.heading(c, text=h)
            self.owners_tree.column(c, width=w, anchor=anchor, stretch=stretch)
        vs = ttk.Scrollbar(table, orient="vertical", command=self.owners_tree.yview)
        self.owners_tree.configure(yscrollcommand=vs.set)
        self.owners_tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.owners_tree.tag_configure("odd", background=self.C_PANEL)
        self.owners_tree.tag_configure("even", background=self.C_FIELD)
        self.owners_tree.tag_configure("ownergrp", background=self.C_SEL,
                                       foreground=self.C_ACCENT)
        self.owners_tree.bind("<Double-1>", self._owners_open_profile)
        self.owners_tree.bind("<Button-3>", self._owners_context_menu)
        self._owners_profiles = {}

        self._owners_cache = []        # cached list of owner dicts (all listed collectors)
        self._owners_loaded_at = None
        self._pending_owner_lock_id = None
        self._owners_load_mode = "search"   # or "wishtop"
        self._owners_export = None          # (headers, rows) for CSV export
        # v7.0.2 (C16): this page is HIDDEN (the tab was retired in v6.2.8 and
        # its loader raises "retired" since v7.0.1), so building it no longer
        # reads owners_cache.json off the disk or runs the catalog query that
        # filled its autocomplete — that work happened at every launch for a
        # screen nobody can open. Both are done on demand instead, in
        # _run_or_load_owners / _reload_owner_lock_names, so the code still
        # works unchanged if the tab is ever brought back.
        self._owners_warm = False      # has the on-disk cache been read yet?

    def _owners_warm_start(self):
        """Read owners_cache.json (saved after each full load) and fill the
        autocomplete — once, and only when the hidden Owners page is actually
        driven. Was done at startup until v7.0.2."""
        if getattr(self, "_owners_warm", False):
            return
        self._owners_warm = True
        cached, cached_at = load_owners_cache()
        if cached:
            self._owners_cache = cached
            self._owners_loaded_at = cached_at
            age_h = max(0, int((datetime.datetime.now()
                                - cached_at).total_seconds() // 3600))
            self.owners_count_var.set(
                f"{len(cached)} collections ready (cached {age_h}h ago "
                f"\u2014 \u201cRefresh all\u201d for latest)")
        self._reload_owner_lock_names()   # fill the autocomplete suggestions

    def _start_owner_search(self):
        # a manual search (box / Enter / button) is name+belt based, no lock id
        self._run_or_load_owners(self.owners_find_var.get().strip(),
                                 lock_id=None)

    def _run_or_load_owners(self, q, lock_id=None):
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        belt = (self.owners_belt_var.get()
                if hasattr(self, "owners_belt_var") else "All belts")
        if not lock_id and not q and belt in ("", "All belts"):
            messagebox.showinfo(
                "Owners",
                "Type part of a lock name, or pick a belt, to search for.")
            return
        conn = db()
        n = conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
        conn.close()
        if not n:
            messagebox.showinfo(
                "Owners",
                "The lock catalog is empty, so lock names can't be resolved.\n\n"
                "Update the LPU catalog first (Locks tab \u2192 Update LPU "
                "catalog).")
            return
        self._pending_owner_lock_id = lock_id
        # Owners came only from the PUBLIC leaderboard (collectors listed there,
        # with anyone set to Anonymous shown as "Anonymous"); people who kept
        # their profile off the leaderboard were never looked up \u2014 that
        # opt-out is respected. (v7.0.1: the loader itself is retired.)
        if self._owners_cache:
            self._run_owner_search(q, lock_id=lock_id)
            return
        # Guard against a duplicate load: the buttons get disabled below, but
        # the Find box's <Return> binding still fires, which could start a
        # SECOND load in parallel.
        if getattr(self, "_owners_loading", False):
            return
        # need to load all listed collections first
        self._owners_loading = True
        self._owners_load_mode = "search"
        self.owners_btn.config(state="disabled")
        self.owners_btn.config(text="Loading\u2026")
        self.owners_refresh_btn.config(state="disabled")
        self.wishtop_btn.config(state="disabled")
        self.status.set("Loading every listed LPU collection\u2026 this can "
                        "take a few minutes the first time.")
        threading.Thread(target=self._owners_load_worker, args=(q,),
                         daemon=True).start()

    def _owners_load_worker(self, q):
        try:
            owners = load_top_owners(None, lambda s: self.q.put(("status", s)))
            # warm the Lock Bazaar feed too so ★ for-sale marks are ready
            try:
                _bazaar_dataset(lambda s: self.q.put(("status", s)))
            except Exception:
                pass
            self.q.put(("owners_loaded", (owners, q)))
        except Exception as ex:
            self.q.put(("owners_error",
                        ("Couldn't load collections",
                         "Couldn't load the collections:\n\n" + str(ex))))

    def _run_owner_search(self, q, lock_id=None, bazaar_retry=True):
        self._owners_last_query = q
        self._owners_last_lock_id = lock_id
        conn = db()
        rows = conn.execute(
            "SELECT id, name, belt, belt_full, owner_count"
            " FROM locks").fetchall()
        conn.close()
        if lock_id:
            # exact-id search (from a right-clicked row): match ONLY this lock,
            # so same-named entries at other belts don't all pull in and list
            # an owner once per variant.
            by_id = {r[0]: (r[1], _disp_belt(r[2], r[3]), r[4])
                     for r in rows}
            nm, db_belt, cnt0 = by_id.get(lock_id, (q or lock_id, "", None))
            matches = {lock_id: (nm, db_belt, cnt0)}
        else:
            belt = (self.owners_belt_var.get()
                    if hasattr(self, "owners_belt_var") else "All belts")
            ff = _fold(q) if q else ""
            matches = {}
            for lid, lname, lbelt, lbf, lcnt in rows:
                if ff and ff not in _fold(lname or ""):
                    continue
                # canonical "Black" in the filter matches Black 1..5 (all
                # stored canonically as "Black").
                if belt and belt != "All belts" and (lbelt or "") != belt:
                    continue
                matches[lid] = (lname, _disp_belt(lbelt, lbf), lcnt)
        for r in self.owners_tree.get_children():
            self.owners_tree.delete(r)
        self._owners_profiles = {}
        if not matches:
            self.owners_count_var.set("No locks match that name/belt")
            self._owners_export = None
            return
        # ---- Lock Bazaar overlay: locks currently FOR SALE get a ★ and their
        # seller is listed as an owner. Uses the (10-min cached) bazaar feed;
        # if it isn't cached yet, render now and refresh once it arrives.
        bz_data = self._bazaar_data_fresh()
        if bz_data is None and bazaar_retry:
            self._kick_bazaar_refresh(q, lock_id)
        bz_by_key = {}          # (lname, dbelt) -> {folded seller: entry}
        if bz_data:
            for lid, (lname, dbelt, _cnt) in matches.items():
                # exact LPU-id match first (production rows embed the lock
                # id), name-token match as a defensive union
                ents = list(bazaar_entries_for_lock_id(lid, bz_data))
                have = {_bazaar_entry_key(e) for e in ents}
                for e in bazaar_entries_for_lock(lname, dbelt, bz_data):
                    if _bazaar_entry_key(e) not in have:
                        ents.append(e)
                if ents:
                    sellers = bz_by_key.setdefault((lname, dbelt), {})
                    for e in ents:
                        sx = _bz_seller(e)
                        if sx:
                            sellers.setdefault(_fold(sx), e)
        bz_by_key = {k: v for k, v in bz_by_key.items() if v}
        # non-anonymous cached owners by folded display name, to link a bazaar
        # seller back to their LPU profile / collection size when possible.
        by_name = {}
        for o in self._owners_cache:
            eff = self._owner_effective_name(o)
            if not o["anon"] and not _is_no_display_name(eff):
                by_name.setdefault(_fold(eff), o)
        # collect (lock name, belt, owner, star), deduped so one owner never
        # repeats for the same displayed lock name, hiding owners with no real
        # display name. Anonymous owners are never ★-matched by their hidden
        # name (that would de-anonymize them).
        seen = set()
        results = []
        for o in self._owners_cache:
            if not self._owner_listable(o):
                continue
            owned = o["owned"]
            for lid, (lname, dbelt, lcnt) in matches.items():
                if lid in owned:
                    key = (lname, o["uid"])
                    if key in seen:
                        continue
                    seen.add(key)
                    star = (not o["anon"] and
                            _fold(o["name"]) in bz_by_key.get((lname, dbelt), {}))
                    results.append((lname, dbelt, lcnt, o, star))
        # sellers on the Bazaar who aren't already listed above for that lock
        cnt_by_key = {(ln, db_): c for (ln, db_, c) in matches.values()}
        for (lname, dbelt), sellers in bz_by_key.items():
            listed = {_fold(o["name"]) for ln, _b, _c, o, _s in results
                      if ln == lname and not o["anon"]}
            for sf, e in sellers.items():
                if sf in listed:
                    continue
                cached = by_name.get(sf)
                seller_name = cached["name"] if cached else _bz_seller(e)
                # profile link: a cached collections match gives uid (plus
                # their collection size); otherwise the feed's own sellerId
                # IS their LPU profile id, so the link still works.
                uid = (cached["uid"] if cached
                       else str(e.get("sellerId") or "").strip())
                key = (lname, uid or ("bz:" + sf))
                if key in seen:
                    continue
                seen.add(key)
                results.append((lname, dbelt, cnt_by_key.get((lname, dbelt)),
                                {"uid": uid, "name": seller_name, "anon": False,
                                 "own_count": (cached["own_count"] if cached else None),
                                 "bz_price": _bz_price(e)},
                                True))
        results.sort(key=lambda x: (x[0].lower(), (x[3]["name"] or "").lower()))
        capped = results[:3000]     # guard against huge belt-only result sets
        for i, (lname, dbelt, lcnt, o, star) in enumerate(capped):
            owner_disp = self._owner_display_name(o)
            lock_disp = lname + (" \u2605" if star else "")
            rar = _rarity_stars(lcnt)
            if o.get("own_count") is not None:
                coll = f'{o["own_count"]} locks'
            else:
                coll = o.get("bz_price") or "for sale"
            iid = self.owners_tree.insert(
                "", "end",
                values=(lock_disp, dbelt or "\u2014", rar, owner_disp,
                        coll, ""),
                tags=("even" if i % 2 else "odd",))
            if not o["anon"] and o["uid"]:
                # v7.0.3: percent-encode - a display name is member-controlled
                # text going into a URL's query string. Unencoded, an "&" cuts
                # the name short everywhere it is read back, and the tail lands
                # as extra parameters.
                safe = urllib.parse.quote(
                    (self._owner_effective_name(o) or "").replace(" ", "_"), safe="")
                self._owners_profiles[iid] = (
                    f'https://lpubelts.com/#/profile/{o["uid"]}'
                    f'?name={safe}&collection=Own')
        n_owners = len({(o["uid"] or ("bz:" + _fold(o["name"] or "")))
                        for _, _, _c, o, _s in results})
        n_stars = sum(1 for *_x, s in results if s)
        star_txt = f", {n_stars} \u2605 on the Bazaar" if n_stars else ""
        more = " (showing first 3000)" if len(results) > 3000 else ""
        # When searching a single lock, LPU's own aggregate count is usually
        # HIGHER than the number of owners we can list, because many owners
        # keep their profile off the public leaderboard (or their collection
        # can't be read). Show that total so the gap is explained, not
        # mysterious.
        total_txt = ""
        if len(matches) == 1:
            lcnt = next(iter(matches.values()))[2]
            if lcnt is not None and lcnt > n_owners:
                total_txt = (f" \u00b7 LPU counts {lcnt} total (others aren't "
                             f"on the public leaderboard)")
        self.owners_count_var.set(
            f"{n_owners} listed owner(s) across {len(matches)} matching "
            f"lock(s){star_txt}{more}{total_txt}")
        # keep a clean tabular copy for CSV export (one row per lock+owner)
        exp_rows = []
        for (lname, dbelt, lcnt, o, star) in capped:
            if o.get("own_count") is not None:
                coll = o["own_count"]
            else:
                coll = o.get("bz_price") or "For sale on Bazaar"
            exp_rows.append([lname + (" \u2605" if star else ""), dbelt or "",
                             _rarity_stars(lcnt),
                             self._owner_display_name(o),
                             coll])
        self._owners_export = {
            "label": "owner_search",
            "headers": ["Lock", "Belt", "Rarity", "Owner", "Owns (total)"],
            "rows": exp_rows,
        }

    def _refresh_owners(self):
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        q = self.owners_find_var.get().strip() or None
        self._pending_owner_lock_id = None
        self._owners_load_mode = "search"
        self.owners_btn.config(state="disabled")
        self.owners_btn.config(text="Loading\u2026")
        self.owners_refresh_btn.config(state="disabled")
        self.wishtop_btn.config(state="disabled")
        self.status.set("Refreshing every listed LPU collection\u2026")
        threading.Thread(target=self._owners_load_worker, args=(q,),
                         daemon=True).start()

    def _start_wishlist_top_owners(self):
        """Find the 10 collectors who own the most of MY wishlist. Runs
        straight away: collections are disk-cached, so there is no
        minutes-long wait to warn about anymore."""
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        conn = db()
        wish = conn.execute(
            "SELECT COUNT(*) FROM my_collection WHERE status IN ('wishlist','both')"
        ).fetchone()[0]
        ncat = conn.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
        conn.close()
        if not wish:
            messagebox.showinfo(
                "Top wishlist owners",
                "Your wishlist is empty, so there's nothing to match.\n\n"
                "Import your LPU profile first (so your wishlist loads), then "
                "try again.")
            return
        if not ncat:
            messagebox.showinfo(
                "Top wishlist owners",
                "The lock catalog is empty, so lock names can't be resolved.\n\n"
                "Update the LPU catalog first (Locks tab \u2192 Update LPU "
                "catalog).")
            return
        if self._owners_cache:
            self._show_wishlist_top_owners()
            return
        # Guard against a duplicate multi-minute leaderboard load already in
        # flight (e.g. started from the Find box) \u2014 same guard as
        # _run_or_load_owners. Without it, two loads could run in parallel.
        if getattr(self, "_owners_loading", False):
            return
        # load every listed collection first, then show the top owners
        self._owners_loading = True
        self._owners_load_mode = "wishtop"
        self.owners_btn.config(state="disabled")
        self.owners_refresh_btn.config(state="disabled")
        self.wishtop_btn.config(state="disabled", text="Loading\u2026")
        self.status.set("Loading every listed LPU collection\u2026 this can "
                        "take a few minutes the first time.")
        threading.Thread(target=self._owners_load_worker, args=(None,),
                         daemon=True).start()

    def _show_wishlist_top_owners(self):
        """Score every cached collector by how many of my wishlist locks they
        own, then list the top 10 grouped by owner with their matching locks."""
        conn = db()
        wish_ids = {r[0] for r in conn.execute(
            "SELECT lock_id FROM my_collection WHERE status IN ('wishlist','both')")}
        info = {r[0]: (r[1], r[2], r[3], r[4]) for r in conn.execute(
            "SELECT id, name, belt, belt_full, owner_count FROM locks")}
        conn.close()
        for r in self.owners_tree.get_children():
            self.owners_tree.delete(r)
        self._owners_profiles = {}
        if not wish_ids:
            self.owners_count_var.set("Your wishlist is empty")
            self._owners_export = None
            return
        # score each collector by wishlist overlap (skip no-display-name unless
        # anonymous), keep those with at least one match
        scored = []
        for o in self._owners_cache:
            if not self._owner_listable(o):
                continue
            have = wish_ids & o["owned"]
            if have:
                scored.append((len(have), o, have))
        scored.sort(key=lambda x: (-x[0], (x[1]["name"] or "").lower()))
        top = scored[:10]
        if not top:
            self.owners_count_var.set(
                "No listed collector owns any of your wishlist")
            self.status.set("No listed collector owns any of your wishlist "
                            "locks.")
            self._owners_export = None
            return
        row_i = 0
        export_rows = []
        for rank, (cnt, o, have) in enumerate(top, 1):
            owner_disp = self._owner_display_name(o)
            head = self.owners_tree.insert(
                "", "end",
                values=(f"#{rank}   {owner_disp}", "", "", "",
                        f"{cnt} of your wishlist", ""),
                tags=("ownergrp",))
            if not o["anon"] and o["uid"]:
                # v7.0.3: percent-encode - a display name is member-controlled
                # text going into a URL's query string. Unencoded, an "&" cuts
                # the name short everywhere it is read back, and the tail lands
                # as extra parameters.
                safe = urllib.parse.quote(
                    (self._owner_effective_name(o) or "").replace(" ", "_"), safe="")
                self._owners_profiles[head] = (
                    f'https://lpubelts.com/#/profile/{o["uid"]}'
                    f'?name={safe}&collection=Own')
            # CSV: an owner header row (rank + owner), then one row per lock
            # below it with rank/owner blank — mirrors the grouped on-screen view
            export_rows.append([rank, owner_disp, "", "", ""])
            # their matching wishlist locks, deduped by display name + belt
            names = set()
            for lid in have:
                nm, belt, bf, lcnt = info.get(lid, (lid, "", "", None))
                names.add((nm or lid, _disp_belt(belt, bf), lcnt))
            for nm, dbelt, lcnt in sorted(names, key=lambda x: x[0].lower()):
                rar = _rarity_stars(lcnt)
                self.owners_tree.insert(
                    "", "end",
                    values=(f"        \u2022 {nm}", dbelt or "\u2014", rar,
                            "", "", ""),
                    tags=("even" if row_i % 2 else "odd",))
                row_i += 1
                export_rows.append(["", "", nm, dbelt or "", rar])
        self.owners_count_var.set(
            f"Top {len(top)} collector(s) by wishlist overlap")
        # grouped tabular copy for CSV export: owner header row, then its locks
        self._owners_export = {
            "label": "wishlist_top_owners",
            "headers": ["Rank", "Owner", "Lock", "Belt", "Rarity"],
            "rows": export_rows,
        }
        self.status.set(
            f"Top {len(top)} owners for your wishlist ({len(wish_ids)} "
            "wishlist locks). Double-click an owner to open their profile.")

    def _export_owners_csv(self):
        """Export the current Owners results (either an owner search or the
        \u201cTop wishlist owners\u201d list) to a CSV file."""
        import csv
        exp = getattr(self, "_owners_export", None)
        if not exp or not exp.get("rows"):
            messagebox.showinfo(
                "Export CSV",
                "There are no owner results to export yet.\n\n"
                "Run a search, or use \u201cTop wishlist owners\u201d, first.")
            return
        default_name = (exp.get("label", "owners") + "_"
                        + datetime.datetime.now().strftime("%Y%m%d_%H%M")
                        + ".csv")
        path = filedialog.asksaveasfilename(
            title="Export owners (CSV)",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV file", "*.csv")])
        if not path:
            return   # cancelled
        try:
            # utf-8-sig so Excel shows accented lock/owner names correctly
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(exp["headers"])
                w.writerows([[_xl_safe(c) for c in row]
                             for row in exp["rows"]])
        except Exception as ex:
            messagebox.showerror("Export CSV",
                                 f"Couldn't write the file:\n{ex}")
            return
        self.status.set(f"Exported {len(exp['rows'])} row(s) to {path}.")
        if messagebox.askyesno(
                "Export complete",
                f"Exported {len(exp['rows'])} row(s) to:\n{path}\n\n"
                "Open the file now?"):
            # v8.0.3: one opener. The old fallback handed a file:// URL to
            # open_url, which refuses non-http(s) — so on anything without
            # os.startfile this button did nothing at all.
            # And SAY SO when it fails: throwing the answer away is what
            # turned the same problem into a silent one everywhere else.
            if not open_local_file(path):
                messagebox.showwarning(
                    "Export",
                    "The file was saved, but couldn't be opened from here."
                    "\n\nIt is at:\n" + str(path))

    def _owners_open_profile(self, _e):
        sel = self.owners_tree.selection()
        if not sel:
            return
        url = self._owners_profiles.get(sel[0])
        if url:
            open_url(url)


    @staticmethod
    def _owner_name_from_url(url):
        """Collector display name embedded in a profile link's name= param."""
        m = re.search(r"[?&]name=([^&]+)", url or "")
        if not m:
            return "this collector"
        return urllib.parse.unquote(m.group(1)).replace("_", " ")

    def _owners_context_menu(self, event):
        """Right-click on an Owners row: compare trades with that collector,
        or open their LPU profile. Rows without a public profile (anonymous
        collectors, the indented lock lines, Bazaar sellers without an LPU
        match) get an explanatory disabled entry instead."""
        iid = self.owners_tree.identify_row(event.y)
        if not iid:
            return
        self.owners_tree.selection_set(iid)
        self.owners_tree.focus(iid)
        url = self._owners_profiles.get(iid)
        menu = tk.Menu(self, tearoff=0)
        if url:
            who = self._owner_name_from_url(url)
            menu.add_command(
                label=f"Compare trades with {who}",
                command=lambda i=iid: self._owners_compare_row(i))
            menu.add_separator()
            menu.add_command(
                label=f"Open {who}'s LPU profile",
                command=lambda u=url: open_url(u))
        else:
            menu.add_command(label="No public LPU profile for this row",
                             state="disabled")
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _owners_compare_row(self, iid):
        """Run the Compare tab against this collector's profile — the results
        show BOTH trade directions: locks they own that are on your wishlist,
        and locks YOU own that are on THEIR wishlist."""
        url = self._owners_profiles.get(iid)
        if not url:
            self.status.set("That row has no public LPU profile to compare.")
            return
        self.compare_url_var.set(url)
        self._show_tab("Compare")
        self._start_compare()
    def _reload_owner_lock_names(self):
        """Refill the Owners 'Find lock' autocomplete list from the catalog,
        honoring the Owners belt filter."""
        if not hasattr(self, "owners_find_box"):
            return
        belt = (self.owners_belt_var.get()
                if hasattr(self, "owners_belt_var") else "All belts")
        self.owners_find_box["values"] = self._all_lock_names(belt=belt)

    def _filter_owner_locks(self, evt=None):
        self._owners_warm_start()          # v7.0.2 (C16): warm on demand
        """Autocomplete for the Owners 'Find lock' box — mirrors the Search
        tab: narrows the dropdown as you type and inline-completes to the first
        match (accent-blind)."""
        keysym = getattr(evt, "keysym", "") if evt is not None else ""
        if keysym in ("Up", "Down", "Return", "Escape", "Left", "Right",
                      "Tab", "Home", "End"):
            return
        typed = self.owners_find_var.get()
        belt = (self.owners_belt_var.get()
                if hasattr(self, "owners_belt_var") else "All belts")
        matches = self._all_lock_names(typed.strip(), belt=belt)
        self.owners_find_box["values"] = matches
        if keysym in ("BackSpace", "Delete") or not typed:
            return
        typed_f = _fold(typed)
        first = next((m for m in matches if _fold(m).startswith(typed_f)), None)
        if first and _fold(first) != typed_f:
            try:
                self.owners_find_var.set(first)
                self.owners_find_box.icursor(len(typed))
                self.owners_find_box.selection_range(len(typed), "end")
            except Exception:
                pass

    def _on_owners_belt_changed(self):
        """Belt dropdown changed on the Owners tab: refresh the autocomplete
        suggestions for that belt, then re-run the search if collections are
        already loaded."""
        self._reload_owner_lock_names()
        if self._owners_cache:
            self._run_owner_search(self.owners_find_var.get().strip())

    def _start_bazaar_top_sellers(self):
        """Button entry point: warn about the brief freeze the FIRST time only,
        then build the list. Once the user has seen the warning and chosen to
        proceed, it's remembered (cfg flag) and never shown again — Ferf: "no
        need to keep prompting after that".
        (The automatic re-render after a feed download calls
        _show_bazaar_top_sellers directly, so it doesn't re-prompt either.)"""
        if not self.cfg.get("bazaar_top_warned"):
            if not messagebox.askokcancel(
                    "Top Bazaar sellers",
                    "Building the Top Bazaar sellers list can take up to about "
                    "15 seconds, and the window may look frozen while it works."
                    "\n\nThis is normal — please DON'T close it. Just wait for "
                    "it to finish.\n\n(You'll only see this warning once.)\n\n"
                    "Start now?"):
                return
            # only remember it once they actually proceed, so a first-time
            # Cancel still gets the heads-up on the next click
            self.cfg["bazaar_top_warned"] = True
            save_cfg(self.cfg)
        self._show_bazaar_top_sellers()

    def _show_bazaar_top_sellers(self, bazaar_retry=True):
        """Rank the Lock Bazaar SELLERS by how many locks from YOUR wishlist
        they currently have listed for sale — like "Top wishlist owners", but
        over ACTIVE Bazaar listings instead of collections. Needs no
        collections download, so it's instant once the feed is cached."""
        conn = db()
        wish = conn.execute(
            "SELECT l.id, l.name, l.belt, l.belt_full, l.owner_count"
            " FROM my_collection m"
            " JOIN locks l ON l.id=m.lock_id WHERE m.status IN ('wishlist','both')"
        ).fetchall()
        conn.close()
        for r in self.owners_tree.get_children():
            self.owners_tree.delete(r)
        self._owners_profiles = {}
        if not wish:
            self.owners_count_var.set("Your wishlist is empty")
            self._owners_export = None
            return
        data = self._bazaar_data_fresh()
        if data is None:
            self.owners_count_var.set("Downloading the Bazaar feed\u2026")
            if bazaar_retry:
                self._kick_bazaar_top_refresh()
            return
        # group matching ACTIVE listings by seller
        sellers = {}
        pair_seen = set()
        for lid, nm, belt, bf, lcnt in wish:
            dbelt = _disp_belt(belt, bf)
            # exact LPU-id match first, name tokens as a defensive union
            ents = list(bazaar_entries_for_lock_id(lid, data))
            have = {_bazaar_entry_key(e) for e in ents}
            for e in bazaar_entries_for_lock(nm, dbelt, data):
                if _bazaar_entry_key(e) not in have:
                    ents.append(e)
            for e in ents:
                sx = _bz_seller(e)
                if not sx:
                    continue
                pk = (_fold(sx), nm)
                if pk in pair_seen:
                    continue
                pair_seen.add(pk)
                d = sellers.setdefault(_fold(sx), {"name": sx, "sid": "",
                                                   "items": []})
                if not d["sid"] and e.get("sellerId"):
                    d["sid"] = str(e.get("sellerId")).strip()
                d["items"].append((nm, dbelt, lcnt, _bz_price(e)))
        if not sellers:
            self.owners_count_var.set(
                "No active Bazaar listing matches your wishlist")
            self.status.set("No active Lock Bazaar listing matches your "
                            "wishlist right now.")
            self._owners_export = None
            return
        ranked = sorted(sellers.values(),
                        key=lambda d: (-len(d["items"]),
                                       d["name"].lower()))[:10]
        # profile links: cached collections match first (has uid), else the
        # feed's own sellerId IS their LPU profile id.
        by_name = {}
        for o in getattr(self, "_owners_cache", []):
            eff = self._owner_effective_name(o)
            if not o["anon"] and not _is_no_display_name(eff):
                by_name.setdefault(_fold(eff), o)
        export_rows = []
        row_i = 0
        for rank, d in enumerate(ranked, 1):
            cnt = len(d["items"])
            head = self.owners_tree.insert(
                "", "end",
                values=(f"#{rank}   {d['name']} \u2605", "", "", "",
                        f"{cnt} of your wishlist for sale", ""),
                tags=("ownergrp",))
            cached = by_name.get(_fold(d["name"]))
            uid = (cached["uid"] if cached else d["sid"])
            if uid:
                # v7.0.3: percent-encode (see the Owners rows above)
                safe = urllib.parse.quote(str(d["name"]).replace(" ", "_"), safe="")
                self._owners_profiles[head] = (
                    f"https://lpubelts.com/#/profile/{uid}"
                    f"?name={safe}&collection=Own")
            export_rows.append([rank, d["name"], "", "", "", ""])
            for nm, dbelt, lcnt, price in sorted(d["items"],
                                                 key=lambda x: x[0].lower()):
                rar = _rarity_stars(lcnt)
                self.owners_tree.insert(
                    "", "end",
                    values=(f"        \u2022 {nm}", dbelt or "\u2014", rar,
                            "", price or "for sale", ""),
                    tags=("even" if row_i % 2 else "odd",))
                row_i += 1
                export_rows.append(["", "", nm, dbelt or "", rar,
                                    price or ""])
        self.owners_count_var.set(
            f"Top {len(ranked)} Bazaar seller(s) with your wishlist for sale")
        self.status.set(
            f"Top {len(ranked)} Lock Bazaar sellers for your wishlist "
            f"({len(wish)} wishlist locks). Double-click a seller to open "
            "their LPU profile.")
        self._owners_export = {
            "label": "bazaar_top_sellers",
            "headers": ["Rank", "Seller", "Lock", "Belt", "Rarity",
                        "Price"],
            "rows": export_rows,
        }

    def _owner_display_name(self, o):
        """Label for a collector in the Owners tab. Anonymous collectors are
        ALWAYS shown as 'Anonymous' \u2014 this tool never reveals a hidden name."""
        if o.get("anon"):
            return "Anonymous"
        return o.get("name") or "(unknown)"

    def _owner_listable(self, o):
        """Whether a non-anonymous collector has any real name to show. (Anon
        collectors are handled by their own display path and are always
        listable.)"""
        if o.get("anon"):
            return True
        return not _is_no_display_name(self._owner_effective_name(o))

    def _owner_effective_name(self, o):
        """The collector's public display name \u2014 '' for anonymous or unknown."""
        if o.get("anon"):
            return ""
        name = (o.get("name") or "").strip()
        return "" if _is_no_display_name(name) else name

    def _kick_bazaar_top_refresh(self):
        """Fetch the Bazaar feed in the background, then re-run the
        Top-Bazaar-sellers view once. Never loops."""
        if getattr(self, "_bazaar_fetching", False):
            return
        self._bazaar_fetching = True

        def w():
            try:
                _bazaar_dataset(lambda s: self.q.put(("status", s)))
            except Exception:
                pass
            finally:
                self._bazaar_fetching = False
                self.q.put(("bazaar_top_rerun", None))
        threading.Thread(target=w, daemon=True).start()

    # ---------- SEARCH TAB ----------
    def _build_search_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        # Hidden state — the API key and profile URL are collected at startup
        # (and via the Locks tab), so they no longer clutter this screen.
        self.key_var = tk.StringVar(value=self.cfg.get("api_key", ""))
        self.profile_var = tk.StringVar(value=self.cfg.get("profile_url", ""))

        # compact toolbar: catalog + database maintenance, plus a small link to
        # change the saved API key if needed.
        toolbar = tk.Frame(pad, bg=self.C_BG)
        toolbar.pack(fill="x", pady=(0, 10))
        self.sync_btn = FlatButton(toolbar, "Update LPU catalog",
                                   command=self._start_sync, kind="ghost")
        self.sync_btn.pack(side="left")
        FlatButton(toolbar, "Clear all", command=self._clear_all,
                   kind="subtle").pack(side="left", padx=(8, 0))
        settings_link = tk.Label(toolbar, text="Settings\u2026", bg=self.C_BG,
                                 fg=self.C_MUTE,
                                 font=("Segoe UI", 9, "underline"),
                                 cursor="hand2")
        settings_link.pack(side="right")
        settings_link.bind("<Button-1>", lambda _e: self._settings_dialog())

        # search card
        search_card, search = self._card(pad, "SEARCH A LOCK")
        search_card.pack(fill="x")
        self._field_label(search, "Belt").grid(row=0, column=0, sticky="w")
        self._field_label(search, "Lock").grid(row=0, column=1, sticky="w", padx=(8, 0))
        self._field_label(search, "Sales").grid(row=0, column=2, sticky="w", padx=(8, 0))

        self.belt_filter_var = tk.StringVar(value="All belts")
        self.belt_box = ttk.Combobox(search, textvariable=self.belt_filter_var, width=13,
                                     state="readonly", values=["All belts"])
        self.belt_box.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.belt_box.bind("<<ComboboxSelected>>",
                           lambda e: (self._clear_combo_highlight(e),
                                      self._on_belt_filter_changed()))

        self.lock_var = tk.StringVar()
        self.lock_box = ttk.Combobox(search, textvariable=self.lock_var, width=40)
        self.lock_box.grid(row=1, column=1, sticky="we", pady=(2, 0), padx=(8, 0))
        self.lock_box.bind("<KeyRelease>", self._filter_locks)
        self.lock_box.bind("<<ComboboxSelected>>", lambda *_: self._on_lock_selected())
        # Pressing Enter (or leaving the box) commits the typed/auto-filled name
        # so the preview picture and Lock Bazaar check update immediately.
        self.lock_box.bind("<Return>", self._commit_lock_selection)
        self.lock_box.bind("<FocusOut>", lambda *_: self._on_lock_selected())

        # The item-condition (New / Used / Both) selector was removed in
        # 4.5.4: every search now covers BOTH new and used. The free probes
        # could never honor it anyway (they can't know an item's condition up
        # front), so the selector only ever narrowed the AI search while
        # silently doing nothing for the searches everyone actually uses.

        # Sales = venue type: auction/secondhand marketplaces, retail website
        # sales, or both in one pass.
        self.sales_var = tk.StringVar(value="Both")
        ttk.Combobox(search, textvariable=self.sales_var, width=19, state="readonly",
                     values=["Both", "Auction / secondhand", "Website sales"]).grid(
            row=1, column=2, sticky="w", pady=(2, 0), padx=(8, 0))

        self.search_btn = FlatButton(search, "⚲  Search live",
                                     command=self._start_search, kind="primary")
        self.search_btn.grid(row=1, column=3, sticky="w", padx=(12, 0), pady=(2, 0))
        search.columnconfigure(1, weight=1)

        opts = tk.Frame(search, bg=self.C_PANEL)
        opts.grid(row=2, column=0, columnspan=4, sticky="w", pady=(10, 0))
        # "Exclude pickup / meetup-only" var lives here (created before the
        # results strip); the CHECKBOX now sits on the results strip with the
        # other display filters. Off (unchecked) by default.
        self.pickup_var = tk.BooleanVar(
            value=bool(self.cfg.get("exclude_pickup", False)))
        # Optional AI web search (OFF by default). The normal search is
        # FREE — it queries eBay, ~46 marketplaces, and the LPU Lock Bazaar
        # directly. Ticking this ALSO asks an Anthropic (Claude) AI model to
        # web-search for the lock, which can surface listings on sites the
        # built-in probes don't cover. It is NOT free: it uses YOUR Anthropic
        # API key, and a full run costs real credit — measured at several US
        # dollars per search (web search + page fetches on a big model).
        # You'll be asked for a key the first time you enable it.
        self.ai_var = tk.BooleanVar(value=False)
        self.ai_check = ttk.Checkbutton(
            opts, text="Also use AI web search",
            variable=self.ai_var, command=self._toggle_ai_search)
        self.ai_check.pack(side="left", padx=(0, 18))
        # Lock-only filter var lives here (created before the results strip so
        # early code can reference it); the CHECKBOX itself now sits on the
        # results strip next to "Only eBay that ships to me". On by default.
        # Always CHECKED on startup — every launch begins with lock-only
        # filtering on, even if it was unticked in a previous session. You can
        # still untick it for the current session; it just resets to on next
        # launch.
        self.lockonly_var = tk.BooleanVar(value=True)
        # Optional Facebook Marketplace search (OFF by default). Reads only
        # public listings (no login, nothing stored), sweeps ~10 country
        # markets for the single lock being searched, and runs one market at a
        # time so it stays polite — so it's slower, and can occasionally find
        # nothing if Facebook changes their page. Single-lock searches only.
        self.fb_var = tk.BooleanVar(value=False)
        self.fb_check = ttk.Checkbutton(
            opts, text="Also search Facebook Marketplace (public listings, slower)",
            variable=self.fb_var, command=self._toggle_fb_search)
        self.fb_check.pack(side="left", padx=(0, 18))
        # Ship-to country. When set it is ALWAYS applied to the eBay API path
        # (deliveryCountry filter — free precision). The checkbox additionally
        # opens each scraped eBay listing to read its "Ships to" section —
        # accurate but slower, so it's opt-in. Single-lock searches only.
        tk.Label(opts, text="My country:", bg=self.C_PANEL, fg=self.C_MUTE
                 ).pack(side="left", padx=(6, 4))
        self.country_var = tk.StringVar(
            value=self.cfg.get("user_country") or "(not set)")
        self.country_box = ttk.Combobox(
            opts, textvariable=self.country_var, width=15, state="readonly",
            values=("(not set)",) + tuple(_COUNTRY_META))
        self.country_box.pack(side="left", padx=(0, 14))
        self.country_box.bind("<<ComboboxSelected>>", self._on_country_changed)
        # Walled-sites + Phone-link CONTROLS moved into the Settings dialog
        # (v6.4.0, per Ferf — keeps the search card clean). The variables are
        # still created here unconditionally: the toggles, status polls and
        # startup paths all reference them whether or not the dialog is open.
        self._walled_enabled = bool(self.cfg.get("walled_ext_enabled", False))
        self.walled_var = tk.BooleanVar(value=self._walled_enabled)
        self.walled_status_lbl = None
        self.phone_var = tk.BooleanVar(
            value=bool(self.cfg.get("phone_enabled", False)))
        self.phone_status_lbl = None
        opts4 = tk.Frame(search, bg=self.C_PANEL)
        opts4.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        tk.Label(opts4, text="Photo scrub:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        _sbtn = tk.Label(opts4, text="Scrub now", bg=self.C_PANEL,
                         fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                         cursor="hand2")
        _sbtn.pack(side="left", padx=(0, 12))
        _sbtn.bind("<Button-1>", lambda _e: self._scrub_now())
        Tooltip(_sbtn,
                "Sweeps your choice of 12 marketplaces with a GENERIC "
                "padlock search in each site's own language and builds a "
                "photo wall of every listing \u2014 including the no-name locks "
                "a normal search can never find. A chooser pops up first: "
                "pick as many or as few sites as you want (each adds "
                "roughly 8\u201310 minutes). USD price under each photo; click "
                "a photo to open the listing.", wraplength=320)
        self.scrub_var = tk.BooleanVar(
            value=bool(self.cfg.get("scrub_nightly", False)))
        ttk.Checkbutton(opts4, text="nightly at", variable=self.scrub_var,
                        command=self._toggle_scrub_nightly).pack(side="left")
        self.scrub_time_var = tk.StringVar(
            value=str(self.cfg.get("scrub_time", "02:30")))
        _stime = ttk.Entry(opts4, textvariable=self.scrub_time_var, width=6)
        _stime.pack(side="left", padx=(2, 12))
        _stime.bind("<FocusOut>", self._scrub_time_edited)
        _stime.bind("<Return>", self._scrub_time_edited)
        _sgal = tk.Label(opts4, text="Open gallery", bg=self.C_PANEL,
                         fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                         cursor="hand2")
        _sgal.pack(side="left", padx=(0, 10))
        _sgal.bind("<Button-1>", lambda _e: self._open_scrub_gallery())
        self.scrub_status_lbl = tk.Label(opts4, text="", bg=self.C_PANEL,
                                         fg=self.C_MUTE,
                                         font=("Segoe UI", 9))
        self.scrub_status_lbl.pack(side="left")
        # The "ships to me" filter checkbox itself now lives on the RESULTS
        # strip, next to "Show USD estimate" (built in _build_ui below), so it
        # can be toggled while looking at results. The variable is created here
        # so country changes / early code can reference it safely.
        self.shipto_var = tk.BooleanVar(value=bool(self.cfg.get("shipto_only")))
        # LPU Lock Bazaar is always included; kept as hidden state (no checkbox).
        self.bazaar_var = tk.BooleanVar(value=True)
        # Extended search is now ALWAYS ON (no toggle) — deeper pages, more
        # query variants, deeper verification. Kept as always-true hidden state
        # so the rest of the plumbing is unchanged.
        self.deep_var = tk.BooleanVar(value=True)
        # main row: selected lock + results
        mainrow = tk.Frame(pad, bg=self.C_BG)
        mainrow.pack(fill="both", expand=True, pady=(14, 0))

        detail_card, detail = self._card(mainrow, "SELECTED LOCK")
        detail_card.pack(side="left", fill="y", padx=(0, 14))
        # fixed-size image frame so layout doesn't jump when a photo loads
        self.thumb_holder = tk.Frame(detail, bg=self.C_FIELD, width=200, height=200)
        self.thumb_holder.pack(pady=(0, 8))
        self.thumb_holder.pack_propagate(False)
        self.thumb_label = tk.Label(self.thumb_holder, bg=self.C_FIELD, fg=self.C_MUTE,
                                    text="select a lock", font=("Segoe UI", 9))
        self.thumb_label.place(relx=0.5, rely=0.5, anchor="center")
        self.name_var = tk.StringVar(value="")
        tk.Label(detail, textvariable=self.name_var, bg=self.C_PANEL, fg=self.C_TEXT,
                 font=("Segoe UI Semibold", 11), wraplength=190,
                 justify="center").pack(fill="x")
        self.belt_var = tk.StringVar(value="")
        tk.Label(detail, textvariable=self.belt_var, bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9), wraplength=190, justify="center").pack(
            fill="x", pady=(2, 10))
        self.lpu_btn = FlatButton(detail, "Open LPU page", command=self._open_lpu,
                                  kind="outline")
        self.lpu_btn.pack(fill="x", pady=(0, 6)); self.lpu_btn.set_enabled(False)
        self.bazaar_btn = FlatButton(detail, "Open Lock Bazaar",
                                     command=self._open_bazaar_for_lock, kind="outline")
        self.bazaar_btn.pack(fill="x"); self.bazaar_btn.set_enabled(False)
        # Why the table is emptier than the search was. This started life
        # beside the word RESULTS and grew long enough ("0 of 7 stored — 7
        # hidden by "Never show again"") to shove the filter row off the right
        # edge of the window. It belongs here: this column has the room, the
        # text can wrap, and nothing else has to move to fit it.
        self.results_note_var = tk.StringVar(value="")
        self.results_note = tk.Label(
            detail, textvariable=self.results_note_var, bg=self.C_PANEL,
            fg=self.C_ACCENT, font=("Segoe UI", 9), wraplength=190,
            justify="center")

        # Build the RESULTS card WITHOUT the stock title bar so the heading and
        # the Clear results / Open log buttons share ONE line, and the filter
        # row sits directly beneath it — compact, so the table gets more height.
        results_card, results = self._card(mainrow, "")
        results_card.pack(side="left", fill="both", expand=True)
        # Title line: "RESULTS" heading + the FILTER controls (name filter,
        # price range, site) share this line; Clear results / Open log on the
        # right. The checkbox row below then starts at the left edge, directly
        # under the word RESULTS, so every checkbox stays visible.
        titlerow = tk.Frame(results, bg=self.C_PANEL)
        titlerow.pack(fill="x", pady=(0, 6))
        tk.Frame(titlerow, bg=self.C_ACCENT, width=3, height=14).pack(
            side="left", padx=(0, 8))
        tk.Label(titlerow, text="RESULTS", bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 10)).pack(side="left")
        # The live count sits next to the word RESULTS. Packed on the far
        # right of the checkbox strip it was the first thing Tk clipped, so at
        # the default window size the user could not see how many results a
        # sweep had found.
        self.results_count_var = tk.StringVar(value="")
        tk.Label(titlerow, textvariable=self.results_count_var,
                 bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 10)).pack(side="left", padx=(10, 0))
        # NOTE pack order = clipping priority: the FILTER controls are packed
        # before the two utility buttons, so if the window is squeezed narrow
        # it's the buttons that give way — never the filters.
        self._field_label(titlerow, "Filter:").pack(side="left", padx=(14, 6))
        self.filter_var = tk.StringVar()
        fe = ttk.Entry(titlerow, textvariable=self.filter_var, width=13)
        fe.pack(side="left")
        # Debounced: a full table rebuild costs ~0.8s with a hunt's worth of
        # results loaded, so redrawing on every keystroke froze the UI for
        # seconds while typing a lock name.
        fe.bind("<KeyRelease>", lambda *_: self._debounced_refresh_table())
        # Price range (USD). Two small boxes: hide listings whose USD-estimated
        # price falls outside [min, max]. Blank = no bound. Rows whose price
        # can't be parsed/converted are KEPT (never hide on doubt). Needs live
        # rates; typing a bound loads them in the background if not cached.
        self._field_label(titlerow, "  $").pack(side="left", padx=(8, 2))
        self.price_min_var = tk.StringVar()
        pmin = ttk.Entry(titlerow, textvariable=self.price_min_var, width=6)
        pmin.pack(side="left")
        pmin.bind("<KeyRelease>", lambda *_: self._on_price_filter_changed())
        self._field_label(titlerow, "–").pack(side="left", padx=(2, 2))
        self.price_max_var = tk.StringVar()
        pmax = ttk.Entry(titlerow, textvariable=self.price_max_var, width=6)
        pmax.pack(side="left")
        pmax.bind("<KeyRelease>", lambda *_: self._on_price_filter_changed())
        # Site filter. Populated from the sites actually present in the current
        # results (updated on every refresh); "All sites" shows everything.
        self._field_label(titlerow, "  Site:").pack(side="left", padx=(8, 2))
        self.site_filter_var = tk.StringVar(value="All sites")
        # A Menubutton, not a Combobox: ttk comboboxes cannot colour
        # individual entries, and a marketplace that has stopped responding
        # needs to stand out IN THE LIST (see _rebuild_site_menu).
        self.site_filter_btn = tk.Menubutton(
            titlerow, textvariable=self.site_filter_var, width=15,
            bg=self.C_FIELD, fg=self.C_TEXT, activebackground=self.C_PANEL2,
            activeforeground=self.C_TEXT, relief="flat", anchor="w",
            highlightthickness=1, highlightbackground=self.C_LINE,
            font=("Segoe UI", 9), padx=6, indicatoron=True, direction="below")
        self.site_filter_menu = tk.Menu(
            self.site_filter_btn, tearoff=0, bg=self.C_PANEL2,
            fg=self.C_TEXT, activebackground=self.C_ACCENT,
            activeforeground="#20140a", bd=0)
        self.site_filter_btn["menu"] = self.site_filter_menu
        self.site_filter_btn.pack(side="left")
        self._site_menu_state = None      # last (choices, broken) rendered
        # utility buttons LAST (they clip first on very narrow windows)
        FlatButton(titlerow, "Open log",
                   # v8.0.3: the LOG is a file on disk, not a web link.
                   # open_url refuses anything that is not http(s) and
                   # returns False rather than raising, so from v8.0.2
                   # this button did nothing at all. Same miss as the
                   # scrub gallery — and invisible to the grep that
                   # caught that one, because there is no "file:" in it.
                   command=lambda: open_local_file(LOG_PATH),
                   kind="subtle").pack(side="right")
        FlatButton(titlerow, "Clear results", command=self._clear_results,
                   kind="subtle").pack(side="right", padx=(0, 8))
        # Checkbox row: starts at the LEFT edge (right under "RESULTS").
        fstrip = tk.Frame(results, bg=self.C_PANEL)
        fstrip.pack(fill="x", pady=(0, 8))
        # Condition dropdown and "Hide non-shippable results" removed in
        # 4.7.5 — all results always show. Vars kept as inert defaults so any
        # stray references stay harmless.
        self.dbcond_var = tk.StringVar(value="All")
        self.dbship_var = tk.BooleanVar(value=False)
        # Optional USD estimate next to foreign prices (live rates, cached
        # 12h). Remembered between sessions (v7.0.2, C14) like the other
        # display toggles — Exclude pickup, Hide older than 6 months, Only
        # eBay that ships to me.
        self.usd_var = tk.BooleanVar(value=bool(self.cfg.get("show_usd")))
        ttk.Checkbutton(fstrip, text="Show USD estimate", variable=self.usd_var,
                        command=self._usd_toggled).pack(side="left",
                                                        padx=(0, 4))
        # "Lock results only" — reversible display filter: hide token-matching
        # non-lock listings (e.g. "Sol" sunglasses vs the "Sol 2500" lock).
        # Toggle any time, before or after a scan. On by default.
        self.lockonly_check = ttk.Checkbutton(
            fstrip, text="Lock results only",
            variable=self.lockonly_var, command=self._toggle_lock_filter)
        self.lockonly_check.pack(side="left", padx=4)
        # "Ships to me" — reversible display filter (needs a country set on the
        # Search tab). Toggling ON opens each eBay listing to check, then hides
        # only the ones that definitely won't ship here.
        self.shipto_check = ttk.Checkbutton(
            fstrip, text="Only eBay that ships to me",
            variable=self.shipto_var, command=self._toggle_shipto)
        self.shipto_check.pack(side="left", padx=4)
        self._apply_shipto_state()
        # "Exclude pickup / meetup-only" — reversible display filter (hides
        # rows the source marked local-pickup-only). Toggle any time.
        ttk.Checkbutton(fstrip, text="Exclude pickup / meetup-only",
                        variable=self.pickup_var,
                        command=self._toggle_pickup).pack(side="left", padx=4)
        # Title translation is now ALWAYS ON (no checkbox): foreign titles are
        # translated into the user's country's primary language for display
        # (see _set_translate_target / _display_title). Best-effort — when the
        # free endpoint can't be reached, the built-in glossary stands in. The
        # var stays so all the existing translate plumbing is unchanged.
        self.translate_var = tk.BooleanVar(value=True)
        # "Hide listings older than 6 months" — reversible display filter that
        # replaced the translate checkbox. When ticked, rows whose source
        # published a posted date MORE than 6 months ago are hidden. Rows whose
        # age we can't tell (most sources, incl. eBay) are ALWAYS shown. Off by
        # default; toggle any time, before or after a scan.
        self.hide_old_var = tk.BooleanVar(
            value=bool(self.cfg.get("hide_old", False)))
        ttk.Checkbutton(fstrip, text="Hide listings older than 6 months",
                        variable=self.hide_old_var,
                        command=self._toggle_hide_old).pack(side="left", padx=4)
        # Live count so the result set is never a mystery ("N results", and
        # "showing first N of M" only in the extreme case the safety ceiling
        # is hit). Right-aligned, packed LAST so it clips first when narrow.

        table = tk.Frame(results, bg=self.C_PANEL)
        table.pack(fill="both", expand=True)
        # "Ship" column replaced with "Rarity" in 4.5.8; the Cond column and
        # the "Hide non-shippable results" checkbox were removed in 4.7.5 —
        # shipping/condition data is still collected and stored, just not
        # displayed or filtered on.
        # Leftmost "chk" column = a per-row checkbox (☐/☑) that IS the row's
        # highlight: ticking a box selects the row and highlighting a row ticks
        # its box. Select any rows (checkbox, click, Ctrl/Shift-click), then
        # right-click → "Open Listings" opens up to 15 of them in the browser.
        cols = ("chk", "lock", "title", "price", "site", "loc", "rarity")
        # chk header is the checkbox glyph (a select-all/clear toggle), kept
        # consistent so the sort-indicator loop never relabels it.
        heads = ("☐", "Lock", "Title", "Price", "Site", "Location", "Rarity")
        self.tree = ttk.Treeview(table, columns=cols, show="headings")
        widths = (54, 150, 360, 95, 110, 110, 64)
        # click a column header to sort: 1st click ascending, 2nd descending,
        # 3rd back to the default order (Bazaar first, newest first)
        self._res_heads = dict(zip(cols, heads))
        self._sort_col = None
        self._sort_rev = False
        self._checked_rows = set()   # iids ticked via the checkbox column
        for c, h, w in zip(cols, heads, widths):
            if c == "chk":
                # NOT sortable (a sort on it would KeyError the sort map);
                # the header is a select-all / clear-all toggle instead.
                self.tree.heading(c, text="☐",
                                  command=self._toggle_all_checks)
                self.tree.column(c, width=w, anchor="center", stretch=False)
            else:
                self.tree.heading(c, text=h,
                                  command=lambda cc=c: self._sort_by(cc))
                self.tree.column(c, width=w, anchor="w")
        vs = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", self._open_url)
        self.tree.bind("<Button-3>", self._results_context_menu)  # right-click
        # The checkbox column and the row highlight are ONE selection now.
        # A click in the checkbox column toggles that row IN the selection
        # (additive, like a checkbox) and swallows the click so it doesn't
        # collapse the highlight to just that row.
        self.tree.bind("<Button-1>", self._on_results_click)
        # …and whenever the highlight itself changes (plain click, Ctrl/Shift-
        # click, arrow keys), re-draw the ticks to match — so "Open Listings"
        # acts on exactly the rows that are lit, same set Remove/Never-show use.
        self.tree.bind("<<TreeviewSelect>>", self._sync_check_glyphs)
        # Delete/Backspace also removes the selected result row(s).
        self.tree.bind("<Delete>", lambda _e: self._remove_selected_results())
        self.tree.bind("<BackSpace>", lambda _e: self._remove_selected_results())
        # Hover thumbnails: preview the listing's photo (or the LPU catalog
        # image as a fallback) when the cursor rests on a result row.
        self._thumb_win = None
        self._thumb_lbl = None
        self._thumb_img = None
        self._thumb_cache = {}
        self._thumb_row = None
        self._thumb_after = None
        self.tree.bind("<Motion>", self._thumb_motion, add="+")
        self.tree.bind("<Leave>", lambda _e: self._thumb_hide(), add="+")
        self.tree.tag_configure("odd", background=self.C_PANEL)
        self.tree.tag_configure("even", background=self.C_FIELD)
        # "Good price" rows (deal score) get a green foreground, layered on top
        # of the odd/even background stripe.
        self.tree.tag_configure("deal", foreground=self.C_DEAL)
        # Priority locks (Locks tab -> right-click -> Mark as priority) read
        # blue and are floated to the top of the table, so the things you are
        # actively chasing are the first thing you see after a sweep.
        self.tree.tag_configure("priority", foreground=self.C_PRIORITY)
        # "Scan in progress…" overlay, shown centered over the table while a
        # search runs. Created hidden; place()/place_forget() toggles it.
        self._scan_table = table
        self.scan_overlay = tk.Label(table, text="Scan in progress…",
                                     bg=self.C_FIELD, fg=self.C_ACCENT,
                                     font=("Segoe UI Semibold", 14))

    # ---------- LOCKS TAB ----------
    def _build_locks_tab(self, wrap):
        pad = tk.Frame(wrap, bg=self.C_BG)
        pad.pack(fill="both", expand=True, padx=14, pady=12)

        card, body = self._card(pad, "LOCK DATABASE")
        card.pack(fill="both", expand=True)

        # controls: show filter + belt filter + search  (slightly larger fonts
        # on this tab since there's room)
        LF = ("Segoe UI", 10)
        ctrl = tk.Frame(body, bg=self.C_PANEL)
        ctrl.pack(fill="x", pady=(0, 10))
        tk.Label(ctrl, text="Show:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.locks_show_var = tk.StringVar(value="All locks")
        sb = ttk.Combobox(ctrl, textvariable=self.locks_show_var, width=14, state="readonly",
                          values=["All locks", "Locks I own", "My wishlist",
                                  "My priorities"])
        sb.pack(side="left", padx=(0, 12))
        sb.bind("<<ComboboxSelected>>",
                lambda *_: (self._refresh_locks_table(),
                            self._sync_hunt_wishlist_button()))
        tk.Label(ctrl, text="Belt:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.locks_belt_var = tk.StringVar(value="All belts")
        self.locks_belt_box = ttk.Combobox(ctrl, textvariable=self.locks_belt_var, width=13,
                                           state="readonly", values=["All belts"])
        self.locks_belt_box.pack(side="left", padx=(0, 12))
        self.locks_belt_box.bind("<<ComboboxSelected>>", lambda *_: self._refresh_locks_table())
        tk.Label(ctrl, text="Find:", bg=self.C_PANEL, fg=self.C_MUTE,
                 font=LF).pack(side="left", padx=(0, 6))
        self.locks_find_var = tk.StringVar()
        fe = ttk.Entry(ctrl, textvariable=self.locks_find_var, width=22)
        fe.pack(side="left")
        fe.bind("<KeyRelease>", lambda *_: self._refresh_locks_table())
        # Update profile lives here now (top-right of the database screen).
        # It reuses the saved profile URL — no need to paste it again.
        self.profile_btn = FlatButton(ctrl, "Update profile",
                                      command=self._start_profile_import, kind="primary")
        self.profile_btn.pack(side="right")
        # ---- row 2: add a lock that isn't in the LPU catalog at all.
        # Type a name, hit the button, and it joins "Show: My priorities" so it
        # gets hunted with everything else. It is NOT added to the catalog, so
        # it can't skew the belt counts or your collection percentage.
        ctrl_custom = tk.Frame(body, bg=self.C_PANEL)
        ctrl_custom.pack(fill="x", pady=(0, 8))
        tk.Label(ctrl_custom, text="Not on LPU?", bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="left", padx=(0, 6))
        self.custom_lock_var = tk.StringVar()
        ce = ttk.Entry(ctrl_custom, textvariable=self.custom_lock_var, width=30)
        ce.pack(side="left", padx=(0, 8))
        ce.bind("<Return>", lambda *_: self._add_custom_priority())
        self.add_custom_btn = FlatButton(
            ctrl_custom, "Add to priority",
            command=self._add_custom_priority, kind="outline")
        self.add_custom_btn.pack(side="left")
        tk.Label(ctrl_custom,
                 text="type any lock name and it joins your priority hunt",
                 bg=self.C_PANEL, fg=self.C_MUTE,
                 font=("Segoe UI", 9)).pack(side="left", padx=(10, 0))
        # "Clear all" for the right-click "Never show again" hides: lives up
        # here (Ferf's spec) so un-hiding is deliberate, away from the
        # results table where an accidental click could flood old junk back.
        self.clear_hidden_btn = FlatButton(
            ctrl_custom, "Clear all ‘Never show again’ (0)",
            command=self._clear_hidden_listings, kind="outline")
        self.clear_hidden_btn.pack(side="right")
        # Explains the (usually greyed-out) button on hover: how the hidden list
        # gets populated in the first place, and what this button does.
        self.clear_hidden_tip = Tooltip(self.clear_hidden_btn,
                "Right-click any search result and choose “Never show again” to "
                "keep that listing out of every future search and export. This "
                "button brings them all back. It stays greyed out until you’ve "
                "hidden at least one listing.",
                wraplength=320)
        self._sync_hidden_button()

        # The four hunt buttons live on their OWN row. Packed into the filter
        # row they needed ~1500px of window before Tk stopped clipping them —
        # at the default 1200px width the batch-hunt button and its scope
        # label simply weren't on screen.
        ctrl2 = tk.Frame(body, bg=self.C_PANEL)
        ctrl2.pack(fill="x", pady=(0, 10))
        # Batch "hunt my whole wishlist" — available from the "All locks" or
        # "My wishlist" views (it always hunts the WISHLIST regardless of the
        # view, honoring the belt filter). Runs the FREE (no-API-credit) search
        # for every wishlist lock. Can take a while and return a lot.
        # "Only new searches" — the same hunt, but shows only listings that are
        # new since the last wishlist search. Greyed out until a first wishlist
        # search has laid down a baseline to diff against. Packed FIRST so it
        # sits on the RIGHT (swapped with "Search for Wishlist Locks").
        self.hunt_new_btn = FlatButton(
            ctrl2, "Only new searches",
            command=lambda: self._toggle_wishlist_hunt(True), kind="outline")
        self.hunt_new_btn.pack(side="right", padx=(0, 10))
        # Explains the button on hover — especially while it's greyed out.
        self.hunt_new_tip = Tooltip(self.hunt_new_btn,
                "Runs your wishlist hunt but shows only listings that are NEW "
                "since your last wishlist search. Greyed out until a first "
                "wishlist search has run to set the baseline it compares "
                "against, and while the current view isn’t your wishlist.",
                wraplength=320)
        # Full wishlist hunt — now on the LEFT of the pair.
        self.hunt_wishlist_btn = FlatButton(
            ctrl2, "Search for Wishlist Locks",
            command=lambda: self._toggle_wishlist_hunt(False), kind="outline")
        self.hunt_wishlist_btn.pack(side="right", padx=(0, 10))
        # Batch hunt — any set of locks: the selected rows (Ctrl/Shift-click),
        # or the whole filtered view when nothing is selected ("every Purple I
        # don't own" = Belt: Purple + this button). Same FREE engine as the
        # wishlist hunt; never touches the wishlist "only new" baseline.
        self.hunt_batch_btn = FlatButton(
            ctrl2, "Hunt these locks",
            command=self._toggle_batch_hunt, kind="outline")
        self.hunt_batch_btn.pack(side="right", padx=(0, 10))
        # Escape hatch for the above: drop the row picks so "Hunt these locks"
        # goes back to meaning the whole filtered view. Enabled only when
        # something is actually picked.
        self.clear_picks_btn = FlatButton(
            ctrl2, "Clear picks",
            command=self._clear_locks_selection, kind="outline")
        # Hidden until something is actually picked. _sync_batch_hunt_button
        # packs it in (leftmost of the right-hand group, its original spot) the
        # moment a lock is selected and pack_forgets it again when the picks are
        # cleared — cleaner than a permanently-greyed button. Deliberately NOT
        # packed here, so it starts invisible.
        self._sync_hunt_wishlist_button()
        self.locks_count_var = tk.StringVar(value="")
        tk.Label(ctrl2, textvariable=self.locks_count_var, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=LF).pack(side="left")

        # table on the left, a lock-image preview on the right (fills the
        # empty space). They sit side by side in this row.
        tablerow = tk.Frame(body, bg=self.C_PANEL)
        tablerow.pack(fill="both", expand=True)

        table = tk.Frame(tablerow, bg=self.C_PANEL)
        table.pack(side="left", fill="both", expand=True)
        # "Mine" is now two columns: Owned and Wishlist, each showing a check
        # in the relevant spot (blank otherwise). "Rarity" shows stars derived
        # from how many LPU members own the lock (from the catalog sync); the
        # column still sorts by the underlying count. A trailing "pad" column
        # absorbs the extra width so the real columns group left.
        # Leftmost "chk" column mirrors the row highlight, exactly like the
        # Search tab: tick locks (checkbox or Ctrl/Shift-click) to pick the set
        # "Hunt these locks" searches. Header ☐ is a select-all / clear toggle.
        cols = ("chk", "name", "belt", "coll", "owned", "wishlist", "priority", "pad")
        heads = ("☐", "Lock", "Belt", "Rarity", "Owned", "Wishlist", "Priority", "")
        # slightly larger row + heading fonts on this tab (there's space)
        style = ttk.Style(self)
        style.configure("Locks.Treeview", font=("Segoe UI", 11), rowheight=26)
        style.configure("Locks.Treeview.Heading", font=("Segoe UI Semibold", 10))
        self.locks_tree = ttk.Treeview(table, columns=cols, show="headings",
                                       style="Locks.Treeview")
        col_specs = [("chk", 54, "center", False),
                     ("name", 320, "w", False), ("belt", 88, "center", False),
                     ("coll", 88, "center", False),
                     ("owned", 66, "center", False), ("wishlist", 76, "center", False),
                     ("priority", 72, "center", False),
                     ("pad", 20, "w", True)]
        self._locks_sort = ("name", False)   # (column, reverse)
        for (c, w, anchor, stretch), h in zip(col_specs, heads):
            if c == "chk":
                # NOT sortable (a sort on it would KeyError the sort map); the
                # header ☐ is a select-all / clear-all toggle instead.
                self.locks_tree.heading(c, text="☐",
                                        command=self._toggle_all_locks)
            elif c in ("name", "belt", "coll"):
                self.locks_tree.heading(
                    c, text=h, command=lambda col=c: self._sort_locks(col))
            else:
                self.locks_tree.heading(c, text=h)
            self.locks_tree.column(c, width=w, anchor=anchor, stretch=stretch)
        vs = ttk.Scrollbar(table, orient="vertical", command=self.locks_tree.yview)
        self.locks_tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.locks_tree.pack(side="left", fill="both", expand=True)
        self.locks_tree.tag_configure("odd", background=self.C_PANEL)
        self.locks_tree.tag_configure("even", background=self.C_FIELD)
        # priority locks read blue here and in the results table
        self.locks_tree.tag_configure("pri", foreground=self.C_PRIORITY)
        self.locks_tree.bind("<Double-1>", self._locks_open_page)
        self.locks_tree.bind("<Button-3>", self._locks_context_menu)  # right-click
        # A click in the checkbox column toggles that lock in the selection
        # (additive, like a checkbox) and swallows the click so it doesn't
        # collapse the highlight to just that row.
        self.locks_tree.bind("<Button-1>", self._on_locks_click)
        # selecting a row (single click / arrow keys) loads its image, keeps the
        # batch-hunt button honest, and redraws the ticks to match the highlight
        self.locks_tree.bind("<<TreeviewSelect>>", self._on_locks_selection)
        # Esc drops the row picks — "Hunt these locks" then means the whole view
        self.locks_tree.bind("<Escape>", self._clear_locks_selection)

        # ---- image preview panel (right side) ----
        preview = tk.Frame(tablerow, bg=self.C_PANEL, width=340)
        preview.pack(side="left", fill="y", padx=(14, 0))
        preview.pack_propagate(False)
        self.locks_thumb_holder = tk.Frame(preview, bg=self.C_FIELD,
                                           width=300, height=300)
        self.locks_thumb_holder.pack(pady=(2, 8))
        self.locks_thumb_holder.pack_propagate(False)
        self.locks_thumb_label = tk.Label(
            self.locks_thumb_holder, bg=self.C_FIELD, fg=self.C_MUTE,
            text="select a lock", font=("Segoe UI", 10))
        self.locks_thumb_label.place(relx=0.5, rely=0.5, anchor="center")
        self.locks_thumb_name = tk.StringVar(value="")
        tk.Label(preview, textvariable=self.locks_thumb_name, bg=self.C_PANEL,
                 fg=self.C_TEXT, font=("Segoe UI Semibold", 12),
                 wraplength=300, justify="center").pack(fill="x")
        self.locks_thumb_belt = tk.StringVar(value="")
        tk.Label(preview, textvariable=self.locks_thumb_belt, bg=self.C_PANEL,
                 fg=self.C_MUTE, font=("Segoe UI", 10),
                 wraplength=300, justify="center").pack(fill="x", pady=(2, 0))
        self._locks_thumb_ref = None
        self._locks_thumb_current = ""   # name of the lock the preview shows

        hint = tk.Label(
            body,
            text="Click a lock to preview it  ·  double-click for its LPU "
                 "page  ·  right-click to search it or flag a priority  ·  "
                 "Ctrl/Shift-click picks several (“Clear picks” unpicks).",
            bg=self.C_PANEL, fg=self.C_MUTE, font=("Segoe UI", 9),
            justify="left", anchor="w", wraplength=1100)
        hint.pack(fill="x", anchor="w", pady=(6, 0))
        # wrap instead of running off both edges on a narrow window
        hint.bind("<Configure>",
                  lambda e, w=hint: w.winfo_width() > 40
                  and w.config(wraplength=w.winfo_width() - 8))

    def _clear_locks_selection(self, _evt=None):
        """Drops the row picks, so 'Hunt these locks' goes back to meaning the
        whole view. Reached from the 'Clear picks' button and from Esc while
        the lock list has keyboard focus."""
        if not hasattr(self, "locks_tree"):
            return
        sel = self.locks_tree.selection()
        if sel:
            self.locks_tree.selection_remove(*sel)
        self._sync_locks_check_glyphs()
        self._sync_batch_hunt_button()

    def _refresh_locks_table(self):
        if not hasattr(self, "locks_tree"):
            return
        # Remember which LOCKS were picked so the picks survive a repaint of
        # the same view (marking priorities rebuilds every row). Changing the
        # view itself deliberately drops them — a stale pick left over from
        # another view is exactly how "Hunt these locks" ends up hunting one
        # lock when you meant the whole list.
        sig = (self.locks_show_var.get(), self.locks_belt_var.get(),
               self.locks_find_var.get().strip())
        keep_sel = set()
        if sig == getattr(self, "_locks_view_sig", None):
            idmap = getattr(self, "_locks_ids", {})
            keep_sel = {idmap.get(i) for i in self.locks_tree.selection()}
            keep_sel.discard(None)
        self._locks_view_sig = sig
        # Reset the tick-tracking set before clearing rows (same reasoning as
        # the Search tab): a clean prev keeps the <<TreeviewSelect>> sync from
        # chasing iids that are about to vanish.
        self._locks_checked = set()
        for r in self.locks_tree.get_children():
            self.locks_tree.delete(r)
        self._locks_pages = {}
        mode = self.locks_show_var.get()
        belt = self.locks_belt_var.get()
        find = self.locks_find_var.get().strip()
        q = ("SELECT locks.name, locks.belt, locks.page_url, locks.image_url,"
             " (SELECT status FROM my_collection m WHERE m.lock_id=locks.id),"
             " locks.id, locks.belt_full, locks.owner_count"
             " FROM locks WHERE 1=1")
        params = []
        if mode == "Locks I own":
            q += " AND EXISTS(SELECT 1 FROM my_collection m WHERE m.lock_id=locks.id AND m.status IN ('own','both'))"
        elif mode == "My wishlist":
            q += " AND EXISTS(SELECT 1 FROM my_collection m WHERE m.lock_id=locks.id AND m.status IN ('wishlist','both'))"
        elif mode == "My priorities":
            q += " AND EXISTS(SELECT 1 FROM priority_locks p WHERE p.lock_id=locks.id)"
        if belt and belt != "All belts":
            q += " AND locks.belt=?"; params.append(belt)
        # No SQL LIMIT: the Find box filters in Python (it folds accents and
        # punctuation), so a LIMIT here would hide matches that sort late.
        # The DISPLAY cap is applied below, after filtering.
        q += " ORDER BY locks.name"
        conn = db()
        rows = conn.execute(q, params).fetchall()
        pri_ids = priority_lock_ids(conn)    # same connection, no second open
        # Hand-added locks live outside the catalog, so they are stitched in
        # here — only in the priorities view, and only when no belt filter is
        # on (they have no belt). Same 8-field row shape as the catalog query.
        self._locks_custom_hidden = 0
        if mode == "My priorities":
            customs = custom_lock_rows(conn)
            if belt in ("", "All belts"):
                # FIRST, not appended: the 2000-row display cap truncates the
                # tail, and a hand-added lock must never be the thing dropped.
                rows = [(nm, None, None, None, None,
                         CUSTOM_ID_PREFIX + k, None, None)
                        for k, nm in customs] + list(rows)
            else:
                # they have no belt, so a belt filter excludes them — say so
                self._locks_custom_hidden = len(customs)
        conn.close()
        if find:
            ff = _fold(find)
            rows = [r for r in rows if ff in _fold(r[0])]
        # The table displays at most 2000 rows. Remember whether that cap
        # actually bit — "did it?" cannot be re-derived downstream, because the
        # hunt works on DISTINCT NAMES and the catalog repeats names across
        # belts, so 2000 rows can be fewer than 2000 names.
        self._locks_view_capped = len(rows) > 2000
        rows = rows[:2000]
        # apply the current header sort: rows are
        # (name, belt, page, image, status, id, belt_full, owner_count)
        scol, srev = getattr(self, "_locks_sort", ("name", False))
        if scol == "belt":
            rows.sort(key=lambda r: (_belt_rank(r[1] or ""),
                                     (r[6] or r[1] or "").lower(),
                                     (r[0] or "").lower()),
                      reverse=srev)
        elif scol == "coll":
            # Collectors: ascending = RAREST first; unknown counts sort last
            rows.sort(key=lambda r: (r[7] is None,
                                     r[7] if r[7] is not None else 0,
                                     (r[0] or "").lower()),
                      reverse=srev)
        else:
            rows.sort(key=lambda r: (r[0] or "").lower(), reverse=srev)
        # belt dropdown ALWAYS offers the full canonical belt list
        self.locks_belt_box["values"] = ["All belts"] + self._belt_order()
        self._locks_names = {}
        self._locks_images = {}
        self._locks_belts = {}
        self._locks_ids = {}
        self._locks_owncounts = {}
        restore = []
        shown_names = set()
        owned_rows = 0
        for i, (name, belt_v, page, image_url, status, lock_id, belt_full_v,
                own_cnt) in enumerate(rows):
            # 'both' is a lock LPU has flagged owned AND wishlisted; it ticks
            # in both columns. One ROW per lock, so the JOIN above cannot
            # draw it twice — that is why the overlap is a status value
            # rather than a second row.
            owned = "\u2714" if status in ("own", "both") else ""
            if owned:
                owned_rows += 1
            wished = "\u2714" if status in ("wishlist", "both") else ""
            # A hand-added lock is filed under NO belt \u2014 not even Unranked \u2014
            # so its Belt cell is left blank like any other unknown value. It
            # lives outside the catalog entirely, so it cannot reach the belt
            # counts, the "% of the catalog owned" bar, or the Owned/Wishlist
            # totals in the top-right corner.
            disp = _disp_belt(belt_v, belt_full_v)
            cnt = _rarity_stars(own_cnt) if own_cnt is not None else ""
            is_pri = lock_id in pri_ids
            iid = self.locks_tree.insert(
                "", "end",
                values=("\u2610", name, disp or "\u2014", cnt, owned, wished,
                        "\u2605" if is_pri else "", ""),
                tags=(("even" if i % 2 else "odd"),) +
                     (("pri",) if is_pri else ()))
            self._locks_pages[iid] = page
            self._locks_names[iid] = name
            self._locks_images[iid] = image_url
            self._locks_belts[iid] = disp
            self._locks_ids[iid] = lock_id
            self._locks_owncounts[iid] = own_cnt
            shown_names.add(name)
            if lock_id in keep_sel:
                restore.append(iid)
        # Exactly what "Hunt these locks" would search with nothing picked.
        # Must mirror _batch_hunt_names EXACTLY: distinct NAMES, and ownership
        # judged by NAME (not by this row's status) — the catalog repeats a
        # name across belts, and you can own one twin and not the other.
        if mode in ("Locks I own", "My priorities"):
            self._locks_huntable_count = len(shown_names)
        else:
            self._locks_huntable_count = len(shown_names
                                             - self._owned_lock_names())
        # Owned rows in THIS view. Counted the same way the Owned tick is
        # (status == 'own', per ROW), so it agrees with the Owned/Wishlist
        # totals in the top-right corner, which count my_collection rows.
        # Counting distinct NAMES here instead would report 631 against the
        # header's 709 and just move a contradiction somewhere else.
        #
        # The count of rows repeating a name is deliberately NOT reported.
        # It explained why "Hunt all N" is smaller than the row count — the
        # hunt searches distinct names — but that is the Hunt button's own
        # business, and a third number on this line was more to read than it
        # was worth.
        self._locks_owned_count = (
            0 if mode == "Locks I own" else owned_rows)
        if restore:
            self.locks_tree.selection_set(*restore)
            self.locks_tree.see(restore[0])
        # Say what the batch button means, not just how many rows there are:
        # "900 locks" next to "Hunt all 500 shown" read as a contradiction.
        n = len(rows)
        txt = f"{n} lock" + ("" if n == 1 else "s")
        owned_n = getattr(self, "_locks_owned_count", 0)
        # Kept SHORT on purpose: this label shares its row with the Clear
        # picks / Hunt / Search buttons, and ui_test resizes the window to
        # 900x560 and asserts they are still visible. A wordier version of
        # this line pushed "Clear picks" off the edge.
        if owned_n:
            txt += f"  ·  {owned_n} owned"
        hidden = getattr(self, "_locks_custom_hidden", 0)
        if hidden:
            txt += f"  ·  {hidden} of your own hidden (no belt)"
        self.locks_count_var.set(txt)
        self._update_locks_sort_indicator()
        self._sync_batch_hunt_button()
        self._sync_locks_check_glyphs()   # redraw ticks for any restored picks

    def _sort_locks(self, col):
        """Header click: sort the lock database. 'Lock' sorts by name (A→Z,
        then Z→A on a second click); 'Belt' sorts by belt colour (White→Black,
        then reversed)."""
        cur_col, rev = getattr(self, "_locks_sort", ("name", False))
        rev = (not rev) if cur_col == col else False
        self._locks_sort = (col, rev)
        self._refresh_locks_table()

    def _update_locks_sort_indicator(self):
        col, rev = getattr(self, "_locks_sort", ("name", False))
        arrow = " \u25BC" if rev else " \u25B2"   # down / up triangle
        if hasattr(self, "locks_tree"):
            self.locks_tree.heading(
                "name", text="Lock" + (arrow if col == "name" else ""))
            self.locks_tree.heading(
                "belt", text="Belt" + (arrow if col == "belt" else ""))
            self.locks_tree.heading(
                "coll", text="Rarity" + (arrow if col == "coll" else ""))

    def _locks_open_page(self, _evt):
        sel = self.locks_tree.selection()
        if sel:
            page = getattr(self, "_locks_pages", {}).get(sel[0])
            if page:
                open_url(page)

    def _on_locks_selection(self, _evt=None):
        """Row picks changed: redraw the checkbox ticks to match, keep the
        batch-hunt button honest about what it would search, then load the
        preview image."""
        self._sync_locks_check_glyphs()
        self._sync_batch_hunt_button()
        self._on_locks_row_selected()

    def _sync_locks_check_glyphs(self, _evt=None):
        """Redraw each Locks row's ☐/☑ glyph to match the current selection —
        the checkbox column and the highlight are one set. Only rows whose tick
        changed are touched (diffed against the last-synced set)."""
        if not hasattr(self, "locks_tree"):
            return
        try:
            sel = set(self.locks_tree.selection())
        except tk.TclError:
            return
        prev = getattr(self, "_locks_checked", set())
        for iid in (prev - sel):
            if self.locks_tree.exists(iid):
                self.locks_tree.set(iid, "chk", "☐")
        for iid in (sel - prev):
            if self.locks_tree.exists(iid):
                self.locks_tree.set(iid, "chk", "☑")
        self._locks_checked = set(sel)

    def _on_locks_click(self, evt):
        """A left-click in the Locks checkbox column toggles that lock in the
        selection (additive, like a checkbox) and swallows the click so it
        doesn't collapse the highlight to just that row. Clicks elsewhere behave
        normally — the <<TreeviewSelect>> sync keeps the ticks honest."""
        if self.locks_tree.identify_region(evt.x, evt.y) != "cell":
            return None
        # the checkbox is the FIRST (leftmost) column
        if self.locks_tree.identify_column(evt.x) != "#1":
            return None
        iid = self.locks_tree.identify_row(evt.y)
        if not iid:
            return None
        if iid in self.locks_tree.selection():
            self.locks_tree.selection_remove(iid)
        else:
            self.locks_tree.selection_add(iid)
        self._sync_locks_check_glyphs()   # reflect now, don't wait for the event
        return "break"

    def _toggle_all_locks(self):
        """Locks checkbox-column header: select-all / deselect-all. Clears the
        whole selection when anything is picked, else picks EVERY lock in the
        view (the batch hunt still warns before searching a big set)."""
        if not hasattr(self, "locks_tree"):
            return
        kids = self.locks_tree.get_children()
        if not kids:
            return
        if self.locks_tree.selection():
            self.locks_tree.selection_remove(*kids)
        else:
            self.locks_tree.selection_set(*kids)
        self._sync_locks_check_glyphs()

    def _on_locks_row_selected(self, _evt=None):
        if not HAVE_PIL:
            return
        sel = self.locks_tree.selection()
        if not sel:
            return
        iid = sel[0]
        name = getattr(self, "_locks_names", {}).get(iid)
        if not name:
            return
        belt_v = getattr(self, "_locks_belts", {}).get(iid) or ""
        own_cnt = getattr(self, "_locks_owncounts", {}).get(iid)
        img_url = getattr(self, "_locks_images", {}).get(iid)
        page_url = getattr(self, "_locks_pages", {}).get(iid)
        # Already showing this exact lock, with the same picture? Don't
        # re-fetch. Keyed on the lock ID (and image URL), NOT the name: the
        # catalog repeats names across belts, and those twins have different
        # belts, rarities and photos.
        key = (getattr(self, "_locks_ids", {}).get(iid), img_url, page_url)
        if (key == getattr(self, "_locks_thumb_key", None)
                and getattr(self, "_locks_thumb_ref", None) is not None):
            return
        self._locks_thumb_key = key
        self._locks_thumb_current = name
        self._locks_thumb_ref = None
        self.locks_thumb_name.set(name)
        if str(key[0] or "").startswith(CUSTOM_ID_PREFIX):
            self.locks_thumb_belt.set("your own entry — not in the LPU catalog")
            self.locks_thumb_label.config(image="", text="no image")
            return
        belt_txt = f"{belt_v} belt" if belt_v else ""
        if own_cnt is not None:
            belt_txt += ("  \u00b7  " if belt_txt else "") \
                        + f"owned by {own_cnt} collector(s)"
        # second line: the rarity as stars (same scale as the Locks tab)
        stars = _rarity_stars(own_cnt) if own_cnt is not None else ""
        if stars:
            belt_txt += f"\nRarity: {stars}"
        self.locks_thumb_belt.set(belt_txt)
        self.locks_thumb_label.config(image="", text="loading…")
        # v8.0.4: the photo is the catalog's own media[0] (image_url), full
        # stop. The old fallback that scraped the lock's lpubelts.com HTML page
        # for an og:image was dropped at LPU's recommendation — every lock that
        # has a photo carries it in the dataset's media array, and a lock with
        # no media simply has no photo to show.
        if img_url:
            threading.Thread(target=self._fetch_locks_thumb,
                             args=(img_url, name), daemon=True).start()
        else:
            self.locks_thumb_label.config(image="", text="no image")

    @staticmethod
    def _cached_image_path(url):
        """Return the on-disk cache path for an image URL, downloading it first
        if needed. The download is ATOMIC (temp file + os.replace) so a crash
        or disk-full mid-write can never leave a truncated file that would then
        poison this image forever (Image.open failing on every later view). A
        pre-existing file that won't open is treated as corrupt and re-fetched
        once."""
        fn = os.path.join(IMG_DIR, re.sub(r"[^A-Za-z0-9.]", "_", url)[-80:])

        def _download():
            r = requests.get(url, timeout=30,
                             headers={"User-Agent": "LockHunter/1.0"})
            r.raise_for_status()
            tmp = fn + ".part"
            with open(tmp, "wb") as f:
                f.write(r.content)
            os.replace(tmp, fn)    # atomic: fn is either old, or fully new

        if not os.path.exists(fn):
            _download()
        else:
            # Guard against an already-poisoned (truncated) cache file from an
            # older build: if it won't open, drop it and fetch a clean copy.
            try:
                with Image.open(fn) as _probe:
                    _probe.verify()
            except Exception:
                try:
                    os.remove(fn)
                except OSError:
                    pass
                _download()
        return fn

    def _fetch_locks_thumb(self, url, name):
        try:
            fn = self._cached_image_path(url)
            img = Image.open(fn)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGBA", img.size, (15, 19, 23, 255))  # C_FIELD
                img = Image.alpha_composite(bg, img).convert("RGB")
            else:
                img = img.convert("RGB")
            img.thumbnail((296, 296), Image.LANCZOS)
            self.q.put(("locks_thumb", (name, img)))
        except Exception as ex:
            self.q.put(("locks_thumb", (name, None)))
            self.q.put(("status", f"Thumbnail failed: {ex}"))

    def _locks_context_menu(self, evt):
        # select the row under the cursor, then show a right-click menu.
        # A right-click INSIDE an existing multi-selection keeps it (so
        # "Hunt the selected locks" works on Ctrl/Shift-picked rows); a
        # right-click elsewhere selects just that row, as before.
        iid = self.locks_tree.identify_row(evt.y)
        if not iid:
            return
        if iid not in self.locks_tree.selection():
            # Right-clicking outside the picks collapses them to this one row
            # (standard behaviour) — but say so, because silently turning 43
            # picks into 1 is exactly how a big hunt shrinks to nothing.
            dropped = len(self.locks_tree.selection())
            self.locks_tree.selection_set(iid)
            if dropped > 1:
                self.status.set(
                    f"Dropped your {dropped} picked locks — you right-clicked "
                    f"a row outside them. This menu now applies to this lock "
                    f"only.")
        name = getattr(self, "_locks_names", {}).get(iid)
        if not name:
            return
        menu = tk.Menu(self, tearoff=0, bg=self.C_PANEL2, fg=self.C_TEXT,
                       activebackground=self.C_ACCENT, activeforeground="#20140a",
                       bd=0)
        menu.add_command(label=f"Search for “{name}”",
                         command=lambda: self._search_lock_from_locks_tab(name))
        sel = self.locks_tree.selection()
        n_sel = len(sel)
        if n_sel > 1 and not getattr(self, "_wishlist_hunt_running", False):
            menu.add_command(label=f"Hunt the {n_sel} selected locks",
                             command=self._start_batch_hunt)
        # Priority toggle. Already-all-priority selections offer to remove;
        # anything else offers to mark (which also tidies a mixed selection
        # into all-priority).
        ids = [i for i in (getattr(self, "_locks_ids", {}).get(x) for x in sel)
               if i]
        if ids:
            pri = priority_lock_ids()
            all_pri = all(i in pri for i in ids)
            n_custom = sum(1 for i in ids if i.startswith(CUSTOM_ID_PREFIX))
            what = "lock" if len(ids) == 1 else f"{len(ids)} locks"
            menu.add_separator()
            if all_pri:
                lab = f"★  Remove {what} from priorities"
                if n_custom:
                    # a hand-added lock exists ONLY as a priority, so removing
                    # it deletes it — say so, and say HOW MANY
                    lab += (" (deletes your own entry)" if n_custom == 1
                            else f" (deletes {n_custom} of your own entries)")
                menu.add_command(
                    label=lab,
                    command=lambda v=ids: self._set_priority(v, False))
            else:
                menu.add_command(label=f"★  Mark {what} as priority",
                                 command=lambda v=ids: self._set_priority(v, True))
        # only real catalog locks have an LPU page
        if not all(str(i).startswith(CUSTOM_ID_PREFIX) for i in ids) or not ids:
            menu.add_command(label="Open LPU page",
                             command=lambda: self._locks_open_page(None))
        try:
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            menu.grab_release()

    def _set_priority(self, lock_ids, on):
        """Right-click handler: mark/unmark priority locks, then repaint the
        Locks tab and the results (priority rows are blue and float to the
        top of the results table)."""
        n = set_priority_locks(lock_ids, on)
        self._priority_names = None          # invalidate the results cache
        self._refresh_locks_table()
        self._refresh_table()
        if n is None:
            self.status.set("Couldn't save that — the database didn't accept "
                            "the change. See the log.")
            messagebox.showerror(
                "Lock Hunter",
                "Couldn't update your priority locks — the database refused "
                "the write.\n\nNothing was changed. If Lock Hunter is open in "
                "another window, close it and try again.")
            return
        # Report what CHANGED, with no arithmetic against what was asked for:
        # a mark can expand to a same-named twin, so "asked minus changed" is
        # not "how many were already priorities".
        if n:
            self.status.set(f"{n} lock(s) added to your priorities." if on
                            else f"{n} lock(s) removed from your priorities.")
        else:
            self.status.set("Those were already priorities." if on
                            else "None of those were priorities.")

    def _add_custom_priority(self):
        """'Add to priority' next to the Find box: put a lock that isn't in
        the LPU catalog onto the priority list so it gets hunted too."""
        typed = self.custom_lock_var.get().strip()
        outcome, detail = add_custom_lock(typed)
        if outcome is None:
            messagebox.showerror(
                "Lock Hunter",
                "Couldn't save that lock — the database refused the write.\n\n"
                "Nothing was changed.")
            return
        if outcome == "empty":
            self.status.set("Type a lock name first, then click "
                            "“Add to priority”.")
            return
        if outcome == "catalog":
            # it IS an LPU lock — prioritise the real thing rather than
            # creating a look-alike that would never match its photo or rarity
            ids = catalog_ids_for_name(detail)
            if not ids:
                # NEVER fall through to the "added" message: nothing is stored
                self.status.set(
                    f"Couldn't add “{detail}” — it's in the LPU catalog but "
                    f"the database wouldn't give me its entry. Try again.")
                return
            self.custom_lock_var.set("")
            self._set_priority(ids, True)
            self.status.set(
                f"“{detail}” is in the LPU catalog — added the real lock "
                f"to your priorities.")
            return
        self._priority_names = None
        self.custom_lock_var.set("")
        self._refresh_locks_table()
        self._refresh_table()
        if outcome == "exists":
            self.status.set(f"“{detail}” is already on your priority list.")
        else:
            self.status.set(
                f"Added “{detail}” to your priorities. It isn't in the LPU "
                f"catalog, so it only shows under “Show: My priorities”.")

    def _priority_name_set(self):
        """Folded names of priority locks, cached between refreshes because
        _refresh_table runs on every filter keystroke. A read failure is NOT
        cached — otherwise one hiccup during startup would silently switch the
        blue highlighting off for the rest of the session."""
        names = getattr(self, "_priority_names", None)
        if names is None:
            names = priority_lock_names()
            if names is None:
                return set()          # couldn't read; try again next refresh
            self._priority_names = names
        return names

    def _debounced_refresh_table(self, delay=250):
        """Coalesce rapid refresh requests (typing in the Filter box, a hunt
        posting one 'refresh_table' per lock) into a single redraw."""
        after_id = getattr(self, "_refresh_after", None)
        if after_id:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
        def _go():
            self._refresh_after = None
            self._refresh_table()
        self._refresh_after = self.after(delay, _go)

    def _toggle_lock_filter(self):
        """'Lock results only' is now a reversible DISPLAY filter (like 'ships
        to me'): every token-matching result is stored during a scan, and this
        just hides/shows the non-lock ones. Toggle any time, before or after a
        scan — no re-search.

        NOT remembered between sessions on purpose: every launch starts with
        lock-only filtering ON (see _build_search_tab). Until v7.0.2 this
        wrote cfg["lock_only"], which nothing ever read back — a dead key
        that made the setting look persistent."""
        self._refresh_table()

    def _toggle_pickup(self):
        """'Exclude pickup / meetup-only' is now a reversible DISPLAY filter:
        pickup-only rows are stored during a scan and this hides/shows them.
        Toggle any time, before or after a scan — no re-search."""
        self.cfg["exclude_pickup"] = bool(self.pickup_var.get())
        save_cfg(self.cfg)
        self._refresh_table()

    def _toggle_hide_old(self):
        """'Hide listings older than 6 months' — reversible DISPLAY filter.
        A row is hidden only when its source published a posted date more than
        6 months ago; rows with no known date (most, incl. eBay) always show.
        Toggle any time, before or after a scan — no re-search."""
        self.cfg["hide_old"] = bool(self.hide_old_var.get())
        save_cfg(self.cfg)
        self._refresh_table()

    def _broken_site_cache(self):
        """Sites currently flagged as not responding. Cached for a few
        seconds because _refresh_table runs on every filter keystroke and
        this is a database round-trip."""
        now = time.time()
        cached = getattr(self, "_broken_cache", None)
        if cached and now - cached[0] < 5.0:
            return cached[1]
        try:
            broken = broken_sites()
        except Exception:
            broken = {}
        self._broken_cache = (now, broken)
        return broken

    def _rebuild_site_menu(self, choices, broken):
        """(Re)draw the Site dropdown. Marketplaces that have stopped
        responding are listed in RED with a plain-language suffix, so the
        state is discoverable exactly where you'd go looking for the site."""
        state = (tuple(choices), tuple(sorted(broken)))
        if state == getattr(self, "_site_menu_state", None):
            return                      # nothing changed — don't churn the menu
        self._site_menu_state = state
        m = self.site_filter_menu
        m.delete(0, "end")

        def pick(v):
            self.site_filter_var.set(v)
            self._refresh_table()

        for c in choices:
            if c in broken:
                m.add_command(label=f"{c}  —  not responding",
                              foreground=self.C_BAD,
                              activeforeground=self.C_BAD,
                              command=lambda v=c: pick(v))
            else:
                m.add_command(label=c, command=lambda v=c: pick(v))

    def _warn_broken_sites(self):
        """After a search, tell the user ONCE about any marketplace that has
        stopped returning anything while the others keep delivering — the
        signature of a site changing its page layout. Silent from then on;
        the Site dropdown keeps showing it in red until it recovers."""
        self._broken_cache = None       # health was just written; don't let
        #                                 the 5s cache show stale colours
        try:
            fresh = take_newly_broken_sites()
        except Exception:
            return
        if not fresh:
            return
        self._refresh_table()           # repaint the dropdown BEFORE the
        #                                 dialog claims the site is red
        shown = fresh[:8]
        names = "\n".join(f"    •  {s}" for s in shown)
        if len(fresh) > len(shown):
            names += f"\n    …and {len(fresh) - len(shown)} more"
        plural = "sites have" if len(fresh) > 1 else "site has"
        messagebox.showwarning(
            "Marketplace not responding",
            f"{len(fresh)} {plural} come back empty from the last "
            f"{_HEALTH_ZERO_STREAK} full wishlist sweeps, while the other "
            f"sites kept finding listings:\n\n{names}\n\n"
            "That usually means the site changed its page layout and Lock "
            "Hunter can no longer read its results — not that you did "
            "anything wrong. Every other site is unaffected.\n\n"
            "It stays red in the Site dropdown until it works again, and "
            "clears itself the moment it does. You won't see this message "
            "again unless it recovers and then breaks a second time.")

    def _display_title(self, title):
        """The Title cell for one row: the cached English translation when
        'Translate titles' is on and available, else the glossed original.
        Leaked CSS fragments are stripped either way, so rows stored by older
        builds render their real title instead of stylesheet junk."""
        tv = getattr(self, "translate_var", None)
        if tv is not None and tv.get():
            tr = _TRANSLATE_CACHE.get(title)
            if tr:
                return _strip_css_junk(tr)
        return _glossed_title(_strip_css_junk(title))

    def _maybe_translate_async(self):
        """Fetch translations for the visible untranslated foreign titles, in
        one background thread. Skipped while a scan/hunt is filling the table
        (one batch at the end covers everything) or while a fetch is already
        running. Failures are silent — the glossary display stands in."""
        if not self.translate_var.get():
            return
        if getattr(self, "_translating", False):
            return
        if getattr(self, "_wishlist_hunt_running", False):
            return
        try:
            if self.scan_overlay.winfo_ismapped():
                return               # mid-scan: wait for the final refresh
        except Exception:
            pass
        titles = [t for t in getattr(self, "_visible_titles", [])
                  if t not in _TRANSLATE_CACHE and t not in _TRANSLATE_FAILED
                  and _needs_translation(t)]
        if not titles:
            return
        titles = titles[:80]
        self._translating = True
        gen = getattr(self, "_translate_gen", 0)

        def worker():
            try:
                got = translate_titles_free(titles)
                # Only apply if the target language hasn't changed mid-fetch: a
                # country switch bumps _translate_gen and clears the caches, so
                # results fetched for the OLD language must be discarded (the
                # cache is keyed by title only and would otherwise serve
                # stale-language text). The follow-up refresh re-translates.
                if getattr(self, "_translate_gen", 0) == gen:
                    _TRANSLATE_CACHE.update(got)
                    for t in titles:
                        if t not in got:
                            _TRANSLATE_FAILED.add(t)
                if got:
                    self.q.put(("status", log(
                        f"Translated {len(got)} title(s).")))
                else:
                    self.q.put(("status", log(
                        "Translation service unreachable — showing the "
                        "glossary instead.")))
            finally:
                self._translating = False
                self.q.put(("refresh_table", None))
        try:
            threading.Thread(target=worker, daemon=True).start()
        except Exception:
            self._translating = False   # spawn failed — never wedge the flag

    def _fb_rate_check(self):
        """Rolling-window Facebook rate limit. Returns (allowed, wait_minutes,
        used_this_hour). At most _FB_MAX_PER_HOUR Facebook sweeps per
        _FB_WINDOW_MIN minutes; timestamps live in cfg so the limit survives
        an app restart. Prunes expired entries as a side effect."""
        import time
        now = time.time()
        win = _FB_WINDOW_MIN * 60
        times = [t for t in self.cfg.get("fb_search_times", [])
                 if isinstance(t, (int, float)) and now - t < win]
        if len(times) != len(self.cfg.get("fb_search_times", [])):
            self.cfg["fb_search_times"] = times
            save_cfg(self.cfg)
        if len(times) >= _FB_MAX_PER_HOUR:
            wait = int((min(times) + win - now) // 60) + 1
            return False, max(1, wait), len(times)
        return True, 0, len(times)

    def _fb_rate_record(self):
        """Record that a Facebook sweep is being run now (persisted).
        Returns how many sweeps the rolling window now holds."""
        import time
        now = time.time()
        win = _FB_WINDOW_MIN * 60
        times = [t for t in self.cfg.get("fb_search_times", [])
                 if isinstance(t, (int, float)) and now - t < win]
        times.append(now)
        self.cfg["fb_search_times"] = times
        save_cfg(self.cfg)
        return len(times)

    def _fb_gate_for_search(self):
        """Decide whether THIS search runs the Facebook sweep, enforcing the
        hourly cap. Returns True to include Facebook.

        Ferf's spec (6.1.0 follow-up): once the {_FB_MAX_PER_HOUR}/hour limit
        is reached, the Facebook checkbox unticks ITSELF instead of nagging —
        the search that just used the last slot still runs WITH Facebook, the
        box clears for the next ones, and re-ticking it later is silent (the
        explainer shows once per program run, see _toggle_fb_search).
        A blocked attempt (box re-ticked while still over the limit) says so
        once in a dialog and unticks the box again."""
        if not bool(self.fb_var.get()):
            return False
        allowed, wait, used = self._fb_rate_check()
        if not allowed:
            self.fb_var.set(False)
            messagebox.showinfo(
                "Facebook search limit reached",
                f"To stay within Facebook's limits, Lock Hunter runs at "
                f"most {_FB_MAX_PER_HOUR} Facebook Marketplace searches "
                f"per hour.\n\nYou've used {used}. The next one is "
                f"available in about {wait} minute(s), and the Facebook "
                f"box has been unticked — tick it again then.\n\nThis "
                f"search runs WITHOUT Facebook Marketplace — everything "
                f"else (eBay, marketplaces, Lock Bazaar) runs as normal.")
            return False
        if self._fb_rate_record() >= _FB_MAX_PER_HOUR:
            # this search consumed the last slot of the hour: it still runs
            # WITH Facebook, but the box clears so the next searches don't
            # bump into the wall (status note, no popup).
            self.fb_var.set(False)
            try:
                self.status.set(
                    f"Facebook limit ({_FB_MAX_PER_HOUR}/hour) reached — "
                    "this search includes Facebook, the box is now unticked; "
                    "tick it again when the hour rolls over.")
            except Exception:
                pass
        return True

    def _on_country_changed(self, _event=None):
        name = self.country_var.get()
        if name == "(not set)":
            name = ""
        _set_shipto_country(name)     # also re-points title translation
        # Invalidate any in-flight translation: its results are in the OLD
        # language now, so bump the generation and the worker discards them
        # (the caches were already dropped inside _set_translate_target); the
        # refresh below then re-translates the visible titles into the new one.
        self._translate_gen = getattr(self, "_translate_gen", 0) + 1
        self.cfg["user_country"] = name
        save_cfg(self.cfg)
        self._apply_shipto_state()
        # the target language may have changed (caches were dropped in
        # _set_translate_target): re-render so titles re-translate into it.
        try:
            self._refresh_table()
        except Exception:
            pass
        self.status.set(
            f"Country set to {name}: eBay API results now filter to listings "
            "that deliver there." if name else "Country cleared.")

    def _toggle_shipto(self):
        """The 'ships to me' box is a reversible DISPLAY filter now. Turning it
        ON hides eBay rows already known not to ship here and kicks a
        background probe to classify the rest; turning it OFF just shows
        everything again. Works before OR after a scan, as often as you like."""
        on = bool(self.shipto_var.get())
        self.cfg["shipto_only"] = on
        save_cfg(self.cfg)
        self._refresh_table()          # instant: hide/show what we already know
        if on:
            if not _SHIPTO["name"]:
                self.status.set(
                    "Pick your country (top of the Search tab) first — the "
                    "ship-to filter needs to know where you are.")
            else:
                self._kick_shipto_probe()   # classify the not-yet-checked rows

    def _apply_shipto_state(self):
        """The per-listing check needs a country to check against. With no
        country the filter is disabled and forced off (and any rows it was
        hiding are shown again)."""
        has = bool(_SHIPTO["name"])
        try:
            self.shipto_check.config(state=("normal" if has else "disabled"))
        except Exception:
            pass
        if not has and self.shipto_var.get():
            self.shipto_var.set(False)
            try:
                self._refresh_table()
            except Exception:
                pass

    def _toggle_fb_search(self):
        """Ticking 'Also search Facebook Marketplace' turns on the optional
        Facebook sweep. It's public-listings only (no login, nothing stored),
        but slower and best-effort, so confirm before enabling. The
        explainer pops up only the FIRST time the box is ticked in a program
        run (Ferf's spec) — re-ticking later in the same session is silent.
        Unticking is always fine."""
        if not self.fb_var.get():
            return
        if getattr(self, "_fb_prompt_shown", False):
            return   # already explained this run — no repeat popup
        self._fb_prompt_shown = True
        ok = messagebox.askyesno(
            "Also search Facebook Marketplace?",
            "This also searches Facebook Marketplace across about 10 country "
            "markets for the single lock you search.\n\n"
            "It reads only PUBLIC listings — no Facebook login, and nothing "
            "about your account is used or stored.\n\n"
            "Two things to expect: it's SLOWER (Facebook is queried one "
            "market at a time to stay polite, so it adds up to a minute), and "
            "because Facebook has no real search feature for other apps, it "
            "can occasionally return nothing when Facebook changes their "
            "site.\n\nTo stay within Facebook's limits, this is capped at "
            f"{_FB_MAX_PER_HOUR} Facebook searches per hour (your other "
            "searches are unaffected).\n\nTurn on Facebook Marketplace "
            "search?")
        if not ok:
            self.fb_var.set(False)

    def _toggle_ai_search(self):
        """Ticking 'Also use AI web search' turns on the optional paid AI
        pass. With no key saved, open the key-entry dialog (which explains
        what this is, that it's optional, and that it costs money). With a
        key already saved, just confirm the cost. Unticking is always free
        and needs no confirmation."""
        if not self.ai_var.get():
            return
        if not self.cfg.get("api_key"):
            self._ai_key_dialog()
            return
        ok = messagebox.askyesno(
            "Use AI web search?",
            "AI web search is OPTIONAL — the normal search (eBay, ~46 "
            "marketplaces, Facebook, Lock Bazaar) is free and already runs "
            "without it.\n\n"
            "Turning this on ALSO asks Anthropic's Claude to web-search each "
            "lock. That can surface extra listings the built-in sites miss, "
            "but it spends your own Anthropic API credit — a full search "
            "typically costs SEVERAL US DOLLARS.\n\n"
            "Enable AI web search?")
        if not ok:
            self.ai_var.set(False)

    # ---------- walled-sites companion extension (Option 2) ----------
    def _bridge_token(self):
        """The shared pairing secret, created once and kept in cfg."""
        tok = self.cfg.get("walled_ext_token")
        if not tok:
            tok = os.urandom(16).hex()          # 128-bit
            self.cfg["walled_ext_token"] = tok
            save_cfg(self.cfg)
        return tok

    def _bridge_start(self):
        """Bring up the loopback bridge (idempotent). Returns True on success."""
        if getattr(self, "_bridge", None) is not None:
            return True
        try:
            br = _WalledBridge(self._bridge_token(),
                               on_results=self._bridge_results,
                               on_captcha=self._bridge_captcha,
                               version=VERSION)
            br.start()
            self._bridge = br
            log(f"Walled-sites bridge listening on 127.0.0.1:{br.port}")
            return True
        except Exception as ex:
            self._bridge = None
            log(f"Walled-sites bridge could not start: {ex}")
            return False

    def _bridge_stop(self):
        br = getattr(self, "_bridge", None)
        self._bridge = None
        if br is not None:
            br.stop()

    def _bridge_connected(self):
        br = getattr(self, "_bridge", None)
        return bool(br and br.connected())

    # ---------- phone companion (LAN live-search server) ----------
    def _phone_token(self):
        """Shared pairing secret for the phone link (own key, never the
        extension's). Created once, kept in cfg."""
        tok = self.cfg.get("phone_token")
        if not tok:
            tok = os.urandom(16).hex()
            self.cfg["phone_token"] = tok
            save_cfg(self.cfg)
        return tok

    def _phone_profile(self):
        return {"url": str(self.cfg.get("profile_url") or ""),
                "uid": str(self.cfg.get("profile_uid") or "")}

    def _phone_page_bytes(self):
        """The companion HTML to serve. Looks for lockhunter_phone.html then
        index.html next to the app / in the bundle. Empty if not found (the
        server then serves a helpful 503 rather than a blank page)."""
        for name in ("lockhunter_phone.html", "index.html"):
            try:
                p = resource_path(name)
                if p and os.path.exists(p):
                    with open(p, "rb") as f:
                        return f.read()
            except Exception:
                pass
        return b""

    def _phone_start(self):
        """Bring up the LAN phone server (idempotent). True on success."""
        if getattr(self, "_phone", None) is not None:
            return True
        try:
            srv = _PhoneServer(self._phone_token(),
                               page_bytes=self._phone_page_bytes(),
                               version=VERSION, profile=self._phone_profile(),
                               run_search=_run_phone_search,
                               get_priority=_phone_priority_list,
                               get_wishlist=_phone_wishlist_list,
                               get_hidden=_phone_hidden_urls,
                               get_medians=_phone_medians,
                               get_rarity=_phone_rarity,
                               get_baseline=_wl_load_seen,
                               record_results=_phone_record_results,
                               hide_url=_phone_hide_url,
                               get_collection=_phone_collection,
                               fetch_profile=_phone_fetch_profile)
            srv.start()
            self._phone = srv
            ip = _lan_ip()
            self._phone_ip = ip
            log(f"Phone server listening on {ip or '0.0.0.0'}:{srv.port}")
            # best-effort .local advertisement — numeric IP is the primary path
            self._phone_mdns = None
            try:
                if ip:
                    md = _MDNSResponder("lockhunter", ip)
                    if md.start():
                        self._phone_mdns = md
            except Exception:
                self._phone_mdns = None
            return True
        except Exception as ex:
            self._phone = None
            log(f"Phone server could not start: {ex}")
            return False

    def _phone_stop(self):
        srv = getattr(self, "_phone", None)
        self._phone = None
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                pass
        md = getattr(self, "_phone_mdns", None)
        self._phone_mdns = None
        if md is not None:
            try:
                md.stop()
            except Exception:
                pass

    def _phone_connected(self):
        srv = getattr(self, "_phone", None)
        return bool(srv and srv.connected())

    def _phone_refresh_profile(self):
        """Keep the running server's advertised profile in sync after a
        profile re-sync. No-op when the server isn't running."""
        srv = getattr(self, "_phone", None)
        if srv is not None:
            try:
                srv.set_profile(self._phone_profile())
            except Exception:
                pass

    def _toggle_phone(self):
        on = bool(self.phone_var.get())
        self.cfg["phone_enabled"] = on
        save_cfg(self.cfg)
        if on:
            if not self._phone_start():
                messagebox.showwarning(
                    "Phone link",
                    "Couldn't open the phone connection — every LAN port it "
                    "uses is busy.\n\nClose any other copy of Lock Hunter and "
                    "try again.")
                self.phone_var.set(False)
                self.cfg["phone_enabled"] = False
                save_cfg(self.cfg)
                self._update_phone_status()
                return
            self._phone_setup_dialog(first=True)
        else:
            self._phone_stop()
        self._update_phone_status()

    def _update_phone_status(self):
        lbl = getattr(self, "phone_status_lbl", None)
        if lbl is None:
            return
        try:
            if not self.phone_var.get():
                lbl.config(text="(off)", fg=self.C_MUTE)
            elif self._phone_connected():
                lbl.config(text="\u25cf phone connected", fg=self.C_DEAL)
            else:
                lbl.config(text="\u25cb waiting for phone\u2026", fg=self.C_MUTE)
        except Exception:
            pass

    def _phone_status_poll(self):
        try:
            self._update_phone_status()
        finally:
            self.after(2000, self._phone_status_poll)

    def _phone_selftest(self, set_result):
        """Fetch our own /api/hello over the LAN IP — the exact request the
        phone makes — so a firewall/profile block shows up here as a clear
        failure instead of a silent one on the phone. The blocking fetch runs
        on a worker thread that writes ONLY a plain dict; a main-thread
        self.after poll (armed below on the UI thread, since this is called
        from a button command) reads it and updates the label. No Tk is touched
        off the UI thread, matching the rest of the app."""
        holder = {"done": False, "ok": False, "msg": ""}

        def work():
            srv = getattr(self, "_phone", None)
            if not srv:
                holder.update(done=True, ok=False, msg="server not running")
                return
            ip = getattr(self, "_phone_ip", "") or _lan_ip()
            ok, msg = False, ""
            try:
                import urllib.request
                url = (f"http://{ip or '127.0.0.1'}:{srv.port}"
                       f"/api/hello?token={self._phone_token()}")
                with urllib.request.urlopen(url, timeout=4) as r:
                    ok = (getattr(r, 'status', 200) == 200)
                    msg = (f"reachable at {ip or '127.0.0.1'}:{srv.port}"
                           if ok else f"HTTP {getattr(r, 'status', '?')}")
            except Exception as ex:
                ok, msg = False, str(ex)
            holder.update(done=True, ok=ok, msg=msg)

        threading.Thread(target=work, daemon=True).start()

        def poll():
            if holder["done"]:
                set_result(holder["ok"], holder["msg"])
            else:
                self.after(200, poll)
        self.after(200, poll)

    def _phone_setup_dialog(self, first=False):
        """Setup / pairing window: the address to open on the phone, the
        pairing code, and a one-click reachability self-test."""
        srv = getattr(self, "_phone", None)
        port = srv.port if srv else _PhoneServer.PORTS[0]
        ip = getattr(self, "_phone_ip", "") or _lan_ip() or "<your-PC-IP>"
        token = self._phone_token()
        url_ip = f"http://{ip}:{port}/#t={token}"
        # v8.0.3: the lockhunter.local form is NOT offered here any more.
        # Two addresses for one thing, one of which silently does not work on
        # Android, is a choice the user should never have been asked to make
        # (Ferf: "its confusing to have two in the phone link"). The numeric
        # address works on every phone. The mDNS responder still runs, so
        # anyone who already put lockhunter.local on their home screen keeps
        # working — it is simply not advertised as an option.
        win = tk.Toplevel(self)
        win.title("Phone link \u2014 live search from your phone")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(frm, text="Search from your phone, over your home Wi-Fi",
                 bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        steps = (
            "Your phone and this PC must be on the SAME Wi-Fi, and Lock Hunter "
            "must be open here.\n\n"
            "1.  On your phone, open its browser and go to the address "
            "below.\n"
            "2.  Add it to your home screen, so it opens like an app:\n"
            "      iPhone (Safari):  Share \u2192 Add to Home Screen\n"
            "      Android (Chrome): \u22ee menu \u2192 Add to Home screen\n"
            "3.  If it asks for a pairing code, enter the code below.\n\n"
            "A Search tab appears in the phone app; it runs an eBay + "
            "marketplaces search here and shows the results. The first time, "
            "Windows may ask to allow Lock Hunter on Private networks \u2014 "
            "click Allow.")
        tk.Label(frm, text=steps, bg=self.C_BG, fg=self.C_TEXT,
                 font=("Segoe UI", 10), justify="left", wraplength=560).pack(
            anchor="w", pady=(8, 12))

        def _labeled_copy(parent, caption, value):
            row = tk.Frame(parent, bg=self.C_BG)
            row.pack(fill="x", pady=(2, 4))
            tk.Label(row, text=caption, bg=self.C_BG, fg=self.C_MUTE,
                     width=14, anchor="w", font=("Segoe UI", 9)).pack(side="left")
            ent = tk.Entry(row, width=44, font=("Consolas", 10),
                           readonlybackground=self.C_FIELD, fg=self.C_TEXT,
                           relief="flat")
            ent.insert(0, value)
            ent.config(state="readonly")
            ent.pack(side="left", padx=(6, 6))

            def _copy(v=value):
                try:
                    self.clipboard_clear()
                    self.clipboard_append(v)
                    self.status.set("Copied to the clipboard.")
                except Exception:
                    pass
            FlatButton(row, "Copy", command=_copy, kind="outline").pack(side="left")

        _labeled_copy(frm, "Address:", url_ip)
        _labeled_copy(frm, "Pairing code:", token)

        test_row = tk.Frame(frm, bg=self.C_BG)
        test_row.pack(fill="x", pady=(10, 0))
        result_lbl = tk.Label(test_row, text="", bg=self.C_BG, fg=self.C_MUTE,
                              font=("Segoe UI", 9))

        def _set_result(ok, msg):
            try:
                result_lbl.config(
                    text=("\u2713 " if ok else "\u2717 ") + str(msg),
                    fg=(self.C_DEAL if ok else self.C_BAD))
            except Exception:
                pass

        def _do_test():
            result_lbl.config(text="testing\u2026", fg=self.C_MUTE)
            self._phone_selftest(_set_result)
        FlatButton(test_row, "Test connection", command=_do_test,
                   kind="outline").pack(side="left")
        result_lbl.pack(side="left", padx=(10, 0))

        tk.Label(frm,
                 text=(f"Only your Wi-Fi can reach this (port {port}), and the "
                       "pairing code keeps other devices out. Turn the checkbox "
                       "off any time to stop the server."),
                 bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 9),
                 justify="left", wraplength=560).pack(anchor="w", pady=(12, 0))
        FlatButton(frm, "Close", command=win.destroy, kind="primary").pack(
            anchor="e", pady=(14, 0))
        try:
            win.grab_set()
        except Exception:
            pass

    # ---------- photo scrub (generic no-name sweep -> photo gallery) ----------
    def _scrub_saved_sites(self):
        """The remembered site selection (cfg scrub_sites), filtered to the
        current roster; missing or fully-stale cfg means ALL sites.

        v8.0.4: a site the saved selection has never SEEN counts as chosen.
        The config stores only the ticked sites, so on its own it cannot tell
        "you unticked this" from "this did not exist when you chose" — and
        under the old reading, adding Facebook's twelve markets would have
        left every existing install silently not scrubbing them. You would
        have upgraded, run the scrub, and found nothing new, with nothing
        anywhere saying why. So the roster AS IT WAS is saved alongside the
        selection, and anything newer than that is opted in. Once the chooser
        is used again the new roster is recorded and unticking sticks."""
        names = [s["site"] for s in _SCRUB_SITES]
        saved = [n for n in (self.cfg.get("scrub_sites") or names)
                 if n in names]
        if not saved:
            return names
        # Without a snapshot, "what the user has seen" is every site that is
        # not FLAGGED as newly added. Defaulting it to the saved list instead
        # looks right and is not: a config saying "Tradera and Blocket only"
        # would then treat the other ten as unseen and tick them all back on,
        # which is the opposite of what that config means.
        known = set(self.cfg.get("scrub_sites_known")
                    or [s["site"] for s in _SCRUB_SITES if not s.get("added")])
        return saved + [n for n in names if n not in known and n not in saved]

    def _scrub_site_dialog(self, action="Start scrub"):
        """Modal site picker (v6.8.0, per Ferf: sweeps were too long and too
        full). Every site the scrubber knows, each with a checkbox, plus
        Select all. Returns the chosen site-name list, or None on cancel.
        The saved selection pre-checks the boxes; the OK button greys out
        while nothing is ticked."""
        names = [s["site"] for s in _SCRUB_SITES]
        saved = set(self._scrub_saved_sites())
        win = tk.Toplevel(self)
        win.title("Photo scrub \u2014 choose sites")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=14)
        tk.Label(frm, text="Which sites should this sweep check?",
                 bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(frm, text="Fewer sites = a faster sweep and a smaller "
                 "gallery. A paged site adds roughly 8\u201310 minutes; the "
                 "Facebook cities are one page each and add a few seconds. "
                 "Your choice is remembered \u2014 the nightly run uses it "
                 "too.",
                 bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 9),
                 wraplength=440, justify="left").pack(anchor="w",
                                                      pady=(2, 8))
        out = {"sel": None}
        vars_ = {}
        all_var = tk.BooleanVar(master=win)

        def _mk_check(parent, text, var, cmd, fg, bold=False):
            return tk.Checkbutton(
                parent, text=text, variable=var, command=cmd,
                bg=self.C_BG, fg=fg, activebackground=self.C_BG,
                activeforeground=fg, selectcolor=self.C_PANEL,
                highlightthickness=0, anchor="w",
                font=("Segoe UI Semibold" if bold else "Segoe UI", 10))

        def _sync(*_a):
            all_var.set(all(v.get() for v in vars_.values()))
            ok.set_enabled(any(v.get() for v in vars_.values()))

        def _toggle_all():
            val = all_var.get()
            for v in vars_.values():
                v.set(val)
            _sync()

        grid = tk.Frame(frm, bg=self.C_BG)
        grid.pack(anchor="w", fill="x")
        _mk_check(grid, "Select all", all_var, _toggle_all,
                  self.C_ACCENT, bold=True).grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        # Three columns, whatever the roster length. This was a flat 4-per-
        # column, which was three columns at twelve sites and became SIX at
        # twenty-four — a dialog wider than the screen, on a window that is
        # deliberately not resizable.
        per_col = max(4, -(-len(names) // 3))
        for i, n in enumerate(names):
            v = tk.BooleanVar(master=win, value=(n in saved))
            vars_[n] = v
            _mk_check(grid, n, v, _sync, self.C_TEXT).grid(
                row=1 + i % per_col, column=i // per_col,
                sticky="w", padx=(0, 22))

        def _go():
            sel = [n for n in names if vars_[n].get()]
            if sel:
                out["sel"] = sel
                win.destroy()

        btns = tk.Frame(frm, bg=self.C_BG)
        btns.pack(anchor="e", pady=(12, 0), fill="x")
        FlatButton(btns, "Cancel", command=win.destroy,
                   kind="ghost").pack(side="right", padx=(8, 0))
        ok = FlatButton(btns, action, command=_go, kind="primary")
        ok.pack(side="right")
        _sync()
        try:
            win.grab_set()
        except Exception:
            pass
        win.wait_window()
        return out["sel"]

    def _scrub_now(self, from_timer=False):
        """Start a photo scrub in a worker thread. Guarded to one at a time;
        all UI feedback flows through the status queue + the 3s poll.
        Manual runs pick their sites in the chooser first (v6.8.0); the
        nightly timer NEVER shows a dialog \u2014 nobody is at the PC at
        02:30 \u2014 it uses the remembered selection."""
        if getattr(self, "_scrub_running", False):
            if not from_timer:
                messagebox.showinfo(
                    "Photo scrub", "A photo scrub is already running \u2014 "
                    "watch the status bar for progress.")
            return
        if from_timer:
            chosen = self._scrub_saved_sites()
        else:
            chosen = self._scrub_site_dialog("Start scrub")
            if not chosen:
                return                       # cancelled - no sweep
            self.cfg["scrub_sites"] = chosen
            # ...and the roster it was chosen FROM, so a later release can
            # tell a new site from an unticked one (see _scrub_saved_sites).
            self.cfg["scrub_sites_known"] = [s["site"] for s in _SCRUB_SITES]
            save_cfg(self.cfg)
            # v7.0.2 (B11): the chooser is modal, but the Tk loop keeps
            # running underneath it - the 3 s timer could have fired the
            # nightly while it was open. Re-check before starting a second
            # worker on top of it.
            if getattr(self, "_scrub_running", False):
                messagebox.showinfo(
                    "Photo scrub", "The nightly photo scrub started while "
                    "the site chooser was open \u2014 watch the status bar "
                    "for its progress.")
                return
        # Set the flag last-resortable: if ANYTHING here raises before the
        # worker exists (a hand-edited config value, thread limits), the flag
        # must not stay stuck on - that would wedge the feature until
        # restart.
        self._scrub_running = True
        try:
            # v7.0.2 (B11): the "ran today" stamp is written when a run
            # STARTS. Stamping it at the finish (v6.x-v7.0.1) meant a
            # nightly set late in the evening whose 2-hour run crossed
            # midnight stamped the NEXT day and was skipped that night -
            # every other night only - and a manual evening run that ended
            # after midnight silently ate that night's nightly.
            self.cfg["scrub_last_date"] = datetime.date.today().isoformat()
            save_cfg(self.cfg)
            try:
                pages = int(self.cfg.get("scrub_pages") or 20) or 20
            except (TypeError, ValueError):
                pages = 20
            self._scrub_sites_run = [s for s in _SCRUB_SITES
                                     if s["site"] in chosen]
            # v8.0.4c: when Facebook is spread across the day, its markets do
            # NOT ride along with the nightly pass — that would run every one
            # of them twice and undo the whole point of spreading them.
            if from_timer and self.cfg.get("fb_spread", True):
                self._scrub_sites_run = [
                    s for s in self._scrub_sites_run
                    if s.get("group") != "facebook"]
            n = len(self._scrub_sites_run)
            self.q.put(("status", log(
                f"Photo scrub started \u2014 {n} site(s), {pages} pages "
                f"per search, gently paced (roughly {max(8, n * 8)}\u2013"
                f"{max(10, n * 10)} minutes; progress shows here).")))
            threading.Thread(target=self._scrub_worker_run,
                             daemon=True).start()
        except Exception as ex:
            self._scrub_running = False
            self.q.put(("status", log(f"Photo scrub couldn't start: {ex}")))

    def _scrub_worker_run(self):
        """Background scrub run. NO Tk here \u2014 status via self.q only."""
        try:
            try:
                pages = int(self.cfg.get("scrub_pages") or 20) or 20
            except (TypeError, ValueError):
                pages = 20
            try:
                summary = run_photo_scrub(
                    status_cb=lambda s: self.q.put(("status", s)),
                    pages_per_query=pages,
                    purge_first=_scrub_should_purge(self.cfg),
                    sites=getattr(self, "_scrub_sites_run", None),
                    fb_caps=self.cfg.get("fb_caps"))
                # Persist whatever the capability probe measured, so the next
                # run does not spend six requests re-learning it. Written even
                # on a partial run — a measurement is a measurement.
                try:
                    _caps = summary.get("fb_caps")
                    if _caps and _caps != self.cfg.get("fb_caps"):
                        self.cfg["fb_caps"] = _caps
                        save_cfg(self.cfg)
                except Exception:
                    pass
            finally:
                # v7.0.2 (B11): the gallery is rewritten even when the engine
                # raised - whatever WAS collected tonight is browsable
                try:
                    write_scrub_gallery()
                except Exception as ex:
                    self.q.put(("status", log(f"gallery write failed: {ex}")))
            errs = [f"{s} ({d['error']})" for s, d in
                    (summary.get("sites") or {}).items()
                    if isinstance(d, dict) and d.get("error")]
            if errs:
                self.q.put(("status", log(
                    "Scrub site error(s): " + " \u00b7 ".join(errs))))
            blocked = ("  \u00b7 blocked: "
                       + ", ".join(sorted(set(summary.get("blocked", []))))
                       if summary.get("blocked") else "")
            by = summary.get("sites") or {}
            parts = [f"{s} {d.get('new', 0)}"
                     + (f" ({d.get('priced', 0)} priced)"
                        if d.get("new") else "")
                     for s, d in by.items() if isinstance(d, dict)]
            if parts:
                self.q.put(("status", log(
                    "Scrub by site: " + " \u00b7 ".join(parts))))
            junk = summary.get("junk", 0)
            junk_txt = (f" \u00b7 {junk} non-lock(s) filtered out" if junk else "")
            self.q.put(("status", log(
                f"Photo scrub done: {summary.get('new', 0)} new listing(s) "
                f"across {summary.get('pages', 0)} page(s){junk_txt}"
                f"{blocked} \u2014 click \u201cOpen gallery\u201d to browse the photos.")))
        except Exception as ex:
            self.q.put(("status", log(f"Photo scrub failed: {ex}")))
        finally:
            try:
                # finish-stamp for the viewed-gallery purge rule: a gallery
                # open AFTER this moment makes the next run start fresh
                # (scrub_last_date is stamped at START now - see _scrub_now)
                self.cfg["scrub_finished_at"] = \
                    datetime.datetime.now().isoformat(timespec="seconds")
                save_cfg(self.cfg)
            except Exception:
                pass
            self._scrub_running = False

    def _scrub_timer_poll(self):
        """One self-perpetuating 3s poll (armed once at startup): refreshes
        the little status label and fires the nightly run when due. All Tk
        happens here on the UI thread."""
        try:
            lbl = getattr(self, "scrub_status_lbl", None)
            if lbl is not None:
                if getattr(self, "_scrub_running", False):
                    lbl.config(text="\u25cf scrubbing\u2026",
                               fg=self.C_ACCENT)
                elif (self.cfg.get("scrub_last_date")
                        == datetime.date.today().isoformat()):
                    lbl.config(text="ran today", fg=self.C_MUTE)
                else:
                    lbl.config(text="", fg=self.C_MUTE)
            _now = datetime.datetime.now()
            if scrub_due(_now, self.cfg) \
                    and not getattr(self, "_scrub_running", False):
                self._scrub_now(from_timer=True)
            elif not getattr(self, "_scrub_running", False):
                # v8.0.4c: Facebook's markets run in slices at their own
                # randomised times during the day, not in the 02:30 block —
                # see fb_slice_due. One slice at a time, and never on top of
                # a scrub that is already running.
                if (self.cfg.get("scrub_nightly")
                        and self.cfg.get("fb_spread", True)):
                    # Draw today's times if they are not drawn yet, and SAVE
                    # them. This poll runs every three seconds; a plan that
                    # was redrawn in memory and never written would reset
                    # fb_slice_done on the next restart and let a slice that
                    # already ran run again.
                    _times, _changed = fb_slice_plan(_now, self.cfg)
                    if _changed:
                        save_cfg(self.cfg)
                        self.q.put(("status", log(
                            "Facebook sweeps today: " + ", ".join(_times))))
                    _slice = fb_slice_due(_now, self.cfg)
                    if _slice is not None:
                        self._fb_slice_now(_slice)
        except Exception:
            pass
        finally:
            self.after(3000, self._scrub_timer_poll)

    def _fb_slice_now(self, index):
        """Run ONE Facebook slice — a few markets, at a time of day chosen at
        random this morning. Marked done before the worker starts, so a crash
        or a restart cannot make the same slice run twice."""
        chosen = set(self._scrub_saved_sites())
        # The last slice of the day also sweeps up any slice that never ran —
        # a PC that was asleep at 09:23 must not mean Facebook is skipped.
        sites = [c for c in fb_slice_sites(
                     _SCRUB_SITES, index,
                     done=list(self.cfg.get("fb_slice_done") or []))
                 if c["site"] in chosen]
        done = list(self.cfg.get("fb_slice_done") or [])
        if index not in done:
            done.append(index)
        self.cfg["fb_slice_done"] = done
        # The plan itself may have just been drawn for today; persist both.
        save_cfg(self.cfg)
        if not sites:
            return                      # every market in this slice unticked
        self._scrub_running = True
        try:
            self._scrub_sites_run = sites
            self.q.put(("status", log(
                "Facebook sweep %d of %d \u2014 %s."
                % (index + 1, int(self.cfg.get("fb_slices") or 4),
                   ", ".join(c["site"].replace("Facebook ", "")
                             for c in sites)))))
            threading.Thread(target=self._scrub_worker_run,
                             daemon=True).start()
        except Exception as ex:
            self._scrub_running = False
            self.q.put(("status", log(
                "Facebook sweep couldn't start: %s" % ex)))

    def _toggle_scrub_nightly(self):
        on = bool(self.scrub_var.get())
        t = (self.scrub_time_var.get() or "").strip()
        if on and not _valid_scrub_time(t):
            messagebox.showwarning(
                "Photo scrub", "Enter the nightly time as HH:MM "
                "(24-hour), e.g. 02:30 \u2014 then tick the box again.")
            self.scrub_var.set(False)
            return
        if on:
            # v6.8.0: enabling the nightly picks its sites right here \u2014 the
            # 02:30 run itself never shows a dialog (nobody is at the PC).
            chosen = self._scrub_site_dialog("Save for nightly")
            if not chosen:
                self.scrub_var.set(False)    # cancelled \u2014 stays off
                return
            self.cfg["scrub_sites"] = chosen
            # ...and the roster it was chosen FROM, so a later release can
            # tell a new site from an unticked one (see _scrub_saved_sites).
            self.cfg["scrub_sites_known"] = [s["site"] for s in _SCRUB_SITES]
        self.cfg["scrub_nightly"] = on
        if on:
            self.cfg["scrub_time"] = t
        save_cfg(self.cfg)

    def _scrub_time_edited(self, _e=None):
        """Entry <FocusOut>: keep only a valid HH:MM; else revert quietly."""
        t = (self.scrub_time_var.get() or "").strip()
        if _valid_scrub_time(t):
            self.cfg["scrub_time"] = t
            save_cfg(self.cfg)
        else:
            self.scrub_time_var.set(
                str(self.cfg.get("scrub_time", "02:30")))

    def _open_scrub_gallery(self):
        try:
            path = write_scrub_gallery()
            # v8.0.3: the OS file association, not open_url. open_url refuses
            # anything that is not http(s) — right for a listing URL, wrong
            # for the gallery this app just wrote — and it returns False
            # rather than raising, so from v8.0.2 the click did nothing at
            # all: no browser, no dialog, only a line in the log.
            opened = open_local_file(path)
            if not opened:
                # Never silent again. The log line names the reason.
                messagebox.showwarning(
                    "Photo scrub",
                    "Couldn't open the gallery. It is written and waiting "
                    "at:\n\n" + str(path) + "\n\nOpen it in your browser "
                    "from there. (Details are in lockhunter.log.)")
                return
            # Mark the gallery as VIEWED: per Ferf's storage rule, the next
            # scrub (manual or nightly) wipes the old rows + thumbnails when
            # the gallery has been opened since the last run finished —
            # viewed results are disposable, unviewed ones are kept.
            # ONLY on a real open (v8.0.3): every refused click used to set
            # this too, quietly marking a night's finds disposable so the
            # next run deleted photos nobody had ever seen.
            self.cfg["scrub_opened_at"] = \
                datetime.datetime.now().isoformat(timespec="seconds")
            save_cfg(self.cfg)
        except Exception as ex:
            messagebox.showwarning(
                "Photo scrub", f"Couldn't open the gallery: {ex}")

    def _settings_dialog(self):
        """One place for the optional integrations — the AI-search API key,
        the LPU profile link, the walled-sites Chrome extension, and the
        phone link — moved off the search card to keep it clean (Ferf,
        v6.4.0; four sections since v6.2.7).

        v7.0.2 (B22): opens ONCE (a second "Settings…" click raises the open
        dialog instead of building a twin whose labels then fight over
        self.walled_status_lbl / phone_status_lbl); the AI-key line is
        refreshed after "Enter/Change API key"; and Tk grabs do not stack —
        every nested dialog (key prompt, Connect, the two Set up… windows)
        took the grab and RELEASED it on close, leaving Settings ungrabbed,
        so the main X could hide the app under an open Settings window —
        the grab is now handed back to Settings when a nested dialog ends."""
        prev = getattr(self, "_settings_win", None)
        try:
            if prev is not None and prev.winfo_exists():
                prev.deiconify()
                prev.lift()
                prev.focus_force()
                try:
                    prev.grab_set()
                except Exception:
                    pass
                return
        except Exception:
            pass
        win = tk.Toplevel(self)
        self._settings_win = win
        win.title("Settings")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(frm, text="Settings", bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w")

        def _regrab():
            try:
                if win.winfo_exists():
                    win.grab_set()
            except Exception:
                pass

        def _nested(fn):
            """Run a dialog-opening action; when it (or the window it
            opened) is gone, give the grab back to Settings."""
            def run(*_a):
                before = set(self.winfo_children())
                try:
                    fn()
                finally:
                    _refresh_ai_lbl()
                    new_tops = [w for w in self.winfo_children()
                                if w not in before
                                and isinstance(w, tk.Toplevel)]
                    live = []
                    for w in new_tops:
                        try:
                            if w.winfo_exists():
                                live.append(w)
                        except Exception:
                            pass
                    if not live:
                        _regrab()          # modal one — already closed
                    for w in live:         # non-modal (Set up… windows)
                        w.bind("<Destroy>",
                               lambda e, _w=w: (e.widget is _w) and _regrab(),
                               add="+")
            return run

        def _section(title, blurb):
            tk.Label(frm, text=title, bg=self.C_BG, fg=self.C_ACCENT,
                     font=("Segoe UI Semibold", 11)).pack(
                anchor="w", pady=(14, 0))
            tk.Label(frm, text=blurb, bg=self.C_BG, fg=self.C_MUTE,
                     font=("Segoe UI", 9), justify="left",
                     wraplength=470).pack(anchor="w", pady=(1, 4))
            row = tk.Frame(frm, bg=self.C_BG)
            row.pack(fill="x")
            return row

        r1 = _section("AI web search",
                      "Optional: when 'Also use AI web search' is ticked, "
                      "Claude web-searches each single-lock search for extra "
                      "listings (hunts never use it). Uses your own "
                      "Anthropic API key.")
        _ai_lbl_var = tk.StringVar()

        def _refresh_ai_lbl():
            _has = bool((self.cfg.get("api_key") or "").strip())
            try:
                _ai_lbl_var.set("API key saved" if _has
                                else "no API key saved")
            except Exception:
                pass
        _refresh_ai_lbl()
        tk.Label(r1, textvariable=_ai_lbl_var,
                 bg=self.C_BG, fg=self.C_MUTE,
                 font=("Segoe UI", 10)).pack(side="left")
        FlatButton(r1, "Enter/Change API key",
                   command=_nested(lambda: self._prompt_api_key(force=True)),
                   kind="outline").pack(side="right")

        # v7.0.1: just the profile link — the service is read with Lock
        # Hunter's own token, so there is no key to manage any more.
        r1b = _section("LPU profile",
                       "Your name or your lpubelts.com profile link — Lock "
                       "Hunter reads your Owned/Wishlist from LPU's profile "
                       "service with it. Change it here if you connected the "
                       "wrong one.")
        self._lpu_link_lbl = tk.Label(
            r1b, text=self._lpu_link_status(),
            bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 10))
        self._lpu_link_lbl.pack(side="left")
        FlatButton(r1b, "Connect/Change\u2026",
                   command=_nested(self._prompt_profile_link),
                   kind="outline").pack(side="right")

        # v8.0.3: the site names are READ from _WALLED_SEARCHES, not typed
        # here. This sentence still named DoneDeal and Skelbiu months after
        # both were removed, and named no site that had been added. A list
        # that is retyped in six places is a list that is wrong in five.
        r2 = _section("Walled sites \u2014 Chrome extension",
                      "Searches %s in your real Chrome via the companion "
                      "extension." % _walled_sites_phrase())
        ttk.Checkbutton(r2, text="Search walled sites via my extension",
                        variable=self.walled_var,
                        command=_nested(self._toggle_walled_ext)
                        ).pack(side="left")
        self.walled_status_lbl = tk.Label(r2, text="(off)", bg=self.C_BG,
                                          fg=self.C_MUTE,
                                          font=("Segoe UI", 9))
        self.walled_status_lbl.pack(side="left", padx=(10, 10))
        _ws = tk.Label(r2, text="Set up\u2026", bg=self.C_BG,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2")
        _ws.pack(side="right")
        _ws.bind("<Button-1>", _nested(self._walled_setup_dialog))

        r3 = _section("Phone link",
                      "Lets the Lock Hunter phone page on your home Wi-Fi "
                      "run live eBay + marketplace searches on this PC.")
        ttk.Checkbutton(r3, text="Phone link on this Wi-Fi",
                        variable=self.phone_var,
                        command=_nested(self._toggle_phone)).pack(side="left")
        self.phone_status_lbl = tk.Label(r3, text="(off)", bg=self.C_BG,
                                         fg=self.C_MUTE,
                                         font=("Segoe UI", 9))
        self.phone_status_lbl.pack(side="left", padx=(10, 10))
        _ps = tk.Label(r3, text="Set up\u2026", bg=self.C_BG,
                       fg=self.C_ACCENT, font=("Segoe UI", 9, "underline"),
                       cursor="hand2")
        _ps.pack(side="right")
        _ps.bind("<Button-1>", _nested(self._phone_setup_dialog))

        def _close():
            # detach the status labels so the 2s polls go back to no-ops
            self.walled_status_lbl = None
            self.phone_status_lbl = None
            self._settings_win = None
            try:
                win.destroy()
            except Exception:
                pass
        win.protocol("WM_DELETE_WINDOW", _close)
        FlatButton(frm, "Close", command=_close, kind="primary").pack(
            anchor="e", pady=(16, 0))
        self._update_walled_status()
        self._update_phone_status()
        try:
            win.grab_set()
        except Exception:
            pass

    # ---------- minimize-to-tray: X hides; tray icon; right-click Exit -------
    def _tray_image(self):
        """PIL image for the tray icon: the real LPU asset when present, else
        a drawn amber padlock. None when PIL is unavailable."""
        try:
            from PIL import Image as _Img
        except Exception:
            return None
        for parts in (("assets", "lpu_icon.png"),
                      ("assets", "lpu_icon_256.png")):
            try:
                p = resource_path(*parts)
                if p and os.path.exists(p):
                    return _Img.open(p)
            except Exception:
                pass
        try:
            from PIL import ImageDraw
            im = _Img.new("RGB", (64, 64), (22, 26, 30))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle([14, 28, 50, 56], radius=6,
                                fill=(224, 162, 49))
            d.arc([20, 8, 44, 40], 180, 360, fill=(224, 162, 49), width=6)
            return im
        except Exception:
            return None

    def _tray_start(self, wait=True):
        """Create + show the tray icon (once per session). Returns True only
        when the icon is CONFIRMED visible — the window is never hidden on a
        maybe. Menu callbacks run on pystray's thread and only set a request
        flag; the 500ms Tk-side poll acts on it, so no Tk is ever touched off
        the UI thread.

        v6.2.8: called at LAUNCH too (wait=False), so the icon is in the tray
        from the moment the app opens, not only after the first X. On that
        path the visibility confirmation runs on the Tk timer instead of
        sleeping on the UI thread (see _tray_confirm_launch)."""
        icon = getattr(self, "_tray_icon", None)
        if icon is not None:
            if getattr(icon, "visible", False):
                if not wait:
                    return True
                # v6.2.11 (review B10a): on the X path never trust pystray's
                # flag alone — it only records that NIM_ADD was called. Ask
                # the shell (cheap) every time; a dead icon (pystray's loop
                # gone) is caught here too, and the X then closes instead of
                # hiding the window under nothing.
                if self._tray_probe(icon):
                    self._tray_confirmed = True
                    return True
                self._tray_fail("shell rejected the tray icon")
                return False
            if not wait:
                return False
            # created at launch, not yet confirmed: give it the same grace
            for _ in range(25):
                if getattr(icon, "visible", False):
                    if self._tray_probe(icon):
                        self._tray_confirmed = True
                        return True
                    self._tray_fail("shell rejected the tray icon")
                    return False
                time.sleep(0.1)
            self._tray_fail("tray icon never became visible")
            return False
        try:
            import pystray

            self._tray_reap_dead()   # v6.2.11: never build a 2nd icon over a stray one
            img = self._tray_image()
            if img is None:
                raise RuntimeError("no icon image (PIL missing?)")

            def _req_open(_icon, _item):
                self._tray_req = "open"

            def _req_exit(_icon, _item):
                self._tray_req = "exit"

            menu = pystray.Menu(
                pystray.MenuItem("Open Lock Hunter", _req_open, default=True),
                pystray.MenuItem("Exit", _req_exit))
            icon = pystray.Icon("LockHunter", img,
                                f"Lock Hunter v{VERSION}", menu)
            icon.run_detached()      # default setup flips .visible on-ready
            self._tray_icon = icon
            self._tray_confirmed = False
            if not wait:
                self._tray_confirm_tries = 0
                self.after(100, self._tray_confirm_launch)
                return False         # provisional — confirmed by the timer
            for _ in range(25):      # confirm it actually appeared (<=2.5s)
                if getattr(icon, "visible", False):
                    break
                time.sleep(0.1)
            if not getattr(icon, "visible", False):
                raise RuntimeError("tray icon never became visible")
            if not self._tray_probe(icon):
                raise RuntimeError("shell rejected the tray icon")
            self._tray_confirmed = True
            return True
        except Exception as ex:
            self._tray_fail(ex)
            return False

    def _tray_fail(self, ex):
        """Tray couldn't be shown: drop the icon and fall back to the classic
        X-closes-the-app behaviour.

        v6.2.11 (review B10/B11): the dropped icon is NOT forgotten — an
        icon that missed the 2.5 s confirmation can still come alive later
        (pystray's stop() is a no-op before its loop is ready), so it goes on
        the _tray_dead list and is taken down for real at exit / before the
        next icon is built. And as a safety net, if the window is hidden at
        this moment (an X handled just before a late probe failure) it is
        shown again — the window is never left hidden with no icon."""
        log(f"Tray unavailable ({ex}) — the X closes the app as before.")
        icon = getattr(self, "_tray_icon", None)
        self._tray_icon = None
        self._tray_confirmed = False
        if icon is not None:
            try:
                icon.visible = False      # synchronous NIM_DELETE
            except Exception:
                pass
            try:
                icon.stop()
            except Exception:
                pass
            self._tray_dead = list(getattr(self, "_tray_dead", []) or [])
            self._tray_dead.append(icon)
        try:
            if self.state() == "withdrawn":
                self.deiconify()
                self.lift()
        except Exception:
            pass

    def _tray_reap_dead(self):
        """v6.2.11 (review B11): take down icons dropped by _tray_fail that
        have since come alive (their menu still worked and the next X would
        have added a SECOND icon). Ones that never got ready stay on the
        list — stop() does nothing to them yet — and are tried again at the
        next call and at exit."""
        keep = []
        for icon in list(getattr(self, "_tray_dead", []) or []):
            alive = bool(getattr(icon, "_running", False))
            try:
                icon.visible = False
            except Exception:
                pass
            if alive:
                try:
                    icon.stop()
                except Exception:
                    pass
            else:
                keep.append(icon)
        self._tray_dead = keep

    def _tray_shutdown(self):
        """v6.2.11 (review B11): at exit, delete the tray icon SYNCHRONOUSLY
        (icon.visible = False is a blocking NIM_DELETE) before stop() — which
        only posts a message to pystray's thread and used to race the hard
        os._exit, leaving a ghost icon that vanished on mouse-over. Every
        abandoned icon on _tray_dead gets the same treatment. Called from the
        real close (_on_close_window) and from the crash handler."""
        icons = []
        cur = getattr(self, "_tray_icon", None)
        if cur is not None:
            icons.append(cur)
        icons.extend(getattr(self, "_tray_dead", []) or [])
        self._tray_icon = None
        self._tray_dead = []
        self._tray_confirmed = False
        for icon in icons:
            try:
                icon.visible = False
            except Exception:
                pass
            try:
                icon.stop()
            except Exception:
                pass

    def _tray_confirm_launch(self):
        """Tk-timer confirmation for the launch-time tray icon (v6.2.8):
        polls pystray's visible flag for up to 2.5s, then runs the shell
        probe. On failure the icon is dropped so the X still closes the app
        (the window is never hidden on a maybe).

        v6.2.11 (review B10b): once ANY successful probe has confirmed the
        icon (an X handled by _tray_start's wait loop before this timer got
        to run), this timer has nothing left to check — it must not run a
        second probe whose transient failure would drop the icon under an
        already-hidden window."""
        icon = getattr(self, "_tray_icon", None)
        if icon is None:
            return
        if getattr(self, "_tray_confirmed", False):
            return
        if getattr(icon, "visible", False):
            if self._tray_probe(icon):
                self._tray_confirmed = True
            else:
                self._tray_fail("shell rejected the tray icon")
            return
        self._tray_confirm_tries = getattr(self, "_tray_confirm_tries", 0) + 1
        if self._tray_confirm_tries >= 25:
            self._tray_fail("tray icon never became visible")
            return
        self.after(100, self._tray_confirm_launch)

    def _tray_start_at_launch(self):
        """Startup chore (v6.2.8, per Ferf): put the icon in the tray as soon
        as the app opens. Non-blocking; any failure just means the icon
        appears on the first X instead (or not at all — X then closes)."""
        try:
            self._tray_start(wait=False)
        except Exception as ex:
            self._tray_fail(ex)

    def _grab_holder(self):
        """v6.2.11 (review C12): whoever holds a Tk grab in this app right
        now — a widget (one of our modal dialogs), a string for a Tcl-created
        window that has no Python side (a ttk Combobox popdown; grab_current()
        raises KeyError for those), or None. Never raises."""
        try:
            name = str(self.tk.call("grab", "current", self._w) or "")
        except tk.TclError:
            return None
        if not name:
            return None
        try:
            return self.nametowidget(name)
        except (KeyError, tk.TclError):
            return name

    def _on_close_to_tray(self):
        """X button (v6.5.0, per Ferf): hide to the system tray instead of
        closing — the phone link and nightly scrub keep running with no
        taskbar button. Right-click the tray icon → Exit really closes.
        ANY tray failure falls back to the original close (window-state save
        + hard exit), so the app can never become invisible AND unreachable.

        v6.2.11 (review C12): while a modal dialog of ours holds the grab
        (the Connect-to-LPU dialog, Settings…, a text prompt), the X on the
        main window is refused with a beep instead of hiding the window under
        the dialog (or, with no tray, destroying the root from inside the
        dialog's wait). Close the dialog first."""
        if self._grab_holder() is not None:
            try:
                self.bell()
            except tk.TclError:
                pass
            return
        if self._tray_start():
            try:
                self._save_window_state()
            except Exception:
                pass
            try:
                self.withdraw()
            except Exception:
                self._on_close_window()
                return
            if not self.cfg.get("tray_hint_shown"):
                self.cfg["tray_hint_shown"] = True
                save_cfg(self.cfg)
                try:
                    self._tray_icon.notify(
                        "Lock Hunter is still running here. Double-click the "
                        "icon to reopen; right-click \u2192 Exit to close "
                        "for real.", "Lock Hunter")
                except Exception:
                    pass
        else:
            self._on_close_window()

    def _tray_poll(self):
        """The single 500ms Tk-thread consumer of tray-menu requests (and of
        second-launch knocks — see _single_instance_serve)."""
        try:
            req = getattr(self, "_tray_req", None)
            if getattr(self, "_tray_exit_pending", False):
                req = "exit"         # an Exit deferred by a modal (see below)
            elif not req and _SINGLE.pending:
                # v6.2.11 (review B2): a second launch knocked while this
                # window was still being built — the serve thread answered
                # it at once and parked the request here.
                _SINGLE.pending = False
                req = "open"
            if req:
                self._tray_req = None
                if req == "open":
                    # tray menu "Open", OR a second launch knocking (v6.2.8):
                    # un-hide if hidden, un-minimize if minimized, and come to
                    # the front either way
                    try:
                        self.deiconify()
                        if self.cfg.get("win_zoomed"):
                            try:
                                self.state("zoomed")
                            except Exception:
                                pass
                        self.lift()
                        self.focus_force()
                        # topmost pulse: the reliable "bring to front" on
                        # Windows when another window has focus
                        try:
                            self.attributes("-topmost", True)
                            self.after(150, lambda: self.attributes(
                                "-topmost", False))
                        except Exception:
                            pass
                    except Exception:
                        pass
                elif req == "exit":
                    # v6.2.11 (review C12): if one of our modal dialogs is
                    # up (it holds the grab and its caller sits in
                    # wait_window), destroying the root from in here would
                    # leave that caller running on a dead window. Close the
                    # dialog first, keep the exit pending, and finish it on
                    # the next poll once nothing is waiting.
                    g = self._grab_holder()
                    if g is not None and g is not self:
                        if isinstance(g, str):
                            # a Tcl-only window (a Combobox popdown): not
                            # ours to destroy — just drop its grab
                            try:
                                self.tk.call("grab", "release", g)
                            except tk.TclError:
                                pass
                        else:
                            try:
                                g.winfo_toplevel().destroy()
                            except Exception:
                                pass
                        self._tray_exit_pending = True
                    else:
                        # the icon comes down inside _on_close_window
                        # (_tray_shutdown: synchronous delete, no ghost)
                        self._on_close_window()
                        return       # window destroyed — never re-arm
        except Exception:
            pass
        self.after(500, self._tray_poll)

    def _tray_probe(self, icon):
        """Definitive existence check. pystray's `visible` flag only records
        that NIM_ADD was CALLED — the shell can reject the add (busy, or just
        after logon) with no exception, which would hide the window with NO
        tray icon. A checked NIM_MODIFY against the same hwnd/id returns
        FALSE when the icon truly is not there.

        Icon identity (verified against pystray 0.19.5 source + a live
        ctypes test): pystray passes hID= into NOTIFYICONDATAW, but the
        struct field is named uID — ctypes stores the unknown kwarg as an
        inert python attribute, so every pystray icon is REALLY registered
        with uID=0. The first probe targets that. Should a future pystray
        fix its typo (icons then registered with uID=id(icon) truncated to
        32 bits), the first probe would miss — so a second probe tries that
        identity before treating the icon as rejected: a library upgrade
        must never switch this feature off. If the probe itself cannot run
        (pystray internals moved), trust the flag rather than break the
        feature."""
        try:
            import ctypes
            from pystray._util import win32 as _pw

            def _modify(**ident):
                return bool(_pw.Shell_NotifyIcon(
                    _pw.NIM_MODIFY, _pw.NOTIFYICONDATAW(
                        cbSize=ctypes.sizeof(_pw.NOTIFYICONDATAW),
                        hWnd=icon._hwnd,
                        uFlags=_pw.NIF_TIP,
                        szTip=str(icon.title or "Lock Hunter"),
                        **ident)))
            if _modify():                    # pystray <= 0.19.x: uID is 0
                return True
            return _modify(uID=(id(icon) & 0xFFFFFFFF))
        except Exception as ex:
            log(f"tray probe skipped ({ex}) — trusting the visible flag")
            return True

    def _dispatch_walled(self, lock_names):
        """Fan the walled-site searches for these locks out to the browser
        extension — but ONLY if the box is ticked AND the extension is
        connected. Always bumps the search generation first, so listings from
        an earlier search that arrive late are discarded (never merged into a
        newer search). If the feature is off or nothing is connected this is a
        silent no-op: that is the fallback — the app works exactly as before."""
        self._search_gen = getattr(self, "_search_gen", 0) + 1
        # read a PLAIN bool, never the Tk var — this runs on a background thread
        # during hunts, and Tk variables aren't safe to touch off the main loop
        if not getattr(self, "_walled_enabled", False):
            return
        br = getattr(self, "_bridge", None)
        if not (br and br.connected()):
            return
        names, seen = [], set()
        for n in lock_names or []:
            n = (n or "").strip()
            if n and n.lower() not in seen:
                seen.add(n.lower())
                names.append(n)
        if not names:
            return
        targets = []
        for n in names:
            targets.extend(_walled_targets(n))
        br.enqueue({"id": f"j{self._search_gen}", "gen": self._search_gen,
                    "targets": targets})
        self.q.put(("status", log(
            f"Walled sites: handed {len(names)} lock(s) to your browser "
            f"extension ({len(_WALLED_SEARCHES)} sites each).")))

    def _bridge_results(self, payload):
        """Merge listings the extension read off a walled site's rendered page.
        Runs on the bridge's HTTP thread and uses its own db() connection
        (WAL-safe). Stale results (a newer search has started) are dropped."""
        try:
            gen = int(payload.get("gen", -1))
        except Exception:
            gen = -1
        if gen != getattr(self, "_search_gen", 0):
            return 0                              # superseded by a newer search
        site = str(payload.get("site") or "walled site")
        lock = str(payload.get("lock") or "")
        rows = payload.get("rows")
        if not lock or not isinstance(rows, list):
            return 0
        added = 0
        skipped = 0
        # v8.0.3: check the title against the lock NAME, exactly as every
        # direct probe does (_generic_probe: _match_tokens(title, tokens)).
        # This loop never did. Whatever the extension handed back was filed
        # against whichever lock was being searched, so Allegro's page-one
        # results for "abloy 260" arrived carrying a Cliq Go cylinder and a
        # LOB combination lock, and Gumtree AU's default page — the SAME 32
        # rows returned for eight different locks — went in wholesale.
        # "Locks only" did not save it: that runs the lock/not-lock
        # classifier, which is why the junk still carried a [lock] tag. The
        # name was simply never looked at.
        # Title-only on purpose: reader.js sends title/price/currency/url/
        # location and no description, so there is no second field to fall
        # back to the way _generic_probe does.
        tokens = _lock_tokens(lock)
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")
        try:
            conn = db()
            try:
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    url = str(r.get("url") or "").strip()
                    title = str(r.get("title") or "").strip()
                    if not url or not title:
                        continue
                    if tokens and not _match_tokens(title, tokens):
                        skipped += 1
                        continue
                    if _insert_listing_row(conn, lock, {
                            "site": site, "title": title,
                            "price": str(r.get("price") or ""),
                            "currency": str(r.get("currency") or ""),
                            "url": url, "location": r.get("location") or "",
                            "notes": f"found in your browser via the "
                                     f"companion extension ({site})"}):
                        added += 1
                    else:
                        # Already in the table from an EARLIER search (the
                        # insert is OR IGNORE, so the row kept its old
                        # found_at). Touch the stamp, or the end-of-search
                        # swap would delete this row as "older than this
                        # search" — v7.0.2 review finding 2.
                        conn.execute(
                            "UPDATE listings SET found_at=? WHERE url=?"
                            " AND COALESCE(found_at,'') < ?",
                            (now_iso, _canon_listing_url(url), now_iso))
                conn.commit()
            finally:
                conn.close()
        except sqlite3.Error:
            return 0
        if added:
            self.q.put(("refresh_table", None))
        # Say what was dropped. A silent filter is how the old behaviour
        # went unnoticed for so long — in the other direction.
        # v8.0.3: on a shut-out, print what the extension saw. "0 listing(s)"
        # alone cannot tell a stale selector from a soft block (DoneDeal and
        # Skelbiu returned 0 on all six queries of a 56-lock hunt and there was
        # nothing to go on).
        why = str(payload.get("why") or "").strip()[:120] if not rows else ""
        self.q.put(("status", log(
            f"Walled sites: {site} → {len(rows)} listing(s) for "
            f"“{lock}” ({added} new"
            + (f", {skipped} didn't match" if skipped else "") + ")"
            + (f" — page had {why}" if why else "") + ".")))
        return added

    def _bridge_captcha(self, payload):
        site = str(payload.get("site") or "a walled site")
        self.q.put(("status",
                    f"Walled sites: {site} showed a check — solve it in the "
                    "browser tab and the search continues on its own."))

    def _toggle_walled_ext(self):
        """Checkbox handler: persist the choice, and start/stop the bridge."""
        on = bool(self.walled_var.get())
        self._walled_enabled = on             # plain bool for background threads
        self.cfg["walled_ext_enabled"] = on
        save_cfg(self.cfg)
        if on:
            if not self._bridge_start():
                messagebox.showwarning(
                    "Walled sites",
                    "Couldn't open the local connection for the browser "
                    "extension — every loopback port it uses is busy.\n\n"
                    "Close any other copy of Lock Hunter and try again.")
                self.walled_var.set(False)
                self._walled_enabled = False
                self.cfg["walled_ext_enabled"] = False
                save_cfg(self.cfg)
                self._update_walled_status()
                return
            self._walled_setup_dialog(first=True)
        else:
            self._bridge_stop()
        self._update_walled_status()

    def _update_walled_status(self):
        """Refresh the connection indicator ONCE (no re-arm — the perpetual
        2s poll is _walled_status_poll, armed a single time at startup). Safe
        to call directly from a toggle without spawning another timer chain."""
        lbl = getattr(self, "walled_status_lbl", None)
        if lbl is None:
            return
        try:
            if not self.walled_var.get():
                lbl.config(text="(off)", fg=self.C_MUTE)
            elif self._bridge_connected():
                lbl.config(text="● extension connected", fg=self.C_DEAL)
            else:
                lbl.config(text="○ waiting for extension…", fg=self.C_MUTE)
        except Exception:
            pass

    def _walled_status_poll(self):
        """The single self-perpetuating status refresher (armed once at
        startup). Kept separate from _update_walled_status so that toggling the
        checkbox — which calls _update_walled_status directly — can never spawn
        a second timer chain."""
        self._update_walled_status()
        try:
            self.after(2000, self._walled_status_poll)
        except Exception:
            pass

    def _walled_setup_dialog(self, first=False):
        """One-time setup / pairing window: shows the install steps (no Chrome
        Web Store needed) and the pairing code the extension needs."""
        br = getattr(self, "_bridge", None)
        port = br.port if br else "—"
        token = self._bridge_token()
        win = tk.Toplevel(self)
        win.title("Walled sites — browser extension setup")
        win.configure(bg=self.C_BG)
        win.transient(self)
        win.resizable(False, False)
        frm = tk.Frame(win, bg=self.C_BG)
        frm.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(frm, text="Search walled marketplaces through your own Chrome",
                 bg=self.C_BG, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 12)).pack(anchor="w")
        steps = (
            "%s block "
            "automated searches. The companion Chrome extension searches them "
            "in your real browser and drops the results into the table here.\n\n"
            % _walled_sites_phrase() +
            "One-time setup — no Chrome Web Store needed:\n"
            "   1.  Find the “chrome-extension” folder: it is next to "
            "README.txt in the Lock Hunter zip (the release zip "
            "LockHunter-v" + VERSION + ".zip or the source zip on the "
            "GitHub Releases page). If you only downloaded LockHunter.exe, "
            "download that zip too and unpack the folder anywhere.\n"
            "   2.  Open Chrome and go to  chrome://extensions\n"
            "   3.  Turn on “Developer mode” (top-right).\n"
            "   4.  Click “Load unpacked” and choose that "
            "“chrome-extension” folder.\n"
            "   5.  The “Lock Hunter — Walled Sites Companion” card appears. "
            "Click the puzzle-piece icon in Chrome’s toolbar (up top) and "
            "pin it so you can see it.\n"
            "   6.  Click that pinned icon, paste the pairing code below, "
            "and click “Save & connect”.\n\n"
            "After that, just search with the box ticked — walled-site "
            "results arrive in the table. Untick it any time to go straight "
            "back to the normal search, with the extension doing nothing.")
        tk.Label(frm, text=steps, bg=self.C_BG, fg=self.C_TEXT,
                 font=("Segoe UI", 10), justify="left", wraplength=540).pack(
            anchor="w", pady=(8, 12))
        row = tk.Frame(frm, bg=self.C_BG)
        row.pack(fill="x")
        tk.Label(row, text="Pairing code:", bg=self.C_BG, fg=self.C_MUTE,
                 font=("Segoe UI", 10)).pack(side="left")
        ent = tk.Entry(row, width=40, font=("Consolas", 10),
                       readonlybackground=self.C_FIELD, fg=self.C_TEXT,
                       relief="flat")
        ent.insert(0, token)
        ent.config(state="readonly")
        ent.pack(side="left", padx=(8, 6))

        def _copy():
            try:
                self.clipboard_clear()
                self.clipboard_append(token)
                self.status.set("Pairing code copied to the clipboard.")
            except Exception:
                pass
        FlatButton(row, "Copy", command=_copy, kind="outline").pack(side="left")
        tk.Label(frm,
                 text=f"(Local only: 127.0.0.1 port {port} — nothing leaves "
                      "your machine, and the code keeps other apps out.)",
                 bg=self.C_BG, fg=self.C_MUTE, font=("Segoe UI", 9)).pack(
            anchor="w", pady=(8, 0))
        FlatButton(frm, "Close", command=win.destroy, kind="primary").pack(
            anchor="e", pady=(14, 0))
        try:
            win.grab_set()
        except Exception:
            pass

    def _ai_key_dialog(self):
        """Key-entry popup shown when 'Also use AI web search' is ticked with
        no saved key. Explains the feature (optional, costs money, can add
        results), takes the sk-ant- key, and has a Help button that opens the
        step-by-step guide for getting one. Cancel / empty leaves the AI
        checkbox off."""
        win = tk.Toplevel(self)
        win.title("AI web search — Claude API key")
        win.configure(bg=self.C_PANEL)
        win.transient(self)
        win.grab_set()
        win.resizable(False, False)
        tk.Label(win, text="Turn on AI web search?",
                 bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w",
                                                      padx=20, pady=(16, 4))
        blurb = (
            "This is OPTIONAL. The normal search — eBay, ~46 marketplaces, "
            "Facebook and the LPU Lock Bazaar — is free and runs without it.\n\n"
            "Turning it on ALSO asks Anthropic's Claude AI to web-search each "
            "lock, which can find extra listings the built-in sites miss. It "
            "uses your own Anthropic API key, and a full search typically "
            "costs several US dollars of API credit.\n\n"
            "Paste your API key below (it starts with sk-ant-). Your key is "
            "stored on this computer only.")
        tk.Label(win, text=blurb, bg=self.C_PANEL, fg=self.C_TEXT,
                 justify="left", wraplength=470,
                 font=("Segoe UI", 10)).pack(anchor="w", padx=20, pady=(0, 10))
        key_in = tk.StringVar()
        ent = ttk.Entry(win, textvariable=key_in, width=52, show="\u2022")
        ent.pack(padx=20, fill="x")
        show_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(win, text="Show characters", variable=show_var,
                        command=lambda: ent.config(
                            show="" if show_var.get() else "\u2022")
                        ).pack(anchor="w", padx=20, pady=(6, 2))
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(fill="x", padx=20, pady=(10, 16))

        def _done(save):
            key = key_in.get().strip() if save else ""
            if key:
                # v7.0.2 (B22): confirm a key that doesn't look like one
                # (sk-ant-…) instead of saving it silently — a wrong paste
                # made every AI-ticked search fail with "API error 401".
                if not _looks_like_claude_key(key) and not messagebox.askyesno(
                        "Claude API key",
                        "That doesn't look like a Claude API key — they "
                        "start with  sk-ant-  (console.anthropic.com → API "
                        "keys).\n\nSave it anyway?", parent=win):
                    try:
                        win.grab_set()
                        ent.focus_set()
                    except Exception:
                        pass
                    return                  # stay open, let them re-paste
                self.key_var.set(key)
                self.cfg["api_key"] = key
                save_cfg(self.cfg)
                if hasattr(self, "status"):
                    self.status.set("API key saved — AI web search enabled.")
                log("API key saved (AI web search dialog)")
            else:
                # no key -> AI search can't run; leave the box unticked
                self.ai_var.set(False)
            try:
                win.destroy()
            except Exception:
                pass

        FlatButton(btns, "Help — what is this / get a key",
                   command=lambda: self._show_api_key_help(regrab=win),
                   kind="ghost").pack(side="left")
        FlatButton(btns, "Cancel", command=lambda: _done(False),
                   kind="ghost").pack(side="right", padx=(8, 0))
        FlatButton(btns, "OK", command=lambda: _done(True),
                   kind="primary").pack(side="right")
        win.protocol("WM_DELETE_WINDOW", lambda: _done(False))
        ent.focus_set()
        win.wait_window()

    def _search_lock_from_locks_tab(self, name):
        # jump to the Search tab, load the lock, and kick off a live search
        self._show_tab("Search")
        self.lock_var.set(name)
        self._on_lock_selected()
        self._start_search()

    # ---- batch "hunt my whole wishlist" (free search only) ----------------
    def _toggle_wishlist_hunt(self, new_only=False):
        """Each wishlist button does double duty: start its hunt, or cancel a
        hunt already in progress."""
        if getattr(self, "_wishlist_hunt_running", False):
            self._cancel_wishlist_hunt()
        else:
            self._start_wishlist_hunt(new_only)

    def _cancel_wishlist_hunt(self):
        # signal the worker to stop after the current lock; reflect it in the UI
        self._wishlist_hunt_cancel = True
        btn = (getattr(self, "_hunt_active_btn", None)
               or getattr(self, "hunt_wishlist_btn", None))
        if btn is not None:
            btn.config(text="Cancelling…")
            btn.set_enabled(False)
        self.status.set("Cancelling hunt after the current lock…")

    def _set_hunt_wishlist_enabled(self, on):
        btn = getattr(self, "hunt_wishlist_btn", None)
        if btn is not None:
            btn.set_enabled(bool(on))

    def _sync_hunt_wishlist_button(self):
        """Restore BOTH wishlist buttons to idle. Enabled only in the
        'All locks'/'My wishlist' views with no hunt running; the "New Wishlist
        Search" button also requires a baseline from a previous wishlist
        search. While a hunt IS running the buttons are the live Cancel /
        disabled pair set by _start_wishlist_hunt — leave them."""
        if getattr(self, "_wishlist_hunt_running", False):
            return
        view_ok = self.locks_show_var.get() in ("All locks", "My wishlist")
        wb = getattr(self, "hunt_wishlist_btn", None)
        if wb is not None:
            wb.config(text="Search for Wishlist Locks")
            wb.set_enabled(view_ok)
        nb = getattr(self, "hunt_new_btn", None)
        if nb is not None:
            nb.config(text="Only new searches")
            nb.set_enabled(view_ok and _wl_has_baseline())

    def _wishlist_locks(self, belt):
        """Names of all wishlisted locks, optionally limited to one belt."""
        q = ("SELECT DISTINCT l.name FROM locks l"
             " JOIN my_collection m ON m.lock_id = l.id"
             " WHERE m.status IN ('wishlist','both')")
        params = []
        if belt and belt != "All belts":
            q += " AND l.belt = ?"; params.append(belt)
        q += " ORDER BY l.name COLLATE NOCASE"
        conn = db()
        rows = conn.execute(q, params).fetchall()
        conn.close()
        return [r[0] for r in rows if r[0]]

    # ---------- batch hunts (any set of locks, not just the wishlist) ------
    def _owned_lock_names(self):
        """Names of every lock marked as owned (a set, for fast exclusion)."""
        conn = db()
        try:
            rows = conn.execute(
                "SELECT DISTINCT l.name FROM locks l"
                " JOIN my_collection m ON m.lock_id=l.id"
                " WHERE m.status IN ('own','both')").fetchall()
        finally:
            conn.close()
        return {r[0] for r in rows if r[0]}

    def _batch_hunt_names(self):
        """What 'Hunt these locks' would search right now: the hand-picked
        selection if any rows are selected, otherwise every lock in the
        current filtered view — minus locks already owned, unless the view is
        'Locks I own' or 'My priorities' (in both, hunting locks you own is
        clearly intentional).
        Returns (names, human description) — names deduped, view order."""
        nmap = getattr(self, "_locks_names", {})
        def _dedup(seq):
            seen, out = set(), []
            for n in seq:
                if n and n not in seen:
                    seen.add(n)
                    out.append(n)
            return out
        sel = _dedup(nmap.get(i) for i in self.locks_tree.selection())
        if sel:
            # Picked rows win over the view — but say so LOUDLY and name them
            # when they're only part of what's on screen, so a stray click
            # can't quietly shrink a 43-lock hunt down to one.
            total = len(self.locks_tree.get_children())
            listed = ", ".join(f"“{n}”" for n in sel[:6])
            if len(sel) > 6:
                listed += f" … (+{len(sel) - 6} more)"
            desc = f"ONLY the {len(sel)} lock(s) you picked:\n{listed}"
            if total > len(sel):
                desc += (f"\n\nThe other {total - len(sel)} lock(s) on screen "
                         f"will NOT be searched. Say No, then press Esc in the "
                         f"list to drop the picks and hunt all {total}.")
            return sel, desc
        shown = _dedup(nmap.get(i) for i in self.locks_tree.get_children())
        mode = self.locks_show_var.get()
        belt = self.locks_belt_var.get()
        view = mode if belt in ("", "All belts") else f"{mode}, {belt} belt"
        find = self.locks_find_var.get().strip()
        if find:
            view += f", matching “{find}”"
        # the Locks table displays at most 2000 rows — if the view hit that
        # cap, say so instead of silently hunting only part of it. Uses the
        # flag set by the refresh, because names are deduped here and the
        # catalog repeats names, so len(shown) can be < 2000 on a capped view.
        capped = ("\n(NOTE: the view is capped at 2000 rows — narrow the "
                  "filter to hunt the rest)"
                  if getattr(self, "_locks_view_capped", False) else "")
        if mode not in ("Locks I own", "My priorities"):
            owned = self._owned_lock_names()
            kept = [n for n in shown if n not in owned]
            skipped = len(shown) - len(kept)
            desc = f"all {len(kept)} lock(s) shown ({view})?"
            if skipped:
                desc += f"\n({skipped} you already own will be skipped)"
            return kept, desc + capped
        return shown, f"all {len(shown)} lock(s) shown ({view})?" + capped

    def _toggle_batch_hunt(self):
        if getattr(self, "_wishlist_hunt_running", False):
            self._cancel_wishlist_hunt()
        else:
            self._start_batch_hunt()

    def _start_batch_hunt(self):
        """Hunt an arbitrary set of locks — the selection, or the filtered
        view — with the same FREE engine as the wishlist hunt. Never touches
        the wishlist's 'only new' baseline (record_baseline=False)."""
        if getattr(self, "_wishlist_hunt_running", False):
            return
        # One-writer rule (see _start_wishlist_hunt): never start a hunt while
        # a single search is rewriting the listings table.
        if getattr(self, "_search_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A search is already running — its results would be lost if a "
                "hunt started now.\n\nWait for it to finish, then start the "
                "hunt.")
            return
        names, desc = self._batch_hunt_names()
        if not names:
            mode = self.locks_show_var.get()
            messagebox.showinfo(
                "Lock Hunter",
                "No locks to hunt — nothing is shown in the list."
                if mode in ("Locks I own", "My priorities") else
                "No locks to hunt — nothing is shown, or every lock shown is "
                "already in your collection.")
            return
        big = ("\n\nThis is a BIG hunt — it searches ~46 sites per lock, so "
               "it may take a long time. You can cancel any time; everything "
               "found so far is kept.") if len(names) > 40 else ""
        if not messagebox.askyesno(
                "Hunt these locks",
                f"Search all listings for {desc}\n\n"
                "Uses the FREE search (eBay + ~46 marketplaces + Lock Bazaar, "
                "no API credits) — results appear on the Search tab as they "
                "arrive." + big):
            return
        # Record the SCOPE, so a "why did it only search one lock?" question
        # is answerable from the log alone.
        try:
            picked = len(self.locks_tree.selection())
            log(f"Batch hunt: {len(names)} lock(s) — "
                + (f"{picked} picked row(s)" if picked else
                   f"the whole view (Show: {self.locks_show_var.get()}, "
                   f"Belt: {self.locks_belt_var.get()}, "
                   f"{len(self.locks_tree.get_children())} row(s) shown)"))
        except Exception:
            pass
        self._wishlist_hunt_running = True
        self._wishlist_hunt_cancel = False
        btn = getattr(self, "hunt_batch_btn", None)
        self._hunt_active_btn = btn
        if btn is not None:
            btn.config(text="Cancel hunt")
            btn.set_enabled(True)
        for b in (getattr(self, "hunt_wishlist_btn", None),
                  getattr(self, "hunt_new_btn", None)):
            if b is not None:
                b.set_enabled(False)
        self._show_tab("Search")
        try:
            conn = db()
            conn.execute("DELETE FROM listings")
            conn.commit()
            conn.close()
        except sqlite3.Error:
            pass
        self._refresh_table()
        self._show_scan_overlay(True)
        threading.Thread(
            target=self._wishlist_hunt_worker,
            args=(names, "", False, False, "Batch", "locks"),
            daemon=True).start()

    def _sync_batch_hunt_button(self):
        """Restore the batch-hunt button to idle (mirrors
        _sync_hunt_wishlist_button; left alone while a hunt is running).

        The LABEL states the scope, because picked rows silently override the
        view: with rows picked it reads "Hunt 3 picked", otherwise
        "Hunt all 43 shown". A stray click can no longer shrink a whole-list
        hunt without the button saying so."""
        if getattr(self, "_wishlist_hunt_running", False):
            return
        b = getattr(self, "hunt_batch_btn", None)
        if b is None:
            return
        label = "Hunt these locks"
        n_sel = 0
        try:
            # distinct NAMES, matching what _batch_hunt_names would hunt
            _nm = getattr(self, "_locks_names", {})
            n_sel = len({_nm.get(i) for i in self.locks_tree.selection()
                         if _nm.get(i)})
        except Exception:
            pass
        # NOT len(rows): the hunt works on distinct names and skips locks you
        # already own in most views, so the row count would overstate it.
        n_all = getattr(self, "_locks_huntable_count", 0)
        if n_sel:
            label = f"Hunt {n_sel} picked" if n_sel > 1 else "Hunt 1 picked lock"
        elif n_all:
            label = (f"Hunt all {n_all}" if n_all > 1
                     else "Hunt the 1 lock")
        b.config(text=label)
        b.set_enabled(True)
        # "Clear picks" is HIDDEN until something is picked, then shown — packed
        # into its original spot (leftmost of the right-hand group). Uses the
        # geometry manager (pack / pack_forget), not enable/disable, so an empty
        # selection shows no button at all rather than a greyed one.
        cb = getattr(self, "clear_picks_btn", None)
        if cb is not None:
            if n_sel:
                if not cb.winfo_manager():
                    cb.pack(side="right", padx=(0, 10))
                cb.set_enabled(True)
            elif cb.winfo_manager():
                cb.pack_forget()

    def _start_wishlist_hunt(self, new_only=False):
        if self.locks_show_var.get() not in ("All locks", "My wishlist"):
            return
        if getattr(self, "_wishlist_hunt_running", False):
            return
        # One-writer rule: a single search and a hunt both clear-and-rewrite
        # the `listings` table, so they must never run at once (mirrors
        # _start_search, which blocks the reverse). Without this, starting a
        # hunt while a search runs silently clobbers the results.
        if getattr(self, "_search_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A search is already running — its results would be lost if a "
                "hunt started now.\n\nWait for it to finish, then start the "
                "hunt.")
            return
        if new_only and not _wl_has_baseline():
            return   # "New" needs a prior wishlist search to diff against
        belt = self.locks_belt_var.get()
        names = self._wishlist_locks(belt)
        if not names:
            messagebox.showinfo(
                "Lock Hunter",
                "No wishlist locks to search"
                + ("" if belt in ("", "All belts") else f" for the {belt} belt")
                + ". Import your profile or pick a different belt.")
            return
        beltmsg = "" if belt in ("", "All belts") else f" ({belt} belt)"
        # Simple confirm — the scope is chosen by WHICH button was clicked
        # (standard vs new). v7.0.2 (C12): the dialog used to promise "shows
        # locks only" whatever the user had done with the "Lock results only"
        # box; it now reports how that box is actually set (it starts every
        # session ticked) instead of forcing it or lying about it.
        scope = ("only listings NEW since your last wishlist search"
                 if new_only else "all listings")
        lo = bool(getattr(self, "lockonly_var", None)
                  and self.lockonly_var.get())
        lomsg = ("shows locks only (the \u201cLock results only\u201d box is "
                 "ticked)" if lo else
                 "shows EVERY matching listing \u2014 your \u201cLock "
                 "results only\u201d box is unticked")
        if not messagebox.askyesno(
                "Hunt my wishlist",
                f"Search {scope} for all {len(names)} wishlist lock(s)"
                f"{beltmsg}?\n\n"
                "Uses the FREE search (eBay + 48 marketplaces + Lock Bazaar, "
                f"no API credits) and {lomsg}. It scans many sites per "
                "lock, so it can take a while \u2014 results appear on the "
                "Search tab as they arrive."):
            return
        # Load the previous run's findings now (baseline for "only new"); a
        # fresh baseline is written when THIS run finishes.
        self._wl_baseline = _wl_load_seen()
        self._wishlist_hunt_running = True
        self._wishlist_hunt_cancel = False
        # the button that started the hunt becomes "Cancel hunt"; the other
        # wishlist button greys out for the duration
        active = self.hunt_new_btn if new_only else self.hunt_wishlist_btn
        other = self.hunt_wishlist_btn if new_only else self.hunt_new_btn
        self._hunt_active_btn = active
        if active is not None:
            active.config(text="Cancel hunt")
            active.set_enabled(True)
        if other is not None:
            other.set_enabled(False)
        bb = getattr(self, "hunt_batch_btn", None)
        if bb is not None:
            bb.set_enabled(False)   # one hunt at a time
        # show results on the Search tab and clear the table once up front
        self._show_tab("Search")
        try:
            conn = db()
            conn.execute("DELETE FROM listings")
            conn.commit()
            conn.close()
        except sqlite3.Error:
            pass
        self._refresh_table()
        self._show_scan_overlay(True)
        belt_arg = "" if belt in ("", "All belts") else belt
        threading.Thread(target=self._wishlist_hunt_worker,
                         args=(names, belt_arg, new_only),
                         daemon=True).start()

    def _wishlist_hunt_worker(self, names, belt,
                              new_only=False, record_baseline=True,
                              status_tag="Wishlist", hunt_noun="wishlist"):
        """Run the FREE search for each wishlist lock in turn, accumulating
        results into the listings table (no clear between locks). Free search =
        eBay scrape + all marketplace probes + Bazaar; never calls Claude.
        Lock-context filtering is a display-time toggle (the "Lock results
        only" box on the results strip), so the hunt touches no scrape-time
        filter flag — the confirm dialog says which way that box is set
        instead (v7.0.2, C12; the dead `lock_only` argument went with it). When
        `new_only`, listings whose URL was already found in the PREVIOUS
        wishlist search (the baseline) are not shown — only genuinely new ones —
        but every listing found is still recorded so the baseline advances to
        this run's full state. Batch hunts (any set of locks, not just the
        wishlist) reuse this worker with record_baseline=False so they never
        pollute the wishlist's "only new" baseline."""
        baseline = getattr(self, "_wl_baseline", set())
        all_urls = set()
        total = len(names)
        grand = 0
        # Site health is judged ONCE for the whole hunt, not once per lock: a
        # working marketplace will surface something across hundreds of locks,
        # so a site that ends a full sweep on zero is genuinely suspicious —
        # whereas per-lock zeros are completely normal.
        hunt_probed, hunt_attempts = {}, {}
        done_locks = 0        # locks actually completed (cancel-aware)
        # Hand these locks' walled sites to the browser extension as well
        # (capped — a real browser navigates one page at a time). No-op unless
        # the extension is ticked and connected.
        self._dispatch_walled(names[:_WALLED_HUNT_CAP])
        # A site that answers 403 or 429 twice running will answer the same way
        # for the remaining locks, and each refusal still costs a DNS lookup, a
        # handshake and a timeout. Latch those off for the rest of THIS hunt.
        # Armed here rather than globally so a single search still tries every
        # site — that is usually the user retrying on purpose.
        batch_block_arm()
        try:
            for i, lock_name in enumerate(names, 1):
                if getattr(self, "_wishlist_hunt_cancel", False):
                    self.q.put(("status", log(f"{status_tag} hunt cancelled.")))
                    break
                self.q.put(("status", log(
                    f"[{status_tag} {i}/{total}] searching “{lock_name}”…")))
                if hasattr(self, "scan_overlay"):
                    self.q.put(("scanmsg",
                                f"Hunting {hunt_noun}… {i}/{total}\n{lock_name}"))
                results = []
                # Expand the catalog name into every query: as written, each
                # slash-separated lock, and a broadened variant of each
                # (pin-count / numeric-code stripped). See _search_terms.
                comps = _search_terms(lock_name)
                if len(comps) > 1:
                    self.q.put(("status", log(
                        f"  ({lock_name}) → {len(comps)} searches: "
                        f"{', '.join(comps)}")))
                cb = lambda s: self.q.put(("status", s))
                # eBay (API if configured + direct scrape) runs in the
                # BACKGROUND while the big marketplace sweep runs below —
                # same overlap as the single-search worker. I/O-bound, so more
                # workers just overlap network waits (same requests, sooner).
                phase_pool = concurrent.futures.ThreadPoolExecutor(
                    max_workers=8)
                try:
                    efuts = []
                    for comp in comps:
                        origin = _origin_for_lock(comp)
                        # eBay API first if configured (still free of Claude
                        # credits)
                        if ebay_api_enabled():
                            efuts.append(("eBay API", phase_pool.submit(
                                search_ebay_api, comp, cb,
                                deep=True, origin=origin)))
                        # eBay scrape
                        efuts.append(("eBay probe", phase_pool.submit(
                            search_ebay_direct, comp, cb,
                            deep=True, origin=origin)))
                    for _ci, comp in enumerate(comps):
                        origin = _origin_for_lock(comp)
                        # all no-key marketplace probes. `attempts` is passed
                        # for the FIRST component only: a catalog entry can
                        # expand into several queries, and an attempt must
                        # mean "asked about this LOCK", not "ran this query".
                        try:
                            results.extend(run_extra_marketplace_probes(
                                comp, cb, origin=origin, deep=True,
                                probed=hunt_probed,
                                attempts=(hunt_attempts if _ci == 0 else None)))
                        except Exception as ex:
                            self.q.put(("status", log(
                                f"  marketplace error: {ex}")))
                    # NOTE: Facebook Marketplace is deliberately NOT run in the
                    # wishlist hunt — it would mean ~10 city requests per lock
                    # across the whole wishlist, which Facebook would quickly
                    # rate-limit. Facebook is single-lock-search only.
                    _eb_n = 0
                    for label, fut in efuts:
                        try:
                            _got = fut.result() or []
                            _eb_n += len(_got)
                            results.extend(_got)
                        except Exception as ex:
                            self.q.put(("status", log(
                                f"  {label} error: {ex}")))
                    if efuts:   # eBay counts toward site health as well
                        hunt_probed["eBay"] = hunt_probed.get("eBay", 0) + _eb_n
                        hunt_attempts["eBay"] = hunt_attempts.get("eBay", 0) + 1
                finally:
                    phase_pool.shutdown(wait=False)
                # Bazaar (matches the catalog entry; use the full name once).
                # v7.0.2 (C12): a belt-limited hunt narrows the Bazaar match
                # by that belt too, exactly as a single search does — the
                # `belt` argument used to be accepted and ignored here.
                try:
                    bz = search_bazaar_direct(
                        lock_name, lambda s: self.q.put(("status", s)),
                        belt=belt or "")
                    if bz:
                        results.extend(bz)
                except Exception:
                    pass
                # verify + store (accumulate; do NOT clear the table)
                try:
                    results = verify_listings(
                        results, lambda s: self.q.put(("status", s)))
                except Exception:
                    pass
                stored = 0
                by_site = {}          # every site that RETURNED anything —
                                      # counted before the new/duplicate
                                      # filtering below, so the log can tell
                                      # "the probes found nothing" apart from
                                      # "we'd already seen all of it"
                for it in results:
                    s = str(it.get("site") or "?")
                    by_site[s] = by_site.get(s, 0) + 1
                conn = None
                # The baseline may only advance for listings that are ACTUALLY
                # stored and committed. Recording a url we then failed to save
                # marks it "seen last time", so "Only new searches" hides it
                # for good and the user never learns it existed.
                pending_urls = set()
                try:
                    conn = db()
                    for it in results:
                        url = it.get("url", "")
                        if new_only and url and url in baseline:
                            if url:
                                pending_urls.add(url)  # seen last time -> hide
                            continue
                        try:
                            if _insert_listing_row(conn, lock_name, it):
                                stored += 1
                            if url:
                                pending_urls.add(url)
                        except sqlite3.Error as e:
                            log(f"Could not store a listing for "
                                f"{lock_name}: {e}")
                    conn.commit()
                    all_urls |= pending_urls           # committed -> baseline
                except sqlite3.Error as e:
                    log(f"Saving results for {lock_name} failed, so none of "
                        f"them were recorded as seen: {e}")
                    stored = 0
                finally:
                    if conn is not None:
                        conn.close()
                grand += stored
                done_locks += 1
                # Name the responding sites in the log. Without this, a hunt
                # logged only eBay's own diagnostics, so there was no way to
                # tell afterwards whether the ~46 marketplace probes had
                # returned anything or silently found nothing.
                top = sorted(by_site.items(), key=lambda kv: (-kv[1], kv[0]))
                sites_txt = "  [no site returned a match]"
                if top:
                    sites_txt = "  [from " + ", ".join(
                        f"{s} {n}" for s, n in top[:8]) + (
                        f", +{len(top) - 8} more" if len(top) > 8 else "") + "]"
                self.q.put(("status", log(
                    f"[{status_tag} {i}/{total}] “{lock_name}” -> {stored} new "
                    f"(total {grand}).{sites_txt}")))
                # refresh the visible table as results accumulate
                self.q.put(("refresh_table", None))
            # Record this run as the baseline. Completed runs replace it;
            # cancelled runs MERGE their partial findings into it — so even a
            # part-way hunt unlocks (and improves) "New Wishlist Search".
            # Batch hunts skip this entirely: they aren't wishlist sweeps, so
            # they must not advance the wishlist's "only new" baseline.
            if record_baseline:
                to_save = _wl_record_run(
                    baseline, all_urls,
                    getattr(self, "_wishlist_hunt_cancel", False))
                if to_save is not None:
                    _wl_save_seen(to_save)
            self.q.put(("status", log(
                f"{status_tag} hunt done: {grand} "
                + ("new " if new_only else "")
                + f"listing(s) across {total} lock(s).")))
        except Exception as ex:
            self.q.put(("status", log(f"{status_tag} hunt FAILED: {ex}")))
        finally:
            # Stop latching, and say what it cost the sweep. Reported even on a
            # cancelled or failed hunt, so "why did site X stop appearing?" is
            # answerable from the log alone.
            try:
                _dropped, _saved = batch_block_disarm()
                if _dropped:
                    # v8.0.3: say how many failures each one actually took.
                    # "after refusing twice" was true only for the unambiguous
                    # refusals; anything else needs ten in a row now.
                    log("Batch hunt: %d site(s) dropped after repeated "
                        "failures — %s. That skipped %d probe(s)."
                        % (len(_dropped),
                           ", ".join("%s (%s)" % (
                               _s, batch_block_drop_reason(_st))
                               for _s, _st in sorted(_dropped.items())),
                           _saved))
            except Exception:
                pass
            # Cap the price history ONCE for the whole sweep. Running it per
            # lock cost two full scans of the table 250 times a hunt.
            try:
                _c = db()
                _prune_listing_history(_c)
                _c.commit()
                _c.close()
            except sqlite3.Error:
                pass
            try:
                # one verdict for the whole sweep, weighted by how many
                # locks actually got searched (a cancelled hunt that only
                # covered a handful must not condemn anybody)
                record_site_health(hunt_probed, hunt_attempts,
                                   locks_searched=done_locks)
            except Exception:
                pass
            self._wishlist_hunt_running = False
            self.q.put(("wishlist_hunt_done", None))

    # ---- lock names / autocomplete
    def _all_lock_names(self, needle="", belt=None, customs=True):
        # belt=None -> use the Search tab's own belt filter (default). Pass an
        # explicit belt to filter by that instead.
        if belt is None:
            bf = getattr(self, "belt_filter_var", None)
            belt = bf.get() if bf else "All belts"
        belt_val = belt
        base = "SELECT DISTINCT name FROM locks WHERE 1=1"
        params = []
        if belt_val and belt_val != "All belts":
            base += " AND belt = ?"; params.append(belt_val)
        base += " ORDER BY name LIMIT 2400"
        conn = db()
        rows = conn.execute(base, params).fetchall()
        customs_rows = custom_lock_rows(conn) if customs else []
        conn.close()
        names = [r[0] for r in rows]
        # v7.0.2 (F24): the locks you added yourself ("Not on LPU?" on the
        # Locks tab) are offered here too — they are searchable like any
        # other name, and until now the only way to run one was the Locks
        # tab's right-click. They carry no belt, so a belt filter hides
        # them; listed FIRST so they are easy to spot in a long list, and
        # the SELECTED LOCK card marks them "your own entry".
        if customs and not (belt_val and belt_val != "All belts"):
            have = {_pkey(n) for n in names}
            names = [n for _k, n in customs_rows
                     if _pkey(n) not in have] + names
        if needle:
            # accent-blind: typing 'semag' finds 'Sémag'; prefix hits rank first
            nf = _fold(needle)
            names = [n for n in names if nf in _fold(n)]
            starts = [n for n in names if _fold(n).startswith(nf)]
            rest = [n for n in names if not _fold(n).startswith(nf)]
            names = (starts + rest)[:1200]
        return names

    # The ten belt ranks shown on lpubelts.com, in order. These are ALWAYS
    # offered in the dropdowns (not just belts that happen to be present).
    BELTS = ["White", "Yellow", "Orange", "Green", "Blue", "Purple",
             "Brown", "Red", "Black", "Unranked"]

    def _belt_order(self):
        return list(self.BELTS)

    def _clear_combo_highlight(self, evt):
        # readonly ttk comboboxes keep a blue selection highlight after a pick;
        # move focus off the widget so it doesn't stay highlighted.
        try:
            evt.widget.selection_clear()
            self.focus_set()
        except Exception:
            pass

    def _on_belt_filter_changed(self):
        # Refresh the pick list for the new belt, and if a lock is already
        # selected, re-pull its preview so the picture/page switch to the
        # selected belt's version.
        self._reload_lock_names()
        if self.lock_var.get().strip():
            self._on_lock_selected()

    def _reload_lock_names(self):
        names = self._all_lock_names()
        self.lock_box["values"] = names
        # (v7.0.2, C16: the Owners tab is hidden and its loader is retired,
        # so its autocomplete is NOT re-indexed here any more — that query
        # ran after every catalog sync and every profile import for a page
        # nobody can open. _build_owners_tab still fills it once, and
        # _run_owner_search refreshes it if the hidden page is ever driven.)
        # Default the Lock box to BLANK. Only clear it if the current text is
        # no longer a valid option (e.g. after switching belts); never auto-
        # pick the first lock.
        cur = self.lock_var.get().strip()
        if cur and cur not in names:
            self.lock_var.set("")
            self._on_lock_selected()
        # belt dropdown ALWAYS offers the full canonical belt list
        self.belt_box["values"] = ["All belts"] + self._belt_order()
        conn = db()
        own = conn.execute("SELECT COUNT(*) FROM my_collection WHERE status IN ('own','both')").fetchone()[0]
        wish = conn.execute("SELECT COUNT(*) FROM my_collection WHERE status IN ('wishlist','both')").fetchone()[0]
        conn.close()
        # top-right: "Created by: Ferf" with Owned / Wishlist counts beneath it
        if own or wish:
            self.count_var.set(f"Created by: Ferf\nOwned {own}  ·  Wishlist {wish}")
        else:
            self.count_var.set("Created by: Ferf")






    def _commit_lock_selection(self, evt=None):
        # Accept whatever is in the box (including an auto-filled completion),
        # drop any highlighted tail selection, and refresh the preview.
        try:
            self.lock_box.selection_clear()
            self.lock_box.icursor("end")
        except Exception:
            pass
        self._on_lock_selected()
        return "break"  # don't let Return also trigger other default handling

    def _filter_locks(self, evt=None):
        keysym = getattr(evt, "keysym", "") if evt is not None else ""
        # Let navigation / selection keys through untouched
        if keysym in ("Up", "Down", "Return", "Escape", "Left", "Right",
                      "Tab", "Home", "End"):
            return
        typed = self.lock_var.get()
        matches = self._all_lock_names(typed.strip())
        self.lock_box["values"] = matches
        # Inline autofill: when adding characters (not deleting), complete the
        # box to the first match and select the added tail so the next
        # keystroke overwrites it — e.g. type "Mast" -> "Master Lock 2" with
        # "er Lock 2" highlighted.
        if keysym in ("BackSpace", "Delete") or not typed:
            return
        typed_f = _fold(typed)
        first = next((m for m in matches if _fold(m).startswith(typed_f)), None)
        if first and _fold(first) != typed_f:
            try:
                self.lock_var.set(first)
                self.lock_box.icursor(len(typed))         # cursor after typed part
                self.lock_box.selection_range(len(typed), "end")  # highlight the rest
            except Exception:
                pass

    # ---- thumbnail
    def _lock_row(self, name):
        # Some locks share a name across belts (e.g. ASSA 700 exists as Blue,
        # Red, and Black). If a specific belt is selected in the dropdown,
        # prefer that belt's row so we show the correct picture and LPU page.
        belt = getattr(self, "belt_filter_var", None)
        belt_val = belt.get() if belt else "All belts"
        conn = db()
        row = None
        if belt_val and belt_val != "All belts":
            row = conn.execute(
                "SELECT image_url, page_url, belt,"
                " (SELECT status FROM my_collection m WHERE m.lock_id = locks.id)"
                " FROM locks WHERE name=? AND belt=? LIMIT 1",
                (name, belt_val)).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT image_url, page_url, belt,"
                " (SELECT status FROM my_collection m WHERE m.lock_id = locks.id)"
                " FROM locks WHERE name=? LIMIT 1",
                (name,)).fetchone()
        conn.close()
        return row

    def _on_lock_selected(self):
        name = self.lock_var.get().strip()
        row = self._lock_row(name)
        self.name_var.set(name if name else "")
        self.belt_var.set("")
        self.lpu_btn.set_enabled(False)
        self.bazaar_btn.set_enabled(False)
        self._page_url = None
        self._thumb_ref = None
        self.thumb_label.config(image="", text="loading…")
        if not row:
            # not an LPU lock — could be a hand-added priority or free text;
            # keep the name so the search still reads sensibly
            # keyed with _pkey, exactly as custom_locks stores it — _fold()
            # flattens accents and erases non-Latin scripts, so "Kłódka 5"
            # and "南京錠" never matched their own row (v7.0.2, F24)
            if name and _pkey(name) in {k for k, _n in custom_lock_rows()}:
                self.belt_var.set("your own entry — not in the LPU catalog")
                self.thumb_label.config(image="", text="no image")
                return
            self.name_var.set("")
            self.thumb_label.config(image="", text="select a lock")
            return
        img_url, page_url, belt, mine = row
        parts = []
        if belt:
            parts.append(f"{belt} belt")
        # 'both' shows BOTH badges — it is a lock flagged owned and
        # wishlisted on LPU, and hiding either half is how the two counts
        # drifted apart in the first place.
        if mine in ("own", "both"):
            parts.append("\u2714 Owned")
        if mine in ("wishlist", "both"):
            parts.append("\u2605 Wishlist")
        self.belt_var.set("   ·   ".join(parts))
        if page_url:
            self._page_url = page_url
            self.lpu_btn.set_enabled(True)
        # thumbnail: the catalog's own media[0] (image_url). v8.0.4: the old
        # fallback that scraped the lock's lpubelts.com HTML page for an
        # og:image was dropped at LPU's recommendation — media covers every
        # lock that has a photo, and the page_url is still kept above for the
        # "View on LPU" button.
        if img_url and HAVE_PIL:
            threading.Thread(target=self._fetch_thumb, args=(img_url, name), daemon=True).start()
        else:
            self.thumb_label.config(image="", text="no image")
        # auto-check the Lock Bazaar for this lock, enable button on a hit
        if self.bazaar_var.get():
            belt = self.belt_filter_var.get()
            belt = "" if belt == "All belts" else belt
            threading.Thread(target=self._bazaar_check, args=(name, belt),
                             daemon=True).start()

    def _bazaar_check(self, name, belt=""):
        # Result states the UI uses:
        #   True  = confirmed entries in the bazaar for this lock -> button on
        #   False = feed WAS read and had zero entries            -> button off
        #   None  = feed couldn't be read                         -> button on
        # We grey the button only when we positively confirmed there are no
        # entries; if we can't read the feed we still enable it (the search
        # deep-link works, and a real lock like "Abloy Classic" must not be
        # greyed just because the feed URL couldn't be reached).
        try:
            hits = search_bazaar_direct(name, lambda s: None, belt=belt)
        except Exception:
            hits = None
        if hits is None:
            state = None            # feed unreachable
        else:
            state = bool(hits)      # verified match / no match
        self.q.put(("bazaar_state", (name, state)))

    def _open_bazaar_for_lock(self):
        name = self.lock_var.get().strip()
        # deep-link into the bazaar's search for this lock, e.g.
        #   https://lpulocks.com/#/lockbazaar?search=assa+700
        url = BAZAAR_URL + "?search=" + urllib.parse.quote_plus(name)
        # if a specific belt is selected, pass it to the bazaar's belt filter
        belt = getattr(self, "belt_filter_var", None)
        belt_val = belt.get() if belt else "All belts"
        if belt_val and belt_val != "All belts":
            url += "&belt=" + urllib.parse.quote_plus(belt_val)
        open_url(url)

    def _fetch_thumb(self, url, name):
        try:
            fn = self._cached_image_path(url)
            img = Image.open(fn)
            # flatten transparency onto the panel color so PNGs don't show black
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGBA", img.size, (15, 19, 23, 255))  # C_FIELD
                img = Image.alpha_composite(bg, img).convert("RGB")
            else:
                img = img.convert("RGB")
            img.thumbnail((196, 196), Image.LANCZOS)
            self.q.put(("thumb", (name, img)))
        except Exception as ex:
            self.q.put(("thumb", (name, None)))
            self.q.put(("status", f"Thumbnail failed: {ex}"))

    def _open_lpu(self):
        if getattr(self, "_page_url", None):
            open_url(self._page_url)

    # ---- profile import
    def _start_profile_import(self):
        # v6.2.11 (review B9): one import at a time. Connect right after
        # launch used to be able to overlap the 2.6 s startup refresh — two
        # workers writing my_collection and config at once.
        if getattr(self, "_profile_running", False):
            # ...and instead of dropping THIS request (a Connect with a new
            # link while the 2.6 s startup refresh is still in flight), run
            # it again as soon as the current one finishes.
            self._profile_rerun = True
            self.status.set("A profile import is already running — yours "
                            "will run right after it.")
            return
        url = self.profile_var.get().strip()
        if not url:
            # No saved profile yet — ask for it (same prompt as startup).
            # The prompt itself starts the import when a link is accepted, so
            # return here either way instead of falling through and kicking
            # off a SECOND import of the same profile.
            self._prompt_profile(force=True)
            return
        # v8.0.4: the box accepts a NAME too now (same as Compare). A link or id
        # is canonicalised and SAVED here for immediate feedback (unchanged from
        # v7.0.3). A bare name can't be canonicalised until it's resolved against
        # the LPU leaderboard — a network read — so it's passed through RAW and
        # the worker saves cfg["profile_url"] only AFTER it resolves. That way a
        # name that matches nothing never persists as a dead saved link (the very
        # trap the v7.0.3 note below warns about).
        if extract_profile_uid(url):
            # v7.0.3: this is the SECOND pipeline that writes cfg["profile_url"],
            # and the gate above was widened without it. Canonicalise here too or
            # a bare id becomes "<id>?collection=Any" below - which parses as
            # nothing, fails the import, and leaves a saved link that every later
            # "Update profile" refuses. Same reason as in _lpu_connect.
            url = canonical_profile_url(url) or url
            # normalize to the ?collection=Any form (the app reads Own + Wishlist
            # regardless, but this keeps the saved link consistent)
            url = re.sub(r"[?&]collection=[^&]*", "", url)
            url = url + ("&collection=Any" if "?" in url else "?collection=Any")
            self.profile_var.set(url)
            self.cfg["profile_url"] = url
            save_cfg(self.cfg)
        self.profile_btn.config(state="disabled")
        self.profile_btn.config(text="Working…")
        self._profile_running = True
        self.status.set("Reading your LPU profile… this can take a few seconds.")
        threading.Thread(target=self._profile_worker, args=(url,),
                         daemon=True).start()

    def _profile_worker(self, raw):
        try:
            cb = lambda s: self.q.put(("status", s))
            # v8.0.4: the box accepts a NAME or a link (same as Compare). A
            # link/id parses straight through (resolve_collector returns its uid
            # and no leaderboard name); a typed name is resolved to a uid against
            # the LPU leaderboard HERE, off the UI thread. What we SAVE is always
            # the canonical profile URL — never the raw name, so a name that
            # matches nothing never persists as a dead saved link.
            r_uid, lb_name = resolve_collector(raw, cb)
            url = (canonical_profile_url(r_uid) + "?collection=Any") if lb_name else raw
            own, wish, uid = import_lpu_profile(url, cb)
            save_profile(uid, own, wish)
            self.cfg["profile_url"] = url
            self.cfg["profile_uid"] = uid
            self.cfg["profile_synced"] = datetime.datetime.now().isoformat(timespec="seconds")
            save_cfg(self.cfg)
            self._phone_refresh_profile()
            # v8.0.4: carry the canonical link back so the box stops showing the
            # raw NAME the user typed and reflects the profile actually loaded.
            self.q.put(("profile_loaded", url))
            self.q.put(("status", log(
                f"✔ Profile loaded: {len(own)} owned, {len(wish)} wishlist.")))
            if not own and not wish:
                # v6.2.11 (review B1): an empty answer is saved and reported
                # as what it is — connected, nothing listed — not an error.
                self.q.put(("popup_info", (
                    "Profile loaded — empty",
                    "Your LPU profile connected, but both lists are empty on "
                    "LPU right now (0 owned, 0 wishlist), so your local "
                    "collection is now empty too.\n\nAdd locks to your "
                    "collection or wishlist on lpubelts.com, then click "
                    "“Update profile” again.")))
            else:
                self.q.put(("popup_info", (
                    "Profile loaded",
                    f"Your LPU profile loaded successfully.\n\n"
                    f"Owned locks: {len(own)}\nWishlist locks: {len(wish)}\n\n"
                    f"Browse them on the Locks tab.")))
        except Exception as ex:
            self.q.put(("status", log(f"Profile import failed: {ex}")))
            self.q.put(("popup_error", (
                "Profile not loaded",
                f"Your LPU profile could not be loaded — {ex}")))
        finally:
            self._profile_running = False
            self.q.put(("profile_reset", None))
            self.q.put(("profile_done", None))
            if getattr(self, "_profile_rerun", False):
                self._profile_rerun = False
                self.q.put(("profile_rerun", None))

    def _auto_profile_refresh(self):
        """Startup chore: silently re-import the user's LPU profile so newly
        wishlisted/owned locks are known. Runs only when a profile link was
        saved by a previous session; never pops dialogs."""
        url = (self.cfg.get("profile_url") or "").strip()
        if not url:
            return
        # v6.2.11 (review B9): a manual import (Connect right after launch)
        # may already be running — never overlap it.
        if getattr(self, "_profile_running", False):
            return
        # v6.2.8 / v7.0.1: profiles are read only through LPU's profile
        # service (Lock Hunter's own token) — never their database.
        self._profile_running = True
        threading.Thread(target=self._auto_profile_worker, args=(url,),
                         daemon=True).start()

    def _auto_profile_worker(self, url):
        try:
            own, wish, uid = import_lpu_profile(
                url, lambda s: self.q.put(("status", s)))
            if extract_profile_uid(str(self.cfg.get("profile_url") or "")) != uid:
                # the member connected a DIFFERENT profile while this refresh
                # was in flight — never save the old member's lists over the
                # new link (the re-run queued by _start_profile_import loads
                # the right one)
                self.q.put(("status", log(
                    "Profile refresh skipped — the profile link changed "
                    "while it was running.")))
                return
            if not own and not wish:
                # v6.2.11 (review B1): the SILENT startup refresh never wipes
                # a saved collection on an empty answer — that is for the
                # explicit “Update profile” click, which saves it and says so.
                conn = db()
                try:
                    n_local = conn.execute(
                        "SELECT COUNT(*) FROM my_collection").fetchone()[0]
                finally:
                    conn.close()
                if n_local:
                    self.q.put(("status", log(
                        f"Profile refresh: LPU lists your collection as empty "
                        f"right now — keeping the {n_local} saved lock(s). "
                        f"Click “Update profile” to apply the empty list.")))
                    return
            save_profile(uid, own, wish)
            self.q.put(("status", log(
                f"Profile refreshed: {len(own)} owned, "
                f"{len(wish)} wishlist.")))
            self.q.put(("profile_done", None))
        except ProfileKeyRejected as ex:
            # v6.2.11 (review B5): a refused token used to reach only the
            # status bar, overwritten by the catalog sync seconds later — the
            # collection then quietly stopped refreshing. Say it once.
            self.q.put(("status", log(f"Profile auto-refresh skipped: {ex}")))
            self.q.put(("lpu_access_refused", str(ex)))
        except Exception as ex:
            self.q.put(("status", log(f"Profile auto-refresh skipped: {ex}")))
        finally:
            self._profile_running = False
            if getattr(self, "_profile_rerun", False):
                self._profile_rerun = False
                self.q.put(("profile_rerun", None))

    def _start_sync(self):
        if str(self.sync_btn["state"]) == "disabled":
            return
        self.sync_btn.config(state="disabled")
        self.sync_btn.config(text="Working…")
        self._sync_running = True
        self.status.set("Downloading the LPU lock catalog… this can take 10–20 seconds.")
        threading.Thread(target=self._sync_worker, daemon=True).start()

    def _sync_worker(self):
        try:
            n, url = sync_lpu_catalog(lambda s: self.q.put(("status", s)))
            # (no cfg["lpu_synced"] stamp since v7.0.2, C14: nothing read it —
            # the catalog is refreshed on every launch anyway, and the profile
            # timestamp that IS shown is cfg["profile_synced"].)
            self.q.put(("status", log(
                f"✔ LPU catalog updated: {n} locks loaded. "
                f"Browse them in the Locks tab.")))
        except Exception as ex:
            self.q.put(("status", log(f"LPU sync failed: {ex}")))
        finally:
            self._sync_running = False
            self.q.put(("sync_reset", None))
            self.q.put(("sync_done", None))

    # ---- search
    def _check_for_updates(self, auto=False):
        if not auto:
            self.status.set("Checking for updates…")
        threading.Thread(target=self._update_worker, args=(auto,),
                         daemon=True).start()

    def _open_help_email(self):
        """Generate a diagnostic report, COPY the complete report text to the
        clipboard, and open a pre-filled GitHub issue page; the user describes
        the problem and just presses Ctrl+V to paste the full report (a URL
        can't safely carry the whole log, and the app can't type into the
        browser, so the clipboard bridges the gap). Name kept for history —
        it stopped drafting emails when reporting moved to GitHub."""
        try:
            subject, body, full_path = build_help_report()
        except Exception as ex:
            messagebox.showerror("Help", f"Couldn't build the report:\n{ex}")
            return
        # put the COMPLETE report on the clipboard so the user only pastes
        clip_ok = False
        try:
            with open(full_path, "r", encoding="utf-8",
                      errors="replace") as f:
                full_text = f.read()
            self.clipboard_clear()
            self.clipboard_append(full_text)
            self.update()   # hand the clipboard to Windows right away
            clip_ok = True
        except Exception:
            clip_ok = False
        if clip_ok:
            body = body.replace(
                "__REPORT_BANNER__",
                "\n"
                "============================================================\n"
                "  >>>  THE FULL REPORT IS ALREADY COPIED TO YOUR CLIPBOARD "
                " <<<\n"
                "  >>>  CLICK BELOW THIS LINE AND PRESS  Ctrl+V  TO PASTE IT "
                " <<<\n"
                "============================================================")
        else:
            body = body.replace(
                "__REPORT_BANNER__",
                "\n"
                "============================================================\n"
                "  The full diagnostics are below; the complete report is\n"
                "  also saved on this PC (see the path at the bottom).\n"
                "============================================================")
        # Open a pre-filled GitHub issue (the open-source way to report a
        # problem). The full diagnostics are also saved to disk and copied to
        # the clipboard as a fallback.
        link = (GITHUB_ISSUES_URL + "/new?title=" +
                urllib.parse.quote(subject) + "&body=" +
                urllib.parse.quote(body))
        opened = False
        try:
            opened = open_url(link)
        except Exception:
            opened = False
        if clip_ok:
            self.status.set(
                "Problem report ready \u2014 the full report is on your "
                "clipboard; paste it into the GitHub issue with Ctrl+V.")
        else:
            self.status.set(f"Problem report ready \u2014 full report saved to "
                            f"{full_path}")
        if not opened:
            extra = ("\n\nThe full report is already COPIED — just press "
                     "Ctrl+V in the email to paste it."
                     if clip_ok else
                     f"\n\nPlease attach this file:\n{full_path}")
            messagebox.showinfo(
                "Help",
                "Couldn't open the issue page automatically.\n\n"
                "Please open an issue at\n" + GITHUB_ISSUES_URL +
                "\nand describe the problem." + extra)

    def _auto_update_check(self):
        """Startup check, at most once per day: quietly looks for a newer
        release and only speaks up if one exists (offline/no-news are
        silent)."""
        today = datetime.date.today().isoformat()
        if self.cfg.get("last_update_check") == today:
            return
        self.cfg["last_update_check"] = today
        save_cfg(self.cfg)
        self._check_for_updates(auto=True)

    def _update_worker(self, auto=False):
        latest, lt, status = find_latest_version(
            lambda s: (None if auto else self.q.put(("status", s))))
        if status == "error":
            if auto:
                return   # silent when the startup check can't reach the server
            # Couldn't reach the server at all — don't claim they're current.
            self.q.put(("popup_info", (
                "Check for updates",
                "Couldn't reach the update server. Please check your internet "
                "connection and try again.")))
            return
        # status is "ok" (found a version) or "none" (reached, nothing found).
        # A newer version -> offer it; otherwise the user has the latest.
        if latest and lt > _version_tuple(VERSION):
            self.q.put(("update_available", latest))
        elif not auto:
            self.q.put(("popup_info", (
                "Up to date",
                f"You have the latest version (v{VERSION}).")))

    def _show_api_key_help(self, regrab=None):
        """The step-by-step guide. `regrab` (v7.0.2): the dialog that opened
        this one — Tk grabs don't stack, so it gets its grab back when the
        guide closes."""
        win = tk.Toplevel(self)
        win.title("Getting a Claude API key")
        win.configure(bg=self.C_PANEL)
        win.geometry("560x560")
        win.minsize(480, 420)
        win.resizable(True, True)
        win.transient(self); win.grab_set()
        tk.Label(win, text="How to get your Claude API key",
                 bg=self.C_PANEL, fg=self.C_ACCENT,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w", padx=20, pady=(18, 4))
        steps = (
            "Lock Hunter uses Anthropic's Claude API to run the live web "
            "searches. You need your own API key. Here's how:\n\n"
            "1.  Go to the Claude Developer Platform:\n"
            "        console.anthropic.com\n\n"
            "2.  Sign up or log in (this is a developer account, separate "
            "from a Claude.ai subscription).\n\n"
            "3.  Add a payment method under Billing and buy some credit. "
            "The API is pay-as-you-go — each AI lock search typically costs "
            "several US dollars, so budget for it.\n\n"
            "4.  Open the API keys page:\n"
            "        console.anthropic.com/settings/keys\n\n"
            "5.  Click 'Create Key', give it a name (e.g. 'Lock Hunter'), "
            "and copy the key. It starts with 'sk-ant-'.\n\n"
            "6.  Paste it into the key box (the AI web search pop-up, or "
            "Settings\u2026 \u2192 AI web search \u2192 Enter/Change API "
            "key) and press OK. It's stored locally on your computer "
            "only.\n\n"
            "Keep your key private — anyone with it can spend your credit."
        )
        # Buttons FIRST, anchored to the bottom, so they can never be the
        # thing that gets clipped — at the old fixed 560x420 the window needed
        # 510px and neither button was ever drawn, leaving a modal dialog with
        # no way out except the title bar.
        btns = tk.Frame(win, bg=self.C_PANEL)
        btns.pack(side="bottom", anchor="w", padx=20, pady=16)
        msg = tk.Label(win, text=steps, bg=self.C_PANEL, fg=self.C_TEXT,
                       font=("Segoe UI", 10), justify="left", wraplength=520,
                       anchor="w")
        msg.pack(anchor="w", padx=20)
        def _close_help():
            try:
                win.destroy()
            except Exception:
                pass
            try:
                if regrab is not None and regrab.winfo_exists():
                    regrab.grab_set()
            except Exception:
                pass
        win.protocol("WM_DELETE_WINDOW", _close_help)
        FlatButton(btns, "Open the API keys page", kind="primary",
                   command=lambda: open_url(
                       "https://console.anthropic.com/settings/keys")).pack(side="left")
        FlatButton(btns, "Close", kind="subtle",
                   command=_close_help).pack(side="left", padx=(8, 0))

    def _clear_all(self):
        # Background workers started at launch (catalog sync at +1.5s, silent
        # profile refresh at +2.6s) would write the catalog and the profile
        # link straight back after the wipe. Refuse while any of them is in
        # flight rather than pretending to have erased everything.
        busy = [n for n, flag in (
            ("a search", getattr(self, "_search_running", False)),
            ("a hunt", getattr(self, "_wishlist_hunt_running", False)),
            ("the catalog update", getattr(self, "_sync_running", False)),
            ("the profile import", getattr(self, "_profile_running", False)),
            ("the owner scan", getattr(self, "_owners_loading", False)),
        ) if flag]
        if busy:
            messagebox.showinfo(
                "Lock Hunter",
                "Can't clear yet — " + " and ".join(busy) + " is still "
                "running, and it would write data back straight afterwards."
                "\n\nWait for it to finish (a few seconds after launch), "
                "then try again.")
            return
        # First confirmation
        if not messagebox.askyesno(
                "Clear all?",
                "This will completely reset Lock Hunter:\n\n"
                "•  Delete the local lock database (all locks + search results)\n"
                "•  Delete the activity log\n"
                "•  Remove your saved LPU profile link and imported "
                "collection\n"
                "•  Remove your saved Claude API key\n\n"
                "Do you want to continue?"):
            return
        # Second confirmation
        if not messagebox.askyesno(
                "Are you absolutely sure?",
                "This cannot be undone. Everything above will be permanently "
                "erased and you'll need to reconnect your profile (and "
                "re-enter your Claude API key if you use AI search).\n\n"
                "Click Yes to clear everything, or No to cancel."):
            return
        errors = []
        # 1) empty the database tables
        try:
            conn = db()
            # listing_history was missing here, so "Times seen", "Typical
            # price" and every deal flag survived a reset that promised a
            # clean slate.
            # hidden_listings and scrub_listings were the two still missing.
            # Both the results view and the Excel export filter on
            # "url NOT IN (SELECT url FROM hidden_listings)", so a listing
            # dismissed months ago kept being filtered out of fresh searches
            # after a reset that promised a clean slate — and it looks exactly
            # like "the search found nothing". Same class of bug as the
            # listing_history one noted above; same fix.
            for tbl in ("locks", "my_collection", "listings", "searches",
                        "site_health", "priority_locks", "custom_locks",
                        "listing_history", "hidden_listings",
                        "scrub_listings"):
                try:
                    conn.execute(f"DELETE FROM {tbl}")
                except sqlite3.OperationalError:
                    pass          # table not created yet on this install
            self._broken_cache = None      # forget any red-site colouring
            self._priority_names = None
            conn.commit()
            try:
                conn.execute("VACUUM")     # actually give the disk space back
            except sqlite3.Error:
                pass
            conn.close()
        except Exception as ex:
            errors.append(f"database: {ex}")
        # 2) delete the log file
        try:
            if os.path.exists(LOG_PATH):
                os.remove(LOG_PATH)
        except Exception as ex:
            errors.append(f"log: {ex}")
        # 2b) delete the wishlist "already seen" baseline. Otherwise a full
        # reset would silently keep it, and the first "New Wishlist Search"
        # after re-importing a profile would diff against pre-reset data and
        # hide currently-listed wishlist locks as "already seen" — contrary to
        # this dialog's promise of a clean slate.
        try:
            if os.path.exists(_wl_seen_path()):
                os.remove(_wl_seen_path())
            self._wl_baseline = set()
        except Exception as ex:
            errors.append(f"wishlist baseline: {ex}")
        # 2c) the other on-disk leftovers a "complete reset" has to include:
        # the scraped roster of other collectors, the Bazaar baseline, the
        # crash log, and the thumbnail cache.
        for label, path in (
                ("owners cache", _owners_cache_path()),
                ("Bazaar baseline", os.path.join(APP_DIR, "bazaar_seen.json")),
                ("crash log", CRASH_LOG_PATH)):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception as ex:
                errors.append(f"{label}: {ex}")
        try:
            if os.path.isdir(IMG_DIR):
                for fn in os.listdir(IMG_DIR):
                    try:
                        os.remove(os.path.join(IMG_DIR, fn))
                    except OSError:
                        pass
        except Exception as ex:
            errors.append(f"image cache: {ex}")
        # 3) clear the saved profile + API key from config. Keep ONLY the
        # window geometry — everything else is user data or a stale marker.
        try:
            keep = {k: self.cfg[k] for k in
                    ("win_geometry", "win_zoomed") if k in self.cfg}
            self.cfg.clear()
            self.cfg.update(keep)
            save_cfg(self.cfg)
            _set_shipto_country("")
            if hasattr(self, "country_var"):
                self.country_var.set("(not set)")
        except Exception as ex:
            errors.append(f"settings: {ex}")
        # 4) reset in-memory state + UI
        try:
            self.key_var.set("")
            self.profile_var.set("")
            self.lock_var.set("")
            self._reload_lock_names()
            self._refresh_table()
            if hasattr(self, "locks_tree"):
                self._refresh_locks_table()
            if hasattr(self, "coll_belts"):
                self._refresh_collection_tab()
        except Exception as ex:
            errors.append(f"ui: {ex}")

        if errors:
            messagebox.showerror(
                "Cleared with issues",
                "Some items couldn't be cleared:\n\n" + "\n".join(errors))
        else:
            self.status.set("Cleared everything — database, log, profile "
                            "and Claude API key.")
            messagebox.showinfo(
                "Cleared",
                "Everything has been reset. Click 'Update LPU catalog' to "
                "reload the locks, then connect your LPU profile again "
                "(Locks tab → Update profile) and, if you use AI search, "
                "re-enter your Claude API key.")

    def _fit_status_text(self):
        """Trim the status line to the width it actually has. Tk labels do not
        elide, so a 200-character message simply grew the label and shoved the
        Export / Help / Check-for-updates links off the window — and those
        links are the only way to reach those features."""
        lbl = getattr(self, "status_label", None)
        if lbl is None:
            return
        try:
            avail = lbl.winfo_width()
            if avail <= 1:
                return
            full = self.status.get()
            font = tkfont.Font(font=lbl.cget("font"))
            if font.measure(full) <= avail - 28:
                if lbl.cget("text") != full:
                    lbl.config(text=full)
                return
            lo, hi = 0, len(full)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if font.measure(full[:mid] + " …") <= avail - 28:
                    lo = mid
                else:
                    hi = mid - 1
            lbl.config(text=full[:lo].rstrip() + " …")
        except Exception:
            pass

    def _show_scan_overlay(self, on):
        if not hasattr(self, "scan_overlay"):
            return
        try:
            if on:
                self.scan_overlay.place(relx=0.5, rely=0.5, anchor="center")
                self.scan_overlay.lift()
            else:
                self.scan_overlay.place_forget()
        except Exception:
            pass

    def _start_search(self):
        # Every search path funnels through here — the button, Enter, the
        # Locks-tab right-click, the Hunt-next double-click. They ALL have to
        # respect the one-writer rule: `listings` is cleared and rewritten by
        # whoever runs, so a second search on top of a hunt (or of another
        # search) silently deletes results the user is still looking at.
        if getattr(self, "_wishlist_hunt_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A hunt is already running — it would lose its results if a "
                "new search started now.\n\nCancel the hunt first (the button "
                "on the Locks tab), or wait for it to finish.")
            return
        if getattr(self, "_search_running", False):
            messagebox.showinfo(
                "Lock Hunter",
                "A search is already running. Wait for it to finish — its "
                "results would be thrown away if a second one started now.")
            return
        lock_name = self.lock_var.get().strip()
        if not lock_name:
            messagebox.showwarning("Lock Hunter", "Enter or pick a lock name.")
            return
        if self.ai_var.get() and not self.key_var.get().strip():
            messagebox.showwarning(
                "Lock Hunter",
                "Enter your Claude API key first — or untick 'Use AI web "
                "search' for a free eBay + Bazaar search.")
            return
        self._search_running = True
        self.search_btn.config(state="disabled")
        # clear the old results from view and show the scanning message
        self._refresh_table()
        if hasattr(self, "scan_overlay"):
            self.scan_overlay.config(
                text="Extended scan in progress… (this can take a minute)")
        self._show_scan_overlay(True)
        # Also fan this lock's walled sites out to the browser extension. This
        # bumps the search generation and is a no-op unless the extension is
        # ticked AND connected — the fallback is simply: nothing changes.
        # The start stamp is taken BEFORE the hand-over: rows the extension
        # posts for this search carry a found_at at or after it, and the
        # worker's end-of-search swap keeps everything from this stamp on
        # (v7.0.2 — earlier the swap deleted them, see _worker).
        self._search_started_at = datetime.datetime.now().isoformat(
            timespec="seconds")
        self._dispatch_walled([lock_name])
        belt = self.belt_filter_var.get()
        belt = "" if belt == "All belts" else belt
        sales_map = {"Auction / secondhand": "Auction",
                     "Website sales": "Website", "Both": "Both"}
        # Condition is always "Both" (the New/Used selector was removed in
        # 4.5.4) — the plumbing still carries it so the AI prompt and the
        # searches log keep their shape.
        # Facebook is opt-in AND rate-limited (see _fb_gate_for_search).
        use_fb = self._fb_gate_for_search()
        args = (self.key_var.get().strip(), lock_name,
                "Both", self.pickup_var.get(), self.bazaar_var.get(),
                self.deep_var.get(), belt,
                sales_map.get(self.sales_var.get(), "Both"),
                self.ai_var.get(), use_fb)
        try:
            threading.Thread(target=self._worker, args=args, daemon=True).start()
        except Exception as ex:
            # never strand the one-writer flag if the thread can't start
            self._search_running = False
            self.search_btn.config(state="normal")
            self._show_scan_overlay(False)
            messagebox.showerror("Lock Hunter", f"Couldn't start the search: {ex}")

    def _kick_shipto_probe(self):
        """Start (once) the background job that opens each not-yet-checked eBay
        listing and records whether it ships to the user's country. Guarded so
        toggling the checkbox rapidly can't launch overlapping probes."""
        if not _SHIPTO["name"]:
            return
        if getattr(self, "_shipto_probing", False):
            return
        self._shipto_probing = True
        threading.Thread(target=self._shipto_probe_worker, daemon=True).start()

    def _shipto_probe_worker(self):
        """Open each eBay listing that has no ship-to verdict yet (capped for
        politeness), read its "Ships to" section, and STORE the verdict on the
        row ('yes'/'no'/'unknown'). Non-destructive: nothing is deleted, so the
        display filter can be toggled on and off freely. Undeterminable pages
        are recorded 'unknown' and are never hidden."""
        try:
            country = _SHIPTO["name"]
            sess = None
            n_yes = n_no = n_unk = done = 0
            SAFETY_CAP = 400          # never probe more than this in one drain
            # Drain in polite batches until no eBay row is left unclassified.
            # Looping (rather than one 40-row shot) means rows added by a
            # search that finished WHILE this probe was running still get
            # classified in the same run — no need for the user to re-toggle.
            while done < SAFETY_CAP:
                conn = db()
                try:
                    rows = list(conn.execute(
                        "SELECT url FROM listings WHERE site LIKE 'eBay%'"
                        " AND url IS NOT NULL AND url<>''"
                        " AND (shipto IS NULL OR shipto='')"
                        " LIMIT 40"))
                finally:
                    conn.close()
                urls = [r[0] for r in rows]
                if not urls:
                    break
                if sess is None:
                    self.q.put(("status", log(
                        f"Ship-to check: opening eBay listing(s) "
                        f"(do they ship to {country}?)…")))
                    sess, _tls = _ebay_session()
                for url in urls:
                    dom = urllib.parse.urlparse(url).netloc or "www.ebay.com"
                    verdict = None
                    try:
                        st, text = _ebay_get(sess, url, dom)
                        if st == 200 and text:
                            verdict = _ebay_ships_to(text)
                    except Exception:
                        verdict = None
                    val = "yes" if verdict is True else (
                        "no" if verdict is False else "unknown")
                    if val == "yes":
                        n_yes += 1
                    elif val == "no":
                        n_no += 1
                    else:
                        n_unk += 1
                    try:
                        c2 = db()
                        c2.execute("UPDATE listings SET shipto=? WHERE url=?",
                                   (val, url))
                        c2.commit()
                        c2.close()
                    except sqlite3.Error:
                        pass
                    done += 1
                    if done % 8 == 0:
                        self.q.put(("status", log(
                            f"  ship-to check: {done} listing(s) so far…")))
                    if done >= SAFETY_CAP:
                        break
                    time.sleep(0.35)
                # refresh as each batch lands so hidden rows disappear promptly
                self.q.put(("shipto_done", None))
            if done:
                self.q.put(("status", log(
                    f"Ship-to {country}: {n_no} won't ship here (hidden), "
                    f"{n_yes} confirmed, {n_unk} undetermined (kept).")))
        except Exception as ex:
            self.q.put(("status", log(f"Ship-to check failed: {ex}")))
        finally:
            self._shipto_probing = False
            self.q.put(("shipto_done", None))

    def _worker(self, key, lock_name, cond, excl, bazaar, deep=False, belt="",
                sales="Both", use_ai=True, use_fb=False):
        # the same second-resolution local ISO stamp _insert_listing_row
        # writes into found_at; taken in _start_search before the walled
        # hand-over so the swap below can tell this search's rows apart
        started = getattr(self, "_search_started_at", None) or \
            datetime.datetime.now().isoformat(timespec="seconds")
        conn = None
        sid = None
        ai_failed = False
        probed = {}       # {site: listings found} incl. zeros — site health
        attempts = {}     # {site: locks it was asked about}
        try:
            conn = db()
            # A new search replaces ALL previous results — but NOT yet. The
            # clear happens in the same transaction as the insert, at the very
            # end, so a failed/abandoned scan (or closing the window mid-sweep,
            # which hard-exits) leaves the previous results intact instead of
            # an empty table.
            cur = conn.execute(
                "INSERT INTO searches(lock_name,condition,exclude_pickup,results,started_at,status)"
                " VALUES(?,?,?,?,?,?)",
                (lock_name, cond, int(excl), 0, started, "running"))
            sid = cur.lastrowid
            conn.commit()
            self.q.put(("status", log(
                f"Search started: {lock_name} [{cond}] sales={sales} "
                f"excl_pickup={excl} bazaar={bazaar} extended={deep} "
                f"ai={use_ai}")))
            results = []
            # Expand the catalog name into every query to run: the name as
            # written, each slash-separated lock, and a broadened variant of
            # each (pin-count descriptors and numeric codes stripped) — so
            # e.g. "Dejo 7 pin" also searches "Dejo". See _search_terms.
            components = _search_terms(lock_name)
            if len(components) > 1:
                self.q.put(("status", log(
                    f"Expanding “{lock_name}” into {len(components)} "
                    f"searches: {', '.join(components)}")))
            bazaar_direct = None
            if bazaar:
                bazaar_direct = search_bazaar_direct(
                    lock_name, lambda s: self.q.put(("status", s)), belt=belt)
                if bazaar_direct is not None:
                    results.extend(bazaar_direct)
                    self.q.put(("status", log(
                        f"Lock Bazaar direct feed: {len(bazaar_direct)} match(es)")))
                else:
                    self.q.put(("status", log(
                        "Lock Bazaar feed unreachable; Claude will search it instead")))
            # Phase OVERLAP: the eBay lookups (API + direct page probe) and the
            # optional AI search are network work independent of the big
            # marketplace sweep, so they're launched in the background FIRST
            # and collected after the sweep — wall time becomes
            # max(sweep, eBay, AI) instead of their sum. Results are assembled
            # in the exact order of the old sequential flow (and the DB
            # de-dupes by url), so the OUTPUT is unchanged — only sooner.
            cb = lambda s: self.q.put(("status", s))
            comp_meta = [(comp, _origin_for_lock(comp),
                          "" if len(components) == 1 else f"[{comp}] ")
                         for comp in components]
            # eBay markets + direct domains run concurrently here; give them
            # enough workers to all overlap (I/O-bound, so extra threads just
            # wait on the network). No result change — same requests, sooner.
            phase_pool = concurrent.futures.ThreadPoolExecutor(max_workers=12)
            try:
                ebay_futs = []      # (log label, tag, future) in submit order
                for comp, comp_origin, tag in comp_meta:
                    # eBay Browse API (official) first when in scope —
                    # reliable, all marketplaces via one keyset. Merges with
                    # the scrape via dedupe. Inert unless credentials are set.
                    if sales in ("Auction", "Both") and ebay_api_enabled():
                        ebay_futs.append(("eBay API", tag, phase_pool.submit(
                            search_ebay_api, comp, cb,
                            deep=deep, origin=comp_origin)))
                    # Direct eBay probe: eBay's own search pages (origin
                    # domain first) so live listings surface even when search
                    # engines haven't indexed them. Skipped for New-only.
                    if sales in ("Auction", "Both"):
                        ebay_futs.append(("Direct eBay probe", tag,
                                          phase_pool.submit(
                                              search_ebay_direct, comp, cb,
                                              deep=deep, origin=comp_origin)))
                ai_futs = []
                if use_ai:
                    ai_bazaar = bazaar and bazaar_direct is None
                    # give the AI the component names too so it searches each
                    for comp, _o, _t in comp_meta:
                        ai_futs.append(phase_pool.submit(
                            call_claude, key,
                            build_prompt(comp, cond, excl,
                                         include_bazaar=ai_bazaar,
                                         deep=deep, sales=sales),
                            cb, deep=deep))
                        ai_bazaar = False   # only ask about the Bazaar once
                else:
                    self.q.put(("status", log(
                        "AI search skipped — free mode (eBay probe + Bazaar "
                        "only, no API credits used).")))
                # The no-key marketplace sweep runs on THIS thread, fully
                # overlapping the background phases above. Like the eBay
                # probes it only applies to Auction/secondhand scope —
                # "Website sales"-only searches skip it (same as before).
                extra_by_comp = {}
                if sales in ("Auction", "Both"):
                    for _ci, (comp, comp_origin, tag) in enumerate(comp_meta):
                        # Extra no-key probes: Catawiki, Leboncoin, Kleinanzeigen…
                        # attempts on the first component only (see the hunt
                        # worker) so an attempt means one LOCK, not one query.
                        try:
                            extra = run_extra_marketplace_probes(
                                comp, cb, origin=comp_origin, deep=deep,
                                probed=probed,
                                attempts=(attempts if _ci == 0 else None))
                            if extra:
                                extra_by_comp[comp] = extra
                                self.q.put(("status", log(
                                    f"{tag}Extra marketplace probes: "
                                    f"{len(extra)} candidate(s)")))
                        except Exception as ex:
                            self.q.put(("status", log(
                                f"marketplace probe error: {ex}")))
                # Collect eBay futures (old wording + old per-phase isolation).
                ebay_got = {}
                for label, tag, fut in ebay_futs:
                    try:
                        got = fut.result() or []
                        if got:
                            ebay_got.setdefault((tag, label), []).extend(got)
                            self.q.put(("status", log(
                                f"{tag}{label}: {len(got)} candidate(s)")))
                    except Exception as ex:
                        err = ("eBay API error" if label == "eBay API"
                               else "eBay probe error")
                        self.q.put(("status", log(f"{err}: {ex}")))
                # Assemble in the historical order: per component eBay API,
                # direct eBay, then that component's sweep results…
                for comp, comp_origin, tag in comp_meta:
                    results.extend(ebay_got.get((tag, "eBay API"), []))
                    results.extend(ebay_got.get((tag, "Direct eBay probe"), []))
                    results.extend(extra_by_comp.get(comp, []))
                # eBay counts toward site health too (it is the single biggest
                # source, and its markup changes like anyone else's)
                if ebay_futs:
                    _eb = sum(len(v) for v in ebay_got.values())
                    probed["eBay"] = probed.get("eBay", 0) + _eb
                    attempts["eBay"] = attempts.get("eBay", 0) + 1
                # …then the AI results, in component order. v7.0.2 (A7):
                # an AI failure — bad/expired key, 429/529, the 300 s
                # timeout, an unparseable answer — is reported and the free
                # sweep's results are KEPT. Until v7.0.1 it propagated and
                # the whole search was marked failed, throwing away a
                # minute of eBay + marketplace results with it.
                for fut in ai_futs:
                    try:
                        got = fut.result() or []
                    except Exception as ex:
                        ai_failed = True
                        self.q.put(("status", log(
                            f"AI search error (free results kept): {ex}")))
                        continue
                    # only listing objects can be verified/stored; anything
                    # else the model put in the array is dropped here too
                    results.extend(it for it in got if isinstance(it, dict))
            finally:
                phase_pool.shutdown(wait=False)
            # Facebook Marketplace: opt-in, SINGLE-LOCK only. Runs ONCE on the
            # original lock name (never per split-variant), sequential and
            # throttled inside the probe. Its results are marked preverified,
            # so verify_listings won't re-fetch them into a login wall.
            if use_fb:
                try:
                    fb = search_facebook_marketplace(lock_name, cb)
                    if fb:
                        results.extend(fb)
                        self.q.put(("status", log(
                            f"Facebook Marketplace: {len(fb)} candidate(s)")))
                except Exception as ex:
                    self.q.put(("status", log(
                        f"Facebook Marketplace error: {ex}")))
            # Verify each listing URL is live (drops 404/403/ended-eBay etc).
            before = len(results)
            # NOTE: the ship-to check is NO LONGER a destructive pre-scan step.
            # It now runs on demand as a reversible DISPLAY filter (the "ships
            # to me" checkbox on the results strip): toggling it probes eBay
            # rows, stores a per-listing verdict, and hides only the ones that
            # definitively don't ship here — so it can be turned on/off after a
            # scan without re-searching. The eBay Browse API deliveryCountry
            # filter (applied earlier when a country is set) still pre-narrows
            # the API path for free.
            results = verify_listings(
                results, lambda s: self.q.put(("status", s)))
            if before != len(results):
                self.q.put(("status", log(
                    f"Verification removed {before - len(results)} dead/ended "
                    f"listing(s); {len(results)} live.")))
            kept = 0
            skipped = 0
            # ONE transaction: swap the old results for the new ones. Either
            # the user ends up with this search's results or with the ones
            # they already had — never with an empty table. Only rows OLDER
            # than this search go: the walled-site rows the Chrome extension
            # posted for THIS search (_bridge_results inserts them as they
            # arrive, usually before the sweep is done) carry found_at >=
            # started and stay. Until v7.0.1 an unconditional DELETE wiped
            # them at "Search done".
            conn.execute("DELETE FROM listings WHERE COALESCE(found_at,'') < ?",
                         (started,))
            for it in results:
                # Pickup/meetup-only rows (shipping='no') are STORED now — the
                # "Exclude pickup / meetup-only" box hides them at display time
                # (_refresh_table), so it's a reversible post-scan toggle.
                try:
                    if _insert_listing_row(conn, lock_name, it):
                        kept += 1
                    else:
                        skipped += 1
                except sqlite3.Error as e:
                    log(f"Could not store a listing for {lock_name}: {e}")
            _prune_listing_history(conn)
            conn.execute("UPDATE searches SET results=?, finished_at=?, status=? WHERE id=?",
                         (kept, datetime.datetime.now().isoformat(timespec="seconds"),
                          "ok (AI failed)" if ai_failed else "ok", sid))
            conn.commit()
            self.q.put(("status", log(
                f"Search done: {lock_name} -> {kept} listing(s) stored"
                + (f", {skipped} duplicate/unusable" if skipped else "")
                + (" (AI search failed — free results only)" if ai_failed else ""))))
        except Exception as ex:
            # Best-effort: mark the search row as errored (if we got that far).
            if conn is not None and sid is not None:
                try:
                    conn.execute("UPDATE searches SET status=? WHERE id=?",
                                 (f"error: {ex}", sid))
                    conn.commit()
                except sqlite3.Error:
                    pass
            self.q.put(("status", log(f"Search FAILED: {ex}")))
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            # Fold this search into the per-site health counters (see
            # record_site_health). Wrapped so a health hiccup can never stop
            # the UI being restored below.
            try:
                # one lock: wins are recorded, blanks are NOT held against
                # anyone (see record_site_health)
                record_site_health(probed, attempts, locks_searched=1)
            except Exception:
                pass
            # ALWAYS re-enable the search button and clear the overlay, even if
            # the DB setup above threw — otherwise the UI would lock up.
            self.q.put(("done", None))

    # ---- event pump
    def _poll(self):
        try:
            self._poll_once()
        finally:
            # ALWAYS reschedule. If a queue handler raised, the exception is
            # reported by Tk's report_callback_exception, but the pump must
            # keep running or every future background result would be stranded
            # (buttons stuck disabled, overlays never clearing) until restart.
            self.after(150, self._poll)

    def _poll_once(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "status":
                    self.status.set(payload)
                elif kind == "done":
                    self._search_running = False
                    self.search_btn.config(state="normal")
                    self._show_scan_overlay(False)
                    self._refresh_table()
                    self._warn_broken_sites()
                    # If the "ships to me" filter is on, classify the fresh
                    # eBay rows now so the filter reflects this search too.
                    if (getattr(self, "shipto_var", None) is not None
                            and self.shipto_var.get() and _SHIPTO["name"]):
                        self._kick_shipto_probe()
                elif kind == "shipto_done":
                    self._refresh_table()
                elif kind == "scanmsg":
                    if hasattr(self, "scan_overlay"):
                        self.scan_overlay.config(text=payload)
                elif kind == "refresh_table":
                    # a 250-lock hunt posts one of these per lock; coalesce
                    self._debounced_refresh_table(400)
                elif kind == "wishlist_hunt_done":
                    self._show_scan_overlay(False)
                    self._refresh_table()
                    self._sync_hunt_wishlist_button()
                    self._sync_batch_hunt_button()
                    self._warn_broken_sites()
                elif kind == "sync_reset":
                    self.sync_btn.config(text="Update LPU catalog")
                elif kind == "profile_reset":
                    self.profile_btn.config(text="Update profile")
                elif kind == "sync_done":
                    self._priority_names = None
                    self.sync_btn.config(state="normal")
                    self._reload_lock_names()
                    if hasattr(self, "locks_tree"):
                        self._refresh_locks_table()
                    if hasattr(self, "coll_belts"):
                        self._refresh_collection_tab()
                    # a catalog sync can rename locks — repaint the results so
                    # the blue priority rows aren't left stale
                    if hasattr(self, "tree"):
                        self._refresh_table()
                elif kind == "profile_done":
                    self._priority_names = None
                    self.profile_btn.config(state="normal")
                    self._reload_lock_names()
                    if hasattr(self, "locks_tree"):
                        self._refresh_locks_table()
                    if hasattr(self, "coll_belts"):
                        self._refresh_collection_tab()
                    if hasattr(self, "tree"):
                        self._refresh_table()
                elif kind == "compare_results":
                    who, their_total, their_wish_total, rows = payload
                    self._compare_running = False
                    self.compare_btn.config(state="normal")
                    self.compare_btn.config(text="Compare")
                    self._populate_compare(who, their_total,
                                           their_wish_total, rows)
                    self.status.set(
                        f"Compared {who}'s collection \u2014 {len(rows)} "
                        f"match(es) on your wishlist.")
                elif kind == "compare_error":
                    self._compare_running = False
                    self.compare_btn.config(state="normal")
                    self.compare_btn.config(text="Compare")
                    title, body = payload
                    self.status.set(title)
                    messagebox.showerror(title, body)

                elif kind == "owners_loaded":
                    owners, oq = payload
                    self._owners_loading = False
                    self._owners_cache = owners
                    self._owners_loaded_at = datetime.datetime.now()
                    try:
                        save_owners_cache(owners)
                    except Exception:
                        pass
                    self.owners_btn.config(state="normal")
                    self.owners_btn.config(text="Search owners")
                    self.owners_refresh_btn.config(state="normal")
                    self.wishtop_btn.config(state="normal",
                                            text="Top wishlist owners")
                    self.status.set(f"Loaded {len(owners)} collections.")
                    mode = getattr(self, "_owners_load_mode", "search")
                    self._owners_load_mode = "search"
                    if mode == "wishtop":
                        self._show_wishlist_top_owners()
                    else:
                        lid = getattr(self, "_pending_owner_lock_id", None)
                        if oq or lid:
                            self.status.set(
                                f"Loaded {len(owners)} collections. "
                                "Searching\u2026")
                            self._run_owner_search(oq, lock_id=lid)
                elif kind == "owners_error":
                    self._owners_loading = False
                    self.owners_btn.config(state="normal")
                    self.owners_btn.config(text="Search owners")
                    self.owners_refresh_btn.config(state="normal")
                    self.wishtop_btn.config(state="normal",
                                            text="Top wishlist owners")
                    self._owners_load_mode = "search"
                    title, body = payload
                    self.status.set(title)
                    messagebox.showerror(title, body)
                elif kind == "owners_rerun":
                    rq, rlid = payload
                    if getattr(self, "_owners_cache", None):
                        self._run_owner_search(rq, lock_id=rlid,
                                               bazaar_retry=False)
                elif kind == "bazaar_top_rerun":
                    self._show_bazaar_top_sellers(bazaar_retry=False)

                elif kind == "bazaar_news":
                    lines = payload
                    n = len(lines)
                    shown = lines[:8]
                    body = "\n".join("\u2022 " + b for b in shown)
                    if n > len(shown):
                        body += f"\n\u2026and {n - len(shown)} more."
                    self.status.set(
                        f"{n} wishlist lock listing(s) are NEW on the LPU "
                        f"Lock Bazaar.")
                    messagebox.showinfo(
                        "New on the LPU Lock Bazaar",
                        f"Since you last opened Lock Hunter, {n} new Bazaar "
                        f"listing(s) match your wishlist:\n\n{body}\n\n"
                        "Open the lock in Lock Hunter and use the "
                        "\u201cOpen Lock Bazaar\u201d button to see them.")
                elif kind == "popup_info":
                    title, body = payload
                    messagebox.showinfo(title, body)
                elif kind == "update_available":
                    latest = payload
                    self.status.set(f"Update available: v{latest}")
                    if messagebox.askyesno(
                            "Update available",
                            f"A newer version is available: v{latest}\n"
                            f"(You have v{VERSION}.)\n\n"
                            "Open the download page now?"):
                        open_url(GITHUB_RELEASES_PAGE)
                elif kind == "popup_error":
                    title, body = payload
                    messagebox.showerror(title, body)
                elif kind == "profile_rerun":
                    # v6.2.11: an import requested while another was running
                    self._start_profile_import()
                elif kind == "profile_loaded":
                    # v8.0.4: when a NAME was typed, the box still shows it and
                    # cfg was saved in the worker — put the canonical link back
                    # in the box so it matches what actually loaded.
                    if payload:
                        try:
                            self.profile_var.set(payload)
                        except Exception:
                            pass
                    # v7.0.1: the Settings… "LPU profile" label, if it is
                    # showing, now says the collection is really loaded
                    lbl = getattr(self, "_lpu_link_lbl", None)
                    if lbl is not None:
                        try:
                            lbl.config(text=self._lpu_link_status())
                        except tk.TclError:
                            pass
                elif kind == "lpu_access_refused":
                    # v6.2.11 (review B5) / v7.0.1: the silent startup refresh
                    # found LPU's profile service refusing Lock Hunter's own
                    # token. Once per session, say so plainly instead of
                    # leaving the collection silently frozen until noticed.
                    if not getattr(self, "_lpu_key_warned", False):
                        self._lpu_key_warned = True
                        messagebox.showerror(
                            "LPU profile service refused",
                            f"{payload}\n\nYour locally saved collection is "
                            f"untouched; it just can't refresh until this is "
                            f"sorted out.")
                elif kind == "thumb":
                    tname, img = payload
                    # ignore images that arrived late for a lock we left
                    if tname != self.lock_var.get().strip():
                        continue
                    if img is None:
                        self._thumb_ref = None
                        self.thumb_label.config(image="", text="no image")
                    else:
                        self._thumb_ref = ImageTk.PhotoImage(img)
                        self.thumb_label.config(image=self._thumb_ref, text="")
                elif kind == "locks_thumb":
                    tname, img = payload
                    # only apply if it's still the selected lock on the Locks tab
                    if tname != getattr(self, "_locks_thumb_current", ""):
                        continue
                    if img is None:
                        self._locks_thumb_ref = None
                        self.locks_thumb_label.config(image="", text="no image")
                    else:
                        self._locks_thumb_ref = ImageTk.PhotoImage(img)
                        self.locks_thumb_label.config(image=self._locks_thumb_ref,
                                                      text="")
                elif kind == "usd_rates":
                    # Record failure so _refresh_table's automatic
                    # _ensure_rates_async() call won't re-trigger a fetch and
                    # loop; user actions clear this via force=True.
                    self._rates_failed = not bool(payload)
                    if payload:
                        self.status.set("Exchange rates loaded.")
                    else:
                        self.status.set("Couldn't fetch exchange rates — "
                                        "USD estimates unavailable.")
                    self._refresh_table()
                elif kind == "bazaar_state":
                    checked_name, state = payload
                    # only act if the user is still on the same lock
                    if checked_name == self.lock_var.get().strip():
                        if state is True:
                            # confirmed entries in the bazaar for this lock ->
                            # clickable, light-blue.
                            self.bazaar_btn.set_highlight(self.C_BAZAAR)
                        elif state is False:
                            # feed read, no entries for this lock -> grey out.
                            self.bazaar_btn.set_enabled(False)
                        else:
                            # state is None: couldn't read the feed at all.
                            # Enable anyway so a momentary network hiccup doesn't
                            # hide a lock that may well be on the bazaar (the
                            # deep-link search still works).
                            self.bazaar_btn.set_highlight(self.C_BAZAAR)
        except queue.Empty:
            pass

    def _clear_results(self):
        # Wipe all stored search results (the listings table) and refresh.
        if not messagebox.askyesno(
                "Clear results?",
                "Remove all search results currently listed?\n\n"
                "(This clears the results table only — your lock catalog and "
                "owned/wishlist collection are not affected.)"):
            return
        try:
            conn = db()
            conn.execute("DELETE FROM listings")
            conn.commit()
            conn.close()
        except Exception as ex:
            messagebox.showerror("Lock Hunter", f"Could not clear results:\n{ex}")
            return
        self._refresh_table()
        self.status.set("Search results cleared.")

    def _usd_toggled(self):
        """USD checkbox: fetch rates in the background on first enable, then
        redraw. If rates can't be fetched, prices simply show without estimates."""
        self.cfg["show_usd"] = bool(self.usd_var.get())
        save_cfg(self.cfg)
        if self.usd_var.get() and not _rates_cache["rates"]:
            self.status.set("Fetching exchange rates…")
            self._ensure_rates_async(force=True)
            return
        self._refresh_table()

    def _ensure_rates_async(self, force=False):
        """Load USD exchange rates in the background if not already cached; when
        they arrive the poll loop calls _refresh_table (via the 'usd_rates'
        message). No-op if rates are present or a load is already in flight.
        Used by the price filter and the deal-score feature, which both need a
        USD-normalized price even when the 'Show USD estimate' box is off.

        If a prior fetch FAILED, this does NOT auto-retry — otherwise, with a
        price bound set and the network down, the fail→refresh→fetch→fail cycle
        would thrash forever. User actions (typing a price, toggling USD) pass
        force=True to clear that flag and try again."""
        if force:
            self._rates_failed = False
        if _rates_cache.get("rates"):
            return
        if getattr(self, "_rates_loading", False):
            return
        if getattr(self, "_rates_failed", False):
            return
        self._rates_loading = True

        def _w():
            try:
                ok = bool(_usd_rates())
            except Exception:
                ok = False
            self._rates_loading = False
            self.q.put(("usd_rates", ok))
        threading.Thread(target=_w, daemon=True).start()

    def _on_price_filter_changed(self):
        """A price bound was typed: make sure rates are loading (they refresh
        the table when they arrive) and refresh now so an already-loaded rate
        table filters immediately. force=True so a previously-failed fetch is
        retried on this explicit user action."""
        self._ensure_rates_async(force=True)
        self._refresh_table()

    def _sort_by(self, col):
        """Cycle a column's sort: ascending → descending → default order."""
        if self._sort_col != col:
            self._sort_col, self._sort_rev = col, False
        elif not self._sort_rev:
            self._sort_rev = True
        else:
            self._sort_col, self._sort_rev = None, False
        for c, base in self._res_heads.items():
            mark = ""
            if c == self._sort_col:
                mark = "  ▼" if self._sort_rev else "  ▲"
            self.tree.heading(c, text=base + mark)
        # remember the choice across launches (state is written eagerly —
        # there is no clean-close hook to save it in)
        self.cfg["results_sort_col"] = self._sort_col
        self.cfg["results_sort_rev"] = bool(self._sort_rev)
        save_cfg(self.cfg)
        self._refresh_table()

    def _export_search_xlsx(self):
        """Export the current Search results to an Excel file with columns:
        Lock name, Rarity (stars), Title, Price, Price (USD), Site, Seller
        (the LPU Bazaar username, where the source knows it), and a clickable
        hyperlink. Honors the SAME filters that shape the on-screen table — the
        name filter plus the three display toggles (ships-to, exclude pickup,
        lock results only) — so the export matches exactly what you see."""
        # Pull the same rows the results table shows (same WHERE clauses as
        # _refresh_table, so hidden rows are not exported).
        qy = ("SELECT lock_name,title,price,currency,site,url,seller,shipping,"
              "shipto,image_url FROM listings WHERE 1=1")
        # match the results view: "Never show again" listings stay out
        qy += " AND url NOT IN (SELECT url FROM hidden_listings)"
        params = []
        f = self.filter_var.get().strip()
        if f:
            qy += " AND lock_name LIKE ?"; params.append(f"%{f}%")
        if (getattr(self, "shipto_var", None) is not None
                and self.shipto_var.get() and _SHIPTO["name"]):
            qy += " AND NOT (site LIKE 'eBay%' AND COALESCE(shipto,'')='no')"
        if getattr(self, "pickup_var", None) is not None and self.pickup_var.get():
            qy += " AND LOWER(COALESCE(shipping,'')) <> 'no'"
        qy += (" ORDER BY (CASE WHEN site='LPU Lock Bazaar' THEN 0 ELSE 1 END),"
               " found_at DESC LIMIT 10000")
        try:
            conn = db()
            rows = list(conn.execute(qy, params))
            # lock name -> rarity stars, same map the results table uses (the
            # rarest variant's count wins when one name exists at several
            # belts; non-catalog searches simply get no stars).
            rarity_by_name = {}
            for nm, cnt in conn.execute(
                    "SELECT name, MIN(owner_count) FROM locks"
                    " WHERE owner_count IS NOT NULL GROUP BY name"):
                if nm:
                    rarity_by_name[_fold(nm)] = cnt
            conn.close()
        except sqlite3.Error as ex:
            messagebox.showerror("Export", f"Couldn't read results: {ex}")
            return
        # "Lock results only" is a Python display filter, so apply it here too
        # (rec: 0=lock_name, 1=title, 4=site) so the export matches the table —
        # including the blank-key exclusion.
        if getattr(self, "lockonly_var", None) is not None and self.lockonly_var.get():
            rows = [
                rec for rec in rows
                if str(rec[4] or "") == "LPU Lock Bazaar"
                or (not _is_key_blank(str(rec[1] or ""))
                    and not _is_parts_only(str(rec[1] or ""))
                    and (_search_has_lock_word(str(rec[0] or ""))
                         or _has_lock_context(
                             _strip_css_junk(str(rec[1] or "")))))
            ]
        # Price-range and site filters, same as the table (rec: 2=price,
        # 3=currency, 4=site), so the export matches exactly what's on screen.
        _pmin = _parse_price_bound(self.price_min_var.get()) \
            if hasattr(self, "price_min_var") else None
        _pmax = _parse_price_bound(self.price_max_var.get()) \
            if hasattr(self, "price_max_var") else None
        _crates = _rates_cache.get("rates")
        if (_pmin is not None or _pmax is not None) and _crates:
            def _keep_price(rec):
                u = _usd_estimate(rec[2], rec[3], _crates)
                if u is None:
                    return True
                if _pmin is not None and u < _pmin:
                    return False
                if _pmax is not None and u > _pmax:
                    return False
                return True
            rows = [r for r in rows if _keep_price(r)]
        _sel_site = (self.site_filter_var.get()
                     if hasattr(self, "site_filter_var") else "All sites")
        if _sel_site and _sel_site != "All sites":
            rows = [r for r in rows if str(r[4] or "") == _sel_site]
        if not rows:
            messagebox.showinfo(
                "Export", "No search results to export yet. Run a search first.")
            return

        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment
        except Exception:
            messagebox.showerror(
                "Export",
                "The Excel export needs the 'openpyxl' library, which isn't "
                "available in this build. Rebuild with the updated "
                "requirements, or let me know and I can switch export to CSV.")
            return

        default_name = "lock_search_" + datetime.datetime.now().strftime(
            "%Y%m%d_%H%M") + ".xlsx"
        path = filedialog.asksaveasfilename(
            title="Export Lock Search",
            defaultextension=".xlsx",
            initialfile=default_name,
            filetypes=[("Excel workbook", "*.xlsx")])
        if not path:
            return   # user cancelled

        # Use current USD rates if the user has them loaded (or fetch-on-demand
        # isn't done here to keep export instant; USD is filled when available).
        rates = _rates_cache.get("rates")

        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Lock Search"
            # "Image" carries the photo URL this app ALREADY scraped during
            # the search — so downstream tools (Lock Lister) never have to
            # re-fetch marketplace pages that bot-wall plain scripts.
            headers = ["Lock name", "Rarity", "Title", "Price", "Price (USD)",
                       "Site", "Seller", "Listing", "Image"]
            ws.append(headers)
            hdr_font = Font(bold=True, color="FFFFFF")
            hdr_fill = PatternFill("solid", fgColor="C58A2E")
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=1, column=c)
                cell.font = hdr_font
                cell.fill = hdr_fill
                cell.alignment = Alignment(vertical="center")
            link_font = Font(color="0563C1", underline="single")

            for rec in rows:
                # rec also carries shipping/shipto at [7],[8] (display-filter
                # WHERE only) and image_url at [9].
                lock_name, title, price, currency, site, url, seller = rec[:7]
                image_url = str(rec[9] or "") if len(rec) > 9 else ""
                price_disp = " ".join(p for p in (str(price or "").strip(),
                                                  str(currency or "").strip())
                                      if p)
                usd_val = None
                if rates:
                    u = _usd_estimate(price, currency, rates)
                    _amt, cur = _parse_price(price, currency)
                    if u is not None and cur:
                        usd_val = round(u, 2)
                fk = _fold(lock_name or "")
                stars = (_rarity_stars(rarity_by_name[fk])
                         if fk in rarity_by_name else "")
                r = ws.max_row + 1
                ws.cell(row=r, column=1, value=_xl_safe(lock_name or ""))
                ws.cell(row=r, column=2, value=stars)
                ws.cell(row=r, column=3, value=_xl_safe(title or ""))
                ws.cell(row=r, column=4, value=_xl_safe(price_disp))
                ws.cell(row=r, column=5,
                        value=(usd_val if usd_val is not None else ""))
                if usd_val is not None:
                    ws.cell(row=r, column=5).number_format = '$#,##0.00'
                ws.cell(row=r, column=6, value=_xl_safe(site or ""))
                ws.cell(row=r, column=7, value=_xl_safe(str(seller or "")))
                # Clickable hyperlink: display the title (or "View listing"),
                # link to the URL — a real hyperlink, not raw text.
                link_cell = ws.cell(row=r, column=8)
                u = str(url or "").strip()
                if u.startswith("http"):
                    link_cell.value = "View listing"
                    link_cell.hyperlink = u
                    link_cell.font = link_font
                else:
                    link_cell.value = u
                ws.cell(row=r, column=9,
                        value=image_url if image_url.startswith("http") else "")

            # Reasonable column widths.
            widths = [26, 10, 46, 16, 13, 16, 18, 18, 40]
            for i, w in enumerate(widths, 1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
            ws.freeze_panes = "A2"
            wb.save(path)
        except Exception as ex:
            messagebox.showerror("Export", f"Couldn't write the file: {ex}")
            return

        n = len(rows)
        note = "" if rates else ("\n\n(Tip: tick 'Show USD estimate' before "
                                 "exporting to fill the Price (USD) column.)")
        if messagebox.askyesno(
                "Export complete",
                f"Exported {n} listing(s) to:\n{path}\n\nOpen the file now?"
                + note):
            # v8.0.3: one opener. The old fallback handed a file:// URL to
            # open_url, which refuses non-http(s) — so on anything without
            # os.startfile this button did nothing at all.
            # And SAY SO when it fails: throwing the answer away is what
            # turned the same problem into a silent one everywhere else.
            if not open_local_file(path):
                messagebox.showwarning(
                    "Export",
                    "The file was saved, but couldn't be opened from here."
                    "\n\nIt is at:\n" + str(path))

    def _refresh_table(self):
        # Reset the tick-tracking set BEFORE clearing rows: deleting selected
        # rows fires <<TreeviewSelect>>, and a clean prev keeps that sync from
        # chasing iids that are about to vanish.
        self._checked_rows = set()   # row iids change each render; start fresh
        for row in self.tree.get_children():
            self.tree.delete(row)
        self._row_urls = {}
        self._row_images = {}
        self._visible_titles = []   # raw titles on screen (for translation)
        # posted_at is appended LAST so rec[0..10] indices used below stay put.
        # v8.0.3: every SQL-side display filter as (label, KEEP-clause,
        # params), built ONCE and used twice — to compose the query, and to
        # count what each one removed. Ferf hit "0 results" under a log line
        # reading "5 listing(s) stored" and had no way to find out which
        # filter ate them; "Never show again" in particular has no control
        # anywhere near this table. A filter that hides rows without saying so
        # is indistinguishable from a search that found nothing.
        _flt = [("\u201cNever show again\u201d",
                 "url NOT IN (SELECT url FROM hidden_listings)", [])]
        f = self.filter_var.get().strip()
        if f:
            _flt.append(("the Filter box", "lock_name LIKE ?", ["%%%s%%" % f]))
        # "Ships to me" display filter: when ticked, hide only eBay rows we've
        # CONFIRMED won't ship to the user's country (shipto='no'). Unknown /
        # unchecked rows and every non-eBay row stay visible — never hide on
        # doubt. Reversible: unticking shows them again with no re-search.
        if (getattr(self, "shipto_var", None) is not None
                and self.shipto_var.get() and _SHIPTO["name"]):
            # COALESCE so a NULL (not-yet-probed) shipto is treated as "keep",
            # not hidden — SQL NULL would otherwise make NOT(...) evaluate NULL
            # and drop the row.
            _flt.append(("\u201conly eBay that ships to me\u201d",
                         "NOT (site LIKE 'eBay%' AND "
                         "COALESCE(shipto,'')='no')", []))
        # "Exclude pickup / meetup-only" display filter: when ticked, hide rows
        # the source marked as local-pickup-only (shipping='no'). Unknown/ships
        # rows stay. Reversible post-scan — the rows are stored either way.
        if getattr(self, "pickup_var", None) is not None and self.pickup_var.get():
            _flt.append(("\u201cexclude pickup / meetup-only\u201d",
                         "LOWER(COALESCE(shipping,'')) <> 'no'", []))
        qy = ("SELECT lock_name,title,price,currency,condition,site,"
              "location,shipping,found_at,url,image_url,posted_at "
              "FROM listings WHERE 1=1")
        params = []
        for _lbl, _cl, _pp in _flt:
            qy += " AND (%s)" % _cl
            params += _pp
        # Default order: LPU Lock Bazaar first, then newest first.
        _RESULT_CEILING = 10000   # safety ceiling only; real result sets are
        #                           far smaller and show in full
        qy += (" ORDER BY (CASE WHEN site='LPU Lock Bazaar' THEN 0 ELSE 1 END),"
               f" found_at DESC LIMIT {_RESULT_CEILING}")
        conn = db()
        # What each filter removed, in order, as a PARTITION: each count is of
        # rows that passed every earlier filter and failed this one, so the
        # numbers never double-count a row two filters would both have hidden.
        _sup = []
        _kept, _kp = "1=1", []
        for _lbl, _cl, _pp in _flt:
            try:
                _gone = conn.execute(
                    "SELECT COUNT(*) FROM listings WHERE (%s) AND NOT (%s)"
                    % (_kept, _cl), tuple(_kp + _pp)).fetchone()[0]
            except sqlite3.Error:
                _gone = 0
            if _gone:
                _sup.append((_lbl, _gone))
            _kept += " AND (%s)" % _cl
            _kp += _pp
        try:
            _stored = conn.execute(
                "SELECT COUNT(*) FROM listings").fetchone()[0]
        except sqlite3.Error:
            _stored = 0
        rows = list(conn.execute(qy, params))
        # "Lock results only" display filter (reversible post-scan toggle):
        # hide token-matching rows that don't look like actual lock/key
        # listings — e.g. a "Sol" sunglasses when hunting the "Sol 2500" lock.
        # Kept ALWAYS: LPU Lock Bazaar rows (curated locks) and rows whose
        # search name itself already carries a lock word. rec[0]=lock_name,
        # rec[1]=title, rec[5]=site. Mirrors the old scrape-time rule, just
        # applied at display so the box can flip on/off without re-searching.
        if getattr(self, "lockonly_var", None) is not None and self.lockonly_var.get():
            _was = len(rows)
            rows = [
                rec for rec in rows
                if str(rec[5] or "") == "LPU Lock Bazaar"
                or (not _is_key_blank(str(rec[1] or ""))
                    and not _is_parts_only(str(rec[1] or ""))
                    and (_search_has_lock_word(str(rec[0] or ""))
                         or _has_lock_context(
                             _strip_css_junk(str(rec[1] or "")))))
            ]
            if len(rows) < _was:
                _sup.append(("\u201cLock results only\u201d", _was - len(rows)))
        # "Hide listings older than 6 months" display filter (reversible):
        # drop rows whose source gave a posted date (rec[11]) older than the
        # cutoff. Unknown/'' dates are KEPT — never hide on doubt. rec[11] is
        # the appended posted_at column.
        if getattr(self, "hide_old_var", None) is not None and self.hide_old_var.get():
            _cut = _posted_cutoff_iso()
            _was = len(rows)
            rows = [rec for rec in rows
                    if not _row_is_old(rec[11] if len(rec) > 11 else "", _cut)]
            if len(rows) < _was:
                _sup.append(("\u201colder than 6 months\u201d",
                             _was - len(rows)))
        # Rarity stars per catalog lock NAME for the Rarity column. When the
        # same name exists at several belts, the rarest variant's count is
        # used. Custom (non-catalog) searches simply show no stars.
        rarity_by_name = {}
        for nm, cnt in conn.execute(
                "SELECT name, MIN(owner_count) FROM locks"
                " WHERE owner_count IS NOT NULL GROUP BY name"):
            if nm:
                rarity_by_name[_fold(nm)] = cnt
        # LPU catalog image per folded name — the fallback thumbnail when a
        # listing has no image of its own.
        self._lpu_img_by_name = {}
        for nm, img in conn.execute(
                "SELECT name, image_url FROM locks"
                " WHERE image_url IS NOT NULL AND image_url <> ''"):
            if nm:
                self._lpu_img_by_name[_fold(nm)] = img

        usd_on = bool(getattr(self, "usd_var", None) and self.usd_var.get())
        # Cached rates are read for the PRICE FILTER and DEAL SCORE regardless
        # of the "Show USD estimate" checkbox (they both need a USD-normalized
        # price); the USD estimate is only DISPLAYED when the box is ticked.
        cached_rates = _rates_cache.get("rates")

        # --- Price-range filter (USD-normalized) ---
        pmin = _parse_price_bound(self.price_min_var.get()) \
            if hasattr(self, "price_min_var") else None
        pmax = _parse_price_bound(self.price_max_var.get()) \
            if hasattr(self, "price_max_var") else None
        if pmin is not None or pmax is not None:
            if not cached_rates:
                # can't normalize yet — load rates, which refreshes when ready;
                # keep every row for now (never hide on doubt)
                self._ensure_rates_async()
            else:
                def _in_band(rec):
                    u = _usd_estimate(rec[2], rec[3], cached_rates)
                    if u is None:
                        return True    # unparseable/unconvertible -> keep
                    if pmin is not None and u < pmin:
                        return False
                    if pmax is not None and u > pmax:
                        return False
                    return True
                _was = len(rows)
                rows = [r for r in rows if _in_band(r)]
                if len(rows) < _was:
                    _sup.append(("the price range", _was - len(rows)))

        # --- Site filter: fill the dropdown from sites present now, then
        # narrow to the chosen one. Populated BEFORE applying so the list keeps
        # every available site; reset to "All sites" if the selection vanished.
        if hasattr(self, "site_filter_menu"):
            site_vals = sorted({str(r[5] or "") for r in rows if r[5]})
            # Sites that have gone quiet aren't in the results (that's the
            # symptom), so add them explicitly — otherwise the one thing you
            # need to see would be the one thing missing from the list.
            broken = self._broken_site_cache()
            extra = sorted(s for s in broken if s not in site_vals)
            choices = ["All sites"] + site_vals + extra
            self._rebuild_site_menu(choices, broken)
            if self.site_filter_var.get() not in choices:
                self.site_filter_var.set("All sites")
            sel_site = self.site_filter_var.get()
            if sel_site and sel_site != "All sites":
                _was = len(rows)
                rows = [r for r in rows if str(r[5] or "") == sel_site]
                if len(rows) < _was:
                    _sup.append(("the site filter", _was - len(rows)))

        # --- Deal score: median USD price per lock from listing_history.
        # Chunk the IN() query to stay under SQLite's host-parameter limit.
        median_by = {}
        if cached_rates and rows:
            names = list({str(r[0]) for r in rows if r[0]})
            hist = {}
            for cs in range(0, len(names), 400):
                chunk = names[cs:cs + 400]
                qm = ",".join("?" * len(chunk))
                try:
                    for ln, pr, curc in conn.execute(
                            "SELECT lock_name, price, currency FROM "
                            f"listing_history WHERE lock_name IN ({qm})",
                            tuple(chunk)):
                        u = _usd_estimate(pr, curc, cached_rates)
                        if u is not None:
                            hist.setdefault(_fold(ln or ""), []).append(u)
                except sqlite3.Error:
                    break
            for fk_, vals in hist.items():
                if len(vals) >= _DEAL_MIN_POINTS:
                    median_by[fk_] = _median(vals)
        conn.close()

        # Update the visible count (after ALL filters). If we somehow hit the
        # ceiling, say so honestly instead of silently truncating. And when
        # filters removed anything, say what — "0 results" alone reads as "the
        # search found nothing", which is a different problem with a different
        # fix, and the user cannot tell them apart from here.
        _n = len(rows)
        if hasattr(self, "results_count_var"):
            if _n >= _RESULT_CEILING:
                self.results_count_var.set(f"showing first {_n:,} results")
            else:
                self.results_count_var.set(
                    f"{_n:,} result" + ("" if _n == 1 else "s"))
        # ...and the explanation goes in the SELECTED LOCK column, where there
        # is room for it. Shown only when something was actually hidden, and
        # unpacked entirely otherwise so it never leaves a gap.
        if hasattr(self, "results_note_var"):
            if _sup:
                _txt = ("Showing %s of %s stored.\n%s."
                        % (f"{_n:,}", f"{_stored:,}",
                           "\n".join("%s hidden by %s" % (f"{_c:,}", _l)
                                      for _l, _c in _sup)))
                # "Never show again" is the one filter with no control near
                # the results, so say where its off-switch lives.
                if any("Never show again" in _l for _l, _ in _sup):
                    _txt += "\nClear those on the Locks tab."
                self.results_note_var.set(_txt)
                try:
                    # winfo_manager(), not winfo_ismapped(): "is it packed" is
                    # the question, and ismapped() is also False whenever the
                    # window happens to be withdrawn or the tab is not front.
                    if not self.results_note.winfo_manager():
                        self.results_note.pack(fill="x", pady=(10, 0))
                except Exception:
                    pass
            else:
                self.results_note_var.set("")
                try:
                    self.results_note.pack_forget()
                except Exception:
                    pass

        rates = cached_rates if usd_on else None

        # Optional column sort (header click). Rows without a value for the
        # chosen column always sink to the bottom, whichever direction.
        # Rarity sorts by the underlying collector count, so ascending shows
        # the RAREST locks first (same convention as the Locks tab).
        if self._sort_col:
            def keyval(rec):
                if self._sort_col == "price":
                    u = _usd_estimate(rec[2], rec[3], rates or _rates_cache["rates"])
                    if u is not None:
                        return u
                    amt, _cur = _parse_price(rec[2], rec[3])
                    return amt
                if self._sort_col == "rarity":
                    return rarity_by_name.get(_fold(rec[0]))
                idx = {"lock": 0, "title": 1, "site": 5,
                       "loc": 6}[self._sort_col]
                v = (rec[idx] or "").strip()
                return v.lower() if v else None
            valued = [r for r in rows if keyval(r) is not None]
            blank = [r for r in rows if keyval(r) is None]
            valued.sort(key=keyval, reverse=self._sort_rev)
            rows = valued + blank

        # Priority locks float to the TOP, whatever else the table is ordered
        # by — that's the point of flagging one. Within the priority block and
        # within the rest, the order chosen above is preserved (sorted() is
        # stable), so a column sort still sorts both groups.
        pri_names = self._priority_name_set()
        _pf = {}
        def _isp(nm):
            """0 for a priority lock, 1 otherwise — computed once per distinct
            name. Matches on the accent-blind fold OR the plain case-folded
            key, so a lock named only in Japanese or Cyrillic (which folds to
            nothing) is still recognised."""
            nm = nm or ""
            v = _pf.get(nm)
            if v is None:
                f = _fold(nm)
                v = _pf[nm] = 0 if ((f and f in pri_names)
                                    or _pkey(nm) in pri_names) else 1
            return v
        if pri_names:
            rows = sorted(rows, key=lambda r: _isp(r[0]))

        for i, rec in enumerate(rows):
            price_disp = " ".join(p for p in (str(rec[2] or "").strip(),
                                              str(rec[3] or "").strip()) if p)
            if not price_disp or not str(rec[2] or "").strip():
                # listed anyway — price not readable. A currency with no
                # amount used to render as a bare "AUD" / "CAD", which reads
                # like a truncated price rather than a missing one.
                price_disp = "unknown"
            if usd_on and rates:
                u = _usd_estimate(rec[2], rec[3], rates)
                _amt, cur = _parse_price(rec[2], rec[3])
                if u is not None and cur and cur != "USD":
                    price_disp += f"  (~${u:,.0f})"
            fk = _fold(rec[0] or "")
            rar = _rarity_stars(rarity_by_name[fk]) if fk in rarity_by_name else ""
            # Deal flag: this listing is at/under 80% of the lock's median.
            is_deal = False
            med = median_by.get(fk)
            if med:
                u2 = _usd_estimate(rec[2], rec[3], cached_rates)
                if u2 is not None and u2 <= _DEAL_FACTOR * med:
                    is_deal = True
                    price_disp += "  ✓ deal"
            # Title cell shows the English translation (when "Translate
            # titles" is on and fetched) or a foreign-term gloss — display
            # only; filters used the raw title above.
            self._visible_titles.append(rec[1] or "")
            # `or ""` on every cell: a NULL location rendered as the literal
            # word "None" in the Location column.
            vals = ("☐", rec[0] or "", self._display_title(rec[1]), price_disp,
                    rec[5] or "", _display_location(rec[6]), rar)
            stripe = "even" if i % 2 else "odd"
            tags = (stripe, "deal") if is_deal else (stripe,)
            if pri_names and _isp(rec[0]) == 0:
                # priority beats the deal colour — it is the stronger signal
                tags = (stripe, "priority")
            iid = self.tree.insert("", "end", values=vals, tags=tags)
            self._row_urls[iid] = rec[9]
            self._row_images[iid] = (rec[10] or "", rec[0] or "")
        # fetch any missing translations in the background (no-op when the
        # checkbox is off, a fetch is running, or a scan is still filling
        # the table)
        self._maybe_translate_async()

    def _thumb_url_for(self, iid):
        """Image URL for a result row: ONLY the listing's own captured photo.
        We deliberately do NOT fall back to the LPU catalog image — that's a
        reference photo of the model, not the actual item for sale, so it's
        misleading. No listing photo -> no thumbnail."""
        listing_img, _name = getattr(self, "_row_images", {}).get(iid, ("", ""))
        return listing_img or ""

    def _thumb_motion(self, evt):
        iid = self.tree.identify_row(evt.y)
        if iid == self._thumb_row:
            return
        self._thumb_row = iid
        if self._thumb_after:
            try:
                self.after_cancel(self._thumb_after)
            except Exception:
                pass
            self._thumb_after = None
        if not iid:
            self._thumb_hide()
            return
        xr, yr = evt.x_root + 24, evt.y_root + 16
        self._thumb_after = self.after(300, lambda: self._thumb_show(iid, xr, yr))

    def _thumb_show(self, iid, xr, yr):
        if not HAVE_PIL:
            self._thumb_hide()
            return
        if iid != self._thumb_row:
            return
        url = self._thumb_url_for(iid)
        if not url:
            self._thumb_hide()
            return
        self._thumb_ensure_win(xr, yr)
        cached = self._thumb_cache.get(url)
        if cached is not None:
            self._thumb_set(cached)
            return
        if self._thumb_lbl:
            self._thumb_lbl.config(text="loading\u2026", image="")
        threading.Thread(target=self._thumb_fetch, args=(url, iid),
                         daemon=True).start()

    def _thumb_fetch(self, url, iid):
        # Fetch + decode off the main thread, but NEVER build the Tk PhotoImage
        # here — Tcl/Tk objects created on a background thread can crash the
        # process ("Tcl_AsyncDelete: async handler deleted by the wrong
        # thread") when they are later GC'd. Hand the decoded PIL image to the
        # main thread via after(); the PhotoImage is built there (same pattern
        # as _poll for result thumbnails).
        im = None
        try:
            import io
            r = requests.get(url, timeout=10,
                             headers={"User-Agent": _BROWSER_UA})
            if r.status_code == 200:
                im = Image.open(io.BytesIO(r.content))
                im.load()
                im.thumbnail((240, 240))
        except Exception:
            im = None

        def apply():
            photo = None
            if im is not None:
                try:
                    photo = ImageTk.PhotoImage(im)   # built on the main thread
                except Exception:
                    photo = None
            if photo is not None:
                # Cap the cache: a long session hovering many rows would other-
                # wise accumulate one Tcl-owned PhotoImage (~200KB) per image
                # forever. Keep the most-recent _THUMB_CACHE_MAX; evict oldest.
                _lru_put(self._thumb_cache, url, photo, _THUMB_CACHE_MAX)
            if (self._thumb_row == iid and self._thumb_win is not None
                    and self._thumb_win.winfo_exists()):
                if photo is not None:
                    self._thumb_set(photo)
                else:
                    self._thumb_hide()
        try:
            self.after(0, apply)
        except Exception:
            pass

    def _thumb_ensure_win(self, xr, yr):
        if self._thumb_win is None or not self._thumb_win.winfo_exists():
            self._thumb_win = tk.Toplevel(self)
            self._thumb_win.overrideredirect(True)
            try:
                self._thumb_win.attributes("-topmost", True)
            except Exception:
                pass
            self._thumb_lbl = tk.Label(
                self._thumb_win, bg=self.C_PANEL, fg=self.C_MUTE, bd=1,
                relief="solid", text="loading\u2026", padx=2, pady=2)
            self._thumb_lbl.pack()
        try:
            self._thumb_win.geometry(f"+{int(xr)}+{int(yr)}")
            self._thumb_win.deiconify()
        except Exception:
            pass

    def _thumb_set(self, photo):
        if (self._thumb_lbl and self._thumb_win is not None
                and self._thumb_win.winfo_exists()):
            self._thumb_img = photo
            self._thumb_lbl.config(image=photo, text="")

    def _thumb_hide(self):
        if self._thumb_after:
            try:
                self.after_cancel(self._thumb_after)
            except Exception:
                pass
            self._thumb_after = None
        if self._thumb_win is not None and self._thumb_win.winfo_exists():
            try:
                self._thumb_win.withdraw()
            except Exception:
                pass

    def _open_url(self, _evt):
        sel = self.tree.selection()
        if sel:
            url = getattr(self, "_row_urls", {}).get(sel[0])
            if url:
                open_url(url)

    def _results_context_menu(self, evt):
        """Right-click menu on the search results table: open, copy link, or
        remove the selected row(s) from the current results."""
        iid = self.tree.identify_row(evt.y)
        if not iid:
            return
        # With 0-1 rows selected, select just the clicked row (file-manager
        # behaviour). But when a multi-row set is already selected/checked, KEEP
        # it even if the click lands outside it — the checkboxes ARE the
        # selection, so a right-click should act on the whole checked set
        # (Open Listings / Remove N / Never-show N) instead of silently
        # collapsing to one row and dropping "Open Listings".
        sel = self.tree.selection()
        if iid not in sel and len(sel) <= 1:
            self.tree.selection_set(iid)
        n = len(self.tree.selection())
        menu = tk.Menu(self, tearoff=0, bg=self.C_PANEL2, fg=self.C_TEXT,
                       activebackground=self.C_ACCENT, activeforeground="#20140a",
                       bd=0)
        menu.add_command(label="Open listing",
                         command=lambda: self._open_url(None))
        menu.add_command(label="Copy link",
                         command=self._copy_selected_result_link)
        # "Open Listings" — opens the CHECKED rows' listings at once. Driven by
        # the checkbox column, not the row highlight. The 15-listing cap
        # applies only here (the open), never to selecting rows: when more than
        # 15 are checked the action stays enabled and opens the first 15.
        nchk = self._checked_count()
        if nchk >= 2:
            menu.add_separator()
            if nchk <= _OPEN_LISTINGS_MAX:
                menu.add_command(
                    label=f"Open Listings ({nchk})",
                    command=self._open_checked_listings)
            else:
                menu.add_command(
                    label=(f"Open first {_OPEN_LISTINGS_MAX} listings "
                           f"({nchk} checked)"),
                    command=self._open_checked_listings)
        if nchk >= 1:
            menu.add_command(label="Clear checkboxes",
                             command=self._clear_all_checks)
        menu.add_separator()
        menu.add_command(
            label=("Remove from results" if n <= 1
                   else f"Remove {n} from results"),
            command=self._remove_selected_results)
        # "Never show again" is the permanent cousin of Remove: Remove prunes
        # the row until the next scan re-finds it; this one filters that exact
        # listing out of every future view/export until Clear all (Locks tab).
        menu.add_command(
            label=("Never show again" if n <= 1
                   else f"Never show these {n} again"),
            command=self._never_show_selected)
        try:
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            menu.grab_release()

    # ---------- results checkboxes (unified with the row selection) ----------
    # The checkbox column and the native row highlight are the SAME set: the
    # tree's selection() is the single source of truth, and _sync_check_glyphs
    # keeps the ☐/☑ glyphs redrawn to match it. So "Open Listings" (which the
    # checkboxes drive) and Remove / Never-show (which the highlight drives)
    # always act on exactly the same rows — the whole point of unifying them.
    def _sync_check_glyphs(self, _evt=None):
        """Redraw each row's ☐/☑ glyph to match the current selection. Only the
        rows whose tick actually changed are touched (diffed against the
        last-synced set), so this stays cheap even on a full select-all."""
        try:
            sel = set(self.tree.selection())
        except tk.TclError:
            return
        prev = getattr(self, "_checked_rows", set())
        for iid in (prev - sel):
            if self.tree.exists(iid):
                self.tree.set(iid, "chk", "☐")
        for iid in (sel - prev):
            if self.tree.exists(iid):
                self.tree.set(iid, "chk", "☑")
        self._checked_rows = set(sel)

    def _checked_iids(self):
        """Selected (ticked) rows that still exist, in visible top-to-bottom
        order. Reads the selection directly — the ticks only mirror it."""
        sel = set(self.tree.selection())
        return [i for i in self.tree.get_children() if i in sel]

    def _checked_count(self):
        return len(self._checked_iids())

    def _on_results_click(self, evt):
        """A left-click in the checkbox column toggles that row in the
        selection (additive, like a checkbox) and swallows the click so it
        doesn't collapse the highlight to just that row. Clicks anywhere else
        behave normally — the <<TreeviewSelect>> sync keeps the ticks honest."""
        if self.tree.identify_region(evt.x, evt.y) != "cell":
            return None
        # the checkbox is the FIRST (leftmost) column
        if self.tree.identify_column(evt.x) != "#1":
            return None
        iid = self.tree.identify_row(evt.y)
        if not iid:
            return None
        if iid in self.tree.selection():
            self.tree.selection_remove(iid)
        else:
            self.tree.selection_add(iid)
        self._sync_check_glyphs()   # reflect now, don't wait for the event
        return "break"

    def _toggle_all_checks(self):
        """Checkbox-column header: select-all / deselect-all. Clears the whole
        selection when anything is selected, else selects EVERY row in the view
        (no cap — the 15-listing limit applies only when actually opening
        links, not to selecting rows)."""
        kids = self.tree.get_children()
        if not kids:
            return
        if self._checked_count():
            self._clear_all_checks()
        else:
            self.tree.selection_set(*kids)
            self._sync_check_glyphs()

    def _clear_all_checks(self):
        """Drop every tick = clear the selection, then redraw the glyphs."""
        sel = self.tree.selection()
        if sel:
            self.tree.selection_remove(*sel)
        self._sync_check_glyphs()

    def _open_checked_listings(self):
        """Open the checked rows' listings in the browser, de-duplicated, in
        table order, CAPPED at _OPEN_LISTINGS_MAX (the only place the 15 limit
        applies). When more than the cap are checked, opens the first 15 and
        says so, so nothing opens silently-truncated."""
        urls, seen = [], set()
        for iid in self._checked_iids():
            u = getattr(self, "_row_urls", {}).get(iid)
            if u and u not in seen:
                seen.add(u)
                urls.append(u)
        n_checked = len(urls)
        urls = urls[:_OPEN_LISTINGS_MAX]
        if not urls:
            return
        opened = 0
        for u in urls:
            if open_url(u):
                opened += 1
        try:
            if n_checked > _OPEN_LISTINGS_MAX:
                self.status.set(
                    f"Opened the first {opened} of {n_checked} checked "
                    f"({_OPEN_LISTINGS_MAX} max) in your browser.")
            else:
                self.status.set(f"Opened {opened} listing(s) in your browser.")
        except Exception:
            pass

    def _copy_selected_result_link(self):
        sel = self.tree.selection()
        if not sel:
            return
        url = getattr(self, "_row_urls", {}).get(sel[0])
        if url:
            try:
                self.clipboard_clear()
                self.clipboard_append(url)
                self.status.set("Listing link copied to clipboard.")
            except Exception:
                pass

    def _remove_selected_results(self):
        """Remove the selected row(s) from the current search results. Deletes
        them from the `listings` table (the live results view) by URL, then
        drops the rows from the table. `listing_history` is left intact — this
        prunes what's shown now, not the app's record that the listing was
        ever seen, so a fresh search can surface it again if it's still live."""
        sel = list(self.tree.selection())
        if not sel:
            return
        urls = [self._row_urls.get(iid) for iid in sel]
        urls = [u for u in urls if u]
        if urls:
            try:
                conn = db()
                conn.executemany(
                    "DELETE FROM listings WHERE url=?", [(u,) for u in urls])
                conn.commit()
                conn.close()
            except sqlite3.Error as ex:
                messagebox.showerror(
                    "Remove", f"Couldn't remove the listing(s): {ex}")
                return
        for iid in sel:
            self._row_urls.pop(iid, None)
            try:
                self.tree.delete(iid)
            except Exception:
                pass
        remaining = len(self.tree.get_children())
        removed = len(sel)
        self.status.set(
            f"Removed {removed} result{'' if removed == 1 else 's'} "
            f"({remaining} remaining).")

    def _never_show_selected(self):
        """'Never show again' on the selected result row(s): those EXACT
        listings (by canonical URL) stop appearing in the results view and
        the export — now and after every future scan — until 'Clear all' on
        the Locks tab. Only the selected listings are affected; other
        listings of the same lock keep showing."""
        sel = list(self.tree.selection())
        if not sel:
            return
        urls = [self._row_urls.get(iid) for iid in sel]
        urls = [u for u in urls if u]
        if not urls:
            return
        try:
            n = hide_listings(urls)
        except sqlite3.Error as ex:
            messagebox.showerror(
                "Never show again", f"Couldn't save the hide(s): {ex}")
            return
        for iid in sel:
            self._row_urls.pop(iid, None)
            try:
                self.tree.delete(iid)
            except Exception:
                pass
        self._sync_hidden_button()
        remaining = len(self.tree.get_children())
        self.status.set(
            f"Never showing {n} listing{'' if n == 1 else 's'} again "
            f"({remaining} remaining).  Undo: Locks tab → Clear all.")

    def _sync_hidden_button(self):
        """Keep the Locks-tab 'Clear all' button honest: label carries the
        live hidden count, and it's disabled when nothing is hidden."""
        btn = getattr(self, "clear_hidden_btn", None)
        if btn is None:
            return
        try:
            n = hidden_count()
        except Exception:
            n = 0
        btn.config(text=f"Clear all ‘Never show again’ ({n})")
        btn.set_enabled(n > 0)

    def _clear_hidden_listings(self):
        """'Clear all' (Locks tab): un-hide every 'Never show again' listing
        after a confirm, and refresh the results view so they reappear."""
        try:
            n = hidden_count()
        except Exception:
            n = 0
        if not n:
            self.status.set("Nothing is hidden — all results already show.")
            return
        if not messagebox.askyesno(
                "Clear all ‘Never show again’",
                f"Show {n} hidden listing{'' if n == 1 else 's'} again "
                f"everywhere (results view and exports)?"):
            return
        try:
            cleared = clear_hidden()
        except sqlite3.Error as ex:
            messagebox.showerror(
                "Clear all", f"Couldn't clear the hidden list: {ex}")
            return
        self._sync_hidden_button()
        self._refresh_table()
        self.status.set(
            f"Cleared — {cleared} listing{'' if cleared == 1 else 's'} "
            f"will show again.")



# ---------------------------------------------------------------------------
# Embedded icon data — moved to lockhunter/assets.py (v7.0.3). It was 1,177
# lines of base64 sitting in the middle of this file. The names are re-exported
# here because the test estate and any other caller still expect them.
# ---------------------------------------------------------------------------
# The same guard as above, around the re-exports. Every one of these is a
# name from a module that has already imported cleanly — but "imported
# cleanly" is not the same as "is complete". A ZERO-LENGTH file (a
# half-written extraction, a file an antivirus emptied) imports perfectly
# and defines nothing, so the failure lands here, on a `from ... import`
# that cannot find its name. Outside a guard that reached the user as
# "ImportError: cannot import name ..." over a traceback.
try:
    from lockhunter.assets import _ICO_B64, _PNG256_B64
    from lockhunter.assets import EMBEDDED_ASSETS as _EMBEDDED_ASSETS
except Exception as _e:                              # pragma: no cover
    _incomplete_install(_e)


















if __name__ == "__main__":
    _leave_bundle_dir()
    _single_sock = _single_instance_acquire()
    if _single_sock is None:
        _running = _single_instance_signal()
        if _running is not None:
            # Another Lock Hunter is running and has just been asked to show
            # itself. If it is a different version, say so (v6.2.11);
            # either way nothing else to do here.
            if _running != VERSION:
                _single_instance_notice(_running)
            os._exit(0)
    else:
        # v6.2.11 (review B2): answer second launches from now on — before
        # the window exists — so a double-click during startup can't time
        # out and start a duplicate.
        threading.Thread(target=_single_instance_serve,
                         args=(_single_sock, _SINGLE), daemon=True).start()
        # v7.0.2: the leftover-_MEI sweep runs ONLY here, in the copy that
        # won the lock. A knock-and-exit relaunch (above) never sweeps, so it
        # can no longer strip the files out of the running copy's own bundle
        # folder (that took HTTPS down until a restart, v6.x–v7.0.1).
        _sweep_stale_bundle_dirs()
    _app = None
    try:
        _app = LockHunter()
        _SINGLE.app = _app          # knocks now raise the window directly
        _app.mainloop()
        # Normal exit (tray → Exit, or the X with no tray). The tray icon was
        # already deleted synchronously in _on_close_window; this repeat is a
        # no-op safety net for any other way out of mainloop (v6.2.11, B11).
        try:
            _app._tray_shutdown()
        except Exception:
            pass
        # Background scraping runs on
        # ThreadPoolExecutor workers, which are NON-daemon — Python would join
        # them at interpreter shutdown, keeping the process (and the taskbar /
        # Task-Manager entry) alive for the minutes an in-flight probe or AI
        # call takes to finish. All state is written eagerly (config on every
        # change, DB committed per operation), so exit hard and immediately.
        # NOTE: in a --windowed PyInstaller build there is no console, so
        # sys.stdout / sys.stderr are None — guard the flush or it raises
        # AttributeError and pops the crash dialog on every close.
        for _stream in (sys.stdout, sys.stderr):
            try:
                if _stream is not None:
                    _stream.flush()
            except Exception:
                pass
        os._exit(0)
    except SystemExit:
        raise
    except BaseException:
        # Fatal startup/mainloop error. Save a copy-pasteable crash log and try
        # to show it; fall back to printing (which any console/installer log
        # will capture).
        _path = write_crash_log(*sys.exc_info(), where="startup / mainloop")
        # v6.2.11 (review B11): take the tray icon(s) down synchronously
        # before the hard exit — a crash used to leave a ghost icon behind —
        # and give the single-instance port back so a relaunch can take it.
        try:
            if _app is not None:
                _app._tray_shutdown()
        except Exception:
            pass
        try:
            if _single_sock is not None:
                _single_sock.close()
        except Exception:
            pass
        try:
            import tkinter as _tk
            from tkinter import messagebox as _mb
            _root = _tk.Tk()
            _root.withdraw()
            _m = "Lock Hunter hit a fatal error and had to close.\n\n"
            if _path:
                _m += (f"A crash log was saved here:\n{_path}\n\n"
                       "Please open it, copy everything, and send it over so it "
                       "can be fixed.")
            _mb.showerror("Lock Hunter — startup error", _m)
            _root.destroy()
        except Exception:
            # Windowed build has no console (sys.stderr is None), so guard the
            # last-ditch print too.
            try:
                if sys.stderr is not None:
                    traceback.print_exc()
            except Exception:
                pass
        # HARD exit, mirroring the normal path above: once the tray has been
        # used, a non-daemon pystray thread exists, and plain sys.exit would
        # join it forever — a zombie process with a dead tray icon.
        os._exit(1)
