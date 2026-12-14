/* batch2.js 第二批 A1 A2 B1 B2 B5 B6 B8 本机处理,不上传 */
(function(){'use strict';var LS=window.localStorage;
function jget(k,d){try{var v=LS.getItem(k);return v==null?d:JSON.parse(v)}catch(e){return d}}
function jset(k,v){try{LS.setItem(k,JSON.stringify(v));return true}catch(e){return false}}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
var HIST='ai-translation-static-v1:history',VOCAB='ai-translation-static-v1:vocab';
function history(){var h=jget(HIST,[]);return Array.isArray(h)?h:[]}
function vocab(){var v=jget(VOCAB,[]);return Array.isArray(v)?v:[]}
/*A1 相似度:词重叠+编辑距离*/
function tokens(s){return String(s||'').toLowerCase().match(/[a-z0-9]+|[\u4e00-\u9fff]/g)||[]}
function sim(a,b){a=String(a||'').trim().toLowerCase();b=String(b||'').trim().toLowerCase();if(!a||!b)return 0;if(a===b)return 1;var A=tokens(a),B=tokens(b),set={},inter=0;A.forEach(function(t){set[t]=1});B.forEach(function(t){if(set[t])inter++});var jac=A.length+B.length?inter/(A.length+B.length-inter||1):0;return Math.round(jac*100)/100}
function recommend(q){return history().filter(function(h){return h.sourceText&&h.translatedText}).map(function(h){return{h:h,score:sim(q,h.sourceText)}}).filter(function(x){return x.score>=0.3}).sort(function(a,b){return b.score-a.score}).slice(0,5)}
/*A2 质量检查:确定性规则,不伪造评分*/
function nums(s){return (String(s||'').match(/\d+(?:[.,]\d+)?%?/g)||[])}
function quality(src,dst){var issues=[];var sn=nums(src),dn=nums(dst);sn.forEach(function(n){if(dn.indexOf(n)<0)issues.push({level:'确定性错误',msg:'数字 '+n+' 在译文中缺失或被改动'})});
var units=src.match(/\b(kg|km|cm|mm|mg|ml|USD|CNY|°C|°F)\b/g)||[];units.forEach(function(u){if(dst.indexOf(u)<0)issues.push({level:'疑似问题',msg:'单位 '+u+' 未在译文中出现,请核对换算'})});
var dates=src.match(/\d{4}[-/]\d{1,2}[-/]\d{1,2}/g)||[];dates.forEach(function(d){if(dst.indexOf(d)<0)issues.push({level:'疑似问题',msg:'日期 '+d+' 格式可能已转换,请核对'})});
var terms=jget('batch1.terms.v1',[]);if(Array.isArray(terms))terms.forEach(function(t){if(t&&t.source&&src.indexOf(t.source)>=0&&t.target&&dst.indexOf(t.target)<0)issues.push({level:'疑似问题',msg:'术语「'+t.source+'」未用统一译法「'+t.target+'」'})});
if(src.trim()&&dst.trim()&&dst.length<src.length*0.2)issues.push({level:'疑似问题',msg:'译文明显短于原文,可能漏译'});
if(!issues.length)issues.push({level:'检查通过',msg:'数字/单位/日期/术语规则检查未发现问题(不代表语义完全准确)'});
return issues}
/*B1 diff*/
function diffWords(a,b){var A=String(a||'').split(/(\s+)/),B=String(b||'').split(/(\s+)/),setB={},setA={};B.forEach(function(w){setB[w]=1});A.forEach(function(w){setA[w]=1});
return{a:A.map(function(w){return{w:w,same:!!setB[w]}}),b:B.map(function(w){return{w:w,same:!!setA[w]}})}}
/*B2 来源*/
function aiSource(){var s=jget('proai.settings.v1',{});if(s&&s.apiKey)return{label:'AI · 自带Key通道'+(s.model?' · 模型 '+s.model:''),kind:'AI'};return{label:'AI · 免费通道 Pollinations(可能限流)',kind:'AI'}}
/*B5 字幕批量:操作 batch1.cues.v1*/
function cues(){var c=jget('batch1.cues.v1',[]);return Array.isArray(c)?c:[]}
function batchReplace(find,repl,field){var c=cues(),n=0;var backup=JSON.stringify(c);c.forEach(function(cue){var v=String(cue[field]||'');if(find&&v.indexOf(find)>=0){cue[field]=v.split(find).join(repl);n++}});if(n){jset('batch2.cuesBackup.v1',JSON.parse(backup));jset('batch1.cues.v1',c)}return n}
function cueIssues(c){var out=[];(c||cues()).forEach(function(cue,i){if(!String(cue.text||'').trim())out.push('第'+(i+1)+'条空字幕');if(cue.end<cue.start)out.push('第'+(i+1)+'条负时长/倒序');if(i>0&&cue.start<(c||cues())[i-1].end)out.push('第'+(i+1)+'条与上一条时间重叠')});return out}
/*B6/B8*/
function stats(){var v=vocab(),h=history();var mastered=v.filter(function(x){return x.mastered}).length;var wrong=jget('batch2.wrong.v1',[]);return{vocab:v.length,mastered:mastered,unmastered:v.length-mastered,history:h.length,favorites:h.filter(function(x){return x.favorite}).length,wrong:Array.isArray(wrong)?wrong.length:0}}
var STOP={the:1,a:1,an:1,is:1,are:1,to:1,of:1,and:1,in:1,it:1,you:1,i:1,my:1,this:1,that:1,for:1,on:1,with:1};
function extract(){var freq={},ctx={};history().forEach(function(h){tokens(h.sourceText).concat(tokens(h.translatedText)).forEach(function(t){if(/^[a-z]{3,}$/.test(t)&&!STOP[t]){freq[t]=(freq[t]||0)+1;if(!ctx[t])ctx[t]=h.sourceText||''}})});
var known={};vocab().forEach(function(v){known[String(v.word||'').toLowerCase()]=1});
return Object.keys(freq).filter(function(w){return freq[w]>=2&&!known[w]}).sort(function(a,b){return freq[b]-freq[a]}).slice(0,20).map(function(w){return{word:w,count:freq[w],context:ctx[w]}})}
window.__batch2={sim:sim,recommend:recommend,quality:quality,diffWords:diffWords,aiSource:aiSource,batchReplace:batchReplace,cueIssues:cueIssues,stats:stats,extract:extract};
/*UI*/
var btn=document.createElement('button');btn.textContent='🧠 记忆与质量';btn.style.cssText='position:fixed;right:14px;top:calc(64px + env(safe-area-inset-top));z-index:9996;display:none';
var panel=null;
function card(t,inner){return '<section style="background:#111c30;border:1px solid #263650;border-radius:16px;padding:16px;margin:14px 0"><h3 style="margin:0 0 10px">'+t+'</h3>'+inner+'</section>'}
function inp(id,ph){return '<input id="'+id+'" placeholder="'+ph+'" style="width:100%;box-sizing:border-box;padding:11px;border-radius:10px;border:1px solid #334155;background:#0a1220;color:#e2e8f0;margin:6px 0;font-size:16px">'}
function ta(id,ph){return '<textarea id="'+id+'" placeholder="'+ph+'" rows="3" style="width:100%;box-sizing:border-box;padding:11px;border-radius:10px;border:1px solid #334155;background:#0a1220;color:#e2e8f0;margin:6px 0;font-size:16px"></textarea>'}
function b(id,t){return '<button id="'+id+'" style="background:#0a7cff;color:#fff;border:0;border-radius:999px;padding:10px 18px;font-weight:600;margin:6px 6px 6px 0">'+t+'</button>'}
function open(){if(panel){panel.style.display='block';return}panel=document.createElement('div');
panel.style.cssText='position:fixed;inset:0;z-index:10002;background:#0a1220;color:#e2e8f0;overflow-y:auto;padding:20px 16px 90px';
var st=stats(),src=aiSource();
panel.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center"><h2 style="margin:0">🧠 记忆与质量</h2><button id="b2close" style="background:#1e293b;color:#fff;border:0;border-radius:999px;padding:8px 16px">关闭</button></div>'
+'<p style="color:#94a3b8">全部本机处理,不上传。AI来源:'+esc(src.label)+'；规则检查会明确标注,不是AI。</p>'
+card('A1 智能翻译记忆库',inp('b2q','输入句子,查找相似历史译法')+b('b2rec','查找相似译法')+'<div id="b2recOut"></div>')
+card('A2 翻译质量检查器(规则检查,非AI评分)',ta('b2src','原文')+ta('b2dst','译文')+b('b2qual','检查')+'<div id="b2qualOut"></div>')
+card('B1 多引擎差异对比',ta('b2e1','引擎一译文')+ta('b2e2','引擎二译文')+b('b2diff','对比差异')+'<div id="b2diffOut"></div><p style="color:#94a3b8">红色=仅一边出现。无AI解释时只显示真实差异,不编造原因。</p>')
+card('B5 字幕批量编辑',inp('b2find','查找')+inp('b2repl','替换为')+b('b2brep','批量替换译文')+b('b2bundo','撤销上次批量修改')+b('b2bcheck','检查时间轴')+'<div id="b2cueOut">当前字幕 '+cues().length+' 条</div>')
+card('B6 生词统计','<div>生词 '+st.vocab+' · 已掌握 '+st.mastered+' · 未掌握 '+st.unmastered+' · 历史 '+st.history+' · 收藏 '+st.favorites+' · 错题 '+st.wrong+'</div><p style="color:#94a3b8">掌握数来自生词本标记,不等同答题正确率。</p>')
+card('B8 个性化学习(从真实历史提取)',b('b2ext','提取高频未掌握词')+'<div id="b2extOut"></div>');
document.body.appendChild(panel);
function $(id){return panel.querySelector('#'+id)}
$('b2close').onclick=function(){panel.style.display='none'};
$('b2rec').onclick=function(){var r=recommend($('b2q').value);$('b2recOut').innerHTML=r.length?r.map(function(x){return '<div style="padding:8px 0;border-top:1px solid #263650">相似度 '+Math.round(x.score*100)+'%<br>'+esc(x.h.sourceText)+'<br><b>'+esc(x.h.translatedText)+'</b></div>'}).join(''):'没有相似历史(先翻译几句再来)'};
$('b2qual').onclick=function(){$('b2qualOut').innerHTML=quality($('b2src').value,$('b2dst').value).map(function(i){return '<div>'+esc(i.msg)+'</div>'}).join('')};
$('b2diff').onclick=function(){var d=diffWords($('b2e1').value,$('b2e2').value);function render(p){return p.map(function(x){return x.same?esc(x.w):'<span style="color:#f87171">'+esc(x.w)+'</span>'}).join('')}$('b2diffOut').innerHTML='<div>引擎一:'+render(d.a)+'</div><div>引擎二:'+render(d.b)+'</div>'};
$('b2brep').onclick=function(){var n=batchReplace($('b2find').value,$('b2repl').value,'translation');$('b2cueOut').textContent='已替换 '+n+' 条(已自动备份,可撤销)'};
$('b2bundo').onclick=function(){var bk=jget('batch2.cuesBackup.v1',null);if(bk){jset('batch1.cues.v1',bk);$('b2cueOut').textContent='已撤销,恢复 '+bk.length+' 条'}else $('b2cueOut').textContent='没有可撤销的备份'};
$('b2bcheck').onclick=function(){var iss=cueIssues();$('b2cueOut').innerHTML=iss.length?iss.map(esc).join('<br>'):'时间轴检查通过,共 '+cues().length+' 条'};
$('b2ext').onclick=function(){var r=extract();$('b2extOut').innerHTML=r.length?r.map(function(x){return '<div style="padding:6px 0;border-top:1px solid #263650"><b>'+esc(x.word)+'</b> 出现'+x.count+'次<br><span style="color:#94a3b8">'+esc(x.context)+'</span></div>'}).join(''):'历史中暂无出现2次以上的未掌握英文词'};
}
btn.onclick=open;
function mount(){document.body.appendChild(btn)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount);else mount();
})();
