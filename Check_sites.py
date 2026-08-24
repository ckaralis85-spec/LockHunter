"""Weekly liveness check for Lock Hunter's marketplace adapters.

WHY THIS EXISTS
---------------
Lock Hunter searches ~50 marketplaces. Each one has a small parser that pulls
listings out of that site's HTML. When a site redesigns, its parser quietly
starts returning nothing — and a search that finds nothing looks exactly like a
site that simply had no stock. There is no error, no warning, and the app's own
test suite cannot tell the difference: it has three saved marketplace pages to
test 86 pieces of parsing code against, and its baseline comparison pins "this
parser returns nothing" as correct if it has always returned nothing.

So this asks each site one real question and reports what came back.

WHAT IT MEASURES
----------------
Not "did it find your lock" — that depends on stock. It measures whether the
PARSER still understands the page, using the app's own per-probe statistics:

    http    the status code the site returned
    parsed  how many listing rows the parser pulled off the page   <-- the signal
    matched how many survived the lock-name filter (stock-dependent, ignored)

A page that returns HTTP 200, is a normal size, and yields 0 parsed rows is a
parser that has stopped working. That is the thing this finds.

HOW IT BEHAVES
--------------
One request per site, strictly sequential, with a pause between sites. It is
deliberately slower than it needs to be: it exists to be run weekly against
other people's servers, so it behaves like a person, not a crawler. The whole
run is about 50 requests — fewer than a single lock search makes.

Nothing is written to your database and nothing is read from your collection.
The report contains no paths, tokens, profile ids or personal data, so it is
safe to paste anywhere.

Run:  CHECK-SITES.bat        (or:  python check_sites.py)
"""
import datetime
import io
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PAUSE_SECONDS = 2.0          # between sites; be a guest, not a crawler
REPORT_NAME = "site_check_report.txt"

BLOCKED_CODES = (401, 403, 407, 429, 451, 503, 509)


def _fail(msg, detail=""):
    print("\n" + msg)
    if detail:
        print(detail)
    print("\nNothing was checked.")
    raise SystemExit(2)


try:
    from lockhunter.marketplaces import probes as P
    from lockhunter.version import VERSION
except Exception as ex:                                  # pragma: no cover
    _fail("Could not load Lock Hunter from this folder.\n"
          "Put check_sites.py and CHECK-SITES.bat NEXT TO lock_hunter.py,\n"
          "in the folder that also contains the 'lockhunter' folder.",
          "(%s: %s)" % (type(ex).__name__, ex))


# The word to search each site for.
#
# NOT a brand name: "no Abloys in Japan today" is stock, not breakage, and this
# tool exists to tell those apart. A generic padlock word in the site's own
# language always has listings on a general marketplace, so 0 parsed rows
# points at the parser.
#
# The app's own _NATIVE_LOCK_WORD is deliberately ASCII-folded ("las", not
# "lås") because it matches folded text. Searching "las" on a Swedish site
# returns junk, so queries need the real word - hence this table.
QUERY_BY_SITE = {
    # Nordics / Baltics
    "tradera": u"h\u00e4ngl\u00e5s", "blocket": u"h\u00e4ngl\u00e5s",
    "dba": u"h\u00e6ngel\u00e5s", "finn": u"hengel\u00e5s",
    "tori": u"riippulukko", "huuto": u"riippulukko",
    "osta": u"tabalukk", "skelbiu": u"spyna",
    "sscom": u"piekaram\u0101 atsl\u0113ga",
    # German-speaking
    "kleinanzeigen": u"vorh\u00e4ngeschloss", "willhaben": u"vorh\u00e4ngeschloss",
    "ricardo": u"vorh\u00e4ngeschloss", "bland": u"vorh\u00e4ngeschloss",
    # Low Countries / France / Italy / Iberia
    "marktplaats": u"hangslot", "2dehands": u"hangslot",
    "leboncoin": u"cadenas", "subito": u"lucchetto",
    "milanuncios": u"candado", "wallapop": u"candado",
    "mercadolibre": u"candado",
    # Central / Eastern Europe
    "allegro": u"k\u0142\u00f3dka", "olx": u"k\u0142\u00f3dka",
    "jofogas": u"lakat", "njuskalo": u"loko", "kupujem": u"katanac",
    "bazos_cz": u"visac\u00ed z\u00e1mek", "bazos_sk": u"visiaci z\u00e1mok",
    "avito": u"\u043d\u0430\u0432\u0435\u0441\u043d\u043e\u0439 \u0437\u0430\u043c\u043e\u043a",
    "kufar": u"\u043d\u0430\u0432\u0435\u0441\u043d\u043e\u0439 \u0437\u0430\u043c\u043e\u043a",
    # Asia / Middle East
    "yahoo_jp": u"\u5357\u4eac\u9320", "mercari_jp": u"\u5357\u4eac\u9320",
    "buyee": u"\u5357\u4eac\u9320", "taobao": u"\u6302\u9501",
    "sahibinden": u"asma kilit",
    "yad2": u"\u05de\u05e0\u05e2\u05d5\u05dc",
}


def native_query(adapter_key):
    """The search term for one site. Falls back to English, which is fine for
    the English-language marketplaces and for the ones that carry both."""
    return QUERY_BY_SITE.get(str(adapter_key).lower(), u"padlock")


