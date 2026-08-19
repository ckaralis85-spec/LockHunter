"""Tests for in-app marketplace health tracking: the counters that turn a
silently-broken parser into a red entry in the Site dropdown and a one-time
warning, using the searches the user already runs.

Exercises the REAL record_site_health / broken_sites / take_newly_broken_sites
against a live SQLite DB, plus the real sweep's `probed` bookkeeping and the
real _rebuild_site_menu / _warn_broken_sites with fake widgets."""
import os
import sys
import tempfile
import types

import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

FAILS = []


def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond:
        FAILS.append(name)


def fresh_db():
    tmp = tempfile.mkdtemp()
    lh.APP_DIR = tmp
    lh.DB_PATH = os.path.join(tmp, "t.db")
    lh.LOG_PATH = os.path.join(tmp, "t.log")
    lh.CFG_PATH = os.path.join(tmp, "c.json")
    lh.IMG_DIR = os.path.join(tmp, "img")
    lh.init_db()


def health(site):
    c = lh.db()
    try:
        r = c.execute("SELECT ok_count, zero_streak, notified FROM site_health"
                      " WHERE site=?", (site,)).fetchone()
    finally:
        c.close()
    return r


# a productive session: several sites delivered, one did not
def session(dead=("Catawiki",), alive=("eBay", "Etsy", "Tradera", "Subito")):
    """A full wishlist sweep: many locks, every site asked about all of them."""
    p = {s: 0 for s in dead}
    p.update({s: 3 for s in alive})
    att = {s: 60 for s in p}
    return p, att, 60


def sweep(dead=("Catawiki",), alive=("eBay", "Etsy", "Tradera", "Subito")):
    p, a, n = session(dead, alive)
    lh.record_site_health(p, a, locks_searched=n)


# Enough healthy sweeps that a site still counts as "normally delivers" after
# a full dead streak is added (see _HEALTH_MIN_RATE).
WARMUP = lh._HEALTH_ZERO_STREAK * 3


print("=== schema ===")
fresh_db()
c = lh.db()
cols = [r[1] for r in c.execute("PRAGMA table_info(site_health)")]
c.close()
chk("site_health table exists with the right columns",
    set(cols) == {"site", "ok_count", "zero_streak", "last_ok_at",
                  "last_seen_at", "notified", "sessions"}, f"got {cols}")

print("=== a working site accrues wins, never a streak ===")
fresh_db()
for _ in range(5):
    sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
ok, streak, _n = health("Catawiki")
chk("ok_count counts sessions", ok == 5, f"ok={ok}")
chk("zero_streak stays 0", streak == 0)
chk("a healthy site is never flagged", "Catawiki" not in lh.broken_sites())

print("=== a site that dies gets flagged — but only after a real streak ===")
fresh_db()
for _ in range(WARMUP):                 # earn the right to be judged
    sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
for i in range(lh._HEALTH_ZERO_STREAK):
    sweep(dead=("Catawiki",))
    flagged = "Catawiki" in lh.broken_sites()
    last = (i == lh._HEALTH_ZERO_STREAK - 1)
    chk(f"streak {i+1}/{lh._HEALTH_ZERO_STREAK}: flagged={flagged}",
        flagged == last, "flagged too early" if flagged else "never flagged")
chk("other sites are not flagged", set(lh.broken_sites()) == {"Catawiki"},
    str(lh.broken_sites()))

print("=== one good result clears it instantly ===")
sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
chk("recovered site drops off the broken list", not lh.broken_sites())
_ok, streak, notified = health("Catawiki")
chk("streak reset to 0", streak == 0)
chk("warning re-armed for next time", notified == 0)

print("=== a site that has NEVER delivered is never blamed ===")
fresh_db()
for _ in range(lh._HEALTH_ZERO_STREAK + 4):
    sweep(dead=("Taobao (CN)",))
chk("never-successful site not flagged", "Taobao (CN)" not in lh.broken_sites(),
    str(lh.broken_sites()))

print("=== an unproductive search blames nobody (obscure lock) ===")
fresh_db()
for _ in range(3):
    sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
