#!/usr/bin/env node
/* Runtime network-isolation test for the PREVIEW build (tools/preview/build_preview.py).
 *
 * Loads every preview page in Chromium (service workers blocked) and records every request the
 * page attempts, before any routing. Only exact same-origin requests are served; everything else is
 * aborted and recorded. On every page with a form it then tries every submission path:
 *   submit button click · Enter in a field · form.submit() · form.requestSubmit() · synthetic submit
 *   event · NATIVE form.submit() from a clean iframe realm (bypasses the JS guard; CSP must block)
 * and every exfiltration path: fetch POST same-origin, fetch to analytics, XHR POST, sendBeacon to a
 * CRM backend, WebSocket, service-worker registration, NATIVE fetch from a clean iframe realm.
 *
 * FAILS when: any non-GET request is issued; any request goes to a non-allowlisted external origin;
 * any request matches a production analytics / Netlify / CRM endpoint; a page navigates away after
 * a submission attempt; the GA opt-out flag, CSP or guard is missing; a service worker registers.
 * The reviewed font origins may be *attempted* (they are still aborted here).
 *
 * Usage: node tools/qa/preview_isolation_test.js http://127.0.0.1:8898 [--site dist/preview] [--out qa-out/public]
 */
'use strict';
const fs = require('fs'); const path = require('path'); const { spawnSync } = require('child_process');
let pw; try { pw = require('playwright'); } catch { pw = require('/opt/node22/lib/node_modules/playwright'); }
const { sameOrigin, originOf } = require('./lib/origin');

const BASE = (process.argv[2] || 'http://127.0.0.1:8898').replace(/\/$/, '');
const ARG = k => process.argv.includes(k) ? process.argv[process.argv.indexOf(k) + 1] : null;
const SITE = ARG('--site') || path.resolve(__dirname, '..', '..', 'dist/preview');
const OUT = ARG('--out') || 'qa-out/public';
const ALLOWED_EXTERNAL = new Set(['https://fonts.googleapis.com', 'https://fonts.gstatic.com']);
const DENY = [/googletagmanager\.com/, /google-analytics\.com/, /analytics\.google\.com/, /doubleclick\.net/, /\.supabase\.co/,
  /script\.google(usercontent)?\.com/, /web3forms\.com/, /formspree\.io/, /api\.netlify\.com/, /\.netlify\/functions/, /zapier\.com/, /make\.com/];
const GA_ID = 'G-5ES3486Y57';

const routes = JSON.parse(spawnSync('python3', ['-I', path.join(__dirname, 'discover_routes.py'), SITE, '--json'], { encoding: 'utf8' }).stdout)
  .map(r => r.path).filter(p => !/\.(txt|xml)$/.test(p));

