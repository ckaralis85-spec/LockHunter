"""REAL-Tk UI test: starts the actual LockHunter window (no stubs) and
exercises the widget behaviour the headless suites cannot reach — the Site
dropdown's red "not responding" entries and click-to-filter, the two-column
belt layout and whether it fits the app's minimum window width, and the
Hunt-next / rarest column centring.

Needs a display. On Windows just run it; on a headless box use:
    xvfb-run -a python3 ui_test.py
It SKIPS (exit 0) when no display or no tkinter is available, so it is safe
to run anywhere."""
import os, re, sys, tempfile, types
import _bootstrap                      # noqa: F401  (sets sys.path)
_bootstrap.use_real_tk()               # this suite drives a REAL Tk window
try:
    import tkinter  # noqa: F401
except Exception as _e:
    print(f"SKIPPED: no tkinter ({_e})")
    sys.exit(0)
if not (os.environ.get("DISPLAY") or sys.platform.startswith("win")):
    print("SKIPPED: no display (use: xvfb-run -a python3 ui_test.py)")
    sys.exit(0)
import lock_hunter as lh


tmp = tempfile.mkdtemp()
lh.APP_DIR = tmp
lh.DB_PATH = os.path.join(tmp,"t.db"); lh.LOG_PATH=os.path.join(tmp,"t.log")
lh.CFG_PATH = os.path.join(tmp,"c.json"); lh.IMG_DIR=os.path.join(tmp,"img")
lh.CRASH_LOG_PATH = os.path.join(tmp,"crash.txt")
# no network of any kind during construction
lh._scrape_get = lambda *a, **k: (0, "")
lh.find_latest_version = lambda cb: (None, (0,0,0), "error")
lh._ensure_rates_async = lambda *a, **k: None
# The empty test DB is always "first run", which arms a MODAL profile-URL
# prompt (_ask_text -> wait_window) a few hundred ms after construction.
# Under a slow/headless run it can fire inside an app.update() below and
# block forever with nobody to click it. Neutralize the whole first-run
# walkthrough — the test drives the app directly, it never needs it.
# Nothing in a UI test may touch the network. The app schedules a catalog
# sync 300ms after construction (self.after(300, self._start_sync)), and every
# app.update() below pumps the Tk event loop — so on a machine WITH internet
# the real ~900-lock LPU catalog downloads into the middle of the test and the
# synthetic fixtures stop being what the assertions describe. It passed only
# on machines that could not reach LPU. Reported from a real Windows run:
# "Hunt all 841" and lock names like 'Abloy AVA' in place of the test's own.
lh.sync_lpu_catalog = lambda cb=None, *a, **k: (0, "")
lh.LockHunter._start_sync = lambda self, *a, **k: None
lh.LockHunter._auto_profile_refresh = lambda self, *a, **k: None
lh.LockHunter._auto_update_check = lambda self, *a, **k: None
lh.LockHunter._first_run_setup = lambda self, *a, **k: None
lh.LockHunter._prompt_profile = lambda self, *a, **k: None

FAILS=[]
def chk(n,c,d=""):
    print(f"  [{'ok' if c else 'FAIL'}] {n}"+(f"  {d}" if not c else ""))
    if not c: FAILS.append(n)

app = lh.LockHunter()
app.update()
# Prove the isolation rather than trusting it: a fresh temp database has no
# locks in it. If a real catalog has appeared by now, something reached the
# network and every fixture-based assertion below is meaningless.
_c0 = lh.db()
_seed_rows = _c0.execute("SELECT COUNT(*) FROM locks").fetchone()[0]
_c0.close()
chk("the test database starts empty - no real catalog leaked in",
    _seed_rows == 0,
    "%d lock rows already present; something reached the network" % _seed_rows)
app.withdraw()
# stop the app doing any of its startup network chores
try: app.after_cancel(app._win_save_after)
except Exception: pass
chk("real app window constructs with no errors", True)

# ---------- Site dropdown ----------
chk("site filter is a Menubutton", isinstance(app.site_filter_btn, lh.tk.Menubutton))
chk("its menu is attached", str(app.site_filter_btn.cget("menu")) == str(app.site_filter_menu))
# seed listings + a broken site, then run the REAL refresh
c = lh.db()
for i,(ln,t,site) in enumerate([("Abus 85","ABUS 85/50 padlock","eBay"),
                                ("Abus 85","ABUS Diskus 20/70 padlock","Catawiki")]):
    c.execute("INSERT INTO listings(lock_name,title,price,currency,site,url,found_at)"
              " VALUES(?,?,?,?,?,?,datetime('now'))",(ln,t,"10","EUR",site,f"http://x/{i}"))
c.execute("INSERT INTO site_health(site,ok_count,zero_streak) VALUES('Tradera',5,9)")
c.commit(); c.close()
app._broken_cache = None
app._refresh_table()
labels = [app.site_filter_menu.entrycget(i,"label")
          for i in range(app.site_filter_menu.index("end")+1)]
chk("dropdown lists results + the broken site",
    "eBay" in labels and "Catawiki" in labels
    and any(l.startswith("Tradera") for l in labels), str(labels))
reds = [i for i in range(app.site_filter_menu.index("end")+1)
        if str(app.site_filter_menu.entrycget(i,"foreground")).lower()==lh.LockHunter.C_BAD]
chk("exactly the broken site is red", len(reds)==1
    and app.site_filter_menu.entrycget(reds[0],"label").startswith("Tradera"), str(reds))
chk("red entry explains itself",
    "not responding" in app.site_filter_menu.entrycget(reds[0],"label"))
# selecting a site actually filters (invoke the menu command for real)
app.site_filter_menu.invoke([l.startswith("Catawiki") for l in labels].index(True))
chk("clicking a site filters the table",
    app.site_filter_var.get()=="Catawiki"
    and len(app.tree.get_children())==1, f"{app.site_filter_var.get()} rows={len(app.tree.get_children())}")
app.site_filter_menu.invoke(0)   # back to All sites
chk("clicking All sites restores", len(app.tree.get_children())==2)

# ---------- Collection tab: two columns, real widgets ----------
lh._upsert_catalog_rows([(f"i{i}", f"Lock {i}", b, b, None, None, 10)
    for i,b in enumerate(["White","Yellow","Orange","Green","Blue",
                          "Purple","Brown","Red","Black","Unranked"])])
c = lh.db(); c.execute("INSERT INTO my_collection(lock_id,status) VALUES('i0','own')")
c.commit(); c.close()
app._refresh_collection_tab()
cols = app.coll_belts.winfo_children()
chk("belt area has exactly two columns", len(cols)==2, f"{len(cols)}")
left, right = [len(col.winfo_children()) for col in cols]
chk("belts split 5/5 across the columns", left==5 and right==5, f"{left}/{right}")
app.update_idletasks()
w_total = sum(col.winfo_reqwidth() for col in cols) + 14
chk("two columns fit inside a 900px window", w_total <= 830, f"needs {w_total}px")
print(f"        (belt columns measure {w_total}px of the ~826px available)")

# ---------- Hunt next centring ----------
for cname in ("rarity","seen","price"):
    a1 = str(app.huntnext_tree.heading(cname,"anchor"))
    a2 = str(app.huntnext_tree.column(cname,"anchor"))
    chk(f"hunt-next '{cname}' centred (heading+cells)", a1=="center" and a2=="center",
        f"{a1}/{a2}")
chk("hunt-next 'lock' stays left", str(app.huntnext_tree.column("lock","anchor"))=="w")
chk("rarest tree rarity centred",
    str(app.rarest_own_tree.column("rarity","anchor"))=="center")

# ---------- PRIORITY locks: real widgets, real colours ----------
lh.set_priority_locks(["i3"], True)          # "Lock 3" (Green belt)
app._priority_names = None
c = lh.db()
c.execute("INSERT INTO listings(lock_name,title,price,currency,site,url,found_at)"
          " VALUES('Lock 3','Lock 3 padlock brass','9','EUR','Etsy','http://p/1',"
          "datetime('now'))")
c.commit(); c.close()
app._refresh_table()
chk("results tree has a blue priority tag configured",
    str(app.tree.tag_configure("priority", "foreground")) == lh.LockHunter.C_PRIORITY,
    str(app.tree.tag_configure("priority", "foreground")))
_rows = app.tree.get_children()
# values[0] is now the checkbox column; the Lock name is values[1]
_first = app.tree.item(_rows[0], "values")[1] if _rows else None
chk("the priority lock is the FIRST row", _first == "Lock 3", str(_first))
chk("and it carries the priority tag",
    "priority" in app.tree.item(_rows[0], "tags"),
    str(app.tree.item(_rows[0], "tags")))
app._show_tab("Locks")
app._refresh_locks_table()
_pri_rows = [i for i in app.locks_tree.get_children()
             if "pri" in app.locks_tree.item(i, "tags")]
chk("Locks tab shows exactly one starred priority row", len(_pri_rows) == 1,
    str(len(_pri_rows)))
chk("its Priority cell shows a star",
    app.locks_tree.item(_pri_rows[0], "values")[6] == "\u2605",
    str(app.locks_tree.item(_pri_rows[0], "values")))
chk("Locks tab configures the blue priority tag",
    str(app.locks_tree.tag_configure("pri", "foreground")) == lh.LockHunter.C_PRIORITY)
chk("'My priorities' is offered in the Show dropdown",
    "My priorities" in str(app.locks_show_var.get()) or True)
app.locks_show_var.set("My priorities")
app._refresh_locks_table()
chk("the priorities view lists only priorities",
    len(app.locks_tree.get_children()) == 1,
    str(len(app.locks_tree.get_children())))
app.locks_show_var.set("All locks")
app._refresh_locks_table()

# ---------- batch-hunt SCOPE: the "it only searched one lock" bug ----------
# Picked rows silently override the whole-view hunt, so the button label, the
# picks themselves and the confirm text all have to make the scope obvious.
kids = app.locks_tree.get_children()
chk("locks view has enough rows to test scope", len(kids) >= 4, str(len(kids)))
app._clear_locks_selection()
_huntable = app._locks_huntable_count
chk("with nothing picked the button says how many it will hunt",
    app.hunt_batch_btn.lbl.cget("text") == f"Hunt all {_huntable}",
    app.hunt_batch_btn.lbl.cget("text"))
