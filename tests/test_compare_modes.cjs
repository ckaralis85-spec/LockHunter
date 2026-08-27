// v8.0.2: the two Compare views on the phone page, and the one property that
// makes them worth having — switching between them must NOT ask the PC again.
//
// Ferf: "One for comparing that person's owned lock to your wishlist. Another
// that compares that persons owned locks to locks not owned by you. Have the
// ability to toggle it post compare without rerunning."
//
// Before this, runCompare computed `theirs.own ∩ S.wish` and kept only that,
// so "everything they own that I don't" was not a filter of anything held —
// it was data already thrown away, and the toggle would have meant a second
// /api/compare. The counter below is what pins that down.
//
//   LH_PAGE=<path>  run against another build (negative control)
const { chromium } = require('./_playwright.cjs').need();
const http = require('http');
const fs = require('fs');
const path = require('path');
const REPO = path.resolve(__dirname, '..');
const PAGE = fs.readFileSync(process.env.LH_PAGE || path.join(REPO, 'phonepage', 'index.html'), 'utf8');

const TOK = 'pctoken0001';
const UID = 'TESTUID_ferf_0001';
const OTHER = 'TESTUID_other_0002';

// My side, and theirs, chosen so the two views differ by more than one row:
//   own1  — I own it, they own it        -> in NEITHER view (I already have it)
//   wish1 — on my wishlist, they own it  -> in BOTH views
//   only1 — they own it, I neither own nor want it -> ONLY the wide view
//   only2 — same
//   own2  — I own it, on THEIR wishlist  -> the "you have" group, in both views
const MINE_OWN  = ['own1', 'own2'];
const MINE_WISH = ['wish1', 'wish2'];
const THEIR_OWN = ['own1', 'wish1', 'only1', 'only2'];
const THEIR_WSH = ['own2'];

// mapCatalog needs >= 500 rows or loadCatalog rejects the feed as too small.
const CATALOG = [];
for (const id of [...MINE_OWN, ...MINE_WISH, ...THEIR_OWN, ...THEIR_WSH])
  if (!CATALOG.some(e => e.id === id))
    CATALOG.push({ id, belt: 'White', makeModels: [{ make: 'Test', model: id.toUpperCase() }] });
for (let i = CATALOG.length; i < 520; i++)
  CATALOG.push({ id: 'filler' + i, belt: 'White', makeModels: [{ make: 'Filler', model: 'Lock ' + i }] });

let COMPARE_HITS = 0;
const json = (res, code, obj) => {
  const b = Buffer.from(JSON.stringify(obj));
  res.writeHead(code, { 'Content-Type': 'application/json', 'Content-Length': b.length });
  res.end(b);
};
const srv = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  if (u.pathname === '/' || u.pathname === '/index.html') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end(PAGE);
  }
  if (u.pathname.startsWith('/api/') && (req.headers['x-lh-token'] || '') !== TOK)
    return json(res, 401, { ok: false });
  if (u.pathname === '/api/hello')
    return json(res, 200, { ok: true, version: '8.0.2',
                            profile: { url: 'https://lpubelts.com/#/profile/' + UID, uid: UID } });
  if (u.pathname === '/api/priority' || u.pathname === '/api/wishlist')
    return json(res, 200, { ok: true, locks: [] });
  if (u.pathname === '/api/collection')
    return json(res, 200, { ok: true, own: MINE_OWN, wish: MINE_WISH,
                            url: 'https://lpubelts.com/#/profile/' + UID });
  if (u.pathname === '/api/compare') {
    const asked = u.searchParams.get('uid') || '';
    if (asked === OTHER) { COMPARE_HITS++; return json(res, 200, { ok: true, own: THEIR_OWN, wish: THEIR_WSH }); }
    // the boot sync reads MY profile through the same endpoint
    return json(res, 200, { ok: true, own: MINE_OWN, wish: MINE_WISH });
  }
  res.writeHead(404); res.end('{}');
});

let P = 0, F = 0;
const chk = (n, ok, x) => { ok ? P++ : F++;
  console.log((ok ? '  ok  ' : '  FAIL ') + n + (x !== undefined ? '   ' + JSON.stringify(x).slice(0, 200) : '')); };

const names = pg => pg.$$eval('#cmpOut .orow[data-lock]', els => els.map(e => e.dataset.lock));
const heads = pg => pg.$$eval('#cmpOut .grphead', els => els.map(e => e.textContent));