(async () => {
  const browser = await pw.chromium.launch();
  const ctx = await browser.newContext({ serviceWorkers: 'block', viewport: { width: 1280, height: 900 } });
  const fails = []; const seen = []; let formPages = 0, attempts = 0;
  ctx.on('request', rq => seen.push({ url: rq.url(), method: rq.method(), type: rq.resourceType(), nav: rq.isNavigationRequest() }));
  await ctx.route('**/*', r => sameOrigin(r.request().url(), BASE) ? r.continue() : r.abort('blockedbyclient'));

  const judge = (from, list) => {
    for (const q of list) {
      if (q.url.startsWith('data:') || q.url.startsWith('blob:')) continue;
      if (q.method !== 'GET') fails.push(`${from}: ${q.method} request issued to ${q.url}`);
      if (DENY.some(rx => rx.test(q.url))) fails.push(`${from}: production endpoint requested ${q.url}`);
      const o = originOf(q.url);
      if (!sameOrigin(q.url, BASE) && !ALLOWED_EXTERNAL.has(o)) fails.push(`${from}: external request to ${o}`);
    }
  };

  for (const route of routes) {
    const page = await ctx.newPage(); const start = seen.length;
    const resp = await page.goto(BASE + route, { waitUntil: 'load' });
    if (!resp || resp.status() !== 200) { fails.push(`${route}: status ${resp && resp.status()}`); await page.close(); continue; }
    await page.waitForTimeout(100);
    const st = await page.evaluate(id => ({
      ga: window['ga-disable-' + id] === true, dl: Array.isArray(window.dataLayer) && window.dataLayer.length === 0,
      csp: !!document.querySelector('meta[http-equiv="Content-Security-Policy"]'), guard: Array.isArray(window.__akPreviewBlocked),
      forms: document.forms.length }), GA_ID);
    if (!st.ga) fails.push(`${route}: GA opt-out flag missing`);
    if (!st.dl) fails.push(`${route}: dataLayer received events`);
    if (!st.csp) fails.push(`${route}: CSP meta missing`);
    if (!st.guard) fails.push(`${route}: runtime guard missing`);
    if (st.forms) {
      formPages++;
      const url0 = page.url();
      await page.evaluate(() => { for (const el of document.querySelectorAll('form input, form textarea, form select')) {
        if (el.type === 'hidden' || el.name === 'bot-field') continue;
        if (el.type === 'checkbox' || el.type === 'radio') el.checked = true; else if (el.tagName === 'SELECT') el.selectedIndex = el.options.length - 1;
        else el.value = el.type === 'email' ? 'preview@example.invalid' : 'preview test'; } });
      const btn = await page.$('form [type=submit], form button:not([type=button])');
      if (btn) { await btn.click({ timeout: 3000 }).catch(() => {}); attempts++; }
      const field = await page.$('form input[type=text], form input[type=email]');
      if (field) { await field.press('Enter').catch(() => {}); attempts++; }
      attempts += await page.evaluate(async () => {
        const f = document.forms[0]; let n = 0; const tryit = async fn => { n++; try { await fn(); } catch (e) { /* expected */ } };
        await tryit(() => f.submit());
        await tryit(() => f.requestSubmit());
        await tryit(() => f.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
        await tryit(() => fetch('/', { method: 'POST', body: 'form-name=akstudio-contact' }));
        await tryit(() => fetch('https://www.google-analytics.com/g/collect?v=2'));
        await tryit(() => { const x = new XMLHttpRequest(); x.open('POST', '/'); x.send('a=1'); });
        await tryit(() => navigator.sendBeacon('https://example.supabase.co/rest/v1/leads', '{}'));
        await tryit(() => new WebSocket('wss://example.supabase.co/realtime'));
        await tryit(() => navigator.serviceWorker && navigator.serviceWorker.register('/sw.js'));
        // clean realm: native APIs that the JS guard did not patch -> the CSP must stop them
        const ifr = document.createElement('iframe'); document.body.appendChild(ifr); const w = ifr.contentWindow;
        await tryit(() => w.HTMLFormElement.prototype.submit.call(f));
        await tryit(() => w.fetch('https://example.supabase.co/rest/v1/leads', { method: 'POST', body: '{}' }));
        await tryit(() => w.fetch('https://www.google-analytics.com/g/collect?v=2'));
        return n;
      });
      await page.waitForTimeout(600);
      if (page.url() !== url0) fails.push(`${route}: navigated to ${page.url()} after submission attempts`);
      const blocked = await page.evaluate(() => (window.__akPreviewBlocked || []).length).catch(() => 0);
      if (blocked < 9) fails.push(`${route}: runtime guard recorded only ${blocked} blocked attempts`);
      const sw = await page.evaluate(async () => navigator.serviceWorker ? (await navigator.serviceWorker.getRegistrations()).length : 0).catch(() => 0);
      if (sw) fails.push(`${route}: service worker registered`);
    }
    judge(route, seen.slice(start));
    await page.close();
  }
  await browser.close();
  const ext = [...new Set(seen.filter(q => !sameOrigin(q.url, BASE) && !q.url.startsWith('data:')).map(q => originOf(q.url)))];
  const summary = { base: BASE, pages: routes.length, form_pages: formPages, submission_and_exfiltration_attempts: attempts,
    requests: seen.length, non_get: seen.filter(q => q.method !== 'GET').length, external_origins_attempted: ext, failures: fails };
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(path.join(OUT, 'preview_isolation.json'), JSON.stringify(summary, null, 1));
  console.log(`preview isolation: ${routes.length} pages, ${formPages} form pages, ${attempts} submission/exfiltration attempts, ` +
    `${seen.length} requests (${summary.non_get} non-GET), external origins attempted: ${ext.join(' ') || 'none'}`);
  console.log(`${fails.length} failures`); fails.slice(0, 60).forEach(f => console.log('  FAIL ' + f));
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
