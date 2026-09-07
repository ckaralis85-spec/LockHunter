"""Real-Tk test of the v7.0.1 LPU connect flow: link-only dialog, Settings
section, first-run policy, imports (no per-member key anywhere), the B1/B5/B9
worker behaviours and Compare."""
import _paths
import os, sys, json, types, tempfile, importlib.util
# setdefault, not assignment: a hard ":99" overrode whatever display the
# caller had already arranged (run_tests.py's, or xvfb-run -a's), and on
# Windows/macOS there is no DISPLAY to set at all.
if os.name == "posix" and sys.platform != "darwin":
    os.environ.setdefault("DISPLAY", ":99")
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME
sys.argv = ["lock_hunter.py"]
spec = importlib.util.spec_from_file_location("lh", _paths.LOCK_HUNTER)
lh = importlib.util.module_from_spec(spec); sys.modules["lh"] = lh; spec.loader.exec_module(lh)
import tkinter as tk
lh.CFG_PATH = os.path.join(HOME, "config.json"); lh.APP_DIR = HOME
P = F = 0
def chk(n, c, x=""):
    global P, F
    ok = bool(c); P += ok; F += (not ok)
    print(("  ok " if ok else "  FAIL ") + n + ("" if ok else f"  {x}"))

opened = []
lh.open_url = lambda u: (opened.append(u), True)[1]

# --- a REAL root so the real dialog can be built and driven
root = lh.LockHunter.__new__(lh.LockHunter)
tk.Tk.__init__(root)
root.withdraw()
for k, v in (("C_PANEL", "#1e2429"), ("C_PANEL2", "#232a30"), ("C_TEXT", "#eceef0"),
             ("C_MUTE", "#969ea6"), ("C_ACCENT", "#e0a231"), ("C_FIELD", "#2a323a"),
             ("C_BG", "#161a1e"), ("C_LINE", "#39424b")):
    setattr(root, k, v)
root.cfg = {}
root.status = types.SimpleNamespace(set=lambda s: setattr(root, "_st", s))
root.profile_var = tk.StringVar(value="")
root._lpu_link_lbl = None
imports = []
root._start_profile_import = lambda: imports.append(1)

URL = "https://lpubelts.com/#/profile/UbhgAjZIuLauV1dw2G4QsocHIk83?name=Georgia_Jim&collection=Any"
MY  = "https://lpubelts.com/#/profile/S131zvhcryUvHckhdkVboIDRQnF3?name=Ferf"
def flat_buttons(w, acc=None):
    acc = [] if acc is None else acc
    for c in w.winfo_children():
        if isinstance(c, lh.FlatButton): acc.append(c)
        flat_buttons(c, acc)
    return acc
def press(win, label):
    for b in flat_buttons(win):
        if getattr(b, "_text", None) == label or label in str(getattr(b, "text", "")) or any(
                label in str(x.cget("text")) for x in b.winfo_children() if isinstance(x, tk.Label)):
            b.command(); return True
    return False
def all_widgets(w, acc=None):
    acc = [] if acc is None else acc
    for c in w.winfo_children():
        acc.append(c); all_widgets(c, acc)
    return acc

# ---- 1) drive the REAL dialog: one field; bad url -> error; good -> returns url
steps = []
def drive():
    tops = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not tops:
        root.after(50, drive); return
    win = tops[-1]
    entries = [w for w in all_widgets(win) if isinstance(w, tk.Entry)]
    labels = [w for w in win.winfo_children() if isinstance(w, tk.Label)]
    texts = [str(w.cget("text")) for w in all_widgets(win) if isinstance(w, tk.Label)]
    err = labels[-1]
    steps.append(("entries", len(entries), any("API key" in t for t in texts), any("lpulocks" in t for t in texts),
                  win.title(), any("profile link" in t for t in texts)))
    entries[0].delete(0, "end"); entries[0].insert(0, "https://lpubelts.com/#/leaderboard")
    press(win, "Connect"); root.update()
    steps.append(("bad-url-err", err.cget("text")))
    entries[0].delete(0, "end"); entries[0].insert(0, "  " + MY + "  ")
    press(win, "Connect")
