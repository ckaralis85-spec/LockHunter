"""v8.0.4d: the desktop's resolve_collector — Compare accepts a collector NAME
as well as a profile link/id. A name is resolved to a member id via LPU's
public leaderboard (fetch_leaderboard), the twin of the phone page's
resolveCollector. Case-insensitive; a shared name resolves to the highest-ranked
member; the 'no display name' placeholder is never a match."""
import _paths
import sys
sys.path.insert(0, _paths.REPO_ROOT)

import lockhunter.services.owners as owners
import lockhunter.services.lpu_profile as lp

P = F = 0
def chk(name, cond, detail=""):
    global P, F
    if cond:
        P += 1; print("  ok  ", name)
    else:
        F += 1; print("  FAIL", name, detail)

# fetch_leaderboard returns a list of member dicts (it already unwraps {data:[]})
FAKE = [
    {"displayName": "Sidepicks", "id": "pzSak8xusHdeNlD0JmTru5kMrww2", "own": 322, "recordedLocks": 359},
    {"displayName": "Twins", "id": "LOWID", "recordedLocks": 5},
    {"displayName": "Twins", "id": "HIGHID", "recordedLocks": 40},
    {"displayName": "no display name", "id": "NONAME", "recordedLocks": 100},
    {"displayName": "Ferf", "id": "FERFID", "own": 718},
]
def use_fake():
    owners.fetch_leaderboard = lambda status_cb=lambda s: None: list(FAKE)
    lp._LEADERBOARD_INDEX = None

# --- a link / bare id parses directly, and must NOT fetch the leaderboard ---
owners.fetch_leaderboard = lambda *a, **k: (_ for _ in ()).throw(
    AssertionError("leaderboard fetched for a link/id"))
lp._LEADERBOARD_INDEX = None
chk("a profile link parses to its uid, no leaderboard fetch",
    lp.resolve_collector("https://lpubelts.com/#/profile/ABCdef123456?name=X")
    == ("ABCdef123456", None))
chk("a bare member id parses directly, no leaderboard fetch",
    lp.resolve_collector("pzSak8xusHdeNlD0JmTru5kMrww2")
    == ("pzSak8xusHdeNlD0JmTru5kMrww2", None))

# --- name resolution ---
use_fake()
chk("a NAME resolves to its uid + display name",
    lp.resolve_collector("Sidepicks") == ("pzSak8xusHdeNlD0JmTru5kMrww2", "Sidepicks"))
use_fake()
chk("name match is case-insensitive",
    lp.resolve_collector("SIDEPICKS")[0] == "pzSak8xusHdeNlD0JmTru5kMrww2")
use_fake()
chk("a shared name resolves to the highest-ranked (most recorded locks)",
    lp.resolve_collector("twins") == ("HIGHID", "Twins"))

use_fake()
try:
    lp.resolve_collector("no display name"); chk("placeholder rejected", False)
except ValueError as e:
    chk("the 'no display name' placeholder is never a match", "No collector named" in str(e))
use_fake()
try:
    lp.resolve_collector("zzz-nobody"); chk("unknown rejected", False)
except ValueError as e:
    chk("an unknown name raises a clear ValueError", "No collector named" in str(e))
try:
    lp.resolve_collector("   "); chk("empty rejected", False)
except ValueError as e:
    chk("empty input asks for a name or link", "name" in str(e).lower())

# the index is cached after the first build (no second fetch for a second lookup)
use_fake()
lp.resolve_collector("Sidepicks")
owners.fetch_leaderboard = lambda *a, **k: (_ for _ in ()).throw(
    AssertionError("leaderboard re-fetched — index not cached"))
chk("the leaderboard index is cached for the session",
    lp.resolve_collector("Ferf")[0] == "FERFID")

# v8.0.4: a leaderboard the desktop can't READ (bot-wall / HTML / non-200 — the
# LPU rate-limit pattern) must become ONE clear, actionable line telling the
# user to paste the link — never a raw json() "Expecting value: line 1 column 1".
import json as _json
lp._LEADERBOARD_INDEX = None
def _boom(status_cb=lambda s: None):
    raise _json.JSONDecodeError("Expecting value", "doc", 0)   # what json() throws on HTML
owners.fetch_leaderboard = _boom
try:
    lp.resolve_collector("Ferf"); chk("leaderboard read failure surfaced", False)
except ValueError as e:
    msg = str(e)
    chk("a leaderboard read failure says paste-the-link, not a raw JSON error",
        "profile link" in msg and "Expecting value" not in msg, msg)
except Exception as e:
    chk("a leaderboard read failure is a clean ValueError, not a raw error",
        False, "%s: %s" % (type(e).__name__, e))

# v8.0.4: a single odd row (rank field is a LIST) must not blow up the whole
# index build — the phone's Number()||0 never throws; the desktop must not either.
lp._LEADERBOARD_INDEX = None
owners.fetch_leaderboard = lambda status_cb=lambda s: None: [
    {"displayName": "Ferf", "id": "FERFID", "own": 718},
    {"displayName": "OddRow", "id": "ODDID", "recordedLocks": 0, "own": ["x", "y", "z"]},
]
try:
    r = lp.resolve_collector("Ferf")
    chk("a list-valued rank field doesn't crash the index build", r == ("FERFID", "Ferf"), r)
except Exception as e:
    chk("a list-valued rank field doesn't crash the index build", False,
        "%s: %s" % (type(e).__name__, e))

print("\nRESULT: %d passed, %d failed" % (P, F))
sys.exit(1 if F else 0)
