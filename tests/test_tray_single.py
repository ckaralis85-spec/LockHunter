"""Real-Tk test of tray-at-launch + single-instance (v6.2.8) and the v6.2.11
fixes B2 / B4 / B10 / B11 / C12, extracted from the shipped file, with a stub
pystray (no shell on this box)."""
import _paths
import os, sys, re, types, time, socket, threading, tempfile, importlib.util
# setdefault, not assignment: a hard ":99" overrode whatever display the
# caller had already arranged (run_tests.py's, or xvfb-run -a's), and on
# Windows/macOS there is no DISPLAY to set at all.
if os.name == "posix" and sys.platform != "darwin":
    os.environ.setdefault("DISPLAY", ":99")
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME
sys.argv = ["lock_hunter.py"]

# ---- stub pystray: icon becomes visible ~300ms after run_detached
class _Icon:
    def __init__(self, name, img, title, menu):
        self.visible=False; self.title=title; self._hwnd=0; self.stopped=False
        self._running=False; self.hidden_calls=0
    def run_detached(self):
        threading.Timer(0.3, self._show).start()
    def _show(self): self._running=True; self.visible=True
    def stop(self): self.stopped=True; self.visible=False; self._running=False
    def notify(self, *a): pass
class _Menu:
    def __init__(self,*items): self.items=items
class _MenuItem:
    def __init__(self,label,cb,default=False): self.label=label; self.cb=cb
sys.modules["pystray"] = types.SimpleNamespace(Icon=_Icon, Menu=_Menu, MenuItem=_MenuItem)
sys.modules["pystray._util"] = types.SimpleNamespace()   # makes _tray_probe "skip" -> True

spec = importlib.util.spec_from_file_location("lh", _paths.LOCK_HUNTER)
lh = importlib.util.module_from_spec(spec); sys.modules["lh"]=lh; spec.loader.exec_module(lh)
lh.APP_DIR = HOME; lh.CFG_PATH = os.path.join(HOME, "config.json")
lh.DB_PATH = os.path.join(HOME, "lh.db")
# a returning user: profile link saved (so no first-run modal), tier sync
# already offered, catalog will exist after init -> startup chores are silent
import json as _json
os.makedirs(HOME, exist_ok=True)
_json.dump({"profile_url": "https://lpubelts.com/#/profile/S131zvhcryUvHckhdkVboIDRQnF3?collection=Any",
            "profile_uid": "S131zvhcryUvHckhdkVboIDRQnF3", "tier_sync_offered": True,
            "lpu_token": "test-key",   # v6.2.9: a saved key keeps the connect dialog quiet at startup
            "tray_hint_shown": True, "update_check_at": "2099-01-01"}, open(lh.CFG_PATH, "w", encoding="utf-8"))

P=F=0
def chk(n,c,x=""):
    global P,F
    ok=bool(c); P+=ok; F+=(not ok); print(("  ok " if ok else "  FAIL ")+n+("" if ok else f"  {x}"))

def _close(s):
    try: s.shutdown(socket.SHUT_RDWR)
    except OSError: pass
    s.close(); time.sleep(0.2)

# ---- 1) single-instance primitives, no app needed
s1 = lh._single_instance_acquire()
chk("first launch acquires the port", s1 is not None)
chk("second launch cannot acquire", lh._single_instance_acquire() is None)
state = lh._SingleInstanceState()          # app not built yet (B2)
threading.Thread(target=lh._single_instance_serve, args=(s1, state), daemon=True).start()
r = lh._single_instance_signal()
chk("second launch signals and gets the running VERSION back (B4)", r == lh.VERSION, r)
time.sleep(0.2)
chk("B2: a knock BEFORE the window exists is answered and parked as pending", state.pending is True)
class _App: pass
app_stub = _App(); app_stub._tray_req = None
state.app = app_stub; state.pending = False
r = lh._single_instance_signal()
time.sleep(0.2)
chk("knock after the app exists -> 'open' request on the app", r == lh.VERSION and app_stub._tray_req == "open", (r, app_stub._tray_req))
# an OLD launcher (<= v6.2.10) speaks the bare hello and expects the bare OK
c = socket.create_connection(("127.0.0.1", lh._SINGLE_PORT), timeout=2); c.sendall(b"LOCKHUNTER SHOW\n")
got = c.recv(64); c.close(); time.sleep(0.2)
chk("B4 compat: an OLD launcher's bare hello gets the bare 'LOCKHUNTER OK' it expects", got == b"LOCKHUNTER OK\n", got)
_close(s1)

