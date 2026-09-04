"""Dynamic proof: with a network trip-wire in place, drive the HIDDEN Owners
entry points of the real app and record every URL the code tries to reach.
Any firestore.googleapis.com / identitytoolkit.googleapis.com request fails
the test. Also drives Update profile + Compare for the same reason."""
import _paths
import os, sys, types, time, tempfile, importlib.util, json, threading
# setdefault, not assignment: a hard ":99" overrode whatever display the
# caller had already arranged (run_tests.py's, or xvfb-run -a's), and on
# Windows/macOS there is no DISPLAY to set at all.
if os.name == "posix" and sys.platform != "darwin":
    os.environ.setdefault("DISPLAY", ":99")
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME
sys.argv = ["lock_hunter.py"]
class _Icon:
    def __init__(self, *a, **k): self.visible=False; self._hwnd=0; self._running=False
    def run_detached(self): threading.Timer(0.2, self._show).start()
    def _show(self): self._running=True; self.visible=True
    def stop(self): self.visible=False; self._running=False
    def notify(self,*a): pass
sys.modules["pystray"] = types.SimpleNamespace(Icon=_Icon, Menu=lambda *a: a, MenuItem=lambda *a, **k: (a, k))
sys.modules["pystray._util"] = types.SimpleNamespace()
spec = importlib.util.spec_from_file_location("lh", _paths.LOCK_HUNTER)
lh = importlib.util.module_from_spec(spec); sys.modules["lh"] = lh; spec.loader.exec_module(lh)
lh.APP_DIR = HOME; lh.CFG_PATH = os.path.join(HOME, "config.json"); lh.DB_PATH = os.path.join(HOME, "lh.db")
json.dump({"profile_url": "https://lpubelts.com/#/profile/S131zvhcryUvHckhdkVboIDRQnF3?collection=Any",
           "profile_uid": "S131zvhcryUvHckhdkVboIDRQnF3", "tier_sync_offered": True,
           "tray_hint_shown": True, "update_check_at": "2099-01-01", "lpu_connect_prompted": lh.VERSION},
          open(lh.CFG_PATH, "w", encoding="utf-8"))
P=F=0
def chk(n,c,x=""):
    global P,F
    ok=bool(c); P+=ok; F+=(not ok); print(("  ok " if ok else "  FAIL ")+n+("" if ok else f"  {x}"))

# ---- trip-wire: every HTTP call is recorded; googleapis is refused loudly
hits = []
class R:
    def __init__(self, code, body): self.status_code=code; self._b=body; self.text=json.dumps(body); self.ok = code==200
    def json(self): return self._b
def fake_get(url, *a, **k):
    hits.append(("GET", url))
    if "googleapis.com" in url and "translate.googleapis" not in url:
        raise AssertionError("FIRESTORE/IDENTITY REQUEST ATTEMPTED: " + url)
    if url == lh.LEADERBOARD_URL:
        return R(200, [{"id": "LEADER_uid_00000000000001", "displayName": "TopCollector", "own": 5},
                       {"id": "LEADER_uid_00000000000002", "displayName": "Second", "own": 3}])
    # v8.0.4: the new user endpoint is primary (uid in the PATH, no token).
    if url.startswith(lh.LPU_USER_API):
        puid = url.rsplit("/", 1)[-1]
        return R(200, {"metadata": {"source": "firebase"},
                       "data": {"userId": puid,
                                "collections": {"own": ["3f73d2ce"],
                                                "wishlist": ["533c7408"],
                                                "safelocksOwn": []}}})
    if url == lh.LPU_PROFILE_API:      # the transition fallback
        return R(200, [["notice"], {"status": "200 OK", "userId": k.get("params", {}).get("id"),
                                    "collections": {"own": ["3f73d2ce"], "wishlist": ["533c7408"], "safelocksOwn": []}}])
    return R(404, {})
def fake_post(url, *a, **k):
    hits.append(("POST", url))
    if "googleapis.com" in url:
        raise AssertionError("FIRESTORE/IDENTITY REQUEST ATTEMPTED: " + url)
    return R(404, {})
