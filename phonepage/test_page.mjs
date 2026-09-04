// Node parity harness: runs the page's LOGIC script against fixtures the
// real lock_hunter.py generated from the LIVE dataset. Every check compares
// JS output to desktop-Python output — no reimplementation drift allowed.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync("index.html", "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
if (scripts.length !== 2) throw new Error("expected exactly 2 inline scripts, got " + scripts.length);

let pass = 0, fail = 0;
const chk = (name, ok, detail) => {
  if (ok) { pass++; }
  else { fail++; console.log("FAIL:", name, detail === undefined ? "" : detail); }
};

// --- both scripts must at least COMPILE (UI script won't run without DOM)
for (const [i, src] of scripts.entries()) {
  try { new vm.Script(src, {filename: "script"+i}); chk("script "+i+" compiles", true); }
  catch (ex) { chk("script "+i+" compiles", false, ex.message); }
}

// --- run LOGIC script
const ctx = vm.createContext({ console, fetch: undefined, globalThis: undefined });
ctx.globalThis = ctx;
new vm.Script(scripts[0]).runInContext(ctx);
const LHC = ctx.LHC;
chk("LHC exported", !!LHC);

const fix = JSON.parse(readFileSync("expected.json", "utf8"));
const catalogRaw = JSON.parse(readFileSync("catalog_live.json", "utf8"));
const statsRaw = JSON.parse(readFileSync("stats_live.json", "utf8"));

// --- 1. mapCatalog parity: every field of every row
const rows = LHC.mapCatalog(catalogRaw, statsRaw);
chk("mapCatalog row count == python", rows.length === fix.rows.length,
    rows.length + " vs " + fix.rows.length);
let diffs = 0, firstDiff = null;
for (let i = 0; i < Math.min(rows.length, fix.rows.length); i++) {
  const a = rows[i], b = fix.rows[i];
  for (const k of ["id","name","belt","beltFull","page","img"]) {
    const av = a[k] === undefined ? null : a[k];
    const bv = b[k] === undefined ? null : b[k];
    if (av !== bv) { diffs++; if (!firstDiff) firstDiff = [i,k,av,bv]; }
  }
  const ac = a.count === null ? null : a.count;
  const bc = (b.count === null || b.count === undefined) ? null : b.count;
  if (ac !== bc) { diffs++; if (!firstDiff) firstDiff = [i,"count",ac,bc]; }
}
chk("mapCatalog full-field parity (943 rows × 7 fields)", diffs === 0,
    diffs + " diffs; first=" + JSON.stringify(firstDiff));

// --- 2. rarity bands parity 0..60 + None
for (const [n, stars] of Object.entries(fix.rarity))
  if (LHC.rarityStars(Number(n)) !== stars) chk("rarity("+n+")", false, LHC.rarityStars(Number(n))+" vs "+stars);
chk("rarity bands 0..60 parity", true);
chk("rarity(null) == python None", LHC.rarityStars(null) === fix.rarity_none);

// --- 3. canonicalBelt parity
for (const [raw, want] of Object.entries(fix.canon))
  chk("canonicalBelt("+JSON.stringify(raw)+")", LHC.canonicalBelt(raw) === want,
      LHC.canonicalBelt(raw) + " vs " + want);

// --- 4. lpuSlug parity on every real first-component + specials
{
  let bad = 0, first = null;
  for (const [p, want] of Object.entries(fix.slug))
    if (LHC.lpuSlug(p) !== want) { bad++; if (!first) first = [p, LHC.lpuSlug(p), want]; }
  chk("lpuSlug parity (" + Object.keys(fix.slug).length + " names)", bad === 0,
      bad + " diffs; first=" + JSON.stringify(first));
}

// --- 5. splitCatalogNames vs python on all 943 real names
{
  let bad = 0; const badNames = [];
  for (const [name, want] of Object.entries(fix.split)) {
    const got = LHC.splitCatalogNames(name);
    if (JSON.stringify(got) !== JSON.stringify(want)) { bad++; if (badNames.length < 5) badNames.push({name, got, want}); }
  }
  chk("splitCatalogNames parity on all real names", bad === 0,
      bad + " diffs " + JSON.stringify(badNames, null, 1).slice(0, 600));
}

// --- 6. bazaar entry key parity
for (const {e, k} of fix.entrykeys)
  chk("bzEntryKey " + JSON.stringify(e).slice(0,50), LHC.bzEntryKey(e) === k,
      LHC.bzEntryKey(e) + " vs " + k);

