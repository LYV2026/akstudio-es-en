#!/usr/bin/env node
/* AK Studio QA — browser checks against a LOCAL preview (all non-local requests are blocked, so
 * no analytics or third-party calls are ever made). Checks, per route:
 *   integrity  : HTTP status, broken internal links, missing same-origin assets, JS page errors
 *   forms      : Netlify form `akstudio-contact` schema on its pages
 *   responsive : page-level horizontal scroll + overflowing elements at 375 / 768 / 1440 px
 *   a11y       : built-in rules (lang, alt, labels, accessible names, duplicate ids, heading order,
 *                main landmark, zoom blocking, positive tabindex, target size < 24px, text contrast)
 *   axe        : optional (@axe-core/playwright, CI only) — report, non-blocking
 *   perf       : requests, bytes, DCL, load, LCP, CLS for key pages (mobile + desktop)
 * Baselines in tools/qa/baselines/*.json (recorded on production baseline 10fe075). FAILS when a
 * count gets worse than its baseline, a page-level scroll appears, an integrity error appears, or
 * perf bytes/requests/CLS exceed tolerance. `--update` rewrites the baselines.
 * Usage: node tools/qa/browser_check.js http://127.0.0.1:8899 [--site site | --routes routes.json] [--update] [--out qa-out/public]
 * Service workers are blocked; only exact same-origin requests are allowed (lib/origin.js).
 */
'use strict';
const fs = require('fs'); const path = require('path');
let pw; try { pw = require('playwright'); } catch { pw = require('/opt/node22/lib/node_modules/playwright'); }
let axe = null; try { axe = require('@axe-core/playwright'); } catch { /* optional */ }
const { sameOrigin } = require('./lib/origin');
const { spawnSync } = require('child_process');

const BASE = (process.argv[2] || 'http://127.0.0.1:8899').replace(/\/$/, '');
const ARG = k => process.argv.includes(k) ? process.argv[process.argv.indexOf(k) + 1] : null;
const UPDATE = process.argv.includes('--update');
const OUT = ARG('--out') || 'qa-out/public';
const ROOT = path.resolve(__dirname, '..', '..');
const BDIR = path.join(__dirname, 'baselines');
const VIEWPORTS = { mobile: { width: 375, height: 812 }, tablet: { width: 768, height: 1024 }, desktop: { width: 1440, height: 900 } };
const PERF_PAGES = ['/', '/en/', '/ru/', '/contacto', '/orientacion', '/guanacaste-inversion-boutique/', '/comprar-lote-playa-airbnb-costa-rica', '/blog-list'];
const FORM = { name: 'akstudio-contact', pages: ['/', '/en/', '/ru/', '/contacto', '/en/contacto', '/ru/contacto'] };
const PERF_TOL = { bytes: 1.10, requests: 3, cls: 0.05 };

// Routes: discovered from the site directory + sitemap + historical reference (tools/qa/discover_routes.py),
// so new pages are covered automatically. --routes FILE uses a pre-generated list instead.
const discovered = ARG('--routes') ? JSON.parse(fs.readFileSync(ARG('--routes'), 'utf8'))
  : JSON.parse(spawnSync('python3', ['-I', path.join(__dirname, 'discover_routes.py'), ARG('--site') || path.join(ROOT, 'site'), '--json'], { encoding: 'utf8' }).stdout);
const routes = discovered.map(r => r.path);
// For routes without a baseline (new pages) these rules must be zero; counted rules are reported.
const STRICT_RULES = ['html_lang_missing', 'img_missing_alt', 'input_no_label', 'control_no_name', 'duplicate_id', 'h1_count_not_1', 'no_main_landmark', 'zoom_blocked', 'positive_tabindex'];

