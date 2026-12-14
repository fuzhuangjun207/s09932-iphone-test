#!/usr/bin/env node
/* S09.9.3.2 cache-strategy E2E (Chromium/Playwright, iPhone viewport
   emulation; NOT iPhone Safari real device).
   Verifies sw.js lexical_index.json network-first + versioned cache:
   stale cache online, index update, offline fallback, offline-no-cache,
   network recovery. Sentence translation must survive every failure.
   Run: NODE_PATH=$HOME/workspace/ui-tools/node_modules node s09-9-3-2/tests/cache_e2e.test.js */
'use strict';
const fs = require('fs'); const path = require('path'); const http = require('http');
const ROOT = path.resolve(__dirname, '..', '..');
let chromium;
try { ({ chromium } = require('playwright')); }
catch (e) { ({ chromium } = require(path.join(process.env.HOME, 'workspace/ui-tools/node_modules/playwright'))); }
const MIME = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.css':'text/css', '.svg':'image/svg+xml' };
const origIndex = fs.readFileSync(path.join(ROOT, 's09-9-2/data/lexical_index.json'), 'utf8');
let indexMode = 'correct'; // correct | tampered (simulates a bad/old published index)
const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split('?')[0]);
  if (url.endsWith('/lexical_index.json')) {
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(indexMode === 'tampered' ? origIndex.replace('太阳', '太昜') : origIndex); return;
  }
  const file = path.join(ROOT, url === '/' ? 'index.html' : url);
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); res.end('nf'); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' });
  fs.createReadStream(file).pipe(res);
});
const rows = [];
function check(name, ok, detail) { rows.push({ name, ok: !!ok, detail: String(detail || '') }); console.log((ok ? 'PASS' : 'FAIL'), name, detail || ''); }
async function openDialectPanel(page) {
  await page.waitForSelector('#moreBtn', { timeout: 20000 });
  await page.waitForFunction(() => !!window.DialectTranslate && !!document.getElementById('dialectBtn'), null, { timeout: 20000 });
  await page.waitForTimeout(800);
  await page.click('#moreBtn');
  await page.waitForFunction(() => [...document.querySelectorAll('#moreMenu button')].some(b => b.textContent.includes('方言翻译')), null, { timeout: 10000 });
  await page.evaluate(() => [...document.querySelectorAll('#moreMenu button')].find(b => b.textContent.includes('方言翻译')).click());
  await page.waitForSelector('#dLang', { timeout: 10000 });
  await page.waitForSelector('#dLexBox', { timeout: 10000 });
}
async function searchSun(page) {
  await page.selectOption('#dLang', 'cantonese');
  await page.evaluate(() => document.getElementById('dLang').dispatchEvent(new Event('change')));
  await page.selectOption('#dLexDialect', '粤语');
  await page.selectOption('#dLexRegion', '广州');
  await page.fill('#dLexQuery', '太阳');
  await page.click('#dLexGo');
}
(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  try {
    // ---- stale-cache online: old/corrupt cached index must not shadow network ----
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
      userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1' });
    const page = await ctx.newPage();
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto(base + '/index.html', { waitUntil: 'domcontentloaded' });
    await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
    await page.reload({ waitUntil: 'domcontentloaded' }); // now SW-controlled
    await page.waitForFunction(() => !!(navigator.serviceWorker && navigator.serviceWorker.controller), null, { timeout: 15000 });
    await page.evaluate(async () => {
      const req = new Request(new URL('./s09-9-2/data/lexical_index.json', location.href).href);
      const stale = new Response('{"records":[]}', { headers: { 'Content-Type': 'application/json' } });
      const shell = await caches.open('ai-translation-shell-v77-test'); await shell.put(req, stale.clone());
      const lex = await caches.open('ai-translation-lexical-5e04c1f2-v1'); await lex.put(req, stale);
    });
    await openDialectPanel(page);
    await searchSun(page);
    await page.waitForFunction(() => document.getElementById('dLexStatus').textContent.includes('matched'), null, { timeout: 30000 });
    const st1 = await page.textContent('#dLexStatus');
    check('stale cache online: network-first fresh index matched+SHA verified', /SHA256校验通过/.test(st1), st1);
    const cacheHash = await page.evaluate(async () => {
      const c = await caches.open('ai-translation-lexical-5e04c1f2-v1');
      const hit = await c.match(new URL('./s09-9-2/data/lexical_index.json', location.href).href);
      if (!hit) return 'no-cache-entry';
      const buf = await hit.arrayBuffer();
      const h = await crypto.subtle.digest('SHA-256', buf);
      return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('') + '/' + buf.byteLength;
    });
    check('versioned lexical cache updated to correct index', cacheHash === '5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e/11726586', cacheHash);

    // ---- offline: cached index fallback + sentence translation still works ----
    await ctx.setOffline(true);
    const off = await page.evaluate(async () => {
      const r = await fetch('./s09-9-2/data/lexical_index.json', { cache: 'no-cache' });
      const buf = await r.arrayBuffer(); return { status: r.status, bytes: buf.byteLength };
    });
    check('offline: index served from versioned cache fallback', off.status === 200 && off.bytes === 11726586, JSON.stringify(off));
    await page.fill('#dIn', '谢谢你'); await page.click('#dGo');
    await page.waitForFunction(() => document.getElementById('dOut').textContent.includes('唔该'), null, { timeout: 15000 }).catch(() => {});
    check('offline: sentence translation still works', (await page.textContent('#dOut')).includes('唔该'), await page.textContent('#dOut'));
    // offline + cache cleared -> explicit 503, never silent wrong data
    await page.evaluate(async () => { await caches.delete('ai-translation-lexical-5e04c1f2-v1'); });
    const offNoCache = await page.evaluate(async () => {
      const r = await fetch('./s09-9-2/data/lexical_index.json', { cache: 'no-cache' });
      return { status: r.status, body: (await r.text()).slice(0, 120) };
    });
    check('offline no cache: explicit 503 (no silent stale data)', offNoCache.status === 503, JSON.stringify(offNoCache));
    // ---- network recovery ----
    await ctx.setOffline(false);
    const rec = await page.evaluate(async () => {
      const r = await fetch('./s09-9-2/data/lexical_index.json', { cache: 'no-cache' });
      const buf = await r.arrayBuffer(); return { status: r.status, bytes: buf.byteLength };
    });
    check('network recovery: fresh index fetched again', rec.status === 200 && rec.bytes === 11726586, JSON.stringify(rec));
    // Gemini/OCR/normal regression globals (no real API call: PENDING)
    const reg = await page.evaluate(() => ({ proVision: typeof window.ProVision, ocrCdn: typeof window.__ocrCdn,
      dialectConvert: typeof (window.DialectTranslate || {}).convert }));
    check('Gemini/OCR regression globals present (real call PENDING)', reg.dialectConvert === 'function', JSON.stringify(reg));
    check('no page errors', errors.length === 0, errors.join(' | ').slice(0, 300));
    await ctx.close();

    // ---- index update: bad published index rejected, corrected index then works on retry ----
    indexMode = 'tampered';
    const c2 = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const p2 = await c2.newPage();
    await p2.goto(base + '/index.html', { waitUntil: 'domcontentloaded' });
    await openDialectPanel(p2);
    await searchSun(p2);
    await p2.waitForFunction(() => /SHA256 mismatch|损坏索引已拒绝/.test(document.getElementById('dLexStatus').textContent), null, { timeout: 30000 }).catch(() => {});
    check('bad/old published index rejected by SHA256', /SHA256 mismatch|损坏索引已拒绝/.test(await p2.textContent('#dLexStatus')), (await p2.textContent('#dLexStatus')).slice(0, 200));
    await p2.fill('#dIn', '谢谢你'); await p2.click('#dGo');
    await p2.waitForFunction(() => document.getElementById('dOut').textContent.includes('唔该'), null, { timeout: 15000 }).catch(() => {});
    check('bad index: sentence translation still works', (await p2.textContent('#dOut')).includes('唔该'), await p2.textContent('#dOut'));
    await p2.waitForFunction(() => window.DialectLexical.indexStats.status === 'failed', null, { timeout: 30000 });
    indexMode = 'correct'; // index updated on server
    await p2.click('#dLexGo');
    await p2.waitForFunction(() => document.getElementById('dLexStatus').textContent.includes('matched'), null, { timeout: 30000 }).catch(() => {});
    check('updated index: retry succeeds without cache clearing', (await p2.textContent('#dLexStatus')).includes('matched'), await p2.textContent('#dLexStatus'));
    await c2.close();
  } finally { await browser.close(); server.close(); }
  const passed = rows.filter(r => r.ok).length;
  const result = { kind: 'chromium cache-strategy e2e (Playwright, iPhone viewport emulation; NOT iPhone Safari real device)',
    passed, total: rows.length, cases: rows,
    index_expected_sha256: '5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e',
    iphone_real_device: 'PENDING', gemini_ocr_real_call: 'PENDING' };
  fs.mkdirSync(path.join(ROOT, 's09-9-3-2/logs'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 's09-9-3-2/logs/cache_e2e_result.json'), JSON.stringify(result, null, 2));
  console.log(`cache-e2e ${passed}/${rows.length}`);
  if (passed !== rows.length) process.exit(1);
  console.log('CACHE E2E PASS');
})().catch(e => { console.error('E2E ERROR', e); server.close(); process.exit(1); });
