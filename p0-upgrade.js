/* P0 全面升级: 设置八类/隐私/语音暂停继续英美发音/字幕看门狗麦克风释放/全局异常日志/实际引擎显示 */
(function(){
"use strict";
var LS=window.localStorage;
function get(k,d){try{var v=LS.getItem("p0up-"+k);return v==null?d:JSON.parse(v)}catch(e){return d}}
function set(k,v){try{LS.setItem("p0up-"+k,JSON.stringify(v))}catch(e){}}
/* 全局异常日志(只存事件不存私人文本,上限100) */
function logErr(type,msg){try{var a=get("errlog",[]);a.push({t:new Date().toISOString(),type:type,msg:(window.__batch1?__batch1.sanitizeText(msg):String(msg||"")).slice(0,200)});if(a.length>100)a=a.slice(-100);set("errlog",a)}catch(e){}}
window.__errLog=logErr;
window.addEventListener("error",function(e){logErr("error",(e.message||"")+" @"+(e.filename||"")+":"+(e.lineno||""))});
window.addEventListener("unhandledrejection",function(e){logErr("promise",e.reason&&e.reason.message||e.reason)});
/* 实际引擎显示 */
var badge=document.createElement("div");badge.id="engineBadge";
badge.style.cssText="position:fixed;left:12px;bottom:calc(86px + env(safe-area-inset-bottom));z-index:9997;background:rgba(15,23,42,.88);color:#bae6fd;border:1px solid #1e3a5f;border-radius:999px;padding:5px 11px;font-size:12px;display:none;pointer-events:none";
document.addEventListener("DOMContentLoaded",function(){document.body.appendChild(badge)});
window.addEventListener("__engine",function(e){var d=e.detail||{};if(!get("showEngine",true))return;
 badge.textContent="引擎："+d.engine+" · 源语言："+d.from+" → "+d.to+(d.segments>1?" · "+d.segments+"段":"");
 badge.style.display="block";clearTimeout(badge.__t);badge.__t=setTimeout(function(){badge.style.display="none"},6000);});
/* 语音暂停/继续 + 英美发音 */
window.__voiceCtl={
 pause:function(){if(window.TTSManager)TTSManager.pause();if(window.speechSynthesis)speechSynthesis.pause();},
 resume:function(){if(window.TTSManager)TTSManager.resume();if(window.speechSynthesis)speechSynthesis.resume();},
 accent:function(){return get("accent","en-US")},
 setAccent:function(a){set("accent",a)}
};
/* 字幕看门狗 + 麦克风释放: 跟踪识别实例与媒体流 */
var recs=[],streams=[];
var Native=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Native){var Orig=Native;var W=function(){var r=new Orig();recs.push(r);r.__lastResult=Date.now();
 r.addEventListener&&r.addEventListener("result",function(){r.__lastResult=Date.now()});
 r.addEventListener&&r.addEventListener("end",function(){var i=recs.indexOf(r);if(i>=0)recs.splice(i,1)});
 return r};W.prototype=Orig.prototype;window.SpeechRecognition=W;window.webkitSpeechRecognition=W;}
if(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia){var og=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
 navigator.mediaDevices.getUserMedia=function(c){return og(c).then(function(s){streams.push(s);return s})}}
function releaseMic(){recs.slice().forEach(function(r){try{r.stop()}catch(e){}});streams.forEach(function(s){s.getTracks().forEach(function(t){t.stop()})});streams=[];logErr("mic-release","pagehide/visibility")}
window.addEventListener("pagehide",releaseMic);
document.addEventListener("visibilitychange",function(){if(document.hidden&&get("micRelease",true))releaseMic()});
setInterval(function(){if(!get("watchdog",true))return;var now=Date.now();
 recs.slice().forEach(function(r){if(now-(r.__lastResult||now)>45000){logErr("watchdog","recognition silent 45s, restart attempt");try{r.stop()}catch(e){}}})},15000);
/* 设置中心面板(八类) */
var btn=document.createElement("button");btn.textContent="⚙️ 设置中心";
btn.style.cssText="position:fixed;right:14px;top:calc(64px + env(safe-area-inset-top));z-index:9996;display:none";
var panel=null;
function el(html){var d=document.createElement("div");d.innerHTML=html;return d.firstElementChild}
function openPanel(){
 if(panel){panel.style.display="block";return}
 panel=document.createElement("div");
 panel.style.cssText="position:fixed;inset:0;z-index:10001;background:#0a1220;color:#e2e8f0;overflow-y:auto;padding:20px 16px 90px";
 var cats=[
  ["基础设置","主题在「我的→设置→外观主题」；文字大小在「☰更多」底部。"],
  ["翻译设置","引擎偏好与实际引擎显示在下方控制；自动识别结果会传给备用引擎，不再默认英语。"],
  ["语音设置","英式/美式发音、暂停/继续朗读在下方控制。"],
  ["字幕设置","看门狗(识别45秒无结果自动重启)与切后台释放麦克风在下方控制。"],
  ["数据管理","导出本机数据或清空(二次确认)在下方。"],
  ["隐私说明","翻译文本会发送给免费翻译接口(Google/MyMemory)处理；AI功能发送给免费LLM通道或你自带Key的服务商；账号/历史/生词只存本机浏览器，不上传服务器，换设备不同步；清除浏览器数据即删除本机数据；第三方服务的数据无法代为删除。"],
  ["网络设置","接口状态检测在下方；翻译失败自动重试并保留原文。"],
  ["关于软件","AI 全场景智能翻译，作者：MR FU，协助开发：小言，© 2026 MR FU 版权所有，版本 v76。署名页在「☰更多→ℹ️关于作者」。异常日志只记录错误事件不记录私人文本，可查看/导出。"]];
 var h='<div style="display:flex;justify-content:space-between;align-items:center"><h2 style="margin:0">⚙️ 设置中心</h2><button id="p0close" style="background:#1e293b;color:#fff;border:0;border-radius:999px;padding:10px 18px;font-size:15px">关闭</button></div>';
 cats.forEach(function(c){h+='<div style="background:#111c30;border:1px solid #263650;border-radius:16px;padding:14px;margin-top:12px"><div style="font-weight:700;font-size:16px">'+c[0]+'</div><div style="color:#94a3b8;font-size:13px;margin-top:6px;line-height:1.6">'+c[1]+'</div><div class="p0ctl" data-cat="'+c[0]+'"></div></div>'});
 panel.innerHTML=h;document.body.appendChild(panel);
 panel.querySelector("#p0close").onclick=function(){panel.style.display="none"};
 function ctl(cat){return panel.querySelector('[data-cat="'+cat+'"]')}
 function row(parent,label,options,key,cb){var d=el('<div style="margin-top:10px"><div style="font-size:14px;margin-bottom:6px">'+label+'</div></div>');
  var r=el('<div style="display:flex;gap:6px;flex-wrap:wrap"></div>');
  options.forEach(function(o){var b=el('<button style="padding:9px 14px;border-radius:999px;border:1px solid #334155;color:#fff;background:'+(get(key,options[0][1])===o[1]?"#0a7cff":"#1e293b")+'">'+o[0]+'</button>');
   b.onclick=function(){set(key,o[1]);if(cb)cb(o[1]);openPanelRefresh()};r.appendChild(b)});d.appendChild(r);parent.appendChild(d)}
 function openPanelRefresh(){var p=panel;panel=null;p.remove();openPanel()}
 row(ctl("翻译设置"),"引擎偏好",[["自动切换","auto"],["Google优先","google"],["MyMemory优先","mymemory"]],"enginePref");
 row(ctl("翻译设置"),"显示实际引擎",[["显示",true],["隐藏",false]],"showEngine");
 row(ctl("语音设置"),"英语发音",[["美式 en-US","en-US"],["英式 en-GB","en-GB"]],"accent");
 var vc=el('<div style="display:flex;gap:8px;margin-top:10px"><button style="flex:1;padding:11px;border-radius:12px;border:0;background:#1e293b;color:#fff">⏸ 暂停朗读</button><button style="flex:1;padding:11px;border-radius:12px;border:0;background:#0a7cff;color:#fff">▶ 继续朗读</button></div>');
 vc.children[0].onclick=function(){window.__voiceCtl.pause()};vc.children[1].onclick=function(){window.__voiceCtl.resume()};ctl("语音设置").appendChild(vc);
 row(ctl("字幕设置"),"识别看门狗",[["开启",true],["关闭",false]],"watchdog");
 row(ctl("字幕设置"),"切后台释放麦克风",[["开启",true],["关闭",false]],"micRelease");
 var dc=el('<div style="display:flex;gap:8px;margin-top:10px"><button style="flex:1;padding:11px;border-radius:12px;border:0;background:#1e293b;color:#fff">导出本机数据</button><button style="flex:1;padding:11px;border-radius:12px;border:0;background:#7f1d1d;color:#fff">清空本机数据</button></div>');
 dc.children[0].onclick=function(){if(window.__batch1){__batch1.downloadBackup();alert("已导出统一备份(已排除 API Key 与密码哈希)。导入恢复在「☰更多→🛡数据与术语」。")}else alert("备份模块未加载,请刷新重试")};
 dc.children[1].onclick=function(){if(confirm("确定清空全部本机数据(账号/历史/生词)?")&&confirm("再次确认:清空后无法恢复")){LS.clear();alert("已清空,页面将刷新");location.reload()}};
 ctl("数据管理").appendChild(dc);
 var nc=el('<div style="margin-top:10px"><button style="padding:11px 18px;border-radius:12px;border:0;background:#0a7cff;color:#fff">检测接口状态</button><div style="color:#94a3b8;font-size:13px;margin-top:8px"></div></div>');
 nc.querySelector("button").onclick=function(){var s=nc.querySelector("div");s.textContent="检测中…";
  Promise.allSettled([fetch("https://api.mymemory.translated.net/get?q=hi&langpair=en|zh-CN"),fetch("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t&q=hi")])
  .then(function(r){s.textContent="MyMemory:"+(r[0].status==="fulfilled"?"可达":"不可达")+" · Google:"+(r[1].status==="fulfilled"?"可达":"不可达")})};
 ctl("网络设置").appendChild(nc);
 var ac=el('<div style="margin-top:10px"><button style="padding:11px 18px;border-radius:12px;border:0;background:#1e293b;color:#fff">查看异常日志</button><pre style="white-space:pre-wrap;color:#94a3b8;font-size:12px;margin-top:8px"></pre></div>');
 ac.querySelector("button").onclick=function(){var a=get("errlog",[]);ac.querySelector("pre").textContent=a.length?a.slice(-20).map(function(x){return x.t+" "+x.type+" "+x.msg}).join("\n"):"暂无异常记录"};
 ctl("关于软件").appendChild(ac);
}
btn.onclick=openPanel;
function mount(){document.body.appendChild(btn)}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",mount);else mount();
window.__p0Upgrade={open:openPanel,log:logErr};
})();
