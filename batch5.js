/* batch5 拍照识物翻译:拍柜子/耳机等物体->中文名+目标语言(可切换,外国人看中文)
   主通道:视觉AI(自带Key优先,否则OVH Qwen3-VL免费免Key,备用Qwen2.5-VL/Pollinations,压缩1024px)
   v76:禁用本地模型兜底(易误判如柜子->蚊帐),只用视觉AI多通道重试(原图->裁中央->缩小图),认不出如实报错不乱答 */
(function(){'use strict';
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function gtx(t,from,to){return fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl='+(from||'auto')+'&tl='+to+'&dt=t&q='+encodeURIComponent(t)).then(function(r){if(!r.ok)throw new Error(r.status);return r.json()}).then(function(d){return(d[0]||[]).map(function(x){return x[0]}).join('')})}
function compress(file,max,q){return createImageBitmap(file).then(function(bmp){var scale=Math.min(1,max/Math.max(bmp.width,bmp.height));var c=document.createElement('canvas');c.width=Math.round(bmp.width*scale);c.height=Math.round(bmp.height*scale);c.getContext('2d').drawImage(bmp,0,0,c.width,c.height);return c.toDataURL('image/jpeg',q||0.75)})}
function settings(){try{return JSON.parse(localStorage.getItem('proai.settings.v1')||'{}')}catch(e){return{}}}
function visionOnce(url,model,key,dataUrl,timeout,src){
 var prompt='你是识物翻译:用户对着一个具体物体拍照,想知道它叫什么。先找画面中央、占面积最大、最靠前的主体物体(家具/电器/日用品/食物/动物等具体东西),只认这个主体。忽略地板、地面、墙面、天花板、桌面、背景、木纹纹理和阴影——哪怕木纹占很多面积也不要答地板或墙面;中央若是带柜门/抽屉/把手的家具就答柜子,带靠背座面的是椅子。先在desc里一句话说清中央主体是什么、有什么部件特征,再给名称。只回复JSON,不要解释:{"desc":"中央主体及特征","zh":"最具体常用中文名","en":"English name","alt":["其他可能中文名"]}。实在看不清主体就zh填"无法确定"。';
 var body={model:model,temperature:0.1,messages:[{role:'user',content:[{type:'text',text:prompt},{type:'image_url',image_url:{url:dataUrl}}]}],max_tokens:300};
 var ctl=('AbortController' in window)?new AbortController():null;
 var timer=ctl?setTimeout(function(){ctl.abort()},timeout):null;
 return fetch(url,{method:'POST',headers:Object.assign({'Content-Type':'application/json'},key?{'Authorization':'Bearer '+key}:{}),body:JSON.stringify(body),signal:ctl?ctl.signal:undefined})
  .then(function(r){if(timer)clearTimeout(timer);if(!r.ok)throw new Error('HTTP '+r.status);return r.json()})
  .then(function(d){var txt=((d.choices||[])[0]||{}).message&&d.choices[0].message.content||'';
   var m=txt.match(/\{[\s\S]*\}/);if(!m)throw new Error('未返回结果');
   var j=JSON.parse(m[0]);if(!j.zh||j.zh==='无法确定')throw new Error('无法确定物体');
   return{zh:j.zh,en:j.en||'',alt:j.alt||[],src:src}});
}
function visionLLMRaw(dataUrl,limit){
 var s=settings(),own=!!(s.apiKey&&s.baseURL&&s.model);
 if(own)return visionOnce(s.baseURL.replace(/\/$/,'')+'/chat/completions',s.model,s.apiKey,dataUrl,20000,'视觉AI(自带Key)').catch(function(){return freeChain(dataUrl,limit)}); return freeChain(dataUrl,limit);
}
var OVH='https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions';
function freeChain(dataUrl,limit){
 // 免费多通道(免Key,OVH匿名每模型独立限流):强模型优先,依次降级
 var chain=[
  [OVH,'Qwen3.5-397B-A17B',25000,'视觉AI·Qwen3.5-397B'],
  [OVH,'Qwen3.8-27B',20000,'视觉AI·Qwen3.8'],
  [OVH,'qwen3-vl-30b-a3b',20000,'视觉AI·Qwen3-VL'],
  [OVH,'Qwen2.5-VL-72B-Instruct',18000,'视觉AI·Qwen2.5-VL-72B'],
  [OVH,'Qwen3.6-27B',18000,'视觉AI·Qwen3.6'],
  ['https://text.pollinations.ai/openai','openai-large',18000,'视觉AI·Pollinations大模型'],
  ['https://text.pollinations.ai/openai','openai',15000,'视觉AI·Pollinations']];
 if(limit)chain=chain.slice(0,limit);
 var i=0;
 function next(){if(i>=chain.length)return Promise.reject(new Error('视觉通道忙'));
  var c=chain[i++];return visionOnce(c[0],c[1],null,dataUrl,c[2],c[3]).catch(next)}
 return next();
}
var BG_RE=/地板|地面|墙面|墙壁|天花板|桌面|背景|木纹|瓷砖|地毯|窗帘|窗户|房顶|路面|草地/;
function isBg(zh){return BG_RE.test(String(zh||''))}
function centerCrop(dataUrl,ratio){return new Promise(function(res){var img=new Image();img.onload=function(){var w=Math.round(img.width*ratio),h=Math.round(img.height*ratio),c=document.createElement('canvas');c.width=w;c.height=h;c.getContext('2d').drawImage(img,Math.round((img.width-w)/2),Math.round((img.height-h)/2),w,h,0,0,w,h);res(c.toDataURL('image/jpeg',0.85))};img.onerror=function(){res(dataUrl)};img.src=dataUrl})}
function visionLLMChecked(dataUrl,retried,limit){
 return visionLLMRaw(dataUrl,limit).then(function(r){
  if(!isBg(r.zh))return r;
  // 答成地板/墙面等背景:先裁画面中央65%重认主体(拍柜子被木纹带偏时靠这个纠正)
  if(!retried)return centerCrop(dataUrl,0.65).then(function(crop){return visionLLMChecked(crop,true,limit)});
  var alt=(r.alt||[]).filter(function(a){return a&&!isBg(a)});
  if(alt.length)return{zh:alt[0],en:'',alt:alt.slice(1),src:r.src};
  throw new Error('没认出主体物体,请让物体占满画面中央再拍');
 });
}
function downscale(dataUrl,max){return new Promise(function(res){var img=new Image();img.onload=function(){var sc=Math.min(1,(max||512)/Math.max(img.width,img.height));var c=document.createElement('canvas');c.width=Math.round(img.width*sc);c.height=Math.round(img.height*sc);c.getContext('2d').drawImage(img,0,0,c.width,c.height);res(c.toDataURL('image/jpeg',0.82))};img.onerror=function(){res(dataUrl)};img.src=dataUrl})}
function visionRetry(dataUrl){
 // 多通道重试:原图全通道 -> 裁中央80%全通道 -> 缩到640全通道;全失败如实报错,绝不本地乱猜
 return visionLLMChecked(dataUrl,false)
 .catch(function(){return centerCrop(dataUrl,0.8).then(function(c){return visionLLMChecked(c,false,3)})})
 .catch(function(){return downscale(dataUrl,640).then(function(s){return visionLLMChecked(s,false,3)})})
 .catch(function(){throw new Error('视觉AI没认出来,请让物体占满画面中央、光线充足再拍,或稍后再试')});
}
function visionFromDataUrl(dataUrl){return downscale(dataUrl,1024).then(function(small){return visionRetry(small)})}
window.__batch5={visionLLM:visionRetry,compress:compress,visionFromDataUrl:visionFromDataUrl};
var LANGS=[['en','英文 English'],['zh-CN','中文'],['ja','日语 日本語'],['ko','韩语 한국어'],['fr','法语 Français'],['de','德语 Deutsch'],['es','西班牙语 Español'],['ru','俄语 Русский'],['ar','阿拉伯语'],['th','泰语'],['vi','越南语']];
var btn=document.createElement('button');btn.textContent='📸 拍照识物翻译';btn.style.cssText='position:fixed;right:14px;top:calc(64px + env(safe-area-inset-top));z-index:9996;display:none';
var panel=null,lastResult=null;
function speak(text,lang){if(window.TTSManager){window.TTSManager.initFromGesture&&window.TTSManager.initFromGesture();window.TTSManager.speak(text,lang)}else if(window.speechSynthesis){var u=new SpeechSynthesisUtterance(text);u.lang=lang;speechSynthesis.speak(u)}}
function open(){if(panel){panel.style.display='block';return}
 panel=document.createElement('div');panel.style.cssText='position:fixed;inset:0;z-index:10002;background:#0a1220;color:#e2e8f0;overflow-y:auto;padding:20px 16px 90px';
 panel.innerHTML='<div style="display:flex;justify-content:space-between"><h2 style="margin:0">📸 拍照识物翻译</h2><button id="b5close" style="background:#1e293b;color:#fff;border:0;border-radius:999px;padding:8px 16px">关闭</button></div>'
 +'<p style="color:#94a3b8">拍柜子、耳机、椅子等物体,识别出中文名并翻译。给外国人看就把目标语言切成中文。</p>'
 +'<label style="display:block;background:#0a7cff;color:#fff;text-align:center;border-radius:999px;padding:14px;font-weight:700">📷 拍照 / 选图片<input id="b5file" type="file" accept="image/*" capture="environment" style="display:none"></label>'
 +'<div style="margin:12px 0">翻译成:<select id="b5to" style="padding:10px;border-radius:10px;background:#111c30;color:#fff">'+LANGS.map(function(l){return '<option value="'+l[0]+'">'+l[1]+'</option>'}).join('')+'</select></div>'
 +'<div id="b5prog" style="height:10px;background:#1e293b;border-radius:99px;overflow:hidden"><div id="b5bar" style="height:100%;width:0;background:#0a7cff;transition:width .3s"></div></div>'
 +'<div id="b5status" style="margin:10px 0;color:#7dd3fc"></div><img id="b5img" style="max-width:100%;border-radius:14px"><div id="b5out"></div>';
 document.body.appendChild(panel);
 function $(id){return panel.querySelector('#'+id)}
 $('b5close').onclick=function(){panel.style.display='none'};
 try{var saved=localStorage.getItem('b5-target-lang');if(saved)$('b5to').value=saved}catch(e){}
 $('b5to').onchange=function(){try{localStorage.setItem('b5-target-lang',this.value)}catch(e){} if(lastResult)render(lastResult)};
 function prog(p,t){$('b5bar').style.width=p+'%';$('b5status').textContent=t}
 function render(r){
  var to=$('b5to').value;
  var p=(to==='zh-CN')?Promise.resolve(r.zh):(to==='en'&&r.en)?Promise.resolve(r.en):gtx(r.zh,'zh-CN',to).catch(function(){return r.en||r.zh});
  return p.then(function(target){
   $('b5out').innerHTML='<div style="text-align:center;padding:18px 0"><div style="font-size:40px;font-weight:800">'+esc(target)+'</div>'
   +'<div style="font-size:20px;margin-top:8px">中文:'+esc(r.zh)+(r.en?'　·　English: '+esc(r.en):'')+'</div>'
   +(r.alt&&r.alt.length?'<div style="color:#94a3b8;margin-top:6px">也可能是:'+esc(r.alt.join('、'))+'</div>':'')
   +'<div style="color:#64748b;font-size:12px;margin-top:6px">来源:'+esc(r.src)+(r.prob?' · 置信度 '+Math.round(r.prob*100)+'%':'')+'</div>'
   +'<button id="b5speak" style="margin-top:14px;background:#0a7cff;color:#fff;border:0;border-radius:999px;padding:12px 28px;font-size:16px;font-weight:700">🔊 朗读</button></div>';
   $('b5speak').onclick=function(){speak(target,to)};
  });
 }
 $('b5file').onchange=function(){var f=this.files[0];if(!f)return;var t0=Date.now();lastResult=null;$('b5out').innerHTML='';
  prog(15,'压缩图片加速中…');
  compress(f,1024,0.82).then(function(dataUrl){$('b5img').src=dataUrl;prog(40,'视觉AI识别物体中…');
   return visionRetry(dataUrl);
  }).then(function(r){lastResult=r;prog(90,'翻译中…');return render(r).then(function(){prog(100,'完成,用时 '+((Date.now()-t0)/1000).toFixed(1)+' 秒')})})
  .catch(function(e){prog(100,'识别失败');$('b5out').innerHTML='没识别出来:'+esc(e.message)+'。请让物体占满画面、光线充足再拍;或稍后再试(免费视觉通道可能限流)。'});
 };
}
btn.onclick=open;
function mount(){document.body.appendChild(btn)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount);else mount();
})();
