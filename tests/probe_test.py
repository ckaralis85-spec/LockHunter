"""End-to-end test of the 4 new marketplace probes with a MOCKED network:
each search_*_direct runs URL-build -> fetch(mock) -> parse -> token-filter ->
shape. Also runs the real run_extra_marketplace_probes sweep and asserts the 4
new sites appear in the merged output and that a non-matching title is filtered."""
import sys, os
import _bootstrap                      # noqa: F401  (sets sys.path)
import lock_hunter as lh

FAILS = []
def chk(name, cond, detail=""):
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  {detail}" if not cond else ""))
    if not cond:
        FAILS.append(name)

# Canned HTML per site domain — each carries ONE anchor whose title token-matches
# "Abus Diskus" and whose href matches that site's parser regex.
def html_for(url):
    if "allegro.pl" in url:
        return '<a href="/oferta/klodka-abus-diskus-12345678">Abus Diskus 20/70 padlock</a>'
    if "mercadolibre.com.mx" in url:
        return '<a href="https://articulo.mercadolibre.com.mx/MLM-1234567-candado">Candado Abus Diskus 20/70</a>'
    if "vinted.com" in url:
        return '<a href="/items/987654-abus-diskus">Abus Diskus 20/70 padlock</a>'
    if "trademe.co.nz" in url:
        return '<a href="/a/marketplace/security/listing/445566">Abus Diskus 20/70 lock NZ</a>'
    return ""   # every other site returns nothing

def fake_scrape_get(url, status_cb=lambda s: None, label="", headers=None,
                    timeout=None, attempts=2):
    return (200, html_for(url))

lh._scrape_get = fake_scrape_get   # monkeypatch the shared scraping transport

LOCK = "Abus Diskus 20/70"
probes = [
    ("Allegro (PL)", lh.search_allegro_direct, "allegro.pl/oferta"),
    ("Mercado Libre (MX)", lh.search_mercadolibre_direct, "articulo.mercadolibre.com.mx"),
    ("Vinted", lh.search_vinted_direct, "vinted.com/items"),
    ("Trade Me (NZ)", lh.search_trademe_direct, "trademe.co.nz/a/marketplace"),
]

print("=== individual probes: full parse->shape path ===")
for label, fn, url_frag in probes:
    res = fn(LOCK, lambda s: None)
    ok = (isinstance(res, list) and len(res) == 1
          and res[0].get("site") == label
          and url_frag in res[0].get("url", "")
          and "Abus" in res[0].get("title", "")
          and res[0].get("preverified") is True)
    chk(f"{label} returns 1 shaped listing (site/url/title/preverified)", ok,
        f"got {res}")

print("=== token filter rejects a non-matching title ===")
def html_junk(url):
    if "allegro.pl" in url:
        return '<a href="/oferta/random-item-99999999">Completely unrelated widget</a>'
    return ""
lh._scrape_get = lambda url, status_cb=lambda s: None, label="", headers=None, \
    timeout=None, attempts=2: (200, html_junk(url))
res = lh.search_allegro_direct(LOCK, lambda s: None)
chk("non-matching title filtered out (empty)", res == [], f"got {res}")

print("=== real sweep includes the 4 new sites, degrades others to [] ===")
lh._scrape_get = fake_scrape_get
out = lh.run_extra_marketplace_probes(LOCK, lambda s: None, origin="Germany")
found_sites = {d.get("site") for d in out}
for label, _fn, _u in probes:
    chk(f"sweep output contains {label}", label in found_sites)
chk("sweep returned only matching sites (no crashes, others empty)",
    len(out) >= 4 and all("Abus" in d.get("title", "") for d in out),
    f"sites={sorted(found_sites)}")

print()
print("RESULT:", "ALL PASS" if not FAILS else f"{len(FAILS)} FAILURES: {FAILS}")
sys.exit(1 if FAILS else 0)
