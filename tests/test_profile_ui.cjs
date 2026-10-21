// v1.8.4: "enter profile" on both copies of the phone page, and the profile
// box that used to disappear. Drives the REAL page in Chromium.
//   LH_PAGE=<path>  run against another build (negative controls)
const { chromium } = require('./_playwright.cjs').need();
const http = require('http');
const fs = require('fs');
const path = require('path');
// Resolve everything from the repo, not from one machine. __dirname is
// tests/, so REPO is its parent.
const REPO = path.resolve(__dirname, '..');
const PAGE_SRC = path.join(REPO, 'phonepage', 'index.html');
const PAGE_SERVED = path.join(REPO, 'lockhunter_phone.html');

const PAGE_PATH = process.env.LH_PAGE || PAGE_SRC;
const PAGE = fs.readFileSync(PAGE_PATH, 'utf8');
const TOK = 'pctoken0001';
const UID = 'TESTUID_ferf_0001';
const LINK = 'https://lpubelts.com/#/profile/' + UID + '?collection=Any';

// ---- a scripted PC (only used for the LAN-copy checks) ----------------
const S = { pcUp: true, collection: { ok: true, own: ['p1', 'p2', 'p3'], wish: ['p4'], url: LINK },
            helloProfile: { url: LINK, uid: UID } };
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
  if (!S.pcUp) { res.destroy(); return; }
  if (u.pathname.startsWith('/api/') && (req.headers['x-lh-token'] || '') !== TOK)
    return json(res, 401, { ok: false });
  if (u.pathname === '/api/hello') return json(res, 200, { ok: true, version: '7.0.3', profile: S.helloProfile });
  if (u.pathname === '/api/priority' || u.pathname === '/api/wishlist') return json(res, 200, { ok: true, locks: [] });
  if (u.pathname === '/api/collection') return json(res, 200, S.collection);
  if (u.pathname === '/api/compare') {
    PCREAD.hits++;
    const asked = u.searchParams.get('uid') || '';
    PCREAD.fresh.push(u.searchParams.get('fresh') === '1');
    if (PCREAD.mode === 'missing') { res.writeHead(404); return res.end('no'); }
    if (PCREAD.mode === 'busy' && PCREAD.hits < 2) return json(res, 409, { ok: false, kind: 'busy', error: 'busy' });
    if (PCREAD.mode === 'alwaysbusy') return json(res, 409, { ok: false, kind: 'busy', error: 'busy' });
    if (PCREAD.mode === 'refused')
      return json(res, 502, { ok: false, kind: 'answered',
                              error: 'LPU has no profile with that id — check the profile link' });
    if (PCREAD.mode === 'tokenrot')   // the real ProfileKeyRejected text: 300 chars
      return json(res, 502, { ok: false, kind: 'answered',
        error: "LPU's profile service refused this request (HTTP 403). If it happens for every "
             + "profile, Lock Hunter's access to the service has changed — please check for a "
             + "newer Lock Hunter (status bar → Check for updates); if only for this one profile, "
             + "that member's collection isn't available through the service." });
    if (PCREAD.mode === 'badpair')    // the phone's pairing code, not LPU
      return json(res, 401, { ok: false });
    if (PCREAD.mode === 'wanfail')           // the PC is fine, its internet is not
      return json(res, 502, { ok: false, kind: 'unreachable',
                              error: "this PC couldn't reach LPU's profile service — check the PC is online" });
    if (PCREAD.mode === 'oldwanfail')        // an older PC: no kind, known prefix
      return json(res, 502, { ok: false,
                              error: "couldn't reach the LPU profile service (HTTPSConnectionPool(host='explore.lpubelts.com', port=443): Max retries exceeded with url: /API/profile/?token=cdfac03d&id=" + asked + " (Caused by NewConnectionError(...getaddrinfo failed)))" });
    if (PCREAD.mode === 'down') { res.destroy(); return; }
    if (PCREAD.mode === 'empty') return json(res, 200, { ok: true, own: [], wish: [], asked });
    if (PCREAD.mode === 'stale') return json(res, 200, { ok: true, own: PCREAD.stale, wish: [], asked });
    return json(res, 200, { ok: true, own: PCREAD.own, wish: PCREAD.wish, asked });
  }
  res.writeHead(404); res.end('no');
});

// ---- the PC's /api/compare (it reads LPU for the phone) ---------------
const PCREAD = { mode: 'ok', hits: 0, fresh: [], own: ['pc1', 'pc2', 'pc3', 'pc4'],
                 wish: ['pcw'], stale: ['old1'] };

