/* Lock Hunter — Walled Sites Companion
 * background.js — MV3 service worker.
 *
 * Long-polls the Lock Hunter desktop app's loopback bridge (127.0.0.1) for
 * "search these locks on these walled sites" jobs, runs each search as a real
 * navigation in your browser, reads the rendered listings (reader.js), and
 * posts them back. Everything is local: the only network calls are to
 * 127.0.0.1 (the app) and to the marketplaces you would visit anyway.
 */
importScripts("reader.js");

const PORTS = [8756, 8757, 8758, 8759, 8760];
// The only sites we will ever open — a defense-in-depth allowlist so a
// spoofed/compromised local bridge can't drive the browser to arbitrary URLs.
// v8.0.3: kept IN SYNC with _WALLED_SEARCHES in lockhunter/walled/bridge.py
// and with host_permissions in manifest.json. All three have to agree or a
// site silently does nothing: the app sends the job, allowedUrl() rejects it
// here, or Chrome refuses the injection. donedeal.ie and skelbiu.lt were
// dropped from the app and lingered here. jp.mercari.com was added and then
// removed again once a live site check showed the site answering honestly.
// test_log_findings.py compares all three lists so they cannot drift.
const WALLED_HOSTS = ["leboncoin.fr", "etsy.com", "allegro.pl",
                      "gumtree.com.au"];
let polling = false;               // reset to false whenever the SW restarts

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

function allowedUrl(u) {
  try {
    const h = new URL(u).hostname.replace(/^www\./, "");
    return WALLED_HOSTS.some((w) => h === w || h.endsWith("." + w));
  } catch (e) { return false; }
}

async function getCfg() {
  const c = await chrome.storage.local.get(["token", "port"]);
  return { token: c.token || "", port: c.port || null };
}

// Find the app's bridge: try the remembered port first, then scan the range.
async function findBridge(token) {
  if (!token) return null;
  const { port } = await getCfg();
  const order = port ? [port, ...PORTS.filter((p) => p !== port)] : PORTS.slice();
  for (const p of order) {
    try {
      const r = await fetch(`http://127.0.0.1:${p}/hello?token=${encodeURIComponent(token)}`,
                            { method: "GET", cache: "no-store" });
      if (r.ok) { await chrome.storage.local.set({ port: p }); return p; }
    } catch (e) { /* not this port */ }
  }
  return null;
}

async function postJSON(port, token, path, obj) {
  return fetch(`http://127.0.0.1:${port}/${path}?token=${encodeURIComponent(token)}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(obj), cache: "no-store"
  });
}

// ---- run one search page in a background tab, read its listings -------------
function waitForComplete(tabId, timeoutMs) {
  return new Promise((resolve) => {
    const t0 = Date.now();
    const iv = setInterval(async () => {
      let tab;
      try { tab = await chrome.tabs.get(tabId); }
      catch (e) { clearInterval(iv); resolve(false); return; }
      if (tab.status === "complete" || Date.now() - t0 > timeoutMs) {
        clearInterval(iv); resolve(true);
      }
    }, 400);
  });
}

async function readTab(tabId) {
  try {
    const out = await chrome.scripting.executeScript({ target: { tabId }, func: lhPageReader });
    return (out && out[0] && out[0].result) || { rows: [], captcha: false };
  } catch (e) {
    return { rows: [], captcha: false };
  }
}

// After a CAPTCHA is surfaced, poll until the user solves it (listings appear)
// or we give up. Never blocks other jobs forever.
async function waitPastCaptcha(tabId, timeoutMs) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    await sleep(2500);
    const out = await readTab(tabId);
    if (!out.captcha) return out;   // solved (rows, or genuinely empty)
  }
  return { rows: [], captcha: true };
}

async function searchTarget(t, token, port) {
  if (!allowedUrl(t.url)) return { rows: [], status: "blocked" };  // allowlist
  let tab;
  try { tab = await chrome.tabs.create({ url: t.url, active: false }); }
  catch (e) { return { rows: [], status: "error" }; }
  try {
    await waitForComplete(tab.id, 30000);
    await sleep(1400);              // let client-side rendering settle
    let out = await readTab(tab.id);
    if (out.captcha) {
      try { await chrome.tabs.update(tab.id, { active: true }); } catch (e) {}
      try { await postJSON(port, token, "captcha", { site: t.site }); } catch (e) {}
      out = await waitPastCaptcha(tab.id, 90000);
    }
    const rows = out.rows || [];
    return { rows, why: out.why || "",
             status: out.captcha ? "captcha" : (rows.length ? "ok" : "empty") };
  } finally {
    try { await chrome.tabs.remove(tab.id); } catch (e) {}
  }
}

// v8.0.3: is the app still there, and does it still want THIS job?
// A job is up to 100 targets (25 locks x 4 sites) and takes far longer than
// the desktop hunt that started it. Before, nothing here ever asked: a failed
// results POST was explicitly ignored ("app may have closed; keep going"), so
// closing Lock Hunter left the extension opening browser tabs for another
// quarter of an hour, and starting a second hunt left the first one running
// too. One cheap loopback GET between tabs settles both.
async function jobStillWanted(port, token, gen) {
  for (let attempt = 0; attempt < 2; attempt++) {
    if (attempt) await sleep(1200);            // one retry: don't abandon a job
    try {                                       // over a single hiccup
      const r = await fetch(
        `http://127.0.0.1:${port}/hello?token=${encodeURIComponent(token)}`,
        { method: "GET", cache: "no-store" });
      if (!r.ok) continue;
      const j = await r.json();
      // An older build sends no gen — then "the app answered" is all we can
      // check, and that alone already stops the runaway-after-close case.
      if (typeof j.gen !== "number" || typeof gen !== "number") return true;
      return j.gen === gen;
    } catch (e) { /* not answering — try once more, then give up */ }
  }
  return false;
}

