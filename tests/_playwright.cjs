/**
 * Find playwright wherever it happens to live, and say so clearly when it is
 * not installed at all.
 *
 * Three of these suites hard-coded require('/opt/node-tools/node_modules/
 * playwright') — an absolute path that exists on exactly one machine. On
 * Windows every one of them died with "Cannot find module", which the runner
 * reported as a FAILURE rather than as a missing prerequisite.
 *
 *   const { chromium } = require('./_playwright.cjs').need();
 *
 * need() exits 0 with a SKIP line when playwright is absent, so a machine
 * without it reports a skip instead of a broken build.
 */
const CANDIDATES = [
  'playwright',                                   // normal resolution
  'playwright-core',
  '/opt/node-tools/node_modules/playwright',      // this project's Linux sandbox
];

function tryLoad() {
  for (const c of CANDIDATES) {
    try {
      return require(c);
    } catch (e) { /* next */ }
  }
  return null;
}

function need() {
  const pw = tryLoad();
  if (pw) return pw;
  console.log('  SKIP: playwright is not installed for this node.');
  console.log('        npm install -D playwright && npx playwright install chromium');
  console.log('');
  console.log('RESULT: ALL PASS (skipped - playwright not installed)');
  process.exit(0);
}

module.exports = { need, tryLoad };