// --- 7. extractUid parity
for (const [u, want] of Object.entries(fix.uid))
  chk("extractUid " + u.slice(-25), (LHC.extractUid(u) ?? null) === (want ?? null),
      LHC.extractUid(u) + " vs " + want);

// --- 8. (v1.8.1) the Firestore document decoders and direct-database helpers are GONE
{
  for (const fn of ["fsValue", "decodeFields", "profileFromFields", "anonSignIn", "fsGetCollectionDoc", "fsBatchGet", "parseLeaderboard", "rankLeaders", "isNoDisplayName"])
    chk("removed from LHC: " + fn, typeof LHC[fn] === "undefined");
  chk("removed from LHC: FB (Firebase web config)", typeof LHC.FB === "undefined");
  chk("removed from LHC.URLS: leaderboard feed", typeof LHC.URLS.leaderboard === "undefined");
}

// --- 9. collectListings across the three feed shapes
{
  const flat = [{name:"a"},{name:"b"}];
  chk("collectListings flat list", LHC.collectListings(flat).length === 2);
  chk("collectListings {listings}", LHC.collectListings({sellerProfiles:{}, listings: flat}).length === 2);
  chk("collectListings nested validListings",
      LHC.collectListings({x:[{validListings:[{name:"c"}]},{validListings:[{name:"d"}]}]}).length === 2);
}

// --- 10. (v1.8.1) leaderboard handling removed with the Owners view — see section 8

// --- 11. matcher sanity on realistic bazaar rows
{
  const catalog = LHC.mapCatalog(catalogRaw, statsRaw);
  const abloy = catalog.find(l => l.name === "Abloy Protec2");
  chk("fixture lock exists (Abloy Protec2)", !!abloy);
  const rows = [
    {name:"seller1", make:"Abloy", model:"Protec2", belt:"Black", price:"€100", listingType:"Lock"},
    {name:"seller2", make:"Abloy", model:"Protec2", belt:"", price:"€90", listingType:"Lock"},   // no belt → still match
    {name:"seller3", make:"Abloy", model:"Protec2", belt:"Blue", price:"€90", listingType:"Lock"}, // wrong belt → reject
    {name:"seller4", make:"", model:"", lpubeltsName: abloy ? abloy.name : "", price:"€1", listingType:"Lock"}, // exact lpubeltsName
    {name:"seller5", make:"Gift", model:"Certificate", listingType:"Gift Certificate"},          // non-lock → skipped
  ];
  const m = LHC.matchBazaar(rows, catalog);
  const got = abloy ? (m.byLock.get(abloy.id) || []) : [];
  chk("matchBazaar matches make/model + belt", got.includes(0));
  chk("matchBazaar matches when row belt empty", got.includes(1));
  chk("matchBazaar rejects wrong belt", !got.includes(2));
  chk("matchBazaar exact lpubeltsName", got.includes(3));
  chk("matchBazaar skips non-lock listingType", ![...m.rowLock.keys()].includes(4));
}

// --- 11b. specificity regression: "Abloy Protec2" row must label as
// Protec2 (not the shorter "Abloy Protec"), while byLock lists it under
// BOTH (desktop per-lock semantics)
{
  const catalog = LHC.mapCatalog(catalogRaw, statsRaw);
  const protec  = catalog.find(l => l.name === "Abloy Protec");
  const protec2 = catalog.find(l => l.name === "Abloy Protec2");
  if (protec && protec2) {
    const rows = [{name:"s", make:"Abloy", model:"Protec2", belt:"", price:"€1", listingType:"Lock"}];
    const m = LHC.matchBazaar(rows, catalog);
    chk("protec2 row labeled as Protec2", m.rowLock.get(0) === protec2,
        m.rowLock.get(0) && m.rowLock.get(0).name);
    chk("protec2 row listed under Protec2", (m.byLock.get(protec2.id)||[]).includes(0));
    chk("protec2 row also under Protec (desktop per-lock semantics)",
        (m.byLock.get(protec.id)||[]).includes(0));
  } else chk("protec fixtures exist", false, "catalog names changed?");
}

