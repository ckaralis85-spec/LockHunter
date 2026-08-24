// v8.0.2: the first-run card, and the two ways it used to become a dead end.
//
// Ferf, on Android: "the profile enter is not loading at startup. Then when
// the user clears all under the collection tab it pops up but instantly
// closes not allowing you to enter your profile. iPhone works fine."
//
// What was happening — reproduced here on BOTH device profiles, because it
// was never a platform difference:
//
//   * boot() opens #onboard when this phone holds no profile of its own.
//   * lanInit() has already fired lanHello(), which on success ran a SILENT
//     collection sync. profileLinkFor("") falls back to the PC's profile
//     when the phone has none, so that sync always succeeded on a paired
//     phone — and then removed the card 700 ms later.
//   * The pairing code is re-adopted from the #t= still in the address, so
//     "Clear local data" → reload → re-pair → adopt → card gone again. There
//     was no way left to type a link except one 12.5px link on another tab.
//
// The iPhone "worked" because it had been set up first: a phone that already
// holds a profile never opens the card at all.
//
//   LH_PAGE=<path>  run against another build (negative control)
const { chromium, devices } = require('./_playwright.cjs').need();
const http = require('http');
const fs = require('fs');
const path = require('path');
const REPO = path.resolve(__dirname, '..');
const PAGE_PATH = process.env.LH_PAGE || path.join(REPO, 'phonepage', 'index.html');
const PAGE = fs.readFileSync(PAGE_PATH, 'utf8');

const TOK   = 'pctoken0001';
const UID   = 'TESTUID_ferf_0001';
const OTHER = 'TESTUID_other_0002';
const LINK  = 'https://lpubelts.com/#/profile/' + UID;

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
    return json(res, 200, { ok: true, version: '8.0.2', profile: { url: LINK, uid: UID } });
  if (u.pathname === '/api/priority' || u.pathname === '/api/wishlist')
    return json(res, 200, { ok: true, locks: [] });
  if (u.pathname === '/api/collection')
    return json(res, 200, { ok: true, own: ['p1', 'p2', 'p3'], wish: ['p4'], url: LINK });
  if (u.pathname === '/api/compare') {
    const other = (u.searchParams.get('uid') || '') === OTHER;
    return json(res, 200, { ok: true, own: other ? ['q1'] : ['p1', 'p2', 'p3'],
                                      wish: other ? [] : ['p4'] });
  }
  res.writeHead(404); res.end('{}');
});

// same dialect as the rest of the estate: run_tests.py counts "ok " lines
// and reads the "N passed, M failed" tail.
let P = 0, F = 0;
const chk = (n, ok, x) => { ok ? P++ : F++;
  console.log((ok ? '  ok  ' : '  FAIL ') + n +
              (x !== undefined ? '   ' + JSON.stringify(x).slice(0, 200) : '')); };
const openCard   = pg => pg.$eval('#onboard', e => e.classList.contains('open')).catch(() => false);
const storedProf = pg => pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile') || 'null'));

