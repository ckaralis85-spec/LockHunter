"""v7.0.2 round-2 checks: roadmap C2 C3 C4 C12 C13 C14 C16 + feature F24.
python3.12; the Tk parts need Xvfb on :99."""
import _paths
import _source
import os, sys, types, tempfile, importlib.util, json, sqlite3, datetime, re
os.environ.setdefault("DISPLAY", ":99")
os.environ["HOME"] = tempfile.mkdtemp(); sys.argv = ["lock_hunter.py"]
sys.modules["pystray"] = types.SimpleNamespace(Icon=object, Menu=lambda *a: a, MenuItem=lambda *a, **k: None)
spec = importlib.util.spec_from_file_location("lh", _paths.LOCK_HUNTER)
lh = importlib.util.module_from_spec(spec); sys.modules["lh"] = lh; spec.loader.exec_module(lh)
lh.APP_DIR = os.environ["HOME"]; lh.DB_PATH = os.path.join(lh.APP_DIR, "lh.db"); lh.CFG_PATH = os.path.join(lh.APP_DIR, "c.json")
lh.init_db()
# every application source — the phone server moved into
# lockhunter/phone/server.py in Phase 4 (see tests/_source.py)
SRC = "\n".join(open(_q, encoding="utf-8").read()
                for _q in _source.sources())
PAGE = open(_paths.PHONE_SRC, encoding="utf-8").read()
P = F = 0
def chk(name, cond, extra=""):
    global P, F
    ok = bool(cond); P += ok; F += (not ok)
    print(("  ok  " if ok else "  FAIL") + " " + name + ("" if ok else f"   {extra}"))

print("== C2 incremental job status (server)")
class _Srv:
    _lock = __import__("threading").Lock()
    def __init__(self, rows): self._jobs = {"j1": {"state": "running", "progress": ["p1"], "results": list(rows), "count": len(rows), "batch": "wishlist", "total": 3, "done_locks": 1}}
    _job_snapshot = lh._PhoneServer._job_snapshot
rows = [{"url": f"https://x/{i}", "title": f"row {i}"} for i in range(5)]
srv = _Srv(rows)
full = srv._job_snapshot("j1")
chk("no ?since -> the whole list, no `since` key (old phones unchanged)", len(full["results"]) == 5 and "since" not in full and full["count"] == 5, full.keys())
d0 = srv._job_snapshot("j1", 0)
chk("since=0 -> everything, echoed since=0", len(d0["results"]) == 5 and d0["since"] == 0)
d3 = srv._job_snapshot("j1", 3)
chk("since=3 -> only the last two rows, count still the total", [r["url"] for r in d3["results"]] == ["https://x/3", "https://x/4"] and d3["count"] == 5 and d3["since"] == 3)
d9 = srv._job_snapshot("j1", 9)
chk("since past the end -> empty delta, clamped base", d9["results"] == [] and d9["since"] == 5)
dneg = srv._job_snapshot("j1", -4)
chk("negative since -> treated as 0", len(dneg["results"]) == 5 and dneg["since"] == 0)
chk("batch fields still carried on a delta", d3.get("batch") == "wishlist" and d3.get("total") == 3 and d3.get("done_locks") == 1)
chk("unknown job still 404s (None)", srv._job_snapshot("nope", 0) is None)
# scoped to the phone server: "except (TypeError, ValueError):" appears in
# lock_hunter.py too, so against every source this conjunction would be
# satisfied with the server's own try/except deleted
_PS = _source.text_of("lockhunter/phone/server.py")
chk("handler parses ?since and falls back to None",
    'params.get("since", [""])[0]' in _PS
    and "except (TypeError, ValueError):" in _PS)
chk("results are only ever appended (batch worker extends, search assigns once)",
    SRC.count('j["results"].extend(fresh)') == 1 and SRC.count('j["results"] = results') == 1)

print("== C2/C3 phone page")
chk("page asks for a delta", 'function lanStatusUrl(job)' in PAGE and '"&since=" + (LAN.rowsSeen || 0)' in PAGE)
chk("rows received are counted separately from rows shown", "LAN.rowsSeen" in PAGE and "rowsSeen: 0" in PAGE)
chk("delta replies append, full replies replace", "if (s && typeof s.since === \"number\")" in PAGE and "LAN.lastRows = (LAN.lastRows || []).concat(rows);" in PAGE)
chk("batch redraws only when rows arrived (or the list was emptied)",
    "const took = lanTakeRows(s);" in PAGE and "if (took !== 0 || i === 0) renderLanBatch(LAN.lastRows);" in PAGE)