// ---------- in-page rule set (runs in the browser) ----------
function pageAudit() {
  const q = s => [...document.querySelectorAll(s)];
  const vis = e => { const r = e.getBoundingClientRect(); const st = getComputedStyle(e); return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none'; };
  const name = e => (e.getAttribute('aria-label') || '').trim() || (e.getAttribute('aria-labelledby') && document.getElementById(e.getAttribute('aria-labelledby'))?.textContent.trim()) || e.textContent.trim() || [...e.querySelectorAll('img[alt]')].map(i => i.alt).join('').trim() || (e.getAttribute('title') || '').trim();
  const lum = c => { const m = c.match(/[\d.]+/g); if (!m) return null; const [r, g, b] = m.slice(0, 3).map(v => { v = v / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const alpha = c => { const m = c.match(/[\d.]+/g); return m && m.length > 3 ? +m[3] : 1; };
  const bgOf = el => { for (let e = el; e; e = e.parentElement) { const st = getComputedStyle(e); if (st.backgroundImage && st.backgroundImage !== 'none') return null; if (alpha(st.backgroundColor) >= 0.95) return st.backgroundColor; } return 'rgb(255,255,255)'; };
  const r = {};
  r.html_lang_missing = document.documentElement.lang ? 0 : 1;
  r.img_missing_alt = q('img').filter(i => !i.hasAttribute('alt')).length;
  r.input_no_label = q('input:not([type=hidden]):not([type=submit]):not([type=button]),select,textarea').filter(i => {
    if (i.closest('[hidden],.hidden-field') || i.name === 'bot-field') return false;
    return !(i.labels && i.labels.length) && !i.getAttribute('aria-label') && !i.getAttribute('aria-labelledby') && !i.getAttribute('title');
  }).length;
  r.control_no_name = q('a[href],button,[role=button]').filter(e => vis(e) && !name(e)).length;
  const ids = q('[id]').map(e => e.id); r.duplicate_id = ids.length - new Set(ids).size;
  let prev = 0, skips = 0; q('h1,h2,h3,h4,h5,h6').filter(vis).forEach(h => { const l = +h.tagName[1]; if (prev && l > prev + 1) skips++; prev = l; }); r.heading_skip = skips;
  r.h1_count_not_1 = q('h1').filter(vis).length === 1 ? 0 : 1;
  r.no_main_landmark = document.querySelector('main,[role=main]') ? 0 : 1;
  const vp = document.querySelector('meta[name=viewport]')?.content || '';
  r.zoom_blocked = /user-scalable\s*=\s*(no|0)|maximum-scale\s*=\s*1(\.0)?\b/i.test(vp) ? 1 : 0;
  r.positive_tabindex = q('[tabindex]').filter(e => +e.getAttribute('tabindex') > 0).length;
  r.small_target = q('a[href],button,input:not([type=hidden]),select,[role=button]').filter(e => {
    if (!vis(e)) return false; const b = e.getBoundingClientRect();
    if (e.tagName === 'A' && e.closest('p,li') && getComputedStyle(e).display === 'inline') return false; // inline text links exempt (WCAG 2.5.8)
    return b.width < 24 || b.height < 24; }).length;
  let low = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const t = walker.currentNode; const el = t.parentElement;
    if (!el || seen.has(el) || !t.textContent.trim() || !vis(el)) continue; seen.add(el);
    const st = getComputedStyle(el); const bg = bgOf(el); if (!bg) continue;
    const L1 = lum(st.color), L2 = lum(bg); if (L1 === null || L2 === null || alpha(st.color) < 0.95) continue;
    const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const size = parseFloat(st.fontSize); const bold = +st.fontWeight >= 700;
    const need = (size >= 24 || (bold && size >= 18.66)) ? 3 : 4.5;
    if (ratio < need) low++;
  }
  r.low_contrast_text = low;
  return r;
}

function overflowAudit() {
  const vw = document.documentElement.clientWidth;
  const page_scroll = document.documentElement.scrollWidth > vw + 1 ? 1 : 0;
  const inScroller = e => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) { const ox = getComputedStyle(p).overflowX; if (ox === 'auto' || ox === 'scroll' || ox === 'hidden' || ox === 'clip') return true; } return false; };
  const over = [...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right > vw + 1 && getComputedStyle(e).position !== 'fixed' && !inScroller(e); });
  return { page_scroll, overflowing_elements: over.length };
}