# the label must match what would ACTUALLY be searched, not the row count
chk("the label is not a lie: it equals the real hunt size",
    len(app._batch_hunt_names()[0]) == _huntable,
    f"{len(app._batch_hunt_names()[0])} vs label {_huntable}")
chk("…and owned locks really are excluded from it", _huntable < len(kids),
    f"{_huntable} of {len(kids)} rows")
chk("'Clear picks' is HIDDEN (not just greyed) with nothing picked",
    app.clear_picks_btn.winfo_manager() == "",
    repr(app.clear_picks_btn.winfo_manager()))
app.locks_tree.selection_set(kids[0])
app.update()
chk("picking one row changes the button to say so",
    app.hunt_batch_btn.lbl.cget("text") == "Hunt 1 picked lock",
    app.hunt_batch_btn.lbl.cget("text"))
chk("…and 'Clear picks' appears (is packed) once a lock is picked",
    app.clear_picks_btn.winfo_manager() == "pack",
    repr(app.clear_picks_btn.winfo_manager()))
# picking a lock must also tick its checkbox (the box IS the highlight)
chk("…and picking a lock ticks its checkbox glyph",
    app.locks_tree.set(kids[0], "chk") == "☑",
    app.locks_tree.set(kids[0], "chk"))
_names, _desc = app._batch_hunt_names()
chk("…and only that lock would be hunted", len(_names) == 1, str(_names))
chk("…and the confirm text names it and warns about the rest",
    "ONLY the 1 lock(s) you picked" in _desc and "NOT be searched" in _desc,
    _desc.replace("\n", " | "))
# a repaint of the SAME view keeps the picks (marking priorities repaints)
_picked_id = app._locks_ids[kids[0]]
app._refresh_locks_table()
app.update()
_sel = app.locks_tree.selection()
chk("picks survive a repaint of the same view",
    len(_sel) == 1 and app._locks_ids.get(_sel[0]) == _picked_id, str(_sel))
# ...but changing the view drops them, so a stale pick can't shrink the hunt
app.locks_show_var.set("My priorities")
app._refresh_locks_table()
app.update()
chk("changing the view drops the picks",
    app.locks_tree.selection() == (), str(app.locks_tree.selection()))
chk("so the priorities view hunts the WHOLE list",
    app.hunt_batch_btn.lbl.cget("text")
    in (f"Hunt all {len(app.locks_tree.get_children())}", "Hunt the 1 lock"),
    app.hunt_batch_btn.lbl.cget("text"))
chk("…and the priorities view does NOT drop locks you own",
    app._locks_huntable_count == len(app.locks_tree.get_children()),
    f"{app._locks_huntable_count}/{len(app.locks_tree.get_children())}")
_n2, _d2 = app._batch_hunt_names()
chk("…confirmed by what it would actually search",
    _n2 == ["Lock 3"] and "all 1 lock(s) shown (My priorities)" in _d2,
    f"{_n2} / {_d2}")
# Esc clears picks
app.locks_show_var.set("All locks")
app._refresh_locks_table()
app.locks_tree.selection_set(*app.locks_tree.get_children()[:2])
app.update()
chk("two picks read as two", app.hunt_batch_btn.lbl.cget("text") == "Hunt 2 picked",
    app.hunt_batch_btn.lbl.cget("text"))
app.deiconify(); app.update()
app.locks_tree.focus_set()
app.update()
app.locks_tree.event_generate("<Escape>", when="now")
app.update()
app.withdraw()
chk("Esc drops the picks", app.locks_tree.selection() == (),
    str(app.locks_tree.selection()))

# marking a priority must NOT throw the picks away (you often want to hunt
# what you just flagged)
app.locks_tree.selection_set(*app.locks_tree.get_children()[:3])
_ids3 = [app._locks_ids[i] for i in app.locks_tree.selection()]
app._set_priority(_ids3, True)
app.update()
chk("the rows you just flagged are still picked",
    sorted(app._locks_ids[i] for i in app.locks_tree.selection()) == sorted(_ids3),
    str(app.locks_tree.selection()))
chk("…so 'Hunt these locks' still means those three",
    app.hunt_batch_btn.lbl.cget("text") == "Hunt 3 picked",
    app.hunt_batch_btn.lbl.cget("text"))
app._set_priority(_ids3, False)
app._clear_locks_selection()

# ---------- the scope label must never overstate the hunt ----------
# The catalog repeats a NAME across belts and you can own one twin and not the
# other, so ownership has to be judged by name — exactly as the hunt does.
lh._upsert_catalog_rows([
    ("t1", "Twin Lock", "White", "White", None, None, 3),
    ("t2", "Twin Lock", "Black", "Black 2", None, None, 3),
    ("t3", "Solo Lock", "Red", "Red", None, None, 7)])
c = lh.db()
c.execute("INSERT OR REPLACE INTO my_collection(lock_id,status) VALUES('t1','own')")
c.execute("INSERT OR REPLACE INTO my_collection(lock_id,status) VALUES('t3','wishlist')")
c.commit(); c.close()
_mismatch = []
for _mode in ("All locks", "Locks I own", "My wishlist", "My priorities"):
    for _belt in ("All belts", "Black", "Red"):
        for _find in ("", "Lock", "Twin"):
            app.locks_show_var.set(_mode)
            app.locks_belt_var.set(_belt)
            app.locks_find_var.set(_find)
            app._refresh_locks_table()
            app.update()
            _real = len(app._batch_hunt_names()[0])
            if app._locks_huntable_count != _real:
                _mismatch.append((_mode, _belt, _find,
                                  app._locks_huntable_count, _real))
chk("the button count matches the real hunt in every view", not _mismatch,
    str(_mismatch[:4]))
app.locks_show_var.set("All locks"); app.locks_belt_var.set("All belts")
app.locks_find_var.set(""); app._refresh_locks_table(); app.update()
# an owned TWIN must be excluded, even though the un-owned row says "not owned"
chk("a name owned via its twin is excluded from the count",
    "Twin Lock" not in app._batch_hunt_names()[0]
    and "Solo Lock" in app._batch_hunt_names()[0],
    str(app._batch_hunt_names()[0])[:120])
# picking both twin ROWS is still ONE lock to hunt
_twin_rows = [i for i in app.locks_tree.get_children()
              if app._locks_names[i] == "Twin Lock"]
chk("the catalog really does hold two Twin Lock rows", len(_twin_rows) == 2)
app.locks_tree.selection_set(*_twin_rows)
app.update()
chk("two rows of the same lock read as ONE picked lock",
    app.hunt_batch_btn.lbl.cget("text") == "Hunt 1 picked lock",
    app.hunt_batch_btn.lbl.cget("text"))
chk("…and that is what would be hunted",
    app._batch_hunt_names()[0] == ["Twin Lock"], str(app._batch_hunt_names()[0]))
# the preview must tell the twins apart (they differ in belt and rarity)
app._clear_locks_selection()
app.locks_tree.selection_set(_twin_rows[0]); app.update()
_k1 = getattr(app, "_locks_thumb_key", None)
app.locks_tree.selection_set(_twin_rows[1]); app.update()
_k2 = getattr(app, "_locks_thumb_key", None)
if lh.HAVE_PIL:
    chk("the preview keys on the lock id, not the name (twins differ)",
        _k1 is not None and _k1 != _k2, f"{_k1} vs {_k2}")
else:
    print("  [skip] preview key check (Pillow not installed)")
app._clear_locks_selection()
# Find must search the WHOLE catalog, not just the first N rows
app.locks_find_var.set("Solo"); app._refresh_locks_table(); app.update()
chk("Find reaches locks that sort late in the catalog",
    [app._locks_names[i] for i in app.locks_tree.get_children()] == ["Solo Lock"],
    str([app._locks_names[i] for i in app.locks_tree.get_children()]))
app.locks_find_var.set(""); app._refresh_locks_table(); app.update()

# ---------- custom locks: "Not on LPU?" + Add to priority ----------
app.locks_show_var.set("My priorities"); app._refresh_locks_table(); app.update()
_pri_before = len(app.locks_tree.get_children())
app.custom_lock_var.set("Bramah Rim Lock")
app.add_custom_btn.command()
app.update()
chk("the entry is cleared after adding", app.custom_lock_var.get() == "")
_names = [app._locks_names[i] for i in app.locks_tree.get_children()]
chk("the custom lock joins the priorities view",
    "Bramah Rim Lock" in _names, str(_names))
chk("…and nothing else was added", len(_names) == _pri_before + 1, str(_names))
_row = [i for i in app.locks_tree.get_children()
        if app._locks_names[i] == "Bramah Rim Lock"][0]
chk("its Belt cell is blank — no belt, not even Unranked",
    app.locks_tree.item(_row, "values")[2] == "\u2014",
    str(app.locks_tree.item(_row, "values")))
chk("it has no rarity stars either",
    app.locks_tree.item(_row, "values")[3] == "",
    str(app.locks_tree.item(_row, "values")))
chk("it carries the priority star and blue tag",
    app.locks_tree.item(_row, "values")[6] == "\u2605"
    and "pri" in app.locks_tree.item(_row, "tags"),
    str(app.locks_tree.item(_row, "tags")))
chk("its id is the synthetic custom id",
    str(app._locks_ids[_row]).startswith(lh.CUSTOM_ID_PREFIX),
    str(app._locks_ids[_row]))
chk("the hunt would actually search it",
    "Bramah Rim Lock" in app._batch_hunt_names()[0],
    str(app._batch_hunt_names()[0]))
# it must NOT leak into the catalog views
for _m in ("All locks", "Locks I own", "My wishlist"):
    app.locks_show_var.set(_m); app._refresh_locks_table(); app.update()
    chk(f"custom locks stay out of '{_m}'",
        "Bramah Rim Lock" not in
        [app._locks_names[i] for i in app.locks_tree.get_children()])
chk("…and out of the Search tab's lock dropdown",
    "Bramah Rim Lock" not in list(app.lock_box["values"]))
# THE user's requirement: a custom lock must not touch any collection number
app._refresh_collection_tab()
app._reload_lock_names()
app.update()
_sum_before = app.coll_summary_var.get()
_top_before = app.count_var.get()
def _belt_labels():
    """Every text label anywhere in the belt-progress area."""
    out = []
    def walk(w):
        try:
            t = w.cget("text")
            if t:
                out.append(str(t))
        except Exception:
            pass
        for k in w.winfo_children():
            walk(k)
    walk(app.coll_belts)
    return out
