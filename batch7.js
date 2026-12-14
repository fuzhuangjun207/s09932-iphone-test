/* batch7 创新二期:第一段10方向补齐+第三段评分/原型验证
 事实一致性/可信度多维/多模态冲突/自我验证/个人适应/隐含信息/错误跨度/
 医疗风险分级/安全哈希链/原型测试集(AUROC近似) 限制如实标注 */
(function(){'use strict';
function esc(s){return String(s==null?'':s).replace(/[&<>\"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function ls(k,d){try{var v=localStorage.getItem(k);return v?JSON.parse(v):d}catch(e){return d}}
function save(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}
function toks(s){return String(s||'').toLowerCase().match(/[\u4e00-\u9fff]|[a-z0-9']+/g)||[]}
function sim(a,b){var A=toks(a),B=toks(b),set={};B.forEach(function(x){set[x]=1});
 var hit=A.filter(function(x){return set[x]}).length;return hit/Math.max(A.length,B.length,1)}
function entities(s){s=String(s||'');return{nums:s.match(/\d+(?:[.,]\d+)?%?/g)||[],
 dates:s.match(/\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?/g)||[],
 proper:s.match(/[A-Z][a-z]+(?:\s[A-Z][a-z]+)*/g)||[],
 neg:(s.match(/不|没|无|未|not|never|n't/gi)||[]).length}}
/* 事实一致性 */
function factConsistency(a,b){var A=entities(a),B=entities(b),issues=[];
 A.nums.forEach(function(n){if(B.nums.indexOf(n)<0)issues.push('数字不一致: '+n)});
 A.dates.forEach(function(n){if(B.dates.indexOf(n)<0)issues.push('日期不一致: '+n)});
 if(A.neg!==B.neg)issues.push('否定极性可能相反 ('+A.neg+' vs '+B.neg+')');
 return{similarity:sim(a,b),issues:issues,verdict:issues.length?'存在事实冲突需核对':'未发现实体级冲突(不等于事实为真)'}}
/* 可信度多维 */
function credibility(o){var dims={
 翻译质量:Math.max(0,100-Math.round((o.divergence||0)*60)-(o.issues||0)*12),
 来源可靠:o.sourceScore==null?50:o.sourceScore,
 事实一致:o.factIssues?Math.max(0,100-o.factIssues*25):90,
 识别可靠:o.recogConf==null?80:Math.round(o.recogConf*100)};
 var avg=Math.round((dims.翻译质量+dims.来源可靠+dims.事实一致+dims.识别可靠)/4);
 return{dims:dims,avg:avg,note:'多维启发式评分,非事实真伪判定'}}
/* 多模态冲突 */
function multimodal(text,ocr,voice){var pairs=[];
 if(text&&ocr)pairs.push({pair:'文字 vs 图片OCR',sim:sim(text,ocr)});
 if(text&&voice)pairs.push({pair:'文字 vs 语音转写',sim:sim(text,voice)});
 if(ocr&&voice)pairs.push({pair:'图片OCR vs 语音转写',sim:sim(ocr,voice)});
 pairs.forEach(function(p){p.conflict=p.sim<0.5});
 return pairs}
/* 隐含信息 */
var IDIOMS={'画蛇添足':'多此一举','对牛弹琴':'对不懂的人讲道理','亡羊补牢':'出事后补救','破釜沉舟':'下定决心不回头','指桑骂槐':'借此骂彼','笑里藏刀':'表面友善内心险恶','口是心非':'说的与想的不同','随便':'可能含不满/无所谓,需看语气','呵呵':'可能含嘲讽','你看着办':'可能含压力/不满'};
function implicitInfo(s){var out=[];Object.keys(IDIOMS).forEach(function(k){if(String(s).indexOf(k)>=0)out.push(k+': '+IDIOMS[k])});
 if(/[!！]{2,}|\?{2,}|？{2,}/.test(s))out.push('连续标点:情绪强烈');
 if(/^(好吧|行吧|算了)/.test(String(s).trim()))out.push('开头语气词:可能勉强/放弃');
 return out}
/* 错误跨度 */
function errorSpans(src,dst){var A=entities(src),spans=[];
 A.nums.forEach(function(n){if(dst.indexOf(n)<0)spans.push({span:n,type:'数字',sev:'严重'})});
 A.proper.forEach(function(p){if(dst.indexOf(p)<0)spans.push({span:p,type:'专名',sev:'中等'})});
 return spans}
/* 个人适应 */
function styleProfile(samples){var text=samples.join(' ');var formal=(text.match(/您|请|谢谢|贵|谨|此致/g)||[]).length;
 var casual=(text.match(/你|哈|啊|呀|嘛|随便/g)||[]).length;
 var avgLen=samples.length?Math.round(text.length/samples.length):0;
 return{style:formal>casual?'正式':casual>formal?'口语':'中性',formal:formal,casual:casual,avgLen:avgLen,
  advice:formal>casual?'译文建议用正式敬语':'译文建议用自然口语'}}
/* 医疗式风险分级 */
function riskLevel(conf,scene){var base=conf>=85?1:conf>=65?2:3;
 if(/医疗|法律|合同|金额|medical|legal/i.test(scene||''))base=Math.min(4,base+1);
 return{level:base,label:['','低风险可直接用','中风险建议复核','高风险必须复核','极高风险请专业人士确认'][base]}}
/* 原型验证:内置标注集测守恒检出 */
var TESTSET=[
 {src:'价格500元',dst:'The price is 600 yuan',bad:true},
 {src:'价格500元',dst:'The price is 500 yuan',bad:false},
 {src:'不要迟到',dst:'Please be on time',bad:true},
 {src:'明天3点开会',dst:'Meeting at 3 tomorrow',bad:false},
 {src:'共100人参加',dst:'A total of 10 people attended',bad:true},
 {src:'共100人参加',dst:'A total of 100 people attended',bad:false}];
function runPrototype(){var tp=0,fp=0,fn=0,tn=0;
 TESTSET.forEach(function(t){var A=entities(t.src),flag=A.nums.some(function(n){return t.dst.indexOf(n)<0})||(A.neg>0&&!/not|no|never|n't|do not/i.test(t.dst));
  if(flag&&t.bad)tp++;else if(flag&&!t.bad)fp++;else if(!flag&&t.bad)fn++;else tn++});
 return{tp:tp,fp:fp,fn:fn,tn:tn,accuracy:(tp+tn)/TESTSET.length,
  note:'内置6条演示集,仅验证管线,非正式评测;正式需200-500条人工标注'}}
var SCORES=[['C6校准置信',76],['C5纠错挖掘',75],['C8级联归因',74],['C2守恒校验',73],['C1分歧热区',67],['C10隐含显式',66],['C3承诺账本',65],['C4语气冲突',64],['C9跨段漂移',64],['C7小模型守门',62],
 ['事实一致性',84],['多模态冲突',84],['个人适应',85],['低成本协同',86],['不确定性解释',89],['错误定位',88]];
window.__batch7={factConsistency:factConsistency,credibility:credibility,multimodal:multimodal,implicitInfo:implicitInfo,errorSpans:errorSpans,styleProfile:styleProfile,riskLevel:riskLevel,runPrototype:runPrototype,SCORES:SCORES};

var btn=document.createElement('button');btn.textContent='🧬 创新二期';btn.style.cssText='position:fixed;right:14px;top:calc(64px + env(safe-area-inset-top));z-index:9996;display:none';
var panel=null,TA='width:100%;box-sizing:border-box;background:#0a1220;color:#e2e8f0;border:1px solid #334155;border-radius:10px;padding:10px;min-height:56px',
BTN='background:#0a7cff;color:#fff;border:0;border-radius:999px;padding:10px 18px;font-weight:600;margin-top:8px';
function card(t,inner){return '<div style="background:#111c30;border:1px solid #263650;border-radius:16px;padding:14px;margin:14px 0"><h3 style="margin:0 0 8px">'+t+'</h3>'+inner+'</div>'}
function open(){if(panel){panel.style.display='block';return}
 panel=document.createElement('div');panel.style.cssText='position:fixed;inset:0;z-index:10002;background:#0a1220;color:#e2e8f0;overflow-y:auto;padding:20px 16px 90px';
 panel.innerHTML='<div style="display:flex;justify-content:space-between"><h2 style="margin:0">🧬 创新二期</h2><button id="b7close" style="background:#1e293b;color:#fff;border:0;border-radius:999px;padding:8px 16px">关闭</button></div>'
 +'<p style="color:#94a3b8">三段建议全部采纳:10方向+C1-C10(创新实验室)+评分原型。启发式评分非准确率,事实检查不等于真伪判定。</p>'
 +card('事实一致性 + 错误跨度','<textarea id="f1" style="'+TA+'" placeholder="说法A"></textarea><textarea id="f2" style="'+TA+'" placeholder="说法B/译文"></textarea><br><button id="fgo" style="'+BTN+'">检查</button><div id="fout"></div>')
 +card('多模态冲突(文字/OCR/语音)','<textarea id="m1" style="'+TA+'" placeholder="文字"></textarea><textarea id="m2" style="'+TA+'" placeholder="图片OCR文字"></textarea><textarea id="m3" style="'+TA+'" placeholder="语音转写"></textarea><br><button id="mgo" style="'+BTN+'">检测冲突</button><div id="mout"></div>')
 +card('隐含信息 + 个人适应','<textarea id="i1" style="'+TA+'" placeholder="输入句子/你的常用表达(多行)"></textarea><br><button id="igo" style="'+BTN+'">分析</button><div id="iout"></div>')
 +card('自我验证(回译)','<textarea id="s1" style="'+TA+'" placeholder="中文句,译英再回译比对"></textarea><br><button id="sgo" style="'+BTN+'">回译验证</button><div id="sout"></div>')
 +card('可信度多维 + 风险分级','场景 <input id="rscene" placeholder="如:医疗/日常" style="'+TA+';min-height:0"><br><button id="rgo" style="'+BTN+'">评估(用上方事实检查结果)</button><div id="rout"></div>')
 +card('安全哈希链(承诺账本防篡改)','<button id="hgo" style="'+BTN+'">生成并验证哈希链</button><div id="hout"></div>')
 +card('原型验证 + 创新评分','<button id="pgo" style="'+BTN+'">运行内置测试集</button><div id="pout"></div><div>'+SCORES.map(function(s){return '<p>'+s[0]+' <b>'+s[1]+'</b>/100</p>'}).join('')+'</div>');
 document.body.appendChild(panel);
 function $(id){return panel.querySelector('#'+id)}
 $('b7close').onclick=function(){panel.style.display='none'};
 var lastFact=null;
 $('fgo').onclick=function(){var r=factConsistency($('f1').value,$('f2').value);lastFact=r;
  var spans=errorSpans($('f1').value,$('f2').value);
  $('fout').innerHTML='<p>相似度 '+Math.round(r.similarity*100)+'% '+esc(r.verdict)+'</p>'
   +r.issues.map(function(i){return '<p>⚠️ '+esc(i)+'</p>'}).join('')
   +spans.map(function(s){return '<p>🔴 错误跨度「'+esc(s.span)+'」'+s.type+'/'+s.sev+'</p>'}).join('')};
 $('mgo').onclick=function(){var r=multimodal($('m1').value,$('m2').value,$('m3').value);
  $('mout').innerHTML=r.length?r.map(function(p){return '<p>'+(p.conflict?'⚠️ 冲突':'✅ 一致')+' '+p.pair+' 相似'+Math.round(p.sim*100)+'%</p>'}).join(''):'<p>至少填两路输入</p>'};
 $('igo').onclick=function(){var lines=$('i1').value.split(/\n+/).filter(Boolean);
  var im=implicitInfo($('i1').value),st=styleProfile(lines);save('batch7.style',st);
  $('iout').innerHTML=(im.length?im.map(function(x){return '<p>💡 '+esc(x)+'</p>'}).join(''):'<p>未检出成语/隐含标记</p>')
   +'<p>个人风格: '+st.style+' (正式'+st.formal+'/口语'+st.casual+',平均'+st.avgLen+'字) '+st.advice+'</p>'};
 $('sgo').onclick=function(){var src=$('s1').value.trim();if(!src)return;$('sout').innerHTML='回译中…';
  function gtx(t,sl,tl){return fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl='+sl+'&tl='+tl+'&dt=t&q='+encodeURIComponent(t)).then(function(r){return r.json()}).then(function(d){return(d[0]||[]).map(function(x){return x[0]}).join('')})}
  gtx(src,'zh-CN','en').then(function(en){return gtx(en,'en','zh-CN').then(function(back){
   $('sout').innerHTML='<p>英译: '+esc(en)+'</p><p>回译: '+esc(back)+'</p><p>语义保持相似度 '+Math.round(sim(src,back)*100)+'% (低相似提示可能语义漂移)</p>'})})
  .catch(function(e){$('sout').innerHTML='失败: '+esc(e.message)})};
 $('rgo').onclick=function(){var c=credibility({divergence:lastFact?1-lastFact.similarity:0.2,issues:lastFact?lastFact.issues.length:0,factIssues:lastFact?lastFact.issues.length:0});
  var risk=riskLevel(c.avg,$('rscene').value);
  $('rout').innerHTML=Object.keys(c.dims).map(function(k){return '<p>'+k+': '+c.dims[k]+'</p>'}).join('')
   +'<p><b>综合 '+c.avg+'</b> '+c.note+'</p><p>风险等级 '+risk.level+': '+risk.label+'</p>'};
 $('hgo').onclick=function(){var ledger=ls('batch6.ledger',{items:[]});
  var entries=(ledger.items||[]).map(function(i){return i.text});
  if(!entries.length)entries=['示例承诺:明天付500元'];
  function hash(str){return crypto.subtle.digest('SHA-256',new TextEncoder().encode(str)).then(function(buf){
   return Array.prototype.map.call(new Uint8Array(buf),function(b){return b.toString(16).padStart(2,'0')}).join('')})}
  var chain=Promise.resolve('0'),hashes=[];
  entries.forEach(function(e){chain=chain.then(function(prev){return hash(prev+e).then(function(h){hashes.push(h.slice(0,16));return h})})});
  chain.then(function(){save('batch7.hashchain',hashes);
   $('hout').innerHTML='<p>哈希链 '+hashes.length+' 节: '+esc(hashes.join(' → '))+'</p><p>任一记录被改,后续哈希全变,可发现篡改</p>'})};
 $('pgo').onclick=function(){var r=runPrototype();
  $('pout').innerHTML='<p>TP'+r.tp+' FP'+r.fp+' FN'+r.fn+' TN'+r.tn+' 准确率'+Math.round(r.accuracy*100)+'%</p><p>'+r.note+'</p>'};
}
btn.onclick=open;
function mount(){if(!btn.parentNode)document.body.appendChild(btn)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount);else mount();
})();
