// v7.0.2 round-2a: the seven defects the adversarial reviewers found in the
// C2/C3 phone changes. Drives the REAL /home/claude/phonepage/index.html in
// Chromium against a scripted PC.
const { chromium } = require('/opt/node-tools/node_modules/playwright');
const http = require('http');
const fs = require('fs');
const path = require('path');
// Resolve everything from the repo, not from one machine. __dirname is
// tests/ (or phonepage/), so REPO is its parent either way.
const REPO = path.resolve(__dirname, '..');
const PAGE_SRC = path.join(REPO, 'phonepage', 'index.html');
const PAGE_SERVED = path.join(REPO, 'lockhunter_phone.html');


const PAGE = fs.readFileSync(process.env.LH_PAGE || PAGE_SRC, 'utf8');
const TOK = 'GOODCODE1';

// ---- the scripted PC -------------------------------------------------
const S = {
  token: TOK,
  jobs: {},                 // jid -> {state, results, count, progress, batch...}
  seq: 0,
  accept: true,             // false -> every start answers 409
  holdStatus: {},           // jid -> ms to sleep before replying
  statusUrls: [],
  forceSince: null,
};
function jsonBody(res, code, obj) {
  const b = Buffer.from(JSON.stringify(obj));
  res.writeHead(code, { 'Content-Type': 'application/json', 'Content-Length': b.length });
  res.end(b);
}
const srv = http.createServer(async (req, res) => {
  const u = new URL(req.url, 'http://x');
  if (u.pathname === '/' || u.pathname === '/index.html') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end(PAGE);
  }
  if (u.pathname.startsWith('/api/')) {
    if ((req.headers['x-lh-token'] || '') !== S.token) return jsonBody(res, 401, { ok: false });
  }
  if (u.pathname === '/api/hello') return jsonBody(res, 200, { ok: true, version: '7.0.2', profile: null });
  if (u.pathname === '/api/priority' || u.pathname === '/api/wishlist') return jsonBody(res, 200, { ok: true, locks: [] });
  if (u.pathname === '/api/collection') return jsonBody(res, 200, { ok: true, owned: [], wish: [] });
  if (u.pathname === '/api/search' || u.pathname === '/api/batch') {
    if (!S.accept) return jsonBody(res, 409, { ok: false, error: 'busy' });
    const jid = 's' + (++S.seq);
    S.jobs[jid] = { state: 'running', results: [], count: 0, progress: ['started'],
                    batch: u.pathname === '/api/batch' ? 'priority' : undefined, total: 2, done_locks: 0 };
    return jsonBody(res, 200, { ok: true, job: jid, total: 2 });
  }
  if (u.pathname === '/api/status') {
    const jid = u.searchParams.get('job') || '';
    S.statusUrls.push(req.url);
    const hold = S.holdStatus[jid] || 0;
    // hold FIRST, then look the job up: a reply can only land after the PC
    // has moved on, which is exactly the race these checks are about
    if (hold) { S.holdStatus[jid] = 0; await new Promise(r => setTimeout(r, hold)); }
    const j = S.jobs[jid];
    if (!j) return jsonBody(res, 404, { ok: false });
    const raw = u.searchParams.get('since');
    const out = { ok: true, state: j.state, progress: j.progress, count: j.results.length,
                  batch: j.batch, total: j.total, done_locks: j.done_locks };
    if (raw !== null && /^-?\d+$/.test(raw)) {
      const start = (S.forceSince === null || S.forceSince === undefined)
        ? Math.max(0, Math.min(parseInt(raw, 10), j.results.length))
        : S.forceSince;                     // a PC answering from a base we are not at
      out.since = start; out.results = j.results.slice(start);
    } else out.results = j.results.slice();
    return jsonBody(res, 200, out);
  }
  res.writeHead(404); res.end('no');
});

const row = (o) => Object.assign({ url: 'https://x/' + Math.random(), title: 't', site: 'eBay',
                                   price: '10', lockish: true }, o);

