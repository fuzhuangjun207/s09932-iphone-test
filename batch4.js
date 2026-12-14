/* batch4 拍照翻译加速:压缩+并行+进度+失败增强重试 */
(function(){'use strict';
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function gtx(t,to){return fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl='+(to||'en')+'&dt=t&q='+encodeURIComponent(t)).then(function(r){if(!r.ok)throw new Error(r.status);return r.json()}).then(function(d){return(d[0]||[]).map(function(x){return x[0]}).join('')})}
function compress(file,max,enhance){return createImageBitmap(file).then(function(bmp){var scale=Math.min(1,(max||1280)/Math.max(bmp.width,bmp.height));var c=document.createElement('canvas');c.width=Math.round(bmp.width*scale);c.height=Math.round(bmp.height*scale);var x=c.getContext('2d');if(enhance)x.filter='contrast(1.4) grayscale(1) brightness(1.1)';x.drawImage(bmp,0,0,c.width,c.height);return c})}
function loadTess(){return window.__ocrCdn.load()}
var workerP=null;
function worker(){if(!workerP)workerP=loadTess().then(function(){return window.__ocrCdn.createWorker('chi_sim+eng')});return workerP}
function ocr(canvas,onp){return worker().then(function(w){return w.recognize(canvas)}).then(function(r){return r.data})}
window.__batch4={compress:compress,gtx:gtx};
var btn=document.createElement('button');btn.textContent='📷 快速拍照翻译';btn.style.cssText='position:fixed;right:14px;top:calc(64px + env(safe-area-inset-top));z-index:9996;display:none';
var panel=null;
function open(){worker().catch(function(){});if(panel){panel.style.display='block';return}panel=document.createElement('div');panel.style.cssText='position:fixed;inset:0;z-index:10002;background:#0a1220;color:#e2e8f0;overflow-y:auto;padding:20px 16px 90px';
 panel.innerHTML='<div style="display:flex;justify-content:space-between"><h2 style="margin:0">📷 快速拍照翻译</h2><button id="b4close" style="background:#1e293b;color:#fff;border:0;border-radius:999px;padding:8px 16px">关闭</button></div><p style="color:#94a3b8">拍耳机等物体上的英文标签/说明书,自动压缩加速识别并译成中文;也可切换译英文。物体本身无文字时无法靠OCR识别名称,会明确提示。</p><label style="display:block;background:#0a7cff;color:#fff;text-align:center;border-radius:999px;padding:14px;font-weight:700">📷 拍照 / 选图片<input id="b4file" type="file" accept="image/*" capture="environment" style="display:none"></label><div style="margin:12px 0">译成:<select id="b4to" style="padding:10px;border-radius:10px;background:#111c30;color:#fff"><option value="zh-CN">中文</option><option value="en">英文</option></select></div><div id="b4prog" style="height:10px;background:#1e293b;border-radius:99px;overflow:hidden"><div id="b4bar" style="height:100%;width:0;background:#0a7cff;transition:width .3s"></div></div><div id="b4status" style="margin:10px 0;color:#7dd3fc"></div><img id="b4img" style="max-width:100%;border-radius:14px"><div id="b4out"></div>';
 document.body.appendChild(panel);function $(id){return panel.querySelector('#'+id)}
 $('b4close').onclick=function(){panel.style.display='none'};
 function prog(p,t){$('b4bar').style.width=p+'%';$('b4status').textContent=t}
 $('b4file').onchange=function(){var f=this.files[0];if(!f)return;var t0=Date.now();prog(10,'压缩图片中…(原图 '+(f.size/1048576).toFixed(1)+'MB)');
  Promise.all([compress(f,1280,false),worker()]).then(function(r){var canvas=r[0];$('b4img').src=canvas.toDataURL('image/jpeg',0.82);prog(35,'识别文字中…');
   return ocr(canvas).then(function(data){var words=(data.words||[]).filter(function(w){return w.confidence>35&&w.text.trim()});var text=words.map(function(w){return w.text}).join(' ').trim()||(data.text||'').trim();
    if(text.length<2){prog(55,'首次识别不清,增强对比重试…');return compress(f,1600,true).then(ocr).then(function(d2){return(d2.text||'').trim()})}
    return text})}).then(function(text){if(!text||text.length<2){prog(100,'未识别到文字');$('b4out').innerHTML='这张图里没找到可读文字(物体本身如耳机外观无法靠OCR认名)。请对准标签/说明书/包装文字,光线充足、别反光,再拍一次。';return}
   prog(75,'并行翻译中…');var lines=text.split(/\n+/).filter(Boolean);if(lines.length<2)lines=[text];
   return Promise.all(lines.map(function(l){return gtx(l,$('b4to').value).catch(function(){return '[翻译失败]'})})).then(function(ts){prog(100,'完成,用时 '+((Date.now()-t0)/1000).toFixed(1)+' 秒');
    $('b4out').innerHTML=lines.map(function(l,i){return '<div style="padding:10px 0;border-top:1px solid #263650">'+esc(l)+'<br><b style="font-size:18px">'+esc(ts[i])+'</b></div>'}).join('')})})
  .catch(function(e){prog(100,'失败');$('b4out').textContent='识别失败:'+e.message+'。检查网络后重试,或换一张更清晰的图。'})};
}
btn.onclick=open;function mount(){document.body.appendChild(btn);if(window.requestIdleCallback)requestIdleCallback(function(){worker().catch(function(){})})}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount);else mount();
})();
