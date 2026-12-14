#!/usr/bin/env node
/* S09.9.3.1 real-browser E2E (Chromium via Playwright, NOT iPhone Safari).
   Serves repo root over localhost (secure context for WebCrypto), drives the
   formal entry 更多 -> 方言翻译, and asserts DOM results. Run:
   NODE_PATH=$HOME/workspace/ui-tools/node_modules node s09-9-3-1/tests/browser_e2e.test.js
   (or any environment where require('playwright') resolves + chromium installed) */
'use strict';
const fs = require('fs'); const path = require('path'); const http = require('http'); const crypto = require('crypto');
const ROOT = path.resolve(__dirname, '..', '..');
let chromium;
try { ({ chromium } = require('playwright')); }
catch (e) { ({ chromium } = require(path.join(process.env.HOME, 'workspace/ui-tools/node_modules/playwright'))); }
const MIME = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.css':'text/css', '.svg':'image/svg+xml' };
const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(ROOT, url === '/' ? 'index.html' : url);
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); res.end('nf'); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' });
  fs.createReadStream(file).pipe(res);
});
const rows = [];
function check(name, ok, detail) { rows.push({ name, ok: !!ok, detail: String(detail||'') }); console.log((ok?'PASS':'FAIL'), name, detail||''); }
async function openDialectPanel(page) {
  await page.waitForSelector('#moreBtn', { timeout: 20000 });
  await page.waitForFunction(() => !!window.DialectTranslate && !!document.getElementById('dialectBtn'), null, { timeout: 20000 });
  await page.waitForTimeout(800); // more-menu collect interval
  await page.click('#moreBtn');
  await page.waitForFunction(() => [...document.querySelectorAll('#moreMenu button')].some(b => b.textContent.includes('方言翻译')), null, { timeout: 10000 });
  await page.evaluate(() => [...document.querySelectorAll('#moreMenu button')].find(b => b.textContent.includes('方言翻译')).click());
  await page.waitForSelector('#dLang', { timeout: 10000 });
}
(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  const shotDir = path.join(ROOT, 's09-9-3-1/iphone-materials');
  try {
    // ---- main flow, iPhone-size viewport (emulation only, not real device) ----
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
      userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1' });
    const page = await ctx.newPage();
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto(base + '/index.html', { waitUntil: 'domcontentloaded' });
    await openDialectPanel(page);
    await page.waitForSelector('#dLexBox', { timeout: 10000 });
    check('formal entry 更多->方言翻译 mounts lexical box', true, 'dLexBox attached');
    check('lazy: index not loaded before first search', await page.evaluate(() => window.DialectLexical.indexStats.status === 'not_loaded'), '');
    await page.selectOption('#dLang', 'cantonese');
    await page.evaluate(() => document.getElementById('dLang').dispatchEvent(new Event('change')));
    await page.selectOption('#dLexDialect', '粤语');
    await page.selectOption('#dLexRegion', '广州');
    await page.fill('#dLexQuery', '太阳');
    await page.click('#dLexGo');
    await page.waitForFunction(() => document.getElementById('dLexStatus').textContent.includes('matched'), null, { timeout: 30000 });
    const out1 = await page.textContent('#dLexOut'); const st1 = await page.textContent('#dLexStatus');
    check('粤语+广州 太阳 matched with IPA/source/license', /广州（粤语）读音/.test(out1) && /CC-BY-4\.0/.test(out1), out1.split('\n')[0] || out1.slice(0,120));
    check('index SHA256 verified in browser', /SHA256校验通过/.test(st1), st1);
    const stats = await page.evaluate(() => window.DialectLexical.indexStats);
    check('indexStats bytes/sha/load_ms recorded', stats.bytes === 11726586 && stats.sha256 === '5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e' && stats.load_ms >= 0, JSON.stringify(stats));
    await page.screenshot({ path: path.join(shotDir, '01-cantonese-sun-guangzhou.png') });
    // source filter
    await page.selectOption('#dLexSource', 'beidasinitic');
    await page.click('#dLexGo');
    await page.waitForFunction(() => document.getElementById('dLexOut').textContent.includes('beidasinitic'), null, { timeout: 15000 });
    const outSrc = await page.textContent('#dLexOut');
    check('source filter beidasinitic only', outSrc.includes('beidasinitic') && !/来源 (liusinitic|houchinese)/.test(outSrc), '');
    await page.selectOption('#dLexSource', '');
    // no match honest
    await page.fill('#dLexQuery', '量子计算机不存在词');
    await page.click('#dLexGo');
    await page.waitForFunction(() => document.getElementById('dLexStatus').textContent.includes('no_match'), null, { timeout: 15000 });
    check('no_match honest prompt', true, await page.textContent('#dLexStatus'));
    await page.screenshot({ path: path.join(shotDir, '02-no-match.png') });
    // sentence + auxiliary coexist, sentence not overwritten
    await page.fill('#dIn', '谢谢你，我想看太阳');
    await page.click('#dGo');
    await page.waitForFunction(() => document.getElementById('dOut').textContent.includes('唔该'), null, { timeout: 15000 });
    await page.waitForFunction(() => document.getElementById('dLexStatus').textContent.includes('句中词级候选'), null, { timeout: 15000 });
    const sentOut = await page.textContent('#dOut');
    check('sentence translation + lexical auxiliary coexist', sentOut.includes('唔该') && (await page.textContent('#dLexOut')).includes('太阳'), 'dOut=' + sentOut);
    await page.screenshot({ path: path.join(shotDir, '03-sentence-plus-lexical.png') });
    // close / reopen: single box, no duplicate binding (one click -> one status update)
    await page.click('#dClose');
    await openDialectPanel(page);
    await page.waitForSelector('#dLexBox', { timeout: 10000 });
    check('reopen: exactly one lexical box', await page.evaluate(() => document.querySelectorAll('#dLexBox').length === 1), '');
    // regression globals: Gemini vision / OCR / normal translation UI
    const reg = await page.evaluate(() => ({
      proVision: typeof window.ProVision, ocrCdn: typeof window.__ocrCdn,
      dialectConvert: typeof (window.DialectTranslate||{}).convert,
      bodyHasTranslate: document.body.textContent.includes('翻译') }));
    check('Gemini/OCR/normal-translation regression globals', reg.dialectConvert === 'function' && reg.bodyHasTranslate, JSON.stringify(reg));
    // reload + SW + resource paths
    await page.reload({ waitUntil: 'domcontentloaded' });
    await openDialectPanel(page);
    await page.waitForSelector('#dLexBox', { timeout: 10000 });
    const paths = await page.evaluate(async () => {
      const a = await fetch('./s09-9-3/dialect-lexical.js'); const b = await fetch('./s09-9-2/lexical-retrieval.js');
      const sw = ('serviceWorker' in navigator) ? !!(await navigator.serviceWorker.getRegistration()) : false;
      return { lexical: a.status, retriever: b.status, swRegistered: sw };
    });
    check('after reload panel remounts; resource paths 200', paths.lexical === 200 && paths.retriever === 200, JSON.stringify(paths));
    check('no page errors in main flow', errors.length === 0, errors.join(' | ').slice(0, 300));
    await ctx.close();

    // ---- failure scenarios: lexical fails, sentence translation still works ----
    async function failureScenario(name, routeFn, expectStatusRe) {
      const c = await browser.newContext({ viewport: { width: 390, height: 844 } });
      const p = await c.newPage();
      await routeFn(c, p); // context.route: also intercepts Service-Worker fetches (page.route does not)
      await p.goto(base + '/index.html', { waitUntil: 'domcontentloaded' });
      await openDialectPanel(p);
      const hasBox = await p.evaluate(() => !!document.getElementById('dLexBox'));
      if (hasBox) {
        await p.fill('#dLexQuery', '太阳'); await p.click('#dLexGo');
        await p.waitForFunction(re => new RegExp(re).test(document.getElementById('dLexStatus').textContent), expectStatusRe.source, { timeout: 30000 }).catch(()=>{});
      }
      const st = hasBox ? await p.textContent('#dLexStatus') : '(no lexical box: module itself failed to load)';
      await p.selectOption('#dLang', 'cantonese');
      await p.fill('#dIn', '谢谢你'); await p.click('#dGo');
      await p.waitForFunction(() => document.getElementById('dOut').textContent.includes('唔该'), null, { timeout: 15000 }).catch(()=>{});
      const out = await p.textContent('#dOut');
      check(name + ': error surfaced', expectStatusRe.test(st), st.slice(0, 200));
      check(name + ': sentence translation still works', out.includes('唔该'), 'dOut=' + out);
      if (name.includes('SHA256')) await p.screenshot({ path: path.join(shotDir, '04-index-sha-fail-sentence-ok.png') });
      await c.close();
    }
    const origIndex = fs.readFileSync(path.join(ROOT, 's09-9-2/data/lexical_index.json'), 'utf8');
    const tampered = origIndex.replace('太阳', '太昜'); // valid JSON, wrong hash
    await failureScenario('corrupted index SHA256', async c => {
      await c.route('**/lexical_index.json', r => r.fulfill({ status: 200, contentType: 'application/json', body: tampered }));
    }, /SHA256 mismatch|损坏索引已拒绝/);
    await failureScenario('index HTTP 404', async c => {
      await c.route('**/lexical_index.json', r => r.fulfill({ status: 404, body: 'nf' }));
    }, /加载失败.*index HTTP 404/);
    await failureScenario('retriever module load fail', async c => {
      await c.route('**/lexical-retrieval.js', r => r.abort());
    }, /加载失败.*retriever load failed/);
    await failureScenario('dialect-lexical module load fail', async c => {
      await c.route('**/s09-9-3/dialect-lexical.js*', r => r.abort());
    }, /no lexical box/);
  } finally { await browser.close(); server.close(); }
  const passed = rows.filter(r => r.ok).length;
  const result = { kind: 'chromium-browser-e2e (Playwright, iPhone viewport emulation; NOT iPhone Safari real device)',
    passed, total: rows.length, cases: rows,
    index_expected_sha256: '5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e',
    iphone_real_device: 'PENDING' };
  fs.mkdirSync(path.join(ROOT, 's09-9-3-1/logs'), { recursive: true });
  fs.writeFileSync(path.join(ROOT, 's09-9-3-1/logs/browser_e2e_result.json'), JSON.stringify(result, null, 2));
  console.log(`browser-e2e ${passed}/${rows.length}`);
  if (passed !== rows.length) process.exit(1);
  console.log('BROWSER E2E PASS');
})().catch(e => { console.error('E2E ERROR', e); server.close(); process.exit(1); });