// ---- LPU's profile service, scripted ---------------------------------
const LPU = { mode: 'ok', hits: 0, own: ['a1', 'b2', 'c3'], wish: ['w1'] };
function lpuRoute(target) {
  // v8.0.4/v8.0.6: LPU's user API — uid in the PATH, no token, {data:{collections}}
  // shape, HTTP status codes for errors. v8.0.6: the page tries the new host
  // (api.lpubelts.com/api/v1/) first, then the old explore host; this route
  // matches both (same /api/v1/ tail). /stats/ (owner counts) is benign here.
  const ok = (r, cols, uid) => r.fulfill({ status: 200, contentType: 'application/json',
    headers: { 'access-control-allow-origin': '*' },
    body: JSON.stringify({ metadata: {}, data: { userId: uid, collections: cols } }) });
  return target.route(/lpubelts\.com\/(?:api|services\/api)\/v1\//, route => {
    const u = route.request().url();
    if (u.includes('/stats/'))
      return route.fulfill({ status: 200, contentType: 'application/json',
        headers: { 'access-control-allow-origin': '*' }, body: '{"data":{"locks":[]}}' });
    LPU.hits++;
    const asked = decodeURIComponent(u.split('/').pop());       // uid is the path tail now
    if (LPU.mode === 'blocked') return route.abort();          // a network/CORS refusal
    if (LPU.mode === '418')                                     // no such member -> HTTP 404
      return route.fulfill({ status: 404, headers: { 'access-control-allow-origin': '*' }, body: '{"error":"not found"}' });
    if (LPU.mode === '429')
      return route.fulfill({ status: 429, headers: { 'access-control-allow-origin': '*' }, body: '' });
    if (LPU.mode === 'stallbody')
      return route.fulfill({ status: 200, contentType: 'application/json',
        headers: { 'access-control-allow-origin': '*', 'content-length': '5000' },
        body: '{"data":{"userId":"' + UID + '","collections":{"own":["a1"' });
    if (LPU.mode === 'wrongmember')
      return ok(route, { own: ['x1'], wishlist: [] }, 'SOMEONE_ELSE_9999');
    if (LPU.mode === 'anyuid')            // echoes whatever id was asked for
      return ok(route, { own: ['o1', 'o2'], wishlist: [] }, asked);
    if (LPU.mode === 'empty')
      return ok(route, { own: [], wishlist: [] }, UID);
    return ok(route, { own: LPU.own, wishlist: LPU.wish }, UID);
  });
}
const feedRoute = (target) => target.route(/raw\.githubusercontent\.com|data\.lpulocks\.com/, r =>
  r.fulfill({ status: 200, contentType: 'application/json',
              headers: { 'access-control-allow-origin': '*' }, body: '{"locks":[]}' }));
// v8.0.4: the profile box now resolves a typed NAME through the leaderboard
// feed (same resolver Compare uses). A pasted link/id never touches it, but a
// secret pasted into the box would — as a LOCAL map-key lookup only, never sent
// — so it must be mocked here or the lookup hits the real (blocked) network.
const lbRoute = (target) => target.route(/(?:assets|explore)\.lpubelts\.com\/data\/leaderboardData\.json/, r =>
  r.fulfill({ status: 200, contentType: 'application/json',
              headers: { 'access-control-allow-origin': '*' },
              body: JSON.stringify({ data: [
                { displayName: 'Ferf', id: UID, recordedLocks: 42 },
                { displayName: 'Sidepicks', id: 'pzSak8xusHdeNlD0JmTru5kMrww2', recordedLocks: 359 }
              ] }) }));

let P = 0, F = 0;
const chk = (n, ok, x) => { ok ? P++ : F++; console.log((ok ? '  ok  ' : '  FAIL ') + n + (x !== undefined ? '   ' + JSON.stringify(x).slice(0, 200) : '')); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const PORT = srv.address().port;
  // the web copy is decided by location.protocol !== "http:" — serve it from a file
  const FILE = path.join(require('os').tmpdir(), '_webcopy_' + PORT + '.html');
  fs.writeFileSync(FILE, PAGE);

  const b = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });
  const errs = [];

  const openPage = async (kind) => {
    const ctx = await b.newContext();
    const pg = await ctx.newPage();
    pg.on('pageerror', e => errs.push(kind + ': ' + e));
    await lpuRoute(pg); await feedRoute(pg); await lbRoute(pg);
    await pg.goto(kind === 'web' ? 'file://' + FILE : `http://127.0.0.1:${PORT}/#t=${TOK}`);
    await pg.waitForSelector('#onboard', { timeout: 15000 });
    return { ctx, pg };
  };
  // v1.9.0: when the PC already supplies a profile the card reports it and