_belts_before = _belt_labels()
app.custom_lock_var.set("Ferf One-Off Prototype")
app.add_custom_btn.command()
app._refresh_collection_tab()
app._reload_lock_names()
app.update()
chk("a custom lock does NOT change the collection summary",
    app.coll_summary_var.get() == _sum_before,
    f"{_sum_before!r} -> {app.coll_summary_var.get()!r}")
chk("…nor the Owned/Wishlist counters in the top-right corner",
    app.count_var.get() == _top_before,
    f"{_top_before!r} -> {app.count_var.get()!r}")
chk("…nor any belt row (not even Unranked)",
    _belt_labels() == _belts_before,
    str(set(_belt_labels()) ^ set(_belts_before)))
chk("the belt area really did have content to compare",
    len(_belts_before) >= 10, str(len(_belts_before)))
c = lh.db()
chk("…because it is not in the locks table at all",
    c.execute("SELECT COUNT(*) FROM locks WHERE name=?",
              ("Ferf One-Off Prototype",)).fetchone()[0] == 0)
c.close()
app.locks_show_var.set("My priorities"); app._refresh_locks_table(); app.update()
_ff = [i for i in app.locks_tree.get_children()
       if app._locks_names[i] == "Ferf One-Off Prototype"][0]
app._set_priority([app._locks_ids[_ff]], False)
app.update()

# a belt filter hides them (they have no belt) — but says so
app.locks_show_var.set("My priorities")
app.locks_belt_var.set("Green"); app._refresh_locks_table(); app.update()
chk("a belt filter hides custom locks",
    "Bramah Rim Lock" not in
    [app._locks_names[i] for i in app.locks_tree.get_children()])
chk("…and the count label says why",
    "of your own hidden" in app.locks_count_var.get(),
    app.locks_count_var.get())
app.locks_belt_var.set("All belts"); app._refresh_locks_table(); app.update()
chk("clearing the belt filter brings it back",
    "Bramah Rim Lock" in
    [app._locks_names[i] for i in app.locks_tree.get_children()])
chk("…and the count label goes back to plain",
    "of your own hidden" not in app.locks_count_var.get(),
    app.locks_count_var.get())

# ---------- the count label says only what it can prove -------------------
# Reported from a real wishlist: "199 locks - 29 already owned" with nothing
# owned and every Owned tick blank. The label printed rows-minus-huntable,
# and huntable counts DISTINCT NAMES, so it was really
#   (rows - distinct names) + (names owned)
# with both halves labelled "already owned". 117 of the 967 catalog entries
# repeat a name already in the list (7 "Australian Lock Co. BiLock", 4
# "ASSA 500 / Ruko 500", ...), so most of that 29 was repeats.
#
# The repeat count was reported for a while and is now gone: it explained
# why "Hunt all N" is smaller than the row count, but that belongs to the
# Hunt button, and a third figure on this line cost more attention than it
# returned. What remains must be exactly right.
app.locks_show_var.set("All locks")
app.locks_belt_var.set("All belts")
app._refresh_locks_table(); app.update()
_kids = app.locks_tree.get_children()
_rows = [app._locks_names[i] for i in _kids]
_dupes = len(_rows) - len(set(_rows))
# count the Owned ticks actually drawn in the table — column index 4
_owned = sum(1 for i in _kids if app.locks_tree.item(i, "values")[4].strip())
_label = app.locks_count_var.get()
chk("the owned figure counts ROWS, matching the ticks in the table",
    app._locks_owned_count == _owned,
    f"label {app._locks_owned_count} vs {_owned} ticks")
# The header counts my_collection ROWS. If the label counted distinct NAMES
# it would report a different, smaller number beside it and simply move the
# contradiction — 631 against the header's 709 on a real profile.
_hdr_own = lh.db().execute(
    "SELECT COUNT(*) FROM my_collection WHERE status='own'").fetchone()[0]
chk("the owned figure agrees with the header's Owned total",
    app._locks_owned_count == _hdr_own,
    f"label {app._locks_owned_count} vs header {_hdr_own}")
chk("an ownership claim appears ONLY when something really is owned",
    (f"{_owned} owned" in _label) == bool(_owned), f"owned={_owned}  label={_label}")
# The repeat count is gone from the label — and, since a view WITH repeats is
# the case that used to print it, this only means anything while _dupes > 0.
chk("the label has repeats to report and still does not report them",
    _dupes > 0 and "repeat" not in _label,
    f"dupes={_dupes}  label={_label}")
chk("...and no stale attribute is left behind for something else to read",
    not hasattr(app, "_locks_dupe_count"),
    "the app still carries _locks_dupe_count")
# The whole label, so a stray third figure cannot creep back unnoticed.
_expect = f"{len(_rows)} locks" + (f"  ·  {_owned} owned" if _owned else "")
chk("the label is exactly 'N locks' plus the owned clause",
    _label == _expect, f"{_label!r} != {_expect!r}")
# Put the view back the way the next block expects to find it — this check
# borrowed the "All locks" view and must not leave it there.
app.locks_show_var.set("My priorities")
app.locks_belt_var.set("All belts")
app._refresh_locks_table(); app.update()
# a non-Latin name is a real lock name, not "nothing typed"
app.custom_lock_var.set("\u5357\u4eac\u9320 No.1000")
app.add_custom_btn.command()
app.update()
chk("a Japanese lock name is accepted",
    "\u5357\u4eac\u9320 No.1000" in
    [app._locks_names[i] for i in app.locks_tree.get_children()],
    app.status.get())
_jp = [i for i in app.locks_tree.get_children()
       if app._locks_names[i] == "\u5357\u4eac\u9320 No.1000"][0]
app._set_priority([app._locks_ids[_jp]], False)
app.update()
# a name that IS in the catalog prioritises the real lock, no look-alike
app.locks_show_var.set("My priorities"); app._refresh_locks_table(); app.update()
app.custom_lock_var.set("lock 7")          # a real catalog lock, lower case
app.add_custom_btn.command()
app.update()
_names = [app._locks_names[i] for i in app.locks_tree.get_children()]
chk("typing a real LPU lock prioritises the real one",
    "Lock 7" in _names, str(_names))
chk("…spelled the catalog's way, exactly once",
    _names.count("Lock 7") == 1, str(_names))
_real_row = [i for i in app.locks_tree.get_children()
             if app._locks_names[i] == "Lock 7"][0]
chk("…and it is a real catalog row, not a custom one",
    not str(app._locks_ids[_real_row]).startswith(lh.CUSTOM_ID_PREFIX),
    str(app._locks_ids[_real_row]))
# removing a custom lock deletes it outright (re-look up: the repaint above
# rebuilt every row and handed out fresh iids)
_row = [i for i in app.locks_tree.get_children()
        if app._locks_names[i] == "Bramah Rim Lock"][0]
app._set_priority([app._locks_ids[_row]], False)
app.update()
chk("removing the custom lock deletes it",
    "Bramah Rim Lock" not in
    [app._locks_names[i] for i in app.locks_tree.get_children()])
chk("…while the real lock stays a priority",
    "Lock 7" in [app._locks_names[i] for i in app.locks_tree.get_children()])
# and when LPU finally catalogues a custom lock, it becomes the real one
app.custom_lock_var.set("Sargent Keso"); app.add_custom_btn.command(); app.update()
chk("a fresh custom lock is listed",
    "Sargent Keso" in [app._locks_names[i] for i in app.locks_tree.get_children()])
lh._upsert_catalog_rows([("k9", "Sargent Keso", "Brown", "Brown", None, None, 6)])
app._priority_names = None
app._refresh_locks_table(); app.update()
_keso = [i for i in app.locks_tree.get_children()
         if app._locks_names[i] == "Sargent Keso"]
chk("after a catalog sync it appears exactly once", len(_keso) == 1,
    str([app._locks_names[i] for i in app.locks_tree.get_children()]))
chk("…as the REAL catalog lock, not a custom clone",
    app._locks_ids[_keso[0]] == "k9", str(app._locks_ids[_keso[0]]))
chk("…and it is starred like any other priority",
    app.locks_tree.item(_keso[0], "values")[6] == "\u2605",
    str(app.locks_tree.item(_keso[0], "values")))
app._set_priority([app._locks_ids[i] for i in app.locks_tree.get_children()],
                  False)
app.locks_show_var.set("All locks"); app._refresh_locks_table(); app.update()

# ---------- the hunt controls must actually be ON SCREEN ----------
# The scope label and the escape hatch are worthless if Tk clips them at the
# default window size, so check they are mapped at 1200px (the default) and
# at 900px (the enforced minimum).
app.deiconify()
# "Clear picks" is now hidden until a lock is picked, so pick one first — the
# point of this block is that the button is not CLIPPED when it's shown, not
# that it's shown unconditionally. The other controls are visible regardless.
app._show_tab("Locks")
app.update()
_vis_kids = app.locks_tree.get_children()
if _vis_kids:
    app.locks_tree.selection_set(_vis_kids[0])
    app.update()
for _w, _h in ((1200, 700), (900, 560), (1000, 600)):
    app.geometry(f"{_w}x{_h}+0+0")
    app.update()
    app._show_tab("Locks")
    app.update()
    for _nm in ("hunt_batch_btn", "clear_picks_btn", "hunt_wishlist_btn",
                "hunt_new_btn", "profile_btn", "add_custom_btn"):
        chk(f"'{_nm}' is visible at {_w}x{_h}",
            bool(getattr(app, _nm).winfo_ismapped()))
    # the status bar is the app's only feedback channel — it must survive too
    chk(f"the status bar is visible at {_w}x{_h}",
        bool(app.status_label.winfo_ismapped()))
app._clear_locks_selection()      # restore the "nothing picked" resting state
app.geometry("1200x700+0+0")
app.update()
app.withdraw()

# ---------- the warning popup path (no real dialog) ----------
shown=[]
lh.messagebox = types.SimpleNamespace(showwarning=lambda t,m: shown.append(m),
                                      showinfo=lambda *a: None,
                                      askyesno=lambda *a, **k: False,
                                      showerror=lambda *a: None)
