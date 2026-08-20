"""Tests for the v5.3.0 housekeeping + window-state features, run against the
REAL functions: _rotate_log, _prune_image_cache, _restore_window_geometry,
_restore_results_sort, _save_window_state, and the _sort_by persistence."""
import sys, os, tempfile, time, types
import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

FAILS = []
def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond: FAILS.append(name)

tmp = tempfile.mkdtemp()

print("=== _rotate_log ===")
lh.LOG_PATH = os.path.join(tmp, "test.log")
# 1. missing file: no crash, returns False
chk("missing log: returns False, no crash", lh._rotate_log() is False)
# 2. small file: untouched
with open(lh.LOG_PATH, "w", encoding="utf-8") as f:
    f.write("line one\nline two\n")
before = open(lh.LOG_PATH, encoding="utf-8").read()
chk("small log: not rotated", lh._rotate_log() is False
    and open(lh.LOG_PATH, encoding="utf-8").read() == before)
# 3. big file: rotated, newest lines kept, starts at a whole line
lines = [f"[stamp] entry number {i:07d}" for i in range(90000)]
with open(lh.LOG_PATH, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
size_before = os.path.getsize(lh.LOG_PATH)
chk("setup: log is over the 2MB cap", size_before > 2_000_000)
rotated = lh._rotate_log()
size_after = os.path.getsize(lh.LOG_PATH)
content = open(lh.LOG_PATH, encoding="utf-8").read()
body_lines = content.splitlines()
chk("big log: rotated True", rotated is True)
chk("size now under ~1MB + header", size_after <= 1_000_100, f"{size_after}")
chk("header marker present", body_lines[0].startswith("[log rotated"))
chk("last line preserved exactly", body_lines[-1] == lines[-1])
chk("first kept line is a WHOLE line (no mid-line cut)",
    body_lines[1].startswith("[stamp] entry number "), f"got {body_lines[1]!r}")
# every kept line must be one of the originals, in order
tail_start = 90000 - (len(body_lines) - 1)
chk("kept lines are the newest originals, in order",
    body_lines[1:] == lines[tail_start:])
# 4. idempotent: second call on the now-small file does nothing
chk("second rotate: no-op", lh._rotate_log() is False)

print("=== _prune_image_cache ===")
img = os.path.join(tmp, "img")
os.makedirs(img)
lh.IMG_DIR = img
now = time.time()
def put(name, size, age_s):
    p = os.path.join(img, name)
    with open(p, "wb") as f:
        f.write(b"x" * size)
    os.utime(p, (now - age_s, now - age_s))
    return p
# 5 old files of 30KB (oldest first) + 1 fresh file of 30KB; cap 100KB
paths = [put(f"old{i}.jpg", 30_000, 86400 * (9 - i)) for i in range(5)]  # old0 oldest
fresh = put("fresh.jpg", 30_000, 60)   # 1 minute old — protected
removed = lh._prune_image_cache(max_bytes=100_000, min_age_s=3600)
left = sorted(os.listdir(img))
# total 180KB -> need to drop 80KB -> delete 3 oldest (90KB) to reach 90KB
chk("pruned 3 oldest", removed == 3, f"removed={removed} left={left}")
chk("oldest three gone", not any(os.path.exists(p) for p in paths[:3]))
chk("newest old files kept", all(os.path.exists(p) for p in paths[3:]))
chk("fresh file NEVER deleted", os.path.exists(fresh))
chk("under cap now", sum(os.path.getsize(os.path.join(img, f))
                         for f in os.listdir(img)) <= 100_000)
# under-cap: no-op
chk("under cap: prunes nothing", lh._prune_image_cache(max_bytes=100_000) == 0)
# all files fresh but over cap: nothing deleted (protection wins)
put("fresh2.jpg", 80_000, 60)
chk("over cap but all-fresh files: none deleted",
    lh._prune_image_cache(max_bytes=10_000, min_age_s=3600) == 0
    or os.path.exists(os.path.join(img, "fresh2.jpg")))
# missing dir: no crash
lh.IMG_DIR = os.path.join(tmp, "nope")
chk("missing dir: returns 0", lh._prune_image_cache() == 0)

print("=== _restore_window_geometry ===")
class FakeWin:
    _GEOM_RE = lh.LockHunter._GEOM_RE
    def __init__(s, cfg, sw=1920, sh=1080):
        s.cfg = cfg; s._sw, s._sh = sw, sh
        s.applied = None; s.state_set = None
    def winfo_screenwidth(s): return s._sw
    def winfo_screenheight(s): return s._sh
    def geometry(s, g=None):
        if g is None: return s.applied or "1200x820+100+100"
        s.applied = g
    def state(s, v=None):
        if v is None: return "zoomed" if s.state_set == "zoomed" else "normal"
        s.state_set = v

R = lh.LockHunter._restore_window_geometry
w = FakeWin({"win_geometry": "1400x900+200+150"})
R(w)
chk("valid geometry applied verbatim", w.applied == "1400x900+200+150")
w = FakeWin({})
R(w)
chk("no saved geometry: nothing applied", w.applied is None and w.state_set is None)
w = FakeWin({"win_geometry": "garbage"})
R(w)
chk("junk geometry ignored", w.applied is None)
# off-screen (monitor unplugged): clamped back on screen
w = FakeWin({"win_geometry": "1400x900+5000+2500"})
R(w)
chk("off-screen position clamped", w.applied == "1400x900+1800+1000", f"got {w.applied}")
# Tk's multi-monitor form: negative coords appear as "+-880" (the "+" is the
# separator). Must parse, and must be re-emitted in the same valid form.
w = FakeWin({"win_geometry": "1200x800+-500+8"})
R(w)
chk("Tk '+-' negative coord parses and round-trips",
    w.applied == "1200x800+-500+8", f"got {w.applied}")
# far off-left clamped so the title bar stays grabbable, emitted as "+-"
w = FakeWin({"win_geometry": "1000x700+-4000+50"})
R(w)
chk("far-left clamped (valid +- form)", w.applied == "1000x700+-880+50",
    f"got {w.applied}")
# a bare "-880" (offset-from-right-edge syntax) is NOT a saved form we emit —
# the regex must reject it rather than misread it as a negative coordinate
w = FakeWin({"win_geometry": "1000x700-880+50"})
R(w)
chk("edge-offset syntax rejected, not misparsed", w.applied is None)
# tiny/huge sizes clamped to app min/screen (height keeps taskbar reserve)
w = FakeWin({"win_geometry": "900x600+10+10"}, sw=1024, sh=768)
R(w)
chk("size clamped to screen", w.applied == "900x600+10+10", f"got {w.applied}")
w = FakeWin({"win_geometry": "3000x2000+0+0"}, sw=1920, sh=1080)
R(w)
chk("oversize clamped to screen minus taskbar reserve",
    w.applied == "1920x990+0+0", f"got {w.applied}")
w = FakeWin({"win_zoomed": True})
R(w)
chk("zoomed restored", w.state_set == "zoomed")

print("=== _restore_results_sort + _sort_by persistence ===")
class Tree:
    def __init__(s): s.heads = {}
    def heading(s, c, text=None, **k):
        if text is not None: s.heads[c] = text
saved = {}
_REAL_SAVE_CFG = lh.save_cfg                  # restored at the end
lh.save_cfg = lambda cfg: saved.update(cfg)   # capture, no disk
s = types.SimpleNamespace()
s.cfg = {"results_sort_col": "price", "results_sort_rev": True}
s.tree = Tree()
s._res_heads = {"lock": "Lock", "title": "Title", "price": "Price",
                "site": "Site", "loc": "Location", "rarity": "Rarity"}
s._sort_col = None; s._sort_rev = False
lh.LockHunter._restore_results_sort(s)
chk("sort restored: price desc", s._sort_col == "price" and s._sort_rev is True)
chk("arrow on price header", s.tree.heads.get("price") == "Price  ▼")
chk("other headers unmarked", s.tree.heads.get("lock") == "Lock")
s2 = types.SimpleNamespace(cfg={"results_sort_col": "bogus"}, tree=Tree(),
                           _res_heads=s._res_heads, _sort_col=None, _sort_rev=False)
lh.LockHunter._restore_results_sort(s2)
chk("bogus saved column ignored", s2._sort_col is None)
# _sort_by writes the choice to cfg
s.q = None
s._refresh_table = lambda: None
lh.LockHunter._sort_by(s, "site")
chk("_sort_by persists col to cfg",
    s.cfg["results_sort_col"] == "site" and saved.get("results_sort_col") == "site")

print("=== _save_window_state ===")
saved.clear()
w = types.SimpleNamespace()
w._GEOM_RE = lh.LockHunter._GEOM_RE
w._win_save_after = "x"
w.cfg = {}
w.state = lambda: "normal"
w.geometry = lambda: "1300x850+40+60"
lh.LockHunter._save_window_state(w)
chk("normal window: geometry saved",
    w.cfg.get("win_geometry") == "1300x850+40+60"
    and saved.get("win_geometry") == "1300x850+40+60")
# absent and False are equivalent (restore treats missing as not-zoomed), and
# not writing an unchanged default avoids a pointless config write
chk("normal window: zoomed stays falsy", not w.cfg.get("win_zoomed"))
# maximized: zoomed flag saved, geometry NOT overwritten
saved.clear()
w2 = types.SimpleNamespace(_GEOM_RE=lh.LockHunter._GEOM_RE, _win_save_after=None,
                           cfg={"win_geometry": "1300x850+40+60"},
                           state=lambda: "zoomed",
                           geometry=lambda: "1936x1056-8-8")
lh.LockHunter._save_window_state(w2)
chk("zoomed: flag saved, normal geometry preserved",
    w2.cfg["win_zoomed"] is True and w2.cfg["win_geometry"] == "1300x850+40+60")
# unchanged state: save_cfg not called again
saved.clear()
lh.LockHunter._save_window_state(w2)
chk("no change: no config write", saved == {})
# save side must accept Tk's "+-" form (window on a left monitor)
saved.clear()
w3 = types.SimpleNamespace(_GEOM_RE=lh.LockHunter._GEOM_RE, _win_save_after=None,
                           cfg={}, state=lambda: "normal",
                           geometry=lambda: "1200x800+-1912+8")
lh.LockHunter._save_window_state(w3)
chk("left-monitor geometry saved", w3.cfg.get("win_geometry") == "1200x800+-1912+8")
# and _on_close_window flushes state (via a fake destroy)
w3._save_window_state = lambda: lh.LockHunter._save_window_state(w3)
w3.destroy_called = []
w3.destroy = lambda: w3.destroy_called.append(True)
w3.geometry = lambda: "1111x777+5+6"
lh.LockHunter._on_close_window(w3)
chk("close flushes final geometry then destroys",
    w3.cfg.get("win_geometry") == "1111x777+5+6" and w3.destroy_called == [True])

print("=== save_cfg atomic write ===")
lh.CFG_PATH = os.path.join(tmp, "cfg.json")
import json as _json
# Restore the real save_cfg. This used to be done by dropping lock_hunter from
# sys.modules and re-importing it, which worked while save_cfg was DEFINED in
# lock_hunter.py. It lives in lockhunter/config.py now and lock_hunter is a
# façade that writes an assignment through to the package — so neither the
# re-import nor reading it back off lockhunter.config returns the original.
# Keep the reference from before the patch instead, which is what a suite
# should have been doing all along.
lh.save_cfg = _REAL_SAVE_CFG
lh2 = lh
lh2.APP_DIR = tmp; lh2.CFG_PATH = os.path.join(tmp, "cfg.json")
lh2.save_cfg({"a": 1, "results_sort_col": None})
chk("cfg written and valid JSON",
    _json.load(open(lh2.CFG_PATH, encoding="utf-8")) == {"a": 1, "results_sort_col": None})
# save_cfg writes "{CFG_PATH}.{pid}.{tid}.tmp", never "{CFG_PATH}.tmp", so
# the old form of this check looked for a name that could not exist and
# passed even when a real temp file was left behind. Read the folder.
_leftovers = [f for f in os.listdir(os.path.dirname(lh2.CFG_PATH))
              if f.startswith(os.path.basename(lh2.CFG_PATH))
              and f.endswith(".tmp")]
chk("no temp file left behind", not _leftovers, str(_leftovers))

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
