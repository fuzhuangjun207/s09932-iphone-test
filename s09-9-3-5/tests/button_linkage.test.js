#!/usr/bin/env node
/* S09.9.3.5 speak-button linkage E2E (Chromium + mocked voices, not real device).
   Cantonese voice routing must not regress; non-Cantonese dialect target must
   show "<dialect>语音暂不可用" and never speak with Mandarin voice. */
'use strict';
const fs=require('fs'),path=require('path'),http=require('http');
const ROOT=path.resolve(__dirname,'..','..');
let chromium; try{({chromium}=require('playwright'))}catch(e){({chromium}=require(path.join(process.env.HOME,'workspace/ui-tools/node_modules/playwright')))}
const MIME={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json; charset=utf-8','.png':'image/png','.css':'text/css','.svg':'image/svg+xml','.wav':'audio/wav','.jpg':'image/jpeg'};
const server=http.createServer((req,res)=>{const url=decodeURIComponent(req.url.split('?')[0]);const file=path.join(ROOT,url==='/'?'index.html':url);if(!file.startsWith(ROOT)||!fs.existsSync(file)||fs.statSync(file).isDirectory()){res.writeHead(404);res.end('nf');return}res.writeHead(200,{'Content-Type':MIME[path.extname(file)]||'application/octet-stream'});fs.createReadStream(file).pipe(res)});
const rows=[];function check(n,ok,d){rows.push({n,ok:!!ok});console.log(ok?'PASS':'FAIL',n,d||'')}
const mock=`(()=>{const voices=[{name:'Sin-ji',lang:'zh-HK',voiceURI:'mock-sinji',localService:true,default:false},{name:'Ting-Ting',lang:'zh-CN',voiceURI:'mock-ting',localService:true,default:true}];window.__spoken=[];const synth={speaking:false,pending:false,paused:false,getVoices:()=>voices.slice(),speak:u=>{window.__spoken.push({text:u.text,lang:u.lang,voiceName:u.voice?u.voice.name:null,voiceLang:u.voice?u.voice.lang:null});setTimeout(()=>{if(u.onstart)u.onstart()},0);setTimeout(()=>{if(u.onend)u.onend()},30)},cancel:()=>{},pause:()=>{},resume:()=>{},addEventListener:()=>{},removeEventListener:()=>{}};Object.defineProperty(window,'speechSynthesis',{value:synth,configurable:true});window.SpeechSynthesisUtterance=class{constructor(t){this.text=t;this.lang='';this.voice=null;this.rate=1;this.pitch=1}}})()`;
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const base=`http://127.0.0.1:${server.address().port}`;
 const browser=await chromium.launch();
 try{
  const ctx=await browser.newContext({viewport:{width:390,height:844}});
  const page=await ctx.newPage();
  const errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.addInitScript(mock);
  await page.goto(base+'/index.html',{waitUntil:'domcontentloaded'});
  await page.waitForSelector('#moreBtn',{timeout:20000});
  await page.waitForFunction(()=>!!window.DialectTranslate,null,{timeout:20000});
  await page.waitForTimeout(800);
  await page.click('#moreBtn');
  await page.waitForFunction(()=>[...document.querySelectorAll('#moreMenu button')].some(b=>b.textContent.includes('方言翻译')),null,{timeout:10000});
  await page.evaluate(()=>[...document.querySelectorAll('#moreMenu button')].find(b=>b.textContent.includes('方言翻译')).click());
  await page.waitForSelector('#dSpeakYue',{timeout:10000});
  const bg=await page.evaluate(()=>getComputedStyle(document.getElementById('dialectPanel')).backgroundColor);
  check('panel opens light glacier',bg==='rgb(232, 242, 248)',bg);
  async function setSel(lang,dir){await page.evaluate(([l,d])=>{const a=document.getElementById('dLang');a.value=l;a.dispatchEvent(new Event('change',{bubbles:true}));const b=document.getElementById('dDir');b.value=d;b.dispatchEvent(new Event('change',{bubbles:true}))},[lang,dir]);await page.waitForTimeout(150);return page.evaluate(()=>({btn:document.getElementById('dSpeakYue').textContent,kind:document.getElementById('dSpeakYue').getAttribute('data-speak-kind'),status:document.getElementById('dTtsStatus').textContent,zh:document.getElementById('dSpeakZh').textContent}))}
  let s=await setSel('cantonese','toDialect');
  check('cantonese -> 广州粤语朗读',s.btn==='广州粤语朗读'&&s.kind==='cantonese',JSON.stringify(s));
  s=await setSel('yushan','toDialect');
  check('yushan -> 玉山话语音暂不可用 no cantonese residue',s.btn==='玉山话语音暂不可用'&&s.kind==='unavailable'&&!s.status.includes('粤语声线'),JSON.stringify(s));
  s=await setSel('sichuan','toDialect');
  check('sichuan -> 四川话语音暂不可用',s.btn==='四川话语音暂不可用',s.btn);
  s=await setSel('henan','toDialect');
  check('henan -> 河南话语音暂不可用',s.btn==='河南话语音暂不可用',s.btn);
  s=await setSel('cantonese','toMandarin');
  check('cantonese->mandarin button 普通话朗读',s.btn==='普通话朗读'&&s.kind==='mandarin',JSON.stringify(s));
  check('mandarin button always present',s.zh==='普通话朗读',s.zh);
  // unavailable click: zero speech
  await setSel('yushan','toDialect');
  await page.evaluate(()=>{window.__spoken.length=0;window.__dialectLastResult='尔好';document.getElementById('dSpeakYue').click()});
  await page.waitForTimeout(200);
  let spoken=await page.evaluate(()=>window.__spoken);
  check('yushan unavailable click zero speech (no mandarin impersonation)',spoken.length===0,JSON.stringify(spoken));
  // translate to yushan: no auto mandarin speech
  await page.evaluate(()=>{window.__spoken.length=0;document.getElementById('dIn').value='你好';document.getElementById('dGo').click()});
  await page.waitForTimeout(300);
  spoken=await page.evaluate(()=>window.__spoken);
  const out=await page.evaluate(()=>document.getElementById('dOut').textContent);
  check('to-yushan translate no auto speech',spoken.length===0&&out.length>0,out+' spoken='+JSON.stringify(spoken));
  // cantonese regression: translate + button uses Sin-ji zh-HK
  await setSel('cantonese','toDialect');
  await page.evaluate(()=>{window.__spoken.length=0;document.getElementById('dIn').value='谢谢你';document.getElementById('dGo').click()});
  await page.waitForTimeout(400);
  spoken=await page.evaluate(()=>window.__spoken);
  check('cantonese auto-speak Sin-ji zh-HK (no regression)',spoken.some(x=>x.voiceName==='Sin-ji'&&x.voiceLang==='zh-HK'),JSON.stringify(spoken));
  await page.evaluate(()=>{window.__spoken.length=0;document.getElementById('dSpeakYue').click()});
  await page.waitForTimeout(300);
  spoken=await page.evaluate(()=>window.__spoken);
  check('cantonese button Sin-ji zh-HK',spoken.some(x=>x.voiceName==='Sin-ji'),JSON.stringify(spoken));
  // mandarin independent + cantonese->mandarin speak zh-CN
  await setSel('cantonese','toMandarin');
  await page.evaluate(()=>{window.__spoken.length=0;document.getElementById('dIn').value='唔该';document.getElementById('dGo').click()});
  await page.waitForTimeout(400);
  spoken=await page.evaluate(()=>window.__spoken);
  check('cantonese->mandarin auto-speak mandarin voice',spoken.length>0&&spoken.every(x=>x.voiceLang!=='zh-HK'),JSON.stringify(spoken));
  await page.evaluate(()=>{window.__spoken.length=0;document.getElementById('dSpeakZh').click()});
  await page.waitForTimeout(300);
  spoken=await page.evaluate(()=>window.__spoken);
  check('mandarin button independent zh',spoken.length>0&&spoken.every(x=>x.voiceLang!=='zh-HK'),JSON.stringify(spoken));
  // close/reopen no stale
  await setSel('yushan','toDialect');
  await page.evaluate(()=>{document.getElementById('dClose').click();window.DialectTranslate.open()});
  await page.waitForTimeout(200);
  s=await page.evaluate(()=>({btn:document.getElementById('dSpeakYue').textContent,panels:document.querySelectorAll('#dialectPanel').length}));
  check('reopen yushan label fresh single panel',s.btn==='玉山话语音暂不可用'&&s.panels===1,JSON.stringify(s));
  check('no pageerror',errors.length===0,errors.join(';'));
 }finally{await browser.close();server.close()}
 const fail=rows.filter(r=>!r.ok).length;
 console.log(`TOTAL ${rows.length-fail}/${rows.length} PASS`);
 process.exit(fail?1:0);
})().catch(e=>{console.error(e);process.exit(1)});