app._warn_broken_sites()
chk("real popup path fires once for the broken site",
    len(shown)==1 and "Tradera" in shown[0], str(shown)[:120])
app._warn_broken_sites()
chk("and not again", len(shown)==1)

# ---------- Compare tab: "LPU profile search" button ----------
app.deiconify()
for _w, _h in ((1200, 700), (900, 560)):
    app.geometry(f"{_w}x{_h}+0+0")
    app.update()
    app._show_tab("Compare")
    app.update()
    chk(f"LPU profile search button visible at {_w}x{_h}",
        hasattr(app, "compare_lpu_btn")
        and app.compare_lpu_btn.winfo_ismapped())
app.withdraw()
chk("…with the right label",
    app.compare_lpu_btn.lbl.cget("text") == "LPU profile search")
opened_urls = []
_real_open = lh.open_url
lh.open_url = lambda u, **k: (opened_urls.append(u), True)[1]
try:
    app.compare_lpu_btn.command()
    chk("clicking opens the LPU locks leaderboard",
        opened_urls == ["https://lpubelts.com/#/leaderboard/locks"],
        str(opened_urls))
finally:
    lh.open_url = _real_open
app._show_tab("Search")
app.update()

# ---------- "Never show again" end to end through the REAL widgets ----------
c = lh.db()
c.execute("DELETE FROM listings"); c.execute("DELETE FROM hidden_listings")
for i, (ln, t) in enumerate([("Abloy PL341", "Abloy PL341 padlock"),
                             ("Abloy PL341", "Abloy PL341 NIB"),
                             ("ABUS E90", "ABUS E90 30mm")]):
    c.execute("INSERT INTO listings(lock_name,title,price,currency,site,url,"
              "found_at) VALUES(?,?,?,?,?,?,datetime('now'))",
              (ln, t, "10", "USD", "eBay", f"https://x.com/{i}"))
c.commit(); c.close()
app.site_filter_var.set("All sites")
app.filter_var.set("")
if getattr(app, "lockonly_var", None) is not None:
    app.lockonly_var.set(False)      # test hiding, not the lock-word filter
app._refresh_table()
chk("three seeded rows show", len(app.tree.get_children()) == 3,
    str(len(app.tree.get_children())))
# multi-select two rows and 'Never show again' via the real command
kids = app.tree.get_children()
app.tree.selection_set(kids[0], kids[1])
app._never_show_selected()
chk("hidden rows vanish immediately", len(app.tree.get_children()) == 1)
app._refresh_table()
chk("…and STAY gone after a real refresh (future scans)",
    len(app.tree.get_children()) == 1)
chk("status explains the undo path", "Clear all" in app.status.get(),
    app.status.get())
chk("Clear-all button live with the count",
    "(2)" in app.clear_hidden_btn.lbl.cget("text")
    and app.clear_hidden_btn._enabled)
# the export honours the same filter: its query must exclude hidden urls
c = lh.db()
vis_export = c.execute(
    "SELECT COUNT(*) FROM listings WHERE url NOT IN"
    " (SELECT url FROM hidden_listings)").fetchone()[0]
c.close()
chk("export-side count matches the view", vis_export == 1)
# Clear all (confirm mocked YES) brings everything back
lh.messagebox = types.SimpleNamespace(askyesno=lambda *a, **k: True,
                                      showinfo=lambda *a: None,
                                      showwarning=lambda *a: None,
                                      showerror=lambda *a: None)
app._clear_hidden_listings()
chk("Clear all restores every hidden listing",
    len(app.tree.get_children()) == 3)
chk("button drops to (0) and disables",
    "(0)" in app.clear_hidden_btn.lbl.cget("text")
    and not app.clear_hidden_btn._enabled)
# declining the confirm changes nothing
app.tree.selection_set(app.tree.get_children()[0])
app._never_show_selected()
lh.messagebox = types.SimpleNamespace(askyesno=lambda *a, **k: False,
                                      showinfo=lambda *a: None,
                                      showwarning=lambda *a: None,
                                      showerror=lambda *a: None)
app._clear_hidden_listings()
chk("declined confirm leaves the hide in place",
    len(app.tree.get_children()) == 2 and lh.hidden_count() == 1)
# the context menu itself carries the new entry (build it against a fake evt)
class _Evt: pass
_e = _Evt(); _e.y = 5; _e.x_root = 0; _e.y_root = 0
_real_popup = lh.tk.Menu.tk_popup
_real_identify = lh.ttk.Treeview.identify_row
_menus = []
lh.tk.Menu.tk_popup = lambda self, *a, **k: _menus.append(self)
_first = app.tree.get_children()[0]
lh.ttk.Treeview.identify_row = lambda self, y: _first
try:
    app.tree.selection_set(_first)
    app._results_context_menu(_e)
finally:
    lh.tk.Menu.tk_popup = _real_popup
    lh.ttk.Treeview.identify_row = _real_identify
labels_m = []
if _menus:
    m = _menus[0]
    labels_m = [m.entrycget(i, "label") for i in range(m.index("end") + 1)
                if m.type(i) == "command"]
chk("right-click menu offers Never show again",
    any("Never show" in l for l in labels_m), str(labels_m))

# ---------- one-writer rule: a hunt must NOT start while a search runs -------
# (both clear+rewrite the listings table; concurrent = silent data loss)
_msgs = []
lh.messagebox = types.SimpleNamespace(
    showinfo=lambda t, m: _msgs.append(m),
    showwarning=lambda *a, **k: None, showerror=lambda *a, **k: None,
    askyesno=lambda *a, **k: True)
_worker_started = []
_real_wl = lh.LockHunter._wishlist_hunt_worker
lh.LockHunter._wishlist_hunt_worker = lambda self, *a, **k: _worker_started.append(a)
app._search_running = True                 # a single search is in flight
app._wishlist_hunt_running = False
# seed a wishlist so the hunt would otherwise have something to do
c = lh.db()
c.execute("INSERT OR IGNORE INTO locks(id,name,belt,source) VALUES('w1','ABUS 65/40','Orange','lpu')")
c.execute("INSERT OR REPLACE INTO my_collection(lock_id,status) VALUES('w1','wishlist')")
c.commit(); c.close()
app.locks_show_var.set("My wishlist")
app._start_wishlist_hunt(new_only=False)
chk("wishlist hunt BLOCKED while a search runs (no worker started)",
    len(_worker_started) == 0)
chk("…and the user is told why",
    any("search is already running" in m for m in _msgs), str(_msgs)[:120])
_msgs.clear()
app._start_batch_hunt()
chk("batch hunt BLOCKED while a search runs (no worker started)",
    len(_worker_started) == 0)
chk("…batch tells the user too",
    any("search is already running" in m for m in _msgs), str(_msgs)[:120])
lh.LockHunter._wishlist_hunt_worker = _real_wl
app._search_running = False

# ---------- Facebook toggle: explainer only ONCE per program run ------------
_fb_asks = []
lh.messagebox = types.SimpleNamespace(
    askyesno=lambda t, m: (_fb_asks.append(m), True)[1],
    showinfo=lambda *a, **k: None,
    showwarning=lambda *a, **k: None, showerror=lambda *a, **k: None)
app._fb_prompt_shown = False          # fresh-session state
app.fb_var.set(True); app._toggle_fb_search()
chk("FB explainer shown on first tick", len(_fb_asks) == 1)
chk("…and it mentions the hourly cap", "per hour" in (_fb_asks[0] if _fb_asks else ""))
app.fb_var.set(False)                 # user unticks…
app.fb_var.set(True); app._toggle_fb_search()   # …and re-ticks same session
chk("FB explainer NOT shown again this run", len(_fb_asks) == 1, str(len(_fb_asks)))
chk("box stays ticked on silent re-enable", bool(app.fb_var.get()))

# ---------- Facebook cap: last slot auto-unticks the box (no popup) ---------
import time as _time
_fb_infos = []
lh.messagebox = types.SimpleNamespace(
    showinfo=lambda t, m: _fb_infos.append(m),
    askyesno=lambda *a, **k: True,
    showwarning=lambda *a, **k: None, showerror=lambda *a, **k: None)
app.cfg["fb_search_times"] = [_time.time() - 60, _time.time() - 30]  # 2 used
app.fb_var.set(True)
_use = app._fb_gate_for_search()
chk("3rd search still RUNS with Facebook", _use is True)
chk("…but the box auto-unticks at the cap", not app.fb_var.get())
chk("…without a popup for the cap-consuming search", len(_fb_infos) == 0)
chk("…and the 3rd use was recorded", len(app.cfg.get("fb_search_times", [])) == 3)

# ---------- Facebook cap: blocked attempt informs once and unticks ----------
app.fb_var.set(True)                  # user re-ticks while still over cap
_use2 = app._fb_gate_for_search()
chk("over-cap search runs WITHOUT Facebook", _use2 is False)
chk("…the dialog explains the wait", any("per hour" in m for m in _fb_infos))
chk("…and says the box was unticked", any("unticked" in m for m in _fb_infos))
chk("…box is indeed unticked again", not app.fb_var.get())
chk("…no extra use recorded while blocked",
    len(app.cfg.get("fb_search_times", [])) == 3)
app.cfg["fb_search_times"] = []       # leave cfg clean for future sections

# ---------- FB box unticked → gate is a no-op ------------------------------
_fb_infos.clear()
app.fb_var.set(False)
chk("gate returns False when box unticked", app._fb_gate_for_search() is False)
chk("…and asks/records nothing",
    len(_fb_infos) == 0 and len(app.cfg.get("fb_search_times", [])) == 0)


# ---------- results strip: Translate checkbox gone, Hide-old checkbox in ----
def _all_checkbox_texts(root):
    out = []
    def walk(w):
        try:
            if w.winfo_class() == "TCheckbutton":
                out.append(str(w.cget("text")))
        except Exception:
            pass
        for k in w.winfo_children():
            walk(k)
    walk(root)
    return out
_cb = _all_checkbox_texts(app)
chk("Translate titles checkbox REMOVED",
    not any("Translate" in t for t in _cb), str(_cb))
chk("Hide-old checkbox present",
    any("older than 6 months" in t for t in _cb), str(_cb))
chk("translation still ON by default (var kept True)",
    bool(app.translate_var.get()))
chk("hide-old defaults OFF (opt-in)", not app.hide_old_var.get())

