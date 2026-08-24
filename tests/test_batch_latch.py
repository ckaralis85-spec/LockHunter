"""A batch hunt stops asking sites that have proven they are blocking.

A batch hunt searches ~48 sites for every lock. In a real 185-lock run about
a dozen sites answered 403/429 on EVERY lock — Leboncoin, Etsy, Gumtree (AU),
DoneDeal, Skelbiu, Allegro, Avito — and each refusal still cost a DNS lookup,
a TLS handshake and a timeout. Two strikes and the site is dropped for the
rest of that hunt.

What must hold, and what this pins:

  * Only unambiguous refusals latch. 404 must NOT: several sites answer a
    no-results search with 404, and Yahoo Auctions JP alternated between 404
    and real results inside the same run. 5xx must not either — that is a bad
    minute, not a block.
  * A site that answers in between is forgiven, so one blip cannot cost it
    the run.
  * The latch is armed only for a batch hunt. A single search tries
    everything, because that is usually the user retrying on purpose.
  * A dropped site is SAID so, once when it drops and once in the summary —
    a site that silently stopped being probed would look like a site that
    started working.

Run: python tests/test_batch_latch.py
"""
import io
import os
import sys

import _bootstrap                       # noqa: F401  (stub tkinter + sys.path)
import _paths                           # noqa: F401

sys.argv = ["lock_hunter.py"]
import lock_hunter as lh                # noqa: E402
from lockhunter.marketplaces import probes as P   # noqa: E402

FAILS = []


def chk(name, cond, detail=""):
    print("  [%s] %s%s" % ("ok" if cond else "FAIL", name,
                           "" if cond else "  %s" % detail))
    if not cond:
        FAILS.append(name)


def fresh():
    P.batch_block_disarm()
    P.batch_block_arm()


print("== not armed: nothing is ever latched ==")
P.batch_block_disarm()
for _ in range(10):
    P._batch_block_note("Etsy", 403)
chk("ten refusals outside a batch hunt latch nothing",
    not P.batch_block_dropped(), str(P.batch_block_dropped()))
chk("…and nothing is skipped", not P._batch_block_skip("Etsy"))

print("== two strikes, not one ==")
fresh()
msg1 = P._batch_block_note("Etsy", 403)
chk("one 403 does not drop the site", not P.batch_block_dropped() and msg1 == "")
chk("…and it is still probed", not P._batch_block_skip("Etsy"))
msg2 = P._batch_block_note("Etsy", 403)
chk("the second 403 drops it", P.batch_block_dropped() == {"Etsy": 403},
    str(P.batch_block_dropped()))
chk("…and says so, once", "dropping Etsy" in msg2 and "403" in msg2, msg2)
chk("…and it is not probed again", P._batch_block_skip("Etsy"))
msg3 = P._batch_block_note("Etsy", 403)
chk("a third refusal does not announce it again", msg3 == "", msg3)

print("== which statuses latch ==")
for st, should in ((403, True), (429, True), (401, True), (407, True),
                   (451, True), (0, True), (None, True),
                   # 503 MOVED to the latching group in v8.0.2. It had been
                   # grouped with 500/502 as "the site is broken, not
                   # refusing us" — defensible, but net/transport already
                   # treated 503 as a bot-wall and retried it on the
                   # alternate transport, so the one status the latch
                   # ignored was a status that doubled its own request
                   # count. Measured on a 250-lock hunt with every site
                   # 503ing: 27,750 requests and nothing ever dropped.
                   # 500/502 stay out — those are genuine server faults,
                   # often specific to one URL shape. 503 is a capacity
                   # signal, and the latch lasts one batch hunt only: a
                   # single search still tries everything.
                   (503, True),
                   (404, False), (500, False), (502, False),
                   (202, False), (247, False), (200, False)):
    fresh()
    P._batch_block_note("SiteX", st)
    P._batch_block_note("SiteX", st)
    got = "SiteX" in P.batch_block_dropped()
    chk("status %-4s %s latch" % (st, "does" if should else "does NOT"),
        got == should, "dropped=%s" % got)

print("== a site that answers is forgiven ==")
fresh()
P._batch_block_note("Avito (RU)", 429)
P._batch_block_note("Avito (RU)", 200)      # answered
P._batch_block_note("Avito (RU)", 429)
chk("403/200/403 does not drop the site", not P.batch_block_dropped(),
    str(P.batch_block_dropped()))
P._batch_block_note("Avito (RU)", 429)
chk("…but two in a row after that does",
    P.batch_block_dropped() == {"Avito (RU)": 429})

