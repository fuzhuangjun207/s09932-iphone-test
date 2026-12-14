/* AI 全场景智能翻译 Pro — 第一批静态可实现功能模块
   多引擎对比 / 反向验证 / 情境多版本(规则) / 双人面对面 / 字幕导出 /
   单词间隔复习+记忆卡+测试 / 紧急与旅行短句 / 规则写作纠错 /
   SRT导入翻译 / 会议记录(浏览器识别+规则摘要) / 数据搜索导出
   LLM 功能真接入免费通道/自带Key，限流明确提示。 */
(function () {
  "use strict";
  var PREFIX = "ai-translation-static-v1:";
  function load(k, fb) { try { var v = localStorage.getItem(PREFIX + k); return v ? JSON.parse(v) : fb; } catch (e) { return fb; } }
  function save(k, v) { try { localStorage.setItem(PREFIX + k, JSON.stringify(v)); } catch (e) {} }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  var LANGS = [["zh", "中文"], ["en", "英语"], ["ja", "日语"], ["ko", "韩语"], ["fr", "法语"], ["de", "德语"], ["es", "西班牙语"], ["ru", "俄语"], ["pt", "葡萄牙语"], ["it", "意大利语"], ["ar", "阿拉伯语"], ["th", "泰语"], ["vi", "越南语"]];
  function langOpts(sel) { return LANGS.map(function (l) { return '<option value="' + l[0] + '"' + (l[0] === sel ? " selected" : "") + ">" + l[1] + "</option>"; }).join(""); }
  function mmLang(l) { return l === "zh" ? "zh-CN" : l; }

  /* ---------- 翻译引擎（真实接口，标注来源，失败如实显示） ---------- */
  async function engGoogle(text, from, to) {
    var u = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=" + (from === "auto" ? "auto" : mmLang(from)) + "&tl=" + mmLang(to) + "&dt=t&q=" + encodeURIComponent(text);
    var r = await fetch(u); if (!r.ok) throw new Error("HTTP " + r.status);
    var j = await r.json();
    return { text: (j[0] || []).map(function (s) { return s[0] || ""; }).join(""), detected: j[2] || from };
  }
  async function engMyMemory(text, from, to) {
    var f = from === "auto" ? "en" : mmLang(from);
    var u = "https://api.mymemory.translated.net/get?q=" + encodeURIComponent(text.slice(0, 480)) + "&langpair=" + f + "|" + mmLang(to);
    var r = await fetch(u); if (!r.ok) throw new Error("HTTP " + r.status);
    var j = await r.json(); var t = j.responseData && j.responseData.translatedText;
    if (!t || /MYMEMORY WARNING|QUERY LENGTH LIMIT/.test(t)) throw new Error("免费额度已用完或文本过长");
    return { text: t, detected: from };
  }
  var ENGINES = [
    { id: "google", name: "Google 翻译（gtx 公开端点）", fn: engGoogle },
    { id: "mymemory", name: "MyMemory（免费 API）", fn: engMyMemory },
  ];
  async function translateAny(text, from, to) {
    var lastErr;
    for (var i = 0; i < ENGINES.length; i++) {
      try { var r = await ENGINES[i].fn(text, from, to); if (r.text) return r; } catch (e) { lastErr = e; }
    }
    throw lastErr || new Error("翻译失败");
  }


  /* LLM 真接入：复用 AI助手设置 proai.settings.v1，免费 Pollinations / 自带Key */
  async function llmChat(prompt){
    var s={}; try{s=JSON.parse(localStorage.getItem('proai.settings.v1')||'{}')}catch(e){}
    var free=!s.provider||s.provider==='free';
    if(free&&s.freeEnabled===false) throw new Error('免费通道已关闭，请在 AI助手设置开启或填写自带 Key');
    var url=free?'https://text.pollinations.ai/openai':(String(s.baseURL||'').replace(/\/+$/,'')+(/\/chat\/completions$/.test(s.baseURL||'')?'':'/chat/completions'));
    if(!free&&(!s.apiKey||!s.baseURL||!s.model)) throw new Error('自带 Key 未配置完整，请在 AI助手设置补全，或切回免费通道');
    var headers={'Content-Type':'application/json'}; if(!free)headers.Authorization='Bearer '+s.apiKey;
    var last;
    for(var i=0;i<3;i++){
      try{
        var r=await fetch(url,{method:'POST',headers:headers,body:JSON.stringify({model:free?'openai':s.model,temperature:0.7,messages:[{role:'user',content:prompt}]})});
        var t=await r.text(); var j=null; try{j=JSON.parse(t)}catch(e){}
        if(!r.ok){var er=new Error('HTTP '+r.status);er.status=r.status;throw er}
        var c=j&&j.choices&&j.choices[0]&&j.choices[0].message&&j.choices[0].message.content;
        if(!c)throw new Error('LLM返回空内容');
        return {text:c.trim(),channel:free?'免费通道 Pollinations（可能限流）':'自带 Key'};
      }catch(e){last=e; if((e.status===402||e.status===429||e.status>=500)&&i<2){await new Promise(function(r){setTimeout(r,3000*(i+1))});continue} break}
    }
    if(last&&(last.status===402||last.status===429)) throw new Error('免费通道当前限流（HTTP '+last.status+'），请稍后再试或填写自带 Key 获得稳定通道');
    throw last||new Error('LLM调用失败');
  }
  /* ---------- 朗读：优先统一 TTSManager，否则百度直链/系统语音 ---------- */
  function speak(text, lang) {
    if (!text) return;
    if (window.TTSManager && window.TTSManager.speak) { try { window.TTSManager.speak(text, lang); return; } catch (e) {} }
    var BAIDU = { zh: "zh", en: "en", ja: "jp", ko: "kor" };
    if (BAIDU[lang]) {
      var a = new Audio(); a.referrerPolicy = "no-referrer";
      a.src = "https://fanyi.baidu.com/gettts?lan=" + BAIDU[lang] + "&text=" + encodeURIComponent(text.slice(0, 200)) + "&spd=3&source=web";
      a.play().catch(function () { sysSpeak(text, lang); });
    } else sysSpeak(text, lang);
  }
  function sysSpeak(text, lang) {
    try { var u = new SpeechSynthesisUtterance(text); u.lang = mmLang(lang); speechSynthesis.cancel(); speechSynthesis.speak(u); } catch (e) {}
  }

  /* ---------- 规则情境/语气改写（无 LLM，如实标注） ---------- */
  function toneVariants(src, translated, to) {
    var out = [{ label: "直译（引擎译文）", text: translated }];
    if (to === "en") {
      var polite = translated.replace(/^I want\b/i, "I would like").replace(/^Give me\b/i, "Could you please give me").replace(/^I need\b/i, "I would appreciate");
      if (polite !== translated) out.push({ label: "更礼貌（规则改写）", text: polite });
      var casual = translated.replace(/\bI would like to\b/gi, "I'd like to").replace(/\bI am\b/g, "I'm").replace(/\bdo not\b/gi, "don't").replace(/\bcannot\b/gi, "can't");
      if (casual !== translated) out.push({ label: "更口语（规则改写）", text: casual });
      var formal = translated.replace(/\bI'm\b/g, "I am").replace(/\bdon't\b/gi, "do not").replace(/\bcan't\b/gi, "cannot").replace(/\bthanks\b/gi, "thank you");
      if (formal !== translated) out.push({ label: "更正式（规则改写）", text: formal });
    }
    if (to === "zh") {
      var p2 = translated.replace(/^我要/, "我想").replace(/^给我/, "麻烦给我");
      if (p2 !== translated) out.push({ label: "更委婉（规则改写）", text: p2 });
    }
    
    return out;
  }
  /* 规则写作纠错（英文常见错误 + 中文标点） */
  function ruleCheck(text) {
    var issues = [], fixed = text;
    var rules = [
      [/\bi\b/g, "I", "英文代词 I 应大写"], [/\s{2,}/g, " ", "多余空格"],
      [/([a-z])\s+([,.!?;:])/g, "$1$2", "标点前多余空格"],
      [/\bteh\b/gi, "the", "拼写 teh→the"], [/\brecieve\b/gi, "receive", "拼写 recieve→receive"],
      [/\badress\b/gi, "address", "拼写 adress→address"], [/\bwich\b/gi, "which", "拼写 wich→which"],
      [/，。/g, "。", "重复标点"], [/,,/g, ",", "重复逗号"],
    ];
    rules.forEach(function (r) { if (r[0].test(fixed)) { issues.push(r[2]); fixed = fixed.replace(r[0], r[1]); } });
    if (/^[a-z]/.test(fixed)) { issues.push("句首应大写"); fixed = fixed[0].toUpperCase() + fixed.slice(1); }
    return { fixed: fixed, issues: issues };
  }

  /* ---------- 短句库（中文原文，译文由引擎实时翻译+朗读） ---------- */
  var PHRASES = {
    "紧急沟通": ["请帮帮我", "请叫救护车", "我需要医生", "我迷路了", "请报警", "我过敏了，不能吃这个", "我的护照丢了", "请带我去医院", "我听不懂，请写下来", "请联系我的家人"],
    "旅行常用": ["你好，谢谢", "这个多少钱？", "洗手间在哪里？", "请给我菜单", "我要结账", "去机场怎么走？", "请在这里停车", "可以刷卡吗？", "我预订了房间", "请说慢一点", "这个好吃吗？", "附近有地铁站吗？"],
    "商务沟通": ["很高兴见到您", "我们先确认一下价格", "请发一份报价单", "交货时间是多久？", "我们需要签合同", "请稍等，我确认一下", "这个方案可以接受", "后续邮件联系"],
  };

  /* ---------- UI ---------- */
  var css = "#proBtn{display:none!important;position:fixed;right:14px;bottom:96px;z-index:9998;background:linear-gradient(135deg,#38bdf8,#818cf8);color:#fff;border:0;border-radius:999px;padding:10px 16px;font-weight:700;box-shadow:0 6px 20px rgba(0,0,0,.35);font-size:15px}" +
    "#proPanel{position:fixed;inset:0;z-index:9999;background:var(--bg,#e8f2f8);color:var(--text,#14304a);overflow:auto;padding:16px 16px 40px;font-family:-apple-system,sans-serif}" +
    "#proPanel h2{margin:4px 0 10px;font-size:22px}#proPanel .tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}" +
    "#proPanel .tab{background:var(--surface-alt,#d8eaf4);color:var(--text,#14304a);border:0;border-radius:999px;padding:8px 14px;font-size:15px}" +
    "#proPanel .tab.on{background:var(--accent,#1f6fae);color:var(--on-accent,#fff);font-weight:700}" +
    "#proPanel textarea,#proPanel input,#proPanel select{background:var(--surface,#fbfdfe);color:var(--text,#14304a);border:1px solid var(--border,#3d7ca82e);border-radius:12px;padding:10px;font-size:16px;width:100%;box-sizing:border-box}" +
    "#proPanel .row{display:flex;gap:8px;align-items:center;margin:8px 0}#proPanel .row>*{flex:1}" +
    "#proPanel button.act{background:var(--accent,#1f6fae);color:var(--on-accent,#fff);border:0;border-radius:12px;padding:11px;font-weight:700;font-size:16px;width:100%}" +
    "#proPanel button.ghost{background:var(--surface-alt,#d8eaf4);color:var(--text,#14304a);border:0;border-radius:12px;padding:10px;font-size:15px}" +
    "#proPanel .card{background:var(--surface,#fbfdfe);border:1px solid var(--border,#3d7ca82e);border-radius:16px;padding:14px;margin:10px 0}#proPanel .card b{color:var(--accent,#1f6fae)}" +
    "#proPanel .muted{color:var(--dim,#41617e);font-size:13px}#proPanel .big{font-size:20px;line-height:1.5;white-space:pre-wrap}" +
    "#proPanel .phrase{display:flex;justify-content:space-between;gap:8px;background:var(--surface,#fbfdfe);border:1px solid var(--border,#3d7ca82e);border-radius:12px;padding:12px;margin:8px 0;align-items:center}" +
    "#proClose{float:right;background:var(--surface-alt,#d8eaf4);color:var(--text,#14304a);border:0;border-radius:999px;width:36px;height:36px;font-size:18px}" +
    ".faceHalf{min-height:38vh;display:flex;flex-direction:column;gap:8px;justify-content:center}.faceHalf.flip{transform:rotate(180deg)}";
  var style = document.createElement("style"); style.textContent = css; document.head.appendChild(style);
  var btn = document.createElement("button"); btn.id = "proBtn"; btn.textContent = "Pro 功能";
  document.body.appendChild(btn);
  var panel = null;
  btn.onclick = function () { if (panel) { panel.remove(); panel = null; } else openPanel(); };

  function download(name, content, type) {
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([content], { type: type || "text/plain;charset=utf-8" }));
    a.download = name; a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
  }

  function openPanel(tab) {
    tab = tab || "多引擎";
    panel = document.createElement("div"); panel.id = "proPanel";
    panel.innerHTML = '<button id="proClose">×</button><h2>AI 翻译 Pro</h2>' +
      '<div class="tabs">' + ["多引擎", "面对面", "学习复习", "短句", "工具"].map(function (t) {
        return '<button class="tab' + (t === tab ? " on" : "") + '" data-t="' + t + '">' + t + "</button>";
      }).join("") + '</div><div id="proBody"></div>' +
      '<p class="muted">AI 情境优化/深度润色/会议摘要走免费 LLM 通道或自带 Key，限流时会明确提示。</p>';
    document.body.appendChild(panel);
    panel.querySelector("#proClose").onclick = function () { panel.remove(); panel = null; };
    var body = panel.querySelector("#proBody");
    panel.querySelectorAll(".tab").forEach(function (t) {
      t.onclick = function () {
        panel.querySelectorAll(".tab").forEach(function (x) { x.classList.remove("on"); });
        t.classList.add("on"); render(t.dataset.t, body); panel.scrollTop = 0; /* v67 切页回顶部,不跳屏 */
      };
    });
    render(tab, body);
  }
  /* v70: 快捷场景直达指定 tab,不经更多菜单、不先闪多引擎页 */
  window.__openProTab = function (tab) {
    if (!panel) { openPanel(tab); return; }
    var t = panel.querySelector('.tab[data-t="' + tab + '"]');
    if (t && !t.classList.contains("on")) t.click();
  };

  function render(tab, body) {
    if (tab === "多引擎") return renderEngines(body);
    if (tab === "面对面") return renderFace(body);
    if (tab === "学习复习") return renderLearn(body);
    if (tab === "短句") return renderPhrases(body);
    return renderTools(body);
  }

  /* --- 多引擎对比 + 反向验证 + 情境多版本 --- */
  function renderEngines(body) {
    body.innerHTML =
      '<div class="row"><select id="pf"><option value="auto">自动检测</option>' + langOpts("zh") + '</select><span style="flex:0">→</span><select id="pt">' + langOpts("en") + "</select></div>" +
      '<textarea id="pin" rows="3" placeholder="输入要翻译的内容"></textarea>' +
      '<div class="row"><button class="act" id="pgo">多引擎对比翻译</button></div><div id="pout"></div>';
    body.querySelector("#pgo").onclick = async function () {
      var text = body.querySelector("#pin").value.trim(); if (!text) return;
      var from = body.querySelector("#pf").value, to = body.querySelector("#pt").value;
      var out = body.querySelector("#pout"); out.innerHTML = '<p class="muted">翻译中…</p>';
      var results = await Promise.all(ENGINES.map(async function (e) {
        try { var r = await e.fn(text, from, to); return { name: e.name, text: r.text, detected: r.detected }; }
        catch (err) { return { name: e.name, error: err.message }; }
      }));
      var ok = results.filter(function (r) { return r.text; });
      var html = results.map(function (r) {
        return '<div class="card"><b>' + esc(r.name) + "</b>" +
          (r.text ? '<div class="big">' + esc(r.text) + '</div><div class="row"><button class="ghost" data-speak="' + esc(r.text) + '">🔊 朗读</button><button class="ghost" data-copy="' + esc(r.text) + '">复制</button></div>'
                  : '<div class="muted">失败：' + esc(r.error) + "（自动切换其他引擎）</div>") + "</div>";
      }).join("");
      if (ok.length > 1) {
        var same = ok.every(function (r) { return r.text === ok[0].text; });
        html += '<div class="card"><b>差异分析</b><div>' + (same ? "各引擎译文一致，可信度高。" : "各引擎译文有差异，建议结合反向验证选择。") + "</div></div>";
      }
      if (ok.length) {
        html += '<div class="card"><b>AI 情境优化</b><div class="row"><select id="ctxScene"><option>商务</option><option>日常</option><option>恋爱</option><option>学术</option><option>正式</option><option>口语</option></select><button class="ghost" id="ctxGo">AI优化</button></div><div id="ctxOut" class="muted">点 AI优化，按所选情境改写译文（免费通道/自带Key）</div></div>';
        html += '<div class="card"><b>情境多版本</b>' + toneVariants(text, ok[0].text, to).map(function (v) {
          return "<div><span class='muted'>" + esc(v.label) + "</span><div class='big'>" + esc(v.text) + "</div></div>";
        }).join("") + "</div>";
        html += '<div class="row"><button class="ghost" id="prev">反向验证（译回原文语言）</button></div><div id="prevOut"></div>';
      }
      out.innerHTML = html;
      var ctxGo=out.querySelector('#ctxGo');
      if(ctxGo)ctxGo.onclick=async function(){var o=out.querySelector('#ctxOut');o.textContent='AI优化中…';try{var scene=out.querySelector('#ctxScene').value;var r=await llmChat('把下面译文按「'+scene+'」情境自然优化，保持原意，只输出优化后译文。原文：'+text+'\n译文：'+ok[0].text);o.innerHTML='<div class="big">'+esc(r.text)+'</div><div class="muted">通道：'+esc(r.channel)+'</div>'}catch(e){o.textContent='AI优化失败：'+e.message}};
      out.querySelectorAll("[data-speak]").forEach(function (b) { b.onclick = function () { speak(b.dataset.speak, to); }; });
      out.querySelectorAll("[data-copy]").forEach(function (b) { b.onclick = function () { navigator.clipboard && navigator.clipboard.writeText(b.dataset.copy); b.textContent = "已复制"; }; });
      var rev = out.querySelector("#prev");
      if (rev) rev.onclick = async function () {
        var srcLang = from === "auto" ? (ok[0].detected || "zh") : from;
        rev.textContent = "验证中…";
        try {
          var back = await translateAny(ok[0].text, to, srcLang === "zh-CN" ? "zh" : srcLang);
          out.querySelector("#prevOut").innerHTML = '<div class="card"><b>反向译文</b><div class="big">' + esc(back.text) + '</div><div class="muted">与原文对比，意思接近说明译文可靠。</div></div>';
        } catch (e) { out.querySelector("#prevOut").innerHTML = '<p class="muted">反向验证失败：' + esc(e.message) + "</p>"; }
        rev.textContent = "反向验证（译回原文语言）";
      };
    };
  }

  /* --- 双人面对面分屏 --- */
  function renderFace(body) {
    function half(id, lang, flip) {
      return '<div class="faceHalf' + (flip ? " flip" : "") + '"><select id="' + id + 'Lang">' + langOpts(lang) + '</select>' +
        '<div class="big" id="' + id + 'Out">译文显示在这里</div>' +
        '<textarea id="' + id + 'In" rows="2" placeholder="打字或点语音"></textarea>' +
        '<div class="row"><button class="ghost" id="' + id + 'Voice">🎤 语音</button><button class="act" id="' + id + 'Go">翻译给对方</button></div></div>';
    }
    body.innerHTML = half("fa", "en", false) + '<div id="faceBarSlot" style="min-height:44px"></div>' + half("fb", "zh", false) + '<div id="faceHist"></div>';
    function wire(me, other) {
      body.querySelector("#" + me + "Go").onclick = async function () {
        var text = body.querySelector("#" + me + "In").value.trim(); if (!text) return;
        var from = body.querySelector("#" + me + "Lang").value, to = body.querySelector("#" + other + "Lang").value;
        try {
          var r = await translateAny(text, from, to);
          body.querySelector("#" + other + "Out").textContent = r.text;
          speak(r.text, to);
          var h = load("faceHistory", []); h.unshift({ from: from, to: to, src: text, dst: r.text, at: new Date().toISOString() }); save("faceHistory", h.slice(0, 100));
        } catch (e) { body.querySelector("#" + other + "Out").textContent = "翻译失败：" + e.message; }
      };
      body.querySelector("#" + me + "Voice").onclick = function () {
        var R = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!R) { alert("此浏览器不支持语音识别，请打字或用 Chrome/Safari"); return; }
        var rec = new R(); rec.lang = mmLang(body.querySelector("#" + me + "Lang").value);
        rec.onresult = function (e) { body.querySelector("#" + me + "In").value = e.results[0][0].transcript; body.querySelector("#" + me + "Go").click(); };
        rec.onerror = function () { alert("语音识别失败，请重试"); };
        rec.start();
      };
    }
    wire("fa", "fb"); wire("fb", "fa");
  }

  /* --- 单词间隔复习 / 记忆卡 / 测试 --- */
  function renderLearn(body) {
    var vocab = load("vocab", []);
    var srs = load("srs", {});
    var nowMs = Date.now();
    var due = vocab.filter(function (v) { var s = srs[v.id]; return !s || s.due <= nowMs; });
    body.innerHTML = '<p>生词本共 ' + vocab.length + " 个，今日待复习 " + due.length + ' 个（间隔重复：答对延长间隔，答错重置）。</p>' +
      '<div id="cardBox"></div>' +
      '<div class="row"><button class="ghost" id="quizBtn">单词测试（四选一）</button></div><div id="quizBox"></div>';
    var idx = 0;
    function showCard() {
      var box = body.querySelector("#cardBox");
      if (!vocab.length) { box.innerHTML = '<p class="muted">生词本为空，先在翻译/查词里添加生词。</p>'; return; }
      if (idx >= due.length) { box.innerHTML = '<div class="card">🎉 今日复习完成</div>'; return; }
      var v = due[idx];
      box.innerHTML = '<div class="card"><div class="big">' + esc(v.word) + '</div><div class="muted">' + esc(v.phonetic || "") + '</div>' +
        '<div id="ans" style="display:none"><div class="big">' + esc(v.meaning || v.translation || "") + "</div><div>" + esc(v.example || "") + "</div></div>" +
        '<div class="row"><button class="ghost" id="flip">看答案</button><button class="ghost" id="say">🔊 发音</button></div>' +
        '<div class="row"><button class="ghost" id="know">认识</button><button class="ghost" id="forget">不认识</button></div></div>';
      box.querySelector("#flip").onclick = function () { box.querySelector("#ans").style.display = "block"; };
      box.querySelector("#say").onclick = function () { speak(v.word, v.lang || "en"); };
      function grade(ok) {
        var s = srs[v.id] || { level: 0 };
        s.level = ok ? Math.min(6, s.level + 1) : 0;
        var days = [0, 1, 2, 4, 7, 15, 30][s.level];
        s.due = Date.now() + days * 86400000; srs[v.id] = s; save("srs", srs);
        idx++; showCard();
      }
      box.querySelector("#know").onclick = function () { grade(true); };
      box.querySelector("#forget").onclick = function () { grade(false); };
    }
    showCard();
    body.querySelector("#quizBtn").onclick = function () {
      var box = body.querySelector("#quizBox");
      if (vocab.length < 4) { box.innerHTML = '<p class="muted">生词少于 4 个，无法出四选一测试。</p>'; return; }
      var v = vocab[Math.floor(Math.random() * vocab.length)];
      var opts = [v]; while (opts.length < 4) { var c = vocab[Math.floor(Math.random() * vocab.length)]; if (opts.indexOf(c) < 0) opts.push(c); }
      opts.sort(function () { return Math.random() - 0.5; });
      box.innerHTML = '<div class="card"><b>「' + esc(v.word) + '」的意思是？</b>' + opts.map(function (o) {
        return '<div class="row"><button class="ghost" data-ok="' + (o === v ? "1" : "0") + '">' + esc(o.meaning || o.translation || o.word) + "</button></div>";
      }).join("") + '<div id="quizRes"></div></div>';
      box.querySelectorAll("[data-ok]").forEach(function (b) {
        b.onclick = function () { box.querySelector("#quizRes").textContent = b.dataset.ok === "1" ? "✅ 答对了" : "❌ 答错了，正确答案：" + (v.meaning || v.translation || ""); };
      });
    };
  }

  /* --- 紧急/旅行/商务短句 --- */
  function renderPhrases(body) {
    body.innerHTML = '<div class="row"><span style="flex:0">译成</span><select id="phLang">' + langOpts("en") + "</select></div>" +
      Object.keys(PHRASES).map(function (cat) {
        return "<h3>" + cat + "</h3>" + PHRASES[cat].map(function (p) {
          return '<div class="phrase"><span>' + esc(p) + '</span><button class="ghost" data-ph="' + esc(p) + '">翻译朗读</button></div><div class="muted" data-out="' + esc(p) + '"></div>';
        }).join("");
      }).join("");
    body.querySelectorAll("[data-ph]").forEach(function (b) {
      b.onclick = async function () {
        var to = body.querySelector("#phLang").value;
        b.textContent = "翻译中…";
        try {
          var r = await translateAny(b.dataset.ph, "zh", to);
          body.querySelector('[data-out="' + CSS.escape(b.dataset.ph) + '"]').textContent = r.text;
          speak(r.text, to);
        } catch (e) { alert("翻译失败：" + e.message); }
        b.textContent = "翻译朗读";
      };
    });
  }

  /* --- 工具：字幕导出 / SRT导入 / 写作纠错 / 会议记录 / 数据 --- */
  function srtTime(ms) {
    var s = Math.floor(ms / 1000), m = Math.floor(s / 60), h = Math.floor(m / 60);
    function p(n, l) { return String(n).padStart(l || 2, "0"); }
    return p(h) + ":" + p(m % 60) + ":" + p(s % 60) + "," + p(ms % 1000, 3);
  }
  function renderTools(body) {
    var subs = load("subtitles", []);
    body.innerHTML =
      '<div class="card"><b>字幕导出</b><p class="muted">已有字幕会话 ' + subs.length + ' 个</p>' +
      '<div class="row"><button class="ghost" id="expTxt">导出 TXT</button><button class="ghost" id="expSrt">导出 SRT</button></div><div id="subEdit"></div></div>' +
      '<div class="card"><b>SRT 字幕导入翻译</b><input type="file" id="srtFile" accept=".srt">' +
      '<div class="row"><select id="srtLang">' + langOpts("zh") + '</select><button class="ghost" id="srtGo">翻译并下载双语 SRT</button></div><div id="srtMsg" class="muted"></div></div>' +
      '<div class="card"><b>写作纠错（规则版）</b><textarea id="wrIn" rows="3" placeholder="粘贴英文/中文，检查常见拼写标点错误"></textarea>' +
      '<div class="row"><button class="ghost" id="wrGo">检查</button></div><div id="wrOut"></div>' +
      '<div class="row"><button class="ghost" id="polishGo">AI深度润色/邮件改写</button></div><div id="polishOut" class="muted">走免费通道/自带Key，限流明确提示</div></div>' +
      '<div class="card"><b>会议记录</b><p class="muted">浏览器语音识别连续转写，结束生成 AI 摘要（免费通道/自带Key），失败时规则提取兜底并标注。录音前请取得参会者同意。</p>' +
      '<div class="row"><button class="ghost" id="meetStart">开始记录</button><button class="ghost" id="meetStop">结束并生成纪要</button></div>' +
      '<div id="meetText" class="big"></div><div id="meetOut"></div></div>' +
      '<div class="card"><b>数据搜索与导出</b><input id="dq" placeholder="搜索历史/生词/对话">' +
      '<div class="row"><button class="ghost" id="dSearch">搜索</button><button class="ghost" id="dExport">导出全部数据 JSON</button></div><div id="dOut"></div></div>';

    function allLines() {
      var lines = [];
      subs.forEach(function (s) { (s.lines || []).forEach(function (l) { lines.push(l); }); });
      return lines;
    }
    body.querySelector("#expTxt").onclick = function () {
      var lines = allLines(); if (!lines.length) return alert("暂无字幕数据");
      download("subtitles.txt", lines.map(function (l) { return (l.sourceText || "") + "\n" + (l.translatedText || ""); }).join("\n\n"));
    };
    function renderSubEdit(){
      var lines=allLines(); var box=body.querySelector('#subEdit'); if(!box)return;
      if(!lines.length){box.innerHTML='<p class="muted">暂无字幕</p>';return}
      var missing=lines.filter(function(l){return l.startMs==null}).length;
      box.innerHTML=(missing?'<p class="muted">⚠ '+missing+' 条字幕无真实时间戳，导出前请在下方填写开始/结束秒数，不会悄悄生成假时间。</p>':'<p class="muted">时间轴（真实时间戳，可检查调整，单位秒）</p>')+
      lines.map(function(l,i){var st=l.startMs!=null?(l.startMs/1000):'';var en=l.endMs!=null?(l.endMs/1000):(l.startMs!=null?((l.startMs+3500)/1000):'');
        return '<div class="row"><span style="flex:2">'+esc((l.sourceText||l.translatedText||'').slice(0,30))+'</span><input data-st="'+i+'" type="number" step="0.1" placeholder="开始秒" value="'+st+'"><input data-en="'+i+'" type="number" step="0.1" placeholder="结束秒" value="'+en+'"></div>'}).join('');
    }
    renderSubEdit();
    body.querySelector("#expSrt").onclick = function () {
      var lines = allLines(); if (!lines.length) return alert("暂无字幕数据");
      var bad=[];
      var out=lines.map(function(l,i){
        var stEl=body.querySelector('[data-st="'+i+'"]'), enEl=body.querySelector('[data-en="'+i+'"]');
        var st=stEl&&stEl.value!==''?parseFloat(stEl.value)*1000:l.startMs;
        var en=enEl&&enEl.value!==''?parseFloat(enEl.value)*1000:l.endMs;
        if(st==null||isNaN(st)){bad.push(i+1);return null}
        if(en==null||isNaN(en)||en<=st)en=st+3500;
        return (i+1)+"\n"+srtTime(st)+" --> "+srtTime(en)+"\n"+(l.sourceText||"")+"\n"+(l.translatedText||"");
      });
      if(bad.length)return alert('第 '+bad.join(',')+' 条无时间戳，请先在时间轴填写开始秒数再导出（不生成假时间）');
      download("subtitles.srt", out.join("\n\n"));
    };
    body.querySelector("#srtGo").onclick = async function () {
      var f = body.querySelector("#srtFile").files[0];
      var msg = body.querySelector("#srtMsg");
      if (!f) { msg.textContent = "请先选择 SRT 文件"; return; }
      var text = await f.text();
      var blocks = text.split(/\r?\n\r?\n/).filter(Boolean);
      var to = body.querySelector("#srtLang").value;
      var outBlocks = [];
      for (var i = 0; i < blocks.length; i++) {
        var ls = blocks[i].split(/\r?\n/);
        var timeLine = ls.find(function (l) { return l.indexOf("-->") >= 0; }) || "";
        var content = ls.filter(function (l) { return l.indexOf("-->") < 0 && !/^\d+$/.test(l.trim()); }).join(" ");
        msg.textContent = "翻译中 " + (i + 1) + "/" + blocks.length;
        var dst = "";
        try { dst = (await translateAny(content, "auto", to)).text; } catch (e) { dst = "（翻译失败）"; }
        outBlocks.push((i + 1) + "\n" + timeLine + "\n" + content + "\n" + dst);
      }
      download("bilingual.srt", outBlocks.join("\n\n"));
      msg.textContent = "完成，已下载双语 SRT";
    };
    var pg=body.querySelector('#polishGo'); if(pg)pg.onclick=async function(){var o=body.querySelector('#polishOut');o.textContent='AI润色中…';try{var r=await llmChat('深度润色下面文本，纠正语法并改得自然得体，如是邮件保持邮件礼仪，只输出润色后文本：\n'+body.querySelector('#wrIn').value);o.innerHTML='<div class="big">'+esc(r.text)+'</div><div class="muted">通道：'+esc(r.channel)+'</div>'}catch(e){o.textContent='润色失败：'+e.message}};
    body.querySelector("#wrGo").onclick = function () {
      var r = ruleCheck(body.querySelector("#wrIn").value);
      body.querySelector("#wrOut").innerHTML = '<div class="big">' + esc(r.fixed) + "</div><div class='muted'>" +
        (r.issues.length ? "发现：" + r.issues.join("；") : "未发现常见规则错误（深度语法检查需 LLM）。") + "</div>";
    };
    var rec = null, meetFull = "";
    body.querySelector("#meetStart").onclick = function () {
      var R = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!R) return alert("此浏览器不支持语音识别，请用 Chrome/Safari");
      rec = new R(); rec.lang = "zh-CN"; rec.continuous = true; rec.interimResults = true; meetFull = "";
      rec.onresult = function (e) {
        var t = "";
        for (var i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
        meetFull = t; body.querySelector("#meetText").textContent = t;
      };
      rec.onerror = function (e) { var mt=body.querySelector('#meetText'); if(e.error==='not-allowed'||e.error==='service-not-allowed'){mt.textContent='麦克风权限被拒，请允许麦克风后重试。已识别：'+meetFull;return} mt.textContent='识别中断（'+e.error+'），正在自动恢复…已识别内容已保留。'; setTimeout(function(){try{rec.start()}catch(_){}},800); }; rec.onend=function(){ if(body.querySelector('#meetStart').dataset.on==='1'){setTimeout(function(){try{rec.start()}catch(_){}},500)} };
      body.querySelector('#meetStart').dataset.on='1'; rec.start();
    };
    body.querySelector("#meetStop").onclick = function () {
      body.querySelector('#meetStart').dataset.on='0'; if (rec) rec.stop();
      var sentences = meetFull.split(/[。！？.!?]/).map(function (s) { return s.trim(); }).filter(Boolean);
      var todos = sentences.filter(function (s) { return /需要|负责|完成|跟进|待办|下周|明天|截止/.test(s); });
      var key = sentences.slice().sort(function (a, b) { return b.length - a.length; }).slice(0, 5);
      var mins = load("meetings", []);
      mins.unshift({ at: new Date().toISOString(), text: meetFull, key: key, todos: todos }); save("meetings", mins.slice(0, 50));
      body.querySelector("#meetOut").innerHTML = '<div class="card"><b>要点（规则提取）</b><div>' + key.map(esc).join("<br>") +
        "</div><b>待办</b><div>" + (todos.length ? todos.map(esc).join("<br>") : "未识别到待办") + "</div></div>" +
        '<div class="row"><button class="ghost" id="meetDl">下载纪要 TXT</button></div>';
      body.querySelector('#meetOut').innerHTML += '<div class="card"><b>AI 会议摘要</b><div id="aiSum" class="muted">生成中…</div></div>';
      if(meetFull.trim()){ llmChat('总结下面会议记录，输出：摘要、要点、待办事项。\n'+meetFull).then(function(r){var el=body.querySelector('#aiSum');if(el)el.innerHTML='<div>'+esc(r.text).replace(/\n/g,'<br>')+'</div><div class="muted">通道：'+esc(r.channel)+'</div>'}).catch(function(e){var el=body.querySelector('#aiSum');if(el)el.textContent='AI摘要失败：'+e.message+'（上方为规则提取兜底）'}); }
      var dl = body.querySelector("#meetDl");
      if (dl) dl.onclick = function () { download("meeting.txt", "全文：\n" + meetFull + "\n\n要点：\n" + key.join("\n") + "\n\n待办：\n" + todos.join("\n")); };
    };
    body.querySelector("#dSearch").onclick = function () {
      var q = body.querySelector("#dq").value.trim(); if (!q) return;
      var hits = [];
      load("history", []).forEach(function (h) { if ((h.sourceText + h.translatedText).indexOf(q) >= 0) hits.push("历史：" + h.sourceText + " → " + h.translatedText); });
      load("vocab", []).forEach(function (v) { if ((v.word + (v.meaning || "")).indexOf(q) >= 0) hits.push("生词：" + v.word + " " + (v.meaning || "")); });
      load("chat", []).forEach(function (m) { if (JSON.stringify(m).indexOf(q) >= 0) hits.push("对话：" + (m.sourceText || m.text || "")); });
      body.querySelector("#dOut").innerHTML = hits.length ? hits.slice(0, 50).map(function (h) { return '<div class="phrase">' + esc(h) + "</div>"; }).join("") : '<p class="muted">无结果</p>';
    };
    body.querySelector("#dExport").onclick = function () {
      var data = {};
      ["history", "vocab", "chat", "glossary", "subtitles", "settings", "meetings", "faceHistory"].forEach(function (k) { data[k] = load(k, []); });
      download("ai-translation-data.json", JSON.stringify(data, null, 2), "application/json");
    };
  }
})();