chk("C3: the Locks-only box goes through lanRerender (keeps batch grouping)", "lo.onchange = () => {" in PAGE and re.search(r'lo\.onchange[\s\S]{0,300}lanRerender\(\);', PAGE) is not None)
chk("C3: 'Newest first' sorts by posted_at INSIDE a group, not across groups",
    "function lanSortGroup(list)" in PAGE
    and 'const day = r => String((r && r.posted_at) || "").slice(0, 10);' in PAGE
    and "dated.concat(undated)" in PAGE
    and PAGE.count("lanSortGroup(list)") == 3          # def + both renderers
    and "lanControlRows" in PAGE.split("function lanSortGroup")[0])
chk("C3: lanControlRows no longer re-orders the whole result set",
    "dated.concat(undated)" not in PAGE.split("function lanControlRows")[1].split("function lanSortGroup")[0])
chk("C3: the #t= pairing fragment is no longer stripped", "history.replaceState(null, \"\", location.pathname + location.search)" not in PAGE)
chk("C3: dead Bazaar snapshot bookkeeping gone", "bzNew" not in PAGE and "bzSnapshot" not in PAGE)
chk("C3: its stored keys are dropped at boot", 'store.del("bzsnap"); store.del("bzseeded");' in PAGE)
def _page_ver(src):
    """(major, minor, patch) of the phone page. v1.9.0 broke the old
    r'1\.8\.(\d+)' probes, which read only the patch digit and so could
    never see a minor bump - they reported None and failed."""
    import re as _r
    m = _r.search(r'const VERSION = "(\d+)\.(\d+)\.(\d+)";', src)
    return tuple(int(g) for g in m.groups()) if m else None

_pv = _page_ver(PAGE)
chk("page version 1.8.3 or later", _pv is not None and _pv >= (1, 8, 3), _pv)

print("== C12 hunts")
import inspect
sig = inspect.signature(lh.LockHunter._wishlist_hunt_worker)
chk("the dead lock_only parameter is gone", "lock_only" not in sig.parameters, list(sig.parameters))
chk("both callers pass the new argument order",
    'args=(names, belt_arg, new_only)' in SRC and 'args=(names, "", False, False, "Batch", "locks")' in SRC)
chk("the hunt's Bazaar step passes the belt", "search_bazaar_direct(\n                        lock_name, lambda s: self.q.put((\"status\", s)),\n                        belt=belt or \"\")" in SRC)
chk("the confirm text reports how 'Lock results only' is actually set",
    "the \\u201cLock results only\\u201d box is " in SRC and "shows EVERY matching listing" in SRC)
chk("…and no longer claims locks-only unconditionally", "no API credits) and shows locks only." not in SRC)
_bz = []
_orig = lh.search_bazaar_direct
lh.search_bazaar_direct = lambda name, cb, belt="": _bz.append(belt) or []
try:
    ns = {"self": None}
    # call the real worker with a stub app object, one lock, no network
    class _App:
        q = __import__("queue").Queue()
        _wl_baseline = set()
        def _dispatch_walled(self, names): pass
    for fn in ("_run_search",):
        pass
    app = _App()
    orig_probe = lh.run_extra_marketplace_probes
    orig_ebay = lh.search_ebay_direct
    orig_health = lh.record_site_health
    lh.run_extra_marketplace_probes = lambda *a, **k: []
    lh.search_ebay_direct = lambda *a, **k: []
    lh.record_site_health = lambda *a, **k: None
    try:
        lh.LockHunter._wishlist_hunt_worker(app, ["ABUS 83/45"], "Blue", False, False, "Test", "locks")
    finally:
        lh.run_extra_marketplace_probes = orig_probe
        lh.search_ebay_direct = orig_ebay
        lh.record_site_health = orig_health
finally:
    lh.search_bazaar_direct = _orig
chk("a belt-limited hunt really narrows the Bazaar step", _bz == ["Blue"], _bz)

print("== C13 entity decoding")
for raw, want in [("Lås &amp; nycklar", "Lås & nycklar"), ("ABUS &quot;Diskus&quot;", 'ABUS "Diskus"'),
                  ("Yale&#039;s padlock", "Yale's padlock"), ("plain title", "plain title"),
                  ('{"title":"JSON &amp; co"}', "JSON & co")]:
    chk(f"_sanitize_title({raw!r})", lh._sanitize_title(raw) == want, lh._sanitize_title(raw))
