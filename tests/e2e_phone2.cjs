const { chromium } = require('./_playwright.cjs').need();
const PORT = process.env.LH_PORT, TOK = process.env.LH_TOKEN;
// The flag files are how this driver tells the Python side to change the
// PC's answers mid-run. Both ends have to agree on where they live; the
// Python side owns the directory and passes it in (it used to be a bare
// /tmp, which does not exist on Windows).
const path = require('path');
const SCRATCH = process.env.LH_SCRATCH || '/tmp';
const flag = (name) => path.join(SCRATCH, name);
// Wait until the Python side has actually APPLIED a flag, rather than
// sleeping and hoping. Its watcher writes <flag>.applied containing 1 or 0.
const waitFlag = async (name, want) => {
  const want_s = want ? '1' : '0';
  for (let i = 0; i < 300; i++) {
    try {
      if (require('fs').readFileSync(flag(name) + '.applied', 'utf8').trim() === want_s) return;
    } catch (e) { /* not written yet */ }
    await new Promise(r => setTimeout(r, 100));
  }
  throw new Error('server never acknowledged ' + name + ' = ' + want_s);
};
(async () => {
  const b = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });
  const pg = await (await b.newContext()).newPage();
  const hits = [];
  pg.on('request', r => hits.push(r.url()));
  // the headless browser has no proxy here: serve the LIVE catalog/stats
  // snapshots and a tiny bazaar feed for the GitHub/LPU CDN URLs
  const fs0 = require('fs');
  // Resolved from THIS file, not from an absolute path. _paths.py's docstring
  // spells out why ("each one carried absolute paths like
  // /home/claude/lockhunter/... Neither works anywhere else"), and this driver
  // was still doing it: it read /home/claude/phonepage/, i.e. the PARENT of
  // wherever the repo happened to sit. On this machine a stale folder of that
  // name existed, so the suite passed for years by reading a DIFFERENT tree's
  // fixtures; on a clean checkout, and on Windows, it died with ENOENT.
  const PHONE_DIR = path.join(__dirname, '..', 'phonepage');
  const readFixture = (name) => {
    const f = path.join(PHONE_DIR, name);
    if (!fs0.existsSync(f))
      throw new Error('missing phone fixture: ' + f
        + '  (it ships in phonepage/ - a partial checkout cannot run this suite)');
    return fs0.readFileSync(f, 'utf8');
  };
  const CAT = readFixture('catalog_live.json');
  const STATS = readFixture('stats_live.json');
  // v1.8.4: the page reads the collection itself from LPU's profile service.
  // Mock it with the SAME ids the PC has, so the PC-fallback path is not what
  // is being exercised here (a separate check kills this route to prove it).
  let lpuHits = 0, lpuDown = false;
  // v8.0.4: LPU's new API. /stats/ (owner counts) serves the same fixture; the
  // /users/ profile read is the one lpuHits/lpuDown watch (PC-vs-direct paths).
  await pg.route(/lpubelts\.com\/(?:api|services\/api)\/v1\//, route => {   // v8.0.6: new api host + old explore fallback
    if (route.request().url().includes('/stats/'))
      return route.fulfill({ status: 200, contentType: 'application/json',
        headers: { 'access-control-allow-origin': '*' }, body: STATS });
    lpuHits++;
    if (lpuDown) return route.abort();
    return route.fulfill({ status: 200, contentType: 'application/json',
      headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ metadata: {}, data: { userId: "TESTUID_ferf_0001",
        collections: { own: ["3f73d2ce", "07034c0f"], wishlist: ["533c7408"] } } }) });
  });
  await pg.route(/raw\.githubusercontent\.com|data\.lpulocks\.com/, route => {
    const u = route.request().url();
    const body = u.includes('collectionStatsById') ? STATS
               : u.includes('data.json') ? CAT
               : JSON.stringify({sellerProfiles: {}, sellerIdMap: {}, listings: []});
    return route.fulfill({ status: 200, contentType: 'application/json',
                           headers: { 'access-control-allow-origin': '*' }, body });
  });
  let P = 0, F = 0;
  const chk = (n, ok, x) => { ok ? P++ : F++; console.log((ok ? '  ok ' : '  FAIL ') + n + (x ? '  ' + JSON.stringify(x).slice(0, 140) : '')); };

  await pg.goto(`http://127.0.0.1:${PORT}/#t=${TOK}`);
  await pg.waitForSelector('#view-search', { state: 'attached', timeout: 15000 });
  try { await pg.click('#obSkip', { timeout: 4000 }); } catch (e) {}
  await pg.click('nav button[data-v="search"]');
  await pg.waitForSelector('#lanLockOnly', { timeout: 15000 });
  chk('page boots with Locks-only toggle, default ON',
      await pg.$eval('#lanLockOnly', el => el.checked));

  // ---- v1.7.0: collection comes from the PC (/api/collection), never LPU's database
  await pg.waitForFunction(() => {
    try { return (JSON.parse(localStorage.getItem('lhc_own') || '[]')).length === 2; } catch (e) { return false; }
  }, null, { timeout: 15000 });
  const prof = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile') || 'null'));
  chk('collection synced on connect (2 owned, 1 wishlist)',
      prof && prof.ownN === 2 && prof.wishN === 1, prof);
  chk('profile uid/url taken from the PC hello', prof && prof.uid === 'TESTUID_ferf_0001', prof);
  chk('v1.8.5: the PC did the LPU read — the phone never called the service itself',
      lpuHits === 0, { lpuHits });
  // the catalog (GitHub raw) must be in before counts/compare mean anything
  await pg.waitForFunction(() => document.querySelectorAll('#lockList li').length > 100, null, { timeout: 30000 });
  await pg.click('nav button[data-v="collection"]');
  const tiles = await pg.$eval('#collTiles', el => el.textContent.replace(/\s+/g, ' '));
  chk('Collection tab shows the PC-synced counts', /2\s*Owned/i.test(tiles) && /1\s*Wishlist/i.test(tiles), tiles);
  const profTxt = await pg.$eval('#profileBody', el => el.textContent);
  chk('profile card reports the sync', /Synced 2 owned \+ 1 wishlist/.test(profTxt), profTxt);
  chk('Owners nav tab absent on the LAN copy too', (await pg.$('nav button[data-v="owners"]')) === null);

  // ---- v1.7.0: Compare goes THROUGH the PC (LPU profile service on the PC side)
  await pg.click('nav button[data-v="compare"]');
  await pg.fill('#cmpUrl', 'https://lpubelts.com/#/profile/CMPUID_other_0002');
  await pg.click('#cmpBtn');
  await pg.waitForFunction(() => /Trade check|No overlap|failed/.test(document.getElementById('cmpMsg').textContent), null, { timeout: 15000 });
  let cmsg = await pg.$eval('#cmpMsg', el => el.textContent);
  chk('Compare via the PC: trade check ran (they have 1 you want)', /they have 1 you want/i.test(cmsg), cmsg);
  chk('Compare lists the wishlist lock they own', (await pg.$eval('#cmpOut', el => el.textContent)).includes('EVVA Dual'));
  await pg.fill('#cmpUrl', 'https://lpubelts.com/#/profile/NOTOKEN_uid_0009');
  await pg.click('#cmpBtn');
  await pg.waitForFunction(() => /failed/.test(document.getElementById('cmpMsg').textContent), null, { timeout: 15000 });
  cmsg = await pg.$eval('#cmpMsg', el => el.textContent);
  chk('PC-side error text reaches the phone (unknown profile → "no collection saved")', /no collection saved/.test(cmsg), cmsg);
  await pg.fill('#cmpUrl', 'https://lpubelts.com/#/profile/REJECTED_uid_0007');
  await pg.click('#cmpBtn');
  await pg.waitForFunction(() => /failed/.test(document.getElementById('cmpMsg').textContent), null, { timeout: 15000 });
  cmsg = await pg.$eval('#cmpMsg', el => el.textContent);
  chk('LPU refusal text reaches the phone', /refused/.test(cmsg), cmsg);
  // ---- v1.8.0 A2: the ?name= from a pasted link is HTML-escaped in the Compare headings
  await pg.fill('#cmpUrl', 'https://lpubelts.com/#/profile/CMPUID_other_0002?name=%3Cimg%20src%3Dx%20onerror%3D%22window.__pwned%3D1%22%3EEvil');
  await pg.click('#cmpBtn');
  await pg.waitForFunction(() => /Trade check|No overlap|failed/.test(document.getElementById('cmpMsg').textContent), null, { timeout: 15000 });
  const cmpHtml = await pg.$eval('#cmpOut', el => el.innerHTML);
  chk('A2: crafted name= is escaped in the heading — no <img> element, literal text shown, nothing executed',
      (await pg.$$eval('#cmpOut img', els => els.length)) === 0 && /&lt;img/.test(cmpHtml)
      && (await pg.evaluate(() => window.__pwned)) === undefined, cmpHtml.slice(0, 160));
  chk('A2: heading still shows the (escaped) name text', /Evil/.test(await pg.$eval('#cmpOut', el => el.textContent)));
  chk('B8: Compare button re-enabled afterwards (finally)', !(await pg.$eval('#cmpBtn', b => b.disabled)));
  // ---- v6.2.11 C8: the PC runs ONE compare at a time (409 for a second in flight)
  const two = await pg.evaluate(async (tok) => {
    const go = () => fetch('/api/compare?uid=SLOWUID_other_0003', {headers: {'X-LH-Token': tok}, cache: 'no-store'}).then(r => r.status);
    return Promise.all([go(), new Promise(r => setTimeout(r, 300)).then(go)]);
  }, TOK);
  chk('C8: two concurrent /api/compare -> one 200 and one 409 (one live read at a time on the PC)',
      two.slice().sort().join() === '200,409', two);
  await pg.click('nav button[data-v="search"]');

  // PC priority list card (v6.2.2 / page 1.4.0)
  await pg.waitForSelector('#lanPrio .prioGo', { timeout: 15000 });
  let prio = await pg.$$eval('#lanPrio .bzrow', els => els.map(e => e.textContent));
  chk("priority card: both PC priorities with belt shown",
      prio.length === 2 && prio[0].includes('segal') && prio[0].includes('Yellow Belt')
      && prio[1].includes('Abloy PL 350'), prio);

  // run a real search through the real server (stubbed probe results)
  await pg.fill('#lanQ', 'segal');
  await pg.click('#lanGo');
  await pg.waitForFunction(() =>
    document.querySelectorAll('#lanOut .bzrow').length > 0, null, { timeout: 30000 });
  let rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('locks-only ON: non-lock (Love Story) hidden, 2 lock rows shown',
      rows.length === 2 && !rows.some(t => t.includes('Love Story')), rows);
  chk('no duplicate USD on already-$ prices',
      !rows.some(t => t.includes('$25 · $25.00')), rows);
  chk('USD estimate rendered from PC rates (40 EUR -> $44.44)',
      rows.some(t => t.includes('$44.44')), rows);
  chk('✓ deal flag from the PC history median (44.44 <= 80% of 100)',
      rows.some(t => t.includes('✓ deal')), rows);
  chk('rarity stars rendered', rows.some(t => t.includes('★★★★★')), rows);
  chk('location default (eBay -> USA) rendered',
      rows.some(t => t.includes('USA')), rows);
  chk('listing thumbnail present',
      (await pg.$$eval('#lanOut .bzrow img', els => els.length)) >= 1);
  let msg = await pg.$eval('#lanMsg', el => el.textContent);
  chk('count line: locks shown + hidden count',
      /2 lock result\(s\) · 1 non-lock\(s\) hidden/.test(msg), msg);

  // toggle OFF -> all 3 render, no re-search (server would 409 anyway)
  await pg.click('#lanLockOnly');
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('toggle OFF: all 3 rows incl. the book', rows.length === 3
      && rows.some(t => t.includes('Love Story')), rows);
  chk('pickup-only tag rendered on the shipping:"no" row',
      rows.some(t => t.includes('Love Story') && t.includes('pickup only')), rows);
  msg = await pg.$eval('#lanMsg', el => el.textContent);
  chk('count line updates: total + lock count', /3 result\(s\) \(2 locks\)/.test(msg), msg);
  chk('preference persisted (lhc_lan_lockonly = "0")', await pg.evaluate(() =>
      localStorage.getItem('lhc_lan_lockonly') === JSON.stringify('0')));

  // price min filter (client-side, USD-normalized, unparseable kept)
  await pg.fill('#lanMin', '30');
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('min-$ filter: $25 row hidden, unpriced row kept',
      !rows.some(t => t.includes('$25')) && rows.some(t => t.includes('Love Story')), rows);
  await pg.fill('#lanMin', '');
  // hide >6 months (posted 2020) — never hide on doubt
  await pg.click('#lanHideOld');
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('hide-old filter: 2020-posted row hidden, undated rows kept',
      !rows.some(t => t.includes('Love Story')) && rows.length === 2, rows);
  await pg.click('#lanHideOld');
  // sort by price descending
  await pg.selectOption('#lanSort', 'phi');
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('price sort ↓: $44.44 before $25',
      rows.findIndex(t => t.includes('$44.44')) < rows.findIndex(t => t.includes('$25')), rows);
  await pg.selectOption('#lanSort', '');
  // ✕ hide from the phone -> stored on the PC, row gone
  const n0 = (await pg.$$('#lanOut .bzrow')).length;
  await pg.click('#lanOut .bzrow[data-u="http://example/1"] .lanHide');
  await pg.waitForFunction(n => document.querySelectorAll('#lanOut .bzrow').length === n - 1,
    n0, { timeout: 10000 });
  chk('✕ hide-from-phone removes the row locally', true);

  // back-compat: rows WITHOUT lockish (older PC) -> everything shows + note
  await pg.evaluate(() => {
    document.getElementById('lanLockOnly').checked = true;
    __lh_lan.state.lastRows = [
      { title: 'Old-PC row one', url: 'http://x/1', site: 'eBay', price: '$5' },
      { title: 'Old-PC row two', url: 'http://x/2', site: 'eBay', price: '$6' }];
    __lh_lan.render(__lh_lan.state.lastRows);
  });
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  const note = await pg.$eval('#lanOut', el => el.textContent);
  chk('older PC: all rows shown + upgrade note',
      rows.length === 2 && note.includes('v6.2.1+'), rows);

  // toggle back ON state for cleanliness; empty-locks edge
  await pg.evaluate(() => {
    __lh_lan.state.lastRows = [{ title: 'Erich Segal book', url: 'http://x/9',
                      site: 'eBay', price: '$1', lockish: false }];
    __lh_lan.render(__lh_lan.state.lastRows);
  });
  const emptyMsg = await pg.$eval('#lanOut', el => el.textContent);
  chk('all-non-lock result set explains the untick option',
      emptyMsg.includes('untick') || emptyMsg.includes('Locks only'), emptyMsg);

  // tap a priority -> fills the box and starts a real search
  await pg.evaluate(() => { document.getElementById('lanLockOnly').checked = true; });
  await pg.click('#lanPrio .prioGo[data-lock="Abloy PL 350"]');
  chk('tap-to-search fills the query box',
      (await pg.$eval('#lanQ', el => el.value)) === 'Abloy PL 350');
  await pg.waitForFunction(() =>
    (document.getElementById('lanMsg').textContent || '').includes('result'),
    null, { timeout: 30000 });
  chk('tap-to-search ran a search end-to-end',
      (await pg.$$eval('#lanOut .bzrow', els => els.length)) > 0);

  // ---- batch hunt: priority (2 locks share identical listings -> dedupe)
  await pg.evaluate(() => { document.getElementById('lanLockOnly').checked = true; });
  await pg.click('#lanPrioHunt');
  await pg.waitForFunction(() =>
    (document.getElementById('lanMsg').textContent || '').startsWith('Batch done'),
    null, { timeout: 60000 });
  let bmsg = await pg.$eval('#lanMsg', el => el.textContent);
  chk('priority batch: both locks hunted', /\(2\/2 locks\)/.test(bmsg), bmsg);
  let heads = await pg.$$eval('#lanOut .grphead', els => els.map(e => e.textContent));
  chk('batch dedupe: identical listings counted once, grouped under first lock',
      heads.length === 1 && heads[0].includes('segal (2)'), heads);
  chk('batch message carries the locks-only count',
      bmsg.includes('2 lock result(s)'), bmsg);
  // ---- v7.0.2 (C2): the poll asks for a DELTA and rows accumulate on the page
  const statusHits = hits.filter(u => /\/api\/status\?/.test(u));
  chk('every /api/status poll carries ?since=', statusHits.length > 0
      && statusHits.every(u => /[?&]since=\d+/.test(u)), statusHits.slice(0, 3));
  const seen = await pg.evaluate(() => window.__lh_lan && window.__lh_lan.state
      ? [window.__lh_lan.state.rowsSeen, (window.__lh_lan.state.lastRows || []).length] : null);
  chk('rowsSeen matches the rows the page holds (delta applied once, no double-append)',
      seen && seen[0] > 0 && seen[0] === seen[1], seen);

  // ---- wishlist line + cancel mid-batch
  const wline = await pg.$eval('#lanWish', el => el.textContent);
  chk('wishlist summary line with count', wline.includes('PC wishlist: 3 lock(s)'), wline);
  await pg.click('#lanWishHunt');
  await pg.waitForSelector('#lanCancel', { state: 'visible', timeout: 15000 });
  await pg.click('#lanCancel');
  await pg.waitForFunction(() =>
    (document.getElementById('lanMsg').textContent || '').startsWith('Batch done'),
    null, { timeout: 60000 });
  bmsg = await pg.$eval('#lanMsg', el => el.textContent);
  chk('cancel stops the batch early (fewer than 3 locks done)',
      /\((1|2)\/3 locks\)/.test(bmsg), bmsg);
  heads = await pg.$$eval('#lanOut .grphead', els => els.map(e => e.textContent));
  chk('partial results kept, grouped per lock',
      heads.length >= 1 && heads.length <= 2 && heads[0].includes('Wish'), heads);
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('wishlist batch: NEW badge vs the PC baseline',
      rows.length >= 1 && rows.every(t => t.includes('NEW')), rows);

  // ---- "Never show again" marked on the PC (v6.2.4): both paths drop it
  require('fs').writeFileSync(flag('hide2.flag'), '1');
  await waitFlag('hide2.flag', true);
  await pg.evaluate(() => { document.getElementById('lanLockOnly').checked = false; });
  await pg.fill('#lanQ', 'segal');
  await pg.click('#lanGo');
  await pg.waitForFunction(() =>
    (document.getElementById('lanMsg').textContent || '').includes('result'),
    null, { timeout: 30000 });
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('single search: PC-dismissed listing gone even with filter OFF',
      rows.length === 2 && !rows.some(t => t.includes('Love Story')), rows);
  await pg.evaluate(() => { document.getElementById('lanLockOnly').checked = true; });
  await pg.click('#lanPrioHunt');
  await pg.waitForFunction(() =>
    (document.getElementById('lanMsg').textContent || '').startsWith('Batch done'),
    null, { timeout: 60000 });
  bmsg = await pg.$eval('#lanMsg', el => el.textContent);
  rows = await pg.$$eval('#lanOut .bzrow', els => els.map(e => e.textContent));
  chk('batch hunt: dismissed listing gone, no non-lock hidden-count left',
      /\(2\/2 locks\)/.test(bmsg) && !bmsg.includes('non-lock')
      && rows.length === 2 && !rows.some(t => t.includes('Love Story')),
      [bmsg, rows]);
  require('fs').unlinkSync(flag('hide2.flag'));
  await waitFlag('hide2.flag', false);

  // star list emptied on the PC -> refresh clears the card
  require('fs').writeFileSync(flag('prio_empty.flag'), '1');
  await waitFlag('prio_empty.flag', true);
  await pg.click('#lanPrioR');
  await pg.waitForFunction(() =>
    document.getElementById('lanPrio').innerHTML === '', null, { timeout: 10000 });
  chk('refresh reflects the PC (empty list hides the card)', true);

  // ---- v1.8.4: the collection is read from LPU's profile service by the
  // page itself. The PC is a last resort only, and both must be reportable.
  await pg.click('nav button[data-v="collection"]');
  chk('v1.8.4: the profile-link box is on the card even after a sync', (await pg.$('#profUrl')) !== null);
  chk('v1.8.4: …prefilled with the link in use',
      /TESTUID_ferf_0001/.test(await pg.$eval('#profUrl', el => el.value)),
      await pg.$eval('#profUrl', el => el.value));
  // v1.8.5: the PC is the reader. It works whether or not the phone itself
  // could reach LPU — which on a real phone it cannot (no CORS header).
  lpuDown = true;
  await pg.click('#profGo');
  await pg.waitForFunction(() => /failed|Synced/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
  chk('with LPU unreachable from the phone, the PC still reads it',
      /Synced from your PC: 2 owned, 1 wishlist/.test(await pg.$eval('#profMsg', el => el.textContent)),
      await pg.$eval('#profMsg', el => el.textContent));
  // an id the service refuses, answered through the PC: reported as LPU said it
  await pg.fill('#profUrl', 'https://lpubelts.com/#/profile/NOTOKEN_uid_0009');
  await pg.click('#profGo');
  await pg.waitForFunction(() => /failed|Synced/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
  const pmsg = await pg.$eval('#profMsg', el => el.textContent);
  chk('an LPU refusal relayed by the PC is shown as LPU worded it',
      /Sync failed/.test(pmsg) && /no collection saved for that profile/.test(pmsg), pmsg);
  await pg.fill('#profUrl', 'https://lpubelts.com/#/profile/TESTUID_ferf_0001?collection=Any');
  await pg.click('#profGo');
  await pg.waitForFunction(() => /Synced from your PC/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
  chk('…and a good link syncs again', true);
  lpuDown = false;

  // ---- v1.8.0 B7: a search whose job vanishes on the PC (restart) stops polling with a clear message
  await pg.click('nav button[data-v="search"]');
  await pg.fill('#lanQ', 'Slow Evict Lock');
  await pg.click('#lanGo');
  await pg.waitForFunction(() => /searching|Searching/.test(document.getElementById('lanMsg').textContent), null, { timeout: 10000 });
  await new Promise(r => setTimeout(r, 1500));
  require('fs').writeFileSync(flag('evict.flag'), '1');
  await waitFlag('evict.flag', true);
  await pg.waitForFunction(() => /no longer has this search/.test(document.getElementById('lanMsg').textContent), null, { timeout: 15000 });
  chk('B7: job gone on the PC -> polling stops at once with "The PC no longer has this search…"', true);
  chk('B7: search button re-enabled (finally)', !(await pg.$eval('#lanGo', b => b.disabled)));
  require('fs').unlinkSync(flag('evict.flag'));
  await waitFlag('evict.flag', false);
  await new Promise(r => setTimeout(r, 5500));      // let the evicted stub search finish quietly

  // ---- v1.8.0 B6: first run on the PC-served copy, NOT paired: pairing lives in the onboarding card
  const ctx2 = await b.newContext();
  const p2 = await ctx2.newPage();
  await p2.route(/raw\.githubusercontent\.com|data\.lpulocks\.com/, route => {
    const u = route.request().url();
    const body = u.includes('collectionStatsById') ? STATS : u.includes('data.json') ? CAT
               : JSON.stringify({sellerProfiles: {}, sellerIdMap: {}, listings: []});
    return route.fulfill({ status: 200, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body });
  });
  await p2.route(/lpubelts\.com\/(?:api|services\/api)\/v1\//, route => {   // v8.0.6: new api host + old explore fallback
    if (route.request().url().includes('/stats/'))
      return route.fulfill({ status: 200, contentType: 'application/json',
        headers: { 'access-control-allow-origin': '*' }, body: STATS });
    return route.fulfill({ status: 200, contentType: 'application/json',
      headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ metadata: {}, data: { userId: "TESTUID_ferf_0001",
        collections: { own: ["3f73d2ce", "07034c0f"], wishlist: ["533c7408"] } } }) });
  });
  await p2.goto(`http://127.0.0.1:${PORT}/`);            // no #t= -> not paired
  await p2.waitForSelector('#onboard.open', { timeout: 15000 });
  chk('B6: onboarding on the LAN copy offers the pairing box (not paired yet)',
      (await p2.$eval('#obPairRow', el => getComputedStyle(el).display)) !== 'none'
      && /pairing code/.test(await p2.$eval('#obMsg', el => el.textContent)));
  // v1.8.4: the collection no longer depends on pairing, so an empty box asks
  // for the PROFILE LINK — not for the pairing code, and not "open the page
  // from the PC" (the old dead end).
  await p2.click('#obGo');
  await p2.waitForFunction(() => /profile link|Synced/.test(document.getElementById('obMsg').textContent), null, { timeout: 25000 });
  const ob1 = await p2.$eval('#obMsg', el => el.textContent);
  chk('v1.8.4: Load with an empty box asks for the lpubelts profile link',
      /profile link/.test(ob1) && !/Open the copy served by your PC/.test(ob1), ob1);
  await p2.fill('#obTok', 'wrong-code');
  await p2.click('#obPairGo');
  await p2.waitForFunction(() => /didn't answer|rejected/.test(document.getElementById('obMsg').textContent), null, { timeout: 8000 });
  chk('B6/B8: wrong pairing code -> "rejected" message (not "can\'t reach"), overlay stays', /rejected that pairing code/.test(await p2.$eval('#obMsg', el => el.textContent))
      && (await p2.$eval('#onboard', el => el.classList.contains('open'))), await p2.$eval('#obMsg', el => el.textContent));
  await p2.fill('#obTok', TOK);
  await p2.click('#obPairGo');
  await p2.waitForFunction(() => !document.getElementById('onboard').classList.contains('open'), null, { timeout: 15000 });
  const prof2 = await p2.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile') || 'null'));
  chk('B6: right code -> hello -> auto-sync -> onboarding closes by itself, collection stored',
      prof2 && prof2.ownN === 2 && prof2.wishN === 1, prof2);
  chk('B8: connection line ends up "Connected to Lock Hunter …"', /Connected to Lock Hunter/.test(await p2.$eval('#lanConn', el => el.textContent)));
  await ctx2.close();

  // ---- v1.8.0 D1: PC unreachable at load, reachable later -> Sync reconnects by itself (no reload needed)
  const ctx3 = await b.newContext();
  const p3 = await ctx3.newPage();
  await p3.route(/raw\.githubusercontent\.com|data\.lpulocks\.com/, route => {
    const u = route.request().url();
    const body = u.includes('collectionStatsById') ? STATS : u.includes('data.json') ? CAT
               : JSON.stringify({sellerProfiles: {}, sellerIdMap: {}, listings: []});
    return route.fulfill({ status: 200, contentType: 'application/json', headers: { 'access-control-allow-origin': '*' }, body });
  });
  await p3.route(/lpubelts\.com\/(?:api|services\/api)\/v1\//, route => {   // v8.0.6: new api host + old explore fallback
    if (route.request().url().includes('/stats/'))
      return route.fulfill({ status: 200, contentType: 'application/json',
        headers: { 'access-control-allow-origin': '*' }, body: STATS });
    return route.fulfill({ status: 200, contentType: 'application/json',
      headers: { 'access-control-allow-origin': '*' },
      body: JSON.stringify({ metadata: {}, data: { userId: "TESTUID_ferf_0001",
        collections: { own: ["3f73d2ce", "07034c0f"], wishlist: ["533c7408"] } } }) });
  });
  await p3.route('**/api/hello*', route => route.abort());        // the PC is "asleep"
  await p3.goto(`http://127.0.0.1:${PORT}/#t=${TOK}`);
  await p3.waitForFunction(() => /Can't reach your PC/.test((document.getElementById('lanConn') || {}).textContent || ''), null, { timeout: 15000 });
  chk('D1: PC unreachable at load -> "Can\'t reach your PC"', true);
  await p3.waitForFunction(() => document.querySelectorAll('#lockList li').length > 100, null, { timeout: 30000 });
  await p3.unroute('**/api/hello*');                                 // the PC wakes up
  try { await p3.click('#obSkip', { timeout: 3000 }); } catch (e) {}
  await p3.click('nav button[data-v="collection"]');
  // nothing saved on this phone, and the PC is awake again: the sync waits for
  // it, learns its profile link, and reads THAT from LPU (v1.8.4)
  await p3.click('#profGo');
  await p3.waitForFunction(() => /Synced|failed/.test((document.getElementById('profMsg') || {}).textContent || ''), null, { timeout: 25000 });
  const pm3 = await p3.$eval('#profMsg', el => el.textContent);
  chk('D1: Sync works once the PC is back (v1.8.5: the PC does the LPU read)',
      /Synced from (your PC|LPU): 2 owned, 1 wishlist/.test(pm3), pm3);
  await p3.waitForFunction(() => /Connected to Lock Hunter/.test((document.getElementById('lanConn') || {}).textContent || ''), null, { timeout: 15000 });
  chk('D1: …and it still nudges the sleeping PC back, so the connection line recovers', true);
  await ctx3.close();

  chk('ZERO requests to firestore.googleapis.com / identitytoolkit over the whole LAN run',
      !hits.some(u => /firestore\.googleapis|identitytoolkit/.test(u)),
      hits.filter(u => /firestore|identitytoolkit/.test(u)).slice(0, 3));
  const OK_HOSTS = [`http://127.0.0.1:${PORT}/`, 'https://raw.githubusercontent.com/Lockpickers-United/',
                    'https://data.lpulocks.com/', 'http://img.example', 'data:',
                    'https://ckaralis85-spec.github.io/Lockhunter-phone/thumbs/',  // v8.0.4b: mirrored lock thumbnails (tried first)
                    'https://live.staticflickr.com/', 'https://images.lpubelts.com/',   // lock photos (mirror fallback / detail)
                    'https://api.lpubelts.com/api/v1/',                      // v8.0.6: new API host — collection read + owner-count stats
                    'https://assets.lpubelts.com/data/',                     // v8.0.6: static data (leaderboard) — only if a name is resolved
                    'https://explore.lpubelts.com/services/api/v1/'];        // old host — transition fallback until LPU retires it
  chk('every request went to the PC, the GitHub catalog, the Bazaar feed or LPU\'s profile API — nothing else',
      hits.every(u => OK_HOSTS.some(h => u.startsWith(h))),
      hits.filter(u => !OK_HOSTS.some(h => u.startsWith(h))).slice(0, 5));
  chk('leaderboard feed not fetched for a LINK-based compare (it is only pulled to resolve a typed name — v8.0.4d)',
      !hits.some(u => /leaderboardData/.test(u)));
  chk('every lpubelts.com call is images or LPU\'s OPEN API (no token), nothing else (v8.0.6)',
      hits.filter(u => /(^|\/\/)[^/]*lpubelts\.com/.test(u))
          .every(u => u.startsWith('https://images.lpubelts.com/')
                   || (/^https:\/\/api\.lpubelts\.com\/api\/v1\//.test(u) && !/token/.test(u))
                   || (/^https:\/\/explore\.lpubelts\.com\/services\/api\/v1\//.test(u) && !/token/.test(u))
                   || /^https:\/\/assets\.lpubelts\.com\/data\//.test(u)),
      hits.filter(u => /lpubelts\.com/.test(u)).slice(0, 5));
  console.log(`RESULT: ${P} passed, ${F} failed`);
  await b.close();
  process.exit(F ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