# an OLD primary (<= v6.2.10): answers only the bare hello, ignores the versioned one
old = socket.socket(); old.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
old.bind(("127.0.0.1", lh._SINGLE_PORT)); old.listen(5)
seen = []
def _old_primary():
    for _ in range(2):
        cc,_ = old.accept()
        try:
            g = cc.recv(64).strip(); seen.append(g)
            if g == b"LOCKHUNTER SHOW":
                cc.sendall(b"LOCKHUNTER OK\n")
                try: cc.recv(16)
                except OSError: pass
        finally: cc.close()
threading.Thread(target=_old_primary, daemon=True).start()
r = lh._single_instance_signal()
chk("B4 compat: an OLD primary is found (returns '' = older build), via versioned then bare hello",
    r == "" and seen[0].startswith(b"LOCKHUNTER SHOW v") and seen[1] == b"LOCKHUNTER SHOW", (r, seen))
_close(old)

# a NEWER primary answering with its own version
new = socket.socket(); new.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
new.bind(("127.0.0.1", lh._SINGLE_PORT)); new.listen(5)
def _new_primary():
    cc,_ = new.accept()
    try:
        cc.recv(64); cc.sendall(b"LOCKHUNTER OK v9.9.9\n")
        try: cc.recv(16)
        except OSError: pass
    finally: cc.close()
threading.Thread(target=_new_primary, daemon=True).start()
r = lh._single_instance_signal()
chk("B4: a different-version primary reports its version", r == "9.9.9", r)
_close(new)

# a foreign program on the port: connect + no valid reply -> None
foreign = socket.socket(); foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
foreign.bind(("127.0.0.1", lh._SINGLE_PORT)); foreign.listen(1)
def _foreign():
    for _ in range(2):
        cc,_ = foreign.accept(); cc.recv(64); cc.sendall(b"HTTP/1.0 400 nope\r\n\r\n"); cc.close()
threading.Thread(target=_foreign, daemon=True).start()
chk("foreign listener on the port -> start normally (None)", lh._single_instance_signal() is None)
_close(foreign)
chk("nobody listening -> start normally (None)", lh._single_instance_signal(timeout=0.5) is None)

# B4: the notice a launcher shows when versions differ (messagebox stubbed)
import tkinter as _tk
from tkinter import messagebox as _mb
shown = []
_mb.showinfo = lambda title, msg, **kw: shown.append((title, msg, kw))
lh._single_instance_notice("6.2.10")
lh._single_instance_notice("")
lh._single_instance_notice("9.9.9")
chk("B4 notice: older copy running -> names it, says how to switch",
    len(shown) == 3 and "v6.2.10" in shown[0][1] and "Exit" in shown[0][1] and f"v{lh.VERSION}" in shown[0][1], shown[:1])
chk("B4 notice: pre-6.2.11 copy running -> 'older' wording", "older" in shown[1][1].lower() and "Exit" in shown[1][1], shown[1:2])
chk("B4 notice: NEWER copy running -> 'nothing to do' wording", "NEWER" in shown[2][1] and "nothing to do" in shown[2][1], shown[2:])
chk("B4 notice: box is parented to a topmost root (stays above the window the knock just raised)", all(k.get("parent") is not None for _t, _m, k in shown))

# ---- 2) the real app: tray icon at launch, wake-up via the poll
for _fn in ("_start_sync", "_auto_update_check", "_start_bazaar_watch", "_maybe_offer_tier_sync"):
    setattr(lh.LockHunter, _fn, lambda self, *a, **k: None)
app = lh.LockHunter()
app.update()
t0=time.time()
while time.time()-t0 < 4:
    app.update(); time.sleep(0.05)
    ic = getattr(app, "_tray_icon", None)
    if ic is not None and ic.visible and getattr(app, "_tray_confirmed", False): break
