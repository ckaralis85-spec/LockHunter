"""The Lock Bazaar feed is fetched, not hunted for.

An LPU moderator reviewing this code said the way it found the Bazaar JSON was
"a little confusing as that url should be static but it works". They were
right, and the half they could not see from the outside was worse than
confusing: when every known URL failed, _discover_bazaar_feed() fetched
lpulocks.com, pulled up to 20 script URLs out of the HTML, downloaded each one
and grepped the bundles for a JSON path — with a browser User-Agent, because
the site refuses non-browser agents.

That is ~21 requests at a community-run site, from every user's machine, at the
moment the feed is already failing. It is gone, and the moderator has since
confirmed the LPU and Bazaar JSON URLs are static. These checks are what stop
it, or anything like it, coming back.

Run: python tests/bazaar_feed_test.py
"""
import ast
import io
import os
import sys
import tempfile

os.environ["HOME"] = tempfile.mkdtemp(prefix="lh-bazaar-")

import _bootstrap                      # noqa: F401  (stub tkinter + sys.path)
import _paths
import _source

sys.argv = ["lock_hunter.py"]
import lock_hunter as lh               # noqa: E402
from lockhunter.marketplaces import probes   # noqa: E402

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


FEED = "https://data.lpulocks.com/lockbazaar/lockBazaarData.json"


class Recorder(object):
    """Stands in for `requests` inside the probe module and writes down every
    URL asked for."""

    def __init__(self, reply):
        self.urls = []
        self._reply = reply

    def get(self, url, **kw):
        self.urls.append(url)
        return self._reply(url)


class Reply(object):
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def run(reply, reset=True):
    """Call _bazaar_dataset with `requests` replaced. Returns (data, urls, msgs)."""
    if reset:
        probes._bazaar_cache.update(data=None, at=None, url=None, fail_at=None)
    rec = Recorder(reply)
    real = probes.requests
    probes.requests = rec
    msgs = []
    try:
        data = probes._bazaar_dataset(msgs.append)
    finally:
        probes.requests = real
    return data, rec.urls, msgs


ROW = {"name": "someone", "sellerId": "abc", "make": "Abloy", "model": "PL 350",
       "belt": "Blue", "price": "$100", "url": "https://example.invalid/1",
       "available": True}

print("== the happy path is ONE request to ONE published feed ==")
data, urls, _ = run(lambda u: Reply(200, {"listings": [dict(ROW)]}))
chk("returns the listings", isinstance(data, list) and len(data) == 1, repr(data)[:120])
chk("made exactly one request", len(urls) == 1, str(urls))
chk("…to the published data feed", urls == [FEED], str(urls))

print("== the second call inside the cache window makes no request at all ==")
data2, urls2, _ = run(lambda u: Reply(200, {"listings": [dict(ROW)]}), reset=False)
chk("served from cache", data2 == data)
chk("no further requests", urls2 == [], str(urls2))

print("== a dead feed does NOT send the app looking ==")
dead, urls3, msgs3 = run(lambda u: Reply(404, None, "nope"))
chk("returns None", dead is None, repr(dead)[:80])
chk("still exactly one request", len(urls3) == 1, str(urls3))
chk("never fetched the website itself",
    not any("//lpulocks.com" in u or u.endswith("lpulocks.com") for u in urls3),
    str(urls3))
chk("never fetched a script bundle", not any(u.endswith(".js") for u in urls3),
    str(urls3))
blob = " ".join(msgs3)
chk("says so in words", "did not respond" in blob, blob[:120])
chk("…and points at the update check rather than guessing",
    "update" in blob.lower(), blob[:160])

print("== a feed that answers with junk is handled the same way ==")
junk, urls4, _ = run(lambda u: Reply(200, None, "<html>nope</html>"))
chk("returns None on unparseable JSON", junk is None)
chk("one request, no crawl", len(urls4) == 1, str(urls4))

print("== both documented shapes still parse ==")
for key in ("validListings", "listings"):
    d, _u, _m = run(lambda u, k=key: Reply(200, {k: [dict(ROW)]}))
    chk("a feed keyed %r is read" % key, isinstance(d, list) and len(d) == 1)
d, _u, _m = run(lambda u: Reply(200, {"allEntries": [{"listings": [dict(ROW)]}]}))
chk("a feed keyed 'allEntries' is still flattened", isinstance(d, list) and bool(d))

print("== non-lock rows are still dropped ==")
d, _u, _m = run(lambda u: Reply(200, {"listings": [
    dict(ROW), dict(ROW, listingType="Tools"),
    dict(ROW, listingType="Gift Certificate")]}))
chk("tools and gift certificates are filtered out",
    isinstance(d, list) and len(d) == 1, repr(d)[:120])

print("== a failed feed is remembered, not re-asked once per lock ==")
# The cache only ever remembered SUCCESS. A feed that was down, empty, or had
# changed shape was re-fetched for every lock in the hunt — 250 requests to
# data.lpulocks.com on a 250-lock hunt.
probes._bazaar_cache.update(data=None, at=None, url=None, fail_at=None)
seen = []


def _count(reply):
    d, u, _m = run(reply, reset=False)
    seen.extend(u)
    return d


_count(lambda u: Reply(404, None, "nope"))
for _ in range(20):
    _count(lambda u: Reply(404, None, "nope"))
chk("20 more locks after a failure make NO further requests",
    len(seen) == 1, "%d requests" % len(seen))
chk("…and the answer is still 'unavailable'",
    probes._bazaar_dataset(lambda m: None) is None)

