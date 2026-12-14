// 多外观主题：设置页注入选择器，localStorage 持久保存
(function(){
  var KEY="appearance-theme";
  var THEMES=[
    ["glacier","默认浅蓝白","#e8f2f8","#1f6fae","#a8d2ec"],
    ["snow","雪山白","#eef2f6","#2e6ea6","#c9d8e6"],
    ["deepblue","深空蓝","#04122e","#0a7cff","#54c2ff"],
    ["deepblack","深空黑","#06080c","#93c7ee","#202a38"],
        ["warm","暖阳橙","#f7efe7","#b45a24","#f0c9a3"],
    ["sakura","樱花粉","#f8eef2","#b04a72","#f2c4d6"],
    ["forest","森林绿","#0a140f","#7fd6a8","#21392c"]
  ];
  function apply(v){
    v=v||"glacier";
    if(v)document.documentElement.setAttribute("data-appearance",v);
    else document.documentElement.removeAttribute("data-appearance");
    try{localStorage.setItem(KEY,v||"");}catch(e){}
    var meta=document.querySelector('meta[name="theme-color"]');
    var t=THEMES.filter(function(x){return x[0]===v;})[0];
    if(meta&&t)meta.setAttribute("content",t[2]);
    document.querySelectorAll(".theme-swatch").forEach(function(b){
      b.setAttribute("aria-pressed",String(b.dataset.theme===v));
    });
  }
  window.AppearanceTheme={apply:apply,list:THEMES};
  function picker(){
    var cur="glacier";try{cur=localStorage.getItem(KEY)||"glacier";}catch(e){}
    var wrap=document.createElement("div");wrap.className="theme-picker";wrap.id="themePicker";
    wrap.innerHTML="<h4>外观主题</h4><p>选一套配色，立即生效并记住。</p>";
    var grid=document.createElement("div");grid.className="theme-grid";
    THEMES.forEach(function(t){
      var b=document.createElement("button");b.type="button";b.className="theme-swatch";b.dataset.theme=t[0];
      b.setAttribute("aria-pressed",String(t[0]===cur));
      b.innerHTML='<span class="dots"><i style="background:'+t[2]+'"></i><i style="background:'+t[3]+'"></i><i style="background:'+t[4]+'"></i></span><span>'+t[1]+"</span>";
      b.onclick=function(){apply(t[0]);};
      grid.appendChild(b);
    });
    wrap.appendChild(grid);return wrap;
  }

  function ensureOrb(){
    if(document.getElementById("deepOrb"))return;
    var h1=document.querySelector("h1");
    if(!h1||(h1.textContent||"").trim()!=="翻译")return;
    var header=h1.closest("header")||h1.parentElement;
    if(!header||!header.parentElement)return;
    var wrap=document.createElement("div");wrap.className="deep-orb-wrap";wrap.id="deepOrb";wrap.setAttribute("aria-hidden","true");
    wrap.innerHTML='<div class="deep-orb"><span>文A</span></div>';
    header.parentElement.insertBefore(wrap,header.nextSibling);
  }
  function inject(){
    ensureOrb();
    if(document.getElementById("themePicker"))return;
    var els=document.querySelectorAll("p,div,span,h1,h2,h3");
    for(var i=0;i<els.length;i++){
      if((els[i].textContent||"").trim()==="外观模式"||(els[i].textContent||"").indexOf("外观模式")>=0&&els[i].children.length<3){
        var card=els[i].closest(".card")||els[i].parentElement;
        if(card&&!card.querySelector("#themePicker")){card.appendChild(picker());return;}
      }
    }
  }
  var cur="glacier";try{if(!localStorage.getItem("appearance-default-v53")){localStorage.setItem(KEY,"glacier");localStorage.setItem("appearance-default-v53","1");}cur=localStorage.getItem(KEY)||"glacier";}catch(e){}
  apply(cur);
  new MutationObserver(function(){inject();}).observe(document.documentElement,{childList:true,subtree:true});
  if(document.readyState!=="loading")inject();
  else document.addEventListener("DOMContentLoaded",inject);
})();