(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const BASE = 'http://127.0.0.1:' + srv.address().port + '/';
  const b = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });

  // Both feeds are off the LAN and irrelevant here; block them so a sandbox
  // with no internet behaves exactly like one with it.
  const fresh = async (dev) => {
    const ctx = await b.newContext(dev ? { ...dev } : {});
    for (const g of ['**://raw.githubusercontent.com/**', '**://data.lpulocks.com/**',
                     '**://*.lpubelts.com/**']) await ctx.route(g, r => r.abort());
    const pg = await ctx.newPage();
    const errs = [];
    pg.on('pageerror', e => errs.push(String(e)));
    pg.on('dialog', d => d.accept());               // the wipe confirm()
    await pg.goto(BASE + '#t=' + TOK);
    return { ctx, pg, errs };
  };
  // The card reporting what it loaded IS the fix. A build without it never
  // writes that line — record that as a failure rather than throwing, so a
  // negative control (LH_PAGE=<old build>) still prints a RESULT line the
  // runner can read instead of dying with a stack trace.
  const adopted = async (pg) => {
    try {
      await pg.waitForFunction(
        () => /Loaded the profile/.test((document.getElementById('obMsg') || {}).textContent || ''),
        null, { timeout: 30000 });
      return true;
    } catch (e) {
      chk('the card reports the profile it adopted from the PC', false,
          'obMsg never said so: ' + (await pg.textContent('#obMsg').catch(() => '?')));
      return false;
    }
  };

  for (const [label, dev] of [['Android (Pixel 5)', devices['Pixel 5']],
                              ['iPhone 13',        devices['iPhone 13']]]) {
    console.log('== ' + label + ': first run on a PC-served, paired page');
    {
      const { ctx, pg, errs } = await fresh(dev);
      await adopted(pg);
      chk('the card is STILL open once the PC\'s profile lands', await openCard(pg));
      chk('…it names what it loaded', /3 owned, 1 wishlist/.test(await pg.textContent('#obMsg')),
          await pg.textContent('#obMsg'));
      chk('…and Skip reads Continue, so keeping it is one tap',
          (await pg.textContent('#obSkip')).trim() === 'Continue');
      chk('…the link box is still usable',
          await pg.$eval('#obUrl', e => getComputedStyle(e).display !== 'none' && !e.disabled));
      // it stays: the old code removed it 700 ms after the sync resolved
      await pg.waitForTimeout(2500);
      chk('…and it is still there 2.5 s later (the 700 ms auto-dismiss is gone)', await openCard(pg));

      await pg.fill('#obUrl', 'https://lpubelts.com/#/profile/' + OTHER);
      await pg.click('#obGo');
      await pg.waitForFunction(() => !document.getElementById('onboard').classList.contains('open'),
                               null, { timeout: 30000 });
      const st = await storedProf(pg);
      chk('typing a different profile is what gets saved', st && st.uid === OTHER, st);
      chk('…marked as this phone\'s own choice, so the PC cannot take it back',
          !!(st && st.mine), st);
      await pg.reload(); await pg.waitForTimeout(2500);
      const st2 = await storedProf(pg);
      chk('…and it survives the next launch', st2 && st2.uid === OTHER, st2);
      chk('…with no card, because this phone has a profile now', !(await openCard(pg)));
      chk('no page errors', errs.length === 0, errs);
      await ctx.close();
    }

    console.log('== ' + label + ': "Clear local data" leaves a usable card');
    {
      const { ctx, pg, errs } = await fresh(dev);
      await adopted(pg);
      await pg.click('#obSkip');                       // keep the PC's profile
      chk('Continue closes the card', !(await openCard(pg)));
      await pg.click('nav button[data-v="collection"]');
      await pg.waitForSelector('#profileBody', { timeout: 15000 });
      chk('…and the way back to the box is a real tap target, not 12.5px of link',
          await pg.$eval('#profEdit', e => parseFloat(getComputedStyle(e).fontSize) >= 13
                                        && parseFloat(getComputedStyle(e).paddingTop) >= 5)
              .catch(() => false));

      await pg.click('#wipeBtn');
      await pg.waitForSelector('#onboard.open', { timeout: 20000 });
      chk('the wipe reopens the card even though Skip had been tapped', true);
      const m = await pg.textContent('#obMsg');
      chk('…and it says the phone was cleared', /was cleared/.test(m) || /Loaded the profile/.test(m), m);
      await adopted(pg);
      await pg.waitForTimeout(2000);
      chk('…and it does NOT close itself when the PC re-pairs from the #t= in the address',
          await openCard(pg));
      await pg.fill('#obUrl', 'https://lpubelts.com/#/profile/' + OTHER);
      await pg.click('#obGo');
      await pg.waitForFunction(() => !document.getElementById('onboard').classList.contains('open'),
                               null, { timeout: 30000 });
      const st = await storedProf(pg);
      chk('…so a profile entered after a wipe is the one kept', st && st.uid === OTHER, st);
      chk('the restart flag is one-shot (it does not haunt later launches)',
          (await pg.evaluate(() => localStorage.getItem('lhc_obfresh'))) === null);
      await pg.reload(); await pg.waitForTimeout(2500);
      chk('…proved by the next launch showing no card', !(await openCard(pg)));
      chk('no page errors', errs.length === 0, errs);
      await ctx.close();
    }
  }

  // The desktop serves one copy and GitHub Pages the other; they must match.
  const served = fs.readFileSync(path.join(REPO, 'lockhunter_phone.html'), 'utf8');
  const src = fs.readFileSync(path.join(REPO, 'phonepage', 'index.html'), 'utf8');
  chk('both copies of the phone page still agree', served === src);

  await b.close(); srv.close();
  console.log(`\nRESULT: ${P} passed, ${F} failed`);
  process.exit(F ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