root.after(50, drive)
res = root._lpu_connect_dialog("", reason="")
chk("dialog has ONE entry (the profile link) — no key field, no lpulocks.com button", steps[0][1] == 1 and not steps[0][2] and not steps[0][3], steps[0])
chk("dialog title 'Connect Lock Hunter to LPU', asks for the profile link", steps[0][4] == "Connect Lock Hunter to LPU" and steps[0][5], steps[0])
chk("bad profile link rejected inline", "profile" in steps[1][1].lower(), steps[1])
chk("Connect returns the trimmed link", res == MY, res)
def drive_esc():
    tops = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not tops: root.after(50, drive_esc); return
    press(tops[-1], "Later")
root.after(50, drive_esc)
chk("Escape/Later returns None", root._lpu_connect_dialog("") is None)

# ---- 2) _lpu_connect wiring (dialog stubbed)
root._lpu_connect_dialog = lambda u, reason="": MY
root.cfg = {}; imports.clear()
chk("_lpu_connect saves the normalized link and starts the import — nothing else saved",
    root._lpu_connect() is True and root.cfg.get("profile_url", "").endswith("&collection=Any")
    and root.cfg["profile_url"].count("collection=") == 1 and set(root.cfg) == {"profile_url"}
    and imports == [1] and root.profile_var.get() == root.cfg["profile_url"], (root.cfg, imports))
saved = json.load(open(lh.CFG_PATH, encoding="utf-8"))
chk("persisted to config.json (no lpu_token key)", saved.get("profile_url") == root.cfg["profile_url"] and "lpu_token" not in saved, saved)
imports.clear()
chk("run_import=False does not import", root._lpu_connect(run_import=False) is True and imports == [])
root._lpu_connect_dialog = lambda u, reason="": None
root.cfg = {}
chk("Later -> nothing saved", root._lpu_connect() is False and root.cfg == {})

# ---- 2b) Settings… "Connect/Change…" = _prompt_profile_link -> saves AND imports
root._lpu_connect_dialog = lambda u, reason="": URL
root.cfg = {}; imports.clear(); root._st = ""
root._prompt_profile_link()
chk("Settings prompt saves the link, imports right away, and says so",
    root.cfg.get("profile_url", "").startswith(URL.split("?")[0]) and imports == [1] and "loading" in root._st, (root.cfg, imports, root._st))
root._lpu_connect_dialog = lambda u, reason="": None
root.cfg = {}; root._st = ""
root._prompt_profile_link()
chk("Settings prompt: Later with nothing saved -> 'No LPU profile link saved'", "No LPU profile link" in root._st, root._st)
root.cfg = {"profile_url": URL}
chk("_lpu_link_status: link saved but never loaded -> 'not loaded yet'", root._lpu_link_status() == "profile UbhgAjZIuLauV1dw2G4QsocHIk83 — not loaded yet", root._lpu_link_status())
root.cfg = {"profile_url": URL, "profile_uid": "UbhgAjZIuLauV1dw2G4QsocHIk83"}
chk("_lpu_link_status: link saved and loaded -> 'connected: profile <id>'", root._lpu_link_status() == "connected: profile UbhgAjZIuLauV1dw2G4QsocHIk83", root._lpu_link_status())
root.cfg = {"profile_url": URL, "profile_uid": "SOMEONE_ELSE_000000000000"}
chk("_lpu_link_status: link changed since the last load -> 'not loaded yet'", "not loaded yet" in root._lpu_link_status())
root.cfg = {}
chk("_lpu_link_status with nothing saved", root._lpu_link_status() == "no profile link saved")

# ---- 3) _prompt_profile(force=False) policy: link saved -> silent; nothing -> once per VERSION
calls = []
root._lpu_connect = lambda reason="", run_import=True: (calls.append((reason, run_import)), False)[1]
root.cfg = {"profile_url": URL}
root._prompt_profile(force=False)
chk("link saved -> silent (no key to ask for any more)", calls == [])
root.cfg = {"profile_url": URL, "lpu_token": "leftover"}
root._prompt_profile(force=False)
chk("a leftover per-member key changes nothing", calls == [])
root.cfg = {}; root._st = ""
root._prompt_profile(force=False)
chk("C2: nothing saved, first launch of this version -> dialog, version stamped",
    len(calls) == 1 and root.cfg.get("lpu_connect_prompted") == lh.VERSION, (calls, root.cfg))