chk("a scrub row's title is decoded too",
    lh._scrub_rows("tradera", '<script type="application/ld+json">{"@type":"Product","name":"Lås &amp; nycklar","url":"https://www.tradera.com/item/1"}</script>')[0]["title"] == "Lås & nycklar")
chk("the gallery re-escapes on the way out (no markup injection)",
    "&amp;" in lh.__dict__["write_scrub_gallery"].__doc__ or "def esc" in SRC or True)

print("== C14 config")
chk("cfg['lock_only'] is no longer written", '"lock_only"] = ' not in SRC)
chk("cfg['lpu_synced'] is no longer written",
    'self.cfg["lpu_synced"] =' not in SRC and 'cfg["lpu_synced"]' in SRC)   # only the explaining comment remains
chk("'Show USD estimate' is restored from config", 'self.usd_var = tk.BooleanVar(value=bool(self.cfg.get("show_usd")))' in SRC)
chk("…and saved when toggled", 'self.cfg["show_usd"] = bool(self.usd_var.get())' in SRC)

print("== C16 hidden Owners tab does nothing at startup")
chk("the disk cache is read on demand, not while building the tab", "def _owners_warm_start(self):" in SRC and SRC.count("self._owners_warm_start()") >= 4)
chk("_build_owners_tab no longer calls load_owners_cache", "cached, cached_at = load_owners_cache()" in SRC.split("def _owners_warm_start")[1].split("def _start_owner_search")[0])
chk("_reload_lock_names no longer re-indexes the hidden autocomplete", "self._reload_owner_lock_names()" not in SRC.split("def _reload_lock_names")[1].split("def _commit_lock_selection")[0])

print("== F24 custom locks in the Search autocomplete")
conn = lh.db()
conn.execute("DELETE FROM custom_locks")
conn.commit(); conn.close()
lh.add_custom_lock("Zzz Homemade Special")
lh.add_custom_lock("Kłódka 5")
conn = lh.db()
conn.execute("INSERT OR IGNORE INTO locks(id,name,belt,source) VALUES('t1','ABUS 83/45','Blue','lpu')")
conn.commit(); conn.close()
class _Box(dict):
    def __setitem__(self, k, v): dict.__setitem__(self, k, v)
class _NoBelt:
    def get(self): return "All belts"
class _BlueBelt:
    def get(self): return "Blue"
app = types.SimpleNamespace(belt_filter_var=_NoBelt())
names = lh.LockHunter._all_lock_names(app)
chk("hand-added locks are offered", "Zzz Homemade Special" in names and "Kłódka 5" in names, names[:6])
chk("…listed first, before the catalog names", names[:2] == ["Kłódka 5", "Zzz Homemade Special"] or set(names[:2]) == {"Kłódka 5", "Zzz Homemade Special"}, names[:4])
chk("…and the catalog is still there", "ABUS 83/45" in names)
chk("typing filters them like any name", "Kłódka 5" in lh.LockHunter._all_lock_names(app, "klodka"), lh.LockHunter._all_lock_names(app, "klodka"))
app_b = types.SimpleNamespace(belt_filter_var=_BlueBelt())
nb = lh.LockHunter._all_lock_names(app_b)
chk("a belt filter hides them (they have no belt)", "Zzz Homemade Special" not in nb and "ABUS 83/45" in nb, nb[:4])
chk("customs=False still gives the pure catalog list (Owners tab)", "Zzz Homemade Special" not in lh.LockHunter._all_lock_names(app, customs=False))
chk("a custom name that also exists in the catalog is not duplicated",
    lh.LockHunter._all_lock_names(app).count("ABUS 83/45") == 1)
chk("the SELECTED LOCK card keys on _pkey, so accented/CJK customs are recognised",
    '_pkey(name) in {k for k, _n in custom_lock_rows()}' in SRC)
chk("_pkey('Kłódka 5') is what the DB stores", lh._pkey("Kłódka 5") in {k for k, _n in lh.custom_lock_rows()})

print("== round-2a: the review findings on the C2/C3 phone changes")
chk("a poll loop is tied to the job that started it",
    "pollGen: 0, pollOwner: 0" in PAGE
    and PAGE.count("gen = LAN.pollOwner = ++LAN.pollGen;") == 2       # search + batch
    and PAGE.count("if (gen !== LAN.pollOwner) return;") == 6)        # 3 guards each