// --- 11c. END-TO-END with the REAL live-feed row shape (captured from
// data.lpulocks.com via WebFetch earlier this session) — multi-name
// catalog entry match + share-url passthrough
{
  const realRow = {"rowNum":1,"name":"fabianoh130","sellerId":"3iOqRv3v8jNhpvvfV9OMTj5joP12",
    "raflSeller":true,"shipsTo":["Africa","Asia","Australia & Oceania","Europe","North America","South America"],
    "country":"Netherlands (Kingdom of the)","make":"ASSA","model":"Twin 2","belt":"Black",
    "mechanism":"Pin-tumbler, Sidebar","format":"Euro","condition":"","keys":"1","available":"1",
    "price":"€  25.00","photo":"https://fabianoh130.nl/?product=assa-twin-2","notes":"",
    "url":"https://share.lpubelts.com/?id=3f73d2ce&name=ASSA_Twin_Maximum_Twin_Pro_Twin_v10_Twin_2_Twin_Global",
    "samelineIndex":"4","listingType":"Lock","packageContents":""};
  const feed = {sellerProfiles:{}, sellerIdMap:{}, listings:[realRow]};
  const listings = LHC.collectListings(feed);
  chk("e2e collect from real feed shape", listings.length === 1);
  const catalog = LHC.mapCatalog(catalogRaw, statsRaw);
  const m = LHC.matchBazaar(listings, catalog);
  const lock = m.rowLock.get(0);
  chk("e2e real row matched to a lock", !!lock, "no match");
  chk("e2e matched the 3f73d2ce multi-name entry", lock && lock.id === "3f73d2ce",
      lock && (lock.id + " " + lock.name));
  chk("e2e bazaarLockUrl uses ?search=<lockId>",
      LHC.bazaarLockUrl(lock) === "https://lpulocks.com/#/lockbazaar?search=" + lock.id
        + "&name=" + lock.name.replace(/[\s/]/g,"_").replace(/\W/g,""));
  chk("e2e snapshot key uses share url", LHC.bzEntryKey(realRow) === "u:" + realRow.url);
}

// --- 12. bazaarLockUrl — mirrors belt explorer's OpenLinkToLockbazaarButton (?search=<lockId>)
{
  const u = LHC.bazaarLockUrl({id:"533c7408", name:"EVVA Dual"});
  chk("bazaarLockUrl uses ?search=<lockId> (NOT inert ?id=)",
      u === "https://lpulocks.com/#/lockbazaar?search=533c7408&name=EVVA_Dual", u);
  chk("bazaarLockUrl carries no inert id= or seller param",
      !/[?&]id=/.test(u) && !/seller/i.test(u), u);
  const u2 = LHC.bazaarLockUrl({id:"abc123", name:"ASSA 700 / Ruko 700"});
  chk("bazaarLockUrl multi-name lock still id-based ?search=",
      u2 === "https://lpulocks.com/#/lockbazaar?search=abc123&name=ASSA_700___Ruko_700", u2);
  chk("bazaarLockUrl no lock → bazaar root", LHC.bazaarLockUrl(null) === "https://lpulocks.com/#/lockbazaar");
  chk("bazaarLockUrl lock without id → bazaar root", LHC.bazaarLockUrl({name:"x"}) === "https://lpulocks.com/#/lockbazaar");
}