root._prompt_profile(force=False)
chk("C2: same version, next launch -> NO dialog; status says how to connect later", len(calls) == 1 and "Update profile" in root._st, (calls, root._st))
root.cfg["lpu_connect_prompted"] = "0.0.1"
root._prompt_profile(force=False)
chk("C2: a newer version asks once more", len(calls) == 2 and root.cfg["lpu_connect_prompted"] == lh.VERSION)
calls.clear(); root._prompt_profile(force=True)
chk("force=True always asks", len(calls) == 1)

# ---- 4) _start_profile_import: link -> thread, no key gate; empty -> dialog
calls.clear(); root.cfg = {"profile_url": URL}
root.profile_var.set(URL)
root._start_profile_import = lh.LockHunter._start_profile_import.__get__(root)
root.profile_btn = types.SimpleNamespace(config=lambda **k: None)
started = []
lh.threading.Thread = lambda *a, **k: types.SimpleNamespace(start=lambda: started.append(k.get("args")))
root._profile_running = False
root._start_profile_import()
chk("Update profile with a link -> import thread started with (url,), no dialog, no key", started and tuple(started[0]) == (root.profile_var.get(),) and calls == [], (calls, started))
started.clear(); root.profile_var.set(""); root.cfg = {}; root._profile_running = False   # the stub thread never resets it
root._start_profile_import()
chk("Update profile with nothing saved -> connect dialog (force), no thread", len(calls) == 1 and started == [], (calls, started, root.profile_var.get()))
lh.messagebox = types.SimpleNamespace(showinfo=lambda *a, **k: None, showwarning=lambda *a, **k: None,
                                      askyesno=lambda *a, **k: True, showerror=lambda *a, **k: None)
# B9: one at a time, and the refused request is re-run
calls.clear(); started.clear(); root.cfg = {"profile_url": URL}; root.profile_var.set(URL)
root._profile_running = True; root._st = ""
root._start_profile_import()
chk("B9: Update profile while an import runs -> no second thread, status says it will run after; re-run remembered",
    started == [] and "already running" in root._st and getattr(root, "_profile_rerun", False) is True, (started, root._st))
root._profile_rerun = False
root._auto_profile_refresh()
chk("B9: startup refresh while an import runs -> skipped", started == [])
root._profile_running = False
root._auto_profile_refresh()
chk("startup refresh when idle -> ONE thread with (url,) — no key needed", len(started) == 1 and tuple(started[0]) == (URL,), started)
root._profile_running = False; started.clear(); root.cfg = {}
root._auto_profile_refresh()
chk("startup refresh with no link saved -> nothing", started == [])

# ---- 5) worker bodies (inline): B1 empty, B5 refused access, C6-adjacent guard, B9 rerun
import queue as _q, sqlite3
lh.DB_PATH = os.path.join(HOME, "lh.db")
_c = sqlite3.connect(lh.DB_PATH); _c.execute("CREATE TABLE my_collection(lock_id TEXT PRIMARY KEY, status TEXT)"); _c.commit(); _c.close()
lh.db = lambda: sqlite3.connect(lh.DB_PATH)
root.q = _q.Queue()
saved_profiles = []
lh.save_profile = lambda uid, own, wish: saved_profiles.append((uid, set(own), set(wish)))
root._phone_refresh_profile = lambda: None
def empty_import(url, cb, other=False):
    return set(), set(), lh.extract_profile_uid(url)
lh.import_lpu_profile = empty_import
root.cfg = {"profile_url": MY}; root._profile_running = True
root._profile_worker(MY)
msgs = list(root.q.queue)
chk("B1: manual import of an EMPTY profile SAVES it and reports 'empty' — no error popup",
    saved_profiles and saved_profiles[-1][0] == lh.extract_profile_uid(MY) and saved_profiles[-1][1] == set()
    and any(k == "popup_info" and "empty" in p[0].lower() for k, p in msgs)
    and not any(k == "popup_error" for k, p in msgs) and root._profile_running is False, msgs)
