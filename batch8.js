/* batch8: runtime polish — race guard, IME guard, CLS/narrow-screen CSS,
   keyboard shortcuts, console error capture. Loaded last. */
(function(){
"use strict";
/* ---------- 1. Console / runtime error capture (capped, no private text) ---------- */
var ERR_KEY="batch8.errlog.v1";
function logErr(type,msg){
  try{
    var s=String(msg||"").slice(0,200)
      .replace(/Bearer\s+\S+/gi,"Bearer ***").replace(/sk-[A-Za-z0-9_-]+/g,"sk-***")
      .replace(/(api[_-]?key|token|password)=[^\s&]+/gi,"$1=***");
    var arr=JSON.parse(localStorage.getItem(ERR_KEY)||"[]");
    arr.push({t:Date.now(),type:type,msg:s});
    if(arr.length>50)arr=arr.slice(-50);
    localStorage.setItem(ERR_KEY,JSON.stringify(arr));
  }catch(e){}
}
window.addEventListener("error",function(e){
  /* resource load failures (img/script) bubble in capture phase */
  var t=e.target;
  if(t&&t!==window&&(t.tagName==="SCRIPT"||t.tagName==="LINK"||t.tagName==="IMG")){
    logErr("resource",(t.src||t.href||t.tagName));return;
  }
  logErr("error",e.message||"unknown");
},true);
window.addEventListener("unhandledrejection",function(e){
  var r=e.reason;logErr("promise",(r&&r.message)||r);
});

/* ---------- 2. Race guard: stale translate responses never overwrite newer ----------
   Wrap fetch (installed after static-api shim). For translate-like actions,
   if a newer request in the same group started before this one resolved,
   the stale caller receives a clone of the newest response instead of its
   own outdated result, so old results cannot overwrite new ones. */
var RACE_ACTIONS=/translate|polish|rewrite|chat|detect/i;
var groups={}; /* group -> {seq, promise} */
var prevFetch=window.fetch.bind(window);
window.fetch=function(input,init){
  var url=typeof input==="string"?input:((input&&input.url)||"");
  if(url.indexOf("/api/actions")<0)return prevFetch(input,init);
  var action="";
  try{action=JSON.parse((init&&init.body)||"{}").action||"";}catch(e){}
  if(!RACE_ACTIONS.test(action))return prevFetch(input,init);
  var g=groups[action]||(groups[action]={seq:0,promise:null});
  var mySeq=++g.seq;
  var p=prevFetch(input,init);
  g.promise=p;
  return p.then(function(resp){
    if(mySeq===g.seq)return resp;
    /* stale: follow the newest request (loop in case it too is superseded) */
    var follow=function(){
      var latest=g.promise,latestSeq=g.seq;
      return latest.then(function(r2){
        if(latestSeq!==g.seq)return follow();
        return r2.clone();
      });
    };
    return follow();
  });
};

/* ---------- 3. IME composition guard ----------
   During Chinese/Japanese/Korean composition: Enter must confirm the
   candidate, not submit/translate; auto-translate debounce must not fire
   mid-composition. After compositionend, dispatch one input event so
   listeners run exactly once with the final text. */
var composing=false;
document.addEventListener("compositionstart",function(){composing=true;},true);
document.addEventListener("compositionend",function(e){
  composing=false;
  var t=e.target;
  if(t&&(t.tagName==="TEXTAREA"||t.tagName==="INPUT")){
    setTimeout(function(){
      try{t.dispatchEvent(new Event("input",{bubbles:true}));}catch(err){}
    },0);
  }
},true);
document.addEventListener("keydown",function(e){
  if(composing||e.isComposing||e.keyCode===229){
    if(e.key==="Enter"){e.stopPropagation();}
  }
},true);
window.__isComposing=function(){return composing;};

/* ---------- 4. CLS + narrow-screen CSS ---------- */
var css=[
"html{scrollbar-gutter:stable}",
"html,body{overflow-x:clip;max-width:100%}",
"*,*::before,*::after{box-sizing:border-box}",
"img,video,canvas{max-width:100%;height:auto}",
"table{display:block;max-width:100%;overflow-x:auto}",
"pre,code{overflow-x:auto;max-width:100%}",
"p,div,span,button{overflow-wrap:break-word}",
"[class*=panel],[class*=modal],[class*=sheet],[class*=dialog]{max-width:100vw}",
"textarea,input,select{max-width:100%}",
"/* reserve space so result/loading swaps don't shift layout */",
"[class*=result],[class*=output]{min-height:3.2em}",
"button{min-height:40px}",
"@media (max-width:380px){body{font-size:15px}button{padding-left:10px;padding-right:10px}}",
"@media (prefers-reduced-motion:reduce){*{animation-duration:.01ms!important;transition-duration:.01ms!important}}"
].join("\n");
var st=document.createElement("style");st.id="batch8-css";st.textContent=css;
(document.head||document.documentElement).appendChild(st);

/* ---------- 5. Keyboard shortcuts ----------
   Ctrl/Cmd+Enter: translate · Ctrl/Cmd+K: focus input · Alt+1..4: tabs
   Ctrl/Cmd+Shift+C: copy result · Esc: close top panel (existing handlers) */
function clickByText(texts){
  var btns=document.querySelectorAll("button");
  for(var i=0;i<btns.length;i++){
    var t=(btns[i].textContent||"").trim();
    for(var j=0;j<texts.length;j++)if(t===texts[j]||t.indexOf(texts[j])===0){btns[i].click();return true;}
  }
  return false;
}
function toast(msg){
  var d=document.createElement("div");
  d.textContent=msg;
  d.style.cssText="position:fixed;left:50%;bottom:96px;transform:translateX(-50%);background:rgba(20,28,44,.95);color:#fff;padding:8px 16px;border-radius:999px;font-size:13px;z-index:99999;pointer-events:none";
  document.body.appendChild(d);
  setTimeout(function(){d.remove();},1600);
}
document.addEventListener("keydown",function(e){
  if(composing||e.isComposing)return;
  var mod=e.ctrlKey||e.metaKey;
  if(mod&&e.key==="Enter"){
    e.preventDefault();
    if(clickByText(["翻译","立即翻译","开始翻译"]))toast("正在翻译…");
  }else if(mod&&(e.key==="k"||e.key==="K")){
    e.preventDefault();
    var inp=document.querySelector("textarea:not([readonly]),input[type=text],input[type=search],input:not([type])");
    if(inp){inp.focus();inp.scrollIntoView({block:"center"});}
  }else if(mod&&e.shiftKey&&(e.key==="C"||e.key==="c")){
    var res=document.querySelector("[class*=result],[class*=output]");
    var txt=res&&(res.innerText||"").trim();
    if(txt&&navigator.clipboard){e.preventDefault();navigator.clipboard.writeText(txt).then(function(){toast("译文已复制");},function(){});}
  }else if(e.altKey&&["1","2","3","4"].indexOf(e.key)>=0){
    var tabs=["翻译","对话","拍照","我的"];
    e.preventDefault();clickByText([tabs[Number(e.key)-1]]);
  }
});
/* ---------- 6. Free-channel (Pollinations) stability & quality ----------
   Serialize requests (self-inflicted bursts trigger 402/429), enforce a
   minimum interval, dedupe identical in-flight prompts, cache identical
   successful responses 10 min, timeout 45s, one backoff retry on
   402/429/5xx respecting Retry-After, retry once on empty content. */
var fcQueue=Promise.resolve(),fcLast=0,fcCache={},fcInflight={};
function fcHash(s){var h=0;for(var i=0;i<s.length;i++){h=((h<<5)-h+s.charCodeAt(i))|0}return h+"_"+s.length}
function fcFetch(input,init){
  var key=fcHash(String((init&&init.body)||""));
  var now=Date.now();
  if(fcCache[key]&&now-fcCache[key].at<600000){
    return Promise.resolve(new Response(fcCache[key].body,{status:200,headers:{"Content-Type":"application/json"}}));
  }
  if(fcInflight[key])return fcInflight[key].then(function(r){return r.clone();});
  var run=function(){
    var wait=Math.max(0,1200-(Date.now()-fcLast));
    return new Promise(function(res){setTimeout(res,wait)}).then(function(){
      fcLast=Date.now();
      var attempt=function(n){
        var ctrl=("AbortController" in window)?new AbortController():null;
        var timer=ctrl?setTimeout(function(){ctrl.abort()},45000):null;
        var opts=Object.assign({},init||{});
        if(ctrl&&!opts.signal)opts.signal=ctrl.signal;
        return prevFetch(input,opts).then(function(r){
          if(timer)clearTimeout(timer);
          if((r.status===402||r.status===429||r.status>=500)&&n<1){
            var ra=parseInt(r.headers.get("Retry-After")||"",10);
            var delay=isNaN(ra)?4000:Math.min(ra*1000,15000);
            if(window.__fcToast)window.__fcToast(delay);
            return new Promise(function(res){setTimeout(res,delay)}).then(function(){return attempt(n+1)});
          }
          return r.clone().text().then(function(t){
            var empty=false;
            try{var j=JSON.parse(t);var c=j&&j.choices&&j.choices[0]&&j.choices[0].message&&j.choices[0].message.content;empty=!c||!String(c).trim();}catch(e){}
            if(empty&&r.ok&&n<1)return attempt(n+1);
            if(r.ok&&!empty)fcCache[key]={at:Date.now(),body:t};
            return new Response(t,{status:r.status,headers:{"Content-Type":"application/json"}});
          });
        },function(e){
          if(timer)clearTimeout(timer);
          if(n<1)return new Promise(function(res){setTimeout(res,3000)}).then(function(){return attempt(n+1)});
          throw e;
        });
      };
      return attempt(0);
    });
  };
  var p=fcQueue.then(run,run);
  fcQueue=p.then(function(){},function(){});
  fcInflight[key]=p;
  p.then(function(){delete fcInflight[key]},function(){delete fcInflight[key]});
  return p.then(function(r){return r.clone();});
}
var raceFetch=window.fetch;
window.fetch=function(input,init){
  var url=typeof input==="string"?input:((input&&input.url)||"");
  if(url.indexOf("pollinations.ai")>=0)return fcFetch(input,init);
  return raceFetch(input,init);
};

/* ---------- 7. Face-to-face flip polish ----------
   Smooth rotation transition, a control bar to flip either half or swap
   languages, choice persisted. Works on pro.js .faceHalf halves. */
var faceCss=".faceHalf{transition:transform .45s ease}.faceHalf.flip{transform:rotate(180deg)}"
 +".b8-facebar{display:flex;gap:8px;justify-content:center;padding:8px;flex-wrap:wrap}"
 +".b8-facebar button{border-radius:999px;padding:8px 14px;font-size:13px}";
var fs2=document.createElement("style");fs2.textContent=faceCss;document.head.appendChild(fs2);
function enhanceFace(){
  var halves=document.querySelectorAll(".faceHalf");
  if(halves.length!==2||document.querySelector(".b8-facebar"))return;
  var saved={};try{saved=JSON.parse(localStorage.getItem("batch8.faceflip")||"{}")}catch(e){}
  /* default: neither half flipped; only flip if user saved that choice.
     v67: apply initial state WITHOUT transition, else entering face-to-face
     animates a 180deg rotation and the screen jumps. */
  halves.forEach(function(h){h.style.transition="none";});
  halves[0].classList.toggle("flip",saved.top===true);
  halves[1].classList.toggle("flip",saved.bottom===true);
  void halves[0].offsetHeight;
  halves.forEach(function(h){h.style.transition="";});
  var bar=document.createElement("div");bar.className="b8-facebar";
  bar.innerHTML='<button type="button">🔄 翻转上方</button><button type="button">🔄 翻转下方</button><button type="button">⇄ 交换语言</button>';
  var slot=document.getElementById("faceBarSlot"); if(slot)slot.appendChild(bar); else halves[0].after(bar);
  function persist(){try{localStorage.setItem("batch8.faceflip",JSON.stringify({top:halves[0].classList.contains("flip"),bottom:halves[1].classList.contains("flip")}))}catch(e){}}
  var btns=bar.querySelectorAll("button");
  btns[0].onclick=function(){halves[0].classList.toggle("flip");persist();};
  btns[1].onclick=function(){halves[1].classList.toggle("flip");persist();};
  btns[2].onclick=function(){
    var sels=document.querySelectorAll(".faceHalf select");
    if(sels.length===2){var v=sels[0].value;sels[0].value=sels[1].value;sels[1].value=v;toast("语言已交换");}
  };
}
new MutationObserver(function(){enhanceFace();}).observe(document.documentElement,{childList:true,subtree:true});

/* ---------- 8. Recognition language-lock status pill ----------
   Always-visible small pill showing lock state; tap cycles 中文→EN→自动
   by delegating to EchoGuard's own toggle button (single source of truth). */
function lockLabel(){
  var m="zh";try{m=localStorage.getItem("recog-lang-mode")||"zh"}catch(e){}
  return m==="en"?"🔒 EN 锁定":m==="auto"?"🎙 自动识别":"🔒 中文锁定";
}
function mountPill(){ /* v51: floating lock pill removed; More menu only */ var p=document.getElementById("b8-lockpill"); if(p)p.remove(); }
if(document.body)mountPill();else document.addEventListener("DOMContentLoaded",mountPill);
window.__batch8={logErr:logErr,version:"46",fcCache:fcCache};
})();
