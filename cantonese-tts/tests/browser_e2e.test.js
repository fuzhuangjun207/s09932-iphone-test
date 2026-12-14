#!/usr/bin/env node
/* Cantonese TTS remediation E2E (Chromium + mocked speechSynthesis voices).
   This proves ROUTING: Cantonese text is spoken only by a Cantonese voice,
   Mandarin only by a Mandarin voice, and with no Cantonese voice the UI
   reports unavailable instead of downgrading to Mandarin.
   It does NOT prove iPhone Safari / App voices or Guangzhou accent quality:
   real-device + native-speaker checks remain PENDING.
   Run: NODE_PATH=$HOME/workspace/ui-tools/node_modules node cantonese-tts/tests/browser_e2e.test.js */
'use strict';
const fs = require('fs'); const path = require('path'); const http = require('http');
const ROOT = path.resolve(__dirname, '..', '..');
let chromium;
try { ({ chromium } = require('playwright')); }
catch (e) { ({ chromium } = require(path.join(process.env.HOME, 'workspace/ui-tools/node_modules/playwright'))); }
const MIME = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.json':'application/json; charset=utf-8', '.png':'image/png', '.css':'text/css', '.svg':'image/svg+xml', '.wav':'audio/wav' };
const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split('?')[0]);
  const file = path.join(ROOT, url === '/' ? 'index.html' : url);
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); res.end('nf'); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' });
  fs.createReadStream(file).pipe(res);
});
const rows = [];
function check(name, ok, detail) { rows.push({ name, ok: !!ok, detail: String(detail || '') }); console.log((ok ? 'PASS' : 'FAIL'), name, detail || ''); }