for _ in range(lh._HEALTH_ZERO_STREAK + 3):
    # only ONE site found anything — below _HEALTH_MIN_SITES, so this search
    # says nothing about the sites that came back empty
    lh.record_site_health({"eBay": 2, "Catawiki": 0, "Etsy": 0},
                          {"eBay": 60, "Catawiki": 60, "Etsy": 60},
                          locks_searched=60)
chk("no site flagged after unproductive searches", not lh.broken_sites(),
    str(lh.broken_sites()))
_ok, streak, _n = health("Catawiki")
chk("zero_streak untouched by unproductive searches", streak == 0, f"{streak}")

print("=== a SINGLE search never condemns anyone (the big false-positive) ===")
fresh_db()
for _ in range(WARMUP):
    sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))   # earn ok_count
# now 10 ordinary one-lock searches that each find hits on a few sites: the
# ~45 sites that didn't stock THAT lock must not be blamed for it
for _ in range(10):
    lh.record_site_health({"eBay": 4, "Etsy": 2, "Delcampe": 1,
                           "Catawiki": 0, "Tradera": 0, "Subito": 0},
                          {"eBay": 1, "Etsy": 1, "Delcampe": 1,
                           "Catawiki": 1, "Tradera": 1, "Subito": 1},
                          locks_searched=1)
chk("ten single searches flag nobody", not lh.broken_sites(),
    str(lh.broken_sites()))
_ok, streak, _n = health("Catawiki")
chk("single searches leave zero_streak at 0", streak == 0, f"{streak}")
chk("but wins from single searches still count",
    health("eBay")[0] >= 10, str(health("eBay")))

print("=== a cancelled hunt that covered a handful blames nobody ===")
fresh_db()
for _ in range(WARMUP):
    sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
for _ in range(6):     # cancelled after 5 locks, six times over
    p, a, _n = session(dead=("Catawiki",))
    a = {k: 5 for k in a}
    lh.record_site_health(p, a, locks_searched=5)
chk("cancelled hunts flag nobody", not lh.broken_sites(), str(lh.broken_sites()))

print("=== a site only probed for a few locks isn't judged (OLX per-country) ===")
fresh_db()
for _ in range(WARMUP):
    lh.record_site_health({"OLX (pt)": 1, "eBay": 5, "Etsy": 3, "Subito": 2},
                          {"OLX (pt)": 2, "eBay": 60, "Etsy": 60, "Subito": 60},
                          locks_searched=60)
for _ in range(lh._HEALTH_ZERO_STREAK + 2):
    # full sweeps, but OLX (pt) is only asked about 2 Portuguese locks
    lh.record_site_health({"OLX (pt)": 0, "eBay": 5, "Etsy": 3, "Subito": 2},
                          {"OLX (pt)": 2, "eBay": 60, "Etsy": 60, "Subito": 60},
                          locks_searched=60)
chk("rarely-probed site never flagged", "OLX (pt)" not in lh.broken_sites(),
    str(lh.broken_sites()))

print("=== a partial outage must not condemn every other site ===")
# Only eBay + 2 others get through (proxy/DNS trouble). A flat "3 sites
# delivered = productive" made this look like a healthy sweep and gave the
# other ~45 a strike each; productivity is now proportional.
fresh_db()
ALL = ["eBay", "Etsy", "Catawiki", "Tradera", "Subito", "Delcampe",
       "Bland.is (IS)", "Maltapark (MT)", "Osta.ee (EE)", "Kufar (BY)",
       "Willhaben", "Blocket"]
for _ in range(WARMUP):                            # everyone healthy first
    lh.record_site_health({s: 2 for s in ALL}, {s: 60 for s in ALL},
                          locks_searched=60)
for _ in range(lh._HEALTH_ZERO_STREAK + 3):        # outage: 3 of 12 respond
    p = {s: (2 if s in ("eBay", "Etsy", "Catawiki") else 0) for s in ALL}
    lh.record_site_health(p, {s: 60 for s in ALL}, locks_searched=60)
