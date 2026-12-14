/* v56: 设置里加「功能使用」栏 —— 列全部功能入口与用法，可搜索、分组折叠。
   注入两处：① 我的→设置 页面（随页面滚动，不固定不挡屏）
             ② ☰更多→⚙️设置中心 面板末尾 */
(function(){
"use strict";
var GROUPS=[
["📝 翻译页（首页）",[
 ["文本翻译","顶部选语言（或自动检测），在输入框打字即译，支持 113 种语言互译；中间 ⇄ 交换语言。"],
 ["粘贴翻译","点「粘贴翻译」，系统弹出粘贴确认后自动填入并立即翻译；被拒绝就长按输入框粘贴。"],
 ["语音输入","点「语音输入」说话转文字翻译；需允许麦克风，微信里请点右上角···在浏览器打开。"],
 ["朗读","点「朗读」听译文；iPhone 首次可能要点「🔊 启用朗读」（在☰更多里）解锁声音。"],
 ["场景 / 语气","选日常聊天、商务沟通等场景和自然/正式等语气，译文风格随之调整。"],
 ["逐句对照","点「逐句对照」逐句看原文与译文对照，可点单句朗读、复制、收藏。"],
 ["AI 润色 / 语法纠错 / 地道表达","输入文字后点对应按钮改写得更自然；免费 AI 通道忙时会提示稍后再试。"],
 ["查词与收藏","翻译单词看释义音标例句，点 ☆ 收藏进生词本复习。"]]],
["💬 对话页",[
 ["双向语音对话","不用选边：你说中文自动译成对方语言朗读，对方说话自动译回中文朗读。"],
 ["面对面","对话里开面对面模式，对方侧文字可翻转开关（默认不翻），可交换语言。"],
 ["识别语言锁定","在「☰更多→🎙识别语言」切换锁定中文/English/自动；对方先说英文时切 English 或自动。"],
 ["自动朗读与防回声","译文自动朗读，朗读时暂停识别防把自己的声音再识别一遍。"]]],
["📷 拍照页",[
 ["拍照 OCR 翻译","拍照或选图，识别文字逐段翻译，点某一段看原文/译文对照。"],
 ["快速拍照翻译","「☰更多→📷快速拍照翻译」压缩图片加速识别，拍菜单标签更清楚。"],
 ["拍照识物翻译","拍照页顶部切「📸识物翻译」（或「☰更多→📸拍照识物翻译」）拍柜子、耳机等物体，直接显示中文名和译名并朗读，可切 11 种语言；文字模式拍到没文字的照片也会自动识物，不会显示乱码。"],
 ["摄像头实时翻译","拍照页开摄像头实时识别当前画面文字并翻译，用完点停止释放摄像头。"]]],
["🗣 方言翻译（☰更多里）",[
 ["入口","首页不占地方：点右上「☰更多→🗣方言翻译」打开全屏面板。"],
 ["选方言","面板里搜索方言（如玉山/河南/粤语），★ 是热门置顶；搜索只过滤，不会改当前选择。"],
 ["模式按钮","在「方言」那一行右边：点切换打字/开麦；开麦直接说方言转普通话并朗读。"],
 ["方向","普通话→方言、方言→普通话、方言→英文、英文→方言四种。"],
 ["说明","方言无官方接口，靠词库规则转换（玉山话为重点），未覆盖的词保留原文并显示命中数。"]]],
["☰ 更多菜单",[
 ["⚖️ 多引擎对比","同一句用多个引擎翻译对比差异，选更准的（Pro 功能里）。"],
 ["🌦 天气播报","定位或选城市看天气，可让它用英文等语言播报。"],
 ["📞 通话翻译","软件内通话：建房发邀请链接给对方，通话中双语字幕+译文朗读；普通电话声音手机不允许截取。"],
 ["🎓 学习词典","词典、写作、多种表达、语言画像、学习挑战、旅行模式、离线词典。"],
 ["🧠 AI智能中心","上下文记忆翻译、专业领域术语锁定、反向检测回译对照。"],
 ["🧠 记忆与质量","历史相似句推荐、译文质量检查（数字/单位/术语）、多引擎差异高亮。"],
 ["🚀 高级工具","DOCX 文档双语翻译、整页粘贴分段翻译、双语阅读、项目工作台续译。"],
 ["🛡 数据与术语","备份导出/导入恢复（自动排除 API Key 与密码）、术语库管理。"],
 ["🧪 创新实验室 / 🧬 创新二期","多引擎分歧、守恒校验、承诺账本、可信度、事实一致性等实验功能，结论仅供参考。"],
 ["📲 添加到主屏幕","按指引把网址加到手机桌面，像 App 一样打开。"],
 ["🔠 文字大小","更多菜单底部调小/中/大/特大或滑杆 80%–140%，立即生效并记住。"]]],
["🎓 学习",[
 ["生词本","我的→生词本，收藏的词在这里复习；空的时候按引导去翻译一个词收藏。"],
 ["每日单词 / AI 学习","我的→AI 学习，每日单词、间隔复习、记忆卡与测试。"],
 ["AI 口语陪练","我的→AI 口语陪练，开口练对话；无真实发音评分服务时不显示假分数。"],
 ["专业词库","我的→专业词库，医学/法律等领域术语，翻译时自动约束译法。"]]],
["🎬 字幕 / 会议 / 文档",[
 ["双语字幕","导入 SRT 或实时识别生成双语字幕，可编辑时间轴，导出 TXT/SRT/PDF。"],
 ["会议记录摘要","录音转写后生成摘要，AI 失败时用规则提取并标注。"],
 ["文档翻译","导入文档分段翻译保留顺序；长文本失败只重试失败段，不重复提交已译段。"]]],
["👤 我的与设置",[
 ["历史 / 收藏","我的→翻译历史、我的收藏，可搜索、置顶、批量删除、导出。"],
 ["账号","点访客卡用手机号/邮箱注册登录，可换头像昵称；账号只存本机，换设备不同步。"],
 ["外观主题","我的→设置→外观主题，8 套配色点选立即生效；默认浅蓝白+最小字体。"],
 ["外观模式 / 语速 / 发音人","我的→设置里切换跟随系统/浅色/深色，调朗读语速与发音人，开关自动朗读。"],
 ["⚙️ 设置中心","☰更多→设置中心：引擎偏好、英美发音、字幕看门狗、数据导出/清空、隐私说明、网络检测、异常日志。"]]],
["⚠️ 注意事项",[
 ["免费通道","翻译/AI 走免费接口，忙时自动重试并提示，不用重复点；填自己的 Key 更稳定（Key 只存本机）。"],
 ["数据在本机","历史、生词、账号存在浏览器本机，清浏览器数据会删，重要数据先在「数据与术语」备份。"],
 ["权限","语音/拍照需允许麦克风/相机；微信内置浏览器不支持语音识别，请在浏览器打开。"],
 ["断网","断网时原文保留，恢复网络后可继续翻译失败段；离线只能查离线词典，不能离线译句。"]]]
];
function buildCard(dark){
  var card=document.createElement("div");card.id="featureGuideCard";
  card.style.cssText="background:"+(dark?"#111c30":"var(--surface,#fff)")+";border:1px solid "+(dark?"#263650":"var(--border,#dbe7f3)")+";border-radius:16px;padding:14px;margin-top:12px;color:"+(dark?"#e2e8f0":"var(--text,#16324a)");
  var title=document.createElement("div");title.textContent="📖 功能使用";
  title.style.cssText="font-weight:700;font-size:16px";card.appendChild(title);
  var sub=document.createElement("div");sub.textContent="全部功能入口与用法，点分组展开，可搜索。";
  sub.style.cssText="font-size:13px;opacity:.75;margin:6px 0 10px;line-height:1.6";card.appendChild(sub);
  var search=document.createElement("input");search.type="search";search.placeholder="🔍 搜索功能，如：方言 / 拍照 / 备份";
  search.style.cssText="width:100%;box-sizing:border-box;padding:10px 12px;border-radius:12px;border:1px solid "+(dark?"#263650":"var(--border,#dbe7f3)")+";background:"+(dark?"#0a1220":"var(--surface-alt,#eef4fa)")+";color:inherit;font-size:15px;margin-bottom:8px";
  card.appendChild(search);
  GROUPS.forEach(function(g,gi){
    var det=document.createElement("details");if(gi===0)det.open=true;
    det.style.cssText="border-top:1px solid "+(dark?"#263650":"var(--border,#dbe7f3)")+";padding:8px 0";
    var sum=document.createElement("summary");sum.textContent=g[0];
    sum.style.cssText="font-weight:700;font-size:15px;cursor:pointer;padding:4px 0";det.appendChild(sum);
    g[1].forEach(function(it){
      var row=document.createElement("div");row.className="fg-item";
      row.style.cssText="padding:7px 0;line-height:1.65;font-size:14px";
      var b=document.createElement("b");b.textContent=it[0]+"：";row.appendChild(b);
      row.appendChild(document.createTextNode(it[1]));det.appendChild(row);
    });
    card.appendChild(det);
  });
  search.addEventListener("input",function(){
    var q=search.value.trim();
    card.querySelectorAll("details").forEach(function(det){
      var any=false;
      det.querySelectorAll(".fg-item").forEach(function(row){
        var hit=!q||row.textContent.indexOf(q)>=0;
        row.style.display=hit?"":"none";if(hit)any=true;
      });
      det.style.display=any?"":"none";if(q&&any)det.open=true;
    });
  });
  return card;
}
function fixSpeakBtn(){
  /* 对话页「点这里说话」框：居中对称全宽（此前被 [class*=panel]{max-width:100vw}
     在 80% 缩放下限宽，左边贴边右边留空不对称） */
  document.querySelectorAll("button").forEach(function(b){
    if(!/点这里说话|正在听|说话中/.test(b.textContent||""))return;
    b.style.setProperty("width","100%","important");
    b.style.setProperty("max-width","100%","important");
    b.style.setProperty("display","block","important");
    b.style.setProperty("margin-left","auto","important");
    b.style.setProperty("margin-right","auto","important");
    b.style.setProperty("text-align","center","important");
    b.style.setProperty("box-sizing","border-box","important");
  });
}
function inject(){
  fixSpeakBtn();
  /* ① 我的→设置 页面 */
  if(!document.getElementById("featureGuideCard")){
    var els=[].slice.call(document.querySelectorAll("*")).filter(function(e){return e.children.length<=1&&(e.textContent||"").trim()==="外观模式"});
    if(els.length){
      var sec=els[0].closest(".space-y-3")||els[0].parentElement;
      if(sec)sec.appendChild(buildCard(false));
    }
  }
  /* ② 设置中心面板 */
  var h2=[].slice.call(document.querySelectorAll("h2")).filter(function(e){return e.textContent.indexOf("设置中心")>=0})[0];
  if(h2){
    var panel=h2;while(panel&&panel!==document.body&&getComputedStyle(panel).position!=="fixed")panel=panel.parentElement;
    if(panel&&!panel.querySelector("#featureGuideCard"))panel.appendChild(buildCard(true));
  }
}
inject();
new MutationObserver(function(){inject();}).observe(document.documentElement,{childList:true,subtree:true});
window.__batch12={version:"56",groups:GROUPS.length,
  items:GROUPS.reduce(function(n,g){return n+g[1].length},0)};
})();
