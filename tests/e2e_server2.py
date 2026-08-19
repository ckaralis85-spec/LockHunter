"""E2E boot for the CURRENT shipped _PhoneServer (extracted live from
lock_hunter.py) with the REAL lock-context filter chain + deterministic FX,
then drives the REAL patched phone page in Chromium (e2e_phone2.cjs)."""
import _paths
import re, socket, threading, time, json, urllib.parse, urllib.request
import concurrent.futures, os, subprocess, sys, http.server, socketserver
import hmac, hashlib, datetime

SRC = open(_paths.LOCK_HUNTER, encoding="utf-8").read()
LINES = SRC.split("\n")


def grab(name, kind="any"):
    pat_def = re.compile(r"^(?:def|class) " + re.escape(name) + r"\b")
    pat_const = re.compile(r"^" + re.escape(name) + r"\s*=")
    start = None
    for i, ln in enumerate(LINES):
        if pat_def.match(ln) or pat_const.match(ln):
            start = i
            break
    assert start is not None, f"not found: {name}"
    j = start + 1
    while j < len(LINES):
        ln = LINES[j]
        if ln and not ln[0].isspace() and (
                ln.startswith(("def ", "class ", "@"))
                or re.match(r"^[A-Za-z_]\w*\s*=", ln)):
            break
        j += 1
    return "\n".join(LINES[start:j])


# stub search machinery (not exercised) + deterministic FX
def _search_terms(n): return [n]
def _origin_for_lock(c): return ""
def ebay_api_enabled(): return False
def search_ebay_api(*a, **k): return []
def search_ebay_direct(*a, **k): return []
def run_extra_marketplace_probes(*a, **k): return []
def search_bazaar_direct(*a, **k): return []
def log(m): return m
def _run_phone_search(*a, **k): return []
def _usd_rates(force=False): return {"EUR": 0.9, "SEK": 10.0}


PRIO = {"locks": [{"name": "segal", "belt": "Yellow Belt"},
                  {"name": "Abloy PL 350", "belt": ""}]}
def stub_get_priority():
    return list(PRIO["locks"])

WISH = [{"name": "Wish One", "belt": ""}, {"name": "Wish Two", "belt": ""},
        {"name": "Wish Three", "belt": ""}]
def stub_get_wishlist():
    return list(WISH)

HID = {"urls": set()}
def stub_get_hidden():
    return set(HID["urls"])

def stub_get_medians(names):
    return {"segal": 100.0}                 # $44.44 <= 80 -> deal

def stub_get_rarity(names):
    return {"segal": "★★★★★", "abloy pl 350": "★★★☆☆"}

def stub_get_baseline():
    return {"http://example/old-baseline"}  # everything else is NEW

RECORDED = []
def stub_record_results(kind, lock, rows):
    RECORDED.append((kind, lock, len(rows)))

HIDDEN_CALLS = []
def stub_hide_url(u):
    HIDDEN_CALLS.append(u)
    HID["urls"] = set(HID["urls"]) | {u}
    return 1

COLLECTION = {"own": ["3f73d2ce", "07034c0f"], "wish": ["533c7408"],
              "url": "https://lpubelts.com/#/profile/TESTUID_ferf_0001?collection=Any",
              "synced": "2026-08-17T10:00:00"}
COLL_CALLS = []
def stub_get_collection():
    COLL_CALLS.append(1)
    import pathlib
    if pathlib.Path(_paths.scratch("coll_fail.flag")).exists():      # v6.2.11 C18: a failed PC read
        return {"ok": False, "error": "the PC couldn't read its saved collection (disk on fire)"}
    return dict(COLLECTION)

FETCH_CALLS = []
def stub_fetch_profile(uid, fresh=False):   # v1.8.5: the PC can be asked to skip its cache
    FETCH_CALLS.append(uid)
    if uid == "SLOWUID_other_0003":          # v6.2.11 C8: one compare at a time on the PC
        time.sleep(2.5)
        return {"3f73d2ce"}, set()
    if uid == "CMPUID_other_0002":
        return {"3f73d2ce", "533c7408"}, set()
    if uid == "TESTUID_ferf_0001":           # v1.8.5: the phone asks the PC to
        return {"3f73d2ce", "07034c0f"}, {"533c7408"}   # read its OWN profile too
    if uid == "NOTOKEN_uid_0009":
        raise ProfileApiError("LPU has no collection saved for that profile — check the link")
    raise ProfileApiError("LPU refused the profile read (HTTP 403) — try again in a moment")

