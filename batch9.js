/* batch9 v50: lang-detect dynamic pill + unlock hint, friendly rate-limit
   toast, dialect search/hot-pin/mode switch, more-button contrast,
   scene recommendation + shortcut cards, OCR block compare, vocab empty
   guide, prominent multi-engine entry, PWA install guide. */
(function(){
"use strict";
function toast(msg,ms){
  var d=document.createElement("div");d.textContent=msg;
  d.style.cssText="position:fixed;left:50%;bottom:110px;transform:translateX(-50%);background:rgba(20,28,44,.96);color:#fff;padding:10px 18px;border-radius:14px;font-size:13px;z-index:99999;max-width:88vw;text-align:center;pointer-events:none;line-height:1.5";
  document.body.appendChild(d);setTimeout(function(){d.remove()},ms||3200);
}
/* 1. Friendly free-channel rate-limit prompt (called by batch8 retry) */
var lastFcToast=0;
window.__fcToast=function(delay){
  if(Date.now()-lastFcToast<15000)return;lastFcToast=Date.now();
  toast("免费通道有点忙，正在自动重试（约"+Math.round(delay/1000)+"秒）…不用重复点；填自己的 Key 可更稳定",4200);
};
/* 2. More-button contrast */
var css="#recog-lang-btn,#b8-lockpill,#dialectBar{display:none!important}"
 +"#moreBtn{background:#0284c7!important;color:#fff!important;border:1px solid #38bdf8!important;font-weight:700!important;box-shadow:0 6px 20px rgba(2,132,199,.55)!important}"
 +"#moreMenu button{color:#f1f5f9!important}"
 +".b9-cards{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:10px;border-bottom:1px solid #263650}"
 +".b9-cards button{background:#16233c!important;border:1px solid #2b4a73!important;border-radius:12px;padding:12px 8px!important;font-size:14px!important;text-align:center!important;font-weight:600}"
 +".b9-rec{grid-column:1/-1;color:var(--dim,#7dd3fc);font-size:12px;padding:2px 4px;font-weight:600}"
 +"#moreMenu .b9-cards button,#moreMenu button[data-fs]{color:#fff!important}"
 +"html[data-appearance] #moreMenu>button{color:var(--text)!important}"
 +".pv-block.b9-sel{outline:3px solid #38bdf8!important;outline-offset:1px}"
 +"@keyframes b9pulse{0%,100%{box-shadow:0 0 0 0 rgba(56,189,248,.7)}50%{box-shadow:0 0 0 8px rgba(56,189,248,0)}}"
 +"#b8-lockpill.b9-hint{animation:b9pulse 1.2s infinite;border-color:#38bdf8!important;color:#fff!important}";
var st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

/* 3. Language detection dynamic display + unlock hint on the lock pill */
var detected=null,otherStreak=0;
function mode(){try{return localStorage.getItem("recog-lang-mode")||"zh"}catch(e){return "zh"}}
function refreshPill(){
  var p=document.getElementById("b8-lockpill");if(p)p.remove();return;
  var m=mode();
  if(m==="auto")p.textContent="🎙 自动识别"+(detected?"·检测到"+(detected==="zh"?"中文":"英文"):"·等待说话");
  else if(m==="en")p.textContent="🔒 锁定英文"+(detected==="zh"?"·⚠检测到中文，点此切换":"·检测一致");
  else p.textContent="🔒 锁定中文"+(detected==="en"?"·⚠检测到英文，点此切换":"·检测一致");
  p.classList.toggle("b9-hint",otherStreak>=2);
}
var Native=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Native){
  var Wrapped=function(){
    var rec=new Native();
    rec.addEventListener("result",function(ev){
      for(var i=ev.resultIndex||0;i<ev.results.length;i++){
        var r=ev.results[i];if(!r||!r.isFinal)continue;
        var t=(r[0]&&r[0].transcript)||"";
        var lang=/[\u4e00-\u9fff]/.test(t)?"zh":/^[a-zA-Z\s.,'?!-]+$/.test(t.trim())?"en":null;
        if(!lang)continue;
        detected=lang;
        var m=mode();
        if((m==="zh"&&lang==="en")||(m==="en"&&lang==="zh"))otherStreak++;else otherStreak=0;
        refreshPill();
      }
    });
    return rec;
  };
  Wrapped.prototype=Native.prototype;
  window.SpeechRecognition=Wrapped;window.webkitSpeechRecognition=Wrapped;
}
setInterval(refreshPill,2000);

/* 4. Dialect: search + hot pinned + mode switch */
var HOT=["玉山话","河南话","郑州话","粤语","四川话","东北话"];
function enhanceDialectSelect(sel){
  if(!sel||sel.__b9||sel.id!=="dLang"||!sel.closest("#dialectPanel"))return;sel.__b9=true;
  var opts=[].slice.call(sel.options);
  opts.sort(function(a,b){
    var ai=HOT.findIndex(function(h){return a.text.indexOf(h)>=0});
    var bi=HOT.findIndex(function(h){return b.text.indexOf(h)>=0});
    if(ai<0)ai=99;if(bi<0)bi=99;return ai-bi;
  });
  opts.forEach(function(o){
    if(HOT.some(function(h){return o.text.indexOf(h)>=0})&&o.text.indexOf("★")<0)o.text="★ "+o.text;
    sel.appendChild(o);
  });
  var search=document.createElement("input");
  search.type="search";search.placeholder="🔍 搜索方言，如：玉山 / 河南 / 粤语";
  search.style.cssText="clear:both;display:block;width:100%;box-sizing:border-box;padding:10px 12px;border-radius:12px;background:#111c30;color:#fff;border:1px solid #263650;margin:6px 0;font-size:15px";
  sel.parentNode.insertBefore(search,sel);
  search.addEventListener("input",function(){
    var q=search.value.trim();
    [].forEach.call(sel.options,function(o){o.hidden=q&&o.text.indexOf(q)<0;});
    /* search only filters; never change current selection */
  });
  /* mode switch: 打字 / 开麦 */
  var modeBtn=document.createElement("button");
  modeBtn.type="button";modeBtn.textContent="模式：打字（点切开麦）";
  modeBtn.style.cssText="float:right;border-radius:999px;padding:8px 14px;font-size:13px;margin:0 0 4px;background:#1e293b;color:#e2e8f0;border:1px solid #334155";
  sel.parentNode.insertBefore(modeBtn,search);
  var micMode=false;
  modeBtn.onclick=function(){
    micMode=!micMode;
    modeBtn.textContent=micMode?"模式：开麦（点切打字）":"模式：打字（点切开麦）";
    if(micMode){
      var mic=document.getElementById("dMic");
      if(mic)mic.click();else toast("请点下方开麦按钮说方言");
    }else{
      var inp=document.getElementById("dIn");
      if(inp)inp.focus();
    }
  };
}

/* 5. Scene recommendation + shortcut cards + multi-engine entry in More menu */
function clickMenuItem(keyword,after){
  var menu=document.getElementById("moreMenu");if(!menu)return false;
  var items=menu.querySelectorAll("button");
  for(var i=0;i<items.length;i++){
    if(items[i].closest(".b9-cards"))continue;
    if((items[i].textContent||"").indexOf(keyword)>=0){items[i].click();if(after)setTimeout(after,350);return true;}
  }
  return false;
}
function sceneRec(){
  var h=new Date().getHours();
  if(h<10)return{label:"早上好，推荐先看天气、练口语",first:"天气"};
  if(h<14)return{label:"白天办事，推荐多引擎对比确保译准",first:"Pro 功能"};
  if(h<19)return{label:"下午出行，推荐拍照识物/面对面",first:"拍照识物翻译"};
  return{label:"晚上学习，推荐生词复习与词典",first:"学习"};
}
function injectCardsRefresh(){var m=document.getElementById("moreMenu");var c=m&&m.querySelector(".b9-cards");if(c)c.remove();injectCards();}
function injectCards(){
  var menu=document.getElementById("moreMenu");
  if(!menu||menu.style.display==="none"||menu.querySelector(".b9-cards"))return;
  var rec=sceneRec();
  var box=document.createElement("div");box.className="b9-cards";
  box.innerHTML='<div class="b9-rec">💡 '+rec.label+'</div>';
  [["⚖️ 多引擎对比","Pro 功能",function(){
      document.querySelectorAll("button").forEach(function(b){if((b.textContent||"").trim()==="多引擎")b.click();});
    }],
   ["📸 拍照识物","拍照识物翻译"],["🗣 方言翻译","方言翻译"],
   ["🌦 天气播报","天气"],["📞 通话翻译","通话翻译"],["🎓 学习词典","学习"]
  ].concat([["🎙 识别语言","__lang"],["📲 添加到主屏幕","__pwa"]]).forEach(function(c){
    var b=document.createElement("button");b.type="button";b.textContent=c[0];
    if(c[1]===rec.first)b.style.borderColor="#38bdf8";
    b.onclick=function(e){e.stopPropagation();
      if(c[1]==="__lang"){var lb=document.getElementById("recog-lang-btn");if(lb){lb.click();setTimeout(injectCardsRefresh,300);}else toast("识别语言入口加载中");return;}
      if(c[1]==="__pwa"){try{localStorage.removeItem("batch9.pwaDismissed")}catch(err){}showPwa();return;}
      if(!clickMenuItem(c[1],c[2])){if(c[1]==="方言翻译"&&window.__openDialect)window.__openDialect();else toast("入口加载中，稍后再点");}};
    box.appendChild(b);
  });
  menu.insertBefore(box,menu.firstChild);
}

/* 6. OCR block compare: click a block to select + compare bar */
function enhanceOcr(){
  document.querySelectorAll(".pv-block:not(.__b9)").forEach(function(blk){
    blk.__b9=true;blk.style.cursor="pointer";
    blk.addEventListener("click",function(){
      document.querySelectorAll(".pv-block.b9-sel").forEach(function(x){x.classList.remove("b9-sel")});
      blk.classList.add("b9-sel");
      var orig=blk.getAttribute("data-orig")||blk.getAttribute("title")||"";
      var trans=(blk.textContent||"").trim();
      var bar=document.getElementById("b9-ocrbar");
      if(!bar){
        bar=document.createElement("div");bar.id="b9-ocrbar";
        bar.style.cssText="position:fixed;left:12px;right:12px;bottom:130px;z-index:9997;background:rgba(15,23,42,.97);color:#e2e8f0;border:1px solid #2b4a73;border-radius:14px;padding:12px 14px;font-size:14px;line-height:1.6";
        document.body.appendChild(bar);
      }
      bar.textContent="";
      var title=document.createElement("b");title.textContent="逐段对照";bar.appendChild(title);
      if(orig){bar.appendChild(document.createElement("br"));bar.appendChild(document.createTextNode("原文："+orig));}
      bar.appendChild(document.createElement("br"));bar.appendChild(document.createTextNode("译文："+trans));
      bar.appendChild(document.createElement("br"));
      var closeBtn=document.createElement("button");closeBtn.type="button";closeBtn.textContent="关闭对照";
      closeBtn.style.cssText="margin-top:6px;border-radius:999px;padding:6px 14px";bar.appendChild(closeBtn);
      closeBtn.onclick=function(){bar.remove();blk.classList.remove("b9-sel");};
    });
  });
}

/* 7. Vocab empty-state guide */
function enhanceVocab(){
  document.querySelectorAll("p,div").forEach(function(el){
    if(el.__b9v||el.children.length>2)return;
    if(/生词本为空|暂无生词|还没有生词/.test(el.textContent||"")){
      el.__b9v=true;
      var guide=document.createElement("div");
      guide.style.cssText="margin-top:10px;line-height:1.7;font-size:14px";
      guide.innerHTML="👉 这样添加生词：<br>1. 在翻译页输入单词翻译<br>2. 点结果旁的 ☆ 收藏<br>3. 回到这里就能复习啦";
      el.appendChild(guide);
      var cta=document.createElement("button");cta.type="button";cta.textContent="🚀 去翻译一个词（已帮你填好示例）";
      cta.style.cssText="margin-top:10px;border-radius:999px;padding:10px 18px;background:#0284c7;color:#fff;border:0;font-weight:700;font-size:14px";
      cta.onclick=function(){
        document.querySelectorAll("button").forEach(function(b){if((b.textContent||"").trim()==="翻译")b.click();});
        setTimeout(function(){
          var ta=document.querySelector("textarea");
          if(ta){if(!ta.value){ta.value="hello";ta.dispatchEvent(new Event("input",{bubbles:true}));}ta.focus();}
          toast("示例已填好，点「翻译」再点 ☆ 收藏，就会出现在生词本");
        },350);
      };
      el.appendChild(cta);
    }
  });
}

/* 8. PWA add-to-home-screen guide (dismissible, once) */
var deferredPrompt=null;
window.addEventListener("beforeinstallprompt",function(e){e.preventDefault();deferredPrompt=e;});
function showPwa(){
  try{if(localStorage.getItem("batch9.pwaDismissed")==="1")return;}catch(e){}
  if((window.matchMedia&&window.matchMedia("(display-mode: standalone)").matches)||navigator.standalone===true)return;
  if(document.getElementById("b9-pwa"))return;
  var isIOS=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==="MacIntel"&&navigator.maxTouchPoints>1);
  var bar=document.createElement("div");bar.id="b9-pwa";
  bar.style.cssText="position:fixed;left:12px;right:12px;top:calc(env(safe-area-inset-top,0px) + 62px);z-index:9990;background:rgba(15,23,42,.97);color:#e2e8f0;border:1px solid #2b4a73;border-radius:14px;padding:12px 14px;font-size:13px;line-height:1.6";
  bar.innerHTML="📲 <b>添加到主屏幕</b>，像 App 一样打开："
    +(isIOS?"点浏览器下方「分享」→「添加到主屏幕」":(deferredPrompt?"点下方按钮安装":"点浏览器菜单「安装应用 / 添加到主屏幕」"))
    +'<div style="margin-top:8px;display:flex;gap:8px">'
    +(deferredPrompt?'<button id="b9-pwa-go" style="border-radius:999px;padding:8px 16px;background:#0284c7;color:#fff;border:0;font-weight:700">添加到主屏幕</button>':"")
    +'<button id="b9-pwa-x" style="border-radius:999px;padding:8px 16px">知道了</button></div>';
  document.body.appendChild(bar);
  var x=bar.querySelector("#b9-pwa-x");
  x.onclick=function(){bar.remove();try{localStorage.setItem("batch9.pwaDismissed","1")}catch(e){}};
  var go=bar.querySelector("#b9-pwa-go");
  if(go)go.onclick=function(){if(deferredPrompt)deferredPrompt.prompt();};
  setTimeout(function(){if(bar.parentNode)bar.remove();},12000); /* auto-dismiss, does not persist */
}
/* v50: PWA guide only from More menu, no auto banner */

new MutationObserver(function(){
  enhanceDialectSelect(document.getElementById("dLang"));
  injectCards();enhanceOcr();enhanceVocab();
}).observe(document.documentElement,{childList:true,subtree:true});
window.__batch9={version:"50",refreshPill:refreshPill};
})();
