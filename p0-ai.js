/*! p0-ai.js — AI智能中心 P0：上下文记忆翻译 / 专业领域翻译 / 反向检测增强 / 个人语言记忆
 * 真实逻辑：LLM 走 proai.settings.v1（免费 Pollinations / 自带Key），失败降级 Google gtx 并明示；
 * 术语库/记忆/复习数据存本机 localStorage，可导出删除。无假评分、无虚假准确率。 */
(function(){
'use strict';
var LS={ctx:'p0.ctx.v1',gloss:'p0.gloss.v1',custom:'p0.customTerms.v1',review:'p0.review.v1'};
function load(k,d){try{var v=localStorage.getItem(k);return v?JSON.parse(v):d}catch(e){return d}}
function save(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}

/* ---------- LLM 通道（复用 AI助手设置） ---------- */
function llm(messages){
  var s=load('proai.settings.v1',{provider:'free',freeEnabled:true});
  var free=s.provider==='free'||!s.apiKey;
  if(free&&s.freeEnabled===false)return Promise.reject(new Error('免费通道已关闭且未配置自带 Key'));
  var url=free?'https://text.pollinations.ai/openai':(s.baseURL.replace(/\/+$/,'')+(/\/chat\/completions$/.test(s.baseURL)?'':'/chat/completions'));
  var headers={'Content-Type':'application/json'};if(!free)headers.Authorization='Bearer '+s.apiKey;
  return fetch(url,{method:'POST',headers:headers,body:JSON.stringify({messages:messages,model:free?'openai':s.model,temperature:0.2})})
  .then(function(r){return r.text().then(function(t){var d;try{d=JSON.parse(t)}catch(e){}
    if(!r.ok)throw new Error('HTTP '+r.status+(r.status===402||r.status===429?' 免费通道限流':'')); 
    var c=d&&d.choices&&d.choices[0]&&d.choices[0].message&&d.choices[0].message.content;
    if(!c)throw new Error('LLM 返回空内容');return{text:c.trim(),channel:free?'免费通道 Pollinations':'自带 Key'};})});
}
function gtx(text,sl,tl){
  return fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl='+encodeURIComponent(sl||'auto')+'&tl='+encodeURIComponent(tl)+'&dt=t&q='+encodeURIComponent(text))
  .then(function(r){if(!r.ok)throw new Error('gtx HTTP '+r.status);return r.json()})
  .then(function(d){var o=(d[0]||[]).map(function(x){return x[0]||''}).join('');if(!o)throw new Error('gtx 空译文');return o});
}

/* ---------- 专业术语包（预置，覆盖有限如实标注条数） ---------- */
var DOMAINS={
 '医学':[['hypertension','高血压'],['myocardial infarction','心肌梗死'],['contraindication','禁忌症'],['dosage','剂量'],['prognosis','预后'],['diagnosis','诊断'],['symptom','症状'],['vaccine','疫苗'],['antibiotic','抗生素'],['blood pressure','血压'],['clinical trial','临床试验'],['side effect','副作用'],['prescription','处方'],['surgery','手术'],['infection','感染'],['chronic','慢性的'],['acute','急性的'],['therapy','治疗'],['patient','患者'],['immune system','免疫系统']],
 '法律':[['contract','合同'],['liability','责任'],['plaintiff','原告'],['defendant','被告'],['jurisdiction','管辖权'],['arbitration','仲裁'],['breach of contract','违约'],['damages','损害赔偿'],['intellectual property','知识产权'],['trademark','商标'],['patent','专利'],['copyright','版权'],['clause','条款'],['evidence','证据'],['court','法院'],['lawsuit','诉讼'],['settlement','和解'],['obligation','义务'],['termination','终止'],['confidentiality','保密']],
 '机械':[['torque','扭矩'],['bearing','轴承'],['gear','齿轮'],['tolerance','公差'],['shaft','轴'],['valve','阀门'],['pump','泵'],['hydraulic','液压的'],['pneumatic','气动的'],['welding','焊接'],['casting','铸造'],['machining','机加工'],['assembly','装配'],['lubrication','润滑'],['vibration','振动'],['fatigue','疲劳'],['stiffness','刚度'],['actuator','执行器'],['sensor','传感器'],['coupling','联轴器']],
 '半导体':[['wafer','晶圆'],['lithography','光刻'],['etching','刻蚀'],['deposition','沉积'],['doping','掺杂'],['transistor','晶体管'],['yield','良率'],['fab','晶圆厂'],['die','裸片'],['packaging','封装'],['substrate','衬底'],['photoresist','光刻胶'],['annealing','退火'],['ion implantation','离子注入'],['metrology','量测'],['defect','缺陷'],['node','制程节点'],['gate','栅极'],['channel','沟道'],['interconnect','互连']],
 '计算机':[['algorithm','算法'],['database','数据库'],['server','服务器'],['bandwidth','带宽'],['latency','延迟'],['encryption','加密'],['interface','接口'],['compiler','编译器'],['kernel','内核'],['cache','缓存'],['thread','线程'],['protocol','协议'],['framework','框架'],['deployment','部署'],['repository','代码仓库'],['variable','变量'],['function','函数'],['runtime','运行时'],['scalability','可扩展性'],['authentication','身份验证']],
 '金融':[['interest rate','利率'],['inflation','通货膨胀'],['dividend','股息'],['equity','股权'],['bond','债券'],['portfolio','投资组合'],['asset','资产'],['liability','负债'],['revenue','营收'],['profit margin','利润率'],['cash flow','现金流'],['exchange rate','汇率'],['mortgage','抵押贷款'],['derivative','衍生品'],['liquidity','流动性'],['valuation','估值'],['shareholder','股东'],['audit','审计'],['fiscal year','财年'],['capital','资本']]
};
function allTerms(domain){var custom=load(LS.custom,[]);return (DOMAINS[domain]||[]).concat(custom)}
window.__p0Terms={DOMAINS:DOMAINS,allTerms:allTerms};
function termHits(text,domain){return allTerms(domain).filter(function(p){return text.toLowerCase().indexOf(p[0].toLowerCase())>=0})}

/* ---------- 反向检测：词级 diff + 数字/专名遗漏检查（规则，不造假百分比） ---------- */
function tokens(s){return String(s).toLowerCase().replace(/[^\p{L}\p{N}\s]/gu,' ').split(/\s+/).filter(Boolean)}
function diffWords(a,b){
  var A=tokens(a),B=tokens(b),m=A.length,n=B.length,dp=[];
  for(var i=0;i<=m;i++){dp.push(new Array(n+1).fill(0))}
  for(i=m-1;i>=0;i--)for(var j=n-1;j>=0;j--)dp[i][j]=A[i]===B[j]?dp[i+1][j+1]+1:Math.max(dp[i+1][j],dp[i][j+1]);
  var out=[],x=0,y=0;
  while(x<m&&y<n){if(A[x]===B[y]){out.push({t:A[x],k:'same'});x++;y++}
    else if(dp[x+1][y]>=dp[x][y+1]){out.push({t:A[x],k:'missing'});x++}
    else{out.push({t:B[y],k:'added'});y++}}
  while(x<m)out.push({t:A[x++],k:'missing'});while(y<n)out.push({t:B[y++],k:'added'});
  return out;
}
function omissionCheck(orig,back){
  var issues=[],nums=orig.match(/\d+(?:[.,]\d+)?%?/g)||[];
  nums.forEach(function(num){if(back.indexOf(num)<0)issues.push('数字「'+num+'」在回译中未出现，可能遗漏或被改写')});
  var caps=orig.match(/\b[A-Z][a-zA-Z]{2,}\b/g)||[];
  caps.forEach(function(w){if(back.toLowerCase().indexOf(w.toLowerCase())<0)issues.push('专名「'+w+'」在回译中未出现')});
  return issues;
}

/* ---------- 个人语言记忆：SM-2 简化排期 ---------- */
function reviewStore(){return load(LS.review,{})}
function addReview(word,meaning){
  var st=reviewStore();if(!st[word])st[word]={meaning:meaning||'',ef:2.5,interval:0,due:Date.now(),reps:0,lapses:0};
  else if(meaning)st[word].meaning=meaning;save(LS.review,st);
}
function grade(word,q){ // q: 2记得 1模糊 0忘了
  var st=reviewStore(),c=st[word];if(!c)return;
  if(q===0){c.lapses++;c.reps=0;c.interval=0;c.ef=Math.max(1.3,c.ef-0.2)}
  else{c.reps++;c.ef=Math.max(1.3,c.ef+(q===2?0.1:-0.05));
    c.interval=c.reps===1?1:c.reps===2?3:Math.round(Math.max(1,c.interval)*c.ef)}
  c.due=Date.now()+c.interval*86400000;save(LS.review,st);return c;
}
function dueList(){var st=reviewStore(),now=Date.now();
  return Object.keys(st).filter(function(w){return st[w].due<=now}).map(function(w){return{word:w,meaning:st[w].meaning,reps:st[w].reps}})}

/* ---------- UI ---------- */
var CSS='.p0btn{display:none!important;position:fixed;right:14px;top:calc(150px + env(safe-area-inset-top));z-index:9997;background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:999px;padding:8px 14px;font-weight:600;font-size:13px}'
+'.p0panel{position:fixed;inset:0;z-index:10001;background:#0a0f1a;color:#e2e8f0;overflow:auto;padding:18px 16px 90px}'
+'.p0panel h2{font-size:22px;margin:4px 0 12px}.p0tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px}'
+'.p0tabs button{background:#16233c;color:#cbd5e1;border:1px solid #263650;border-radius:999px;padding:9px 14px;font-size:14px}'
+'.p0tabs button.on{background:linear-gradient(90deg,#2ec2ff,#0a7cff);color:#fff;border:0;font-weight:700}'
+'.p0panel textarea,.p0panel input,.p0panel select{width:100%;box-sizing:border-box;background:#111c30;color:#e2e8f0;border:1px solid #263650;border-radius:14px;padding:12px;font-size:15px;margin:6px 0}'
+'.p0go{background:linear-gradient(90deg,#2ec2ff,#0a7cff,#0057e8);color:#fff;border:0;border-radius:999px;padding:12px 22px;font-size:15px;font-weight:700;margin:8px 6px 8px 0}'
+'.p0sub{background:#16233c;color:#cbd5e1;border:1px solid #263650;border-radius:999px;padding:11px 18px;font-size:14px;margin:8px 6px 8px 0}'
+'.p0out{background:#111c30;border:1px solid #263650;border-radius:16px;padding:14px;margin:10px 0;line-height:1.7;white-space:pre-wrap;word-break:break-word}'
+'.p0note{color:#94a3b8;font-size:13px;line-height:1.6}.p0hit{background:rgba(10,124,255,.25);border-radius:4px;padding:0 3px}'
+'.p0miss{background:rgba(239,68,68,.35);border-radius:4px;padding:0 3px}.p0add{background:rgba(34,197,94,.3);border-radius:4px;padding:0 3px}'
+'.p0card{background:#111c30;border:1px solid #263650;border-radius:16px;padding:14px;margin:10px 0}';
var LANGS=[['en','英文'],['zh-CN','简体中文'],['ja','日语'],['ko','韩语'],['fr','法语'],['de','德语'],['es','西班牙语']];
function langOpts(sel){return LANGS.map(function(l){return'<option value="'+l[0]+'"'+(l[0]===sel?' selected':'')+'>'+l[1]+'</option>'}).join('')}

function mount(){
  if(document.getElementById('p0Btn'))return;
  var st=document.createElement('style');st.textContent=CSS;document.head.appendChild(st);
  var btn=document.createElement('button');btn.id='p0Btn';btn.className='p0btn';btn.textContent='🧠 AI智能中心';
  document.body.appendChild(btn);
  btn.onclick=function(){openPanel()};
}
function openPanel(){
  var old=document.getElementById('p0Panel');if(old)old.remove();
  var p=document.createElement('div');p.id='p0Panel';p.className='p0panel';
  p.innerHTML='<button class="p0sub" id="p0Close">✕ 关闭</button><h2>🧠 AI 智能中心</h2>'
  +'<div class="p0tabs">'
  +'<button data-t="ctx" class="on">上下文记忆翻译</button><button data-t="pro">专业领域翻译</button>'
  +'<button data-t="rev">反向检测</button><button data-t="mem">个人语言记忆</button></div>'
  +'<div id="p0Body"></div>';
  document.body.appendChild(p);
  p.querySelector('#p0Close').onclick=function(){p.remove()};
  var tabs=p.querySelectorAll('.p0tabs button');
  tabs.forEach(function(b){b.onclick=function(){tabs.forEach(function(x){x.classList.remove('on')});b.classList.add('on');render(b.dataset.t)}});
  render('ctx');
  function body(){return p.querySelector('#p0Body')}
  function busy(el,msg){el.innerHTML='<div class="p0out">'+esc(msg||'处理中…')+'</div>'}

  function render(tab){
    if(tab==='ctx'){
      var mem=load(LS.ctx,[]),gloss=load(LS.gloss,'');
      body().innerHTML='<p class="p0note">逐段翻译长文/对话，系统记住最近10段原文+译文与术语表，保持译法一致。记忆会随请求发给LLM通道，可随时清空。</p>'
      +'<label>目标语言<select id="ctxLang">'+langOpts('en')+'</select></label>'
      +'<textarea id="ctxIn" rows="4" placeholder="输入这一段要翻译的话"></textarea>'
      +'<textarea id="ctxGloss" rows="2" placeholder="术语锁定表（每行：原文=译法）">'+esc(gloss)+'</textarea>'
      +'<button class="p0go" id="ctxGo">翻译本段</button><button class="p0sub" id="ctxClear">清空记忆</button>'
      +'<div id="ctxOut"></div><div class="p0card"><b>已记住 '+mem.length+' 段</b><div class="p0note">'
      +mem.map(function(m,i){return (i+1)+'. '+esc(m.src.slice(0,60))+' → '+esc(m.dst.slice(0,60))}).join('<br>')+'</div></div>';
      body().querySelector('#ctxClear').onclick=function(){save(LS.ctx,[]);render('ctx')};
      body().querySelector('#ctxGo').onclick=function(){
        var src=body().querySelector('#ctxIn').value.trim();if(!src)return;
        var lang=body().querySelector('#ctxLang').value;
        var g=body().querySelector('#ctxGloss').value;save(LS.gloss,g);
        var out=body().querySelector('#ctxOut');busy(out,'翻译中（带上下文记忆）…');
        var hist=load(LS.ctx,[]).slice(-10);
        var msgs=[{role:'system',content:'你是专业翻译。把用户文本翻译为'+lang+'，只输出译文。保持与历史译文术语/语气一致。'+(g?'术语锁定表（必须遵守）：\n'+g:'')}];
        hist.forEach(function(m){msgs.push({role:'user',content:m.src});msgs.push({role:'assistant',content:m.dst})});
        msgs.push({role:'user',content:src});
        llm(msgs).then(function(r){done(r.text,r.channel)})
        .catch(function(e){return gtx(src,'auto',lang).then(function(t){done(t,'LLM不可用（'+e.message+'），已降级普通翻译，上下文记忆未生效')})})
        .catch(function(e){out.innerHTML='<div class="p0out">失败：'+esc(e.message)+'</div>'});
        function done(dst,note){
          var m=load(LS.ctx,[]);m.push({src:src,dst:dst});save(LS.ctx,m.slice(-20));
          out.innerHTML='<div class="p0out">'+esc(dst)+'</div><p class="p0note">'+esc(note)+' · 已记入上下文（共'+Math.min(m.length,20)+'段）</p>';
        }
      };
    }
    if(tab==='pro'){
      var custom=load(LS.custom,[]);
      body().innerHTML='<p class="p0note">选专业领域，预置术语包+你的自定义术语强制生效，命中术语高亮。预置包每领域20条，覆盖有限。</p>'
      +'<label>领域<select id="proDom">'+Object.keys(DOMAINS).map(function(d){return'<option>'+d+'</option>'}).join('')+'</select></label>'
      +'<label>目标语言<select id="proLang">'+langOpts('zh-CN')+'</select></label>'
      +'<textarea id="proIn" rows="4" placeholder="输入专业文本（英文术语会自动按词库译）"></textarea>'
      +'<button class="p0go" id="proGo">专业翻译</button><div id="proOut"></div>'
      +'<div class="p0card"><b>自定义术语（'+custom.length+'条）</b>'
      +'<input id="ctA" placeholder="原文术语"><input id="ctB" placeholder="指定译法">'
      +'<button class="p0sub" id="ctAdd">添加术语</button><button class="p0sub" id="ctExp">导出JSON</button>'
      +'<button class="p0sub" id="ctImp">导入JSON</button><input type="file" id="ctFile" accept=".json" style="display:none">'
      +'<div class="p0note">'+custom.map(function(c){return esc(c[0])+' → '+esc(c[1])}).join('<br>')+'</div></div>';
      body().querySelector('#ctAdd').onclick=function(){
        var a=body().querySelector('#ctA').value.trim(),b=body().querySelector('#ctB').value.trim();
        if(!a||!b)return;var c=load(LS.custom,[]);c.push([a,b]);save(LS.custom,c);render('pro')};
      body().querySelector('#ctExp').onclick=function(){
        var blob=new Blob([JSON.stringify(load(LS.custom,[]),null,2)],{type:'application/json'});
        var a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='custom-terms.json';a.click()};
      var file=body().querySelector('#ctFile');
      body().querySelector('#ctImp').onclick=function(){file.click()};
      file.onchange=function(){var f=file.files[0];if(!f)return;f.text().then(function(t){
        try{var arr=JSON.parse(t);if(!Array.isArray(arr))throw 0;
          save(LS.custom,arr.filter(function(x){return Array.isArray(x)&&x[0]&&x[1]}));render('pro')}
        catch(e){alert('导入失败：需为 [[原文,译法],...] JSON')}})};
      body().querySelector('#proGo').onclick=function(){
        var src=body().querySelector('#proIn').value.trim();if(!src)return;
        var dom=body().querySelector('#proDom').value,lang=body().querySelector('#proLang').value;
        var hits=termHits(src,dom),out=body().querySelector('#proOut');busy(out,'专业翻译中…');
        var msgs=[{role:'system',content:'你是'+dom+'领域专业翻译，译为'+lang+'，只输出译文。以下术语必须按指定译法：\n'+hits.map(function(h){return h[0]+' = '+h[1]}).join('\n')},
                  {role:'user',content:src}];
        llm(msgs).then(function(r){done(r.text,r.channel)})
        .catch(function(e){return gtx(src,'auto',lang).then(function(t){
          hits.forEach(function(h){t=t.replace(new RegExp(h[0].replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi'),h[1])});
          done(t,'LLM不可用（'+e.message+'），降级普通翻译+术语强制替换')})})
        .catch(function(e){out.innerHTML='<div class="p0out">失败：'+esc(e.message)+'</div>'});
        function done(dst,note){
          var html=esc(dst);
          hits.forEach(function(h){html=html.split(esc(h[1])).join('<span class="p0hit">'+esc(h[1])+'</span>')});
          out.innerHTML='<div class="p0out">'+html+'</div><p class="p0note">'+esc(note)+' · 术语命中 '+hits.length+' 处：'
          +hits.map(function(h){return esc(h[0])+'→'+esc(h[1])}).join('；')+'</p>';
        }
      };
    }
    if(tab==='rev'){
      body().innerHTML='<p class="p0note">把译文回译成原文语言，与原文逐词对比：红色=回译中消失（可能遗漏），绿色=新增。只做差异提示，不编造准确率。</p>'
      +'<textarea id="revOrig" rows="3" placeholder="原文"></textarea>'
      +'<textarea id="revTrans" rows="3" placeholder="译文"></textarea>'
      +'<label>原文语言<select id="revLang">'+langOpts('en')+'</select></label>'
      +'<button class="p0go" id="revGo">反向检测</button><div id="revOut"></div>';
      body().querySelector('#revGo').onclick=function(){
        var orig=body().querySelector('#revOrig').value.trim(),trans=body().querySelector('#revTrans').value.trim();
        if(!orig||!trans)return;var lang=body().querySelector('#revLang').value;
        var out=body().querySelector('#revOut');busy(out,'回译检测中…');
        gtx(trans,'auto',lang).then(function(back){
          var d=diffWords(orig,back),issues=omissionCheck(orig,back);
          var html=d.map(function(x){return x.k==='same'?esc(x.t):'<span class="'+(x.k==='missing'?'p0miss':'p0add')+'">'+esc(x.t)+'</span>'}).join(' ');
          out.innerHTML='<div class="p0out"><b>回译：</b>'+esc(back)+'</div><div class="p0out"><b>对比原文：</b>'+html+'</div>'
          +(issues.length?'<div class="p0out">⚠ '+issues.map(esc).join('<br>⚠ ')+'</div>':'<p class="p0note">数字与专名未发现遗漏。</p>');
        }).catch(function(e){out.innerHTML='<div class="p0out">失败：'+esc(e.message)+'</div>'});
      };
    }
    if(tab==='mem'){
      var due=dueList(),st=reviewStore(),total=Object.keys(st).length;
      body().innerHTML='<p class="p0note">生词按记忆曲线排期（记得→间隔拉长，忘了→明天重来）。共 '+total+' 词，今日待复习 '+due.length+' 词。</p>'
      +'<input id="memW" placeholder="生词"><input id="memM" placeholder="释义">'
      +'<button class="p0go" id="memAdd">加入记忆</button><button class="p0sub" id="memImp">从本机记录导入</button>'
      +'<div id="memList">'+due.map(function(c,i){
          return '<div class="p0card"><b style="font-size:19px">'+esc(c.word)+'</b> <span class="p0note">复习过'+c.reps+'次</span>'
          +'<div class="p0note" id="memMean'+i+'" style="display:none">'+esc(c.meaning||'（无释义）')+'</div>'
          +'<button class="p0sub" data-show="'+i+'">看释义</button>'
          +'<button class="p0sub" data-g="2" data-w="'+esc(c.word)+'">记得</button>'
          +'<button class="p0sub" data-g="1" data-w="'+esc(c.word)+'">模糊</button>'
          +'<button class="p0sub" data-g="0" data-w="'+esc(c.word)+'">忘了</button></div>'}).join('')
      +(due.length?'':'<div class="p0out">今日没有待复习的词 🎉</div>')+'</div>';
      body().querySelector('#memAdd').onclick=function(){
        var w=body().querySelector('#memW').value.trim();if(!w)return;
        addReview(w,body().querySelector('#memM').value.trim());render('mem')};
      body().querySelector('#memImp').onclick=function(){
        var n=0;for(var i=0;i<localStorage.length;i++){var k=localStorage.key(i);
          if(k.indexOf('p0.')===0)continue;
          try{var v=JSON.parse(localStorage.getItem(k));
            (function walk(o){if(Array.isArray(o))o.forEach(walk);
              else if(o&&typeof o==='object'){var w=o.word||o.term||o.source||o.src;
                if(typeof w==='string'&&w.length>1&&w.length<40&&/[a-zA-Z]/.test(w)){addReview(w,o.meaning||o.translation||o.dst||'');n++}}
            })(v)}catch(e){}}
        alert('从本机记录导入 '+n+' 条（已去重合并）');render('mem')};
      body().querySelectorAll('[data-show]').forEach(function(b){b.onclick=function(){
        body().querySelector('#memMean'+b.dataset.show).style.display=''}});
      body().querySelectorAll('[data-g]').forEach(function(b){b.onclick=function(){
        grade(b.dataset.w,Number(b.dataset.g));render('mem')}});
    }
  }
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',function(){setTimeout(mount,600)});
else setTimeout(mount,600);
window.__openP0AI=function(){mount();openPanel();};
window.__p0={diffWords:diffWords,omissionCheck:omissionCheck,termHits:termHits,grade:grade,addReview:addReview,dueList:dueList,DOMAINS:DOMAINS,open:window.__openP0AI};
})();