DEEP_SEEN = []
def stub_run_search(lock, belt, cb, deep=False):
    DEEP_SEEN.append(deep)
    cb("searching " + lock + "…")
    if lock.startswith("Slow Evict"):
        time.sleep(6)                       # v6.2.11 B7: evicted mid-run by the flag below
        return []
    if lock.startswith("Wish"):
        time.sleep(1.2)                     # slow enough to cancel between
        return [{"title": lock + " padlock find",
                 "url": "http://example/w/" + lock.replace(" ", ""),
                 "site": "eBay", "price": "$9", "currency": "",
                 "condition": "used"}]
    time.sleep(0.2)
    return [
        {"title": "Sargent & Greenleaf 8077AB military padlock segal era",
         "url": "http://example/1", "site": "eBay", "price": "$25",
         "currency": "", "condition": "used"},
        {"title": "Erich Segal: Love Story / English", "url": "http://example/2",
         "site": "Kleinanzeigen", "price": "", "currency": "",
         "condition": "used", "shipping": "no",
         "posted_at": "2020-01-01"},
        {"title": "Segal lås antik mässing", "url": "http://example/3",
         "site": "Tradera", "price": "40", "currency": "EUR",
         "condition": "used", "location": "",
         "image": "http://img.example/3.jpg"},
    ]


NAMES = [
    "_LOCK_CONTEXT_WORDS", "_LOCK_WORDS_CYRILLIC", "_SAFE_LOCK_PHRASES", "_LOCK_GENERIC_WORDS", "_LOCK_COMPOUND_STEMS", "_LOCK_PREFIX_STEMS", "_NORDIC_MARKERS", "_LOCK_JUNK_PHRASES", "_has_lock_context", "_LOCK_CONTEXT_FILTER",
    "_strip_css_junk", "_sanitize_title", "_search_has_lock_word",
    "_SEARCH_LOCKWORD_MEMO", "_KEYBLANK_RAW", "_KEYBLANK_TERMS",
    "_fold", "_PARTS_ONLY_TERMS", "_KEY_ACCESSORY_PHRASES", "_WRONG_CATEGORY_STEMS", "_WRONG_CATEGORY_TERMS", "_is_key_blank", "_is_parts_only",
    "_wrong_product_category", "_title_is_the_named_lock",
    "_MODEL_NAME_RE", "_looks_like_lock_listing",
    "_SITE_DEFAULT_LOCATION", "_default_location",
    "_US_LOCATION_FORMS", "_UK_LOCATION_FORMS", "_COUNTRY_META",
    "_ISO2_DISPLAY", "_display_location",
    "_DEAL_FACTOR", "_DEAL_MIN_POINTS", "_median",
    "_CUR_CODES", "_CUR_SYMBOLS", "_parse_price", "_usd_estimate",
    # v7.0.2 (B6): _enrich resolves the currency by site like the desktop
    "_AMBIGUOUS_CUR_SYMBOLS", "_SITE_CURRENCY", "_EBAY_TLD_CURRENCY",
    "_OLX_TLD_CURRENCY", "_site_currency", "_resolve_currency",
    "_canon_listing_url",
    "ProfileApiError",
    "_PhoneServer",
]
ns = dict(re=re, socket=socket, threading=threading, time=time, json=json,
          RuntimeError=RuntimeError,
          urllib=urllib, concurrent=concurrent, http=http,
          socketserver=socketserver, hmac=hmac, hashlib=hashlib,
          datetime=datetime, os=os,
          _search_terms=_search_terms, _origin_for_lock=_origin_for_lock,
          ebay_api_enabled=ebay_api_enabled, search_ebay_api=search_ebay_api,
          search_ebay_direct=search_ebay_direct,
          run_extra_marketplace_probes=run_extra_marketplace_probes,
          search_bazaar_direct=search_bazaar_direct, log=log,
          _run_phone_search=_run_phone_search, _usd_rates=_usd_rates)