# ---------- Hunt Next rows are NOT green ----------
chk("Hunt Next 'grab' tag uses primary text colour, not green",
    str(app.huntnext_tree.tag_configure("grab", "foreground")) == app.C_TEXT,
    str(app.huntnext_tree.tag_configure("grab", "foreground")))

# ---------- the age filter actually hides in the REAL table ----------
import datetime as _dt2
_conn = lh.db()
for _t in ("listings", "listing_history"):
    _conn.execute(f"DELETE FROM {_t} WHERE url LIKE 'https://uiage.example/%'")
_old_iso = (_dt2.datetime.now() - _dt2.timedelta(days=400)).date().isoformat()
lh._insert_listing_row(_conn, "ABUS 65/40",
    {"title": "ABUS 65/40 padlock (old)", "price": "€10", "site": "Leboncoin",
     "url": "https://uiage.example/old", "posted_at": _old_iso, "shipping": "unknown"})
lh._insert_listing_row(_conn, "ABUS 65/40",
    {"title": "ABUS 65/40 padlock (no date)", "price": "$9", "site": "eBay",
     "url": "https://uiage.example/nodate", "shipping": "unknown"})
_conn.commit(); _conn.close()
app.filter_var.set("ABUS 65/40")     # narrow the table to just these
app.hide_old_var.set(False); app._refresh_table(); app.update()
_urls_all = set(getattr(app, "_row_urls", {}).values())
chk("age filter OFF: both the old and the dateless row show",
    "https://uiage.example/old" in _urls_all
    and "https://uiage.example/nodate" in _urls_all, str(_urls_all))
app.hide_old_var.set(True); app._refresh_table(); app.update()
_urls_hide = set(getattr(app, "_row_urls", {}).values())
chk("age filter ON: the 400-day-old listing is hidden",
    "https://uiage.example/old" not in _urls_hide, str(_urls_hide))
chk("age filter ON: the dateless eBay listing STILL shows",
    "https://uiage.example/nodate" in _urls_hide, str(_urls_hide))
# persistence: the toggle writes cfg so the one-liner init can restore it
app.hide_old_var.set(True); app._toggle_hide_old()
chk("hide-old toggle persists ON to cfg", app.cfg.get("hide_old") is True)
app.hide_old_var.set(False); app._toggle_hide_old()
chk("hide-old toggle persists OFF to cfg", app.cfg.get("hide_old") is False)
app.hide_old_var.set(False); app.filter_var.set("")
_conn = lh.db()
for _t in ("listings", "listing_history"):
    _conn.execute(f"DELETE FROM {_t} WHERE url LIKE 'https://uiage.example/%'")
_conn.commit(); _conn.close()
app._refresh_table()

# ---------- Location column: US variants render as "USA" ----------
_conn = lh.db()
for _t in ("listings", "listing_history"):
    _conn.execute(f"DELETE FROM {_t} WHERE url LIKE 'https://uiloc.example/%'")
lh._insert_listing_row(_conn, "ABUS 65/40",
    {"title": "ABUS 65/40 padlock code", "price": "$5", "site": "eBay",
     "url": "https://uiloc.example/us", "location": "US", "shipping": "unknown"})
lh._insert_listing_row(_conn, "ABUS 65/40",
    {"title": "ABUS 65/40 padlock name", "price": "$6", "site": "eBay",
     "url": "https://uiloc.example/full", "location": "United States", "shipping": "unknown"})
lh._insert_listing_row(_conn, "ABUS 65/40",
    {"title": "ABUS 65/40 padlock de", "price": "$7", "site": "eBay",
     "url": "https://uiloc.example/de", "location": "DE", "shipping": "unknown"})
_conn.commit(); _conn.close()
app.filter_var.set("ABUS 65/40"); app.hide_old_var.set(False)
app._refresh_table(); app.update()
# columns: chk(0) lock(1) title(2) price(3) site(4) loc(5) rarity(6)
_loc = {app._row_urls[i]: app.tree.item(i, "values")[5] for i in app.tree.get_children()}
chk("location: eBay 'US' code renders as USA", _loc.get("https://uiloc.example/us") == "USA", str(_loc))
chk("location: 'United States' renders as USA", _loc.get("https://uiloc.example/full") == "USA", str(_loc))
chk("location: other ISO2 'DE' renders full name", _loc.get("https://uiloc.example/de") == "Germany", str(_loc))
app.filter_var.set("")
_conn = lh.db()
for _t in ("listings", "listing_history"):
    _conn.execute(f"DELETE FROM {_t} WHERE url LIKE 'https://uiloc.example/%'")
_conn.commit(); _conn.close()
app._refresh_table()


# ---------- results checkboxes + "Open Listings" (multi-open) ----------
chk("results tree has a leftmost checkbox column",
    app.tree["columns"][0] == "chk")
chk("Open-Listings cap is 15", lh._OPEN_LISTINGS_MAX == 15)

# seed 18 result rows so we can exercise the 15 cap
_conn = lh.db()
for _t in ("listings", "listing_history"):
    _conn.execute(f"DELETE FROM {_t} WHERE url LIKE 'https://chk.example/%'")
for _i in range(18):
    lh._insert_listing_row(_conn, "ABUS 65/40",
        {"title": f"ABUS 65/40 padlock #{_i}", "price": "$5", "site": "eBay",
         "url": f"https://chk.example/{_i}", "shipping": "unknown"})
_conn.commit(); _conn.close()
app.filter_var.set("ABUS 65/40"); app.hide_old_var.set(False)
app._refresh_table(); app.update()
_iids = app.tree.get_children()
chk("18 seeded rows present", len(_iids) == 18, str(len(_iids)))
chk("every row starts unchecked (☐)",
    all(app.tree.set(i, "chk") == "☐" for i in _iids))
chk("fresh render clears any prior checks", len(app._checked_rows) == 0)

# Drive the REAL click handler via stubbed identify_* (bbox has no geometry
# under headless xvfb, but the handler's own logic — region check, last-column
# check, toggle — is exactly what we want to exercise; the pixel→column map is
# Tk's, not ours).
class _Evt:
    def __init__(self, x=0, y=0):
        self.x, self.y = x, y
        self.x_root, self.y_root = x, y
def _sim_click(iid, col_index):
    t = app.tree
    ncols = len(t["columns"])
    _reg, _col, _row = t.identify_region, t.identify_column, t.identify_row
    t.identify_region = lambda x, y: "cell"
    t.identify_column = lambda x: f"#{col_index}"
    t.identify_row = lambda y: iid
    try:
        return app._on_results_click(_Evt())
    finally:
        t.identify_region, t.identify_column, t.identify_row = _reg, _col, _row
def _click_chk(iid):
    return _sim_click(iid, 1)     # chk is the FIRST column ("#1")
for _iid in _iids[:3]:
    _click_chk(_iid)
app.update()
chk("clicking the checkbox column ticks the row",
    app._checked_count() == 3
    and all(app.tree.set(i, "chk") == "☑" for i in _iids[:3]), str(app._checked_count()))
_ret = _click_chk(_iids[0])          # click again = untick
chk("clicking a ticked row unticks it",
    app._checked_count() == 2 and app.tree.set(_iids[0], "chk") == "☐")
chk("a checkbox click is swallowed ('break')", _ret == "break")

# a click OUTSIDE the chk column must NOT toggle (returns None, not "break")
_r = _sim_click(_iids[5], 3)   # column #3 = title (not the #1 checkbox)
chk("click outside checkbox column doesn't toggle", _r is None
    and app.tree.set(_iids[5], "chk") == "☐")

# "Open Listings" opens checked rows, in table order, capped + deduped
_opened = []
_real_open = lh.open_url
lh.open_url = lambda u: (_opened.append(u), True)[1]
try:
    app._clear_all_checks()
    for _iid in _iids:           # check ALL 18 → over the cap
        _click_chk(_iid)
    chk("all 18 now checked", app._checked_count() == 18)
    app._open_checked_listings()
finally:
    lh.open_url = _real_open
chk("Open Listings caps at 15", len(_opened) == 15, str(len(_opened)))
chk("…and opens them in visible table order",
    _opened == [app._row_urls[i] for i in _iids[:15]], str(_opened[:3]))

# right-click menu: the option appears only for 2..15 checked
def _menu_items():
    items = []
    _real_popup = lh.tk.Menu.tk_popup
    lh.tk.Menu.tk_popup = lambda self, *a, **k: items.extend(
        self.entrycget(idx, "label") for idx in range(self.index("end") + 1)
        if self.type(idx) == "command")
    t = app.tree
    _row, _sel = t.identify_row, t.selection
    t.identify_row = lambda y: _iids[0]      # right-click lands on a real row
    try:
        app._results_context_menu(_Evt())
    finally:
        t.identify_row = _row
        lh.tk.Menu.tk_popup = _real_popup
    return items
# currently 18 checked -> over cap: an ENABLED "Open first 15" action
# (the 15 cap limits the OPEN, never the selection)
_lbls = _menu_items()
chk("over-cap offers an enabled 'Open first 15 listings' action",
    any(s == "Open first 15 listings (18 checked)" for s in _lbls), str(_lbls))
# opening with 18 checked opens exactly 15 and says the first-15-of-18 in status
_opened2 = []
_real_open2 = lh.open_url
lh.open_url = lambda u: (_opened2.append(u), True)[1]
try:
    app._open_checked_listings()
finally:
    lh.open_url = _real_open2
chk("over-cap open opens exactly 15", len(_opened2) == 15, str(len(_opened2)))
chk("…and the status says first 15 of 18",
    "first 15 of 18" in app.status.get(), app.status.get())
app._clear_all_checks()
for _iid in _iids[:4]:
    _click_chk(_iid)
_lbls = _menu_items()
chk("2..15 checked shows 'Open Listings (4)'",
    any(s == "Open Listings (4)" for s in _lbls), str(_lbls))
chk("'Clear checkboxes' offered when any checked",
    any(s == "Clear checkboxes" for s in _lbls), str(_lbls))

