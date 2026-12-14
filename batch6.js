/* batch6 创新实验室 C1-C10 (去重已有功能,增量模块)
 C1多引擎分歧 C2守恒校验 C3承诺账本 C4语气冲突 C5纠错挖掘
 C6校准置信+原因码 C7小模型守门 C8级联归因 C9跨段漂移 C10隐含显式化
 限制如实标注:置信度为启发式融合未经人工标注校准,非准确率;语气仅声学粗特征 */
(function(){'use strict';
function esc(s){return String(s==null?'':s).replace(/[&<>\"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function ls(k,d){try{var v=localStorage.getItem(k);return v?JSON.parse(v):d}catch(e){return d}}
function save(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}
function gtx(t,to){return fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl='+to+'&dt=t&q='+encodeURIComponent(t)).then(function(r){if(!r.ok)throw new Error('Google '+r.status);return r.json()}).then(function(d){return(d[0]||[]).map(function(x){return x[0]}).join('')})}
function mymem(t,to){return fetch('https://api.mymemory.translated.net/get?q='+encodeURIComponent(t)+'&langpair=autodetect|'+to).then(function(r){return r.json()}).then(function(d){var s=d&&d.responseData&&d.responseData.translatedText;if(!s)throw new Error('MyMemory无结果');return s})}
function toks(s){return String(s||'').toLowerCase().match(/[\u4e00-\u9fff]|[a-z0-9']+/g)||[]}
/* C1 分歧 */
function divergence(a,b){var A=toks(a),B=toks(b),setB={},setA={};B.forEach(function(x){setB[x]=1});A.forEach(function(x){setA[x]=1});
 var onlyA=A.filter(function(x){return!setB[x]}),onlyB=B.filter(function(x){return!setA[x]});
 var denom=Math.max(A.length,B.length,1);var score=Math.min(1,(onlyA.length+onlyB.length)/(2*denom));
 return{score:score,onlyA:onlyA,onlyB:onlyB}}
/* C2 守恒 */
function extractEntities(s){s=String(s||'');
 var nums=s.match(/\d+(?:[.,]\d+)?%?/g)||[];
 var dates=s.match(/\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d{1,2}:\d{2}/g)||[];
 var neg=(s.match(/不|没|无|未|别|not|no |never|n't/gi)||[]).length;
 var proper=s.match(/[A-Z][a-z]+(?:\s[A-Z][a-z]+)*/g)||[];
 return{nums:nums,dates:dates,neg:neg,proper:proper}}
function conservation(src,dst){var a=extractEntities(src),b=extractEntities(dst),issues=[];
 a.nums.forEach(function(n){if(b.nums.indexOf(n)<0)issues.push({type:'数字丢失/改变',detail:n,sev:'确定'})});
 b.nums.forEach(function(n){if(a.nums.indexOf(n)<0)issues.push({type:'数字新增',detail:n,sev:'疑似'})});
 if(a.neg!==b.neg)issues.push({type:'否定标记数量不一致',detail:'原文'+a.neg+' 译文'+b.neg,sev:'疑似(跨语言否定表达不同,需人工核对)'});
 a.proper.forEach(function(p){if(dst.indexOf(p)<0&&/[A-Za-z]/.test(dst))issues.push({type:'专名未出现',detail:p,sev:'疑似(可能已音译)'})});
 return{src:a,dst:b,issues:issues}}
/* C3 承诺账本 */
function extractCommitments(text){var lines=String(text||'').split(/\n+/).filter(Boolean),out=[];
 lines.forEach(function(line,i){var money=line.match(/(\d+(?:\.\d+)?)\s*(元|块|美元|USD|\$|¥)/);
  var time=line.match(/(明天|后天|下周|今晚|今天|\d{1,2}月\d{1,2}日|\d{1,2}:\d{2}|tomorrow|next week)/i);
  var who=line.match(/^([^:：]{1,12})[:：]/);
  if(money||time||/答应|承诺|保证|会|will|promise/i.test(line))
   out.push({line:i+1,who:who?who[1].trim():'未知',money:money?money[0]:'',time:time?time[0]:'',text:line})});
 var conflicts=[];for(var i=0;i<out.length;i++)for(var j=i+1;j<out.length;j++){
  if(out[i].who===out[j].who&&out[i].money&&out[j].money&&out[i].money!==out[j].money)
   conflicts.push(out[i].who+' 金额冲突: '+out[i].money+' vs '+out[j].money+' (第'+out[i].line+'/'+out[j].line+'行)');
  if(out[i].who===out[j].who&&out[i].time&&out[j].time&&out[i].time!==out[j].time&&/答应|承诺|保证/.test(out[i].text+out[j].text))
   conflicts.push(out[i].who+' 时间可能冲突: '+out[i].time+' vs '+out[j].time);}
 return{items:out,conflicts:conflicts}}
/* C4 语气(文本情感+声学粗特征) */
var POS=['好','谢谢','开心','喜欢','great','good','thanks','happy','love'],NEG=['不','没','讨厌','生气','失望','bad','hate','angry','sorry','no'];
function sentiment(s){s=String(s||'').toLowerCase();var p=0,n=0;POS.forEach(function(w){if(s.indexOf(w)>=0)p++});NEG.forEach(function(w){if(s.indexOf(w)>=0)n++});return p-n}
/* C5 纠错挖掘 */
function mineCorrections(edits){var map={};var now=Date.now();
 edits.forEach(function(e){var key=e.srcFrag+'→'+e.pref;var ageDays=(now-(e.ts||now))/864e5;var w=Math.pow(0.5,ageDays/30);
  if(!map[key])map[key]={srcFrag:e.srcFrag,pref:e.pref,count:0,weight:0};map[key].count++;map[key].weight+=w});
 return Object.keys(map).map(function(k){return map[k]}).sort(function(a,b){return b.weight-a.weight})}
/* C6 置信融合(启发式,未校准) */
function confidence(signals){var score=100,reasons=[];
 if(signals.divergence>0.3){score-=Math.round(signals.divergence*40);reasons.push('多引擎分歧'+Math.round(signals.divergence*100)+'%')}
 if(signals.conservationIssues>0){score-=signals.conservationIssues*15;reasons.push('守恒问题'+signals.conservationIssues+'处')}
 if(signals.lengthRatio&&(signals.lengthRatio<0.4||signals.lengthRatio>2.5)){score-=15;reasons.push('译文长度异常')}
 if(signals.recogConf!=null&&signals.recogConf<0.7){score-=Math.round((0.7-signals.recogConf)*40);reasons.push('识别置信低')}
 score=Math.max(5,Math.min(99,score));
 return{score:score,level:score>=85?'可信':score>=65?'建议复核':'重点复核',reasons:reasons.length?reasons:['无明显风险信号'],
  note:'启发式融合分,未经人工标注校准,不等于准确率'}}
/* C8 级联归因 */
function attribution(recogConf,transConf){var r=1-recogConf,t=1-transConf,total=r+t||1;
 return{recogShare:Math.round(r/total*100),transShare:Math.round(t/total*100),
  verdict:r>t?'错误更可能出在识别阶段(OCR/ASR)':'错误更可能出在翻译阶段'}}
/* C9 跨段漂移 */
function drift(srcParas,dstParas){var map={},issues=[];
 srcParas.forEach(function(p,i){var zh=p.match(/[\u4e00-\u9fff]+/g)||[],terms=[];zh.forEach(function(w){for(var k=0;k+2<=w.length;k++)terms.push(w.substr(k,2))});
  terms.forEach(function(term){if(!map[term])map[term]=[];map[term].push(i)})});
 Object.keys(map).forEach(function(term){var idx=map[term];if(idx.length<2)return;
  var dsts=idx.map(function(i){return dstParas[i]||''});
  var uniq={};dsts.forEach(function(d){uniq[d]=1});
  if(Object.keys(uniq).length>1)issues.push({term:term,paras:idx.map(function(i){return i+1}),note:'同一原文词在不同段落出现,译文段落互不相同,请核对译法是否漂移'})});
 return issues}
/* C10 隐含显式化 */
function implicit(src,dst){var out=[];
 if(/[\u4e00-\u9fff]/.test(src)&&!/^(我|你|他|她|我们|你们|他们)/.test(src.trim())&&/\b(he|she|they|it|I|you|we)\b/i.test(dst))
  out.push('译文主语('+ (dst.match(/\b(he|she|they|it|I|you|we)\b/i)||[])[0] +')为模型推断补出,原文省略主语,请核对指代');
 if(/\b(he|she)\b/i.test(dst)&&!/他|她/.test(src))out.push('译文性别代词为推断,原文未标明性别');
 if(/です|ます|ください/.test(src))out.push('原文含日语敬语,译文语气等级请核对');
 if(/\b(will|would|has|have|had|was|were)\b/i.test(dst)&&!/了|过|将|会|已经/.test(src))out.push('译文时态为模型推断,原文无明确时态标记');
 return out}
window.__batch6={divergence:divergence,conservation:conservation,extractCommitments:extractCommitments,sentiment:sentiment,mineCorrections:mineCorrections,confidence:confidence,attribution:attribution,drift:drift,implicit:implicit};

var btn=document.createElement('button');btn.textContent='🧪 创新实验室';btn.style.cssText='position:fixed;right:14px;top:calc(64px + env(safe-area-inset-top));z-index:9996;display:none';
var panel=null;
function card(t,inner){return '<div style="background:#111c30;border:1px solid #263650;border-radius:16px;padding:14px;margin:14px 0"><h3 style="margin:0 0 8px">'+t+'</h3>'+inner+'</div>'}
var TA='width:100%;box-sizing:border-box;background:#0a1220;color:#e2e8f0;border:1px solid #334155;border-radius:10px;padding:10px;min-height:64px';
var BTN='background:#0a7cff;color:#fff;border:0;border-radius:999px;padding:10px 18px;font-weight:600;margin-top:8px';
function open(){if(panel){panel.style.display='block';return}
 panel=document.createElement('div');panel.style.cssText='position:fixed;inset:0;z-index:10002;background:#0a1220;color:#e2e8f0;overflow-y:auto;padding:20px 16px 90px';
 panel.innerHTML='<div style="display:flex;justify-content:space-between"><h2 style="margin:0">🧪 创新实验室 C1-C10</h2><button id="b6close" style="background:#1e293b;color:#fff;border:0;border-radius:999px;padding:8px 16px">关闭</button></div>'
 +'<p style="color:#94a3b8">全部本地/免费通道真实计算;置信度为启发式融合(未人工校准,不等于准确率);语气仅声学粗特征,跨语言稳定性有限。</p>'
 +card('C1 多引擎分歧 + C6 置信原因码 + C7 守门升级','<textarea id="c1src" style="'+TA+'" placeholder="输入一句话,双引擎翻译看分歧"></textarea><br><button id="c1go" style="'+BTN+'">双引擎对比</button><div id="c1out"></div>')
 +card('C2 守恒校验 + C10 隐含显式化','<textarea id="c2src" style="'+TA+'" placeholder="原文"></textarea><textarea id="c2dst" style="'+TA+'" placeholder="译文"></textarea><br><button id="c2go" style="'+BTN+'">校验</button><div id="c2out"></div>')
 +card('C3 对话承诺账本','<textarea id="c3src" style="'+TA+'" placeholder="每行一句,如:张三:明天付500元"></textarea><br><button id="c3go" style="'+BTN+'">抽取承诺</button><div id="c3out"></div>')
 +card('C4 语气—文字冲突','<textarea id="c4src" style="'+TA+'" placeholder="文字内容"></textarea><br><button id="c4go" style="'+BTN+'">🎙 录3秒测语气</button><div id="c4out"></div>')
 +card('C5 本地纠错挖掘','<input id="c5a" placeholder="原文片段" style="'+TA+';min-height:0"><input id="c5b" placeholder="偏好译法" style="'+TA+';min-height:0;margin-top:6px"><br><button id="c5go" style="'+BTN+'">记录纠错</button><div id="c5out"></div>')
 +card('C8 级联归因','识别置信 <input id="c8r" type="range" min="0" max="100" value="60"> 翻译置信 <input id="c8t" type="range" min="0" max="100" value="85"><br><button id="c8go" style="'+BTN+'">归因</button><div id="c8out"></div>')
 +card('C9 长文跨段漂移','<textarea id="c9src" style="'+TA+'" placeholder="原文,段落空行分隔"></textarea><textarea id="c9dst" style="'+TA+'" placeholder="译文,段落空行分隔"></textarea><br><button id="c9go" style="'+BTN+'">检测漂移</button><div id="c9out"></div>');
 document.body.appendChild(panel);
 function $(id){return panel.querySelector('#'+id)}
 $('b6close').onclick=function(){panel.style.display='none'};
 $('c1go').onclick=function(){var src=$('c1src').value.trim();if(!src)return;$('c1out').innerHTML='翻译中…';
  Promise.allSettled([gtx(src,'en'),mymem(src,'en')]).then(function(rs){
   var a=rs[0].status==='fulfilled'?rs[0].value:'',b=rs[1].status==='fulfilled'?rs[1].value:'';
   if(!a||!b){$('c1out').innerHTML='某引擎失败: '+esc(rs.map(function(r){return r.status==='rejected'?r.reason.message:''}).join(' '))+'<br>'+esc(a||b);return}
   var d=divergence(a,b),cons=conservation(src,a);
   var conf=confidence({divergence:d.score,conservationIssues:cons.issues.length,lengthRatio:a.length/Math.max(src.length,1)});
   var gate=conf.score>=85?'C7守门:置信足够,不升级大模型,省调用':'C7守门:置信不足,建议升级强引擎/人工复核';
   $('c1out').innerHTML='<p>Google: '+esc(a)+'</p><p>MyMemory: '+esc(b)+'</p><p>分歧 '+Math.round(d.score*100)+'% 差异词: '+esc(d.onlyA.concat(d.onlyB).join(', ')||'无')+'</p><p><b>'+conf.level+' '+conf.score+'分</b> 原因:'+esc(conf.reasons.join(';'))+'<br><small>'+conf.note+'</small></p><p>'+gate+'</p>';})};
 $('c2go').onclick=function(){var r=conservation($('c2src').value,$('c2dst').value),im=implicit($('c2src').value,$('c2dst').value);
  $('c2out').innerHTML=(r.issues.length?r.issues.map(function(i){return '<p>⚠️ '+esc(i.type)+': '+esc(i.detail)+' ('+esc(i.sev)+')</p>'}).join(''):'<p>✅ 数字/专名守恒无问题</p>')
   +(im.length?im.map(function(x){return '<p>💡 '+esc(x)+'</p>'}).join(''):'')};
 $('c3go').onclick=function(){var r=extractCommitments($('c3src').value);save('batch6.ledger',r);
  $('c3out').innerHTML=r.items.map(function(i){return '<p>第'+i.line+'行 '+esc(i.who)+' '+esc(i.time)+' '+esc(i.money)+' — '+esc(i.text)+'</p>'}).join('')
   +(r.conflicts.length?r.conflicts.map(function(c){return '<p>⚠️ '+esc(c)+'</p>'}).join(''):'<p>无冲突</p>')};
 $('c4go').onclick=function(){var txt=$('c4src').value;$('c4out').innerHTML='录音中3秒,请说话…';
  navigator.mediaDevices.getUserMedia({audio:true}).then(function(stream){
   var ctx=new (window.AudioContext||window.webkitAudioContext)(),srcNode=ctx.createMediaStreamSource(stream),an=ctx.createAnalyser();an.fftSize=2048;srcNode.connect(an);
   var data=new Uint8Array(an.frequencyBinCount),samples=[];
   var iv=setInterval(function(){an.getByteFrequencyData(data);var sum=0;for(var i=0;i<data.length;i++)sum+=data[i];samples.push(sum/data.length)},100);
   setTimeout(function(){clearInterval(iv);stream.getTracks().forEach(function(t){t.stop()});ctx.close();
    var avg=samples.reduce(function(a,b){return a+b},0)/Math.max(samples.length,1);
    var variance=samples.reduce(function(a,b){return a+Math.pow(b-avg,2)},0)/Math.max(samples.length,1);
    var energy=avg>40?'高能量(激动/大声)':avg>15?'中等':'低能量(平静/小声)';
    var s=sentiment(txt);
    var conflict=(s>0&&avg>40)||(s<0&&avg<15);
    $('c4out').innerHTML='<p>声学: '+energy+' 波动'+Math.round(variance)+'</p><p>文字情感: '+(s>0?'偏正面':s<0?'偏负面':'中性')+'</p><p>'+(conflict?'⚠️ 语气与文字可能不一致,请核对是否讽刺/犹豫':'未见明显冲突')+'</p><small>粗特征估计,非情绪识别模型</small>';
   },3000);
  }).catch(function(e){$('c4out').innerHTML='麦克风不可用: '+esc(e.message)})};
 function renderC5(){var edits=ls('batch6.edits',[]),mined=mineCorrections(edits);
  $('c5out').innerHTML=mined.length?mined.map(function(m){return '<p>'+esc(m.srcFrag)+' → '+esc(m.pref)+' (记录'+m.count+'次,权重'+m.weight.toFixed(2)+')</p>'}).join(''):'<p>暂无纠错记录</p>'}
 $('c5go').onclick=function(){var a=$('c5a').value.trim(),b=$('c5b').value.trim();if(!a||!b)return;
  var edits=ls('batch6.edits',[]);edits.push({srcFrag:a,pref:b,ts:Date.now()});save('batch6.edits',edits);renderC5()};
 renderC5();
 $('c8go').onclick=function(){var r=attribution($('c8r').value/100,$('c8t').value/100);
  $('c8out').innerHTML='<p>识别阶段责任 '+r.recogShare+'% / 翻译阶段 '+r.transShare+'%</p><p>'+r.verdict+'</p>'};
 $('c9go').onclick=function(){var sp=$('c9src').value.split(/\n\s*\n/),dp=$('c9dst').value.split(/\n\s*\n/);
  var issues=drift(sp,dp);
  $('c9out').innerHTML=issues.length?issues.slice(0,20).map(function(i){return '<p>⚠️ 「'+esc(i.term)+'」段落'+i.paras.join(',')+': '+esc(i.note)+'</p>'}).join(''):'<p>未发现跨段重复词漂移</p>'};
}
btn.onclick=open;
function mount(){if(!btn.parentNode)document.body.appendChild(btn)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount);else mount();
})();