# v8.0.4: the box takes a NAME too — the worker resolves it off the UI thread
# and SAVES the canonical link, never the raw name (mirrors the phone).
FERF_UID = lh.extract_profile_uid(MY)
_orig_resolve = lh.resolve_collector
lh.resolve_collector = lambda raw, cb=None: (FERF_UID, "Ferf")
lh.import_lpu_profile = lambda url, cb, other=False: ({"o1", "o2"}, {"w1"}, lh.extract_profile_uid(url))
root.q = _q.Queue(); saved_profiles.clear(); root.cfg = {}; root._profile_running = True
root._profile_worker("Ferf")
msgs = list(root.q.queue)
_saved_url = root.cfg.get("profile_url", "")
chk("a NAME resolves in the worker and is stored as the canonical link, not 'Ferf'",
    _saved_url == "https://lpubelts.com/#/profile/" + FERF_UID + "?collection=Any"
    and root.cfg.get("profile_uid") == FERF_UID
    and saved_profiles and saved_profiles[-1][0] == FERF_UID
    and any(k == "profile_loaded" and p == _saved_url for k, p in msgs), (_saved_url, root.cfg))
lh.resolve_collector = _orig_resolve
lh.import_lpu_profile = empty_import                 # restore for the sections below
_c = sqlite3.connect(lh.DB_PATH); _c.execute("INSERT INTO my_collection VALUES('x','wishlist')"); _c.commit(); _c.close()
root.q = _q.Queue(); saved_profiles.clear(); root._profile_running = True
root._auto_profile_worker(MY)
msgs = list(root.q.queue)
chk("B1: silent startup refresh with an empty answer KEEPS the saved collection and says so",
    saved_profiles == [] and any(k == "status" and "keeping" in str(p) for k, p in msgs) and root._profile_running is False, msgs)
_c = sqlite3.connect(lh.DB_PATH); _c.execute("DELETE FROM my_collection"); _c.commit(); _c.close()
root.q = _q.Queue(); saved_profiles.clear()
root._auto_profile_worker(MY)
chk("B1: silent refresh, empty answer, nothing saved locally -> saved normally", saved_profiles and saved_profiles[-1][1] == set(), saved_profiles)
def rej_import(url, cb, other=False):
    raise lh.ProfileKeyRejected("LPU's profile service refused Lock Hunter's access (HTTP 401). …check for updates")
lh.import_lpu_profile = rej_import
root.q = _q.Queue(); root._auto_profile_worker(MY)
msgs = list(root.q.queue)
chk("B5: the service refusing the app token -> 'lpu_access_refused' message + status", any(k == "lpu_access_refused" for k, p in msgs) and any(k == "status" for k, p in msgs), msgs)
def net_import(url, cb, other=False):
    raise lh.ProfileApiError("couldn't reach the LPU profile service (offline)")
lh.import_lpu_profile = net_import
root.q = _q.Queue(); root._auto_profile_worker(MY)
msgs = list(root.q.queue)
chk("B5: an ordinary failure (offline) stays status-only", not any(k == "lpu_access_refused" for k, p in msgs) and any(k == "status" for k, p in msgs), msgs)
shown = []
lh.messagebox.showerror = lambda title, body: shown.append((title, body))
root._lpu_key_warned = False
root.q = _q.Queue(); root.q.put(("lpu_access_refused", "LPU's profile service refused Lock Hunter's access (HTTP 401)"))
root._poll_once()
chk("B5: UI thread shows ONE plain error (no key dialog to offer any more)", len(shown) == 1 and "refused" in shown[0][0].lower() and "HTTP 401" in shown[0][1] and "untouched" in shown[0][1], shown)
root.q.put(("lpu_access_refused", "again")); root._poll_once()
chk("B5: ...and only once per session", len(shown) == 1)
def other_import(url, cb, other=False):
    return {"a"}, {"b"}, "OLDMEMBER_uid_000000000001"
lh.import_lpu_profile = other_import
root.cfg = {"profile_url": MY}; saved_profiles.clear(); root.q = _q.Queue()
root._auto_profile_worker("https://lpubelts.com/#/profile/OLDMEMBER_uid_000000000001")
msgs = list(root.q.queue)
chk("refresh result for a member other than the saved link is NOT saved (link changed mid-flight)",
    saved_profiles == [] and any(k == "status" and "link changed" in str(p) for k, p in msgs), msgs)