// --- 12b. bazaarRowUrl — per-LISTING link keyed on the ROW's own lock id.
// The bug: FIVE catalog entries begin "ASSA 500". Four of them — e84582aa,
// 0b82681f, b89d9e11, ef221c67 — are all named "ASSA 500 / Ruko 500" and differ
// only by `version`; the fifth, d9e3829f, is "ASSA 500 / ASSA Flexcore/Flexcore
// Plus". matchBazaar keys on NAME TOKENS ("assa", "500"), so every ASSA 500
// listing was attached to all five, and the row link used the entry being
// VIEWED. Tapping a listing under b89d9e11 opened ?search=b89d9e11 — an entry
// that appears nowhere in the live feed — and the bazaar answered "No matching
// listings were found". The row's own share url names the entry the seller
// actually picked.
{
  const realRow = {url: "https://share.lpubelts.com/?id=d9e3829f&name=ASSA_500_Flexcore_Flexcore_Plus",
                   make: "ASSA", model: "500 Flexcore"};
  const viewed = {id: "b89d9e11", name: "ASSA 500 / Ruko 500"};   // live catalog name
  chk("bzRowLockId reads the id out of the row's share url",
      LHC.bzRowLockId(realRow) === "d9e3829f", LHC.bzRowLockId(realRow));
  chk("bazaarRowUrl links the listing's OWN lock, not the twin being viewed",
      LHC.bazaarRowUrl(realRow, viewed) ===
        "https://lpulocks.com/#/lockbazaar?search=d9e3829f&name=ASSA_500_Flexcore_Flexcore_Plus",
      LHC.bazaarRowUrl(realRow, viewed));
  chk("...and it is NOT the old wrong-twin link",
      !LHC.bazaarRowUrl(realRow, viewed).includes("b89d9e11"));
  const green = {url: "https://share.lpubelts.com/?id=0b82681f&name=ASSA_500___Ruko_500"};
  chk("a second twin's row links to that twin",
      LHC.bazaarRowUrl(green, viewed) ===
        "https://lpulocks.com/#/lockbazaar?search=0b82681f&name=ASSA_500___Ruko_500",
      LHC.bazaarRowUrl(green, viewed));
  chk("bzRowLockId '' when the row has no url", LHC.bzRowLockId({}) === "");
  chk("no url → falls back to the matched lock's link",
      LHC.bazaarRowUrl({}, viewed) === LHC.bazaarLockUrl(viewed));
  chk("a non-share url with no id= also falls back",
      LHC.bazaarRowUrl({url:"https://example.com/x"}, viewed) === LHC.bazaarLockUrl(viewed));
  chk("no row and no lock → bazaar root",
      LHC.bazaarRowUrl(null, null) === "https://lpulocks.com/#/lockbazaar");
  // the sellerId is a long alphanum and must never be mistaken for a lock id
  chk("sellerId in the url is not read as the lock id",
      LHC.bzRowLockId({url:"https://share.lpubelts.com/?sellerId=8AglvJL9k7dN9uqevAV5JXYyzVQ2&id=d9e3829f"})
        === "d9e3829f");
}

// --- 13. foldLight basics (page-internal)
chk("foldLight accents", LHC.foldLight("Sémag KŁÓDKA nøkkel") === "semag klodka nokkel",
    LHC.foldLight("Sémag KŁÓDKA nøkkel"));
chk("tokensOf keeps model digits", JSON.stringify(LHC.tokensOf("Kaba 8")) === '["kaba","8"]',
    JSON.stringify(LHC.tokensOf("Kaba 8")));
chk("tokensOf drops lowercase singles", JSON.stringify(LHC.tokensOf("a padlock")) === '["padlock"]');
chk("matchTokens word-boundary short", LHC.matchTokens("kaba 8 cylinder", ["kaba","8"]) === true
    && LHC.matchTokens("kaba 1980 cylinder", ["kaba","8"]) === false);

// --- 13b. desktop-faithful matching port (verified byte-for-byte vs _lock_tokens/_match_tokens
//          over 836 real catalog names + 31,008 match cases; these lock in the key cases)
chk("fold keeps ASCII punctuation (unlike foldLight)", LHC.fold("S&G  Mul-T-Lock") === "s&g mul-t-lock",
    LHC.fold("S&G  Mul-T-Lock"));
chk("tokensOf canonicalizes brand alias", JSON.stringify(LHC.tokensOf("Mul-T-Lock C10")) === '["mtl","c10"]',
    JSON.stringify(LHC.tokensOf("Mul-T-Lock C10")));
chk("tokensOf glues sizes (83/45→8345)", JSON.stringify(LHC.tokensOf("ABUS 83/45")) === '["abus","8345"]',
    JSON.stringify(LHC.tokensOf("ABUS 83/45")));
chk("tokensOf S&G → sng", JSON.stringify(LHC.tokensOf("S&G 8077")) === '["sng","8077"]',
    JSON.stringify(LHC.tokensOf("S&G 8077")));
chk("matchTokens alias-tolerant", LHC.matchTokens("sargent & greenleaf 8077", LHC.tokensOf("S&G 8077")) === true);
chk("matchTokens size-tolerant", LHC.matchTokens("abus 83x45 padlock", LHC.tokensOf("ABUS 83/45")) === true);
chk("matchTokens part-number guard rejects FUG500010", LHC.matchTokens("FUG500010 land rover", ["fug"]) === false);
chk("matchTokens compact model MTL400 accepted", LHC.matchTokens("mtl400 padlock", ["mtl","400"]) === true);

console.log("\nRESULT:", pass, "passed,", fail, "failed");
process.exit(fail ? 1 : 0);