print("== an EMPTY feed is a real answer, and is cached like any other ==")
probes._bazaar_cache.update(data=None, at=None, url=None, fail_at=None)
seen2 = []
for _ in range(5):
    _d, _u, _m = run(lambda u: Reply(200, {"listings": []}), reset=False)
    seen2.extend(_u)
chk("an empty bazaar is fetched once, not five times", len(seen2) == 1,
    "%d requests" % len(seen2))

print("== the success cache outlives a long hunt ==")
chk("the success TTL is at least an hour", probes._BAZAAR_OK_TTL >= 3600,
    str(probes._BAZAAR_OK_TTL))
chk("a failure is remembered for at least ten minutes",
    probes._BAZAAR_FAIL_TTL >= 600, str(probes._BAZAAR_FAIL_TTL))

print("== the discovery crawl is gone, and cannot come back quietly ==")
chk("_discover_bazaar_feed is not defined anywhere",
    not hasattr(lh, "_discover_bazaar_feed")
    and not hasattr(probes, "_discover_bazaar_feed"))
SRC = "\n".join(io.open(_q, encoding="utf-8").read() for _q in _source.sources())
chk("no source defines it", "def _discover_bazaar_feed" not in SRC)
chk("BAZAAR_DATA_URLS holds exactly one URL", probes.BAZAAR_DATA_URLS == [FEED],
    str(probes.BAZAAR_DATA_URLS))
chk("…and it is the data subdomain, not the website",
    probes.BAZAAR_DATA_URLS[0].startswith("https://data.lpulocks.com/"))

# The website itself may still be LINKED (BAZAAR_URL opens in a browser when
# the user clicks through); what it must not be is FETCHED.
fetched = []
for _q in _source.sources():
    for node in ast.walk(ast.parse(io.open(_q, encoding="utf-8").read())):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        if name not in ("get", "post", "head", "request", "_scrape_get"):
            continue
        for a in list(node.args) + [k.value for k in node.keywords]:
            if isinstance(a, ast.Constant) and isinstance(a.value, str) \
                    and "lpulocks.com" in a.value \
                    and "data.lpulocks.com" not in a.value:
                fetched.append("%s:%d %s" % (os.path.basename(_q), node.lineno,
                                             a.value))
chk("nothing fetches lpulocks.com itself, only the data subdomain",
    not fetched, str(fetched[:4]))

# --- the lock id a listing was validated against -------------------------
#
# `_bz_lock_id` used to read only the row's `id` field. The LIVE feed's
# `listings` rows have no `id` at all -- checked against
# data.lpulocks.com, where a row's keys are: rowNum, name, sellerId,
# raflSeller, shipsTo, country, make, model, belt, mechanism, format,
# condition, keys, available, price, photo, notes, url, samelineIndex,
# listingType, packageContents. So it returned '' for every live row,
# bazaar_entries_for_lock_id() returned [] for every lock, and the "exact
# LPU-id match first" path in its three callers was dead. Silently: each
# caller unions a name-token match on top, so the feature degraded to name
# matching with nothing to show for it.
#
# It matters where one name covers several catalog entries. FIVE entries
# begin "ASSA 500" -- e84582aa, 0b82681f, b89d9e11 and ef221c67 are all named
# "ASSA 500 / Ruko 500" and differ only by `version`; d9e3829f is
# "ASSA 500 / ASSA Flexcore/Flexcore Plus". Name tokens alone attach every
# ASSA 500 listing to all five. b89d9e11 ("with barrel drivers, no
# countermilling", Blue) appears nowhere in the live Bazaar feed, so a link
# built from it opens an empty search.
from lockhunter.marketplaces.probes import _bz_lock_id          # noqa: E402
from lockhunter.services.bazaar import bazaar_entries_for_lock_id  # noqa: E402

LIVE_ROW = {   # shape verified against data.lpulocks.com -- note: no "id"
    "rowNum": 12, "name": "ASSA 500 Flexcore Oval Cylinder w/ two keys",
    "sellerId": "8AglvJL9k7dN9uqevAV5JXYyzVQ2", "country": "United States of America",
    "make": "ASSA", "model": "500 Flexcore", "belt": "Blue", "price": "$58.00",
    "url": "https://share.lpubelts.com/?id=d9e3829f&name=ASSA_500_Flexcore_Flexcore_Plus",
    "listingType": "Lock",
}
chk("a live feed row has no id field (the reason the fallback exists)",
    "id" not in LIVE_ROW)
chk("_bz_lock_id reads the id out of the row's share url",
    _bz_lock_id(LIVE_ROW) == "d9e3829f", _bz_lock_id(LIVE_ROW))
chk("an explicit id field still wins, and is still split on '-'",
    _bz_lock_id({"id": "cba41cb7-2", "url": "https://share.lpubelts.com/?id=ffffffff"})
    == "cba41cb7")
chk("'' when there is neither an id nor a usable url",
    _bz_lock_id({"url": "https://example.com/x"}) == "" and _bz_lock_id({}) == "")
chk("a sellerId in the url is not mistaken for the lock id",
    _bz_lock_id({"url": "https://share.lpubelts.com/?sellerId=8AglvJL9k7dN9uqe&id=d9e3829f"})
    == "d9e3829f")
chk("bazaar_entries_for_lock_id now finds the live row by its true lock",
    bazaar_entries_for_lock_id("d9e3829f", [LIVE_ROW]) == [LIVE_ROW])
chk("...and does NOT return it for the twin that shares its name",
    bazaar_entries_for_lock_id("b89d9e11", [LIVE_ROW]) == [],
    "b89d9e11 is a different ASSA 500 entry, absent from the live feed")

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