code = "\n\n".join(grab(n) for n in NAMES)
exec(compile(code, "extracted", "exec"), ns)
ProfileApiError = ns["ProfileApiError"]     # the stubs raise the SAME class the server catches

# quick server-side unit truths before the browser round
LL = ns["_looks_like_lock_listing"]
assert LL("segal", "Segal lås antik mässing", "Tradera") is True
assert LL("segal", "Erich Segal: Love Story / English",
          "Kleinanzeigen") is False
assert LL("abus padlock", "Erich Segal: Love Story", "x") is True, \
    "search term with lock word must skip the context filter"
print("unit: _looks_like_lock_listing verdicts OK", flush=True)

page = open(_paths.PHONE_SRC, "rb").read()
TOK = "beadfeed00c0ffee00c0ffee00c0ffee"
srv = ns["_PhoneServer"](TOK, page_bytes=page, version="6.2.1",
                         profile={"url": "", "uid": ""},
                         run_search=stub_run_search, bind_host="127.0.0.1",
                         get_priority=stub_get_priority,
                         get_wishlist=stub_get_wishlist,
                         get_hidden=stub_get_hidden,
                         get_medians=stub_get_medians,
                         get_rarity=stub_get_rarity,
                         get_baseline=stub_get_baseline,
                         record_results=stub_record_results,
                         hide_url=stub_hide_url,
                         get_collection=stub_get_collection,
                         fetch_profile=stub_fetch_profile)
srv.start()
print(f"server up on 127.0.0.1:{srv.port}", flush=True)
def _watch_empty():
    import pathlib
    p = pathlib.Path(_paths.scratch("prio_empty.flag"))
    h = pathlib.Path(_paths.scratch("hide2.flag"))
    ev = pathlib.Path(_paths.scratch("evict.flag"))

    def ack(path, state):
        """Tell the driver this flag has actually been applied.

        The driver used to write a flag, sleep a few hundred milliseconds and
        assume this loop had run. It usually had — but under load (a full
        estate run, Chromium busy) this thread gets starved past the sleep,
        the next search goes out with the old state, and the suite fails for
        no reason anyone can reproduce afterwards. Now the driver WAITS for
        the acknowledgement, so the handshake is deterministic.
        """
        try:
            pathlib.Path(str(path) + ".applied").write_text("1" if state else "0", encoding="utf-8")
        except Exception:
            pass

    while srv._srv is not None:
        pe, he, eve = p.exists(), h.exists(), ev.exists()
        if pe:
            PRIO["locks"] = []
        if eve:                             # v6.2.11 B7: "PC restarted" — every job forgotten
            with srv._lock:
                srv._jobs.clear()
        HID["urls"] = {"http://example/2"} if he else set()
        ack(p, pe); ack(h, he); ack(ev, eve)
        time.sleep(0.1)
threading.Thread(target=_watch_empty, daemon=True).start()
env = dict(os.environ, LH_PORT=str(srv.port), LH_TOKEN=TOK)
env["LH_SCRATCH"] = _paths.scratch()      # both ends share one flag dir
rc = subprocess.call(["node", _paths.E2E_PHONE_DRIVER], env=env)
srv.stop()
assert DEEP_SEEN and all(DEEP_SEEN), \
    f"server must force deep=True on every phone search: {DEEP_SEEN}"
assert any(k == "phone" for k, _l, _n in RECORDED), RECORDED
assert any(k.startswith("phone batch") for k, _l, _n in RECORDED), RECORDED
print("unit: history recording calls =", RECORDED, flush=True)
assert HIDDEN_CALLS == ["http://example/1"], HIDDEN_CALLS
print("unit: hide-from-phone stored =", HIDDEN_CALLS, flush=True)
print("unit: phone searches forced deep =", DEEP_SEEN, flush=True)
assert COLL_CALLS, "phone must have pulled the collection from the PC"
assert "CMPUID_other_0002" in FETCH_CALLS, FETCH_CALLS
print("unit: PC collection reads =", len(COLL_CALLS), "| compare via PC for =", FETCH_CALLS, flush=True)
sys.exit(rc)
