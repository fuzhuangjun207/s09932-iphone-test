#!/usr/bin/env node
/* Cantonese naturalness + pause/resume/stop E2E (Chromium mock voices). */
'use strict';
const fs=require('fs'),path=require('path'),http=require('http');
const ROOT=path.resolve(__dirname,'..','..');
let chromium; try{({chromium}=require('playwright'))}catch(e){({chromium}=require(path.join(process.env.HOME,'workspace/ui-tools/node_modules/playwright')))}
const MIME={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.json':'application/json; charset=utf-8','.png':'image/png','.css':'text/css','.svg':'image/svg+xml','.wav':'audio/wav','.jpg':'image/jpeg'};
const server=http.createServer((req,res)=>{const url=decodeURIComponent(req.url.split('?')[0]);const file=path.join(ROOT,url==='/'?'index.html':url);if(!file.startsWith(ROOT)||!fs.existsSync(file)||fs.statSync(file).isDirectory()){res.writeHead(404);res.end('nf');return}res.writeHead(200,{'Content-Type':MIME[path.extname(file)]||'application/octet-stream'});fs.createReadStream(file).pipe(res)});
const rows=[];function check(n,ok,d){rows.push({n,ok:!!ok});console.log(ok?'PASS':'FAIL',n,d||'')}
const mock=`(()=>{const voices=[{name:'Sin-ji',lang:'zh-HK',voiceURI:'mock-sinji',localService:true,default:false},{name:'Ting-Ting',lang:'zh-CN',voiceURI:'mock-ting',localService:true,default:true}];window.__spoken=[];window.__cur=null;const synth={speaking:false,pending:false,paused:false,getVoices:()=>voices.slice(),speak:u=>{window.__spoken.push({text:u.text,lang:u.lang,voiceName:u.voice?u.voice.name:null,rate:u.rate});window.__cur=u;setTimeout(()=>{if(u.onstart)u.onstart()},0)},cancel:()=>{window.__cur=null},pause:()=>{},resume:()=>{},addEventListener:()=>{},removeEventListener:()=>{}};Object.defineProperty(window,'speechSynthesis',{value:synth,configurable:true});window.SpeechSynthesisUtterance=class{constructor(t){this.text=t;this.lang='';this.voice=null;this.rate=1;this.pitch=1}}})()`;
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
  await page.waitForFunction(()=>!!window.DialectTranslate&&!!window.TTSManager,null,{timeout:20000});
  await page.waitForTimeout(800);
  // prosody unit checks
  const pro=await page.evaluate(()=>{const p=window.TTSManager.__prosody;return{spoken:p.spokenCantonese('我们今天不知道他为什么没有来，谢谢你。'),chunks:p.speechChunks('第一句。第二句！第三句？',true),clean:p.cleanForSpeech('# 标题 😀 https://x.com 正文')}});
  check('written->spoken cantonese',pro.spoken.includes('我哋')&&pro.spoken.includes('今日')&&pro.spoken.includes('唔知')&&pro.spoken.includes('佢')&&pro.spoken.includes('點解')&&pro.spoken.includes('冇')&&pro.spoken.includes('唔該'),pro.spoken);
  check('chunk pauses by punctuation',pro.chunks.length===3&&pro.chunks[0].pause===420,JSON.stringify(pro.chunks));
  check('markdown/emoji/url stripped',!pro.clean.includes('#')&&!pro.clean.includes('http'),pro.clean);
  await page.click('#moreBtn');
  await page.waitForFunction(()=>[...document.querySelectorAll('#moreMenu button')].some(b=>b.textContent.includes('方言翻译')),null,{timeout:10000});
  await page.evaluate(()=>[...document.querySelectorAll('#moreMenu button')].find(b=>b.textContent.includes('方言翻译')).click());
  await page.waitForSelector('#dSpeakYue',{timeout:10000});
  await page.evaluate(()=>{const a=document.getElementById('dLang');a.value='cantonese';a.dispatchEvent(new Event('change',{bubbles:true}));const b=document.getElementById('dDir');b.value='toDialect';b.dispatchEvent(new Event('change',{bubbles:true}));window.__spoken.length=0;window.__dialectLastResult='我们今天去吃饭，你去不去？明天见。';});
  await page.evaluate(()=>document.getElementById('dSpeakYue').click());
  await page.waitForTimeout(200);
  let st=await page.evaluate(()=>({btn:document.getElementById('dSpeakYue').textContent,spoken:window.__spoken,state:window.TTSManager.getState()}));
  check('cantonese start: Sin-ji, spoken form, rate 1.0',st.spoken.length>=1&&st.spoken[0].voiceName==='Sin-ji'&&st.spoken[0].text.includes('我哋')&&Math.abs(st.spoken[0].rate-1)<0.001,JSON.stringify(st));
  check('button shows pause while playing',st.btn.includes('暂停'),st.btn);
  await page.evaluate(()=>document.getElementById('dSpeakYue').click());
  await page.waitForTimeout(150);
  st=await page.evaluate(()=>({btn:document.getElementById('dSpeakYue').textContent,state:window.TTSManager.getState(),status:document.getElementById('dTtsStatus').textContent}));
  check('second click pauses, button continue',st.state.paused===true&&st.btn.includes('继续'),JSON.stringify(st));
  const before=await page.evaluate(()=>window.__spoken.length);
  await page.evaluate(()=>document.getElementById('dSpeakYue').click());
  await page.waitForTimeout(200);
  st=await page.evaluate(()=>({btn:document.getElementById('dSpeakYue').textContent,state:window.TTSManager.getState(),n:window.__spoken.length}));
  check('third click resumes current sentence',st.state.paused===false&&st.n>before&&st.btn.includes('暂停'),JSON.stringify(st));
  await page.evaluate(()=>document.getElementById('dSpeakStop').click());
  await page.waitForTimeout(150);
  st=await page.evaluate(()=>({btn:document.getElementById('dSpeakYue').textContent,state:window.TTSManager.getState()}));
  check('stop resets button',st.state.playing===false&&st.btn==='广州粤语朗读',JSON.stringify(st));
  // mandarin pause/resume
  await page.evaluate(()=>{window.__spoken.length=0;window.__dialectLastResult='你好，今天天气不错。我们去吃饭吧。';document.getElementById('dSpeakZh').click()});
  await page.waitForTimeout(200);
  st=await page.evaluate(()=>({btn:document.getElementById('dSpeakZh').textContent,spoken:window.__spoken}));
  check('mandarin start Ting-Ting pause label',st.spoken[0].voiceName==='Ting-Ting'&&st.btn.includes('暂停'),JSON.stringify(st));
  await page.evaluate(()=>document.getElementById('dSpeakZh').click());
  await page.waitForTimeout(150);
  st=await page.evaluate(()=>({btn:document.getElementById('dSpeakZh').textContent,state:window.TTSManager.getState()}));
  check('mandarin pause',st.state.paused===true&&st.btn.includes('继续'),JSON.stringify(st));
  await page.evaluate(()=>document.getElementById('dSpeakStop').click());
  // rate buttons
  await page.evaluate(()=>[...document.querySelectorAll('.dRate')].find(b=>b.textContent==='慢').click());
  const rate=await page.evaluate(()=>window.TTSManager.cantoneseRate);
  check('rate slow 0.9 persisted setting',rate===0.9,String(rate));
  await page.evaluate(()=>[...document.querySelectorAll('.dRate')].find(b=>b.textContent==='自然').click());
  check('no pageerror',errors.length===0,errors.join(';'));
 }finally{await browser.close();server.close()}
 const pass=rows.filter(r=>r.ok).length;
 console.log(`RESULT ${pass}/${rows.length}`);
 process.exit(pass===rows.length?0:1);
})();