lh.requests.get = fake_get; lh.requests.post = fake_post
try:
    lh.requests.Session = None    # anything using a Session would blow up loudly
except Exception: pass

# no native dialogs can ever block under Xvfb: stub the module-level messagebox before the app exists
_mb_calls = []
lh.messagebox = types.SimpleNamespace(showinfo=lambda *a, **k: _mb_calls.append(("info", a)), showerror=lambda *a, **k: _mb_calls.append(("error", a)),
                                      showwarning=lambda *a, **k: _mb_calls.append(("warn", a)), askyesno=lambda *a, **k: True)
for _fn in ("_start_sync", "_auto_update_check", "_start_bazaar_watch", "_maybe_offer_tier_sync",
            "_auto_profile_refresh", "_ensure_rates_async"):
    setattr(lh.LockHunter, _fn, lambda self, *a, **k: None)
lh._bazaar_dataset = lambda cb=lambda s: None: {"listings": []}
app = lh.LockHunter()
def pump(sec):
    t0=time.time()
    while time.time()-t0 < sec:
        app.update(); time.sleep(0.03)
pump(1.5)

# a catalog row so the Owners guard "catalog is empty" doesn't stop us early
conn = lh.db(); conn.execute("INSERT OR IGNORE INTO locks(id,name,belt,source) VALUES('3f73d2ce','ASSA Twin','Black','lpu')"); conn.commit(); conn.close()

chk("Owners tab is not in the tab bar", "Owners" not in app._tabs, list(app._tabs))
app._show_tab("Owners"); pump(0.3)
chk("_show_tab('Owners') lands on Search; owners page not mapped", app._tab_name.get() == "Search" and not app.page_owners.winfo_ismapped())

# ---- drive the HIDDEN Owners entry points directly (a user cannot click them)
hits.clear(); app._owners_cache = None
app.owners_find_var.set("ASSA")
app._start_owner_search(); pump(3.0)
urls = [u for _m,u in hits]
chk("hidden Owners search: ZERO requests of any kind (the loader is a retired stub) — no Google, no leaderboard", urls == [], urls)
chk("...and the worker turned the stub's message into the 'Couldn't load collections' dialog",
    any(k == "error" and "retired" in str(a) for k, a in _mb_calls), _mb_calls[-2:])
chk("...owners cache stays empty (nothing was read)", not app._owners_cache, app._owners_cache)
hits.clear(); _mb_calls.clear(); app._owners_cache = None
app._start_wishlist_top_owners(); pump(3.0)
urls = [u for _m,u in hits]
chk("hidden 'top wishlist owners': ZERO requests", urls == [], urls)
hits.clear()
app._refresh_owners(); pump(3.0)
urls = [u for _m,u in hits]
chk("hidden Owners refresh: ZERO requests, retired-stub dialog", urls == [] and any(k == "error" and "retired" in str(a) for k, a in _mb_calls), (urls, _mb_calls[-1:]))
chk("Top Bazaar sellers (also on the hidden Owners tab) is Bazaar-only code and still present", hasattr(app, "_start_bazaar_top_sellers"))

# ---- the LIVE paths: Update profile + Compare
hits.clear()
app.profile_var.set("https://lpubelts.com/#/profile/S131zvhcryUvHckhdkVboIDRQnF3?collection=Any")
app._start_profile_import(); pump(3.0)
urls = [u for _m,u in hits]
chk("Update profile: exactly one request, to LPU's user service, no Google",
    urls == [lh.LPU_USER_API + "S131zvhcryUvHckhdkVboIDRQnF3"], urls)
hits.clear()
app.compare_url_var.set("https://lpubelts.com/#/profile/OTHERMEMBER_uid_0000000001?name=X")
app._start_compare(); pump(3.0)
urls = [u for _m,u in hits]
chk("Compare: exactly one request, to LPU's user service, no Google",
    urls == [lh.LPU_USER_API + "OTHERMEMBER_uid_0000000001"], urls)
print("dialogs seen:", _mb_calls[:6])
print(f"\nRESULT: {P} passed, {F} failed")
try: app.destroy()
except Exception: pass
sys.exit(1 if F else 0)
