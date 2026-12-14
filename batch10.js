/* v54: no fixed floating overlays. Persistent floating buttons/banners/cards
   become position:absolute at their current document position, so they scroll
   with the page and never permanently block text underneath (user request:
   scroll up/down to reveal what is behind, e.g. the More button covering the
   add-to-home-screen banner). Full-screen panels/dialogs opened on purpose
   and the bottom tab bar stay fixed. */
(function(){
"use strict";
var style=document.createElement("style");
style.textContent="#moreBtn,#moreMenu,#b9-pwa,#wechat-tip{position:absolute!important}";
(document.head||document.documentElement).appendChild(style);

function excluded(el){
  if(!el||el===document.body||el===document.documentElement)return true;
  var id=el.id||"", cls=(typeof el.className==="string"?el.className:"");
  if(/bottom-nav|bottomnav|tabbar|tab-bar/.test(cls))return true; /* bottom tab bar */
  if(/pl-panel|pl-mask|pv-root|modal|dialog|sheet/.test(cls))return true; /* opened panels */
  if(id==="pv-root"||id==="root")return true;
  return false;
}
function place(el,rect){
  el.style.setProperty("width",rect.width+"px","important");
  el.style.setProperty("left",(rect.left+window.scrollX)+"px","important");
  el.style.setProperty("top",(rect.top+window.scrollY)+"px","important");
  el.style.setProperty("right","auto","important");
  el.style.setProperty("bottom","auto","important");
  el.style.setProperty("transform","none","important");
  el.style.setProperty("position","absolute","important");
}
function convert(el){
  if(excluded(el))return;
  var cs=getComputedStyle(el);
  if(cs.display==="none"||cs.visibility==="hidden"){el.__b10hidden=true;return;}
  var rect=el.getBoundingClientRect();
  if(rect.width===0&&rect.height===0){el.__b10hidden=true;return;}
  if(el.dataset&&el.dataset.b10){
    /* Reused card (e.g. weather) re-shown while scrolled elsewhere:
       move it to the current viewport instead of leaving it off-screen. */
    if(el.__b10hidden&&(rect.bottom<0||rect.top>window.innerHeight)){
      var w=rect.width,h=rect.height;
      place(el,{left:Math.max(8,(window.innerWidth-w)/2),top:Math.max(8,window.innerHeight-h-110),width:w});
    }
    el.__b10hidden=false;return;
  }
  if(cs.position!=="fixed")return;
  /* Full-screen panel opened on purpose: keep fixed. */
  if(rect.width>=window.innerWidth*0.94&&rect.height>=window.innerHeight*0.8)return;
  place(el,rect);
  if(el.dataset)el.dataset.b10="1";
  el.__b10hidden=false;
}
function scan(){
  if(!document.body)return;
  var seen=[];
  document.querySelectorAll("body>*").forEach(function(el){seen.push(el);});
  document.querySelectorAll(".pl-fab,#proBtn,#weather-btn,#tts-enable-btn,#accountBtn,#b9-pwa,#b9-ocrbar,#weather-card,#wechat-tip").forEach(function(el){
    if(seen.indexOf(el)<0)seen.push(el);
  });
  seen.forEach(convert);
}
var timer=null;
function queue(){if(timer)return;timer=setTimeout(function(){timer=null;scan();},120);}
new MutationObserver(queue).observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:["style","class"]});
setInterval(scan,1000);
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",scan);else scan();
window.__batch10={version:"56",scan:scan};
})();