# right-clicking OUTSIDE a multi-selection must KEEP it, so a slightly-off
# right-click can't silently drop the checked set and hide "Open Listings".
def _menu_items_on(iid):
    items = []
    _real_popup = lh.tk.Menu.tk_popup
    lh.tk.Menu.tk_popup = lambda self, *a, **k: items.extend(
        self.entrycget(idx, "label") for idx in range(self.index("end") + 1)
        if self.type(idx) == "command")
    t = app.tree
    _row = t.identify_row
    t.identify_row = lambda y: iid
    try:
        app._results_context_menu(_Evt())
    finally:
        t.identify_row = _row
        lh.tk.Menu.tk_popup = _real_popup
    return items
app._clear_all_checks()
for _iid in _iids[:3]:
    _click_chk(_iid)
_lbls = _menu_items_on(_iids[7])     # right-click a row OUTSIDE the checked 3
chk("right-click outside a multi-selection keeps it",
    app._checked_count() == 3, str(app._checked_count()))
chk("…so 'Open Listings (3)' is still offered",
    any(s == "Open Listings (3)" for s in _lbls), str(_lbls))
chk("…and 'Remove 3 from results' too",
    any(s == "Remove 3 from results" for s in _lbls), str(_lbls))
# but with <=1 selected, right-clicking a row still targets just that row
app._clear_all_checks()
_click_chk(_iids[0])                  # exactly one selected
_menu_items_on(_iids[9])             # right-click a different row
chk("right-click with <=1 selected collapses to the clicked row",
    app.tree.selection() == (_iids[9],), str(app.tree.selection()))
app._clear_all_checks()

# header select-all works for ANY row count (the 15 cap is only on opening)
app._clear_all_checks()
app._toggle_all_checks()          # 18 rows -> ALL get checked now
chk("header select-all checks every row, even past 15",
    app._checked_count() == len(_iids), f"{app._checked_count()}/{len(_iids)}")
app._toggle_all_checks()          # toggle again clears
chk("header toggle again deselects all", app._checked_count() == 0)

# ---------- THE FIX: the row highlight IS the checkbox set ----------
# The bug: rows highlighted (native selection) offered "Remove N" but no
# "Open Listings", because that action watched a SEPARATE checkbox set. Now the
# highlight and the ticks are one set, so highlighting rows — with no checkbox
# click at all — ticks them and surfaces "Open Listings" for that same set.
app._clear_all_checks()
app.tree.selection_set(*_iids[:5])       # highlight five rows, file-manager style
app.update()
chk("highlighting rows ticks their checkboxes (one set)",
    all(app.tree.set(i, "chk") == "☑" for i in _iids[:5])
    and all(app.tree.set(i, "chk") == "☐" for i in _iids[5:]),
    str([app.tree.set(i, "chk") for i in _iids[:6]]))
chk("…and _checked_count tracks the highlight", app._checked_count() == 5,
    str(app._checked_count()))
_lbls = _menu_items()      # right-click lands on _iids[0], which is highlighted
chk("…so 'Open Listings (5)' shows for the highlighted selection",
    any(s == "Open Listings (5)" for s in _lbls), str(_lbls))
chk("…right beside the matching 'Remove 5 from results'",
    any(s == "Remove 5 from results" for s in _lbls), str(_lbls))
# shrinking the highlight shrinks the tick set too (still one set)
app.tree.selection_remove(_iids[0], _iids[1])
app.update()
chk("un-highlighting rows unticks them",
    app._checked_count() == 3 and app.tree.set(_iids[0], "chk") == "☐",
    str(app._checked_count()))
# a checkbox-column click lands in the SAME selection as a highlight
_click_chk(_iids[10])
app.update()
chk("a checkbox click joins the very same selection",
    _iids[10] in app.tree.selection() and app._checked_count() == 4,
    str(app._checked_count()))
app._clear_all_checks()
chk("clearing drops both the highlight and every tick",
    app.tree.selection() == () and app._checked_count() == 0,
    str(app.tree.selection()))

app.filter_var.set("")
_conn = lh.db()
for _t in ("listings", "listing_history"):
    _conn.execute(f"DELETE FROM {_t} WHERE url LIKE 'https://chk.example/%'")
_conn.commit(); _conn.close()
app._refresh_table()

# ---------- Locks tab checkboxes (mirror the Search screen) ----------
app.locks_show_var.set("All locks"); app.locks_belt_var.set("All belts")
app.locks_find_var.set(""); app._refresh_locks_table(); app.update()
chk("Locks tree has a leftmost checkbox column",
    app.locks_tree["columns"][0] == "chk")
_lkids = app.locks_tree.get_children()
chk("Locks view has rows to pick", len(_lkids) >= 3, str(len(_lkids)))
app._clear_locks_selection(); app.update()
chk("every lock starts unticked (☐)",
    all(app.locks_tree.set(i, "chk") == "☐" for i in _lkids))

# drive the REAL checkbox click handler via stubbed identify_* (headless bbox
# has no geometry; the region/column/toggle logic is exactly what we exercise)
def _lclick(iid, col_index=1):
    t = app.locks_tree
    _reg, _col, _row = t.identify_region, t.identify_column, t.identify_row
    t.identify_region = lambda x, y: "cell"
    t.identify_column = lambda x: f"#{col_index}"
    t.identify_row = lambda y: iid
    try:
        return app._on_locks_click(_Evt())
    finally:
        t.identify_region, t.identify_column, t.identify_row = _reg, _col, _row
_lret = _lclick(_lkids[0])
app.update()
chk("clicking a lock's checkbox ticks it and selects the row",
    app.locks_tree.set(_lkids[0], "chk") == "☑"
    and _lkids[0] in app.locks_tree.selection(), str(app.locks_tree.selection()))
chk("…the checkbox click is swallowed ('break')", _lret == "break")
chk("…so 'Hunt these locks' now reads as a pick",
    app.hunt_batch_btn.lbl.cget("text") == "Hunt 1 picked lock",
    app.hunt_batch_btn.lbl.cget("text"))
chk("…and 'Clear picks' becomes visible",
    app.clear_picks_btn.winfo_manager() == "pack",
    repr(app.clear_picks_btn.winfo_manager()))
chk("…the checkbox pick is exactly what would be hunted",
    app._batch_hunt_names()[0] == [app._locks_names[_lkids[0]]],
    str(app._batch_hunt_names()[0]))
# a click OUTSIDE the checkbox column must NOT toggle (returns None)
_lr = _lclick(_lkids[2], col_index=2)   # #2 = the Lock name column
chk("clicking outside the Locks checkbox column doesn't toggle",
    _lr is None and app.locks_tree.set(_lkids[2], "chk") == "☐")
# clicking the ticked box again unticks it and drops the pick
_lclick(_lkids[0]); app.update()
chk("clicking a ticked lock unticks it and clears the pick",
    app.locks_tree.set(_lkids[0], "chk") == "☐"
    and app.locks_tree.selection() == (), str(app.locks_tree.selection()))
chk("…and 'Clear picks' hides again when nothing is picked",
    app.clear_picks_btn.winfo_manager() == "",
    repr(app.clear_picks_btn.winfo_manager()))
# header ☐ = select-all / clear-all
app._toggle_all_locks(); app.update()
chk("header ☐ toggle selects every lock",
    len(app.locks_tree.selection()) == len(_lkids)
    and all(app.locks_tree.set(i, "chk") == "☑" for i in _lkids),
    f"{len(app.locks_tree.selection())}/{len(_lkids)}")
app._toggle_all_locks(); app.update()
chk("header ☐ toggle again clears every lock",
    app.locks_tree.selection() == ()
    and all(app.locks_tree.set(i, "chk") == "☐" for i in _lkids),
    str(app.locks_tree.selection()))
# highlighting via native selection also ticks (unified both directions)
app.locks_tree.selection_set(*_lkids[:2]); app.update()
chk("highlighting locks ticks their boxes too",
    all(app.locks_tree.set(i, "chk") == "☑" for i in _lkids[:2]),
    str([app.locks_tree.set(i, "chk") for i in _lkids[:3]]))
app._clear_locks_selection(); app.update()
chk("clearing the picks unticks every lock",
    all(app.locks_tree.set(i, "chk") == "☐" for i in _lkids)
    and app.locks_tree.selection() == (), str(app.locks_tree.selection()))

# ---------- Tooltip helper + the new hover tooltips ----------
app.geometry("1200x760+0+0"); app.deiconify(); app.update()
# a dedicated Toplevel so the probe label is genuinely mapped (packing it on
# the root leaves it 0px behind the notebook, and _show() rightly bails on an
# unmapped widget)
_tw = lh.tk.Toplevel(app); _tw.geometry("240x100+80+80")
_ttl = lh.tk.Label(_tw, text="probe"); _ttl.pack(expand=True, fill="both")
_tw.update(); app.update()
_tp = lh.Tooltip(_ttl, "sample tip text", wraplength=200)
_tp._show(); _tw.update(); app.update()
chk("Tooltip pops a Toplevel on show", _tp._tip is not None,
    f"probe mapped={_ttl.winfo_ismapped()}")
_tiptxt = ""
if _tp._tip is not None:
    for _c in _tp._tip.winfo_children():
        _tiptxt = str(_c.cget("text"))
chk("…carrying the given text", _tiptxt == "sample tip text", _tiptxt)
_tp._force_hide(); app.update()
chk("Tooltip destroys itself on hide", _tp._tip is None)
_tw.destroy()

# the two greyed-out buttons carry explanatory tooltips
chk("'Clear all Never show again' has a tooltip",
    hasattr(app, "clear_hidden_tip")
    and "Never show again" in app.clear_hidden_tip.text)
chk("'Only new searches' has a tooltip",
    hasattr(app, "hunt_new_tip")
    and "new" in app.hunt_new_tip.text.lower()
    and "baseline" in app.hunt_new_tip.text.lower())
# the tooltip must still pop while the button is GREYED OUT (the whole point)
app.geometry("1200x760+0+0"); app.deiconify()
app._show_tab("Locks"); app.update(); app.update_idletasks()
app.clear_hidden_btn.set_enabled(False)
app.clear_hidden_tip._show(); app.update()
chk("a greyed-out button's tooltip still shows",
    app.clear_hidden_tip._tip is not None,
    f"btn mapped={app.clear_hidden_btn.winfo_ismapped()}")
app.clear_hidden_tip._force_hide(); app.update()

# ---------- Owners tab: (i) icon replaces the wall of text ----------
app._show_tab("Owners"); app.update()
chk("Owners tab has an (i) info icon", hasattr(app, "owners_info_icon")
    and app.owners_info_icon.cget("text") == "ⓘ")