def adapters():
    out = []
    for name in sorted(dir(P)):
        if name.startswith("search_") and name.endswith("_direct"):
            fn = getattr(P, name, None)
            if callable(fn):
                out.append((name[len("search_"):-len("_direct")], fn))
    return out


def transport_note():
    try:
        import curl_cffi                                  # noqa: F401
        return "curl_cffi present (real Chrome TLS) — matches the app"
    except Exception:
        return ("curl_cffi NOT installed — plain-requests TLS. More sites will "
                "say BLOCKED here than in the app.")


def probe_one(site_key, fn):
    """Run one adapter and read the app's own probe statistics for it."""
    query = native_query(site_key)
    try:
        P._probe_stats_reset()
    except Exception:
        pass
    t0 = time.time()
    err = ""
    try:
        fn(query, lambda _m: None)
    except Exception as ex:
        err = "%s: %s" % (type(ex).__name__, str(ex)[:60])
    secs = time.time() - t0

    stats, site_name = {}, site_key
    try:
        snap = dict(P._PROBE_STATS)
        if snap:
            site_name, stats = sorted(snap.items())[0]
    except Exception:
        pass

    http = stats.get("http")
    parsed = int(stats.get("parsed") or 0)
    matched = int(stats.get("matched") or 0)
    err = err or str(stats.get("error") or "")

    if err:
        verdict = "ERROR"
    elif http in BLOCKED_CODES:
        verdict = "BLOCKED"
    elif not http:
        verdict = "NO RESPONSE"
    elif http != 200:
        verdict = "HTTP %s" % http
    elif parsed > 0:
        verdict = "OK"
    else:
        verdict = "NO ROWS"
    return {"site": site_name, "query": query, "http": http, "parsed": parsed,
            "matched": matched, "verdict": verdict, "error": err[:70],
            "secs": secs}


def main():
    only = ""
    for a in sys.argv[1:]:
        if a.startswith("--only="):
            only = a.split("=", 1)[1].strip().lower()

    items = [(k, f) for k, f in adapters() if not only or only in k.lower()]
    if not items:
        _fail("No adapters matched --only=%s" % only)

    lines = []

    def say(s=""):
        # The report file is UTF-8, but a Windows console is usually cp1252 and
        # printing a Japanese or Cyrillic query there raises UnicodeEncodeError
        # - which would abort the run two sites in. Degrade the SCREEN copy
        # only; the file keeps the real characters.
        try:
            print(s)
        except Exception:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            print(s.encode(enc, "replace").decode(enc, "replace"))
        lines.append(s)

    say("Lock Hunter site check - v%s" % VERSION)
    say("run: %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    say("transport: %s" % transport_note())
    say("%d site(s), one request each, %.0fs apart" % (len(items), PAUSE_SECONDS))
    say("")
    say("%-18s %-12s %6s %7s %8s  %s"
        % ("SITE", "QUERY", "HTTP", "PARSED", "TIME", "VERDICT"))
    say("-" * 74)

    results = []
    for i, (key, fn) in enumerate(items):
        try:
            r = probe_one(key, fn)
        except Exception:
            r = {"site": key, "query": "?", "http": None, "parsed": 0,
                 "matched": 0, "verdict": "CRASHED", "secs": 0.0,
                 "error": traceback.format_exc(limit=1).strip()[:70]}
        results.append(r)
        say("%-18s %-12s %6s %7d %7.1fs  %s%s"
            % (r["site"][:18], r["query"][:12],
               r["http"] if r["http"] is not None else "-",
               r["parsed"], r["secs"], r["verdict"],
               ("  " + r["error"]) if r["error"] else ""))
        sys.stdout.flush()
        if i + 1 < len(items):
            time.sleep(PAUSE_SECONDS)

    def of(v):
        return [r for r in results if r["verdict"] == v]

    say("")
    say("-" * 74)
    say("SUMMARY  %d site(s) checked" % len(results))
    say("  OK (parser works)        : %d" % len(of("OK")))
    say("  NO ROWS (parser suspect) : %d" % len(of("NO ROWS")))
    say("  BLOCKED (bot wall)       : %d" % len(of("BLOCKED")))
    say("  NO RESPONSE / ERROR      : %d"
        % (len(of("NO RESPONSE")) + len(of("ERROR")) + len(of("CRASHED"))))
    other = [r for r in results if r["verdict"].startswith("HTTP ")]
    if other:
        say("  other HTTP status        : %d" % len(other))

    suspect = of("NO ROWS")
    if suspect:
        say("")
        say("NEEDS A LOOK - answered normally but the parser read nothing:")
        for r in suspect:
            say("  %-18s HTTP %s, query %r" % (r["site"], r["http"], r["query"]))
        say("")
        say("These are the ones worth investigating. BLOCKED is a bot wall,")
        say("not a bug - the app handles those. NO ROWS on an HTTP 200 means")
        say("the site answered and the parser did not understand the page.")

    out_path = os.path.join(HERE, REPORT_NAME)
    try:
        with io.open(out_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        say("")
        say("Report written to %s" % REPORT_NAME)
    except Exception as ex:
        say("")
        say("Could not write the report file (%s) - copy the text above." % ex)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())