async function runJob(job, token, port) {
  const targets = (job && job.targets) || [];
  for (const t of targets) {
    if (!(await jobStillWanted(port, token, job && job.gen))) return;
    let rows = [], status = "error", why = "";
    try {
      const res = await searchTarget(t, token, port);
      rows = res.rows; status = res.status; why = res.why || "";
    } catch (e) { status = "error"; }
    try {
      await postJSON(port, token, "results", {
        gen: job.gen, site: t.site, lock: t.lock, url_searched: t.url,
        rows, status, why
      });
    } catch (e) {
      return;      // the bridge is loopback: a network error means it is gone
    }
    // politeness: a small, jittered gap between navigations
    await sleep(1500 + Math.floor(Math.random() * 1500));
  }
}

// ---- the poll loop (survives SW restarts via the guard + the alarm) --------
async function pollLoop() {
  if (polling) return;
  polling = true;
  try {
    while (true) {
      const { token } = await getCfg();
      if (!token) { await sleep(3000); continue; }
      const port = await findBridge(token);
      if (!port) { await sleep(4000); continue; }
      let data = null;
      try {
        const r = await fetch(`http://127.0.0.1:${port}/jobs?token=${encodeURIComponent(token)}`,
                              { method: "GET", cache: "no-store" });
        if (!r.ok) { await sleep(3000); continue; }
        data = await r.json();
      } catch (e) { await sleep(3000); continue; }
      const jobs = (data && data.jobs) || [];
      for (const job of jobs) {
        try { await runJob(job, token, port); } catch (e) {}
      }
      // Floor sleep on the idle path: the bridge is supposed to long-poll ~25s,
      // but if it ever returns {jobs:[]} promptly this stops the loop hot-
      // spinning hello+jobs (self-DoS insurance).
      if (!jobs.length) await sleep(500);
    }
  } finally {
    polling = false;
  }
}

// Keep the worker alive / restart the loop if Chrome recycled the SW.
chrome.alarms.create("keepalive", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener(() => { pollLoop(); });
chrome.runtime.onStartup.addListener(() => { pollLoop(); });
chrome.runtime.onInstalled.addListener(() => { pollLoop(); });

// Popup talks to us for status + to (re)start after saving a code.
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.type === "ping") {
    (async () => {
      const { token } = await getCfg();
      const port = token ? await findBridge(token) : null;
      sendResponse({ connected: !!port, port, hasToken: !!token });
    })();
    return true;   // async response
  }
  if (msg && msg.type === "start") {
    pollLoop();
    sendResponse({ ok: true });
    return true;
  }
  return false;
});

pollLoop();