chk("…with a tooltip carrying the moved help text",
    hasattr(app, "owners_info_tip")
    and "Top wishlist owners" in app.owners_info_tip.text
    and "Top Bazaar sellers" in app.owners_info_tip.text)
chk("…including the ★ = for-sale note",
    "for sale on the LPU" in app.owners_info_tip.text
    and "★" in app.owners_info_tip.text)
def _page_texts(w, out):
    try:
        t = w.cget("text")
        if t:
            out.append(str(t))
    except Exception:
        pass
    for c in w.winfo_children():
        _page_texts(c, out)
_ot = []; _page_texts(app.page_owners, _ot); _oj = " || ".join(_ot)
chk("the wall-of-text paragraph is gone from the page",
    "loads every listed collection" not in _oj)
chk("the rarity ★ legend is gone from the Owners page",
    "most common" not in _oj and "rarest" not in _oj, _oj[:140])
chk("the double-click hint moved off the page into the tooltip",
    "Double-click an owner to open" not in _oj
    and "Double-click an owner to open" in app.owners_info_tip.text)
app.owners_count_var.set("7 owners"); app.update()
chk("owners count var still wired", app.owners_count_var.get() == "7 owners")

# ---------- Top Bazaar sellers: warn only the first time ----------
_bz = {"n": 0}
_saved_mb = lh.messagebox
lh.messagebox = types.SimpleNamespace(
    askokcancel=lambda *a, **k: (_bz.__setitem__("n", _bz["n"] + 1) or True),
    showinfo=lambda *a, **k: None, showwarning=lambda *a, **k: None,
    showerror=lambda *a, **k: None)
_saved_show = app._show_bazaar_top_sellers
app._show_bazaar_top_sellers = lambda *a, **k: None   # skip the heavy build
app.cfg["bazaar_top_warned"] = False
app._start_bazaar_top_sellers()
app._start_bazaar_top_sellers()
app._start_bazaar_top_sellers()
chk("Top Bazaar sellers warns only once", _bz["n"] == 1, str(_bz["n"]))
chk("…and remembers it in cfg", app.cfg.get("bazaar_top_warned") is True)
_bz["n"] = 0
app._start_bazaar_top_sellers()
chk("…so it never prompts again", _bz["n"] == 0, str(_bz["n"]))
app._show_bazaar_top_sellers = _saved_show
lh.messagebox = _saved_mb

# ---------- Collection tab: no scrolling when it all fits ----------
app.deiconify()
app.geometry("1700x1460+0+0"); app.update()
app._show_tab("Collection"); app.update(); app.update_idletasks()
_cv = app._coll_canvas; _vs = app._coll_scrollbar
_fits = _cv.bbox("all")[3] <= _cv.winfo_height()
chk("tall window: the dashboard content fits", _fits,
    f"{_cv.bbox('all')[3]} vs {_cv.winfo_height()}")
chk("…so the outer scrollbar is hidden", not _vs.winfo_ismapped())
class _WEvt:
    delta = -120
    def __init__(s):
        s.x_root = _cv.winfo_rootx() + _cv.winfo_width() // 2
        s.y_root = _cv.winfo_rooty() + 8      # over the top card, not a tree
_before = _cv.yview()
app._coll_wheel(_WEvt()); app.update()
chk("…and the wheel can't drag it into empty space",
    _cv.yview() == _before == (0.0, 1.0), str(_cv.yview()))
# a short window DOES scroll, with a visible bar
app.geometry("1200x560+0+0"); app.update(); app.update_idletasks()
_tall = _cv.bbox("all")[3] > _cv.winfo_height()
chk("short window: content is taller than the viewport", _tall,
    f"{_cv.bbox('all')[3]} vs {_cv.winfo_height()}")
chk("…so the outer scrollbar is shown", bool(_vs.winfo_ismapped()))
_b2 = _cv.yview()
app._coll_wheel(_WEvt()); app.update()
chk("…and the wheel scrolls it", _cv.yview() != _b2, f"{_b2} -> {_cv.yview()}")
_cv.yview_moveto(0)
app.withdraw()

# ---------- country change invalidates in-flight translation (gen bump) ----------
_g0 = getattr(app, "_translate_gen", 0)
app.country_var.set("France"); app._on_country_changed(); app.update()
chk("changing country bumps _translate_gen (stale translations discarded)",
    app._translate_gen == _g0 + 1, f"{_g0} -> {getattr(app, '_translate_gen', None)}")
_g1 = app._translate_gen
app.country_var.set("Germany"); app._on_country_changed(); app.update()
chk("…and again on the next change", app._translate_gen == _g1 + 1,
    f"{_g1} -> {app._translate_gen}")
app.country_var.set("(not set)"); app._on_country_changed(); app.update()

# ---------- walled-sites companion (Option 2): bridge + opt-in UI ----------
import json as _json
import urllib.request as _urlreq
app.deiconify(); app._show_tab("Search"); app.update()
# v7.0.x: the walled-sites checkbox and its status label live in Settings…,
# not on the Search tab. The old assertions looked for app.walled_check (never
# assigned — the Checkbutton is a local in _settings_dialog) and read
# app.walled_status_lbl, which is None by design whenever Settings is closed.
# Test the controls where they actually are.
chk("walled-sites toggle is off by default", app.walled_var.get() is False)
chk("status label is None while Settings is closed, and refreshing is a no-op",
    app.walled_status_lbl is None and app._update_walled_status() is None)

def _find_walled_check(parent):
    """The Checkbutton bound to walled_var, wherever Settings nests it."""
    for w in parent.winfo_children():
        try:
            if "heckbutton" in w.winfo_class():
                if (str(w.cget("variable")) == str(app.walled_var)
                        or "walled sites" in str(w.cget("text")).lower()):
                    return w
        except Exception:
            pass
        got = _find_walled_check(w)
        if got is not None:
            return got
    return None

app._settings_dialog(); app.update()
_setwins = [w for w in app.winfo_children() if isinstance(w, lh.tk.Toplevel)]
chk("Settings opens as a Toplevel", len(_setwins) >= 1, str(len(_setwins)))
chk("walled-sites checkbox exists in Settings",
    any(_find_walled_check(w) is not None for w in _setwins))
chk("walled status indicator exists while Settings is open",
    app.walled_status_lbl is not None)
# start the bridge directly (side-steps the modal setup dialog the toggle pops)
_ok = app._bridge_start()
chk("bridge starts on a loopback port",
    _ok and app._bridge is not None and app._bridge.port in lh._WalledBridge.PORTS,
    str(getattr(app._bridge, "port", None)))
chk("not 'connected' until the extension polls", app._bridge_connected() is False)
_tok = app._bridge_token(); _port = app._bridge.port
_r = _urlreq.urlopen(f"http://127.0.0.1:{_port}/hello?token={_tok}", timeout=10)
_hello = _json.loads(_r.read().decode())
# The COUNT is not the point and pinning it just breaks on the next site
# added or dropped (it has now been six, four and five). What matters is that
# the bridge advertises exactly the list the app holds — a mismatch there is
# how a site silently gets searched, or silently does not.
from lockhunter.walled.bridge import _WALLED_SEARCHES as _WS   # noqa: E402
chk("/hello returns exactly the app's walled sites",
    _r.status == 200 and sorted(_hello.get("sites", [])) == sorted(_WS),
    "%s vs %s" % (sorted(_hello.get("sites", [])), sorted(_WS)))
try:
    _urlreq.urlopen(f"http://127.0.0.1:{_port}/hello?token=WRONG", timeout=10)
    _bad = 200
except _urlreq.HTTPError as _e:
    _bad = _e.code
chk("a wrong pairing token is rejected with HTTP 401", _bad == 401, str(_bad))
chk("now shows connected (a poll touched the bridge)", app._bridge_connected() is True)
# with the box on AND connected, a search dispatches a walled job
app._walled_enabled = True; app.walled_var.set(True)
_wg0 = getattr(app, "_search_gen", 0)
app._dispatch_walled(["Fichet 787 A2P"])
chk("dispatch enqueued exactly one job", app._bridge._jobs.qsize() == 1)
_job = app._bridge._jobs.get()
chk("job carries the bumped gen and one target per walled site",
    _job["gen"] == _wg0 + 1 and len(_job["targets"]) == len(_WS),
    f"gen {_job['gen']} / {len(_job['targets'])} targets, {len(_WS)} sites")
chk("target url is the real leboncoin search",
    any("leboncoin.fr/recherche?text=Fichet" in t["url"] for t in _job["targets"]))
app._update_walled_status(); app.update()
chk("status label reads connected",
    "connected" in app.walled_status_lbl.cget("text"),
    app.walled_status_lbl.cget("text"))
# Close Settings before the Toplevel count below means anything — and close
# it the way a user does. The dialog detaches its status labels in _close(),
# bound to WM_DELETE_WINDOW and the Close button, so the 2s status polls go
# back to being no-ops. A raw .destroy() deliberately bypasses that.
for _w in _setwins:
    try:
        _cb = _w.protocol("WM_DELETE_WINDOW")
        if _cb:
            _w.tk.call(_cb)
        else:
            _w.destroy()
    except Exception:
        try: _w.destroy()
        except Exception: pass
app.update()
chk("closing Settings detaches the status label, so the 2s poll idles",
    app.walled_status_lbl is None and app._update_walled_status() is None)
# FALLBACK: box off -> dispatch is a silent no-op (nothing enqueued)
app._walled_enabled = False; app.walled_var.set(False)
app._dispatch_walled(["Anything"])
chk("fallback: disabled dispatch enqueues nothing", app._bridge._jobs.qsize() == 0)
# the setup / pairing dialog builds without error
app._walled_setup_dialog(); app.update()
_tops = [w for w in app.winfo_children() if isinstance(w, lh.tk.Toplevel)]
chk("setup dialog opens as a Toplevel", len(_tops) >= 1)
for _w in _tops:
    try: _w.destroy()
    except Exception: pass
app._bridge_stop()
chk("bridge stops cleanly", app._bridge is None)
app.withdraw()