chk("partial outage flags nobody", not lh.broken_sites(), str(lh.broken_sites()))
# …but a genuine single-site failure, with everyone else fine, still flags
for _ in range(lh._HEALTH_ZERO_STREAK):
    p = {s: (0 if s == "Tradera" else 2) for s in ALL}
    lh.record_site_health(p, {s: 60 for s in ALL}, locks_searched=60)
chk("one dead site among healthy ones still flags",
    set(lh.broken_sites()) == {"Tradera"}, str(lh.broken_sites()))

print("=== an attempt means one LOCK, not one query variant ===")
fresh_db()
probed, attempts = {}, {}
lh.search_catawiki_direct = lambda *a, **k: []
for attr in dir(lh):
    if attr.startswith("search_") and attr.endswith("_direct") \
            and attr not in ("search_bazaar_direct", "search_catawiki_direct"):
        setattr(lh, attr, lambda *a, **k: [])
# a catalog entry that expands into 3 query components, counted once
for i, comp in enumerate(["Lips 1237", "Nemef 4119", "Nemef 4119 6 pin"]):
    lh.run_extra_marketplace_probes(comp, lambda s: None, probed=probed,
                                    attempts=(attempts if i == 0 else None))
chk("three components count as ONE attempt",
    attempts.get("Catawiki") == 1, f"got {attempts.get('Catawiki')}")

print("=== two months of realistic daily hunting must flag NOBODY ===")
# 48 sites, 60 consecutive 255-lock sweeps. Four of the sites are genuinely
# niche and only stock one of the user's locks about one sweep in seven —
# without the hit-rate gate those got condemned inside a month purely for
# being small.
import random                                                  # noqa: E402
fresh_db()
BIG = [f"Site{i}" for i in range(44)] + ["eBay", "Etsy", "Catawiki", "Tradera"]
NICHE = {"Site40", "Site41", "Site42", "Site43"}
random.seed(7)


def daily_hunt(dead=()):
    p = {}
    for s in BIG:
        if s in dead:
            p[s] = 0
        elif s in NICHE:
            p[s] = 1 if random.random() < 0.15 else 0
        else:
            p[s] = random.randint(0, 6)
    lh.record_site_health(p, {s: 255 for s in BIG}, locks_searched=255)


for _ in range(60):
    daily_hunt()
chk("60 daily hunts produce no false flags", not lh.broken_sites(),
    str(lh.broken_sites()))
chk("niche sites are on record but unjudged",
    health("Site41") is not None and "Site41" not in lh.broken_sites())
for _ in range(lh._HEALTH_ZERO_STREAK):
    daily_hunt(dead=("Catawiki",))
chk("a site that genuinely dies is still caught",
    set(lh.broken_sites()) == {"Catawiki"}, str(lh.broken_sites()))
for _ in range(3):
    daily_hunt()
chk("and clears the moment it works again", not lh.broken_sites(),
    str(lh.broken_sites()))

print("=== the warning fires ONCE per breakage ===")
fresh_db()
for _ in range(WARMUP):
    sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
for _ in range(lh._HEALTH_ZERO_STREAK):
    sweep(dead=("Catawiki",))
chk("first call reports it", lh.take_newly_broken_sites() == ["Catawiki"])
chk("second call is silent", lh.take_newly_broken_sites() == [])
sweep(dead=("Catawiki",))
chk("still silent while it stays broken", lh.take_newly_broken_sites() == [])
chk("but it stays red in the dropdown", "Catawiki" in lh.broken_sites())
# recover, then break again -> the user IS told again
sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
for _ in range(lh._HEALTH_ZERO_STREAK):
    sweep(dead=("Catawiki",))
chk("a NEW breakage warns again", lh.take_newly_broken_sites() == ["Catawiki"])

print("=== the sweep reports what every site returned, zeros included ===")
fresh_db()
calls = []


def fake_probe(name):
    def f(lock_name, status_cb, deep=False, **kw):
        calls.append(name)
        if name == "Catawiki":
            return []                    # this one is dead
        return [{"title": f"{name} Abus", "url": f"https://x/{name}",
                 "site": name, "price": "10", "currency": "EUR"}]
    return f


for attr in dir(lh):
    if attr.startswith("search_") and attr.endswith("_direct") \
            and attr != "search_bazaar_direct":
        label = attr[len("search_"):-len("_direct")]
        setattr(lh, attr, fake_probe(label))