print("== the real detector is wired to the real stats call ==")
fresh()
P._probe_stats_note("Leboncoin", http=403)
P._probe_stats_note("Leboncoin", http=403)
chk("_probe_stats_note feeds the latch — every probe reports through it",
    "Leboncoin" in P.batch_block_dropped(), str(P.batch_block_dropped()))

print("== disarm reports, then forgets ==")
fresh()
P._probe_stats_note("Etsy", http=403)
P._probe_stats_note("Etsy", http=403)
P._batch_block_skip("Etsy")
P._batch_block_skip("Etsy")
P._batch_block_skip("Etsy")
dropped, saved = P.batch_block_disarm()
chk("disarm returns what was dropped", dropped == {"Etsy": 403}, str(dropped))
chk("…and how many probes it skipped", saved == 3, str(saved))
chk("…and the next hunt starts clean", not P.batch_block_dropped())
chk("…and nothing is skipped once disarmed", not P._batch_block_skip("Etsy"))

print("== the sweep summary says a site was dropped ==")
fresh()
P._probe_stats_note("Etsy", http=403)
P._probe_stats_note("Etsy", http=403)
P._probe_stats_reset()                    # per-lock reset must not clear it
chk("the per-lock stats reset does not un-drop a site",
    P.batch_block_dropped() == {"Etsy": 403}, str(P.batch_block_dropped()))
lines = P._probe_summary_lines(["Tradera"], {"Tradera": []})
blob = "\n".join(lines)
chk("the summary names the dropped site", "dropped earlier in this batch" in blob
    and "Etsy" in blob, blob)
P.batch_block_disarm()

print("== end to end: a latched site is never fetched ==")
fetched = []
real_get = P._scrape_get


def fake_get(url, status_cb=lambda s: None, label="", timeout=None,
             headers=None, attempts=2):
    fetched.append(label or url)
    return 403, ""


try:
    lh._scrape_get = fake_get
    fresh()
    # two sweeps to earn the strikes, then a third that must be quiet
    for _ in range(2):
        P.run_extra_marketplace_probes("Abloy Easy", lambda s: None)
    n_before = len(fetched)
    dropped_after_two = dict(P.batch_block_dropped())
    fetched[:] = []
    P.run_extra_marketplace_probes("Abloy Easy", lambda s: None)
    n_third = len(fetched)
    chk("the first two sweeps really did fetch", n_before > 20, str(n_before))
    chk("…and dropped every site that refused", len(dropped_after_two) > 10,
        "%d dropped" % len(dropped_after_two))
    chk("the third sweep skips them: far fewer fetches",
        n_third < n_before / 3, "%d fetches vs %d before" % (n_third, n_before))
    still = sorted(set(fetched) & set(dropped_after_two))
    chk("no dropped site was fetched again", not still, str(still[:5]))
    _, saved = P.batch_block_disarm()
    chk("…and the skipped probes were counted", saved > 0, str(saved))

    print("== a single search is unaffected ==")
    fetched[:] = []
    P.batch_block_disarm()                       # not a batch hunt
    P.run_extra_marketplace_probes("Abloy Easy", lambda s: None)
    once = len(fetched)
    fetched[:] = []
    P.run_extra_marketplace_probes("Abloy Easy", lambda s: None)
    chk("two single searches fetch the same amount — nothing latched",
        len(fetched) == once and once > 20,
        "%d then %d" % (once, len(fetched)))
finally:
    lh._scrape_get = real_get
    P.batch_block_disarm()

print("== Njuškalo asks the search endpoint, not the homepage ==")
SRC = io.open(os.path.join(_paths.REPO_ROOT, "lockhunter", "marketplaces",
                           "probes.py"), encoding="utf-8").read()
chk("the homepage form of the URL is gone", "njuskalo.hr/?trazi=" not in SRC)
chk("…replaced by the site's own search form target",
    "njuskalo.hr/search/?keywords=" in SRC)
# the parser reads /<category>/<slug>-oglas-<id>; a real result from the fixed
# URL looks like /gradevinska-stolarija/sigurnosni-lokot-assa-abloy-oglas-37425192
sample = ('<a href="/gradevinska-stolarija/sigurnosni-lokot-assa-abloy'
          '-oglas-37425192">SIGURNOSNI LOKOT ASSA ABLOY</a>')
rows = P._ld_or_anchor(sample, "https://www.njuskalo.hr",
                       r'<a[^>]+href="(/[^"]*?-oglas-(\d{6,})[^"]*)"[^>]*>(.*?)</a>')
chk("the existing parser still reads a real result from that page",
    bool(rows) and "37425192" in str(rows), str(rows)[:120])

print()
print("RESULT:", "ALL PASS" if not FAILS
      else "%d FAILURES: %s" % (len(FAILS), FAILS))
sys.exit(1 if FAILS else 0)
