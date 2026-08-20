"""Differential probe: call every pure function in the moved text/pricing
layers with a fixed corpus, in whichever tree this runs in.

A move that silently changed behaviour shows up as a line that differs
between the two trees. Anything that touches the network, the disk or the
database is excluded — those are covered by ab_probe and by the estate.
"""
import sys, inspect, importlib, re
sys.argv = ["lock_hunter.py"]
import _bootstrap, _paths                      # noqa: F401
import lock_hunter as lh

CORPUS = [
    "", "Abloy PL 350", "abloy pl 350", "ABUS 83/45", "Sémag Ø", "Замок врезной",
    "南京錠 中古", "Erich Segal: Love Story", "Segal lås antik mässing",
    "Mul-T-Lock C10", "S&G 8077", "Dekaba Guard", "Zieher 5", "hänglås",
    "US $40.00", "1.234,56", "249 kr", "12 000 Ft", "€ 10,50", "no price",
    "https://www.ebay.com/itm/123456789012?_trkparms=x&hash=y",
    "https://www.ebay.co.uk/itm/foo/123456789012",
    "https://www.tradera.com/item/12345/abc",
    '<a href="/itm/123456789012">Abloy PL 350</a><span class="s-item__price">US $40.00</span>',
    '<script type="application/ld+json">{"@type":"Product","name":"X","url":"/p/1",'
    '"offers":{"price":"12.50","priceCurrency":"EUR"}}</script>',
    "key blank uncut", "lock body only parts", "padlock with 2 keys",
    "United States", "GB", "us", None, 0, 1, 3, 50, 500, True,
]

# The exact set of functions, pinned, so the SAME calls run in the
# pre-refactor tree (where the package does not exist) as in this one.
PINNED = ['_alias_variants', '_attr_val', '_belt_bar_color', '_belt_rank',
 '_belt_swatch_color', '_broaden_lock_name', '_canon_aliases', '_canon_listing_url',
 '_canonical_belt', '_clean_img_url', '_compact_spelling', '_default_location',
 '_disp_belt', '_display_location', '_enrich_prices_from_html', '_first_image_url',
 '_fold', '_glossed_title', '_has_lock_context', '_is_key_blank', '_is_parts_only',
 '_jsonld_products', '_lock_id_from_page', '_lock_tokens', '_median', '_mp_price_scan',
 '_norm_posted_at', '_norm_sizes', '_offer_price', '_origin_for_lock', '_parse_price',
 '_pkey', '_plain_finditer', '_rarity_stars', '_sanitize_title', '_script_json_blobs',
 '_search_has_lock_word', '_search_terms', '_seam_bounded', '_seam_bounded_spans',
 '_seam_finditer', '_seam_pattern', '_site_currency', '_split_catalog_names',
 '_strip_css_junk', '_title_words', '_token_occurs', '_unescape_entities',
 '_version_tuple', '_wrong_product_category']

CALLED, SKIPPED = [], []
WANT = [n for n in PINNED if hasattr(lh, n)]
assert len(WANT) == len(PINNED), sorted(set(PINNED) - set(WANT))
out = []
for n in WANT:
    f = getattr(lh, n)
    try:
        sig = inspect.signature(f)
        req = sum(1 for p in sig.parameters.values()
                  if p.default is inspect.Parameter.empty
                  and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD))
    except (TypeError, ValueError):
        SKIPPED.append((n, "no signature"))
        continue
    if req > 2:
        SKIPPED.append((n, "%d required positionals" % req))
        continue
    CALLED.append(n)
    for a in CORPUS:
        args = (a,) if req <= 1 else (a, a)
        try:
            v = f(*args)
            # generators repr as an address; materialise them so the two
            # trees are comparable
            if hasattr(v, "__next__"):
                v = list(v)
            # a set's ITERATION ORDER varies between processes (hash
            # randomisation); its membership is what the code means
            if isinstance(v, (set, frozenset)):
                v = sorted(v, key=repr)
            r = re.sub(r" at 0x[0-9a-f]+", "", repr(v))
        except Exception as e:
            r = "%s" % type(e).__name__
        out.append("%-26s %-46r -> %s" % (n, a, r[:160]))
# `assert len(WANT) == len(PINNED)` only checked the names EXIST. One of them
# (_token_occurs, four required positionals) was silently dropped by the filter
# below and never called once, while the header claimed 50. Say what actually
# ran, so the probe cannot quietly shrink.
print("functions pinned: %d" % len(PINNED))
print("functions called: %d" % len(CALLED))
if SKIPPED:
    print("functions SKIPPED (pinned but never called): %d" % len(SKIPPED))
    for _n, _why in sorted(SKIPPED):
        print("   - %s: %s" % (_n, _why))
print("\n".join(out))
