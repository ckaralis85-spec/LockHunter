/* Lock Hunter — Walled Sites Companion
 * reader.js — the page reader.
 *
 * lhPageReader() runs INSIDE a walled marketplace's rendered search page (it is
 * serialized and injected by the service worker). It must be SELF-CONTAINED —
 * every helper lives inside it — because only the function body is shipped into
 * the page, not the rest of this file. It returns:
 *     { rows: [{title, price, currency, url, location}], captcha: <bool> }
 * The reliable paths are the embedded data (Leboncoin __NEXT_DATA__, JSON-LD).
 * The per-site DOM selectors and the generic anchor+price fallback are
 * best-effort and, like the app's own probes, are verified/tuned in the field.
 */
function lhPageReader() {
  const host = location.hostname.replace(/^www\./, "");
  const abs = (u) => { try { return new URL(u, location.href).href; } catch (e) { return u || ""; } };
  const txt = (el) => (el && el.textContent || "").trim().replace(/\s+/g, " ");

  // ---- CAPTCHA / bot-wall detection ---------------------------------------
  function walled() {
    if (document.querySelector(
        'iframe[src*="captcha-delivery.com"], iframe[src*="geo.captcha-delivery"], ' +
        'iframe[title*="captcha" i], #datadome, [id^="datadome"], [class*="datadome" i]')) {
      return true;
    }
    const body = (document.body &&
                  (document.body.innerText || document.body.textContent) || "").slice(0, 4000);
    const low = body.toLowerCase();
    if (body.length < 600 &&
        /(captcha|verify you are|are you a robot|access denied|you have been blocked|unusual traffic|checking your browser|enable javascript and cookies)/.test(low)) {
      return true;
    }
    return false;
  }
  if (walled()) return { rows: [], captcha: true };

  const rows = [];
  const seenUrls = new Set();
  const push = (title, price, currency, url, location) => {
    title = (title || "").toString().trim().replace(/\s+/g, " ");
    url = abs((url || "").toString().trim());
    if (!title || !url) return;
    if (seenUrls.has(url)) return;
    seenUrls.add(url);
    if (title.length > 200) title = title.slice(0, 200);
    rows.push({
      title: title,
      price: (price == null ? "" : ("" + price)).trim(),
      currency: currency || "",
      url: url,
      location: (location || "").toString().trim()
    });
  };
  const parsePrice = (s) => {
    if (s == null) return { price: "", currency: "" };
    s = ("" + s).slice(0, 400);   // cap length: the price regexes below are
                                  // O(n^2) on a long symbol-less digit run
    s = ("" + s).replace(/ /g, " ");
    let cur = "";
    if (/€|\beur\b/i.test(s)) cur = "EUR";
    else if (/£|\bgbp\b/i.test(s)) cur = "GBP";
    else if (/au\$|\baud\b/i.test(s)) cur = "AUD";
    else if (/\$|\busd\b/i.test(s)) cur = "USD";
    else if (/zł|\bpln\b/i.test(s)) cur = "PLN";
    // The number NEXT TO the currency symbol wins over a stray number
    // elsewhere in the text (e.g. a model/pin number in the title).
    const SYM = "€|£|\\$|zł|kr|EUR|GBP|USD|PLN|AUD|AU\\$";
    let m = s.match(new RegExp("(?:" + SYM + ")\\s*([0-9][0-9.,\\s]*[0-9]|[0-9])", "i"))
         || s.match(new RegExp("([0-9][0-9.,\\s]*[0-9]|[0-9])\\s*(?:" + SYM + ")", "i"));
    let num = m ? m[1] : "";
    if (!num) { const m2 = s.match(/([0-9]+(?:[.,][0-9]{1,2})?)/); num = m2 ? m2[1] : ""; }
    num = num.replace(/[\s.,](?=[0-9]{3}\b)/g, "").replace(",", ".").trim();
    // gumtree.com.au shows a bare "$" (or "AU $") — its listings are always AUD
    if (host.endsWith("gumtree.com.au") && (cur === "" || cur === "USD")) cur = "AUD";
    return { price: num, currency: cur };
  };

  // ---- 1) Leboncoin: ads live in __NEXT_DATA__ (most reliable) -------------
  if (host.endsWith("leboncoin.fr")) {
    try {
      const nd = document.getElementById("__NEXT_DATA__");
      if (nd) {
        const data = JSON.parse(nd.textContent || "{}");
        const pp = ((data.props || {}).pageProps) || {};
        const ads = (pp.searchData && pp.searchData.ads) || pp.ads || [];
        for (const a of ads) {
          let url = a.url || "";
          if (url && !/^https?:/.test(url)) url = "https://www.leboncoin.fr" + url;
          if (!url) url = "https://www.leboncoin.fr/ad/" + (a.list_id || a.id || "");
          let price = "";
          if (Array.isArray(a.price)) price = a.price[0];
          else if (a.price != null) price = a.price;
          const loc = (a.location && (a.location.city || a.location.zipcode)) || "";
          push(a.subject || a.title || "", price, "EUR", url, loc);
        }
      }
    } catch (e) {}
    if (rows.length) return { rows: rows, captcha: false };
  }

  // ---- 2) JSON-LD (Etsy, DoneDeal and many others expose ItemList/Product)-
  try {
    const scripts = document.querySelectorAll('script[type="application/ld+json"]');
    for (const s of scripts) {
      let j;
      try { j = JSON.parse(s.textContent || "null"); } catch (e) { continue; }
      let nodes = Array.isArray(j) ? j : [j];
      // many sites wrap everything in {"@graph":[ ... ]}
      const graph = [];
      for (const n of nodes) { if (n && n["@graph"]) graph.push(...(Array.isArray(n["@graph"]) ? n["@graph"] : [n["@graph"]])); }
      nodes = nodes.concat(graph);
      for (const node of nodes) {
        if (!node) continue;
        const list = node.itemListElement;
        if (list && list.length) {
          for (const el of list) {
            const p = el.item || el;
            if (!p || typeof p !== "object") continue;
            let offer = p.offers || {};
            if (Array.isArray(offer)) offer = offer[0] || {};   // variant products
            const priceStr = (offer.price != null)
              ? (offer.price + " " + (offer.priceCurrency || "")) : "";
            const pr = parsePrice(priceStr);
            push(p.name || "", pr.price || offer.price || "",
                 pr.currency || offer.priceCurrency || "", p.url || el.url || "", "");
          }
        }
      }
    }
  } catch (e) {}
  if (rows.length >= 3) return { rows: rows, captcha: false };

  // ---- 3) Per-site DOM cards (best-effort; field-tuned like the probes) ----
  const SITE = {
    "etsy.com": {
      card: 'div.v2-listing-card, li.wt-list-unstyled__item, a.listing-link',
      title: 'h3, .v2-listing-card__title, [data-listing-card-listing-title]',
      price: '.currency-value, .lc-price, .n-listing-card__price',
      link: 'a.listing-link, a[href*="/listing/"]'
    },
    "allegro.pl": {
      card: 'article',
      title: 'h2 a, [data-role="offer-title"], a[href*="/oferta/"]',
      price: '[aria-label*="zł"], [class*="price"]',
      link: 'a[href*="/oferta/"], a[href*="/listing/"]'
    },
    "gumtree.com.au": {
      card: 'article, div.user-ad-row, a[href*="/s-ad/"]',
      title: '[itemprop="name"], h3, .user-ad-row__title, .user-ad-row-new-design__title',
      price: '[itemprop="price"], .user-ad-price__amount, .user-ad-price-new-design__price',
      link: 'a[href*="/s-ad/"]'
    }
  };
  const key = Object.keys(SITE).find((k) => host.endsWith(k));
  if (key) {
    const cfg = SITE[key];
    let cards = [];
    try { cards = [...document.querySelectorAll(cfg.card)]; } catch (e) { cards = []; }
    for (const card of cards) {
      let a = null;
      try { a = card.matches(cfg.link) ? card : card.querySelector(cfg.link); } catch (e) {}
      if (!a) { try { a = card.matches("a[href]") ? card : card.querySelector("a[href]"); } catch (e) {} }
      const url = a && a.href;
      if (!url) continue;
      let title = txt(card.querySelector(cfg.title));
      if (!title && a) title = a.getAttribute("aria-label") || a.getAttribute("title") || txt(a);
      const pr = parsePrice(txt(card.querySelector(cfg.price)));
      push(title, pr.price, pr.currency, url);
    }
  }
  if (rows.length) return { rows: rows, captcha: false };

  // ---- 4) Generic fallback: listing-shaped anchors + a nearby price -------
  try {
    const anchors = [...document.querySelectorAll("a[href]")].filter((a) => {
      const t = (a.textContent || "").trim();
      return t.length > 8 &&
        /\/(ad|item|listing|oferta|skelbimas|s-ad|annonce|posting|for-sale)s?\//i.test(a.href);
    });
    for (const a of anchors.slice(0, 60)) {
      let price = "", currency = "";
      let node = a;
      for (let i = 0; i < 4 && node; i++) {
        const t = node.textContent || "";
        if (/[€£$]|zł|\bEUR\b|\bPLN\b|\bAUD\b|\bGBP\b/i.test(t)) {
          const pr = parsePrice(t); price = pr.price; currency = pr.currency; break;
        }
        node = node.parentElement;
      }
      push((a.textContent || "").trim().slice(0, 140), price, currency, a.href);
    }
  } catch (e) {}
  // v8.0.3: when NOTHING was found, say what the page looked like. DoneDeal
  // and Skelbiu returned 0 listings on all six queries of a 56-lock hunt and
  // the log could only say "0 listing(s)" — which is the same message a
  // genuinely empty result page produces, so there was no way to tell a stale
  // selector from a soft block without guessing. Three cheap numbers make the
  // next run diagnostic instead: a page with plenty of links but no cards is
  // a selector problem, a short page is a block, and a consent or sign-in
  // wall names itself.
  if (!rows.length) {
    let why = "";
    try {
      const links = document.querySelectorAll("a[href]").length;
      const body = (document.body &&
                    (document.body.innerText || document.body.textContent) || "");
      const low = body.slice(0, 4000).toLowerCase();
      const wall = /(sign in|log ?in|accept all|accept cookies|consent|enable javascript|create an account)/
                     .test(low);
      why = links + " links, " + body.length + " chars"
            + (wall ? ", sign-in/consent wording" : "");
    } catch (e) { why = "page unreadable"; }
    return { rows: rows, captcha: false, why: why };
  }
  return { rows: rows, captcha: false };
}

// Exported for Node unit tests; harmless in the extension (typeof guards it).
if (typeof module !== "undefined" && module.exports) {
  module.exports = { lhPageReader };
}