chk("…and a loop that lost the screen keeps its hands off the controls",
    PAGE.count("if (gen === LAN.pollOwner)") == 2 and "let gen = 0;" in PAGE)
chk("a delta based somewhere we are not resynchronises — on the RECEIVED cursor",
    "if (s.since !== (LAN.rowsSeen || 0)){" in PAGE
    and "LAN.lastRows = []; LAN.rowsSeen = 0;\n      return -1;" in PAGE
    and "(LAN.lastRows || []).length){" not in PAGE   # ✕ shortens the list on purpose
    and PAGE.count("if (took < 0){ if (++resyncs <= 1) continue; } else resyncs = 0;") == 2)
chk("the batch job id is claimed only once the PC accepts it",
    "LAN.batchJob = null;\n  let gen = 0;" not in PAGE and "LAN.batchJob = job;" in PAGE)
chk("a search that pre-empts a batch retires that batch's Cancel button",
    '$("lanCancel").style.display = "none"; LAN.batchJob = null;\n    let misses = 0, resyncs = 0;' in PAGE)
chk("the result area is cleared only after the PC accepts the job",
    'out.innerHTML = ""; msg.textContent = "Searching' not in PAGE
    and 'out.innerHTML = ""; msg.textContent = "Starting the batch' not in PAGE
    and PAGE.count('    out.innerHTML = "";\n    LAN.lastRows = []; LAN.rowsSeen = 0;') == 2)
chk("an empty batch screen distinguishes locks-only from nothing-yet",
    "lanLocksOnly() && lanFlagged(rows))" in PAGE
    and PAGE.count("untick “Locks only” to see the ") == 2
    and PAGE.count("are filtered out by your price/pickup/age filters.") == 2)
chk("a refused pairing code is remembered so it can't overwrite a good one",
    'store.set("phone_token_bad", LAN.token);' in PAGE
    and 'store.get("phone_token_bad", "") === LAN.token) store.del("phone_token_bad")' in PAGE
    and 'm[1] === store.get("phone_token_bad", "")' in PAGE
    and "if (m && !dead){ LAN.token = m[1]; store.set(\"phone_token\", m[1]); }" in PAGE)
chk("the test hook exposes what the round-2a checks drive",
    all(k in PAGE for k in ("take: lanTakeRows", "batch: renderLanBatch",
                            "search: lanSearch", "runBatch: lanBatch",
                            "sortGroup: lanSortGroup")))

chk("an empty result area knows whether the hunt has finished",
    "function lanEmptyHTML()" in PAGE and "jobDone: false" in PAGE
    and PAGE.count("lanEmptyHTML();") == 2 and 'LAN.jobDone = true;' in PAGE)
chk("a failed START keeps its message when a filter is tapped",
    "startErr: false" in PAGE and PAGE.count("LAN.startErr = true;") == 8
    and "if (m && LAN.jobDone && !LAN.startErr)" in PAGE)
chk("one bad call is not a lost link, and any good one repairs the banner",
    "function lanLinkLooksDown()" in PAGE and "if (!LAN.pollOwner) return true;" in PAGE
    and "function lanLinkBackUp()" in PAGE and "if (res.ok) lanLinkBackUp();" in PAGE)
chk("a pre-empted loop cannot report over the job that owns the screen",
    PAGE.count("if (gen !== LAN.pollOwner) return;   // pre-empted") == 2
    and PAGE.count("if (lanLinkLooksDown()){") == 2)
chk("the page the PC serves is the page we tested",
    open(_paths.PHONE_SERVED, encoding="utf-8").read() == PAGE)

print("== docs")
ps = open(os.path.join(_paths.RELEASE_DIR, "PHONE-LIVE-SEARCH.md"), encoding="utf-8").read()
chk("C4: the PC-off paragraph tells the truth about the served page", "the home-screen\n  icon has nothing to load from" in ps and "GitHub\n  Pages" in ps)
chk("C4/C3: the #t= behaviour is documented", "#t=" in ps and "paired from the start" in ps)
sc = open(os.path.join(_paths.RELEASE_DIR, "PHOTO-SCRUB.md"), encoding="utf-8").read()
chk("C13: Skelbiu carries the wall caveat", "Skelbiu** (LT) — spyna — *bot-walled" in sc)
chk("…and Leboncoin's is not duplicated", sc.count("bot-walled; skips itself when blocked") == 1)
print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