ic = getattr(app, "_tray_icon", None)
chk("tray icon created at launch (no X click)", ic is not None and ic.visible, ic)
chk("B10: launch icon confirmed by the timer probe (_tray_confirmed)", getattr(app, "_tray_confirmed", False) is True)
chk("window still shown after launch (not hidden by the launch icon)", app.state() in ("normal","zoomed"), app.state())
# hide via X (as the WM would), then wake it via a 'second launch'
app._on_close_to_tray()
for _ in range(10): app.update(); time.sleep(0.05)
chk("X hides to tray (withdrawn)", app.state()=="withdrawn", app.state())
sock = lh._single_instance_acquire()
chk("app-side listener can bind (port free again)", sock is not None)
lh._SINGLE.app = app
threading.Thread(target=lh._single_instance_serve, args=(sock, lh._SINGLE), daemon=True).start()
chk("second launch handshake OK against the real app", lh._single_instance_signal() == lh.VERSION)
t0=time.time()
while time.time()-t0 < 3 and app.state()=="withdrawn":
    app.update(); time.sleep(0.05)
chk("hidden window restored by the second launch", app.state() in ("normal","zoomed"), app.state())
# B2: a knock parked before the app existed is drained by the poll
app._on_close_to_tray()
for _ in range(10): app.update(); time.sleep(0.05)
lh._SINGLE.pending = True
t0=time.time()
while time.time()-t0 < 3 and app.state()=="withdrawn":
    app.update(); time.sleep(0.05)
chk("B2: a knock parked during startup is drained by _tray_poll (window restored)", app.state() in ("normal","zoomed") and lh._SINGLE.pending is False, (app.state(), lh._SINGLE.pending))
# tray "Open" while already visible must not error, and stays visible
app._tray_req = "open"
for _ in range(15): app.update(); time.sleep(0.05)
chk("'open' on a visible window is harmless", app.state() in ("normal","zoomed"), app.state())

# ---- 3) B10: X path always asks the shell; a rejected icon is dropped, never hides the window
icon_ok = app._tray_icon
_orig_probe = lh.LockHunter._tray_probe
lh.LockHunter._tray_probe = lambda self, icon: False
r = app._tray_start(wait=True)
chk("B10a: X path with a shell-rejected icon -> False, icon dropped to _tray_dead, not confirmed",
    r is False and app._tray_icon is None and icon_ok in app._tray_dead and not app._tray_confirmed and icon_ok.stopped, (r, app._tray_icon, app._tray_dead))
lh.LockHunter._tray_probe = _orig_probe
# safety net: window hidden + a late failure -> window comes back
app.withdraw(); app.update()
app._tray_icon = _Icon("x", None, "t", None); app._tray_icon.visible = True
app._tray_fail("late failure")
for _ in range(5): app.update(); time.sleep(0.05)
chk("B10 safety net: _tray_fail on a hidden window shows the window again", app.state() in ("normal","zoomed"), app.state())
# B11: reap — a dropped icon that came alive later gets stopped; one that never ran is kept for exit
dead_alive = _Icon("a", None, "t", None); dead_alive._running = True; dead_alive.visible = True
dead_never = _Icon("n", None, "t", None)
app._tray_dead = [dead_alive, dead_never]
app._tray_reap_dead()
chk("B11: _tray_reap_dead stops a stray icon that came alive and keeps the never-ready one",
    dead_alive.stopped and dead_alive.visible is False and app._tray_dead == [dead_never], (dead_alive.stopped, app._tray_dead))
# rebuild a fresh icon; confirm; then _tray_shutdown takes EVERYTHING down
sys.modules["pystray"].Icon = _Icon
app._tray_start_at_launch()
t0=time.time()
while time.time()-t0 < 4 and not getattr(app, "_tray_confirmed", False):
    app.update(); time.sleep(0.05)
