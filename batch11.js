/* v55: homepage = core translation only. Dialect area + its mode button
   live in More menu -> dialect panel, never on the homepage and never
   fixed/floating over content. Safety net removes any stale homepage
   dialect bar / stray mode button (e.g. from a cached older script). */
(function(){
"use strict";
var style=document.createElement("style");
style.textContent="#dialectBar{display:none!important}";
(document.head||document.documentElement).appendChild(style);
function clean(){
  document.querySelectorAll("#dialectBar").forEach(function(el){el.remove();});
  /* main-bundle auto PWA banner: entry is in More menu, do not block home */
  document.querySelectorAll("body>div").forEach(function(d){
    if((d.textContent||"").indexOf("添加到主屏幕，像 App 一样使用")===0)d.remove();
  });
  document.querySelectorAll("button").forEach(function(b){
    var t=(b.textContent||"").trim();
    if(/^模式：(打字|开麦)/.test(t)&&!b.closest("#dialectPanel"))b.remove();
  });
}
clean();
new MutationObserver(function(){clean();}).observe(document.documentElement,{childList:true,subtree:true});
setInterval(clean,2000);
window.__batch11={version:"56",clean:clean};
})();
