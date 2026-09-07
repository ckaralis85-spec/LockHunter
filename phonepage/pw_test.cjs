// Full UI test: the real page in headless Chromium at iPhone size, with every
// network dependency mocked at the route layer (catalog+stats = the LIVE
// files; bazaar/leaderboard/Firestore = synthetic but shape-faithful).
const { chromium } = require("../tests/_playwright.cjs").need();
const fs = require("fs");
const path = require('path');
// Resolve everything from the repo, not from one machine. __dirname is
// tests/ (or phonepage/), so REPO is its parent either way.
const REPO = path.resolve(__dirname, '..');
const PAGE_SRC = path.join(REPO, 'phonepage', 'index.html');
const PAGE_SERVED = path.join(REPO, 'lockhunter_phone.html');


const CAT = fs.readFileSync("catalog_live.json", "utf8");
const STATS = fs.readFileSync("stats_live.json", "utf8");

const MY_UID = "TESTUID_ferf_0001";
const CMP_UID = "CMPUID_other_0002";
const TOP_UID = "TOPUID_coll_0003";
const ANON_UID = "ANONUID_coll_0004";

// real ids from the live catalog: 3f73d2ce = ASSA Twin multi-name entry
const OWN_IDS = ["3f73d2ce", "07034c0f"];
const WISH_IDS = ["533c7408"];               // EVVA Dual entry id (from session)
const fsDoc = (uid, own, wish, anon) => ({
  name: `projects/lpu-belt-explorer/databases/(default)/documents/lockcollections/${uid}`,
  fields: {
    own: {arrayValue: {values: own.map(s => ({stringValue: s}))}},
    wishlist: {arrayValue: {values: wish.map(s => ({stringValue: s}))}},
    ...(anon ? {privacyAnonymous: {booleanValue: true}} : {}),
  },
});
const BAZAAR = {sellerProfiles: {}, sellerIdMap: {}, listings: [
  {rowNum:1, name:"fabianoh130", sellerId:"x1", shipsTo:["Europe"], country:"Netherlands",
   make:"ASSA", model:"Twin 2", belt:"Black", condition:"", keys:"1", available:"1",
   price:"€  25.00", notes:"", url:"https://share.lpubelts.com/?id=3f73d2ce&name=ASSA_Twin",
   listingType:"Lock"},
  {rowNum:2, name:"decoder", sellerId:"x2", shipsTo:["Europe","North America"], country:"Germany",
   make:"EVVA", model:"Dual", belt:"Black", condition:"New", keys:"1", available:"2",
   price:"70,00 €", notes:"0 (zero) mastered elements", url:"", listingType:"Lock"},
  {rowNum:3, name:"giftguy", sellerId:"x3", make:"Gift", model:"Certificate",
   price:"€50", url:"", listingType:"Gift Certificate"},
]};
const LEADERS = [
  {id: TOP_UID, displayName: "TopCollector", own: 3},
  {id: ANON_UID, displayName: "ShyOne", own: 2, privacyAnonymous: true},
  {id: CMP_UID, displayName: "Sidepicks", own: 322, recordedLocks: 359},
  {id: "DUP_LOW", displayName: "Twins", recordedLocks: 5},
  {id: "DUP_HIGH", displayName: "Twins", recordedLocks: 40},
  {id: "NONAME1", displayName: "no display name", recordedLocks: 100},
];

