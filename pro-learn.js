/*!
 * pro-learn.js — 翻译站 Pro 学习 / 词典 / 写作模块（独立文件，零依赖）
 * 用法：在页面任意位置 <script src="pro-learn.js"></script> 即可，
 *       自动注入右下角「学习·词典」按钮与面板；也可调用 window.ProLearn.open('dict')。
 * 数据来源（如实标注，不冒充 AI）：
 *   - 英文词典：dictionaryapi.dev 公开接口（音标/词性/释义/例句/同义词/反义词/发音音频）
 *   - 中文释义：MyMemory 免费翻译接口（en→zh-CN，有免费额度，失败会明示）
 *   - 搭配/俚语：内置人工整理小表（有限覆盖，无数据时明示「暂无」，不编造）
 *   - 写作纠错/改写/多种表达：本地规则引擎（非 AI，规则未命中会明示）
 *   - 离线词典：内置常用词表 + 本机缓存过的查词结果（不是完整离线翻译）
 *   - 画像/挑战：只统计本机 localStorage 真实记录，不编造等级/排名/词汇量
 */
(function () {
  'use strict';
  if (window.ProLearn && window.ProLearn.__installed) return;

  /* ================= 基础工具 ================= */
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function todayKey(d) {
    d = d || new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function fmtDate(ts) {
    if (!ts) return '—';
    var d = new Date(ts); if (isNaN(d)) return '—';
    return todayKey(d) + ' ' + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }
  function copyText(t, btn) {
    function done() { if (btn) { var o = btn.textContent; btn.textContent = '已复制'; setTimeout(function () { btn.textContent = o; }, 1200); } }
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, function () { fallback(); });
    else fallback();
    function fallback() {
      var ta = document.createElement('textarea'); ta.value = t; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); done(); } catch (e) { /* 复制失败不静默 */ if (btn) btn.textContent = '复制失败，请长按选择'; }
      ta.remove();
    }
  }
  function download(name, text) {
    var blob = new Blob([text], { type: 'application/json;charset=utf-8' });
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 400);
  }
  function speak(text, lang) {
    if (!('speechSynthesis' in window)) { alert('当前浏览器不支持系统语音朗读（speechSynthesis 不可用）。'); return false; }
    try {
      speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(text); u.lang = lang || 'en-US'; u.rate = 0.92;
      speechSynthesis.speak(u); return true;
    } catch (e) { alert('朗读失败：' + e.message); return false; }
  }
  function seededShuffle(arr, seedStr) {
    var h = 2166136261;
    for (var i = 0; i < seedStr.length; i++) { h ^= seedStr.charCodeAt(i); h = Math.imul(h, 16777619); }
    var rnd = function () { h ^= h << 13; h ^= h >>> 17; h ^= h << 5; return ((h >>> 0) / 4294967296); };
    var a = arr.slice();
    for (var j = a.length - 1; j > 0; j--) { var k = Math.floor(rnd() * (j + 1)); var t = a[j]; a[j] = a[k]; a[k] = t; }
    return a;
  }
  function editDistance(a, b) {
    var m = a.length, n = b.length, dp = [], i, j;
    for (i = 0; i <= m; i++) dp.push([i]);
    for (j = 1; j <= n; j++) dp[0][j] = j;
    for (i = 1; i <= m; i++) for (j = 1; j <= n; j++)
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    return dp[m][n];
  }

  /* ================= 本地存储（本模块命名空间） ================= */
  var NS = 'proLearn.v1.';
  var KEYS = {
    vocab: NS + 'vocab', cache: NS + 'dictCache', challenge: NS + 'challenge',
    drafts: NS + 'drafts', favorites: NS + 'favorites', activity: NS + 'activity', tasks: NS + 'tasks'
  };
  function lsGet(key, fallback) {
    try { var v = localStorage.getItem(key); return v == null ? fallback : JSON.parse(v); }
    catch (e) { return fallback; }
  }
  function lsSet(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); return true; }
    catch (e) { alert('保存到本机失败（localStorage 可能已满）：' + e.message); return false; }
  }
  function markActivity(kind) {
    var log = lsGet(KEYS.activity, {});
    var d = todayKey(); log[d] = log[d] || {}; log[d][kind] = (log[d][kind] || 0) + 1;
    lsSet(KEYS.activity, log);
  }

  /* ================= 内置离线词表（常用词，人工整理，有限覆盖） ================= */
  // 格式：word|中文|词性 —— 仅供离线速查，不等于完整词典
  var OFFLINE_RAW = [
    'time|时间|n.','people|人们|n.','way|方式；路|n.','day|天；日子|n.','man|男人|n.','thing|事情；东西|n.','woman|女人|n.','life|生活；生命|n.','child|孩子|n.','world|世界|n.','school|学校|n.','state|状态；州|n.','family|家庭|n.','student|学生|n.','group|小组；团体|n.','country|国家；乡村|n.','problem|问题|n.','hand|手|n.','part|部分|n.','place|地方|n.','case|情况；案例|n.','week|周|n.','company|公司；陪伴|n.','system|系统|n.','program|程序；节目|n.','question|问题|n.','work|工作|n./v.','government|政府|n.','number|数字；数量|n.','night|夜晚|n.','point|点；观点|n.','home|家|n.','water|水|n.','room|房间|n.','mother|母亲|n.','area|区域|n.','money|钱|n.','story|故事|n.','fact|事实|n.','month|月|n.','lot|许多|n.','right|正确；权利|adj./n.','study|学习；研究|v./n.','book|书|n.','eye|眼睛|n.','job|工作；职业|n.','word|单词；话|n.','business|生意；事务|n.','issue|问题；议题|n.','side|边；方面|n.','kind|种类；友善的|n./adj.','head|头|n.','house|房子|n.','service|服务|n.','friend|朋友|n.','father|父亲|n.','power|力量；权力|n.','hour|小时|n.','game|游戏；比赛|n.','line|线；排队|n.','end|结束；末端|n./v.','member|成员|n.','law|法律|n.','car|汽车|n.','city|城市|n.','community|社区|n.','name|名字|n.','team|团队|n.','minute|分钟|n.','idea|想法|n.','kid|孩子|n.','body|身体|n.','information|信息|n.','back|背；回来|n./adv.','parent|父母之一|n.','face|脸|n.','others|其他人|n.','level|水平；层级|n.','office|办公室|n.','door|门|n.','health|健康|n.','person|人|n.','art|艺术|n.','war|战争|n.','history|历史|n.','party|派对；政党|n.','result|结果|n.','change|改变|v./n.','morning|早上|n.','reason|原因|n.','research|研究|n./v.','girl|女孩|n.','boy|男孩|n.','moment|时刻|n.','air|空气|n.','teacher|老师|n.','force|力量；强迫|n./v.','education|教育|n.',
    'go|去|v.','come|来|v.','take|拿；带|v.','get|得到|v.','make|制作；使|v.','know|知道|v.','think|想；认为|v.','see|看见|v.','want|想要|v.','look|看|v.','use|使用|v.','find|找到；发现|v.','give|给|v.','tell|告诉|v.','ask|问；请求|v.','feel|感觉|v.','become|成为|v.','leave|离开；留下|v.','put|放|v.','mean|意思是|v.','keep|保持；保留|v.','let|让|v.','begin|开始|v.','seem|似乎|v.','help|帮助|v./n.','talk|谈话|v.','turn|转动；轮次|v./n.','start|开始|v.','show|展示|v.','hear|听见|v.','play|玩；播放|v.','run|跑；运行|v.','move|移动|v.','live|住；活着|v.','believe|相信|v.','bring|带来|v.','happen|发生|v.','write|写|v.','provide|提供|v.','sit|坐|v.','stand|站|v.','lose|失去；输|v.','pay|支付|v.','meet|遇见；开会|v.','continue|继续|v.','learn|学习|v.','lead|带领|v.','understand|理解|v.','watch|观看|v.','follow|跟随|v.','stop|停止|v.','create|创造|v.','speak|说话|v.','read|读|v.','allow|允许|v.','add|添加|v.','spend|花费；度过|v.','grow|生长；增长|v.','open|打开|v./adj.','walk|走路|v.','win|赢|v.','offer|提供；提议|v.','remember|记得|v.','love|爱|v./n.','consider|考虑|v.','appear|出现|v.','buy|买|v.','wait|等待|v.','serve|服务|v.','die|死|v.','send|发送|v.','expect|预期|v.','build|建造|v.','stay|停留|v.','fall|落下；秋天|v./n.','cut|切|v.','reach|到达；够到|v.','kill|杀死|v.','remain|保持；剩下|v.',
    'good|好的|adj.','new|新的|adj.','first|第一的|adj.','last|最后的|adj.','long|长的|adj.','great|伟大的；很好的|adj.','little|小的；一点|adj.','own|自己的|adj.','other|其他的|adj.','old|老的；旧的|adj.','big|大的|adj.','high|高的|adj.','different|不同的|adj.','small|小的|adj.','large|大的|adj.','next|下一个|adj.','early|早的|adj./adv.','young|年轻的|adj.','important|重要的|adj.','few|很少的|adj.','public|公共的|adj.','bad|坏的|adj.','same|相同的|adj.','able|能够的|adj.','happy|开心的|adj.','beautiful|美丽的|adj.','easy|容易的|adj.','hard|难的；硬的|adj.','true|真的|adj.','free|自由的；免费的|adj.','strong|强壮的|adj.','special|特别的|adj.','clear|清楚的|adj.','recent|最近的|adj.','certain|确定的；某个|adj.','personal|个人的|adj.','open|开放的|adj.','red|红色的|adj.','difficult|困难的|adj.','available|可用的；有空的|adj.','likely|可能的|adj.','short|短的；矮的|adj.','single|单个的；单身的|adj.','medical|医疗的|adj.','current|当前的|adj.','wrong|错误的|adj.','private|私人的|adj.','past|过去的|adj.','foreign|外国的|adj.','fine|好的；细的|adj.','common|常见的；共同的|adj.','poor|贫穷的；可怜的|adj.','natural|自然的|adj.','significant|重要的；显著的|adj.','similar|相似的|adj.','hot|热的|adj.','dead|死的|adj.','central|中央的|adj.','happy|开心的|adj.','serious|严肃的；严重的|adj.','ready|准备好的|adj.','simple|简单的|adj.','left|左边的|adj.','physical|身体的；物理的|adj.','general|一般的；总的|adj.','environmental|环境的|adj.','financial|金融的|adj.','blue|蓝色的|adj.','international|国际的|adj.',
    'airport|机场|n.','hotel|酒店|n.','ticket|票|n.','passport|护照|n.','luggage|行李|n.','station|车站|n.','restaurant|餐厅|n.','menu|菜单|n.','breakfast|早餐|n.','lunch|午餐|n.','dinner|晚餐|n.','coffee|咖啡|n.','tea|茶|n.','rice|米饭|n.','price|价格|n.','cheap|便宜的|adj.','expensive|贵的|adj.','near|附近的|adj./prep.','far|远的|adj./adv.','left|左边|n.','right|右边|n.','straight|直的；直行|adj./adv.','map|地图|n.','street|街道|n.','bridge|桥|n.','hospital|医院|n.','pharmacy|药店|n.','bank|银行|n.','market|市场|n.','shop|商店|n.','toilet|厕所|n.','bathroom|洗手间|n.','weather|天气|n.','rain|雨|n./v.','sun|太阳|n.','wind|风|n.','cold|冷的；感冒|adj./n.','warm|温暖的|adj.','today|今天|n./adv.','tomorrow|明天|n./adv.','yesterday|昨天|n./adv.','now|现在|adv.','later|稍后|adv.','soon|很快|adv.','always|总是|adv.','never|从不|adv.','often|经常|adv.','sometimes|有时|adv.','already|已经|adv.','still|仍然|adv.','also|也|adv.','very|非常|adv.','really|真的|adv.','please|请|adv.','thanks|谢谢|n.','sorry|抱歉的|adj.','hello|你好|int.','goodbye|再见|int.','yes|是的|adv.','no|不|adv.',
    'computer|电脑|n.','phone|电话；手机|n.','internet|互联网|n.','email|电子邮件|n.','password|密码|n.','account|账户|n.','meeting|会议|n.','report|报告|n.','project|项目|n.','plan|计划|n./v.','goal|目标|n.','task|任务|n.','deadline|截止日期|n.','schedule|日程表|n.','customer|客户|n.','product|产品|n.','price|价格|n.','quality|质量|n.','experience|经验；经历|n.','skill|技能|n.','language|语言|n.','english|英语|n.','chinese|中文；中国的|n./adj.','translate|翻译|v.','translation|翻译（名词）|n.','dictionary|词典|n.','sentence|句子|n.','grammar|语法|n.','pronunciation|发音|n.','practice|练习|n./v.','improve|提高；改善|v.','challenge|挑战|n./v.','success|成功|n.','failure|失败|n.','future|未来|n.','dream|梦想|n./v.','hope|希望|n./v.','chance|机会|n.','choice|选择|n.','decision|决定|n.'
  ];
  var OFFLINE = {};
  OFFLINE_RAW.forEach(function (line) {
    var p = line.split('|'); if (p.length >= 2 && !OFFLINE[p[0]]) OFFLINE[p[0]] = { word: p[0], zh: p[1], pos: p[2] || '' };
  });
  var OFFLINE_LIST = Object.keys(OFFLINE).map(function (k) { return OFFLINE[k]; });

  /* 搭配/俚语内置小表（人工整理，有限覆盖；查不到就明示暂无） */
  var COLLOC = {
    'make': { coll: ['make a decision 做决定', 'make progress 取得进展', 'make sure 确保'], slang: [] },
    'take': { coll: ['take a break 休息一下', 'take care 保重', 'take part in 参加'], slang: [] },
    'get': { coll: ['get up 起床', 'get along with 与…相处', 'get ready 准备好'], slang: ['get it 懂了（口语）'] },
    'break': { coll: ['break down 故障；崩溃', 'break up 分手；解散'], slang: [] },
    'cool': { coll: [], slang: ['cool 酷；好的（口语）', 'cool down 冷静下来'] },
    'awesome': { coll: [], slang: ['awesome 太棒了（口语，偏美式）'] },
    'stuff': { coll: [], slang: ['stuff 东西；玩意儿（口语泛称）'] },
    'guy': { coll: [], slang: ['guys 大家/伙计们（口语称呼）'] },
    'hang': { coll: ['hang out 闲逛；一起玩'], slang: ['hang on 等一下（口语）'] },
    'check': { coll: ['check in 办理入住/登机', 'check out 退房；查看'], slang: [] },
    'work': { coll: ['work out 锻炼；算出；行得通', 'work on 从事；致力于'], slang: [] },
    'look': { coll: ['look for 寻找', 'look forward to 期待', 'look after 照顾'], slang: [] },
    'keep': { coll: ['keep in touch 保持联系', 'keep up with 跟上'], slang: [] },
    'run': { coll: ['run out of 用完', 'run into 偶遇'], slang: [] },
    'come': { coll: ['come up with 想出', 'come from 来自'], slang: [] },
    'give': { coll: ['give up 放弃', 'give a hand 帮一把'], slang: [] },
    'turn': { coll: ['turn on 打开', 'turn off 关闭', 'turn down 拒绝；调小'], slang: [] },
    'pick': { coll: ['pick up 捡起；接人；学会'], slang: [] },
    'set': { coll: ['set up 建立；安装'], slang: [] },
    'figure': { coll: ['figure out 弄明白'], slang: [] },
    'deal': { coll: ['deal with 处理；应对'], slang: ['big deal 没什么大不了（口语）', 'deal! 成交！（口语）'] },
    'matter': { coll: ['no matter what 无论如何'], slang: ["What's the matter? 怎么了？（口语）"] },
    'way': { coll: ['by the way 顺便说一下', 'in a way 在某种程度上'], slang: ['no way! 不可能！（口语）'] },
    'mind': { coll: ['make up one’s mind 下决心', 'never mind 没关系'], slang: [] },
    'book': { coll: ['book a ticket 订票', 'book a room 订房'], slang: [] },
    'miss': { coll: ['miss the bus 错过公交', 'miss someone 想念某人'], slang: [] },
    'busy': { coll: ['be busy with 忙于'], slang: [] },
    'free': { coll: ['free time 空闲时间', 'feel free to 尽管…'], slang: [] },
    'hard': { coll: ['work hard 努力工作', 'hard to say 很难说'], slang: [] },
    'easy': { coll: ['take it easy 放轻松'], slang: ['easy come, easy go 来得容易去得快（习语）'] }
  };

  /* ================= 写作模板（人工模板，非 AI 生成） ================= */
  var TEMPLATES = [
    { cat: '邮件', name: '请假邮件（英文）', fields: ['姓名', '日期', '原因', '交接人'], body: 'Subject: Leave Request on {日期}\n\nDear Manager,\n\nI am writing to request a day off on {日期} due to {原因}. I have handed over my current tasks to {交接人}, and I will remain reachable by email for urgent matters.\n\nThank you for your understanding.\n\nBest regards,\n{姓名}' },
    { cat: '邮件', name: '询价邮件（英文）', fields: ['姓名', '产品', '数量', '公司'], body: 'Subject: Price Inquiry – {产品}\n\nDear Sales Team,\n\nI am {姓名} from {公司}. We are interested in {产品} and would like to request a quotation for {数量} units, including delivery time and shipping cost.\n\nPlease let me know if you need any further information.\n\nBest regards,\n{姓名}' },
    { cat: '邮件', name: '跟进邮件（英文）', fields: ['姓名', '对方称呼', '事项', '日期'], body: 'Subject: Follow-up on {事项}\n\nDear {对方称呼},\n\nI hope you are well. I am following up on {事项} mentioned on {日期}. Could you please let me know the current status and the next steps?\n\nThank you for your time.\n\nBest regards,\n{姓名}' },
    { cat: '邮件', name: '道歉邮件（英文）', fields: ['姓名', '对方称呼', '事情', '补救措施'], body: 'Subject: Apology for {事情}\n\nDear {对方称呼},\n\nI sincerely apologize for {事情}. This was my oversight, and I take full responsibility. To make up for it, I will {补救措施}.\n\nThank you for your patience and understanding.\n\nSincerely,\n{姓名}' },
    { cat: '商务', name: '会议邀请（英文）', fields: ['姓名', '主题', '时间', '地点或链接', '议程'], body: 'Subject: Meeting Invitation – {主题}\n\nDear colleagues,\n\nYou are invited to a meeting on {主题} at {时间}, {地点或链接}.\n\nAgenda:\n{议程}\n\nPlease confirm your attendance by replying to this email.\n\nBest regards,\n{姓名}' },
    { cat: '商务', name: '报价说明（英文）', fields: ['产品或服务', '总价', '交付周期', '付款方式', '有效期'], body: 'Quotation\n\nItem: {产品或服务}\nTotal price: {总价}\nDelivery: {交付周期}\nPayment terms: {付款方式}\nValidity: This quotation is valid until {有效期}.\n\nPlease feel free to contact us if you have any questions.' },
    { cat: '商务', name: '合作介绍（中文）', fields: ['姓名', '公司', '业务', '合作诉求', '电话'], body: '您好，我是{公司}的{姓名}。我们主要从事{业务}。\n\n此次联系是希望与贵方探讨{合作诉求}，如方便，我可以发送详细介绍或约时间面谈。\n\n我的联系电话：{电话}。期待您的回复，谢谢！' },
    { cat: '简历', name: '自我介绍（英文）', fields: ['姓名', '职业', '年限', '核心技能', '目标'], body: 'Hello, my name is {姓名}. I am a {职业} with {年限} years of experience. My core strengths include {核心技能}. I am now looking for an opportunity to {目标}, and I believe my background would be a good fit for your team.' },
    { cat: '简历', name: '项目经历（英文）', fields: ['项目名', '角色', '做了什么', '成果'], body: '{项目名} — {角色}\n- Responsibilities: {做了什么}\n- Result: {成果}' },
    { cat: '简历', name: '求职信（英文）', fields: ['姓名', '职位', '公司', '相关经验', '联系方式'], body: 'Dear Hiring Manager,\n\nI am writing to apply for the position of {职位} at {公司}. With experience in {相关经验}, I am confident that I can contribute to your team.\n\nI would welcome the opportunity to discuss my application in an interview. Thank you for your consideration.\n\nSincerely,\n{姓名}\n{联系方式}' }
  ];

  /* ================= 旅行常用句（内置短语册，有限覆盖） ================= */
  // 每条：[中文, 当地语言, 读音提示(罗马字/拼音式近似，仅供参考)]
  var TRAVEL = {
    '日本（日语）': { lang: 'ja-JP', phrases: [
      ['你好', 'こんにちは', 'konnichiwa'], ['谢谢', 'ありがとうございます', 'arigatō gozaimasu'],
      ['不好意思，打扰一下', 'すみません', 'sumimasen'], ['这个多少钱？', 'これはいくらですか？', 'kore wa ikura desu ka'],
      ['厕所在哪里？', 'トイレはどこですか？', 'toire wa doko desu ka'], ['我需要帮助', '助けてください', 'tasukete kudasai'],
      ['请说慢一点', 'ゆっくり話してください', 'yukkuri hanashite kudasai'], ['请结账', 'お会計をお願いします', 'okaikei o onegaishimasu'],
      ['我听不懂日语', '日本語が分かりません', 'nihongo ga wakarimasen'], ['车站在哪里？', '駅はどこですか？', 'eki wa doko desu ka']] },
    '韩国（韩语）': { lang: 'ko-KR', phrases: [
      ['你好', '안녕하세요', 'annyeonghaseyo'], ['谢谢', '감사합니다', 'gamsahamnida'],
      ['不好意思', '죄송합니다', 'joesonghamnida'], ['这个多少钱？', '이거 얼마예요?', 'igeo eolmayeyo'],
      ['厕所在哪里？', '화장실이 어디예요?', 'hwajangsiri eodiyeyo'], ['我需要帮助', '도와주세요', 'dowajuseyo'],
      ['请说慢一点', '천천히 말해 주세요', 'cheoncheonhi malhae juseyo'], ['请结账', '계산해 주세요', 'gyesanhae juseyo'],
      ['我听不懂韩语', '한국어를 못해요', 'hangugeoreul mothaeyo'], ['车站在哪里？', '역이 어디예요?', 'yeogi eodiyeyo']] },
    '泰国（泰语）': { lang: 'th-TH', phrases: [
      ['你好', 'สวัสดีครับ/ค่ะ', 'sawatdee khrap/kha'], ['谢谢', 'ขอบคุณครับ/ค่ะ', 'khop khun khrap/kha'],
      ['不好意思', 'ขอโทษครับ/ค่ะ', 'kho thot khrap/kha'], ['这个多少钱？', 'อันนี้ราคาเท่าไหร่?', 'an nee rakha thao rai'],
      ['厕所在哪里？', 'ห้องน้ำอยู่ที่ไหน?', 'hong nam yoo tee nai'], ['我需要帮助', 'ช่วยด้วยครับ/ค่ะ', 'chuai duai khrap/kha'],
      ['请说慢一点', 'พูดช้าๆ หน่อยครับ/ค่ะ', 'phoot cha cha noi khrap/kha'], ['请结账', 'เก็บเงินด้วยครับ/ค่ะ', 'kep ngern duai khrap/kha'],
      ['太贵了，能便宜点吗？', 'แพงไป ลดหน่อยได้ไหม?', 'phaeng pai, lot noi dai mai'], ['不要辣', 'ไม่เผ็ดครับ/ค่ะ', 'mai phet khrap/kha']] },
    '美国/英国（英语）': { lang: 'en-US', phrases: [
      ['你好', 'Hello', ''], ['谢谢', 'Thank you very much', ''],
      ['不好意思，打扰一下', 'Excuse me', ''], ['这个多少钱？', 'How much is this?', ''],
      ['厕所在哪里？', 'Where is the restroom?', ''], ['我需要帮助', 'I need help, please.', ''],
      ['请说慢一点', 'Could you speak more slowly, please?', ''], ['请结账', 'Could I have the bill, please?', ''],
      ['我迷路了', "I'm lost. Could you show me on the map?", ''], ['去机场怎么走？', 'How can I get to the airport?', '']] },
    '法国（法语）': { lang: 'fr-FR', phrases: [
      ['你好', 'Bonjour', 'bong-zhoor'], ['谢谢', 'Merci beaucoup', 'mair-see boh-koo'],
      ['不好意思', 'Excusez-moi', 'ex-kew-zay mwah'], ['这个多少钱？', "C'est combien ?", 'seh kom-bee-en'],
      ['厕所在哪里？', 'Où sont les toilettes ?', 'oo son lay twah-let'], ['我需要帮助', "J'ai besoin d'aide", 'zhay buh-zwan ded'],
      ['请说慢一点', 'Parlez plus lentement, s’il vous plaît', 'par-lay plew lont-mon'], ['请结账', "L'addition, s'il vous plaît", 'la-dee-see-on'],
      ['我听不懂法语', 'Je ne parle pas français', 'zhuh nuh parl pah'], ['车站在哪里？', 'Où est la gare ?', 'oo eh la gar']] },
    '西班牙（西班牙语）': { lang: 'es-ES', phrases: [
      ['你好', 'Hola', 'oh-la'], ['谢谢', 'Muchas gracias', 'moo-chas gra-see-as'],
      ['不好意思', 'Perdón', 'pair-dohn'], ['这个多少钱？', '¿Cuánto cuesta esto?', 'kwan-toh kwes-ta'],
      ['厕所在哪里？', '¿Dónde está el baño?', 'don-deh es-ta el ban-yo'], ['我需要帮助', 'Necesito ayuda', 'neh-seh-see-toh a-yoo-da'],
      ['请说慢一点', 'Hable más despacio, por favor', 'a-bleh mas des-pa-see-o'], ['请结账', 'La cuenta, por favor', 'la kwen-ta'],
      ['我听不懂西班牙语', 'No hablo español', 'no a-blo es-pan-yol'], ['车站在哪里？', '¿Dónde está la estación?', 'don-deh es-ta la es-ta-see-on']] },
    '德国（德语）': { lang: 'de-DE', phrases: [
      ['你好', 'Guten Tag', 'goo-ten tahk'], ['谢谢', 'Vielen Dank', 'fee-len dahnk'],
      ['不好意思', 'Entschuldigung', 'ent-shool-dee-goong'], ['这个多少钱？', 'Wie viel kostet das?', 'vee feel kos-tet das'],
      ['厕所在哪里？', 'Wo ist die Toilette?', 'vo ist dee toy-let-te'], ['我需要帮助', 'Ich brauche Hilfe', 'ikh brow-khe hil-fe'],
      ['请说慢一点', 'Sprechen Sie bitte langsamer', 'shpre-khen zee bit-te'], ['请结账', 'Die Rechnung, bitte', 'dee rekh-noong bit-te'],
      ['我听不懂德语', 'Ich spreche kein Deutsch', 'ikh shpre-khe kine doytsh'], ['车站在哪里？', 'Wo ist der Bahnhof?', 'vo ist dair bahn-hohf']] },
    '越南（越南语）': { lang: 'vi-VN', phrases: [
      ['你好', 'Xin chào', 'sin chow'], ['谢谢', 'Cảm ơn bạn', 'gam un ban'],
      ['不好意思', 'Xin lỗi', 'sin loy'], ['这个多少钱？', 'Cái này bao nhiêu tiền?', 'kai nay bow nyew tee-en'],
      ['厕所在哪里？', 'Nhà vệ sinh ở đâu?', 'nya ve sin uh dow'], ['我需要帮助', 'Tôi cần giúp đỡ', 'toy kun zoop duh'],
      ['请说慢一点', 'Hãy nói chậm lại', 'hay noy chum lai'], ['请结账', 'Tính tiền giúp tôi', 'tin tee-en zoop toy'],
      ['太贵了', 'Đắt quá', 'dat kwah'], ['机场在哪里？', 'Sân bay ở đâu?', 'sun bay uh dow']] }
  };

  var DICT_SENTENCES = [
    'I would like a cup of coffee, please.', 'Where is the nearest station?',
    'Could you help me with this problem?', 'The meeting starts at nine in the morning.',
    'I have lived here for three years.', 'Please send me the report by email.',
    'Learning a language takes time and practice.', 'The weather is beautiful today.',
    'How much does this ticket cost?', 'I am looking forward to seeing you again.',
    'Turn left at the next street.', 'Thank you for your kind help.'
  ];

  /* ================= 扫描本机已有数据（历史/生词等，兼容未知键名） ================= */
  function scanLocalStorage() {
    var out = [];
    try {
      for (var i = 0; i < localStorage.length; i++) {
        var k = localStorage.key(i); if (!k) continue;
        var raw = localStorage.getItem(k) || '';
        var val = null; try { val = JSON.parse(raw); } catch (e) { val = raw; }
        var cat = '其他';
        if (k.indexOf(NS) === 0) cat = '本模块';
        else if (/hist|translat|record/i.test(k)) cat = '翻译历史（外部）';
        else if (/vocab|word|生词/i.test(k)) cat = '生词（外部）';
        else if (/favor|collect|收藏/i.test(k)) cat = '收藏（外部）';
        else if (/glossar|term|词库/i.test(k)) cat = '词库（外部）';
        else if (/setting|config|pref/i.test(k)) cat = '设置（外部）';
        out.push({ key: k, cat: cat, bytes: raw.length * 2, value: val, count: countItems(val) });
      }
    } catch (e) { /* localStorage 不可用时返回空，界面会明示 */ }
    return out;
  }
  function countItems(v) {
    if (Array.isArray(v)) return v.length;
    if (v && typeof v === 'object') {
      var keys = Object.keys(v);
      for (var i = 0; i < keys.length; i++) if (Array.isArray(v[keys[i]])) return v[keys[i]].length;
      return keys.length;
    }
    return v == null || v === '' ? 0 : 1;
  }
  function collectItems(scan, catPart) {
    var items = [];
    scan.forEach(function (e) {
      if (e.cat.indexOf(catPart) < 0) return;
      var v = e.value;
      if (Array.isArray(v)) items = items.concat(v);
      else if (v && typeof v === 'object') Object.keys(v).forEach(function (k) { if (Array.isArray(v[k])) items = items.concat(v[k]); });
    });
    return items;
  }
  function itemText(it) {
    if (typeof it === 'string') return it;
    if (!it || typeof it !== 'object') return '';
    return [it.word, it.text, it.source, it.sourceText, it.original, it.input, it.query, it.translation, it.target, it.targetText, it.result, it.meaning, it.definition, it.zh, it.note]
      .filter(Boolean).join(' ');
  }
  function itemTime(it) {
    if (!it || typeof it !== 'object') return 0;
    var t = it.createdAt || it.created_at || it.time || it.timestamp || it.date || it.updatedAt || it.addedAt;
    if (typeof t === 'number') return t < 1e12 ? t * 1000 : t;
    var d = Date.parse(t); return isNaN(d) ? 0 : d;
  }

  /* ================= 词典：dictionaryapi.dev + MyMemory 中文释义 ================= */
  function translateZh(text) {
    var url = 'https://api.mymemory.translated.net/get?q=' + encodeURIComponent(text.slice(0, 450)) + '&langpair=en|zh-CN';
    return fetch(url).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (j) {
        var t = j && j.responseData && j.responseData.translatedText;
        if (!t || /MYMEMORY WARNING|INVALID|QUERY LENGTH/i.test(t)) throw new Error('MyMemory 额度或参数异常');
        return t;
      });
  }
  function normalizeDict(word, entries) {
    var phonetic = '', audio = '', meanings = [];
    (entries || []).forEach(function (e) {
      if (!phonetic && e.phonetic) phonetic = e.phonetic;
      (e.phonetics || []).forEach(function (p) {
        if (!phonetic && p.text) phonetic = p.text;
        if (!audio && p.audio) audio = p.audio.indexOf('//') === 0 ? 'https:' + p.audio : p.audio;
      });
      (e.meanings || []).forEach(function (m) {
        meanings.push({
          pos: m.partOfSpeech || '',
          synonyms: (m.synonyms || []).slice(0, 8),
          antonyms: (m.antonyms || []).slice(0, 8),
          defs: (m.definitions || []).slice(0, 4).map(function (d) {
            return { definition: d.definition || '', example: d.example || '',
                     synonyms: (d.synonyms || []).slice(0, 6), antonyms: (d.antonyms || []).slice(0, 6) };
          })
        });
      });
    });
    return { word: word, phonetic: phonetic, audio: audio, meanings: meanings, fetchedAt: Date.now(), source: 'dictionaryapi.dev' };
  }
  function lookupOnline(word) {
    return fetch('https://api.dictionaryapi.dev/api/v2/entries/en/' + encodeURIComponent(word))
      .then(function (r) {
        if (r.status === 404) throw new Error('词典接口未收录该词（404）');
        if (!r.ok) throw new Error('词典接口请求失败 HTTP ' + r.status);
        return r.json();
      })
      .then(function (j) { return normalizeDict(word, j); });
  }
  function cacheDict(result) {
    var cache = lsGet(KEYS.cache, {});
    cache[result.word.toLowerCase()] = result;
    var keys = Object.keys(cache);
    if (keys.length > 500) { // 上限 500 条，按时间淘汰最旧
      keys.sort(function (a, b) { return (cache[a].fetchedAt || 0) - (cache[b].fetchedAt || 0); });
      keys.slice(0, keys.length - 500).forEach(function (k) { delete cache[k]; });
    }
    lsSet(KEYS.cache, cache);
  }
  function addVocab(word, zh, pos) {
    var list = lsGet(KEYS.vocab, []);
    var w = word.toLowerCase();
    var found = null;
    list.forEach(function (i) { if ((i.word || '').toLowerCase() === w) found = i; });
    if (found) { found.count = (found.count || 1) + 1; found.updatedAt = Date.now(); if (zh && !found.zh) found.zh = zh; }
    else list.unshift({ word: w, zh: zh || '', pos: pos || '', mastered: false, count: 1, createdAt: Date.now(), updatedAt: Date.now() });
    lsSet(KEYS.vocab, list);
    return !found;
  }

  /* ================= 规则纠错（本地规则，非 AI） ================= */
  var SPELL = { teh:'the', recieve:'receive', adress:'address', seperate:'separate', occured:'occurred', definately:'definitely', goverment:'government', enviroment:'environment', langauge:'language', writting:'writing', comming:'coming', tommorow:'tomorrow', yestarday:'yesterday', freind:'friend', beleive:'believe', acheive:'achieve', neccessary:'necessary', accomodate:'accommodate', experince:'experience', knowlege:'knowledge', grammer:'grammar', pronuncation:'pronunciation', vocabualry:'vocabulary', challange:'challenge', succesful:'successful', immediatly:'immediately', publich:'publish', libary:'library', calender:'calendar', independant:'independent', existance:'existence', maintanance:'maintenance', refering:'referring', transfered:'transferred', untill:'until', withing:'within', wich:'which', thier:'their', alot:'a lot', cant:"can't", dont:"don't", wont:"won't", didnt:"didn't", doesnt:"doesn't", isnt:"isn't", havent:"haven't", couldnt:"couldn't", shouldnt:"shouldn't", wouldnt:"wouldn't", im:"I'm", ive:"I've", ill:"I'll" };
  function correctText(input) {
    var fixes = [], text = input;
    function apply(re, fn, label) {
      text = text.replace(re, function () {
        var m = arguments[0], out = fn.apply(null, arguments);
        if (out !== m) fixes.push({ label: label, from: m, to: out });
        return out;
      });
    }
    // 中文标点/空格
    apply(/[ \t]{2,}/g, function () { return ' '; }, '多余空格');
    apply(/ +([，。！？；：、,.!?;:])/g, function (m, p) { return p; }, '标点前空格');
    apply(/([，。！？；：、]) +/g, function (m, p) { return p; }, '中文标点后空格');
    apply(/([a-zA-Z])([，。！？；：])/g, function (m, a, p) { return a + ({'。':'.','，':',','！':'!','？':'?','；':';','：':':'}[p]); }, '英文句中中文标点');
    // 拼写（词表内）
    apply(/\b[A-Za-z']+\b/g, function (w) {
      var low = w.toLowerCase();
      if (!SPELL[low]) return w;
      var fixed = SPELL[low];
      if (/^[A-Z]/.test(w)) fixed = fixed.charAt(0).toUpperCase() + fixed.slice(1);
      return fixed;
    }, '常见拼写');
    // 重复词
    apply(/\b(\w+)(\s+\1\b)+/gi, function (m, w) { return w; }, '重复单词');
    // 主谓/常见语法
    var GRAMMAR = [
      [/\bI is\b/gi, 'I am', 'I + is → I am'], [/\bI has\b/gi, 'I have', 'I + has → I have'],
      [/\b(he|she|it) don't\b/gi, '$1 doesn’t', '第三人称单数否定'], [/\b(he|she|it) have\b/gi, '$1 has', '第三人称单数 have→has'],
      [/\b(they|we|you) has\b/gi, '$1 have', '复数主语 has→have'], [/\b(they|we|you) is\b/gi, '$1 are', '复数主语 is→are'],
      [/\bmore better\b/gi, 'better', '比较级重复'], [/\bmore easier\b/gi, 'easier', '比较级重复'],
      [/\bmost best\b/gi, 'best', '最高级重复'], [/\bdid not went\b/gi, 'did not go', 'did 后用原形'],
      [/\bdid you went\b/gi, 'did you go', 'did 后用原形'], [/\bcan to\b/gi, 'can', '情态动词后不加 to'],
      [/\bmust to\b/gi, 'must', '情态动词后不加 to'], [/\bwill to\b/gi, 'will', 'will 后不加 to'],
      [/\bI (?:am|is) agree\b/gi, 'I agree', 'agree 是动词'], [/\bI am understand\b/gi, 'I understand', '多余 be 动词'],
      [/\bdiscuss about\b/gi, 'discuss', 'discuss 为及物动词'], [/\breturn back\b/gi, 'return', '语义重复'],
      [/\beveryday life\b/gi, 'everyday life', ''], [/\ba (hour|honest|heir|honour|honor)\b/gi, 'an $1', 'a/an 搭配'],
      [/\ba ((?!uni|use|one|euro)[aeiou][a-z]*)\b/gi, 'an $1', '元音前用 an'], [/\ban ((?!hour|honest|heir|honour|honor)[bcdfgjklmnpqrstvwxyz][a-z]*)\b/gi, 'a $1', '辅音前用 a'],
      [/\bme and my friend\b/gi, 'my friend and I', '主语顺序与人称'], [/\btheir is\b/gi, 'there is', 'their/there 混淆'],
      [/\byour welcome\b/gi, "you're welcome", 'your/you’re 混淆'], [/\bits a\b/gi, "it's a", 'its/it’s 混淆']
    ];
    GRAMMAR.forEach(function (g) {
      if (!g[2]) return;
      text = text.replace(g[0], function (m) {
        var out = m.replace(g[0], g[1]);
        if (/^[A-Z]/.test(m) && /^[a-z]/.test(out)) out = out.charAt(0).toUpperCase() + out.slice(1);
        if (out !== m) fixes.push({ label: g[2], from: m, to: out });
        return out;
      });
    });
    // 句首大写 + 句末标点（英文）
    apply(/(^\s*[a-z])|([.!?]\s+[a-z])/g, function (m) { return m.toUpperCase(); }, '句首大写');
    if (/[A-Za-z]$/.test(text.trim()) && text.trim().length > 2) {
      fixes.push({ label: '句末缺标点', from: '（无）', to: '.' }); text = text.trim() + '.';
    }
    // 中文常见
    var ZH_FIX = [['做为','作为'],['以经','已经'],['在次','再次'],['因该','应该'],['不段','不断'],['既使','即使'],['迫不急待','迫不及待'],['一愁莫展','一筹莫展'],['再接再励','再接再厉'],['走头无路','走投无路'],['自已','自己'],['己经','已经'],['末来','未来'],['蓝天白云的','蓝天白云'],['的的','的'],['了了','了'],['是是','是'],['我我','我']];
    ZH_FIX.forEach(function (p) {
      if (text.indexOf(p[0]) >= 0) { fixes.push({ label: '中文常见错字', from: p[0], to: p[1] }); text = text.split(p[0]).join(p[1]); }
    });
    return { text: text, fixes: fixes };
  }

  /* ================= 规则改写：正式/礼貌/口语/简洁（非 AI） ================= */
  var CONTRACTIONS = [["can't",'cannot'],["won't",'will not'],["don't",'do not'],["doesn't",'does not'],["didn't",'did not'],["isn't",'is not'],["aren't",'are not'],["haven't",'have not'],["hasn't",'has not'],["couldn't",'could not'],["shouldn't",'should not'],["wouldn't",'would not'],["I'm",'I am'],["you're",'you are'],["we're",'we are'],["they're",'they are'],["it's",'it is'],["that's",'that is'],["there's",'there is'],["I've",'I have'],["we've",'we have'],["I'll",'I will'],["you'll",'you will'],["we'll",'we will'],["let's",'let us'],["gonna",'going to'],["wanna",'want to'],["gotta",'have to'],["kinda",'kind of'],["yeah",'yes'],["hi",'hello'],["hey",'hello'],["thanks",'thank you'],["a lot of",'many'],["lots of",'many'],["big",'significant'],["get",'obtain'],["buy",'purchase'],["ask",'inquire'],["need",'require'],];
  var CASUAL = [['cannot',"can't"],['do not',"don't"],['does not',"doesn't"],['did not',"didn't"],['is not',"isn't"],['are not',"aren't"],['have not',"haven't"],['could not',"couldn't"],['should not',"shouldn't"],['would not',"wouldn't"],['I am',"I'm"],['you are',"you're"],['we are',"we're"],['they are',"they're"],['it is',"it's"],['that is',"that's"],['there is',"there's"],['I have',"I've"],['we have',"we've"],['I will',"I'll"],['you will',"you'll"],['we will',"we'll"],['let us',"let's"],['going to','gonna'],['want to','wanna'],['hello','hi'],['thank you','thanks'],['purchase','buy'],['obtain','get'],['require','need'],['assist','help'],['inquire','ask'],['many','a lot of'],['significant','big'],['children','kids'],['approximately','about'],['frequently','often'],['immediately','right away']];
  function swapWords(text, pairs) {
    var hits = 0;
    pairs.forEach(function (p) {
      var re = new RegExp('\\b' + p[0].replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b', 'gi');
      text = text.replace(re, function (m) {
        hits++;
        return /^[A-Z]/.test(m) ? p[1].charAt(0).toUpperCase() + p[1].slice(1) : p[1];
      });
    });
    return { text: text, hits: hits };
  }
  function rewrite(text, style) {
    var src = correctText(text).text, notes = [], out = src;
    var isZh = /[\u4e00-\u9fff]/.test(src) && (src.match(/[\u4e00-\u9fff]/g) || []).length > (src.match(/[A-Za-z]/g) || []).length / 3;
    if (isZh) {
      var ZH = {
        formal: [['我想','本人希望'],['我要','本人需要'],['请你','请您'],['你','您'],['谢谢','感谢'],['不好意思','非常抱歉'],['帮我','协助我'],['快点','尽快'],['马上','立即'],['知道','知悉'],['告诉我','告知我'],['没问题','没有问题'],['好的','好的（确认）']],
        polite: [['请你','麻烦您'],['你能','您能否'],['我要','我想请您'],['给我','请给我'],['快点','方便时尽快'],['谢谢','非常感谢'],['不好意思','不好意思打扰了']],
        casual: [['您','你'],['非常感谢','谢谢啦'],['请问','问一下'],['本人','我'],['知悉','知道了'],['立即','马上'],['协助','帮忙'],['没有问题','没问题']],
        concise: [['我认为',''],['我觉得',''],['其实',''],['就是说',''],['然后的话','然后'],['非常非常','非常'],['进行一个',''],['做出决定','决定'],['由于这个原因','因此'],['在这种情况下','此时']]
      };
      (ZH[style] || []).forEach(function (p) {
        if (out.indexOf(p[0]) >= 0) { out = out.split(p[0]).join(p[1]); notes.push(p[0] + ' → ' + (p[1] || '（删去）')); }
      });
      if (style === 'polite' && !/谢谢|感谢|麻烦|请/.test(out)) { out = out.replace(/[。！]?$/, '') + '，麻烦您了，谢谢。'; notes.push('句末补礼貌收尾'); }
      if (style === 'formal' && !/[。！？]$/.test(out.trim())) { out = out.trim() + '。'; notes.push('补句末标点'); }
      out = out.replace(/，，+/g, '，').replace(/^，/, '');
    } else {
      if (style === 'formal') {
        var r1 = swapWords(out, CONTRACTIONS); out = r1.text; if (r1.hits) notes.push('展开缩略/口语词 ×' + r1.hits);
        out = out.replace(/\bplease\b/gi, 'kindly'); 
      } else if (style === 'casual') {
        var r2 = swapWords(out, CASUAL); out = r2.text; if (r2.hits) notes.push('缩略化/口语词 ×' + r2.hits);
      } else if (style === 'polite') {
        var r3 = swapWords(out, [['I need you to','could you please'],['give me','could you please give me'],['tell me','could you please tell me'],['send me','could you please send me'],['you must','you might want to'],['do it now','do it at your earliest convenience']]);
        out = r3.text;
        if (!/could you please/i.test(out)) { var r3b = swapWords(out, [["I want",'I would like']]); out = r3b.text; r3.hits += r3b.hits; }
        else out = out.replace(/\bI want you to\s+/i, '');
        if (r3.hits) notes.push('请求句式软化 ×' + r3.hits);
        if (!/please|thank/i.test(out)) { out = out.replace(/\.\s*$/, '') + ', please. Thank you.'; notes.push('补 please / Thank you'); }
      } else if (style === 'concise') {
        var fillers = ['in my opinion, ', 'I think that ', 'I believe that ', 'actually, ', 'basically, ', 'in order to', 'due to the fact that', 'at this point in time', 'a large number of', 'in the event that', 'for the purpose of', 'very ', 'really ', 'just '];
        var reps = { 'in order to': 'to', 'due to the fact that': 'because', 'at this point in time': 'now', 'a large number of': 'many', 'in the event that': 'if', 'for the purpose of': 'for' };
        fillers.forEach(function (f) {
          var re = new RegExp(f.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
          if (re.test(out)) { out = out.replace(re, reps[f.toLowerCase()] || ''); notes.push('删冗余：' + f.trim()); }
        });
        out = out.replace(/\s{2,}/g, ' ').replace(/^\s*[a-z]/, function (m) { return m.toUpperCase(); });
      }
    }
    return { text: out.trim(), notes: notes, changed: out.trim() !== src.trim() };
  }
  /* 一句话多种表达：四种风格 + 同义替换变体，规则命中才给，不凑数 */
  var SYN = { 'important':['crucial','essential','significant'], 'good':['great','excellent','solid'], 'bad':['poor','terrible','awful'], 'big':['large','huge','major'], 'small':['little','tiny','minor'], 'fast':['quick','rapid','swift'], 'happy':['glad','pleased','delighted'], 'difficult':['hard','challenging','tough'], 'easy':['simple','straightforward'], 'like':['enjoy','love','appreciate'], 'want':['would like','hope to','wish to'], 'need':['require','have to'], 'help':['assist','support'], 'show':['demonstrate','indicate'], 'think':['believe','consider','feel'], '非常':['十分','特别','相当'], '重要':['关键','至关重要'], '喜欢':['喜爱','很爱'], '希望':['盼望','期望'], '谢谢':['感谢','多谢'], '马上':['立刻','立即'], '可能':['也许','或许'], '已经':['已'], '真的':['确实','实在'] };
  function multiExpress(text) {
    var results = [];
    [['formal','正式版'],['polite','礼貌版'],['casual','口语版'],['concise','简洁版']].forEach(function (s) {
      var r = rewrite(text, s[0]);
      results.push({ label: s[1], text: r.text, note: r.changed ? ('规则：' + r.notes.join('；')) : '规则未命中，与原文相同（未硬凑改写）' });
    });
    // 同义词变体（最多 2 个，只替换第一个命中的词，避免语义漂移叠加）
    var made = 0;
    Object.keys(SYN).forEach(function (w) {
      if (made >= 2) return;
      var isEn = /^[a-z]+$/i.test(w);
      var hit = isEn ? new RegExp('\\b' + w + '\\b', 'i').test(text) : text.indexOf(w) >= 0;
      if (!hit) return;
      SYN[w].slice(0, 2).forEach(function (syn) {
        if (made >= 2) return;
        var variant = isEn ? text.replace(new RegExp('\\b' + w + '\\b', 'i'), syn) : text.split(w).join(syn);
        if (variant !== text) { results.push({ label: '同义替换版', text: variant, note: w + ' → ' + syn + '（请核对语境是否贴切）' }); made++; }
      });
    });
    return results;
  }

  /* ================= 个人语言画像（只统计真实本地记录） ================= */
  function buildProfile() {
    var scan = scanLocalStorage();
    var history = collectItems(scan, '翻译历史');
    var extVocab = collectItems(scan, '生词');
    var myVocab = lsGet(KEYS.vocab, []);
    var cache = lsGet(KEYS.cache, {});
    var challenge = lsGet(KEYS.challenge, []);
    var activity = lsGet(KEYS.activity, {});
    var allVocab = myVocab.concat(extVocab.map(function (i) {
      return { word: (i.word || i.text || '').toLowerCase(), zh: i.zh || i.meaning || i.definition || '', mastered: !!i.mastered, count: i.count || 1, createdAt: itemTime(i) };
    })).filter(function (i) { return i.word; });
    // 去重（同词合并，掌握取或、次数相加）
    var byWord = {};
    allVocab.forEach(function (i) {
      if (!byWord[i.word]) byWord[i.word] = { word: i.word, zh: i.zh, mastered: i.mastered, count: 0, createdAt: i.createdAt };
      byWord[i.word].mastered = byWord[i.word].mastered || i.mastered;
      byWord[i.word].count += i.count || 1;
      if (!byWord[i.word].zh && i.zh) byWord[i.word].zh = i.zh;
    });
    var vocab = Object.keys(byWord).map(function (k) { return byWord[k]; });
    var mastered = vocab.filter(function (i) { return i.mastered; }).length;
    // 本地出现过的不同英文词（不是真实词汇量，如实标注）
    var seen = {};
    history.forEach(function (it) {
      (itemText(it).toLowerCase().match(/[a-z][a-z'-]{1,}/g) || []).forEach(function (w) { seen[w] = (seen[w] || 0) + 1; });
    });
    vocab.forEach(function (i) { if (/^[a-z'-]+$/.test(i.word)) seen[i.word] = (seen[i.word] || 0) + 1; });
    Object.keys(cache).forEach(function (w) { seen[w] = (seen[w] || 0) + 1; });
    // 语言方向统计
    var langs = {};
    history.forEach(function (it) {
      if (!it || typeof it !== 'object') return;
      var pair = (it.sourceLang || it.from || it.source_lang || '?') + '→' + (it.targetLang || it.to || it.target_lang || '?');
      if (pair !== '?→?') langs[pair] = (langs[pair] || 0) + 1;
    });
    // 活跃日期与连续天数
    var days = {};
    Object.keys(activity).forEach(function (d) { days[d] = true; });
    history.concat(allVocab).forEach(function (it) { var t = itemTime(it); if (t) days[todayKey(new Date(t))] = true; });
    challenge.forEach(function (c) { if (c.at) days[todayKey(new Date(c.at))] = true; });
    var streak = 0, cursor = new Date();
    if (!days[todayKey(cursor)]) cursor.setDate(cursor.getDate() - 1); // 今天还没学不立刻断签
    while (days[todayKey(cursor)]) { streak++; cursor.setDate(cursor.getDate() - 1); }
    // 薄弱项（真实信号）
    var weak = [];
    var wrongWords = {};
    challenge.forEach(function (c) { (c.wrong || []).forEach(function (w) { wrongWords[w] = (wrongWords[w] || 0) + 1; }); });
    var topWrong = Object.keys(wrongWords).sort(function (a, b) { return wrongWords[b] - wrongWords[a]; }).slice(0, 8);
    if (topWrong.length) weak.push('挑战中答错较多：' + topWrong.map(function (w) { return w + '（错 ' + wrongWords[w] + ' 次）'; }).join('、'));
    var unmastered = vocab.filter(function (i) { return !i.mastered; });
    if (vocab.length) weak.push('生词未掌握 ' + unmastered.length + ' / ' + vocab.length + ' 个（' + Math.round(unmastered.length / vocab.length * 100) + '%）');
    var longWords = unmastered.filter(function (i) { return i.word.length >= 9; }).slice(0, 8);
    if (longWords.length) weak.push('未掌握的长词（≥9 字母）：' + longWords.map(function (i) { return i.word; }).join('、'));
    var repeat = vocab.filter(function (i) { return i.count >= 3 && !i.mastered; }).slice(0, 8);
    if (repeat.length) weak.push('反复查过仍未掌握：' + repeat.map(function (i) { return i.word + '（' + i.count + ' 次）'; }).join('、'));
    var totalQ = challenge.reduce(function (s, c) { return s + (c.total || 0); }, 0);
    var totalRight = challenge.reduce(function (s, c) { return s + (c.right || 0); }, 0);
    if (totalQ) weak.push('挑战累计正确率 ' + Math.round(totalRight / totalQ * 100) + '%（' + totalRight + '/' + totalQ + ' 题，真实判分记录）');
    if (!weak.length) weak.push('暂无足够记录分析薄弱项：先查几个词、做一次挑战，这里会基于真实记录生成。');
    return {
      historyCount: history.length, vocabCount: vocab.length, mastered: mastered,
      seenWords: Object.keys(seen).length, cacheCount: Object.keys(cache).length,
      langs: langs, streak: streak, activeDays: Object.keys(days).length,
      challengeRounds: challenge.length, totalQ: totalQ, totalRight: totalRight,
      weak: weak, vocab: vocab, topWrong: topWrong, hasExternal: scan.some(function (e) { return e.cat.indexOf('外部') >= 0; })
    };
  }

  /* ================= UI ================= */
  var CSS = [
    '.pl-fab{display:none!important;position:fixed;right:16px;bottom:88px;z-index:2147483000}',
    '.pl-mask{position:fixed;inset:0;background:var(--bg,#e8f2f8);z-index:2147483001;display:none}',
    '.pl-mask.pl-open{display:block}',
    /* v68 全屏浅色:跟随主题变量,默认glacier浅蓝白,不再小窗深色 */
    '.pl-panel{position:fixed;inset:0;max-width:none!important;display:flex;flex-direction:column;background:var(--bg,#e8f2f8);color:var(--text,#14304a);border:none;border-radius:0;z-index:2147483002;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;padding-top:env(safe-area-inset-top);box-sizing:border-box}',
    '.pl-head{display:flex;align-items:center;gap:8px;padding:14px 16px 8px}',
    '.pl-head h2{font-size:19px;margin:0;flex:1}',
    '.pl-x{background:var(--surface-alt,#d8eaf4);color:var(--text,#14304a);border:none;border-radius:999px;width:36px;height:36px;font-size:16px;cursor:pointer}',
    '.pl-tabs{display:flex;gap:6px;padding:6px 12px;overflow-x:auto;scrollbar-width:none}',
    '.pl-tabs::-webkit-scrollbar{display:none}',
    '.pl-tab{flex:none;background:var(--surface-alt,#d8eaf4);color:var(--dim,#41617e);border:1px solid transparent;border-radius:999px;padding:8px 14px;font-size:14px;cursor:pointer}',
    '.pl-tab.pl-on{background:var(--accent,#1f6fae);color:var(--on-accent,#fff);font-weight:700}',
    '.pl-body{flex:1;overflow-y:auto;padding:12px 16px calc(20px + env(safe-area-inset-bottom));-webkit-overflow-scrolling:touch}',
    '.pl-note{font-size:12px;color:var(--dim,#41617e);line-height:1.6;margin:6px 0}',
    '.pl-card{background:var(--surface,#fbfdfe);border:1px solid var(--border,#3d7ca82e);border-radius:14px;padding:14px;margin:10px 0}',
    '.pl-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}',
    '.pl-in,.pl-ta,.pl-sel{flex:1;min-width:140px;background:var(--surface,#fbfdfe);color:var(--text,#14304a);border:1px solid var(--border,#3d7ca855);border-radius:10px;padding:10px 12px;font-size:16px;outline:none}',
    '.pl-ta{width:100%;min-height:96px;resize:vertical;line-height:1.6;box-sizing:border-box}',
    '.pl-btn{background:var(--accent,#1f6fae);color:var(--on-accent,#fff);border:none;border-radius:10px;padding:10px 16px;font-size:14px;font-weight:600;cursor:pointer}',
    '.pl-btn2{background:var(--surface-alt,#d8eaf4);color:var(--text,#14304a);border:1px solid var(--border,#3d7ca82e);border-radius:10px;padding:9px 13px;font-size:13px;cursor:pointer}',
    '.pl-btn-danger{background:#fee2e2;color:#b91c1c;border:none;border-radius:10px;padding:9px 13px;font-size:13px;cursor:pointer}',
    '.pl-chip{display:inline-block;background:var(--surface-alt,#d8eaf4);border:1px solid var(--border,#3d7ca82e);border-radius:999px;padding:3px 10px;font-size:12px;margin:2px 3px 2px 0;cursor:pointer;color:var(--text,#14304a)}',
    '.pl-word{font-size:26px;font-weight:700}.pl-phon{color:var(--accent,#1f6fae);font-size:15px;margin-left:8px}',
    '.pl-pos{color:var(--accent,#1f6fae);font-weight:700;font-size:13px;margin:12px 0 4px}',
    '.pl-def{line-height:1.65;margin:4px 0}.pl-ex{color:var(--dim,#41617e);font-size:13px;line-height:1.6;margin:2px 0 8px}',
    '.pl-zh{color:var(--accent,#1f6fae)}.pl-err{color:#dc2626;line-height:1.6}.pl-ok{color:#15803d}.pl-warn{color:#b45309}',
    '.pl-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin:10px 0}',
    '.pl-stat{background:var(--surface,#fbfdfe);border:1px solid var(--border,#3d7ca82e);border-radius:12px;padding:12px;text-align:center}',
    '.pl-stat b{font-size:22px;display:block;color:var(--text,#14304a)}.pl-stat span{font-size:12px;color:var(--dim,#41617e)}',
    '.pl-pre{white-space:pre-wrap;word-break:break-word;line-height:1.7;background:var(--surface,#fbfdfe);border:1px solid var(--border,#3d7ca82e);border-radius:10px;padding:10px;font-size:14px;max-height:260px;overflow:auto}',
    '.pl-task{display:flex;gap:10px;align-items:flex-start;padding:9px 0;border-bottom:1px solid var(--border,#3d7ca82e);line-height:1.6}',
    '.pl-task:last-child{border-bottom:none}'
  ].join('\n');

  var TABS = [['dict','词典'],['write','写作'],['express','多种表达'],['profile','语言画像'],['challenge','学习挑战'],['travel','旅行模式'],['offline','离线词典'],['data','数据管理']];
  var state = { tab: 'dict', dict: null, dictZh: '', challenge: null, travelDest: Object.keys(TRAVEL)[0], dataCat: null };

  function buildUI() {
    if ($('#pl-fab')) return;
    var style = document.createElement('style'); style.id = 'pl-style'; style.textContent = CSS; document.head.appendChild(style);
    var fab = document.createElement('button');
    fab.id = 'pl-fab'; fab.className = 'pl-fab'; fab.textContent = '学习 · 词典'; fab.setAttribute('aria-label', '打开学习词典面板');
    fab.onclick = function () { openPanel(state.tab); };
    document.body.appendChild(fab);
    var mask = document.createElement('div'); mask.className = 'pl-mask'; mask.id = 'pl-mask';
    mask.innerHTML =
      '<div class="pl-panel" role="dialog" aria-modal="true" aria-label="学习词典写作面板">' +
      '<div class="pl-head"><h2>学习 · 词典 · 写作</h2><button class="pl-x" id="pl-close" aria-label="关闭">✕</button></div>' +
      '<div class="pl-tabs" id="pl-tabs">' + TABS.map(function (t) {
        return '<button class="pl-tab" data-tab="' + t[0] + '">' + t[1] + '</button>';
      }).join('') + '</div>' +
      '<div class="pl-body" id="pl-body"></div></div>';
    document.body.appendChild(mask);
    mask.addEventListener('click', function (e) { if (e.target === mask) closePanel(); });
    $('#pl-close', mask).onclick = closePanel;
    $$('.pl-tab', mask).forEach(function (b) { b.onclick = function () { openPanel(b.dataset.tab); }; });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closePanel(); });
  }
  function openPanel(tab) {
    buildUI(); state.tab = tab || 'dict';
    $('#pl-mask').classList.add('pl-open');
    $$('.pl-tab').forEach(function (b) { b.classList.toggle('pl-on', b.dataset.tab === state.tab); });
    ({ dict: renderDict, write: renderWrite, express: renderExpress, profile: renderProfile,
       challenge: renderChallenge, travel: renderTravel, offline: renderOffline, data: renderData }[state.tab])();
    markActivity('open');
  }
  function closePanel() { var m = $('#pl-mask'); if (m) m.classList.remove('pl-open'); }
  function body(html) { $('#pl-body').innerHTML = html; return $('#pl-body'); }

  /* ---------- 词典页 ---------- */
  function renderDict(prefill) {
    var cache = lsGet(KEYS.cache, {});
    var recent = Object.keys(cache).sort(function (a, b) { return (cache[b].fetchedAt || 0) - (cache[a].fetchedAt || 0); }).slice(0, 10);
    var el = body(
      '<p class="pl-note">英文词条来自 dictionaryapi.dev；中文释义由 MyMemory 免费接口翻译（有额度）；搭配/俚语为内置人工小表，有限覆盖、无数据会明示。查过的词自动缓存，可在「离线词典」里断网查看。</p>' +
      '<div class="pl-row"><input class="pl-in" id="pl-dict-in" placeholder="输入英文单词，如 serendipity" value="' + esc(prefill || '') + '" autocomplete="off">' +
      '<button class="pl-btn" id="pl-dict-go">查词</button></div>' +
      (recent.length ? '<p class="pl-note">最近查过：' + recent.map(function (w) { return '<span class="pl-chip" data-w="' + esc(w) + '">' + esc(w) + '</span>'; }).join('') + '</p>' : '') +
      '<div id="pl-dict-out"></div>');
    var input = $('#pl-dict-in', el);
    function go() { doLookup(input.value.trim().toLowerCase()); }
    $('#pl-dict-go', el).onclick = go;
    input.onkeydown = function (e) { if (e.key === 'Enter') go(); };
    $$('.pl-chip', el).forEach(function (c) { c.onclick = function () { input.value = c.dataset.w; go(); }; });
    if (prefill) go(); else input.focus();
  }
  function dictResultHTML(r, zhMap, fromCache, zhLabel) {
    var h = '<div class="pl-card"><span class="pl-word">' + esc(r.word) + '</span>' +
      (r.phonetic ? '<span class="pl-phon">' + esc(r.phonetic) + '</span>' : '<span class="pl-note">（接口未提供音标）</span>') +
      '<div class="pl-row" style="margin-top:8px">' +
      (r.audio ? '<button class="pl-btn2" id="pl-play-audio">▶ 接口发音</button>' : '') +
      '<button class="pl-btn2" id="pl-play-tts">▶ 系统朗读</button>' +
      '<button class="pl-btn2" id="pl-add-vocab">＋ 加入生词本</button></div>' +
      (zhMap && zhMap.__word ? '<p class="pl-def">中文：<span class="pl-zh">' + esc(zhMap.__word) + '</span> <span class="pl-note">（MyMemory 翻译）</span></p>' : '') +
      (fromCache ? '<p class="pl-warn">当前显示本机缓存结果（' + fmtDate(r.fetchedAt) + ' 查得），可能不是最新。</p>' : '');
    if (!r.meanings.length) h += '<p class="pl-err">接口未返回释义。</p>';
    r.meanings.forEach(function (m, mi) {
      h += '<div class="pl-pos">' + esc(m.pos || '词性未标注') + '</div>';
      m.defs.forEach(function (d, di) {
        h += '<p class="pl-def">' + (di + 1) + '. ' + esc(d.definition) + '</p>';
        var zh = zhMap && zhMap[mi + '-' + di];
        if (zh) h += '<p class="pl-ex pl-zh">中文：' + esc(zh) + '</p>';
        if (d.example) h += '<p class="pl-ex">例句：' + esc(d.example) + '</p>';
        var syn = (d.synonyms || []).concat(mi === 0 && di === 0 ? (m.synonyms || []) : []);
        var ant = (d.antonyms || []).concat(mi === 0 && di === 0 ? (m.antonyms || []) : []);
        if (syn.length) h += '<p class="pl-ex">同义词：' + syn.slice(0, 8).map(function (s) { return '<span class="pl-chip pl-syn" data-w="' + esc(s) + '">' + esc(s) + '</span>'; }).join('') + '</p>';
        if (ant.length) h += '<p class="pl-ex">反义词：' + ant.slice(0, 8).map(function (s) { return '<span class="pl-chip pl-syn" data-w="' + esc(s) + '">' + esc(s) + '</span>'; }).join('') + '</p>';
      });
    });
    var col = COLLOC[r.word.toLowerCase()];
    h += '<div class="pl-pos">搭配 / 俚语（内置人工小表，有限覆盖）</div>';
    if (col && (col.coll.length || col.slang.length)) {
      if (col.coll.length) h += '<p class="pl-def">常用搭配：' + col.coll.map(esc).join('；') + '</p>';
      if (col.slang.length) h += '<p class="pl-def">口语/俚语：' + col.slang.map(esc).join('；') + '</p>';
    } else h += '<p class="pl-note">内置小表暂无该词的搭配/俚语数据（不编造）。dictionaryapi.dev 本身不系统提供搭配与俚语。</p>';
    h += '<p class="pl-note">数据源：dictionaryapi.dev' + (zhMap ? ' + MyMemory 中文翻译' : '') + '。释义版权归原数据源。</p></div>';
    return h;
  }
  function bindDictResult(r, zhWord) {
    var a = $('#pl-play-audio');
    if (a) a.onclick = function () { new Audio(r.audio).play().catch(function () { alert('接口音频播放失败，可改用系统朗读。'); }); };
    var t = $('#pl-play-tts'); if (t) t.onclick = function () { speak(r.word, 'en-US'); };
    var add = $('#pl-add-vocab');
    if (add) add.onclick = function () {
      var isNew = addVocab(r.word, zhWord || (OFFLINE[r.word] || {}).zh || '', r.meanings[0] ? r.meanings[0].pos : '');
      add.textContent = isNew ? '已加入生词本 ✓' : '已在生词本（次数+1）';
    };
    $$('.pl-syn').forEach(function (c) { c.onclick = function () { renderDict(c.dataset.w); }; });
  }
  function doLookup(word) {
    var out = $('#pl-dict-out'); if (!out) return;
    if (!word) { out.innerHTML = '<p class="pl-err">请先输入单词。</p>'; return; }
    if (!/^[a-z][a-z' -]*$/i.test(word)) { out.innerHTML = '<p class="pl-err">dictionaryapi.dev 以英文单词为主，请输入英文单词（中文查词请用主翻译框）。</p>'; return; }
    out.innerHTML = '<p class="pl-note">查询中…（dictionaryapi.dev）</p>';
    markActivity('lookup');
    lookupOnline(word).then(function (r) {
      cacheDict(r); state.dict = r;
      // 中文释义：词本身 + 前 3 条释义，失败明示不静默
      var jobs = OFFLINE[r.word.toLowerCase()] ? [] : [{ key: '__word', text: r.word }];
      r.meanings.forEach(function (m, mi) { m.defs.forEach(function (d, di) { if (jobs.length <= 3) jobs.push({ key: mi + '-' + di, text: d.definition }); }); });
      var zhMap = {}, failed = 0;
      if (OFFLINE[r.word.toLowerCase()]) zhMap.__word = OFFLINE[r.word.toLowerCase()].zh;
      return Promise.all(jobs.map(function (j) {
        return translateZh(j.text).then(function (t) { zhMap[j.key] = t; }, function () { failed++; });
      })).then(function () {
        out.innerHTML = dictResultHTML(r, Object.keys(zhMap).length ? zhMap : null, false, OFFLINE[r.word.toLowerCase()] ? '内置词表' : 'MyMemory 翻译') +
          (failed ? '<p class="pl-warn">中文释义有 ' + failed + ' 条翻译失败（MyMemory 额度/网络），英文释义不受影响。</p>' : '');
        bindDictResult(r, zhMap.__word);
      });
    }).catch(function (err) {
      var cache = lsGet(KEYS.cache, {});
      if (cache[word]) {
        out.innerHTML = '<p class="pl-err">在线查询失败：' + esc(err.message) + '。已回退到本机缓存。</p>' + dictResultHTML(cache[word], null, true);
        bindDictResult(cache[word], '');
      } else if (OFFLINE[word]) {
        var o = OFFLINE[word];
        out.innerHTML = '<p class="pl-err">在线查询失败：' + esc(err.message) + '。</p><div class="pl-card"><span class="pl-word">' + esc(o.word) + '</span> <span class="pl-pos">' + esc(o.pos) + '</span><p class="pl-def pl-zh">' + esc(o.zh) + '</p><p class="pl-note">以上来自内置离线词表（仅中文速查，无音标/例句）。</p><div class="pl-row"><button class="pl-btn2" id="pl-play-tts">▶ 系统朗读</button><button class="pl-btn2" id="pl-add-vocab">＋ 加入生词本</button></div></div>';
        bindDictResult({ word: o.word, meanings: [{ pos: o.pos }] }, o.zh);
      } else {
        out.innerHTML = '<p class="pl-err">查询失败：' + esc(err.message) + '。离线词表与缓存中也没有该词。联网后重试，或检查拼写。</p>';
      }
    });
  }

  /* ---------- 写作页 ---------- */
  function renderWrite() {
    var drafts = lsGet(KEYS.drafts, []);
    var el = body(
      '<p class="pl-note">模板为人工编写（非 AI 生成），填空后复制使用；纠错与多版本改写为本地规则引擎，规则未命中的地方不会硬改，也不能替代人工校对。</p>' +
      '<div class="pl-card"><div class="pl-pos">模板库（邮件 / 商务 / 简历）</div>' +
      '<div class="pl-row"><select class="pl-sel" id="pl-tpl-sel">' + TEMPLATES.map(function (t, i) {
        return '<option value="' + i + '">' + esc(t.cat) + ' · ' + esc(t.name) + '</option>';
      }).join('') + '</select></div><div id="pl-tpl-fields"></div>' +
      '<div class="pl-pre" id="pl-tpl-out" style="margin-top:10px"></div>' +
      '<div class="pl-row" style="margin-top:8px"><button class="pl-btn2" id="pl-tpl-copy">复制模板结果</button>' +
      '<button class="pl-btn2" id="pl-tpl-to-editor">放入下方编辑框</button></div></div>' +
      '<div class="pl-card"><div class="pl-pos">规则纠错 + 多版本改写</div>' +
      '<textarea class="pl-ta" id="pl-write-in" placeholder="粘贴英文或中文句子/段落，如：i is agree with you, teh plan is more better"></textarea>' +
      '<div class="pl-row" style="margin-top:8px"><button class="pl-btn" id="pl-write-go">纠错并生成多版本</button>' +
      '<button class="pl-btn2" id="pl-write-save">保存草稿</button><span class="pl-note" id="pl-write-count"></span></div>' +
      '<div id="pl-write-out"></div></div>' +
      (drafts.length ? '<div class="pl-card"><div class="pl-pos">已保存草稿（' + drafts.length + '）</div>' + drafts.map(function (d, i) {
        return '<div class="pl-task"><div style="flex:1"><div>' + esc(d.text.slice(0, 90)) + (d.text.length > 90 ? '…' : '') + '</div><span class="pl-note">' + fmtDate(d.at) + '</span></div>' +
          '<button class="pl-btn2" data-draft="' + i + '">载入</button><button class="pl-btn-danger" data-draft-del="' + i + '">删除</button></div>';
      }).join('') + '</div>' : ''));
    var sel = $('#pl-tpl-sel', el);
    function renderTpl() {
      var t = TEMPLATES[Number(sel.value)];
      $('#pl-tpl-fields', el).innerHTML = '<div class="pl-row" style="margin-top:8px">' + t.fields.map(function (f) {
        return '<input class="pl-in pl-tpl-field" data-f="' + esc(f) + '" placeholder="' + esc(f) + '">';
      }).join('') + '</div>';
      function fill() {
        var out = t.body;
        $$('.pl-tpl-field', el).forEach(function (inp) {
          out = out.split('{' + inp.dataset.f + '}').join(inp.value.trim() || ('{' + inp.dataset.f + '}'));
        });
        $('#pl-tpl-out', el).textContent = out;
      }
      $$('.pl-tpl-field', el).forEach(function (inp) { inp.oninput = fill; });
      fill();
    }
    sel.onchange = renderTpl; renderTpl();
    $('#pl-tpl-copy', el).onclick = function () { copyText($('#pl-tpl-out', el).textContent, this); };
    $('#pl-tpl-to-editor', el).onclick = function () { $('#pl-write-in', el).value = $('#pl-tpl-out', el).textContent; updateCount(); };
    var ta = $('#pl-write-in', el);
    function updateCount() { $('#pl-write-count', el).textContent = ta.value ? ('共 ' + ta.value.length + ' 字符 / ' + (ta.value.trim().split(/\s+/).filter(Boolean).length) + ' 词') : ''; }
    ta.oninput = updateCount;
    $('#pl-write-save', el).onclick = function () {
      if (!ta.value.trim()) { alert('编辑框是空的，没有可保存的草稿。'); return; }
      var list = lsGet(KEYS.drafts, []); list.unshift({ text: ta.value, at: Date.now() });
      lsSet(KEYS.drafts, list.slice(0, 50)); renderWrite();
    };
    $$('[data-draft]', el).forEach(function (b) { b.onclick = function () { ta.value = lsGet(KEYS.drafts, [])[Number(b.dataset.draft)].text; updateCount(); ta.focus(); }; });
    $$('[data-draft-del]', el).forEach(function (b) { b.onclick = function () {
      var list = lsGet(KEYS.drafts, []); list.splice(Number(b.dataset.draftDel), 1); lsSet(KEYS.drafts, list); renderWrite();
    }; });
    $('#pl-write-go', el).onclick = function () {
      var input = ta.value.trim();
      var out = $('#pl-write-out', el);
      if (!input) { out.innerHTML = '<p class="pl-err">请先输入要纠错的文本。</p>'; return; }
      markActivity('writing');
      var c = correctText(input);
      var h = '<div class="pl-pos">纠错结果（规则引擎）</div><div class="pl-pre">' + esc(c.text) + '</div>' +
        '<div class="pl-row" style="margin-top:6px"><button class="pl-btn2 pl-copy" data-t="' + esc(c.text) + '">复制</button></div>';
      h += c.fixes.length
        ? '<p class="pl-note">共修正 ' + c.fixes.length + ' 处：' + c.fixes.map(function (f) { return esc(f.label) + '「' + esc(f.from) + '→' + esc(f.to) + '」'; }).join('；') + '</p>'
        : '<p class="pl-note">规则未发现可修正项（不代表文本完全无误，规则覆盖有限）。</p>';
      [['formal','正式版'],['polite','礼貌版'],['casual','口语版'],['concise','简洁版']].forEach(function (s) {
        var r = rewrite(input, s[0]);
        h += '<div class="pl-pos">' + s[1] + '</div><div class="pl-pre">' + esc(r.text) + '</div>' +
          '<div class="pl-row" style="margin-top:6px"><button class="pl-btn2 pl-copy" data-t="' + esc(r.text) + '">复制</button>' +
          '<span class="pl-note">' + (r.changed ? '规则：' + esc(r.notes.join('；')) : '规则未命中，与纠错版相同') + '</span></div>';
      });
      out.innerHTML = h;
      $$('.pl-copy', out).forEach(function (b) { b.onclick = function () { copyText(b.dataset.t, b); }; });
    };
  }

  /* ---------- 多种表达页 ---------- */
  function renderExpress() {
    var el = body(
      '<p class="pl-note">同一句话的多种说法，由本地规则（语气改写 + 同义词替换）生成，非 AI。规则没命中的版本会如实标注，不凑数；使用前请核对语境。</p>' +
      '<textarea class="pl-ta" id="pl-exp-in" placeholder="输入一句话，如：I want you to help me, this is very important. 或：我想请你帮我，这个很重要。"></textarea>' +
      '<div class="pl-row" style="margin-top:8px"><button class="pl-btn" id="pl-exp-go">生成多种表达</button></div>' +
      '<div id="pl-exp-out"></div>');
    $('#pl-exp-go', el).onclick = function () {
      var input = $('#pl-exp-in', el).value.trim();
      var out = $('#pl-exp-out', el);
      if (!input) { out.innerHTML = '<p class="pl-err">请先输入一句话。</p>'; return; }
      markActivity('express');
      out.innerHTML = '<p class="pl-note">原文：' + esc(input) + '</p>' + multiExpress(input).map(function (r) {
        return '<div class="pl-card"><div class="pl-pos" style="margin-top:0">' + esc(r.label) + '</div>' +
          '<div class="pl-def">' + esc(r.text) + '</div><p class="pl-note">' + esc(r.note) + '</p>' +
          '<div class="pl-row"><button class="pl-btn2 pl-copy" data-t="' + esc(r.text) + '">复制</button>' +
          '<button class="pl-btn2 pl-say" data-t="' + esc(r.text) + '">朗读</button></div></div>';
      }).join('');
      $$('.pl-copy', out).forEach(function (b) { b.onclick = function () { copyText(b.dataset.t, b); }; });
      $$('.pl-say', out).forEach(function (b) { b.onclick = function () { speak(b.dataset.t, /[\u4e00-\u9fff]/.test(b.dataset.t) ? 'zh-CN' : 'en-US'); }; });
    };
  }

  /* ---------- 画像页 ---------- */
  function renderProfile() {
    var p = buildProfile();
    var langRows = Object.keys(p.langs).sort(function (a, b) { return p.langs[b] - p.langs[a]; }).slice(0, 6)
      .map(function (k) { return esc(k) + '：' + p.langs[k] + ' 次'; }).join('；');
    body(
      '<p class="pl-note">只统计本机 localStorage 的真实记录（翻译历史、生词、查词缓存、挑战记录）' +
      (p.hasExternal ? '，已自动识别外部历史/生词数据。' : '；未发现外部历史/生词键，统计仅含本模块数据。') +
      '不编造等级、排名与「超过 xx% 用户」。</p>' +
      '<div class="pl-grid">' +
      '<div class="pl-stat"><b>' + p.streak + '</b><span>连续学习天数</span></div>' +
      '<div class="pl-stat"><b>' + p.activeDays + '</b><span>累计活跃天数</span></div>' +
      '<div class="pl-stat"><b>' + p.vocabCount + '</b><span>生词总数</span></div>' +
      '<div class="pl-stat"><b>' + p.mastered + '</b><span>已掌握生词</span></div>' +
      '<div class="pl-stat"><b>' + p.historyCount + '</b><span>翻译历史条数</span></div>' +
      '<div class="pl-stat"><b>' + p.cacheCount + '</b><span>缓存查词数</span></div></div>' +
      '<div class="pl-card"><div class="pl-pos" style="margin-top:0">词汇量（诚实口径）</div>' +
      '<p class="pl-def">本地记录中出现过的不同英文词：<b>' + p.seenWords + '</b> 个。</p>' +
      '<p class="pl-note">这只是「在你的历史/生词/缓存里出现过」的词数，不等于你的真实词汇量，也无法据此定 CEFR 等级（无标定题库，不自封等级）。</p></div>' +
      '<div class="pl-card"><div class="pl-pos" style="margin-top:0">薄弱项（基于真实记录）</div>' +
      p.weak.map(function (w) { return '<p class="pl-def">· ' + esc(w) + '</p>'; }).join('') + '</div>' +
      '<div class="pl-card"><div class="pl-pos" style="margin-top:0">常用语言方向</div>' +
      '<p class="pl-def">' + (langRows || '历史记录中未找到语言方向字段，暂无统计。') + '</p>' +
      '<p class="pl-note">挑战记录：' + p.challengeRounds + ' 轮 / ' + p.totalQ + ' 题' +
      (p.totalQ ? '，正确率 ' + Math.round(p.totalRight / p.totalQ * 100) + '%' : '') + '。</p></div>' +
      '<div class="pl-row"><button class="pl-btn" id="pl-prof-challenge">去做学习挑战</button>' +
      '<button class="pl-btn2" id="pl-prof-refresh">重新统计</button></div>');
    $('#pl-prof-challenge').onclick = function () { openPanel('challenge'); };
    $('#pl-prof-refresh').onclick = renderProfile;
  }

  /* ---------- 学习挑战页 ---------- */
  function challengePool() {
    var vocab = lsGet(KEYS.vocab, []).filter(function (i) { return !i.mastered && i.zh; })
      .map(function (i) { return { word: i.word, zh: i.zh, from: '生词本' }; });
    var rest = OFFLINE_LIST.map(function (o) { return { word: o.word, zh: o.zh, from: '内置词表' }; });
    return { vocab: vocab, rest: rest };
  }
  function dailyTasks() {
    var activity = lsGet(KEYS.activity, {})[todayKey()] || {};
    var tasksState = lsGet(KEYS.tasks, {})[todayKey()] || {};
    var challengeToday = lsGet(KEYS.challenge, []).filter(function (c) { return todayKey(new Date(c.at)) === todayKey(); });
    var spellQ = challengeToday.filter(function (c) { return c.mode === 'spelling'; })
      .reduce(function (s, c) { return s + c.total; }, 0);
    var listenQ = challengeToday.filter(function (c) { return c.mode === 'listening'; })
      .reduce(function (s, c) { return s + c.total; }, 0);
    return [
      { id: 'lookup', label: '查 3 个生词', done: Math.min(activity.lookup || 0, 3), goal: 3, auto: true },
      { id: 'spelling', label: '拼写挑战 5 题', done: Math.min(spellQ, 5), goal: 5, auto: true },
      { id: 'listening', label: '听力挑战 3 题', done: Math.min(listenQ, 3), goal: 3, auto: true },
      { id: 'review', label: '复习生词本（手动确认）', done: tasksState.review ? 1 : 0, goal: 1, auto: false },
      { id: 'writing', label: '用写作助手改 1 段文字', done: Math.min(activity.writing || 0, 1), goal: 1, auto: true }
    ];
  }
  function renderChallenge() {
    var tasks = dailyTasks();
    var doneCount = tasks.filter(function (t) { return t.done >= t.goal; }).length;
    var history = lsGet(KEYS.challenge, []).slice(-5).reverse();
    var el = body(
      '<p class="pl-note">每日任务进度由真实操作自动统计；拼写/听力为真实判分（拼写完全一致才算对，差 1 个字母会提示接近但判错）。题目优先来自你的未掌握生词，不足时用内置词表补齐。听力朗读依赖浏览器系统语音。</p>' +
      '<div class="pl-card"><div class="pl-pos" style="margin-top:0">今日任务（' + todayKey() + '，已完成 ' + doneCount + '/' + tasks.length + '）</div>' +
      tasks.map(function (t) {
        var ok = t.done >= t.goal;
        return '<div class="pl-task"><span>' + (ok ? '✅' : '⬜') + '</span><div style="flex:1">' + esc(t.label) +
          ' <span class="pl-note">' + t.done + '/' + t.goal + '</span></div>' +
          (t.auto ? '' : '<button class="pl-btn2" data-task="' + t.id + '">' + (ok ? '取消确认' : '我已复习') + '</button>') + '</div>';
      }).join('') + '</div>' +
      '<div class="pl-row"><button class="pl-btn" id="pl-ch-spell">开始拼写挑战（5 题）</button>' +
      '<button class="pl-btn" id="pl-ch-listen">开始听力挑战（5 题）</button></div>' +
      '<div id="pl-ch-out"></div>' +
      (history.length ? '<div class="pl-card"><div class="pl-pos" style="margin-top:0">最近挑战记录</div>' + history.map(function (c) {
        return '<p class="pl-def">' + fmtDate(c.at) + ' · ' + (c.mode === 'spelling' ? '拼写' : '听力') +
          '：' + c.right + '/' + c.total + ' 对' + (c.wrong && c.wrong.length ? '，错词：' + esc(c.wrong.join('、')) : '') + '</p>';
      }).join('') + '</div>' : ''));
    $$('[data-task]', el).forEach(function (b) { b.onclick = function () {
      var all = lsGet(KEYS.tasks, {}); var d = todayKey(); all[d] = all[d] || {};
      all[d][b.dataset.task] = !all[d][b.dataset.task]; lsSet(KEYS.tasks, all);
      if (all[d][b.dataset.task]) markActivity('review');
      renderChallenge();
    }; });
    $('#pl-ch-spell', el).onclick = function () { startChallenge('spelling'); };
    $('#pl-ch-listen', el).onclick = function () { startChallenge('listening'); };
  }
  function startChallenge(mode) {
    var pool = challengePool();
    var seed = todayKey() + mode + Date.now();
    var picked = seededShuffle(pool.vocab, seed).slice(0, 5);
    if (picked.length < 5) picked = picked.concat(seededShuffle(pool.rest, seed + 'x')
      .filter(function (o) { return !picked.some(function (p) { return p.word === o.word; }); }).slice(0, 5 - picked.length));
    // 听力含 2 句整句听写 + 3 个单词；拼写全为单词
    var questions = picked.map(function (p) { return { answer: p.word, clue: p.zh, from: p.from, kind: 'word' }; });
    if (mode === 'listening') {
      var sents = seededShuffle(DICT_SENTENCES, seed + 's').slice(0, 2);
      questions = questions.slice(0, 3).concat(sents.map(function (s) { return { answer: s, clue: '整句听写', from: '内置句子', kind: 'sentence' }; }));
      questions = seededShuffle(questions, seed + 'q');
    }
    state.challenge = { mode: mode, questions: questions, idx: 0, right: 0, wrong: [], results: [] };
    renderQuestion();
  }
  function renderQuestion(feedback) {
    var ch = state.challenge, out = $('#pl-ch-out'); if (!ch || !out) return;
    if (ch.idx >= ch.questions.length) {
      var record = { mode: ch.mode, total: ch.questions.length, right: ch.right, wrong: ch.wrong, at: Date.now() };
      var list = lsGet(KEYS.challenge, []); list.push(record); lsSet(KEYS.challenge, list.slice(-200));
      markActivity('challenge');
      out.innerHTML = '<div class="pl-card"><div class="pl-pos" style="margin-top:0">挑战完成</div>' +
        '<p class="pl-def">得分：<b>' + ch.right + ' / ' + ch.questions.length + '</b>（' + Math.round(ch.right / ch.questions.length * 100) + ' 分，真实判分）</p>' +
        ch.results.map(function (r) {
          return '<p class="pl-def">' + (r.ok ? '✅' : '❌') + ' ' + esc(r.answer) +
            (r.ok ? '' : ' <span class="pl-note">你写的是：' + esc(r.given || '（空）') + '</span>') + '</p>';
        }).join('') +
        '<div class="pl-row" style="margin-top:8px"><button class="pl-btn" id="pl-ch-again">再来一轮</button>' +
        (ch.wrong.length ? '<button class="pl-btn2" id="pl-ch-addwrong">错词加入生词本</button>' : '') +
        '<button class="pl-btn2" id="pl-ch-tasks">刷新今日任务</button></div></div>';
      $('#pl-ch-again', out).onclick = function () { startChallenge(ch.mode); };
      $('#pl-ch-tasks', out).onclick = renderChallenge;
      var addBtn = $('#pl-ch-addwrong', out);
      if (addBtn) addBtn.onclick = function () {
        ch.wrong.forEach(function (w) { if (/^[a-z'-]+$/i.test(w)) addVocab(w, (OFFLINE[w] || {}).zh || '', (OFFLINE[w] || {}).pos || ''); });
        addBtn.textContent = '已加入生词本 ✓'; addBtn.disabled = true;
      };
      state.challenge = null;
      return;
    }
    var q = ch.questions[ch.idx];
    var isListen = ch.mode === 'listening';
    out.innerHTML = '<div class="pl-card"><div class="pl-pos" style="margin-top:0">' +
      (isListen ? '听力挑战' : '拼写挑战') + ' · 第 ' + (ch.idx + 1) + '/' + ch.questions.length + ' 题（来源：' + esc(q.from) + '）</div>' +
      (feedback || '') +
      (isListen
        ? '<p class="pl-def">点播放，听写你听到的' + (q.kind === 'sentence' ? '英文句子' : '英文单词') + '：</p><div class="pl-row"><button class="pl-btn" id="pl-ch-play">▶ 播放</button><button class="pl-btn2" id="pl-ch-slow">慢速播放</button></div>'
        : '<p class="pl-def">中文释义：<span class="pl-zh">' + esc(q.clue) + '</span>，请拼写英文单词（首字母 ' + esc(q.answer.charAt(0)) + '，共 ' + q.answer.length + ' 个字母）：</p>') +
      '<div class="pl-row" style="margin-top:10px"><input class="pl-in" id="pl-ch-in" placeholder="在此输入答案" autocomplete="off" autocapitalize="off">' +
      '<button class="pl-btn" id="pl-ch-submit">提交</button><button class="pl-btn2" id="pl-ch-skip">不会，看答案</button></div></div>';
    var input = $('#pl-ch-in', out); input.focus();
    if (isListen) {
      $('#pl-ch-play', out).onclick = function () { speak(q.answer, 'en-US'); };
      $('#pl-ch-slow', out).onclick = function () {
        if (!('speechSynthesis' in window)) { alert('当前浏览器不支持系统语音朗读。'); return; }
        speechSynthesis.cancel(); var u = new SpeechSynthesisUtterance(q.answer); u.lang = 'en-US'; u.rate = 0.6; speechSynthesis.speak(u);
      };
      speak(q.answer, 'en-US');
    }
    function judge(given, skipped) {
      var norm = function (s) { return s.toLowerCase().replace(/[.,!?;:'"]/g, '').replace(/\s+/g, ' ').trim(); };
      var ok = !skipped && norm(given) === norm(q.answer);
      if (ok) ch.right++; else ch.wrong.push(q.answer);
      ch.results.push({ answer: q.answer, given: given, ok: ok });
      ch.idx++;
      var fb;
      if (ok) fb = '<p class="pl-ok">✅ 答对了：' + esc(q.answer) + '</p>';
      else if (skipped) fb = '<p class="pl-warn">正确答案：' + esc(q.answer) + (q.kind === 'word' ? '（' + esc(q.clue) + '）' : '') + '，已记入错词。</p>';
      else {
        var d = editDistance(norm(given), norm(q.answer));
        fb = '<p class="pl-err">❌ 答错了，正确答案：' + esc(q.answer) +
          (d === 1 ? '。只差 1 个字母，很接近，但按规则判错。' : '。') + '</p>';
      }
      renderQuestion(fb);
    }
    $('#pl-ch-submit', out).onclick = function () { judge(input.value.trim(), false); };
    input.onkeydown = function (e) { if (e.key === 'Enter') judge(input.value.trim(), false); };
    $('#pl-ch-skip', out).onclick = function () { judge('', true); };
  }

  /* ---------- 旅行模式页 ---------- */
  function renderTravel() {
    var dest = state.travelDest, info = TRAVEL[dest];
    var favs = lsGet(KEYS.favorites, []);
    var el = body(
      '<p class="pl-note">内置短语册（每地 10 句常用句），读音为近似提示、仅供参考；朗读用浏览器系统语音，音色/可用性随设备而异。不是实时翻译，超出短语册的句子请用主翻译功能。</p>' +
      '<div class="pl-row"><select class="pl-sel" id="pl-travel-sel">' + Object.keys(TRAVEL).map(function (d) {
        return '<option' + (d === dest ? ' selected' : '') + '>' + esc(d) + '</option>';
      }).join('') + '</select></div>' +
      info.phrases.map(function (p, i) {
        var fav = favs.some(function (f) { return f.dest === dest && f.local === p[1]; });
        return '<div class="pl-card"><div class="pl-def" style="font-size:17px">' + esc(p[1]) + '</div>' +
          '<p class="pl-note">' + esc(p[0]) + (p[2] ? ' · 读音提示：' + esc(p[2]) : '') + '</p>' +
          '<div class="pl-row"><button class="pl-btn2" data-say="' + i + '">▶ 朗读</button>' +
          '<button class="pl-btn2" data-copy="' + i + '">复制</button>' +
          '<button class="pl-btn2" data-fav="' + i + '">' + (fav ? '★ 已收藏' : '☆ 收藏') + '</button></div></div>';
      }).join('') +
      (favs.length ? '<div class="pl-card"><div class="pl-pos" style="margin-top:0">我的收藏短语（' + favs.length + '）</div>' + favs.map(function (f, i) {
        return '<div class="pl-task"><div style="flex:1"><div>' + esc(f.local) + '</div><span class="pl-note">' + esc(f.dest) + ' · ' + esc(f.zh) + '</span></div>' +
          '<button class="pl-btn-danger" data-fav-del="' + i + '">删除</button></div>';
      }).join('') + '</div>' : ''));
    $('#pl-travel-sel', el).onchange = function () { state.travelDest = this.value; markActivity('travel'); renderTravel(); };
    $$('[data-say]', el).forEach(function (b) { b.onclick = function () { speak(info.phrases[Number(b.dataset.say)][1].replace(/ครับ\/ค่ะ/g, 'ครับ'), info.lang); }; });
    $$('[data-copy]', el).forEach(function (b) { b.onclick = function () { copyText(info.phrases[Number(b.dataset.copy)][1], b); }; });
    $$('[data-fav]', el).forEach(function (b) { b.onclick = function () {
      var p = info.phrases[Number(b.dataset.fav)], list = lsGet(KEYS.favorites, []);
      var idx = -1; list.forEach(function (f, i) { if (f.dest === dest && f.local === p[1]) idx = i; });
      if (idx >= 0) list.splice(idx, 1); else list.unshift({ dest: dest, zh: p[0], local: p[1], at: Date.now() });
      lsSet(KEYS.favorites, list); renderTravel();
    }; });
    $$('[data-fav-del]', el).forEach(function (b) { b.onclick = function () {
      var list = lsGet(KEYS.favorites, []); list.splice(Number(b.dataset.favDel), 1); lsSet(KEYS.favorites, list); renderTravel();
    }; });
  }

  /* ---------- 离线词典页 ---------- */
  function renderOffline() {
    var cache = lsGet(KEYS.cache, {});
    var el = body(
      '<p class="pl-note"><b>离线范围（如实标注）：</b>内置常用词表 ' + OFFLINE_LIST.length + ' 词（仅中文速查）+ 本机缓存的查词结果 ' +
      Object.keys(cache).length + ' 条（含音标/释义/例句）。这不是完整离线词典，也不能离线翻译句子；未缓存过的生僻词断网查不到。</p>' +
      '<div class="pl-row"><input class="pl-in" id="pl-off-in" placeholder="输入英文或中文，如 apple / 苹果" autocomplete="off">' +
      '<button class="pl-btn" id="pl-off-go">离线查</button></div><div id="pl-off-out"></div>' +
      '<div class="pl-card"><div class="pl-pos" style="margin-top:0">内置词表速览（点词查看）</div><p>' +
      seededShuffle(OFFLINE_LIST, todayKey()).slice(0, 24).map(function (o) {
        return '<span class="pl-chip pl-off-chip" data-w="' + esc(o.word) + '">' + esc(o.word) + '</span>';
      }).join('') + '</p><p class="pl-note">每日随机展示 24 个，完整 ' + OFFLINE_LIST.length + ' 词均可搜索。</p></div>');
    var input = $('#pl-off-in', el);
    function go() {
      var q = input.value.trim().toLowerCase(), out = $('#pl-off-out', el);
      if (!q) { out.innerHTML = '<p class="pl-err">请先输入要查的词。</p>'; return; }
      markActivity('offline');
      var hits = [];
      if (cache[q]) hits.push({ type: 'cache', r: cache[q] });
      if (OFFLINE[q]) hits.push({ type: 'builtin', o: OFFLINE[q] });
      if (!hits.length) { // 模糊：前缀/中文包含，最多 12 条
        OFFLINE_LIST.forEach(function (o) {
          if (hits.length < 12 && (o.word.indexOf(q) === 0 || o.zh.indexOf(q) >= 0)) hits.push({ type: 'builtin', o: o });
        });
        Object.keys(cache).forEach(function (w) {
          if (hits.length < 12 && w.indexOf(q) === 0 && w !== q) hits.push({ type: 'cache', r: cache[w] });
        });
      }
      if (!hits.length) {
        out.innerHTML = '<p class="pl-err">离线数据中没有「' + esc(q) + '」。联网时在「词典」页查一次，就会自动缓存供离线查看。</p>';
        return;
      }
      out.innerHTML = hits.map(function (h) {
        if (h.type === 'builtin') return '<div class="pl-card"><span class="pl-word" style="font-size:20px">' + esc(h.o.word) +
          '</span> <span class="pl-pos">' + esc(h.o.pos) + '</span><p class="pl-def pl-zh">' + esc(h.o.zh) +
          '</p><p class="pl-note">来源：内置离线词表</p><div class="pl-row"><button class="pl-btn2 pl-off-say" data-w="' + esc(h.o.word) + '">▶ 朗读</button>' +
          '<button class="pl-btn2 pl-off-add" data-w="' + esc(h.o.word) + '" data-zh="' + esc(h.o.zh) + '">＋ 加入生词本</button></div></div>';
        return dictResultHTML(h.r, null, true);
      }).join('');
      $$('.pl-off-say', out).forEach(function (b) { b.onclick = function () { speak(b.dataset.w, 'en-US'); }; });
      $$('.pl-off-add', out).forEach(function (b) { b.onclick = function () { addVocab(b.dataset.w, b.dataset.zh, ''); b.textContent = '已加入 ✓'; }; });
      // 缓存卡片的按钮（可能有多张，逐张绑定朗读/生词）
      $$('#pl-play-tts', out).forEach(function (b) { b.onclick = function () { speak(q, 'en-US'); }; });
    }
    $('#pl-off-go', el).onclick = go;
    input.onkeydown = function (e) { if (e.key === 'Enter') go(); };
    $$('.pl-off-chip', el).forEach(function (c) { c.onclick = function () { input.value = c.dataset.w; go(); }; });
  }

  /* ---------- 数据管理页 ---------- */
  function dataCategories() {
    var cats = [
      { id: 'vocab', label: '生词本（本模块）', key: KEYS.vocab },
      { id: 'cache', label: '查词缓存（本模块）', key: KEYS.cache },
      { id: 'challenge', label: '挑战记录（本模块）', key: KEYS.challenge },
      { id: 'drafts', label: '写作草稿（本模块）', key: KEYS.drafts },
      { id: 'favorites', label: '旅行收藏（本模块）', key: KEYS.favorites },
      { id: 'activity', label: '学习活跃记录（本模块）', key: KEYS.activity },
      { id: 'tasks', label: '每日任务状态（本模块）', key: KEYS.tasks }
    ];
    scanLocalStorage().forEach(function (e) {
      if (e.key.indexOf(NS) === 0) return;
      cats.push({ id: 'ext:' + e.key, label: e.cat + '：' + e.key, key: e.key, external: true });
    });
    return cats.map(function (c) {
      var raw = null; try { raw = localStorage.getItem(c.key); } catch (e) { /* 忽略 */ }
      c.bytes = raw ? raw.length * 2 : 0;
      c.value = raw == null ? null : lsGet(c.key, raw);
      c.count = countItems(c.value);
      c.exists = raw != null;
      return c;
    });
  }
  function renderData() {
    var cats = dataCategories();
    var el = body(
      '<p class="pl-note">按类别查看 / 导出 / 删除本机 localStorage 数据。删除不可恢复，请先导出备份；外部类别（翻译站原有数据）删除前请确认那是你要清的键。</p>' +
      cats.map(function (c, i) {
        return '<div class="pl-card"><div class="pl-row"><div style="flex:1"><b>' + esc(c.label) + '</b>' +
          '<div class="pl-note">键：' + esc(c.key) + ' · ' + (c.exists ? c.count + ' 条 · 约 ' + (c.bytes / 1024).toFixed(1) + ' KB' : '暂无数据') + '</div></div>' +
          '<button class="pl-btn2" data-view="' + i + '"' + (c.exists ? '' : ' disabled') + '>查看</button>' +
          '<button class="pl-btn2" data-export="' + i + '"' + (c.exists ? '' : ' disabled') + '>导出</button>' +
          '<button class="pl-btn-danger" data-del="' + i + '"' + (c.exists ? '' : ' disabled') + '>删除</button></div>' +
          '<div id="pl-data-view-' + i + '"></div></div>';
      }).join('') +
      '<div class="pl-row"><button class="pl-btn" id="pl-data-export-all">导出本模块全部数据（JSON）</button></div>');
    $$('[data-view]', el).forEach(function (b) { b.onclick = function () {
      var c = cats[Number(b.dataset.view)], slot = $('#pl-data-view-' + b.dataset.view, el);
      if (slot.innerHTML) { slot.innerHTML = ''; return; }
      var text = JSON.stringify(c.value, null, 2);
      var truncated = text.length > 6000;
      slot.innerHTML = '<div class="pl-pre" style="margin-top:8px">' + esc(truncated ? text.slice(0, 6000) : text) + '</div>' +
        (truncated ? '<p class="pl-note">内容较长，仅预览前 6000 字符；完整内容请点「导出」。</p>' : '');
    }; });
    $$('[data-export]', el).forEach(function (b) { b.onclick = function () {
      var c = cats[Number(b.dataset.export)];
      download('pro-learn-' + c.id.replace(/[^a-z0-9]+/gi, '-') + '-' + todayKey() + '.json',
        JSON.stringify({ category: c.label, key: c.key, exportedAt: new Date().toISOString(), data: c.value }, null, 2));
    }; });
    $$('[data-del]', el).forEach(function (b) { b.onclick = function () {
      var c = cats[Number(b.dataset.del)];
      if (!confirm('确定删除「' + c.label + '」的全部数据（' + c.count + ' 条）？此操作不可恢复。')) return;
      try { localStorage.removeItem(c.key); } catch (e) { alert('删除失败：' + e.message); return; }
      renderData();
    }; });
    $('#pl-data-export-all', el).onclick = function () {
      var all = { exportedAt: new Date().toISOString(), module: 'pro-learn' };
      Object.keys(KEYS).forEach(function (k) { all[k] = lsGet(KEYS[k], null); });
      download('pro-learn-all-' + todayKey() + '.json', JSON.stringify(all, null, 2));
    };
  }

  /* ================= 对外接口与自启动 ================= */
  window.ProLearn = {
    __installed: true,
    open: openPanel, close: closePanel,
    lookup: function (word) { openPanel('dict'); renderDict(String(word || '').toLowerCase()); },
    addVocab: addVocab,
    correct: correctText, rewrite: rewrite, multiExpress: multiExpress,
    profile: buildProfile,
    offlineCount: OFFLINE_LIST.length
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', buildUI);
  else buildUI();
})();