// hides the box behind "use a different profile". Every test that TYPES a
// link has to take that step too - it is what a real user does. Anything
// checking that the box is REACHABLE still asserts on #profEdit itself.
async function openBox(pg){
  if (await pg.$('#profUrl')) return true;
  const ed = await pg.$('#profEdit');
  if (!ed) return false;
  await ed.click();
  await pg.waitForSelector('#profUrl', {timeout: 5000});
  return true;
}
const toCollection = async (pg) => {
    try { await pg.click('#obSkip', { timeout: 3000 }); } catch (e) {}
    await pg.click('nav button[data-v="collection"]');
    await pg.waitForSelector('#profileBody', { timeout: 10000 });
  };

  // =====================================================================
  console.log('== the hosted copy asks for a profile, not for a PC');
  {
    const { ctx, pg } = await openPage('web');
    chk('it is really the web copy (no PC)', await pg.evaluate(() => location.protocol !== 'http:'));
    const ob = await pg.textContent('#onboard .card');
    chk('the first-run card asks for the lpubelts profile link',
        /profile link/.test(ob) && !/can't sync/.test(ob) && !/nothing more/.test(ob), ob.slice(0, 130));
    chk('…and its input and button are usable',
        (await pg.$eval('#obUrl', e => getComputedStyle(e).display)) !== 'none'
        && (await pg.$eval('#obGo', e => getComputedStyle(e).display)) !== 'none');
    await pg.fill('#obUrl', LINK);
    await pg.click('#obGo');
    await pg.waitForFunction(() => /Synced|failed|profile link/.test(document.getElementById('obMsg').textContent), null, { timeout: 25000 });
    const m = await pg.textContent('#obMsg');
    chk('pasting the link loads the collection with no PC anywhere',
        /Synced from LPU: 3 owned, 1 wishlist/.test(m), m);
    const stored = await pg.evaluate(() => ({
      own: JSON.parse(localStorage.getItem('lhc_own') || '[]'),
      prof: JSON.parse(localStorage.getItem('lhc_profile') || 'null') }));
    chk('…and it is saved on the phone', stored.own.length === 3 && stored.prof && stored.prof.uid === UID, stored.prof);
    await toCollection(pg);
    chk('the Collection card shows the link box AFTER a sync (the bug Ferf hit)',
        (await pg.$('#profUrl')) !== null);
    chk('…prefilled with the link in use', (await pg.$eval('#profUrl', e => e.value)) === LINK);
    chk('…with an Update button, not a dead end', /Update profile/.test(await pg.textContent('#profGo')));
    await ctx.close();
  }

  // =====================================================================
  console.log('== leaving the page to fetch the link and coming back');
  {
    const { ctx, pg } = await openPage('web');
    await toCollection(pg);
    chk('box present before anything is entered', (await pg.$('#profUrl')) !== null);
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    await pg.goto('about:blank');                                  // off to lpubelts.com…
    await pg.goto('file://' + FILE);                               // …and back
    await pg.waitForSelector('#profileBody', { state: 'attached', timeout: 15000 });
    await toCollection(pg);
    chk('the box is STILL there after navigating away and back', (await pg.$('#profUrl')) !== null);
    chk('…and still holds the link', (await pg.$eval('#profUrl', e => e.value)) === LINK);
    chk('…and a second sync works from it', await (async () => {
      await pg.click('#profGo');
      await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
      return /Synced from LPU/.test(await pg.textContent('#profMsg'));
    })(), await pg.textContent('#profMsg'));
    await ctx.close();
  }

  // =====================================================================
  console.log('== what LPU says, the page says');
  {
    const { ctx, pg } = await openPage('web');
    await toCollection(pg);
    const say = async (link) => {
      await openBox(pg);
      await pg.fill('#profUrl', link);
      await pg.click('#profGo');
      await pg.waitForFunction(() => { const t = document.getElementById('profMsg').textContent;
        return /Synced|failed|profile link/.test(t); }, null, { timeout: 25000 });
      return pg.textContent('#profMsg');
    };
    chk('a link with no /profile/<id> asks for a proper one', /profile link/.test(await say('https://lpubelts.com/')), await pg.textContent('#profMsg'));
    chk('empty box, no PC: same', /profile link/.test(await say('')));
    LPU.mode = '418';
    chk('418 -> "LPU has no profile with that id"', /no profile with that id/.test(await say(LINK)), await pg.textContent('#profMsg'));
    LPU.mode = '429';
    chk('429 -> rate-limited, try again shortly', /rate-limiting/.test(await say(LINK)), await pg.textContent('#profMsg'));
    LPU.mode = 'empty';
    const e = await say(LINK);
    chk('an empty collection is saved, not an error', /Synced from LPU/.test(e) && /no owned or wishlist locks/.test(e), e);
    LPU.mode = 'blocked';
    const bl = await say(LINK);
    chk('a browser-blocked call says so in words, with no PC to fall back to',
        /Sync failed/.test(bl) && /couldn't reach LPU's profile service/.test(bl)
        && !/failed to fetch/i.test(bl), bl);
    LPU.mode = 'ok';
    chk('…and it recovers on the next tap', /Synced from LPU: 3 owned/.test(await say(LINK)), await pg.textContent('#profMsg'));
    await ctx.close();
  }

  // =====================================================================
  console.log('== the PC-served copy: the PC reads, the phone falls back');
  {
    LPU.mode = 'ok'; S.pcUp = true; PCREAD.mode = 'ok'; PCREAD.hits = 0;
    const { ctx, pg } = await openPage('lan');
    await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length > 0, null, { timeout: 30000 });
    const auto = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_own') || '[]'));
    chk('connecting auto-syncs, through the PC, using the link the PC has',
        auto.length === 4 && auto.indexOf('pc1') >= 0 && PCREAD.hits > 0, { auto, hits: PCREAD.hits });
    await toCollection(pg);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    chk('an explicit Update goes through the PC too',
        /Synced from your PC: 4 owned, 1 wishlist/.test(await pg.textContent('#profMsg')),
        await pg.textContent('#profMsg'));
    // v8.0.4: on the PC-served copy a typed NAME resolves client-side (the
    // leaderboard), then the PC reads the RESOLVED uid — same two-step Compare
    // uses in LAN mode. Proves the phone-link surface, not just the hosted one.
    PCREAD.hits = 0;
    await openBox(pg);
    await pg.fill('#profUrl', 'Ferf');
    await pg.evaluate(() => { const m = document.getElementById('profMsg'); if (m) { m.textContent = ''; m.className = 'msg'; } });
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed|profile link/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    chk('a typed NAME on the PC-served copy resolves, and the PC reads that uid',
        /Synced from your PC: 4 owned, 1 wishlist/.test(await pg.textContent('#profMsg')) && PCREAD.hits > 0,
        { msg: await pg.textContent('#profMsg'), hits: PCREAD.hits });
    const lanByName = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile') || 'null'));
    chk('…and stores the canonical link for the resolved uid, not the name "Ferf"',
        lanByName && lanByName.url === 'https://lpubelts.com/#/profile/' + UID
        && lanByName.uid === UID && lanByName.mine === true, lanByName);
    S.pcUp = false; LPU.mode = 'ok';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    chk('with the PC switched off entirely, it reads LPU directly',
        /Synced from LPU: 3 owned, 1 wishlist/.test(await pg.textContent('#profMsg')),
        await pg.textContent('#profMsg'));
    S.pcUp = true;
    await ctx.close();
  }

  // =====================================================================
  console.log('== one member\'s locks are never saved under another member');
  {
    const OTHER = 'OTHERUID_bob_00002';
    const OTHER_LINK = 'https://lpubelts.com/#/profile/' + OTHER + '?name=Bob';
    // an older Lock Hunter with no /api/compare, so the phone reads LPU itself
    // — these are the DIRECT path's guardrails
    LPU.mode = 'ok'; S.pcUp = true; PCREAD.mode = 'missing';
    const { ctx, pg } = await openPage('lan');
    await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length > 0, null, { timeout: 30000 });
    await toCollection(pg);
    const before = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));

    // (a) LPU says "that's a different member" — the PC must NOT stand in
    LPU.mode = 'wrongmember';
    await openBox(pg);
    await pg.fill('#profUrl', OTHER_LINK);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    let m = await pg.textContent('#profMsg');
    let after = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    chk('a member mismatch is refused, not papered over with the PC\'s collection',
        /Sync failed/.test(m) && /different member/.test(m), m);
    chk('…and nothing stored changed', JSON.stringify(after) === JSON.stringify(before), { before, after });

    // (b) LPU says "no such profile" — likewise
    LPU.mode = '418';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    m = await pg.textContent('#profMsg');
    after = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    chk('a mistyped id is refused, not papered over either',
        /Sync failed/.test(m) && /no profile with that id/.test(m), m);
    chk('…and nothing stored changed', JSON.stringify(after) === JSON.stringify(before), after);

    // (c) LPU unreachable AND the PC holds someone else — still refused
    LPU.mode = 'blocked';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    m = await pg.textContent('#profMsg');
    after = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    chk('LPU unreachable + the PC holds a DIFFERENT member -> refused, not substituted',
        /Sync failed/.test(m) && /couldn't reach LPU/.test(m), m);
    chk('…and nothing stored changed', JSON.stringify(after) === JSON.stringify(before), after);
    LPU.mode = 'ok'; PCREAD.mode = 'ok';
    await ctx.close();
  }

  // =====================================================================
  console.log('== the phone keeps the profile IT chose');
  {
    const OTHER = 'OTHERUID_bob_00002';
    const OTHER_LINK = 'https://lpubelts.com/#/profile/' + OTHER + '?name=Bob';
    LPU.mode = 'anyuid'; S.pcUp = true; PCREAD.mode = 'ok';
    const { ctx, pg } = await openPage('lan');
    await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length > 0, null, { timeout: 30000 });
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', OTHER_LINK);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    const chosen = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    chk('a profile chosen on the phone is stored', chosen.uid === OTHER, chosen);
    await pg.reload();
    await pg.waitForSelector('#profileBody', { state: 'attached', timeout: 15000 });
    await sleep(3000);                            // let the boot hello auto-sync run
    const afterBoot = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    chk('…and the PC\'s own link does NOT replace it on the next connect',
        afterBoot.uid === OTHER, afterBoot);
    await ctx.close();
  }

  // =====================================================================
  console.log('== a quiet background sync never wipes a saved collection');
  {
    LPU.mode = 'ok'; S.pcUp = true; PCREAD.mode = 'ok';
    const { ctx, pg } = await openPage('lan');
    await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length > 0, null, { timeout: 30000 });
    LPU.mode = 'empty'; PCREAD.mode = 'empty';    // empty by either route
    await pg.reload();                            // boot hello -> silent auto-sync
    await pg.waitForSelector('#profileBody', { state: 'attached', timeout: 15000 });
    await sleep(4000);
    const kept = await pg.evaluate(() => ({ own: JSON.parse(localStorage.getItem('lhc_own') || '[]'),
                                            prof: JSON.parse(localStorage.getItem('lhc_profile')) }));
    chk('an empty answer on the unattended sync keeps the saved lists',
        kept.own.length === 4 && kept.prof.ownN === 4, kept);
    await toCollection(pg);
    await pg.click('#profGo');                    // explicit tap: empty IS applied
    await pg.waitForFunction(() => /Synced/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    const applied = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_own') || '[]'));
    chk('…but an explicit Update does apply it (the profile really is empty now)',
        applied.length === 0, applied);
    LPU.mode = 'ok'; PCREAD.mode = 'ok';
    await ctx.close();
  }

  // =====================================================================
  console.log('== a background redraw must not eat what is being typed');
  {
    const { ctx, pg } = await openPage('web');
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', 'https://lpubelts.com/#/profile/HALFTYPED_000');
    await pg.evaluate(() => { if (window.__lh_redraw) window.__lh_redraw(); });
    const still = await pg.$eval('#profUrl', e => e.value).catch(() => '');
    chk('a renderAll() while typing leaves the box alone',
        still === 'https://lpubelts.com/#/profile/HALFTYPED_000', still);
    await ctx.close();
  }

  // =====================================================================
  console.log('== a response that stops mid-body must not hang the sync');
  {
    LPU.mode = 'stallbody'; S.pcUp = false;
    const { ctx, pg } = await openPage('web');
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    const t0 = Date.now();
    await pg.click('#profGo');
    let ended = false;
    try {
      await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
      ended = true;
    } catch (e) {}
    const took = Date.now() - t0;
    const m = ended ? await pg.textContent('#profMsg') : '(still spinning)';
    // route.fulfill cannot hold a body open, so this exercises the TRUNCATED
    // body: it must end quickly and say what happened. The mid-stream stall
    // (headers, then silence) is bounded by the same AbortController, which
    // is now cleared only AFTER the body read — asserted in test_profile_page.py.
    chk('a truncated body ends the sync quickly instead of spinning', ended && took < 35000, { took, m });
    chk('…and says what was wrong with it',
        ended && /didn't return JSON|couldn't reach LPU's profile service/.test(m), m);
    LPU.mode = 'ok'; S.pcUp = true;
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5: the PC does the LPU read when it can (browsers cannot)');
  {
    LPU.mode = 'blocked'; S.pcUp = true; PCREAD.mode = 'ok'; PCREAD.hits = 0;
    const { ctx, pg } = await openPage('lan');
    await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length > 0, null, { timeout: 30000 });
    const auto = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_own') || '[]'));
    chk('a phone that cannot reach LPU still syncs, through the PC',
        auto.length === 4 && auto.indexOf('pc1') >= 0, auto);
    chk('…and it asked the PC for the uid from the link, not for the PC\'s own collection',
        PCREAD.hits > 0, { hits: PCREAD.hits });
    await toCollection(pg);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced from your PC/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    chk('an explicit Update says the PC read it', true);

    // the PC is asked for the member the USER typed
    const OTHER = 'OTHERUID_bob_00002';
    await openBox(pg);
    await pg.fill('#profUrl', 'https://lpubelts.com/#/profile/' + OTHER);
    const before = PCREAD.hits;
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    const stored = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    chk('a different link is read as that member, through the PC',
        PCREAD.hits > before && stored.uid === OTHER, { hits: PCREAD.hits, stored });

    // the PC busy with a compare: retried, not failed
    PCREAD.mode = 'busy'; PCREAD.hits = 0;
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    chk('a PC mid-compare is waited out, not reported as a failure',
        /Synced from your PC/.test(await pg.textContent('#profMsg')), await pg.textContent('#profMsg'));

    // LPU says no THROUGH the PC: an answer, so no browser retry, nothing stored
    PCREAD.mode = 'refused';
    const keep = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    const m2 = await pg.textContent('#profMsg');
    const after2 = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile')));
    chk('LPU refusing through the PC is reported as LPU said it',
        /Sync failed/.test(m2) && /no profile with that id/.test(m2), m2);
    chk('…and nothing stored changed', JSON.stringify(after2) === JSON.stringify(keep), after2);

    // an older Lock Hunter with no such endpoint: falls through to the direct
    // read (anyuid so LPU answers for the member currently in the box)
    PCREAD.mode = 'missing'; LPU.mode = 'anyuid';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    chk('an older PC without the endpoint falls through to the direct read',
        /Synced from LPU/.test(await pg.textContent('#profMsg')), await pg.textContent('#profMsg'));
    PCREAD.mode = 'ok'; LPU.mode = 'ok';
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5: with no PC, the message names the real cause');
  {
    LPU.mode = 'blocked'; S.pcUp = false;
    const { ctx, pg } = await openPage('web');
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    const m = await pg.textContent('#profMsg');
    chk('the hosted copy with LPU blocked explains it and points at the PC',
        /Sync failed/.test(m) && /couldn't reach LPU|not allowed to read it/.test(m), m);
    LPU.mode = 'ok'; S.pcUp = true;
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5b: the PC not reaching LPU is a ROUTE failure, not a verdict');
  {
    LPU.mode = 'ok'; S.pcUp = true; PCREAD.mode = 'wanfail'; PCREAD.hits = 0;
    const { ctx, pg } = await openPage('lan');
    await sleep(3000);
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    let m = await pg.textContent('#profMsg');
    chk("the PC's own internet being down does not stop the other routes",
        /Synced from LPU: 3 owned, 1 wishlist/.test(m), m);
    // an OLDER PC sends no kind — the known prefix must be recognised, and its
    // wall of Python internals (token + member id) must never reach the screen
    PCREAD.mode = 'oldwanfail';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    m = await pg.textContent('#profMsg');
    chk('an older PC saying the same thing is recognised too', /Synced from LPU/.test(m), m);
    chk('…and its raw Python error never reaches the screen',
        !/HTTPSConnectionPool|cdfac03d|getaddrinfo/.test(m) && m.length < 200, m.slice(0, 120));
    // with LPU blocked too, it falls all the way to the PC's saved collection
    PCREAD.mode = 'wanfail'; LPU.mode = 'blocked';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 60000 });
    m = await pg.textContent('#profMsg');
    chk('…and with LPU blocked as well it still finds the saved collection',
        /Synced from your PC: 3 owned, 1 wishlist/.test(m), m);
    // an LPU VERDICT relayed by the PC still stops everything
    PCREAD.mode = 'refused'; LPU.mode = 'ok';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    m = await pg.textContent('#profMsg');
    chk('an LPU verdict relayed by the PC is still final',
        /Sync failed/.test(m) && /no profile with that id/.test(m), m);
    PCREAD.mode = 'ok'; LPU.mode = 'ok';
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5b: an explicit Update is never served from a cache');
  {
    LPU.mode = 'ok'; S.pcUp = true; PCREAD.mode = 'ok'; PCREAD.hits = 0; PCREAD.fresh = [];
    const { ctx, pg } = await openPage('lan');
    await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length > 0, null, { timeout: 30000 });
    const bootFresh = PCREAD.fresh.slice();
    await toCollection(pg);
    PCREAD.fresh = [];
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced/.test(document.getElementById('profMsg').textContent), null, { timeout: 30000 });
    chk('an explicit Update asks the PC to skip its ten-minute cache',
        PCREAD.fresh.length > 0 && PCREAD.fresh.every(Boolean), PCREAD.fresh);
    chk('…while the quiet boot sync may use it', bootFresh.length > 0 && !bootFresh[0], bootFresh);
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5b: a PC that was asleep is woken before it is written off');
  {
    LPU.mode = 'ok'; PCREAD.mode = 'ok'; PCREAD.hits = 0; S.pcUp = false;
    const { ctx, pg } = await openPage('lan');
    await sleep(2500);                              // boot with the PC down
    await toCollection(pg);
    S.pcUp = true;                                  // …and it wakes up
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    const before = PCREAD.hits;
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    const m = await pg.textContent('#profMsg');
    chk('tapping Update reconnects and uses the PC, as the banner promises',
        PCREAD.hits > before && /Synced from your PC/.test(m), { hits: PCREAD.hits, m });
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5b: a PC busy with a Compare is waited out, both ways');
  {
    LPU.mode = 'blocked'; S.pcUp = true; PCREAD.mode = 'alwaysbusy'; PCREAD.hits = 0;
    const { ctx, pg } = await openPage('lan');
    await sleep(2500);
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    const t0 = Date.now();
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 60000 });
    const waited = Date.now() - t0;
    chk('a permanently busy PC is retried several times before giving up',
        PCREAD.hits >= 4 && waited > 8000, { hits: PCREAD.hits, waited });
    chk('…and it then falls through rather than failing',
        /Synced from your PC: 3 owned/.test(await pg.textContent('#profMsg')),
        await pg.textContent('#profMsg'));
    PCREAD.mode = 'ok'; LPU.mode = 'ok';
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5c: the message the user can act on is not truncated away');
  {
    LPU.mode = 'ok'; S.pcUp = true; PCREAD.mode = 'tokenrot'; PCREAD.hits = 0;
    const { ctx, pg } = await openPage('lan');
    await sleep(3000);
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    const m = await pg.textContent('#profMsg');
    chk('a revoked app token tells the user to update Lock Hunter',
        /check for a newer Lock Hunter/.test(m) && m.length > 200, { len: m.length, m: m.slice(0, 90) });
    // 401 is about the PAIRING code, not LPU — it must not end the sync
    PCREAD.mode = 'badpair'; LPU.mode = 'anyuid';
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    chk('a 401 from the PC falls through instead of being read as an LPU verdict',
        /Synced from LPU/.test(await pg.textContent('#profMsg')), await pg.textContent('#profMsg'));
    PCREAD.mode = 'ok'; LPU.mode = 'ok';
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.8.5c: waking a sleeping PC is not a silent wait');
  {
    LPU.mode = 'ok'; PCREAD.mode = 'ok'; S.pcUp = false;
    const { ctx, pg } = await openPage('lan');
    await sleep(2500);
    await toCollection(pg);
    await openBox(pg);
    await pg.fill('#profUrl', LINK);
    S.pcUp = true;
    // record every message the line takes — a fast mock can finish inside a
    // poll interval, so sampling would miss the intermediate states
    await pg.evaluate(() => {
      window.__msgs = [];
      const el = document.getElementById('profMsg');
      new MutationObserver(() => window.__msgs.push(el.textContent)).observe(
        el, { childList: true, characterData: true, subtree: true });
    });
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 40000 });
    const seq = await pg.evaluate(() => window.__msgs);
    chk('the wait says what it is doing before it says "Synced"',
        seq.some(s => /Waking your PC|Asking your PC|Reading your collection/.test(s)), seq);
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.9.0: the card does not ASK when the PC has already answered');
  {
    LPU.mode = 'ok'; PCREAD.mode = 'ok'; PCREAD.hits = 0;
    S.pcUp = true; S.helloProfile = { url: LINK, uid: UID };
    const { ctx, pg } = await openPage('lan');
    await pg.waitForFunction(() => JSON.parse(localStorage.getItem('lhc_own') || '[]').length > 0, null, { timeout: 30000 });
    await toCollection(pg);
    const body = await pg.textContent('#profileBody');
    chk('no box: the PC supplied the profile, so there is nothing to ask',
        (await pg.$('#profUrl')) === null, body.slice(0, 140));
    chk('…the card says WHOSE profile it is using', /Using the profile Lock Hunter has on your PC/.test(body)
        && body.includes(UID), body.slice(0, 160));
    chk('…the button offers a refresh, not a first load',
        /Refresh from PC/.test(await pg.textContent('#profGo')));
    chk('…and the way back to the box is on screen (Ferf: never a dead end)',
        (await pg.$('#profEdit')) !== null);

    // Ferf's original bug, on the copy he actually hit it on
    await pg.goto('about:blank');
    await pg.goto(`http://127.0.0.1:${PORT}/#t=${TOK}`);
    await pg.waitForSelector('#profileBody', { state: 'attached', timeout: 15000 });
    await toCollection(pg);
    chk('after navigating away and back, the profile is still reachable',
        (await pg.$('#profUrl')) !== null || (await pg.$('#profEdit')) !== null);

    // the reveal actually reveals, prefilled
    chk('tapping "use a different profile" opens the box', await openBox(pg));
    chk('…prefilled with the link in use', (await pg.$eval('#profUrl', e => e.value)) === LINK);

    // a background redraw must not slam it shut mid-edit
    await pg.fill('#profUrl', 'https://lpubelts.com/#/profile/HALFTYPED_9999');
    await pg.evaluate(() => window.__lh_redraw && window.__lh_redraw());
    chk('a background redraw keeps the box AND the half-typed text',
        (await pg.$eval('#profUrl', e => e.value).catch(() => '')) === 'https://lpubelts.com/#/profile/HALFTYPED_9999');

    // point this phone at a different member -> override state
    const OTHER = 'OTHERUID_bob_00002';
    LPU.mode = 'ok';
    await pg.fill('#profUrl', 'https://lpubelts.com/#/profile/' + OTHER);
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    const ovr = await pg.textContent('#profileBody');
    chk('an override says so, naming both ids', /This phone is set to its own profile/.test(ovr)
        && ovr.includes(OTHER) && ovr.includes(UID), ovr.slice(0, 180));
    chk('…and offers a way back to the PC\'s profile', (await pg.$('#profPc')) !== null);
    chk('…and keeps the box, because this phone is the one deciding now',
        (await pg.$('#profUrl')) !== null);

    // and back again
    await pg.click('#profPc');
    await pg.waitForFunction(() => /Synced/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    const back = await pg.textContent('#profileBody');
    chk('"use my PC\'s profile" restores it', /Using the profile Lock Hunter has on your PC/.test(back)
        && back.includes(UID), back.slice(0, 160));
    chk('…and the box tucks away again once it has worked', (await pg.$('#profUrl')) === null);
    await ctx.close();
  }

  // =====================================================================
  console.log('== v1.9.0: a PC with no profile of its own still has to ask');
  {
    LPU.mode = 'ok'; PCREAD.mode = 'ok';
    S.pcUp = true; S.helloProfile = { url: '', uid: '' };
    S.collection = { ok: true, own: [], wish: [], url: '' };
    const { ctx, pg } = await openPage('lan');
    await toCollection(pg);
    const body = await pg.textContent('#profileBody');
    chk('the box is shown when the PC has nothing to offer', (await pg.$('#profUrl')) !== null, body.slice(0, 140));
    chk('…and it points at the desktop as the better place to set it',
        /no profile link saved/.test(body) && /Settings/.test(body), body.slice(0, 200));
    chk('…with no "use a different profile" link, because the box is already open',
        (await pg.$('#profEdit')) === null);
    await ctx.close();
    S.helloProfile = { url: LINK, uid: UID };
    S.collection = { ok: true, own: ['p1', 'p2', 'p3'], wish: ['p4'], url: LINK };
  }

  // =====================================================================
  console.log('== v7.0.3: the box takes an id or the service URL, not just a link');
  {
    LPU.mode = 'ok'; S.pcUp = false;
    const { ctx, pg } = await openPage('web');
    await toCollection(pg);
    // v7.0.3 bounds the BARE form to Firebase-uid shape (24-36 alphanumeric),
    // so that an API key / password / pairing code pasted into the wrong box
    // is not forwarded to a service that logs every request. The suite's
    // TESTUID_ferf_0001 is not id-shaped, so use a realistic one here and let
    // the mock echo whichever id was asked for.
    const REAL_UID = 'S131zvhcryUvHckhdkVboIDRQnF3';
    LPU.mode = 'anyuid';
    for (const [what, typed, want] of [
        ['the bare member id', REAL_UID, REAL_UID],
        ['the profile service URL',
         'https://explore.lpubelts.com/API/profile/?token=cdfac03d&id=' + REAL_UID, REAL_UID],
        ['a link, still', 'https://lpubelts.com/#/profile/' + UID + '?name=Ferf', UID]]) {
      await pg.evaluate(() => { localStorage.removeItem('lhc_profile'); });
      await openBox(pg);
      await pg.fill('#profUrl', typed);
      await pg.click('#profGo');
      await pg.waitForFunction(() => /Synced|failed|profile link/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
      const m = await pg.textContent('#profMsg');
      chk(what + ' loads the collection', /Synced from LPU: 2 owned/.test(m), m);
      const saved = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile') || 'null'));
      chk('…and is stored as a real lpubelts link, not as typed',
          saved && saved.url === (/^https:\/\/lpubelts\.com/.test(typed)
            ? typed : 'https://lpubelts.com/#/profile/' + want), { typed, saved });
    }
    // …and the shapes that must NOT be mistaken for a member id
    for (const [what, typed] of [
        ['an API key', 'sk-ant-api03-' + 'x'.repeat(40)],
        ['a GitHub token', 'ghp_' + 'A'.repeat(36)],
        ['a password', 'Tr0ub4dor-and-3xtra'],
        ['a lock name', 'Sargent_and_Greenleaf']]) {
      await openBox(pg);
      await pg.fill('#profUrl', typed);
      // v8.0.4: a NAME now resolves through the leaderboard, so a rejected
      // secret reaches its error one async hop later than before. Clear the
      // previous iteration's message first, or waitForFunction can match the
      // STALE "Synced" from the last good sync still sitting in the box.
      await pg.evaluate(() => { const m = document.getElementById('profMsg'); if (m) { m.textContent = ''; m.className = 'msg'; } });
      await pg.click('#profGo');
      await pg.waitForFunction(() => /Synced|failed|profile link/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
      const _m = await pg.textContent('#profMsg');
      chk(what + ' is not treated as a member id',
          /profile link/.test(_m), _m);
    }
    // v8.0.4: …but a real NAME resolves through the leaderboard, loads, and is
    // stored as the canonical LINK — never the raw name (same rule as an id).
    await openBox(pg);
    await pg.fill('#profUrl', 'Ferf');
    await pg.evaluate(() => { const m = document.getElementById('profMsg'); if (m) { m.textContent = ''; m.className = 'msg'; } });
    await pg.click('#profGo');
    await pg.waitForFunction(() => /Synced|failed|profile link/.test(document.getElementById('profMsg').textContent), null, { timeout: 25000 });
    chk('a collector NAME typed into the OWN profile box loads the collection',
        /Synced from LPU: 2 owned/.test(await pg.textContent('#profMsg')),
        await pg.textContent('#profMsg'));
    const savedByName = await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_profile') || 'null'));
    chk('…and is stored as the canonical link, not the name "Ferf"',
        savedByName && savedByName.url === 'https://lpubelts.com/#/profile/' + UID
        && savedByName.uid === UID, savedByName);
    chk('…and counts as THIS phone’s own choice (mine), so it won’t snap back to the PC',
        savedByName && savedByName.mine === true, savedByName);
    await ctx.close();
    S.pcUp = true;
  }

  chk('no page errors in any of it', errs.length === 0, errs.slice(0, 3));
  console.log(`\nRESULT: ${P} passed, ${F} failed`);
  await b.close(); srv.close();
  try { fs.unlinkSync(FILE); } catch (e) {}
  process.exit(F ? 1 : 0);
})().catch(e => { console.log('HARNESS ERROR', e); process.exit(2); });