(async () => {
  let pass = 0, fail = 0;
  const chk = (name, ok, detail) => {
    if (ok) { pass++; console.log("  [ok]", name); }
    else { fail++; console.log("  [FAIL]", name, detail ?? ""); }
  };
  const browser = await chromium.launch({executablePath: "/opt/pw-browsers/chromium_headless_shell-1194/chrome-linux/headless_shell"});
  const ctx = await browser.newContext({viewport: {width: 390, height: 844},
    userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"});
  const page = await ctx.newPage();
  const errors = [];
  const hits = [];                       // every URL the page ever requested
  page.on("request", r => hits.push(r.url()));
  page.on("pageerror", e => errors.push(String(e)));
  // The anon sign-in is intentionally mocked as 400 (ADMIN_ONLY_OPERATION), so the
  // browser logs "Failed to load resource: 400" — expected + handled. Real JS
  // exceptions still come through pageerror (unfiltered) above.
  page.on("console", m => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(m.text()); });

  await page.route("**/*", async route => {
    const url = route.request().url();
    const json = (obj, str) => route.fulfill({status: 200,
      contentType: "application/json",
      headers: {"access-control-allow-origin": "*"},
      body: str || JSON.stringify(obj)});
    if (url.startsWith("file://")) return route.continue();
    if (url.includes("/src/data/data.json")) return json(null, CAT);
    if (url.includes("collectionStatsById.json")) return json(null, STATS);
    if (url.includes("lockBazaarData.json")) return json(BAZAAR);
    if (url.includes("leaderboardData.json")) return json({data: LEADERS, metadata: {}});
    // Real LPU condition: anonymous sign-in is disabled → 400 ADMIN_ONLY_OPERATION.
    // Reads must still work with a null token (the resilience fix).
    if (url.includes("identitytoolkit")) return route.fulfill({status: 400,
      contentType: "application/json", headers: {"access-control-allow-origin": "*"},
      body: JSON.stringify({error: {code: 400, message: "ADMIN_ONLY_OPERATION"}})});
    if (url.includes("documents:batchGet"))
      return json([{found: fsDoc(TOP_UID, ["3f73d2ce", "533c7408", "07034c0f"], [])},
                   {found: fsDoc(ANON_UID, ["533c7408", "19573781"], [], true)}]);
    // v8.0.4b: LPU's new OPEN user API — the web copy reads YOUR collection AND
    // (now) the OTHER collector for Compare from here.
    if (url.includes("/services/api/v1/users/")) {
      const cuid = decodeURIComponent(url.split("/services/api/v1/users/")[1].split(/[?#]/)[0]);
      const COLL = ({
        [MY_UID]:  {own: OWN_IDS, wishlist: WISH_IDS},
        [CMP_UID]: {own: ["3f73d2ce", "533c7408"], wishlist: []},
        [TOP_UID]: {own: ["3f73d2ce", "533c7408", "07034c0f"], wishlist: []},
      })[cuid];
      if (!COLL) return route.fulfill({status: 404, headers: {"access-control-allow-origin": "*"}, body: '{"error":"not found"}'});
      return json({metadata: {source: "test"}, data: {userId: cuid, displayName: "T", collections: COLL}});
    }
    if (url.includes(`lockcollections/${MY_UID}`))
      return json(fsDoc(MY_UID, OWN_IDS, WISH_IDS));
    if (url.includes(`lockcollections/${CMP_UID}`))
      return json(fsDoc(CMP_UID, ["3f73d2ce", "533c7408"], []));
    if (url.includes(`lockcollections/${TOP_UID}`))
      return json(fsDoc(TOP_UID, ["3f73d2ce", "533c7408", "07034c0f"], []));
    if (/\.(jpe?g|png|gif|webp)(\?|$)/i.test(url) || url.includes("flickr") ||
        url.includes("images.lpubelts.com"))
      return route.fulfill({status: 200, contentType: "image/png",
        body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+P+/HgAFhAJ/wlseKgAAAABJRU5ErkJggg==", "base64")});
    console.log("  [blocked-by-mock]", url.slice(0, 110));
    return route.fulfill({status: 404, body: "blocked in test"});
  });

  await page.goto("file://" + PAGE_SRC);

  // --- onboarding + profile sync
  await page.waitForSelector("#onboard.open", {timeout: 5000});
  chk("onboarding shows on first run", true);
  // v8.0.4: the standalone web copy reads the collection straight from LPU's
  // new open API (cross-origin allowed now) — it asks for the link up front,
  // promises the direct load, and names only what still needs the PC.
  const obMsg = await page.textContent("#obMsg");
  chk("v8.0.4b: web-copy onboarding says only live search still needs the PC (Compare works here now)",
      /Live search still needs Lock Hunter on your PC/.test(obMsg) && !/Compare still need/.test(obMsg), obMsg);
  chk("v8.0.4: …and promises the direct load, no PC needed (CORS caveat gone)",
      /loads your collection straight from LPU, no PC needed/.test(obMsg), obMsg);
  chk("v1.8.4: the profile-link box and its button are offered on the web copy",
      (await page.$eval("#obGo", b => getComputedStyle(b).display)) !== "none"
      && (await page.$eval("#obUrl", b => getComputedStyle(b).display)) !== "none");
  chk("v1.8.4: the first-run card asks for the lpubelts profile link",
      /profile link/.test(await page.textContent("#onboard .card .muted")),
      (await page.textContent("#onboard .card .muted")).slice(0, 90));
  chk("v1.8.0 B6: pairing row is NOT offered on the web copy (nothing to pair with)",
      (await page.$eval("#obPairRow", b => getComputedStyle(b).display)) === "none");
  chk("v1.7.0: onboarding made NO database/auth request",
      !hits.some(u => /firestore\.googleapis|identitytoolkit/.test(u)), hits.filter(u=>/google/.test(u)).slice(0,3));
  await page.click("#obSkip");
  await page.waitForFunction(() => !document.getElementById("onboard").classList.contains("open"), null, {timeout: 5000});
  chk("onboarding closes on Skip", true);
  // seed the collection exactly as a LAN sync from the PC would have stored it,
  // then reload so the rest of the suite runs against a synced profile
  await page.evaluate(({own, wish, uid}) => {
    localStorage.setItem("lhc_own", JSON.stringify(own));
    localStorage.setItem("lhc_wish", JSON.stringify(wish));
    localStorage.setItem("lhc_profile", JSON.stringify({uid, url: "https://lpubelts.com/#/profile/" + uid,
      ts: Date.now(), ownN: own.length, wishN: wish.length}));
  }, {own: OWN_IDS, wish: WISH_IDS, uid: MY_UID});
  await page.reload();
  await page.waitForFunction(() => document.querySelectorAll("#lockList li").length > 100, null, {timeout: 10000});
  chk("seeded profile: no onboarding after reload", !(await page.evaluate(() => document.getElementById("onboard").classList.contains("open"))));

  // --- catalog loaded (the feed-status pills were removed per Ferf's request)
  await page.waitForFunction(() =>
    document.getElementById("hdrSub").textContent.includes("943"), null, {timeout: 10000});
  chk("feed-status pills removed", await page.$("#feedPills") === null);
  const hdr = await page.textContent("#hdrSub");
  chk("header shows 943 locks", hdr.includes("943"), hdr);
  const hv = (await page.textContent("#hdrVer")).trim();
  chk("version shown top-right in header", /^v\d+\.\d+\.\d+$/.test(hv), hv);

  // --- locks list renders + badges
  await page.waitForFunction(() =>
    document.querySelectorAll("#lockList li").length > 200, null, {timeout: 10000});
  const count = await page.textContent("#lockCount");
  chk("lock count line shows 943", count.includes("943"), count);
  await page.fill("#lockFind", "EVVA Dual");
  await page.waitForFunction(() =>
    document.querySelectorAll("#lockList li").length === 3, null, {timeout: 5000});
  chk("three EVVA Dual catalog twins all listed", true);
  const allRows = await page.innerHTML("#lockList");
  chk("wishlist twin carries WISH badge", allRows.includes("WISH"), allRows.slice(0,300));
  chk("black twins carry BAZAAR badge (matched feed row)", allRows.includes("BAZAAR"));
  chk("versions shown to tell twins apart", allRows.includes("0 (zero) mastered elements")
      && allRows.includes("&gt;4 mastered elements"), allRows.slice(0,300));

  // --- detail sheet: bazaar listing + working deep link + priority toggle
  await page.click("#lockList li:has(.b-wish)");
  await page.waitForSelector("#sheetWrap.open", {timeout: 4000});
  const sheet = await page.innerHTML("#sheetBody");
  chk("sheet shows the version line", sheet.includes("0 (zero) mastered elements"));
  chk("sheet shows the decoder listing", sheet.includes("decoder"));
  chk("sheet shows the price", sheet.includes("70,00"));
  chk("standalone Lock Bazaar button removed", !/>Lock Bazaar<\/button>/.test(sheet));
  chk("bazaar link opens the lock via ?search=<lockId> (works for multi-name entries), no seller param",
      /lockbazaar\?search=533c7408/.test(sheet) && !/[?&]seller(Id)?=/.test(sheet));
  chk("Mark-as-priority button removed from sheet", !/priorit/i.test(sheet));
  await page.click("#sheetBack", {position: {x: 8, y: 8}});

  // --- collection dashboard
  await page.click('nav button[data-v="collection"]');
  await page.waitForFunction(() =>
    document.querySelectorAll("#beltBars .beltrow").length === 10, null, {timeout: 5000});
  chk("ten belt bars render", true);
  const tiles = await page.textContent("#collTiles");
  chk("owned tile = 2", /2\s*Owned/i.test(tiles.replace(/\n/g," ")), tiles.slice(0,80));
  // tiles are clickable -> jump to Locks filtered
  chk("Owned + Wishlist tiles are tappable",
      (await page.$("#collTiles .tile[data-go='own']")) !== null && (await page.$("#collTiles .tile[data-go='wish']")) !== null);
  await page.click("#collTiles .tile[data-go='own']");
  await page.waitForFunction(() => document.getElementById("view-locks").classList.contains("active"), null, {timeout: 3000});
  chk("tapping Owned tile -> Locks filtered to 'I own'", (await page.$eval("#lockShow", s=>s.value)) === "own");
  await page.waitForFunction(() => document.querySelectorAll("#lockList li").length > 0, null, {timeout: 3000});
  const ownedRows = await page.$$eval("#lockList li", els => els.length);
  const ownedBadges = await page.$$eval("#lockList li .b-own", els => els.length);
  chk("Owned filter shows only owned locks", ownedRows > 0 && ownedRows === ownedBadges, `rows=${ownedRows} ownBadges=${ownedBadges}`);
  await page.click('nav button[data-v="collection"]');
  await page.click("#collTiles .tile[data-go='wish']");
  await page.waitForFunction(() => document.getElementById("view-locks").classList.contains("active"), null, {timeout: 3000});
  chk("tapping Wishlist tile -> Locks filtered to 'Wishlist'", (await page.$eval("#lockShow", s=>s.value)) === "wish");
  const rarest = await page.textContent("#rarestOwn");
  chk("rarest-own populated from profile", rarest.trim().length > 10);

  // --- compare (v8.0.4b: the web copy now runs Compare itself, reading the
  // other collector straight from LPU's open user API — no PC needed)
  await page.click('nav button[data-v="compare"]');
  chk("v8.0.4b: Compare button is ENABLED on the web copy", !(await page.$eval("#cmpBtn", b => b.disabled)));
  chk("v8.0.4b: the stale 'runs through your PC' note stays hidden",
      (await page.$eval("#cmpWebNote", n => getComputedStyle(n).display)) === "none");
  const hitsBefore = hits.length;
  await page.fill("#cmpUrl", `https://lpubelts.com/#/profile/${CMP_UID}`);
  await page.click("#cmpBtn");
  await page.waitForFunction(
    () => /Trade check|Compare failed|No overlap|Nothing new/.test(document.getElementById("cmpMsg").textContent || ""),
    null, {timeout: 8000});
  const cmpMsg = await page.textContent("#cmpMsg");
  chk("v8.0.4b: web-copy Compare succeeds and no longer says it needs the PC",
      /Trade check/.test(cmpMsg) && !/through Lock Hunter on your PC/.test(cmpMsg), cmpMsg);
  chk("v8.0.4b: web-copy Compare read the other collector from LPU's OPEN user API",
      hits.slice(hitsBefore).some(u => u.includes("/services/api/v1/users/" + CMP_UID)), hits.slice(hitsBefore).slice(0, 5));
  chk("v8.0.4b: Compare rendered the trade result", (await page.$eval("#cmpOut", o => o.textContent.trim().length)) > 0);
  chk("compare CSV button removed entirely", (await page.$("#cmpCsv")) === null);
  chk("v8.0.4b: Compare button re-enabled after the run", !(await page.$eval("#cmpBtn", b => b.disabled)));

  // --- v8.0.4d: Compare accepts a NAME (resolved via the leaderboard), not just a link
  const lbBefore = hits.length;
  const rz = await page.evaluate(async () => ({
    exact:  await resolveCollector("Sidepicks"),
    lower:  await resolveCollector("sidepicks"),
    dup:    await resolveCollector("Twins"),
    noname: await resolveCollector("no display name"),
    nope:   await resolveCollector("zzz-nobody"),
    link:   await resolveCollector("https://lpubelts.com/#/profile/CMPUID_other_0002"),
  }));
  chk("v8.0.4d: a name resolves to its uid, case-insensitively",
      rz.exact && rz.exact.uid === CMP_UID && rz.lower && rz.lower.uid === CMP_UID, JSON.stringify(rz.exact));
  chk("v8.0.4d: a shared name resolves to the highest-ranked collector, flagged ambiguous",
      rz.dup && rz.dup.uid === "DUP_HIGH" && rz.dup.ambiguous === true, JSON.stringify(rz.dup));
  chk("v8.0.4d: the 'no display name' placeholder is never a match", rz.noname === null);
  chk("v8.0.4d: an unknown name resolves to nothing", rz.nope === null);
  chk("v8.0.4d: a pasted link short-circuits to its uid (no name lookup)",
      rz.link && rz.link.uid === CMP_UID && rz.link.who === null, JSON.stringify(rz.link));
  chk("v8.0.4d: the resolver fetched the leaderboard feed",
      hits.slice(lbBefore).some(u => u.includes("leaderboardData.json")));
  // end-to-end: type a NAME and Compare runs
  const uBefore = hits.length;
  await page.fill("#cmpUrl", "sidepicks");
  await page.click("#cmpBtn");
  await page.waitForFunction(
    () => /Trade check|Compare failed|No overlap|Nothing new/.test(document.getElementById("cmpMsg").textContent || ""),
    null, {timeout: 8000});
  chk("v8.0.4d: typing a NAME runs Compare against the resolved uid",
      /Trade check/.test(await page.textContent("#cmpMsg")) &&
      hits.slice(uBefore).some(u => u.includes("/services/api/v1/users/" + CMP_UID)),
      await page.textContent("#cmpMsg"));
  await page.fill("#cmpUrl", "zzz-nobody");
  await page.click("#cmpBtn");
  await page.waitForFunction(
    () => /No collector named|Compare failed/.test(document.getElementById("cmpMsg").textContent || ""),
    null, {timeout: 8000});
  chk("v8.0.4d: an unknown name is reported clearly, not silently failed",
      /No collector named/.test(await page.textContent("#cmpMsg")));
  chk("v8.0.4d: thumbFallback is reachable from inline onerror (global, not trapped in the IIFE)",
      await page.evaluate(() => typeof window.thumbFallback === "function"));

  // --- owners tab retired (v1.7.0): no nav button, view unreachable, no reads
  chk("Owners nav tab removed", await page.$('nav button[data-v="owners"]') === null);
  chk("nav is Locks / Collection / Compare", (await page.$$eval("nav button", bs => bs.map(b => b.dataset.v).join(","))) === "locks,collection,compare");
  chk("nothing in the DOM targets the owners view", (await page.$('[data-v="owners"]')) === null);
  chk("v1.8.1: the Owners view is gone from the DOM (no #view-owners section, no owner buttons)",
      (await page.$("#view-owners")) === null && (await page.$("#ownSearch")) === null && (await page.$("#wishTop")) === null && (await page.$("#bzTop")) === null);
  // v1.8.1: the direct-database helpers no longer EXIST in the page (v1.7.0 only fused them)
  const helpers = await page.evaluate(() => ({
    anonSignIn: typeof LHC.anonSignIn, fsGetCollectionDoc: typeof LHC.fsGetCollectionDoc, fsBatchGet: typeof LHC.fsBatchGet,
    fsValue: typeof LHC.fsValue, decodeFields: typeof LHC.decodeFields, profileFromFields: typeof LHC.profileFromFields,
    parseLeaderboard: typeof LHC.parseLeaderboard, rankLeaders: typeof LHC.rankLeaders, FB: typeof LHC.FB,
    leaderboardUrl: typeof (LHC.URLS || {}).leaderboard,
    loadOwners: typeof window.loadOwners, ownersSearch: typeof window.ownersSearch, wishlistTopOwners: typeof window.wishlistTopOwners,
  }));
  chk("v1.8.1: no direct-database helper, Firebase config, leaderboard feed or Owners loader exists in the page",
      Object.values(helpers).every(v => v === "undefined"), helpers);
  const pageSrc = require("fs").readFileSync(PAGE_SRC, "utf8");
  chk("v8.0.4d: page source has no firestore / identitytoolkit / Firebase-key strings (the leaderboard feed IS used now, for name→uid Compare)",
      !/firestore\.googleapis|identitytoolkit|AIzaSy|lockcollections/i.test(pageSrc));

  // Compare row -> opens that lock's detail sheet (compare output seeded via the
  // in-page renderer, since the web copy can't run a live compare anymore)
  await page.evaluate(() => {
    const cmp = document.getElementById("cmpOut");
    cmp.innerHTML = '<div class="orow tap" data-lock="533c7408"><div class="grow">EVVA Dual</div></div>';
  });
  await page.click('nav button[data-v="compare"]');
  await page.click("#cmpOut .orow[data-lock]");
  await page.waitForSelector("#sheetWrap.open", {timeout: 3000});
  chk("clicking a Compare row opens the lock sheet", (await page.innerHTML("#sheetBody")).includes("EVVA Dual"));
  await page.click("#sheetBack", {position: {x: 8, y: 8}});

  // --- bazaar TAB removed (browse view gone; badges + detail-sheet listings stay)
  chk("Bazaar nav tab removed", await page.$('nav button[data-v="bazaar"]') === null);
  chk("no #view-bazaar section", await page.$("#view-bazaar") === null);

  // --- reload persistence: profile + priority survive; no onboarding
    // --- v1.8.0 C14: a pre-1.7.0 Owners dump (other collectors' owned ids from LPU's DB) is dropped at boot
  await page.evaluate(() => localStorage.setItem("lhc_owners", JSON.stringify({ts: Date.now(), byUid: {u1: ["a"]}})));
  await page.reload();
  await page.waitForFunction(() => document.querySelectorAll("#lockList li").length > 100, null, {timeout: 10000});
  chk("v1.8.0 C14: stale lhc_owners cache is deleted at boot", (await page.evaluate(() => localStorage.getItem("lhc_owners"))) === null);
  // --- v1.8.0 C16: 'open profile' link only for a real https link
  await page.click('nav button[data-v="collection"]');
  chk("C16: profile card shows 'open profile' for an https link",
      (await page.$$eval("#profileBody a", as => as.filter(a => /open profile/.test(a.textContent)).map(a => a.getAttribute("href")))).join() === "https://lpubelts.com/#/profile/" + MY_UID);
  await page.evaluate((uid) => localStorage.setItem("lhc_profile", JSON.stringify({uid, url: "", ts: Date.now(), ownN: 2, wishN: 1})), MY_UID);
  await page.reload();
  await page.waitForFunction(() => document.querySelectorAll("#lockList li").length > 100, null, {timeout: 10000});
  await page.click('nav button[data-v="collection"]');
  chk("C16: no 'open profile' link (no href=\"\") when the PC has no profile URL",
      (await page.$$eval("#profileBody a", as => as.filter(a => /open profile/.test(a.textContent)).length)) === 0
      && !(await page.innerHTML("#profileBody")).includes('href=""'));
  chk("C16/v1.8.4: the sync button is still there (now #profGo, one control for both states)",
      (await page.$("#profGo")) !== null
      && /Update profile/.test(await page.textContent("#profGo")));
  chk("v1.8.4: the profile-link box is present even AFTER a sync (Ferf: it used to vanish)",
      (await page.$("#profUrl")) !== null);
  // --- v1.8.0 C20: web-copy profile card with NO profile explains, no dead 'Sync from my PC' button
  await page.evaluate(() => { localStorage.removeItem("lhc_profile"); localStorage.setItem("lhc_obskip", "true"); });
  await page.reload();
  await page.waitForFunction(() => document.querySelectorAll("#lockList li").length > 100, null, {timeout: 10000});
  await page.click('nav button[data-v="collection"]');
  const pbody = await page.textContent("#profileBody");
  // v1.9.0 reworded this card. The BEHAVIOUR under test is unchanged: with no
  // PC there is nothing to fall back on, so the box and the button must both
  // be there, and the card must not pretend the hosted copy can sync alone.
  chk("v1.9.0: web-copy profile card (not synced) still offers the box and the button",
      (await page.$("#profGo")) !== null && (await page.$("#profUrl")) !== null, pbody.slice(0,120));
  chk("v1.9.0: …and says plainly that it needs the page the PC serves",
      !/works with your PC switched off/.test(pbody)
      && /can't read LPU by itself/.test(pbody)
      && /use the page your PC serves/.test(pbody), pbody.slice(0,200));
  // restore the seeded profile for the checks below
  await page.evaluate(({own, wish, uid}) => {
    localStorage.setItem("lhc_profile", JSON.stringify({uid, url: "https://lpubelts.com/#/profile/" + uid, ts: Date.now(), ownN: own.length, wishN: wish.length}));
  }, {own: OWN_IDS, wish: WISH_IDS, uid: MY_UID});
  await page.reload();
  await page.waitForFunction(() =>
    document.querySelectorAll("#lockList li").length > 100, null, {timeout: 10000});
  chk("no onboarding on second run",
      !(await page.evaluate(() => document.getElementById("onboard").classList.contains("open"))));
  await page.click('nav button[data-v="collection"]');
  const tiles2 = await page.textContent("#collTiles");
  chk("owned tile still 2 after reload (cached-catalog byId regression)",
      /2\s*Owned/i.test(tiles2.replace(/\n+/g," ")), tiles2.slice(0,120));
  chk("wishlist tile still 1 after reload", /1\s*Wishlist/i.test(tiles2.replace(/\n+/g," ")), tiles2.slice(0,120));
  chk("priorities tile removed", !/Priorities/i.test(tiles2), tiles2.slice(0,120));

  // --- whole-run proof: the page never talked to LPU's database or auth
  chk("ZERO requests to firestore.googleapis.com / identitytoolkit over the whole run",
      !hits.some(u => /firestore\.googleapis|identitytoolkit/.test(u)),
      hits.filter(u => /firestore|identitytoolkit/.test(u)).slice(0,3));
  chk("route mock never saw a Firestore-shaped URL either", !hits.some(u => /lockcollections|documents:batchGet/.test(u)));

  // --- console errors
  chk("no page errors / console errors", errors.length === 0, errors.slice(0,3).join(" | "));

  await page.screenshot({path: "screenshot_locks.png"});
  await page.click('nav button[data-v="locks"]');
  await page.waitForTimeout(400);
  await page.screenshot({path: "screenshot_main.png"});

  await browser.close();
  console.log(`\nRESULT: ${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error("HARNESS ERROR:", e); process.exit(2); });