(async () => {
  const browser = await pw.chromium.launch();
  const report = { base: BASE, generated: new Date().toISOString(), integrity: { errors: [] }, forms: [], responsive: {}, a11y: {}, axe: {}, perf: {} };
  fs.mkdirSync(path.join(OUT, 'screenshots'), { recursive: true });
  const isLocal = u => sameOrigin(u, BASE);

  async function newPage(vp, extra = {}) {
    const ctx = await browser.newContext({ viewport: vp, reducedMotion: 'reduce', serviceWorkers: 'block', ...extra });
    await ctx.route('**/*', r => isLocal(r.request().url()) ? r.continue() : r.abort());
    return { ctx, page: await ctx.newPage() };
  }

  // ---- integrity + forms + responsive + a11y ----
  const linkTargets = new Set();
  for (const route of routes) {
    for (const [vpName, vp] of Object.entries(VIEWPORTS)) {
      const { ctx, page } = await newPage(vp);
      const errs = [];
      page.on('pageerror', e => errs.push(`pageerror ${route}: ${e.message}`));
      page.on('response', rs => { if (isLocal(rs.url()) && rs.status() >= 400) errs.push(`asset ${rs.status()} ${rs.url().replace(BASE, '')} (from ${route})`); });
      page.on('requestfailed', rq => { if (isLocal(rq.url()) && !/ERR_ABORTED/.test(rq.failure()?.errorText || '')) errs.push(`requestfailed ${rq.url().replace(BASE, '')} (from ${route}): ${rq.failure()?.errorText}`); });
      const resp = await page.goto(BASE + route, { waitUntil: 'load' });
      if (!resp || resp.status() !== 200) errs.push(`status ${route}: ${resp && resp.status()}`);
      await page.waitForTimeout(150);
      if (vpName === 'desktop') {
        (await page.$$eval('a[href]', as => as.map(a => a.href))).filter(isLocal).forEach(h => linkTargets.add(new URL(h).pathname));
        const forms = await page.$$eval('form', fs_ => fs_.map(f => ({ name: f.getAttribute('name'), fields: [...f.elements].map(e => e.name).filter(Boolean) })));
        if (FORM.pages.includes(route)) report.forms.push({ route, forms });
        (report.a11y[route] = report.a11y[route] || {}).desktop = await page.evaluate(pageAudit);
        if (axe) { try { const res = await new axe.default({ page }).analyze(); report.axe[route] = res.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length })); } catch (e) { report.axe[route] = 'axe-error: ' + e.message; } }
      }
      if (vpName === 'mobile') (report.a11y[route] = report.a11y[route] || {}).mobile = await page.evaluate(pageAudit);
      report.responsive[`${route} @${vpName}`] = await page.evaluate(overflowAudit);
      if (['/', '/en/', '/ru/', '/contacto', '/orientacion', '/guanacaste-inversion-boutique/'].includes(route)) {
        await page.screenshot({ path: path.join(OUT, 'screenshots', `${vpName}${route.replace(/\//g, '_') || '_'}.png`), fullPage: false });
      }
      report.integrity.errors.push(...errs);
      await ctx.close();
    }
  }
  // links discovered but not in the reference set
  for (const p of linkTargets) {
    if (routes.includes(p)) continue;
    const r = await fetch(BASE + p, { redirect: 'manual' });
    if (r.status >= 400) report.integrity.errors.push(`broken link target ${p}: ${r.status}`);
  }
  // form schema
  const fb = JSON.parse(fs.readFileSync(path.join(ROOT, 'tools/baseline/route_cases.json'), 'utf8')).forms;
  for (const f of report.forms) {
    const m = f.forms.filter(x => x.name === FORM.name);
    if (m.length !== 1 || JSON.stringify(m[0].fields) !== JSON.stringify(fb.fields)) report.integrity.errors.push(`form schema ${f.route}: ${JSON.stringify(m)}`);
  }
  if (report.forms.length !== FORM.pages.length) report.integrity.errors.push(`form pages checked ${report.forms.length}/${FORM.pages.length}`);

  // ---- performance (cold cache) ----
  for (const route of PERF_PAGES) {
    for (const vpName of ['mobile', 'desktop']) {
      const { ctx, page } = await newPage(VIEWPORTS[vpName]);
      // bytes actually received (finished requests only; aborted media range requests excluded)
      let requests = 0, bytes = 0, mediaBytes = 0; const pending = [];
      page.on('requestfinished', rq => { if (!isLocal(rq.url())) return; requests++;
        pending.push(rq.sizes().then(sz => { bytes += sz.responseBodySize; if (/\.(mp4|webm)$/.test(rq.url())) mediaBytes += sz.responseBodySize; }).catch(() => {})); });
      await page.addInitScript(() => {
        window.__lcp = 0; window.__cls = 0;
        new PerformanceObserver(l => { for (const e of l.getEntries()) window.__lcp = e.startTime; }).observe({ type: 'largest-contentful-paint', buffered: true });
        new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; }).observe({ type: 'layout-shift', buffered: true });
      });
      await page.goto(BASE + route, { waitUntil: 'load' }); await page.waitForTimeout(800);
      const t = await page.evaluate(() => { const n = performance.getEntriesByType('navigation')[0]; return { dcl_ms: Math.round(n.domContentLoadedEventEnd), load_ms: Math.round(n.loadEventEnd), lcp_ms: Math.round(window.__lcp), cls: +window.__cls.toFixed(3) }; });
      await Promise.all(pending);
      report.perf[`${route} @${vpName}`] = { requests, bytes, media_bytes: mediaBytes, ...t };
      await ctx.close();
    }
  }
  await browser.close();
  fs.writeFileSync(path.join(OUT, 'browser_report.json'), JSON.stringify(report, null, 1));

  // ---- compare with baselines ----
  const files = { a11y: 'a11y_baseline.json', responsive: 'responsive_baseline.json', perf: 'perf_baseline.json' };
  if (UPDATE) {
    fs.mkdirSync(BDIR, { recursive: true });
    for (const [k, f] of Object.entries(files)) fs.writeFileSync(path.join(BDIR, f), JSON.stringify(report[k], null, 1) + '\n');
    console.log(`baselines written (${routes.length} routes × ${Object.keys(VIEWPORTS).length} viewports; perf ${PERF_PAGES.length} pages × 2). integrity errors: ${report.integrity.errors.length}`);
    report.integrity.errors.forEach(e => console.log('  ' + e));
    process.exit(report.integrity.errors.length ? 1 : 0);
  }
  const fails = [], notes = [];
  report.integrity.errors.forEach(e => fails.push('integrity: ' + e));
  const ba = JSON.parse(fs.readFileSync(path.join(BDIR, files.a11y)));
  for (const [route, v] of Object.entries(report.a11y)) for (const vp of ['desktop', 'mobile']) for (const [rule, n] of Object.entries(v[vp] || {})) {
    if (!ba[route]) { if (STRICT_RULES.includes(rule) && n > 0) fails.push(`a11y (new page) ${route} @${vp} ${rule}: ${n}`); else if (n > 0) notes.push(`a11y (new page) ${route} @${vp} ${rule}: ${n}`); continue; }
    const b = ba[route]?.[vp]?.[rule] ?? 0;
    if (n > b) fails.push(`a11y ${route} @${vp} ${rule}: ${n} > baseline ${b}`); else if (n < b) notes.push(`a11y improved ${route} @${vp} ${rule}: ${n} < ${b}`);
  }
  const br = JSON.parse(fs.readFileSync(path.join(BDIR, files.responsive)));
  for (const [k, v] of Object.entries(report.responsive)) {
    const b = br[k] || { page_scroll: 0, overflowing_elements: 0 };
    if (v.page_scroll > b.page_scroll) fails.push(`responsive ${k}: page-level horizontal scroll`);
    if (!br[k] && v.overflowing_elements) { notes.push(`responsive (new page) ${k}: ${v.overflowing_elements} overflowing elements`); continue; }
    if (v.overflowing_elements > b.overflowing_elements) fails.push(`responsive ${k}: overflowing elements ${v.overflowing_elements} > ${b.overflowing_elements}`);
  }
  const bp = JSON.parse(fs.readFileSync(path.join(BDIR, files.perf)));
  for (const [k, v] of Object.entries(report.perf)) {
    const b = bp[k]; if (!b) { notes.push(`perf new page ${k}`); continue; }
    if (v.bytes > b.bytes * PERF_TOL.bytes) fails.push(`perf ${k}: bytes ${v.bytes} > ${Math.round(b.bytes * PERF_TOL.bytes)} (baseline ${b.bytes} +10%)`);
    if (v.requests > b.requests + PERF_TOL.requests) fails.push(`perf ${k}: requests ${v.requests} > baseline ${b.requests} + ${PERF_TOL.requests}`);
    if (v.cls > b.cls + PERF_TOL.cls) fails.push(`perf ${k}: CLS ${v.cls} > baseline ${b.cls} + ${PERF_TOL.cls}`);
  }
  const newRoutes = routes.filter(r => !ba[r]);
  console.log(`browser checks: ${routes.length} routes (${newRoutes.length} without baseline: ${newRoutes.join(' ') || '-'}) × 3 viewports, ${report.forms.length} form pages, ${Object.keys(report.perf).length} perf samples, axe ${axe ? 'ran (report only)' : 'not installed (CI only)'}`);
  console.log(`${fails.length} failures, ${notes.length} notes`);
  fails.forEach(f => console.log('  FAIL ' + f)); notes.slice(0, 20).forEach(n => console.log('  note ' + n));
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