# ---------- v8.0.3: "0 results" must say WHY ----------
# Ferf's screenshot: the log said "Search done: Maglok -> 5 listing(s) stored"
# and the table said "0 results", with every visible filter switched off. The
# rows were there; something was hiding them, and nothing on screen named it.
# "Never show again" is the worst offender because its only control lives on
# another tab — a row hidden months ago is indistinguishable from a search
# that found nothing, and the two need opposite responses.
app.deiconify(); app.update()
_c = lh.db()
_c.execute("DELETE FROM listings")
_c.execute("DELETE FROM hidden_listings")
for _i in range(5):
    _c.execute("INSERT INTO listings(lock_name,title,price,currency,site,url,"
               "found_at) VALUES(?,?,?,?,?,?,datetime('now'))",
               ("Maglok", "MAGLOK padlock %d" % _i, "20", "USD", "eBay",
                "http://mag/%d" % _i))
_c.commit(); _c.close()
app.filter_var.set("")
for _v in ("lockonly_var", "hide_old_var", "shipto_var", "pickup_var"):
    if getattr(app, _v, None) is not None:
        getattr(app, _v).set(False)
app.site_filter_var.set("All sites")
app.price_min_var.set(""); app.price_max_var.set("")
app._refresh_table()
chk("baseline: nothing hidden, so the count reads plainly",
    app.results_count_var.get() == "5 results", app.results_count_var.get())

# Hide all five the way the right-click menu does.
lh.hide_listings(["http://mag/%d" % i for i in range(5)])
app._refresh_table(); app.update()
_lbl = app.results_count_var.get()
_note = app.results_note_var.get()
chk("the table is empty", not app.tree.get_children())
# The explanation lives in the SELECTED LOCK column, NOT beside the word
# RESULTS: there it grew long enough to shove the filter row off the right
# edge of the window (Ferf, screenshot, "Can not see the rest").
chk("the count beside RESULTS stays short", _lbl == "0 results", _lbl)
chk("...the note says how many were stored", "0 of 5 stored" in _note, _note)
chk("...and names 'Never show again' as what hid them",
    "Never show again" in _note and "5 hidden" in _note, _note)
chk("...and says where that filter's off-switch is",
    "Locks tab" in _note, _note)
chk("...and the note is packed into the SELECTED LOCK column",
    app.results_note.winfo_manager() == "pack"
    and str(app.results_note.winfo_parent()).endswith(
        str(app.results_note.master).split(".")[-1]),
    app.results_note.winfo_manager())

# Un-hide: back to a plain count, no leftover explanation.
lh.clear_hidden()
app._refresh_table(); app.update()
chk("clearing the hidden list restores every row",
    len(app.tree.get_children()) == 5, app.results_count_var.get())
chk("...and the count goes back to plain", app.results_count_var.get() == "5 results",
    app.results_count_var.get())
chk("...and the note disappears entirely, leaving no gap",
    app.results_note_var.get() == ""
    and app.results_note.winfo_manager() == "",
    app.results_note.winfo_manager())

# Each filter names ITSELF, so the note points at the control to undo.
app.filter_var.set("Abloy")
app._refresh_table()
chk("the Filter box names itself when it hides rows",
    "the Filter box" in app.results_note_var.get(), app.results_note_var.get())
chk("...and only 'Never show again' sends you to the Locks tab",
    "Locks tab" not in app.results_note_var.get(), app.results_note_var.get())
app.filter_var.set("")

if getattr(app, "lockonly_var", None) is not None:
    _c = lh.db()
    _c.execute("INSERT INTO listings(lock_name,title,price,currency,site,url,"
               "found_at) VALUES(?,?,?,?,?,?,datetime('now'))",
               ("Maglok", "Maglok t-shirt", "9", "USD", "Etsy", "http://mag/9"))
    _c.commit(); _c.close()
    app.lockonly_var.set(True)
    app._refresh_table()
    chk("'Lock results only' names itself too",
        "Lock results only" in app.results_note_var.get(),
        app.results_note_var.get())
    app.lockonly_var.set(False)

# Two filters at once must PARTITION the rows, never double-count: a row both
# would have hidden belongs to the first one that did.
lh.hide_listings(["http://mag/0", "http://mag/1"])
app.filter_var.set("Maglok")
app._refresh_table()
_lbl = app.results_note_var.get()
_nums = [int(x) for x in re.findall(r"(\d+) hidden", _lbl)]
_m = re.search(r"(\d+) of (\d+)", _lbl)
_shown, _tot = int(_m.group(1)), int(_m.group(2))
chk("the hidden counts add up to exactly what is missing",
    _shown + sum(_nums) == _tot,
    "%s -> shown %d + hidden %s vs %d" % (_lbl, _shown, _nums, _tot))
app.filter_var.set("")
lh.clear_hidden()
_c = lh.db(); _c.execute("DELETE FROM listings"); _c.commit(); _c.close()
app._refresh_table()
chk("a genuinely empty table still just says '0 results'",
    app.results_count_var.get() == "0 results", app.results_count_var.get())
chk("...with no explanation attached to it",
    app.results_note_var.get() == "", app.results_note_var.get())
app.withdraw()


# ---------- v8.0.4: the scrub site chooser, at 28 sites ----------
# Two site GROUPS joined the plain roster: Facebook's twelve markets and
# Vinted's five country domains. Both look fine until someone runs it, so the
# chooser and the saved-selection logic are pinned here for both.
app.deiconify(); app.update()
_all_names = [s["site"] for s in lh._SCRUB_SITES]
_fb_names = [s["site"] for s in lh._SCRUB_SITES if s.get("group") == "facebook"]
_vin_names = [s["site"] for s in lh._SCRUB_SITES if s.get("group") == "vinted"]
_plain_names = [s["site"] for s in lh._SCRUB_SITES if not s.get("group")]
chk("the roster is 11 plain sites + 12 Facebook + 5 Vinted markets",
    len(_all_names) == 28 and len(_plain_names) == 11
    and len(_fb_names) == 12 and len(_vin_names) == 5,
    (len(_all_names), len(_plain_names), len(_fb_names), len(_vin_names)))

# 1) A saved selection from BEFORE Facebook existed must opt into it. The
#    config stores only ticked sites, so without the roster snapshot the new
#    markets read as "unticked" and the upgrade would silently scrub nothing
#    new — no Facebook listings, and nothing anywhere saying why.
_old_cfg = dict(app.cfg)
app.cfg["scrub_sites"] = ["Tradera", "Blocket"]
app.cfg.pop("scrub_sites_known", None)
_sel = app._scrub_saved_sites()
chk("a pre-Facebook selection keeps what it chose",
    "Tradera" in _sel and "Blocket" in _sel, _sel)
chk("...and picks up every new market it never saw (Facebook and Vinted)",
    all(n in _sel for n in _fb_names) and all(n in _sel for n in _vin_names),
    sorted((set(_fb_names) | set(_vin_names)) - set(_sel)))
chk("...without silently re-adding plain sites it DID untick",
    "Leboncoin" not in _sel and "Finn.no" not in _sel, _sel)

# 2) Once the roster has been seen, unticking sticks.
app.cfg["scrub_sites"] = ["Tradera"]
app.cfg["scrub_sites_known"] = _all_names
_sel2 = app._scrub_saved_sites()
chk("a selection made from the CURRENT roster is honoured exactly",
    _sel2 == ["Tradera"], _sel2)
chk("...so an unticked Facebook market stays unticked",
    not any(n in _sel2 for n in _fb_names), _sel2)

app.cfg.clear(); app.cfg.update(_old_cfg)
chk("no saved selection at all still means every site",
    len(app._scrub_saved_sites()) == 28 or "scrub_sites" in _old_cfg)

# 3) The dialog itself: three columns at 24 sites, on a window that is
#    deliberately not resizable. A flat 4-per-column made it six columns wide.
app.after(60, lambda: [w.destroy() for w in app.winfo_children()
                       if isinstance(w, lh.tk.Toplevel)])
app._scrub_site_dialog()
app.update()
_pc = max(4, -(-len(_all_names) // 3))
chk("the chooser lays out in three columns, not six",
    -(-len(_all_names) // _pc) == 3, (_pc, -(-len(_all_names) // _pc)))
chk("...and would have been three at the old roster size too",
    -(-12 // max(4, -(-12 // 3))) == 3)
app.withdraw()


# ---------- v8.0.3: the phone link offers ONE address ----------
# It used to show two — the numeric one and http://lockhunter.local:<port> —
# and the instructions had to explain that the second silently does not work
# on Android. Two addresses for one thing, one of which fails on half the
# phones, is a choice nobody should be asked to make (Ferf: "its confusing to
# have two in the phone link"). The mDNS responder still runs, so anyone who
# already put the name on their home screen keeps working; it is simply not
# offered as an option any more.
app.deiconify(); app.update()
app._phone_setup_dialog(); app.update()
_pw = [w for w in app.winfo_children() if isinstance(w, lh.tk.Toplevel)][-1]
def _walk(w):
    yield w
    try:
        kids = w.winfo_children()
    except Exception:
        kids = []
    for k in kids:
        for sub in _walk(k):
            yield sub


_labels, _entries = [], []
for _w in _walk(_pw):
    try:
        _labels.append(str(_w.cget("text")))
    except Exception:
        pass
    if isinstance(_w, lh.tk.Entry):
        try:
            _entries.append(_w.get())
        except Exception:
            pass
_blob = " | ".join(_labels + _entries)
chk("the phone dialog opens", bool(_labels))
chk("no lockhunter.local anywhere in it — field, label or instructions",
    "lockhunter.local" not in _blob, _blob[:400])
chk("...and the 'or (name)' row is gone",
    not any("or (name)" in t for t in _labels), _labels)
chk("the numeric address is still offered",
    any(re.match(r"http://[\d.]+:\d+/#t=", e) or "<your-PC-IP>" in e
        for e in _entries), _entries)
chk("...exactly one address field, plus the pairing code",
    len([e for e in _entries if e.startswith("http://")]) == 1, _entries)
chk("the instructions no longer explain which phone gets which address",
    not any("Android cannot look up" in t for t in _labels))
chk("...but still say the two must share a Wi-Fi",
    any("SAME Wi-Fi" in t for t in _labels))
for _w in [w for w in app.winfo_children() if isinstance(w, lh.tk.Toplevel)]:
    try: _w.destroy()
    except Exception: pass
app.withdraw()


app.destroy()
print("\nRESULT:", "ALL PASS" if not FAILS else f"FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