# give the two labels the sweep looks up by name real behaviour
lh.search_catawiki_direct = fake_probe("Catawiki")
lh.search_etsy_direct = fake_probe("Etsy")
probed = {}
out = lh.run_extra_marketplace_probes("abus", lambda s: None, probed=probed)
chk("probed covers every attempted site", len(probed) >= 40, f"{len(probed)}")
chk("a dead site is recorded as 0 (not omitted)",
    probed.get("Catawiki") == 0, f"got {probed.get('Catawiki')!r}")
chk("a live site is recorded with its count",
    probed.get("Etsy", 0) >= 1, f"got {probed.get('Etsy')!r}")
chk("sweep still returns the live results", len(out) >= 1)
# and it accumulates across locks in one hunt
lh.run_extra_marketplace_probes("abus", lambda s: None, probed=probed)
chk("counts accumulate across locks (hunt = one session)",
    probed.get("Etsy", 0) >= 2 and probed.get("Catawiki") == 0,
    f"etsy={probed.get('Etsy')} cat={probed.get('Catawiki')}")

print("=== END TO END through the REAL hunt worker ===")
# A dead Catawiki, a healthy everyone-else, 25 locks — the real worker, real
# _insert_listing_row, real record_site_health. Proves the whole chain from
# "a parser returns nothing" to "the site is flagged".
import queue                                                   # noqa: E402

fresh_db()
lh.ebay_api_enabled = lambda: False
lh.search_ebay_direct = lambda *a, **k: [
    {"title": "ABUS 85/50 padlock", "price": "10", "currency": "EUR",
     "site": "eBay", "url": f"https://ebay/{a[0]}", "shipping": "yes"}]
lh.search_bazaar_direct = lambda *a, **k: []
lh.verify_listings = lambda r, cb: r
lh._wl_save_seen = lambda urls: None
_LIVE = ("Etsy", "Tradera", "Subito", "Delcampe")


def fake_sweep(lock_name, status_cb, origin="", deep=False, probed=None,
               attempts=None):
    out = []
    for s in _LIVE:
        out.append({"title": f"{s} ABUS 85/50 padlock", "price": "9",
                    "currency": "EUR", "site": s,
                    "url": f"https://{s}/{lock_name}", "shipping": "yes"})
    if probed is not None:
        for s in _LIVE:
            probed[s] = probed.get(s, 0) + 1
            if attempts is not None:
                attempts[s] = attempts.get(s, 0) + 1
        probed["Catawiki"] = probed.get("Catawiki", 0) + 0     # dead parser
        if attempts is not None:
            attempts["Catawiki"] = attempts.get("Catawiki", 0) + 1
    return out


lh.run_extra_marketplace_probes = fake_sweep
names = [f"Lock {i}" for i in range(25)]


def run_hunt():
    # _dispatch_walled hands walled sites to the browser extension. The fake
    # `self` predates that feature, so the real worker hit AttributeError and
    # this suite died at 38 of 55 checks. Stubbed here the same way
    # batch_hunt_test does it — the point of this suite is site health, not
    # the walled bridge.
    w = types.SimpleNamespace(q=queue.Queue(), _wishlist_hunt_cancel=False,
                              _wishlist_hunt_running=True,
                              _dispatch_walled=lambda *a, **k: None)
    lh.LockHunter._wishlist_hunt_worker(w, names, "")
    return w


for _ in range(WARMUP):                  # clean sweeps: everyone earns ok
    run_hunt()
h = health("Catawiki")
chk("dead site is on the board after real hunts", h is not None, str(h))
chk("live sites banked wins", health("Etsy")[0] >= WARMUP, str(health("Etsy")))
chk("dead site banked no wins", health("Catawiki")[0] == 0, str(health("Catawiki")))
chk("not flagged yet (never delivered → never blamed)",
    "Catawiki" not in lh.broken_sites(), str(lh.broken_sites()))