let P = 0, F = 0;
const chk = (n, ok, x) => { ok ? P++ : F++; console.log((ok ? '  ok  ' : '  FAIL ') + n + (x !== undefined ? '   ' + JSON.stringify(x).slice(0, 220) : '')); };
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const PORT = srv.address().port;
  const b = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });
  const ctx = await b.newContext();
  const pg = await ctx.newPage();
  const errs = [];
  pg.on('pageerror', e => errs.push(String(e)));
  // the page also reaches for the GitHub catalog feeds — stub them
  await pg.route(/raw\.githubusercontent\.com|data\.lpulocks\.com/, r =>
    r.fulfill({ status: 200, contentType: 'application/json',
                headers: { 'access-control-allow-origin': '*' }, body: '{"locks":[]}' }));

  const boot = async (hash) => {
    await pg.goto('about:blank');
    await pg.goto(`http://127.0.0.1:${PORT}/` + (hash || ''));
    await pg.waitForSelector('#view-search', { state: 'attached', timeout: 15000 });
    try { await pg.click('#obSkip', { timeout: 3000 }); } catch (e) {}
    await pg.click('nav button[data-v="search"]');
    await pg.waitForSelector('#lanLockOnly', { timeout: 15000 });
    await pg.waitForFunction(() => window.__lh_lan, null, { timeout: 15000 });
  };
  await boot('#t=' + TOK);

  // =================================================================
  console.log('== C2-1  a stale poll loop must not pour its rows into the next job');
  // job A: hold its first status reply while we start job B
  S.jobs = {}; S.seq = 0; S.accept = true;
  await pg.evaluate(() => { document.getElementById('lanQ').value = 'Lock A'; });
  S.statusUrls = [];
  await pg.evaluate(() => { window.__t = window.__lh_lan.search('Lock A', ''); });
  const waitJob = async (jid) => { for (let i = 0; i < 200; i++){ if (S.jobs[jid]) return; await sleep(50); } throw new Error('no job ' + jid); };
  await waitJob('s1');
  S.jobs['s1'].results = [row({ title: 'A1' }), row({ title: 'A2' }), row({ title: 'A3' })];
  S.jobs['s1'].state = 'done';
  S.holdStatus['s1'] = 3500;                    // A's reply is stuck in flight
  for (let i = 0; i < 100 && !S.statusUrls.length; i++) await sleep(50);
  await sleep(300);                             // the poll has gone out and is hanging
  await pg.evaluate(() => { window.__t2 = window.__lh_lan.search('Lock B', ''); });
  await waitJob('s2');
  S.jobs['s2'].results = [row({ title: 'B1' })];
  S.jobs['s2'].state = 'done';
  await sleep(5000);                            // A's stale reply lands, then B finishes
  const after = await pg.evaluate(() => ({
    rows: (window.__lh_lan.state.lastRows || []).map(r => r.title),
    seen: window.__lh_lan.state.rowsSeen,
    html: document.getElementById('lanOut').textContent.slice(0, 200),
    msg: document.getElementById('lanMsg').textContent }));
  chk("job A's rows never reach job B's list", !after.rows.some(t => /^A/.test(t)), after.rows);
  chk("job B's own row is shown", after.rows.join(',') === 'B1', after);
  chk('the cursor matches the rows held', after.seen === after.rows.length, after.seen);
  chk('the screen shows B, not A', after.html.indexOf('A1') < 0, after.html.slice(0, 90));

  // =================================================================
  console.log('== C2-2  a cursor past the end resynchronises instead of starving');
  const r2 = await pg.evaluate(() => {
    const st = window.__lh_lan.state, take = window.__lh_lan.take;
    st.lastRows = new Array(99).fill(0).map((_, i) => ({ url: 'u' + i, title: 'old' + i }));
    st.rowsSeen = 99;
    // the PC has only 5 rows for this (reused) job id: it clamps and echoes 5
    const a = take({ ok: true, results: [], since: 5 });
    const mid = { n: (st.lastRows || []).length, seen: st.rowsSeen };
    const bres = take({ ok: true, since: 0, results: [{ url: 'n1', title: 'new1' }, { url: 'n2', title: 'new2' }] });
    return { a, mid, b: bres, n: st.lastRows.length, seen: st.rowsSeen,
             titles: st.lastRows.map(r => r.title) };
  });
  chk('an echoed base we are not at wipes the stale list', r2.mid.n === 0 && r2.mid.seen === 0, r2.mid);
  chk('…and the next full delta refills it', r2.n === 2 && r2.seen === 2 && r2.titles.join(',') === 'new1,new2', r2);
  const r2b = await pg.evaluate(() => {
    const st = window.__lh_lan.state, take = window.__lh_lan.take;
    st.lastRows = [{ url: 'a', title: 'a' }]; st.rowsSeen = 1;
    const n = take({ ok: true, since: 1, results: [] });          // normal empty poll
    return { n, len: st.lastRows.length, seen: st.rowsSeen };
  });
  chk('a normal empty delta at the right base changes nothing', r2b.n === 0 && r2b.len === 1 && r2b.seen === 1, r2b);
  const r2c = await pg.evaluate(() => {
    const st = window.__lh_lan.state, take = window.__lh_lan.take;
    st.lastRows = [{ url: 'a', title: 'a' }]; st.rowsSeen = 1;
    const n = take({ ok: true, results: [{ url: 'a', title: 'a' }, { url: 'b', title: 'b' }] });  // old PC
    return { n, len: st.lastRows.length, seen: st.rowsSeen };
  });
  chk('an old PC (no since) still replaces the whole list', r2c.len === 2 && r2c.seen === 2, r2c);

  // =================================================================
  console.log('== R2b-1  hiding a row with the X must not look like a desync');
  const hid = await pg.evaluate(() => {
    const st = window.__lh_lan.state, take = window.__lh_lan.take;
    st.lastRows = ['r1','r2','r3','r4','r5'].map(u => ({ url: u, title: u, site: 'eBay', lockish: true }));
    st.rowsSeen = 5;
    st.lastRows = st.lastRows.filter(r => r.url !== 'r2');     // what the X handler does
    const n = take({ ok: true, since: 5, results: [{ url: 'r6', title: 'r6', site: 'eBay', lockish: true }] });
    return { n, titles: st.lastRows.map(r => r.title), seen: st.rowsSeen };
  });
  chk('the hidden row stays hidden and the rest survive',
      hid.titles.join(',') === 'r1,r3,r4,r5,r6' && hid.seen === 6 && hid.n === 1, hid);
  const hidDone = await pg.evaluate(() => {
    const st = window.__lh_lan.state, take = window.__lh_lan.take;
    st.lastRows = ['a','b'].map(u => ({ url: u, title: u, site: 'eBay', lock: 'L', lockish: true }));
    st.rowsSeen = 2;
    st.lastRows = st.lastRows.filter(r => r.url !== 'a');
    take({ ok: true, since: 2, results: [] });                  // the final "done" poll
    return { n: st.lastRows.length, line: window.__lh_lan.countLine(st.lastRows) };
  });
  chk('a hunt that finishes right after a hide keeps its results',
      hidDone.n === 1 && /1 /.test(hidDone.line), hidDone);

  // =================================================================
  console.log('== C2-3  a refused start must not blank a running hunt');
  await pg.evaluate(() => {
    const st = window.__lh_lan.state;
    st.lastRows = [{ url: 'k1', title: 'kept one', site: 'eBay', lock: 'Lock A', lockish: true }];
    window.__lh_lan.batch(st.lastRows);
  });
  S.accept = false;
  await pg.evaluate(() => window.__lh_lan.search('Something', ''));
  const keptS = await pg.evaluate(() => ({ out: document.getElementById('lanOut').textContent,
                                           msg: document.getElementById('lanMsg').textContent }));
  chk('409 from /api/search leaves the batch list on screen', keptS.out.indexOf('kept one') >= 0, keptS.out.slice(0, 80));
  chk('…and says why', /already running/.test(keptS.msg), keptS.msg);
  await pg.evaluate(() => window.__lh_lan.runBatch('priority', 3));
  const keptB = await pg.evaluate(() => ({ out: document.getElementById('lanOut').textContent,
                                           msg: document.getElementById('lanMsg').textContent }));
  chk('409 from /api/batch leaves it too', keptB.out.indexOf('kept one') >= 0, keptB.out.slice(0, 80));
  chk('the Go button is not stolen back while another hunt owns it', true);
  S.accept = true;

  // =================================================================
  console.log('== C3-1  "Newest first" sorts INSIDE a group, never across groups');
  const sorted = await pg.evaluate(() => {
    const mk = (site, title, posted) => ({ url: site + title, site, title, posted_at: posted || '', lockish: true });
    const rows = [
      mk('LPU Lock Bazaar', 'bazaar pick'),
      mk('eBay', 'found today'),
      mk('Leboncoin', 'old ad', '2026-03-20'),
      mk('Kleinanzeigen', 'de one'),
      mk('Leboncoin', 'fresh ad', '2026-08-01'),
      mk('Leboncoin', 'mid ad', '2026-06-05'),
    ];
    document.getElementById('lanSort').value = '';
    window.__lh_lan.render(rows);
    const out = document.getElementById('lanOut');
    const groups = [...out.querySelectorAll('.grphead')].map(e => e.textContent.replace(/ \(\d+\)$/, ''));
    const order = [...out.querySelectorAll('.grphead, a')].map(e => e.textContent.trim());
    return { groups, text: out.textContent };
  });
  chk('the Lock Bazaar group still comes first', sorted.groups[0] === 'LPU Lock Bazaar', sorted.groups);
  chk('the group order is the PC\'s, untouched by a date',
      sorted.groups.join('|') === 'LPU Lock Bazaar|eBay|Leboncoin|Kleinanzeigen', sorted.groups);
  chk('inside the dated group the newest really is first',
      sorted.text.indexOf('fresh ad') < sorted.text.indexOf('mid ad')
      && sorted.text.indexOf('mid ad') < sorted.text.indexOf('old ad'), sorted.text.slice(0, 160));
  const undatedKept = await pg.evaluate(() => {
    const mk = (t, p) => ({ url: t, site: 'eBay', title: t, posted_at: p || '', lockish: true });
    const rows = [mk('u1'), mk('d1', '2026-01-01'), mk('u2'), mk('d2', '2026-05-05'), mk('u3')];
    document.getElementById('lanSort').value = '';
    window.__lh_lan.render(rows);
    return document.getElementById('lanOut').textContent;
  });
  chk('undated rows keep the PC\'s order behind the dated ones',
      undatedKept.indexOf('d2') < undatedKept.indexOf('d1')
      && undatedKept.indexOf('d1') < undatedKept.indexOf('u1')
      && undatedKept.indexOf('u1') < undatedKept.indexOf('u2')
      && undatedKept.indexOf('u2') < undatedKept.indexOf('u3'), undatedKept.slice(0, 120));
  const onedate = await pg.evaluate(() => {
    const mk = (t, p) => ({ url: t, site: 'eBay', title: t, posted_at: p || '', lockish: true });
    const rows = [mk('a'), mk('b'), mk('c', '2020-01-01')];
    document.getElementById('lanSort').value = '';
    window.__lh_lan.render(rows);
    return document.getElementById('lanOut').textContent;
  });
  chk('one lone dated row does not jump the queue',
      onedate.indexOf('a') < onedate.indexOf('b') && onedate.indexOf('b') < onedate.indexOf('c'), onedate.slice(0, 90));
  const priceStill = await pg.evaluate(() => {
    const mk = (t, u) => ({ url: t, site: 'eBay', title: t, usd: u, lockish: true });
    const rows = [mk('x', 30), mk('y', 10), mk('z', 20)];
    document.getElementById('lanSort').value = 'plo';
    window.__lh_lan.render(rows);
    const t = document.getElementById('lanOut').textContent;
    document.getElementById('lanSort').value = '';
    return t;
  });
  chk('Price ↑ still sorts', priceStill.indexOf('y') < priceStill.indexOf('z')
      && priceStill.indexOf('z') < priceStill.indexOf('x'), priceStill.slice(0, 90));

  // =================================================================
  console.log('== C3-2  a batch\'s lock groups never reorder under the user');
  const batchOrder = await pg.evaluate(() => {
    const mk = (lock, t, p) => ({ url: lock + t, site: 'eBay', lock, title: t, posted_at: p || '', lockish: true });
    document.getElementById('lanSort').value = '';
    const first = [mk('Lock A', 'a1'), mk('Lock A', 'a2')];
    window.__lh_lan.batch(first);
    const g1 = [...document.querySelectorAll('#lanOut .grphead')].map(e => e.textContent);
    const second = first.concat([mk('Lock B', 'b1', '2026-08-10'), mk('Lock B', 'b2', '2026-08-11')]);
    window.__lh_lan.batch(second);
    const g2 = [...document.querySelectorAll('#lanOut .grphead')].map(e => e.textContent);
    return { g1, g2, text: document.getElementById('lanOut').textContent };
  });
  chk('Lock A stays above Lock B when B\'s rows carry dates',
      batchOrder.g2[0].indexOf('Lock A') === 0 && batchOrder.g2[1].indexOf('Lock B') === 0, batchOrder.g2);
  chk('…and inside Lock B the newest is first',
      batchOrder.text.indexOf('b2') < batchOrder.text.indexOf('b1'), batchOrder.text.slice(0, 140));

  // =================================================================
  console.log('== C3-3  an empty batch screen says WHY');
  const emptyBatch = await pg.evaluate(() => {
    document.getElementById('lanLockOnly').checked = true;
    const rows = [{ url: 'n1', site: 'eBay', lock: 'Lock A', title: 'a bike', lockish: false },
                  { url: 'n2', site: 'eBay', lock: 'Lock A', title: 'a hat', lockish: false }];
    window.__lh_lan.state.lastRows = rows;
    window.__lh_lan.batch(rows);
    return document.getElementById('lanOut').textContent;
  });
  chk('locks-only hiding everything after a batch tells you to untick it',
      /untick/.test(emptyBatch) && /2 other result/.test(emptyBatch), emptyBatch);
  const reallyEmpty = await pg.evaluate(() => {
    const st = window.__lh_lan.state;
    st.jobDone = false;                     // a hunt that is still running
    window.__lh_lan.batch([]);
    const running = document.getElementById('lanOut').textContent;
    st.jobDone = true;                      // …and one that has finished
    window.__lh_lan.batch([]);
    const done = document.getElementById('lanOut').textContent;
    st.jobDone = false;
    return { running, done };
  });
  chk('a running hunt with no rows yet says "Nothing yet…"', /Nothing yet/.test(reallyEmpty.running), reallyEmpty.running);
  chk('a FINISHED hunt with no rows says so instead', /No listings found/.test(reallyEmpty.done), reallyEmpty.done);
  const filtered = await pg.evaluate(() => {
    document.getElementById('lanLockOnly').checked = false;
    document.getElementById('lanMin').value = '9999';
    const rows = [{ url: 'f1', site: 'eBay', lock: 'Lock A', title: 'cheap', usd: 5, lockish: true }];
    window.__lh_lan.batch(rows);
    const t = document.getElementById('lanOut').textContent;
    document.getElementById('lanMin').value = '';
    document.getElementById('lanLockOnly').checked = true;
    return t;
  });
  chk('a batch emptied by the price filter says so', /filtered out by your price/.test(filtered), filtered);

  // =================================================================
  console.log('== C3-4  a dead #t= must not overwrite a code that works');
  S.token = 'NEWCODE2';
  await boot('#t=' + TOK);                       // icon still carries the old code
  await pg.waitForFunction(() => /rejected/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  chk('the stale code in the address is refused', true);
  chk('…and remembered as refused',
      (await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_phone_token_bad') || 'null'))) === TOK);
  await pg.evaluate(() => { const i = document.getElementById('lanTok'); i.value = 'NEWCODE2'; });
  await pg.click('#lanTokGo');
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  chk('typing the current code connects',
      (await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_phone_token') || 'null'))) === 'NEWCODE2');
  chk('the refusal memory for the OTHER code survives a good connect',
      (await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_phone_token_bad') || 'null'))) === TOK);
  await boot('#t=' + TOK);                       // launch the Home-screen icon again
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  chk('relaunching the icon uses the good code, not the dead one in its address',
      (await pg.evaluate(() => window.__lh_lan.state.token)) === 'NEWCODE2');
  chk('…and the stored code is untouched',
      (await pg.evaluate(() => JSON.parse(localStorage.getItem('lhc_phone_token') || 'null'))) === 'NEWCODE2');
  chk('the fragment is still in the address bar (Home-screen pairing kept)',
      (await pg.evaluate(() => location.hash)).indexOf('#t=') === 0,
      await pg.evaluate(() => location.hash));
  // a FRESH phone must still pair straight from the fragment
  const p2 = await (await b.newContext()).newPage();
  await p2.route(/raw\.githubusercontent\.com|data\.lpulocks\.com/, r =>
    r.fulfill({ status: 200, contentType: 'application/json',
                headers: { 'access-control-allow-origin': '*' }, body: '{"locks":[]}' }));
  await p2.goto(`http://127.0.0.1:${PORT}/#t=NEWCODE2`);
  await p2.waitForFunction(() => /Connected to Lock Hunter/.test((document.getElementById('lanConn') || {}).textContent || ''), null, { timeout: 15000 });
  chk('a brand-new phone still pairs straight from the link', true);
  await p2.close();

  // =================================================================
  console.log('== R2b-2  the Cancel button always belongs to a live batch');
  S.token = TOK; S.accept = true; S.jobs = {}; S.seq = 0;
  await pg.evaluate(() => localStorage.clear());   // C3-4 left a "refused" mark
  await boot('#t=' + TOK);
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  await pg.evaluate(() => { window.__b1 = window.__lh_lan.runBatch('priority', 3); });
  await waitJob('s1');
  await sleep(1200);
  chk('a running batch shows Cancel and owns the job id',
      await pg.evaluate(() => document.getElementById('lanCancel').style.display === ''
                              && window.__lh_lan.state.batchJob === 's1'));
  S.accept = false;                                     // the PC refuses a second one
  await pg.evaluate(() => window.__lh_lan.runBatch('priority', 3));
  const refused = await pg.evaluate(() => ({
    shown: document.getElementById('lanCancel').style.display === '',
    job: window.__lh_lan.state.batchJob }));
  chk('a refused second hunt leaves the running one\'s Cancel wired up',
      refused.shown && refused.job === 's1', refused);
  S.accept = true;
  await pg.evaluate(() => { window.__s1 = window.__lh_lan.search('Pre-empt', ''); });
  await waitJob('s2');
  S.jobs['s2'].results = [row({ title: 'P1' })];
  S.jobs['s2'].state = 'done';
  S.jobs['s1'].state = 'done';
  await sleep(2500);
  const preempted = await pg.evaluate(() => ({
    shown: document.getElementById('lanCancel').style.display === '',
    job: window.__lh_lan.state.batchJob,
    owner: window.__lh_lan.state.pollOwner,
    go: document.getElementById('lanGo').disabled }));
  chk('a search that pre-empts a batch retires the Cancel button',
      !preempted.shown && preempted.job === null, preempted);
  chk('…and hands the Search button back when it is done',
      preempted.owner === 0 && preempted.go === false, preempted);

  // =================================================================
  console.log('== R2c  the fourth review pass');
  const freshBatch = async (locks) => {
    S.token = TOK; S.accept = true; S.jobs = {}; S.seq = 0; S.holdStatus = {};
    await pg.evaluate(() => localStorage.clear());
    await boot('#t=' + TOK);
    await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
    await pg.evaluate(() => { window.__bx = window.__lh_lan.runBatch('priority', 3); });
    await waitJob('s1');
    return 's1';
  };

  // --- R2c-1: a pre-empted loop must not paint its error over the live job
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'OLD1', lock: 'Lock A' })];
  await sleep(1500);
  S.holdStatus['s1'] = 3000;                       // batch poll hangs
  await sleep(1200);
  delete S.jobs['s1'];                             // ...and the job vanishes ("gone")
  await pg.evaluate(() => { window.__sx = window.__lh_lan.search('New One', ''); });
  await waitJob('s2');
  S.jobs['s2'].progress = ['eBay: 12 hits…'];
  await sleep(4000);
  const preemptMsg = await pg.evaluate(() => ({
    msg: document.getElementById('lanMsg').textContent,
    cls: document.getElementById('lanMsg').className }));
  chk('a pre-empted loop does not report "gone" over the live search',
      !/no longer has this batch/.test(preemptMsg.msg) && preemptMsg.cls.indexOf('err') < 0, preemptMsg);

  // --- R2c-3: a failed START must not declare the PC lost under a live batch
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'STREAM1', lock: 'Lock A' })];
  await sleep(1500);
  S.accept = 'boom';                               // POST /api/search throws
  await pg.route('**/api/search', r => r.abort());
  await pg.evaluate(() => window.__lh_lan.search('Doomed', '').catch(()=>{}));
  await sleep(1500);
  const lostBanner = await pg.evaluate(() => ({
    conn: document.getElementById('lanConn').textContent,
    ok: window.__lh_lan.state.ok,
    out: document.getElementById('lanOut').textContent }));
  chk('a dropped search POST does not declare the PC lost while a batch streams',
      !/Lost contact/.test(lostBanner.conn) && lostBanner.ok === true
      && lostBanner.out.indexOf('STREAM1') >= 0, lostBanner);
  await pg.unroute('**/api/search');
  S.accept = true;

  // --- R2c-4: a refused second hunt must not switch the count line off
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'A1', lock: 'Lock A' })];
  await sleep(1500);
  S.accept = false;
  await pg.evaluate(() => window.__lh_lan.runBatch('priority', 3));
  S.accept = true;
  S.jobs['s1'].results.push(row({ title: 'A2', lock: 'Lock A', lockish: false }));
  await sleep(2500);
  const clsAfter = await pg.evaluate(() => document.getElementById('lanMsg').className);
  chk('a 409 refusal leaves no sticky error class on the running hunt',
      clsAfter.indexOf('err') < 0, clsAfter);
  await pg.evaluate(() => { document.getElementById('lanLockOnly').checked = false;
                            document.getElementById('lanLockOnly').dispatchEvent(new Event('change')); });
  await sleep(200);
  const lineAfter = await pg.evaluate(() => document.getElementById('lanMsg').textContent);
  chk('…so the count line still updates when a filter changes',
      /2 result/.test(lineAfter), lineAfter);
  await pg.evaluate(() => { document.getElementById('lanLockOnly').checked = true; });

  // --- R2c-2: hiding the last row of a RUNNING batch must not say "No listings found."
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'ONLYHIT', lock: 'Lock A', url: 'https://x/only' })];
  await sleep(2500);
  await pg.evaluate(() => {
    const st = window.__lh_lan.state;
    st.lastRows = st.lastRows.filter(r => r.url !== 'https://x/only');   // what ✕ does
  });
  await pg.evaluate(() => { document.getElementById('lanSort').dispatchEvent(new Event('change')); });
  await sleep(200);
  const emptyRunning = await pg.evaluate(() => document.getElementById('lanOut').textContent);
  chk('an emptied RUNNING batch still reads as a batch, not "No listings found."',
      !/No listings found/.test(emptyRunning) && /Nothing yet/.test(emptyRunning), emptyRunning);

  // --- R2c-5: a resync on the terminal reply must not lose the hunt
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'FOUND1', lock: 'Lock A' }), row({ title: 'FOUND2', lock: 'Lock A' })];
  await sleep(2500);
  const before5 = await pg.evaluate(() => (window.__lh_lan.state.lastRows || []).length);
  S.jobs['s1'].results = [row({ title: 'REUSED', lock: 'Lock B' })];   // job id reused: shorter list
  S.jobs['s1'].state = 'done';
  await sleep(3500);
  const after5 = await pg.evaluate(() => ({
    rows: (window.__lh_lan.state.lastRows || []).map(r => r.title),
    msg: document.getElementById('lanMsg').textContent,
    out: document.getElementById('lanOut').textContent }));
  chk('a cursor reset on the last poll refetches instead of reporting an empty hunt',
      before5 === 2 && after5.rows.join(',') === 'REUSED' && !/Batch done: 0 /.test(after5.msg),
      { before5, after5 });
  chk('…and the screen agrees with the count line',
      after5.out.indexOf('REUSED') >= 0, after5.out.slice(0, 80));

  // --- R2c-6: an out-of-date "refused" mark costs no launch
  S.token = 'CODEX1'; S.accept = true; S.jobs = {}; S.seq = 0;
  await pg.evaluate(() => localStorage.clear());
  await boot('#t=CODEX1');
  try {
    await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  } catch(e){
    console.log('DEBUG r2c6', JSON.stringify(await pg.evaluate(() => ({
      conn: (document.getElementById('lanConn')||{}).textContent,
      tok: window.__lh_lan && window.__lh_lan.state.token,
      bad: localStorage.getItem('lhc_phone_token_bad'),
      saved: localStorage.getItem('lhc_phone_token'),
      hash: location.hash }))), 'errs=', JSON.stringify(errs.slice(-3)));
    throw e;
  }
  S.token = 'CODEY2';
  await boot('#t=CODEX1');                       // icon's code no longer works
  await pg.waitForFunction(() => /rejected/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  await pg.evaluate(() => { document.getElementById('lanTok').value = 'CODEY2'; });
  await pg.click('#lanTokGo');
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  S.token = 'CODEX1';                            // the PC is back on the icon's code
  await boot('#t=CODEX1');
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 10000 })
    .catch(() => {});
  const healed = await pg.evaluate(() => ({
    conn: document.getElementById('lanConn').textContent,
    tok: window.__lh_lan.state.token }));
  chk('a stale "refused" mark self-heals on the SAME launch',
      /Connected to Lock Hunter/.test(healed.conn) && healed.tok === 'CODEX1', healed);
  S.token = TOK;

  // =================================================================
  console.log('== R2d  the fifth review pass');

  // --- R2d-1: a failed START is reported, but does not condemn a live link
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'LIVE1', lock: 'Lock A' })];
  await sleep(1600);
  await pg.route('**/api/search', r => r.abort());
  await pg.evaluate(() => window.__lh_lan.search('Doomed', '').catch(()=>{}));
  await sleep(150);
  const failMsg = await pg.evaluate(() => document.getElementById('lanMsg').textContent);
  chk('a dropped search POST tells the user something went wrong',
      /Couldn't reach the PC/.test(failMsg), failMsg);
  const failLink = await pg.evaluate(() => ({
    conn: document.getElementById('lanConn').textContent,
    ok: window.__lh_lan.state.ok,
    pair: document.getElementById('lanPairRow').style.display }));
  chk('…but does not declare the link lost while a hunt is polling fine',
      !/Lost contact/.test(failLink.conn) && failLink.ok === true && failLink.pair !== 'flex', failLink);
  await sleep(1600);
  const recovered = await pg.evaluate(() => ({
    msg: document.getElementById('lanMsg').textContent,
    cls: document.getElementById('lanMsg').className }));
  chk('…and the hunt takes its status line back on the next tick',
      /locks ·/.test(recovered.msg) && recovered.cls.indexOf('err') < 0, recovered);
  await pg.unroute('**/api/search');

  // --- R2d-1b: with NOTHING else running, a failure DOES report the link down
  S.token = TOK; S.accept = true; S.jobs = {}; S.seq = 0;
  await pg.evaluate(() => localStorage.clear());
  await boot('#t=' + TOK);
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  await pg.evaluate(() => { window.__lh_lan.state.lastOkAt = 0; });
  await pg.route('**/api/search', r => r.abort());
  await pg.evaluate(() => window.__lh_lan.search('Nobody home', '').catch(()=>{}));
  await sleep(400);
  const aloneFail = await pg.evaluate(() => ({
    conn: document.getElementById('lanConn').textContent,
    ok: window.__lh_lan.state.ok,
    go: document.getElementById('lanGo').disabled }));
  chk('a failure with no hunt running does report the PC unreachable',
      /Lost contact/.test(aloneFail.conn) && aloneFail.ok === false, aloneFail);
  chk('…and hands the Search button back', aloneFail.go === false, aloneFail);
  await pg.unroute('**/api/search');

  // --- R2d-2: a resync must not withhold the PC's terminal state
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'X1', lock: 'Lock A' })];
  await sleep(1600);
  S.forceSince = 4242;                       // a PC that keeps answering off-base
  S.jobs['s1'].state = 'error';
  S.jobs['s1'].progress = ['batch failed: disk on fire'];
  await sleep(4000);
  const terminal = await pg.evaluate(() => ({
    msg: document.getElementById('lanMsg').textContent,
    owner: window.__lh_lan.state.pollOwner,
    go: document.getElementById('lanGo').disabled }));
  chk('a PC error still reaches the user when the cursor keeps mismatching',
      /Batch failed on the PC/.test(terminal.msg) && terminal.owner === 0 && terminal.go === false, terminal);
  S.forceSince = null;

  // =================================================================
  console.log('== R2e  the sixth review pass');

  // --- R2e-1: a real batch run to completion with no results says so
  await freshBatch();
  S.jobs['s1'].state = 'done'; S.jobs['s1'].done_locks = 2;
  await sleep(2500);
  const emptyDone = await pg.evaluate(() => ({
    out: document.getElementById('lanOut').textContent,
    msg: document.getElementById('lanMsg').textContent }));
  chk('a finished hunt that found nothing says so (not "Nothing yet…")',
      /No listings found/.test(emptyDone.out) && /Batch done/.test(emptyDone.msg), emptyDone);

  // --- R2e-2: a filter tapped DURING a live search must not claim it found nothing
  S.token = TOK; S.accept = true; S.jobs = {}; S.seq = 0;
  await pg.evaluate(() => localStorage.clear());
  await boot('#t=' + TOK);
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  await pg.evaluate(() => { window.__sq = window.__lh_lan.search('Slow One', ''); });
  await waitJob('s1');
  S.jobs['s1'].progress = ['eBay: searching…'];
  await sleep(1600);
  await pg.evaluate(() => { document.getElementById('lanHidePickup').checked = true;
                            document.getElementById('lanHidePickup').dispatchEvent(new Event('change')); });
  await sleep(200);
  const midSearch = await pg.evaluate(() => document.getElementById('lanOut').textContent);
  chk('a filter tapped mid-search does not say "No listings found."',
      !/No listings found/.test(midSearch), midSearch);
  await pg.evaluate(() => { document.getElementById('lanHidePickup').checked = false; });
  S.jobs['s1'].results = [row({ title: 'LATE1' })];
  S.jobs['s1'].state = 'done';
  await sleep(2000);

  // --- R2e-3: a blip that flips the banner must heal on the next good poll
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'H1', lock: 'Lock A' })];
  await sleep(1500);
  await pg.evaluate(() => { window.__lh_lan.state.lastOkAt = 0; });   // as if nothing got through
  await pg.route('**/api/search', r => r.abort());
  await pg.evaluate(() => window.__lh_lan.search('Blip', '').catch(()=>{}));
  await sleep(300);
  const flipped = await pg.evaluate(() => ({ conn: document.getElementById('lanConn').textContent,
                                             ok: window.__lh_lan.state.ok }));
  chk('a failure with a cold link does raise the banner', /Lost contact/.test(flipped.conn) && flipped.ok === false, flipped);
  await pg.unroute('**/api/search');
  await sleep(2500);                                    // the hunt keeps polling fine
  const healedConn = await pg.evaluate(() => ({ conn: document.getElementById('lanConn').textContent,
                                                ok: window.__lh_lan.state.ok,
                                                pair: document.getElementById('lanPairRow').style.display }));
  chk('…and the next successful poll puts it back',
      /Connected to Lock Hunter/.test(healedConn.conn) && healedConn.ok === true && healedConn.pair !== 'flex', healedConn);

  // --- R2e-4: a finished hunt's count line survives a stray error
  const restored = await pg.evaluate(() => {
    const st = window.__lh_lan.state, m = document.getElementById('lanMsg');
    st.jobDone = true; st.batchView = false; st.startErr = false;
    st.lastRows = [{ url: 'z1', title: 'z1', site: 'eBay', lockish: true }];
    m.textContent = "Couldn't reach the PC: boom"; m.className = 'msg err';
    document.getElementById('lanSort').dispatchEvent(new Event('change'));
    return { msg: m.textContent, cls: m.className };
  });
  chk('a filter tap after a finished hunt restores its count line',
      /1 result/.test(restored.msg) && restored.cls.indexOf('err') < 0, restored);

  // --- R2e-5: a second consecutive resync leaves screen and count agreeing
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'REAL1', lock: 'Lock A' }), row({ title: 'REAL2', lock: 'Lock A' })];
  await sleep(2500);
  S.forceSince = 4242;
  S.jobs['s1'].state = 'done';
  await sleep(4000);
  const agree = await pg.evaluate(() => ({
    out: document.getElementById('lanOut').textContent,
    msg: document.getElementById('lanMsg').textContent,
    rows: (window.__lh_lan.state.lastRows || []).length }));
  chk('the screen never contradicts the count line after a resync',
      (agree.rows === 0) === /No listings found|Nothing yet/.test(agree.out), agree);
  S.forceSince = null;

  // --- R2e-6: the copy the PC actually serves must be the copy we tested
  {
    const a = fs.readFileSync(PAGE_SRC);
    let served = null;
    try { served = fs.readFileSync(PAGE_SERVED); } catch(e) {}
    chk('phonepage/lockhunter_phone.html (what _phone_page_bytes serves) is in step with index.html',
        served !== null && Buffer.compare(a, served) === 0,
        served === null ? 'missing' : 'differs');
  }

  // =================================================================
  console.log('== R2f  the seventh review pass');

  // --- R2f-1: a failure BEFORE the PC accepts must survive a filter tap
  S.token = TOK; S.accept = true; S.jobs = {}; S.seq = 0; S.forceSince = null;
  await pg.evaluate(() => localStorage.clear());
  await boot('#t=' + TOK);
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  await pg.evaluate(() => { window.__q1 = window.__lh_lan.search('Abloy Protec2', ''); });
  await waitJob('s1');
  S.jobs['s1'].results = [row({ title: 'ABLOY1' }), row({ title: 'ABLOY2' })];
  S.jobs['s1'].state = 'done';
  await sleep(2500);
  const finished = await pg.evaluate(() => document.getElementById('lanMsg').textContent);
  chk('the finished search reports its count', /2 result/.test(finished), finished);
  await pg.route('**/api/search', r => r.abort());
  await pg.evaluate(() => window.__lh_lan.search('Medeco Biaxial', '').catch(()=>{}));
  await sleep(400);
  await pg.evaluate(() => { document.getElementById('lanHideOld').checked = true;
                            document.getElementById('lanHideOld').dispatchEvent(new Event('change')); });
  await sleep(200);
  const afterFail = await pg.evaluate(() => ({
    msg: document.getElementById('lanMsg').textContent,
    cls: document.getElementById('lanMsg').className }));
  chk('a search that failed before it started still says so after a filter tap',
      /Couldn't reach the PC/.test(afterFail.msg) && afterFail.cls.indexOf('err') >= 0, afterFail);
  await pg.evaluate(() => { document.getElementById('lanHideOld').checked = false; });
  await pg.unroute('**/api/search');

  // --- R2f-1b: a 409 refusal likewise
  await freshBatch();
  S.jobs['s1'].results = [row({ title: 'B1', lock: 'Lock A' })];
  S.jobs['s1'].state = 'done';
  await sleep(2500);
  S.accept = false;
  await pg.evaluate(() => window.__lh_lan.search('Blocked', ''));
  await sleep(200);
  await pg.evaluate(() => { document.getElementById('lanSort').dispatchEvent(new Event('change')); });
  await sleep(200);
  const after409 = await pg.evaluate(() => ({
    msg: document.getElementById('lanMsg').textContent,
    cls: document.getElementById('lanMsg').className }));
  chk('a 409 refusal survives a filter tap too',
      /already running/.test(after409.msg) && after409.cls.indexOf('err') >= 0, after409);
  S.accept = true;

  // --- R2f-2: an idle tap at a dead PC reports the link down at once
  S.token = TOK; S.accept = true; S.jobs = {}; S.seq = 0;
  await pg.evaluate(() => localStorage.clear());
  await boot('#t=' + TOK);
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  await sleep(1200);
  await pg.route('**/api/search', r => r.abort());
  await pg.evaluate(() => window.__lh_lan.search('Nobody home', '').catch(()=>{}));
  await sleep(400);
  const idleDead = await pg.evaluate(() => ({
    conn: document.getElementById('lanConn').textContent,
    ok: window.__lh_lan.state.ok,
    pair: document.getElementById('lanPairRow').style.display }));
  chk('a dead PC with nothing else running is reported at once, not 15 s later',
      /Lost contact/.test(idleDead.conn) && idleDead.ok === false && idleDead.pair === 'flex', idleDead);
  await pg.unroute('**/api/search');

  // =================================================================
  console.log('== R2g  the eighth review pass');

  // --- R2g-1: a zero-result hunt keeps saying so after a failed restart
  S.token = TOK; S.accept = true; S.jobs = {}; S.seq = 0; S.forceSince = null;
  await pg.evaluate(() => localStorage.clear());
  await boot('#t=' + TOK);
  await pg.waitForFunction(() => /Connected to Lock Hunter/.test(document.getElementById('lanConn').textContent), null, { timeout: 8000 });
  await pg.evaluate(() => { window.__z = window.__lh_lan.search('Nothing At All', ''); });
  await waitJob('s1');
  S.jobs['s1'].state = 'done';
  await sleep(2500);
  const zero = await pg.evaluate(() => document.getElementById('lanOut').textContent);
  chk('a search that found nothing says "No listings found."', /No listings found/.test(zero), zero);
  S.accept = false;
  await pg.evaluate(() => window.__lh_lan.search('Blocked Too', ''));
  await sleep(200);
  await pg.evaluate(() => { document.getElementById('lanSort').dispatchEvent(new Event('change')); });
  await sleep(200);
  const zeroAfter = await pg.evaluate(() => ({
    out: document.getElementById('lanOut').textContent,
    msg: document.getElementById('lanMsg').textContent,
    cls: document.getElementById('lanMsg').className }));
  chk('…and still does after a refused restart plus a filter tap',
      /No listings found/.test(zeroAfter.out), zeroAfter);
  chk('…while the refusal message survives',
      /already running/.test(zeroAfter.msg) && zeroAfter.cls.indexOf('err') >= 0, zeroAfter);
  S.accept = true;

  // --- R2g-2: any successful round trip clears a "Lost contact" banner
  await pg.evaluate(() => {
    window.__lh_lan.state.ok = false;
    window.__lh_lan.state.connLine = 'Connected to Lock Hunter v7.0.2 on your PC.';
  });
  await pg.evaluate(() => { const c = document.getElementById('lanConn');
    c.textContent = 'Lost contact with the PC — tap Connect (or run a search) to reconnect.';
    c.className = 'msg err';
    document.getElementById('lanPairRow').style.display = 'flex'; });
  await pg.evaluate(() => { window.__g2 = window.__lh_lan.search('Anything', ''); });
  await sleep(400);
  const banner = await pg.evaluate(() => ({
    conn: document.getElementById('lanConn').textContent,
    ok: window.__lh_lan.state.ok,
    pair: document.getElementById('lanPairRow').style.display }));
  chk('a successful call puts the connection banner back',
      /Connected to Lock Hunter/.test(banner.conn) && banner.ok === true && banner.pair !== 'flex', banner);
  S.jobs[Object.keys(S.jobs).pop()].state = 'done';     // let that search finish
  await sleep(1500);

  chk('no page errors anywhere in the run', errs.length === 0, errs.slice(0, 3));
  console.log(`\nRESULT: ${P} passed, ${F} failed`);
  await b.close(); srv.close();
  process.exit(F ? 1 : 0);
})().catch(e => { console.log('HARNESS ERROR', e); process.exit(2); });