(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const BASE = 'http://127.0.0.1:' + srv.address().port + '/';
  const b = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });
  const ctx = await b.newContext();
  await ctx.route(/raw\.githubusercontent\.com/, r => {
    const u = r.request().url();
    return r.fulfill({ status: 200, contentType: 'application/json',
      headers: { 'access-control-allow-origin': '*' },
      body: u.includes('collectionStatsById') ? '{}' : JSON.stringify(CATALOG) });
  });
  await ctx.route(/data\.lpulocks\.com/, r => r.fulfill({ status: 200,
    contentType: 'application/json', headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ sellerProfiles: {}, sellerIdMap: {}, listings: [] }) }));

  const pg = await ctx.newPage();
  const errs = [];
  pg.on('pageerror', e => errs.push(String(e)));
  pg.on('dialog', d => d.accept());
  await pg.goto(BASE + '#t=' + TOK);
  await pg.waitForSelector('#onboard.open', { timeout: 20000 });
  await pg.click('#obSkip');
  // the catalog has to be in before any compare row can be named
  await pg.waitForFunction(() => document.querySelectorAll('#lockList li').length > 100,
                           null, { timeout: 30000 });
  await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length === 2,
                           null, { timeout: 20000 });

  await pg.click('nav button[data-v="compare"]');
  // A build without the toggles has no radios at all — say so as a failure
  // rather than throwing, so a negative control still prints a RESULT line.
  if (!(await pg.$('#cmpModeWish'))) {
    chk('the Compare card offers the two view toggles', false, 'no #cmpModeWish in this build');
    console.log(`\nRESULT: ${P} passed, ${F} failed`);
    await ctx.close(); await b.close(); srv.close();
    process.exit(1);
  }
  chk('the view toggle defaults to "on my wishlist"',
      await pg.$eval('#cmpModeWish', e => e.checked));

  await pg.fill('#cmpUrl', 'https://lpubelts.com/#/profile/' + OTHER);
  await pg.click('#cmpBtn');
  await pg.waitForFunction(() => /you want|you don't have|No overlap|Nothing new/
      .test(document.getElementById('cmpMsg').textContent), null, { timeout: 30000 });

  const afterRun = COMPARE_HITS;
  chk('the compare ran (one read of their profile)', afterRun === 1, { COMPARE_HITS });

  let ids = await names(pg);
  chk('wishlist view: their owned ∩ my wishlist, plus my side',
      JSON.stringify(ids) === JSON.stringify(['wish1', 'own2']), ids);
  chk('…a lock I ALREADY own is in neither group', !ids.includes('own1'), ids);
  chk('…the summary reads as a trade check',
      /they have 1 you want/.test(await pg.textContent('#cmpMsg')),
      await pg.textContent('#cmpMsg'));
  chk('…headed "on your wishlist"', /on your wishlist/.test((await heads(pg))[0] || ''), await heads(pg));
  chk('…and the anonymous "They" takes the plural verb',
      /^They have /.test((await heads(pg))[0] || ''), await heads(pg));

  // ---- THE POINT OF THE FEATURE -----------------------------------------
  await pg.click('#cmpModeAll');
  await pg.waitForFunction(() => /don't have|Nothing new/.test(document.getElementById('cmpMsg').textContent),
                           null, { timeout: 10000 });
  chk('switching view did NOT ask the PC again', COMPARE_HITS === afterRun, { COMPARE_HITS });

  ids = await names(pg);
  chk('wide view: every lock of theirs I don\'t own, plus my side',
      JSON.stringify(ids) === JSON.stringify(['only1', 'only2', 'wish1', 'own2']), ids);
  chk('…still excludes the one I already own', !ids.includes('own1'), ids);
  chk('…and my side is untouched by the toggle', ids[ids.length - 1] === 'own2', ids);
  chk('…headed "that you don\'t own"', /that you don.t own/.test((await heads(pg))[0] || ''), await heads(pg));
  chk('…summary counts the wider set',
      /They own 3 lock\(s\) you don't have/.test(await pg.textContent('#cmpMsg')),
      await pg.textContent('#cmpMsg'));

  // and back, still no new request
  await pg.click('#cmpModeWish');
  await pg.waitForFunction(() => /you want/.test(document.getElementById('cmpMsg').textContent),
                           null, { timeout: 10000 });
  chk('toggling back is also free', COMPARE_HITS === afterRun, { COMPARE_HITS });
  chk('…and lands on the same rows as the first render',
      JSON.stringify(await names(pg)) === JSON.stringify(['wish1', 'own2']), await names(pg));

  // ---- the choice is remembered ------------------------------------------
  await pg.click('#cmpModeAll');
  chk('the choice is stored', (await pg.evaluate(() => localStorage.getItem('lhc_cmp_mode'))) === '"notmine"',
      await pg.evaluate(() => localStorage.getItem('lhc_cmp_mode')));
  await pg.reload();
  await pg.waitForSelector('#cmpModeAll', { state: 'attached', timeout: 20000 });
  await pg.click('nav button[data-v="compare"]');
  chk('…and survives a reload', await pg.$eval('#cmpModeAll', e => e.checked));

  // ---- and "Clear local data" takes it with everything else --------------
  await pg.click('nav button[data-v="collection"]');
  await pg.waitForSelector('#wipeBtn', { timeout: 15000 });
  await pg.click('#wipeBtn');
  await pg.waitForSelector('#onboard.open', { timeout: 20000 });
  chk('the wipe clears the stored view too',
      (await pg.evaluate(() => localStorage.getItem('lhc_cmp_mode'))) === null);

  chk('no page errors anywhere in that flow', errs.length === 0, errs);

  const served = fs.readFileSync(path.join(REPO, 'lockhunter_phone.html'), 'utf8');
  const src = fs.readFileSync(path.join(REPO, 'phonepage', 'index.html'), 'utf8');
  chk('both copies of the phone page still agree', served === src);

  await ctx.close(); await b.close(); srv.close();
  console.log(`\nRESULT: ${P} passed, ${F} failed`);
  process.exit(F ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