# Start clean for the breakage phase: the run above deliberately kept
# Catawiki dead, and those blank sessions would drag its hit rate below
# _HEALTH_MIN_RATE — which is exactly the protection being tested elsewhere.
fresh_db()
_LIVE = ("Etsy", "Tradera", "Subito", "Delcampe", "Catawiki")
for _ in range(WARMUP):
    run_hunt()
chk("Catawiki now has wins", health("Catawiki")[0] >= lh._HEALTH_MIN_OK, str(health("Catawiki")))
_LIVE = ("Etsy", "Tradera", "Subito", "Delcampe")      # its parser breaks
for i in range(lh._HEALTH_ZERO_STREAK):
    run_hunt()
chk("real hunts flag the broken site", "Catawiki" in lh.broken_sites(),
    str(lh.broken_sites()))
chk("healthy sites never flagged", set(lh.broken_sites()) == {"Catawiki"},
    str(lh.broken_sites()))
chk("eBay tracked during hunts too", health("eBay") and health("eBay")[0] > 0,
    str(health("eBay")))
chk("the warning fires for it once", lh.take_newly_broken_sites() == ["Catawiki"])
# and a cancelled hunt afterwards must not pile on
w = types.SimpleNamespace(q=queue.Queue(), _wishlist_hunt_cancel=True,
                          _dispatch_walled=lambda *a, **k: None,
                          _wishlist_hunt_running=True)
_before = health("Tradera")
lh.LockHunter._wishlist_hunt_worker(w, names, "")
chk("an immediately-cancelled hunt changes nothing",
    health("Tradera")[:2] == _before[:2], f"{_before} -> {health('Tradera')}")

print("=== dropdown: broken sites are added and coloured red ===")


class FakeMenu:
    def __init__(s):
        s.items = []
    def delete(s, a, b=None):
        s.items = []
    def add_command(s, label=None, foreground=None, command=None, **kw):
        s.items.append((label, foreground))


s = types.SimpleNamespace()
s.C_BAD = lh.LockHunter.C_BAD
s.site_filter_menu = FakeMenu()
s.site_filter_var = types.SimpleNamespace(set=lambda v: None, get=lambda: "All sites")
s._site_menu_state = None
s._refresh_table = lambda: None
R = lh.LockHunter._rebuild_site_menu
R(s, ["All sites", "eBay", "Etsy", "Catawiki"], {"Catawiki": 5})
labels = [l for l, _f in s.site_filter_menu.items]
reds = [l for l, f in s.site_filter_menu.items if f == lh.LockHunter.C_BAD]
chk("every choice is listed", len(labels) == 4, str(labels))
chk("the broken one is the only red one", len(reds) == 1 and "Catawiki" in reds[0],
    str(reds))
chk("red entry says why", "not responding" in reds[0], str(reds))
chk("healthy entries are plain", all(f is None for l, f in s.site_filter_menu.items
                                     if not l.startswith("Catawiki")))
before = list(s.site_filter_menu.items)
R(s, ["All sites", "eBay", "Etsy", "Catawiki"], {"Catawiki": 5})
chk("identical state does not rebuild the menu", s.site_filter_menu.items == before)
R(s, ["All sites", "eBay", "Etsy", "Catawiki"], {})
chk("recovery removes the red", not [f for _l, f in s.site_filter_menu.items if f])

print("=== the popup fires once, and says something useful ===")
fresh_db()
shown = []
lh.messagebox = types.SimpleNamespace(
    showwarning=lambda title, msg: shown.append((title, msg)))
w = types.SimpleNamespace(_refresh_table=lambda: None)
W = lh.LockHunter._warn_broken_sites
W(w)
chk("nothing broken -> no popup", not shown)
for _ in range(WARMUP):
    sweep(dead=(), alive=("eBay", "Etsy", "Catawiki"))
for _ in range(lh._HEALTH_ZERO_STREAK):
    sweep(dead=("Catawiki",))
W(w)
chk("breakage -> exactly one popup", len(shown) == 1, str(shown))
chk("popup names the site", "Catawiki" in shown[0][1])
chk("popup explains it isn't the user's fault",
    "changed its page layout" in shown[0][1])
W(w)
chk("no repeat popup on the next search", len(shown) == 1)

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