function mockVoicesScript(voices) {
  return `(() => {
    const voices = ${JSON.stringify(voices)}.map(v => ({...v, default:false}));
    window.__spoken = [];
    const synth = {
      speaking:false, pending:false, paused:false,
      getVoices: () => voices.slice(),
      speak: (u) => { window.__spoken.push({text:u.text, lang:u.lang, voiceName:u.voice?u.voice.name:null, voiceLang:u.voice?u.voice.lang:null});
        synth.speaking = true;
        setTimeout(()=>{ if(u.onstart) u.onstart(); }, 0);
        setTimeout(()=>{ synth.speaking=false; if(u.onend) u.onend(); }, 30); },
      cancel: () => { synth.speaking=false; },
      pause: () => {}, resume: () => {},
      addEventListener: () => {}, removeEventListener: () => {},
    };
    Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true });
    // Native Utterance.voice setter rejects plain-object mock voices; mock it too.
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; this.lang = ''; this.voice = null; this.rate = 1; this.pitch = 1; } };
  })();`;
}
async function openPanel(page, base) {
  await page.goto(base + '/index.html', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#moreBtn', { timeout: 20000 });
  await page.waitForFunction(() => !!window.DialectTranslate && !!document.getElementById('dialectBtn'), null, { timeout: 20000 });
  await page.waitForTimeout(800);
  await page.click('#moreBtn');
  await page.waitForFunction(() => [...document.querySelectorAll('#moreMenu button')].some(b => b.textContent.includes('方言翻译')), null, { timeout: 10000 });
  await page.evaluate(() => [...document.querySelectorAll('#moreMenu button')].find(b => b.textContent.includes('方言翻译')).click());
  await page.waitForSelector('#dSpeakYue', { timeout: 10000 });
}
(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  try {
    // ---------- A: Cantonese voice present (Sin-ji zh-HK, like iOS) ----------
    let ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await ctx.route('**/*', route => {
      const u = route.request().url();
      if (u.startsWith(base)) return route.continue();
      return route.abort(); // no external TTS/network in test
    });
    let page = await ctx.newPage();
    const errsA = []; page.on('pageerror', e => errsA.push(e.message));
    await page.addInitScript(mockVoicesScript([
      { name: 'Ting-Ting', lang: 'zh-CN', voiceURI: 'tingting', localService: true },
      { name: 'Sin-ji', lang: 'zh-HK', voiceURI: 'sinji', localService: true },
      { name: 'Mei-Jia', lang: 'zh-TW', voiceURI: 'meijia', localService: true },
    ]));
    await openPanel(page, base);
    await page.evaluate(()=>{const a=document.getElementById('dLang');a.value='cantonese';a.dispatchEvent(new Event('change',{bubbles:true}))}); // S09.9.3.5: button follows selected dialect
    const statusA = await page.textContent('#dTtsStatus');
    check('A status shows Mandarin + Cantonese voices', /Ting-Ting（zh-CN）/.test(statusA) && /Sin-ji（zh-HK）/.test(statusA), statusA);
    check('A Cantonese button enabled label', (await page.textContent('#dSpeakYue')).trim() === '广州粤语朗读', await page.textContent('#dSpeakYue'));
    const voiceChecks = await page.evaluate(() => ({
      cantonese: window.TTSManager.getCantoneseVoice(),
      mandarin: window.TTSManager.getMandarinVoice(),
      tingIsCantonese: window.TTSManager.isCantoneseVoice({ name: 'Ting-Ting', lang: 'zh-CN' }),
      sinjiIsCantonese: window.TTSManager.isCantoneseVoice({ name: 'Sin-ji', lang: 'zh-HK' }),
      meijiaIsCantonese: window.TTSManager.isCantoneseVoice({ name: 'Mei-Jia', lang: 'zh-TW' }),
    }));
    check('A getCantoneseVoice=Sin-ji zh-HK', voiceChecks.cantonese && voiceChecks.cantonese.name === 'Sin-ji' && voiceChecks.cantonese.lang === 'zh-HK', JSON.stringify(voiceChecks.cantonese));
    check('A getMandarinVoice=Ting-Ting zh-CN (not Sin-ji)', voiceChecks.mandarin && voiceChecks.mandarin.name === 'Ting-Ting', JSON.stringify(voiceChecks.mandarin));
    check('A voice classification strict', voiceChecks.tingIsCantonese === false && voiceChecks.sinjiIsCantonese === true && voiceChecks.meijiaIsCantonese === false, JSON.stringify(voiceChecks));

    await page.selectOption('#dLang', 'cantonese');
    await page.evaluate(() => document.getElementById('dLang').dispatchEvent(new Event('change')));
    await page.fill('#dIn', '谢谢你，这个多少钱？');
    await page.click('#dGo');
    await page.waitForFunction(() => document.getElementById('dOut').textContent.includes('唔该'), null, { timeout: 10000 });
    await page.waitForTimeout(200);
    let spoken = await page.evaluate(() => window.__spoken);
    let last = spoken[spoken.length - 1];
    check('A auto-speak Cantonese result uses Sin-ji/zh-HK', last && last.voiceName === 'Sin-ji' && last.lang === 'zh-HK', JSON.stringify(last));

    await page.click('#dSpeakZh'); await page.waitForTimeout(150);
    spoken = await page.evaluate(() => window.__spoken); last = spoken[spoken.length - 1];
    check('A 普通话朗读 uses Ting-Ting/zh-CN', last && last.voiceName === 'Ting-Ting' && last.lang === 'zh-CN', JSON.stringify(last));

    await page.click('#dSpeakYue'); await page.waitForTimeout(150);
    spoken = await page.evaluate(() => window.__spoken); last = spoken[spoken.length - 1];
    check('A 广州粤语朗读 uses Sin-ji/zh-HK', last && last.voiceName === 'Sin-ji' && last.lang === 'zh-HK', JSON.stringify(last));

    const speakRet = await page.evaluate(() => window.TTSManager.speak('我今日返屋企，聽日見。', 'yue'));
    check('A TTSManager.speak(yue) ok system-cantonese', speakRet && speakRet.ok === true && speakRet.engine === 'system-cantonese' && speakRet.voice.name === 'Sin-ji', JSON.stringify(speakRet));
    const synthYue = await page.evaluate(async () => {
      const r = await fetch('/api/actions', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'synthesizeSpeech', args: { text: '唔該你', lang: 'yue' } }) });
      return r.json();
    });
    check('A synthesizeSpeech(yue) ok with Cantonese voice, no Mandarin audio', synthYue.result && synthYue.result.ok === true && synthYue.result.voice && synthYue.result.voice.name === 'Sin-ji', JSON.stringify(synthYue.result && { ok: synthYue.result.ok, voice: synthYue.result.voice }));
    check('A no pageerror', errsA.length === 0, errsA.join('; '));
    await ctx.close();

    // ---------- B: NO Cantonese voice -> unavailable, never Mandarin ----------
    ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await ctx.route('**/*', route => route.request().url().startsWith(base) ? route.continue() : route.abort());
    page = await ctx.newPage();
    const errsB = []; page.on('pageerror', e => errsB.push(e.message));
    await page.addInitScript(mockVoicesScript([
      { name: 'Ting-Ting', lang: 'zh-CN', voiceURI: 'tingting', localService: true },
    ]));
    await openPanel(page, base);
    await page.evaluate(()=>{const a=document.getElementById('dLang');a.value='cantonese';a.dispatchEvent(new Event('change',{bubbles:true}))}); // S09.9.3.5: button follows selected dialect
    const statusB = await page.textContent('#dTtsStatus');
    check('B status honestly reports no Cantonese voice', /粤语声线：未检测到/.test(statusB) && /不会用普通话代替/.test(statusB), statusB);
    check('B Cantonese button labelled 不可用', /不可用/.test(await page.textContent('#dSpeakYue')), await page.textContent('#dSpeakYue'));

    await page.selectOption('#dLang', 'cantonese');
    await page.evaluate(() => document.getElementById('dLang').dispatchEvent(new Event('change')));
    await page.fill('#dIn', '谢谢你，这个多少钱？');
    await page.click('#dGo');
    await page.waitForFunction(() => document.getElementById('dOut').textContent.includes('唔该'), null, { timeout: 10000 });
    await page.waitForTimeout(300);
    spoken = await page.evaluate(() => window.__spoken);
    check('B auto-speak does NOT downgrade to Mandarin', spoken.length === 0, JSON.stringify(spoken));
    check('B status after translate shows unavailable', /未改用普通话/.test(await page.textContent('#dTtsStatus')), await page.textContent('#dTtsStatus'));

    await page.click('#dSpeakYue'); await page.waitForTimeout(200);
    spoken = await page.evaluate(() => window.__spoken);
    check('B clicking Cantonese button speaks nothing (no impersonation)', spoken.length === 0, JSON.stringify(spoken));

    const retB = await page.evaluate(() => window.TTSManager.speak('唔該你，呢個幾多錢？', 'yue'));
    check('B TTSManager.speak(yue) returns unavailable', retB && retB.ok === false && retB.error === 'cantonese-voice-unavailable', JSON.stringify(retB));
    const synthB = await page.evaluate(async () => {
      const r = await fetch('/api/actions', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'synthesizeSpeech', args: { text: '唔該你', lang: 'yue' } }) });
      return r.json();
    });
    check('B synthesizeSpeech(yue) honest failure, no Mandarin audio', synthB.result && synthB.result.ok === false && /没有可用的粤语语音/.test(synthB.result.error), JSON.stringify(synthB.result));

    await page.click('#dSpeakZh'); await page.waitForTimeout(200);
    spoken = await page.evaluate(() => window.__spoken); last = spoken[spoken.length - 1];
    check('B 普通话朗读 still works Ting-Ting/zh-CN', last && last.voiceName === 'Ting-Ting' && last.lang === 'zh-CN', JSON.stringify(last));
    check('B no pageerror', errsB.length === 0, errsB.join('; '));
    await ctx.close();
  } finally {
    await browser.close(); server.close();
  }
  const failed = rows.filter(r => !r.ok);
  console.log(`\nTOTAL ${rows.length - failed.length}/${rows.length} PASS`);
  const logPath = path.join(ROOT, 'cantonese-tts/tests/browser_e2e_result.json');
  fs.writeFileSync(logPath, JSON.stringify({ date: new Date().toISOString(), total: rows.length, passed: rows.length - failed.length, rows }, null, 2));
  if (failed.length) process.exit(1);
})().catch(e => { console.error(e); server.close(); process.exit(1); });
