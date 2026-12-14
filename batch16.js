/* v73: 拍照页识物模式 — 拍照页顶部加「文字翻译 / 识物翻译」切换。
   识物:拍柜子直接大字显示 柜子 / cabinet,可切目标语言+朗读(复用 batch5 视觉通道)。
   随页面滚动,不固定不挡屏;主题变量跟随外观。 */
(function () {
  "use strict";
  var LANGS = [['en','英文 English'],['zh-CN','中文'],['ja','日语'],['ko','韩语'],['fr','法语'],['de','德语'],['es','西班牙语'],['ru','俄语'],['ar','阿拉伯语'],['th','泰语'],['vi','越南语']];
  function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
  function gtx(t,to){return fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl=zh-CN&tl='+to+'&dt=t&q='+encodeURIComponent(t)).then(function(r){if(!r.ok)throw new Error(r.status);return r.json()}).then(function(d){return(d[0]||[]).map(function(x){return x[0]}).join('')})}
  function speak(text,lang){if(window.TTSManager){window.TTSManager.initFromGesture&&window.TTSManager.initFromGesture();window.TTSManager.speak(text,lang)}else if(window.speechSynthesis){var u=new SpeechSynthesisUtterance(text);u.lang=lang;speechSynthesis.speak(u)}}
  function mode(){try{return localStorage.getItem('b16-photo-mode')||'text'}catch(e){return 'text'}}
  function setMode(m){try{localStorage.setItem('b16-photo-mode',m)}catch(e){}}
  function findPhotoCards(){
    var btns=document.querySelectorAll('button');
    for(var i=0;i<btns.length;i++){
      if((btns[i].textContent||'').indexOf('从相册导入')>=0){
        var card=btns[i].closest('div');
        // 上溯到三卡片的网格容器
        var node=btns[i];
        for(var d=0;d<5&&node;d++){node=node.parentElement;if(node&&node.querySelectorAll&&node.querySelectorAll('button').length>=3&&(node.textContent||'').indexOf('文档导入')>=0)return node;}
        return card;
      }
    }
    return null;
  }
  function build(){
    if(document.getElementById('b16-bar'))return;
    var cards=findPhotoCards(); if(!cards||!cards.parentElement)return;
    var wrap=document.createElement('section'); wrap.id='b16-wrap';
    wrap.style.cssText='margin:12px 0';
    wrap.innerHTML=
      '<div id="b16-bar" role="tablist" aria-label="拍照模式" style="display:flex;background:var(--surface,#e8f2f8);border:1px solid var(--border,#cbd5e1);border-radius:999px;padding:4px;gap:4px">'
      +'<button type="button" data-m="text" style="flex:1;border:0;border-radius:999px;padding:10px;font-size:16px;font-weight:700;cursor:pointer">📄 文字翻译</button>'
      +'<button type="button" data-m="object" style="flex:1;border:0;border-radius:999px;padding:10px;font-size:16px;font-weight:700;cursor:pointer">📸 识物翻译</button></div>'
      +'<div id="b16-panel" style="display:none;margin-top:12px;background:var(--surface,#fff);border:1px solid var(--border,#cbd5e1);border-radius:20px;padding:16px;color:var(--text,#0f172a)">'
      +'<p style="margin:0 0 12px;color:var(--dim,#64748b)">拍柜子、耳机、椅子等物体，直接显示中文名和译名。没文字的照片用这个，不会识别成乱码。</p>'
      +'<label style="display:block;background:var(--accent,#0284c7);color:#fff;text-align:center;border-radius:999px;padding:14px;font-weight:700;cursor:pointer">📷 拍照 / 选图片<input id="b16file" type="file" accept="image/*" capture="environment" style="display:none"></label>'
      +'<div style="margin:12px 0">翻译成：<select id="b16to" style="padding:10px;border-radius:10px;font-size:16px">'
      +LANGS.map(function(l){return '<option value="'+l[0]+'">'+l[1]+'</option>'}).join('')+'</select></div>'
      +'<div id="b16status" style="margin:8px 0;color:var(--accent,#0284c7)"></div>'
      +'<img id="b16img" alt="" style="max-width:100%;border-radius:14px;display:none">'
      +'<div id="b16out"></div></div>';
    cards.parentElement.insertBefore(wrap,cards);
    var last=null;
    function $(id){return wrap.querySelector('#'+id)}
    try{var saved=localStorage.getItem('b5-target-lang');if(saved)$('b16to').value=saved}catch(e){}
    function paint(){
      var m=mode();
      wrap.querySelectorAll('#b16-bar button').forEach(function(b){
        var on=b.getAttribute('data-m')===m;
        b.style.background=on?'var(--accent,#0284c7)':'transparent';
        b.style.color=on?'#fff':'var(--text,#0f172a)';
        b.setAttribute('aria-selected',on?'true':'false');
      });
      $('b16-panel').style.display=m==='object'?'block':'none';
    }
    wrap.querySelectorAll('#b16-bar button').forEach(function(b){
      b.addEventListener('click',function(){setMode(b.getAttribute('data-m'));paint();});
    });
    function render(r){
      var to=$('b16to').value;
      var p=(to==='zh-CN')?Promise.resolve(r.zh):(to==='en'&&r.en)?Promise.resolve(r.en):gtx(r.zh,to).catch(function(){return r.en||r.zh});
      return p.then(function(target){
        $('b16out').innerHTML='<div style="text-align:center;padding:14px 0">'
          +'<div style="font-size:42px;font-weight:800;line-height:1.2">'+esc(target)+'</div>'
          +'<div style="font-size:20px;margin-top:8px">中文：'+esc(r.zh)+(r.en?'　·　English: '+esc(r.en):'')+'</div>'
          +(r.alt&&r.alt.length?'<div style="color:var(--dim,#64748b);margin-top:6px">也可能是：'+esc(r.alt.join('、'))+'</div>':'')
          +'<div style="color:var(--dim,#64748b);font-size:12px;margin-top:6px">来源：'+esc(r.src)+(r.prob?' · 置信度 '+Math.round(r.prob*100)+'%':'')+'</div>'
          +'<button id="b16speak" type="button" style="margin-top:14px;background:var(--accent,#0284c7);color:#fff;border:0;border-radius:999px;padding:12px 28px;font-size:16px;font-weight:700;cursor:pointer">🔊 朗读</button></div>';
        $('b16speak').onclick=function(){speak(target,to)};
      });
    }
    $('b16to').onchange=function(){try{localStorage.setItem('b5-target-lang',this.value)}catch(e){} if(last)render(last)};
    $('b16file').onchange=function(){
      var f=this.files[0]; if(!f)return;
      if(!window.__batch5){$('b16status').textContent='识物组件加载中，请稍后再试。';return}
      last=null; $('b16out').innerHTML=''; $('b16status').textContent='识别物体中…';
      var t0=Date.now();
      window.__batch5.compress(f,1024,0.82).then(function(dataUrl){
        $('b16img').src=dataUrl; $('b16img').style.display='block';
        $('b16status').textContent='视觉AI识别中…（多通道重试，可能稍慢）';
        return window.__batch5.visionLLM(dataUrl);
      }).then(function(r){last=r;return render(r).then(function(){$('b16status').textContent='完成，用时 '+((Date.now()-t0)/1000).toFixed(1)+' 秒'})})
      .catch(function(e){$('b16status').textContent='';$('b16out').innerHTML='<p>没识别出来：'+esc(e.message)+'。请让物体占满画面、光线充足再拍。</p>'});
    };
    paint();
  }
  var timer=null;
  function schedule(){clearTimeout(timer);timer=setTimeout(build,150)}
  new MutationObserver(schedule).observe(document.documentElement,{childList:true,subtree:true});
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',build);else build();
  window.__b16={build:build};
})();