cur = app._tray_icon
chk("fresh launch icon confirmed again", cur is not None and cur.visible and app._tray_confirmed)
app._tray_shutdown()
chk("B11: _tray_shutdown deletes+stops the current icon AND the abandoned ones, synchronously",
    cur.stopped and cur.visible is False and dead_never.stopped and dead_never.visible is False
    and app._tray_icon is None and app._tray_dead == [] and not app._tray_confirmed, (cur.stopped, dead_never.stopped))
# tray failure path: icon never becomes visible -> dropped, X closes
class _NeverIcon(_Icon):
    def run_detached(self): pass
sys.modules["pystray"].Icon = _NeverIcon
app._tray_start_at_launch()
t0=time.time()
while time.time()-t0 < 4 and getattr(app,"_tray_icon",None) is not None:
    app.update(); time.sleep(0.05)
chk("launch icon that never appears is dropped (X will close normally)", getattr(app,"_tray_icon",None) is None)
chk("B11: ...and kept on _tray_dead so exit can still take it down", len(app._tray_dead) == 1 and isinstance(app._tray_dead[0], _NeverIcon))

# ---- 4) C12: a modal dialog holding the grab
sys.modules["pystray"].Icon = _Icon
app._tray_start_at_launch()
t0=time.time()
while time.time()-t0 < 4 and not getattr(app, "_tray_confirmed", False):
    app.update(); time.sleep(0.05)
dlg = _tk.Toplevel(app); dlg.transient(app)
dlg.grab_set(); app.update()
bells = []
app.bell = lambda *a, **k: bells.append(1)
app._on_close_to_tray()
for _ in range(5): app.update(); time.sleep(0.05)
chk("C12: X while a modal holds the grab -> beep, window NOT hidden", app.state() in ("normal","zoomed") and bells == [1], (app.state(), bells))
closed = []
_orig_close = lh.LockHunter._on_close_window
lh.LockHunter._on_close_window = lambda self: closed.append(1)
app._tray_req = "exit"
t0=time.time()
while time.time()-t0 < 2 and dlg.winfo_exists():
    app.update(); time.sleep(0.05)
chk("C12: tray Exit while a modal is up -> the dialog is closed first, exit kept pending",
    not dlg.winfo_exists() and getattr(app, "_tray_exit_pending", False) is True and closed == [], (dlg.winfo_exists(), closed))
t0=time.time()
while time.time()-t0 < 2 and not closed:
    app.update(); time.sleep(0.05)
chk("C12: ...and completes on the next poll once nothing holds the grab", closed == [1], closed)
lh.LockHunter._on_close_window = _orig_close
# a Tcl-only window holding the grab (what a ttk Combobox popdown looks like to Tk:
# grab_current() raises KeyError for it) — X beeps; tray Exit releases it and completes
app.tk.call("toplevel", ".tclonly"); app.tk.call("grab", "set", ".tclonly"); app.update()
bells.clear()
app._on_close_to_tray()
for _ in range(5): app.update(); time.sleep(0.05)
chk("C12: X while a Tcl-only window (Combobox popdown) holds the grab -> beep, not hidden, no exception",
    app.state() in ("normal","zoomed") and bells == [1], (app.state(), bells))
closed2 = []
lh.LockHunter._on_close_window = lambda self: closed2.append(1)
app._tray_exit_pending = False
app._tray_req = "exit"
app.after(50, app._tray_poll)     # the poll stopped re-arming after the (stubbed) close above
t0=time.time()
while time.time()-t0 < 3 and not closed2:
    app.update(); time.sleep(0.05)
chk("C12: tray Exit with a Tcl-only grab -> grab released, exit completes", closed2 == [1] and not str(app.tk.call("grab", "current", app._w)), (closed2, str(app.tk.call("grab","current",app._w))))
lh.LockHunter._on_close_window = _orig_close
try: app.tk.call("destroy", ".tclonly")
except Exception: pass
# real close: _on_close_window shuts the tray down
cur = app._tray_icon
_close(sock)
try: app._on_close_window()
except Exception as ex: chk("close raised", False, ex)
chk("B11: the real close (_on_close_window) takes the icon down synchronously", cur is not None and cur.stopped and cur.visible is False)
print(f"\nRESULT: {P} passed, {F} failed")
sys.exit(1 if F else 0)