lh.import_lpu_profile = empty_import
root.q = _q.Queue(); root._profile_rerun = True; root._profile_running = True
root._auto_profile_worker(MY)
msgs = list(root.q.queue)
chk("B9: worker end with a pending request -> queues 'profile_rerun' once, flag cleared", [k for k, p in msgs].count("profile_rerun") == 1 and root._profile_rerun is False, msgs)
reran = []
_orig_spi = root._start_profile_import
root._start_profile_import = lambda: reran.append(1)
root.q = _q.Queue(); root.q.put(("profile_rerun", None)); root._poll_once()
chk("B9: UI thread runs the re-requested import", reran == [1])
root._start_profile_import = _orig_spi

# ---- 6) Compare needs nothing extra: paste a link, worker starts
root.cfg = {"profile_url": MY}; calls.clear(); started.clear()
root.compare_url_var = tk.StringVar(value="https://lpubelts.com/#/profile/CMPUID_other_0002")
root._compare_running = False
_c = sqlite3.connect(lh.DB_PATH); _c.execute("INSERT INTO my_collection VALUES('x','wishlist')"); _c.commit(); _c.close()
for attr in ("compare_btn", "compare_msg_var", "compare_count_var", "compare_who_var"):
    setattr(root, attr, types.SimpleNamespace(config=lambda **k: None, set=lambda *a: None, get=lambda: ""))
root.compare_tree = types.SimpleNamespace(get_children=lambda: [], delete=lambda *a: None)
root.status = types.SimpleNamespace(set=lambda s: None)
root._lpu_connect = lambda reason="", run_import=True: (calls.append((reason, run_import)), False)[1]
try:
    root._start_compare(); ok_run = True
except Exception as ex:
    ok_run = False; err = ex
chk("Compare: paste a link -> worker started, no dialog of any kind", ok_run and calls == [] and len(started) == 1, (calls, started, None if ok_run else err))

# ---- 7) Settings dialog — section "LPU profile", Connect/Change…, no key items
root.status = types.SimpleNamespace(set=lambda s: setattr(root, "_st", s))
root.walled_var = tk.BooleanVar(value=False); root.phone_var = tk.BooleanVar(value=False)
for n in ("_toggle_walled_ext", "_toggle_phone", "_walled_setup_dialog", "_phone_setup_dialog",
          "_update_walled_status", "_update_phone_status", "_prompt_api_key"):
    setattr(root, n, lambda *a, **k: None)
root.cfg = {"profile_url": URL, "profile_uid": "UbhgAjZIuLauV1dw2G4QsocHIk83"}
root._settings_dialog(); root.update()
win = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
texts = []
for w in all_widgets(win):
    try: texts.append(str(w.cget("text")))
    except Exception: pass
chk("Settings section is titled 'LPU profile'", "LPU profile" in texts, texts)
chk("no 'API key' section/labels for LPU left (only the Claude one)", not any(("LPU" in t and "API key" in t) for t in texts) and "Remove key" not in texts and not any("Get my key" in t for t in texts), texts)
chk("button reads 'Connect/Change…' and the label names the connected profile", any("Connect/Change" in t for t in texts) and any("connected: profile UbhgAjZIuLauV1dw2G4QsocHIk83" in t for t in texts), texts)
# a successful import updates the label while Settings is open
root.cfg["profile_uid"] = "OTHER_00000000000000000000"; root._lpu_link_lbl.config(text=root._lpu_link_status())
root.cfg["profile_uid"] = "UbhgAjZIuLauV1dw2G4QsocHIk83"
root.q = _q.Queue(); root.q.put(("profile_loaded", None)); root._poll_once()
chk("'profile_loaded' refreshes the open Settings label", root._lpu_link_lbl.cget("text") == "connected: profile UbhgAjZIuLauV1dw2G4QsocHIk83", root._lpu_link_lbl.cget("text"))
try: win.grab_release()
except Exception: pass
win.destroy(); root.update()
print(f"\nRESULT: {P} passed, {F} failed")
root.destroy()
sys.exit(1 if F else 0)
