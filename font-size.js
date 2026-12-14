// 文字大小调节：小/中/大/特大 + 滑杆，持久保存，全站生效（html zoom）。
(function(){
  var KEY="font-scale";
  function get(){try{if(!localStorage.getItem("font-default-v53")){localStorage.setItem(KEY,"80");localStorage.setItem("font-default-v53","1");}var v=parseInt(localStorage.getItem(KEY),10);return (v>=80&&v<=140)?v:80;}catch(e){return 80;}}
  function apply(v){document.documentElement.style.zoom=(v/100);document.documentElement.style.setProperty("--fs-zoom",v/100);document.documentElement.setAttribute("data-font-scale",v);}
  function set(v){v=Math.max(80,Math.min(140,Math.round(v/5)*5));try{localStorage.setItem(KEY,String(v));}catch(e){}apply(v);return v;}
  window.__fontScale={get:get,set:set};
  apply(get());
})();
