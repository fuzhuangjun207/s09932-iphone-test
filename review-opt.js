/* review-opt.js — 评审报告补充层：只补缺项，不改已有模块逻辑
   首页三层(场景卡片+最近使用) / 结果区操作栏 / 骨架屏 / 设置分组 /
   统一圆角间距热区 / 语音状态明确 / 复制朗读即时确认 */
(function () {
  "use strict";
  var PREFIX = "ai-translation-static-v1:";
  var css = [
    ":root{--r-sm:8px;--r-md:12px;--r-lg:16px}",
    "button{min-height:44px}",
    "button:focus-visible,a:focus-visible,select:focus-visible,textarea:focus-visible{outline:2px solid var(--accent,#38bdf8);outline-offset:2px}",
    "main{padding-bottom:calc(96px + env(safe-area-inset-bottom))!important}",
    ".ro-sec{margin-top:32px}",
    ".ro-h{font-size:13px;font-weight:600;letter-spacing:.04em;color:var(--dim,#94a3b8);padding:0 4px;margin:0 0 8px}",
    ".ro-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}",
    ".ro-card{min-height:72px;border-radius:var(--r-lg);border:1px solid var(--border,#263650);background:var(--surface,#111c30);color:var(--text,#e2e8f0);padding:12px 8px;text-align:center;cursor:pointer}",
    ".ro-card b{display:block;font-size:15px;margin-top:4px}",
    ".ro-card span{font-size:11px;color:var(--dim,#94a3b8)}",
    ".ro-card .ro-ic{font-size:20px;line-height:1}",
    ".ro-recent{border-radius:var(--r-lg);border:1px solid var(--border,#263650);background:var(--surface,#111c30);overflow:hidden}",
    ".ro-recent button{display:block;width:100%;text-align:left;background:none;border:0;border-bottom:1px solid var(--border,#263650);color:var(--text,#e2e8f0);padding:12px 16px;cursor:pointer}",
    ".ro-recent button:last-child{border-bottom:0}",
    ".ro-recent .ro-src{font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".ro-recent .ro-dst{font-size:13px;color:var(--dim,#94a3b8);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}",
    ".ro-empty{padding:16px;color:var(--dim,#94a3b8);font-size:14px}",
    ".ro-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}",
    ".ro-actions button{flex:1;min-width:56px;border-radius:var(--r-md);border:1px solid var(--border,#263650);background:var(--surface-alt,#16233c);color:var(--text,#e2e8f0);padding:10px 4px;font-size:14px;cursor:pointer}",
    ".ro-skel{margin-top:16px}",
    ".ro-skel i{display:block;height:16px;border-radius:var(--r-sm);margin-bottom:8px;background:linear-gradient(90deg,var(--surface-alt,#16233c) 25%,var(--border,#263650) 50%,var(--surface-alt,#16233c) 75%);background-size:200% 100%;animation:ro-shimmer 1.2s infinite}",
    ".ro-skel i:nth-child(2){width:72%}.ro-skel i:nth-child(3){width:48%}",
    "@keyframes ro-shimmer{to{background-position:-200% 0}}",
    ".ro-toast{max-width:86vw;text-align:center;position:fixed;left:50%;bottom:calc(104px + env(safe-area-inset-bottom));transform:translateX(-50%);z-index:10000;background:rgba(10,18,32,.94);color:#e2e8f0;border:1px solid var(--border,#263650);border-radius:999px;padding:10px 20px;font-size:14px;opacity:0;pointer-events:none;transition:opacity .25s}",
    ".ro-toast.show{opacity:1}",
    ".ro-voice{display:flex;align-items:center;gap:12px;border-radius:var(--r-lg);border:1px solid var(--border,#263650);background:var(--surface,#111c30);padding:12px 16px;margin-top:16px}",
    ".ro-wave{display:flex;align-items:center;gap:3px;height:24px}",
    ".ro-wave i{width:3px;height:6px;border-radius:2px;background:var(--accent,#38bdf8)}",
    ".ro-voice.on .ro-wave i{animation:ro-wave 0.9s ease-in-out infinite}",
    ".ro-wave i:nth-child(2){animation-delay:.15s}.ro-wave i:nth-child(3){animation-delay:.3s}.ro-wave i:nth-child(4){animation-delay:.45s}.ro-wave i:nth-child(5){animation-delay:.6s}",
    "@keyframes ro-wave{0%,100%{height:6px}50%{height:22px}}",
    ".ro-voice .ro-vs{flex:1;font-size:14px;color:var(--text,#e2e8f0)}",
    ".ro-voice .ro-vt{font-variant-numeric:tabular-nums;color:var(--dim,#94a3b8);font-size:14px}",
    ".ro-group{font-size:13px;font-weight:600;letter-spacing:.04em;color:var(--dim,#94a3b8);margin:24px 4px 8px}"
  ].join("\n");
  var style = document.createElement("style"); style.id = "review-opt-css"; style.textContent = css;
  document.head.appendChild(style);

  var toastEl = null, toastTimer = null;
  function toast(msg) {
    if (!toastEl) { toastEl = document.createElement("div"); toastEl.className = "ro-toast"; toastEl.setAttribute("role", "status"); document.body.appendChild(toastEl); }
    toastEl.textContent = msg; toastEl.classList.add("show");
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 1800);
  }
  function load(key, fb) { try { var v = localStorage.getItem(PREFIX + key); return v ? JSON.parse(v) : fb; } catch (e) { return fb; } }
  function save(key, v) { try { localStorage.setItem(PREFIX + key, JSON.stringify(v)); } catch (e) {} }
  function visible(el) { return el && el.offsetParent !== null; }
  function mainTextarea() {
    var tas = Array.prototype.slice.call(document.querySelectorAll("textarea")).filter(visible);
    return tas[tas.length - 1] || null;
  }
  function setInput(text) {
    var ta = mainTextarea(); if (!ta) return;
    var setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value").set;
    setter.call(ta, text);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
    ta.focus();
  }
  function clickText(text, exact) {
    var btns = Array.prototype.slice.call(document.querySelectorAll("button")).filter(visible);
    var b = btns.find(function (x) { var t = (x.textContent || "").trim(); return exact ? t === text : t.indexOf(text) >= 0; });
    if (b) { b.click(); return true; } return false;
  }
  function openMore(label, thenText) {
    var more = document.getElementById("moreBtn");
    if (!more) { toast("入口未就绪，请稍后再试"); return; }
    more.click();
    setTimeout(function () {
      var menu = document.getElementById("moreMenu");
      var items = menu ? Array.prototype.slice.call(menu.querySelectorAll("button")) : [];
      var it = items.find(function (x) { return (x.textContent || "").indexOf(label) >= 0; });
      if (!it) { toast("未找到「" + label + "」入口"); return; }
      it.click();
      if (thenText) setTimeout(function () { clickText(thenText, false); }, 450);
    }, 350);
  }

  function openProTab(tab) {
    if (window.__openProTab) { window.__openProTab(tab); return; }
    openMore("Pro 功能", tab);
  }

  /* ---------- 首页三层：快捷场景 + 最近使用 ---------- */
  var SCENES = [
    ["👥", "面对面", "双人对话", function () { openProTab("面对面"); }],
    ["🎙", "会议", "记录摘要", function () { openProTab("工具"); }],
    ["🎬", "视频字幕", "双语字幕", function () { openMore("Pro 视觉", "字幕中心"); }],
    ["📄", "文档", "导入翻译", function () { clickText("拍照", true); }],
    ["📚", "学习", "词典复习", function () { openMore("学习", null); }],
    ["📞", "通话", "实时翻译", function () { openMore("通话翻译", null); }]
  ];
  function renderRecent(box) {
    var items = load("history", []).slice(0, 3);
    box.innerHTML = "";
    if (!items.length) { box.innerHTML = '<div class="ro-empty">还没有翻译记录，译完一句会出现在这里，点一下就能再用。</div>'; return; }
    items.forEach(function (it) {
      var b = document.createElement("button"); b.type = "button";
      b.innerHTML = '<div class="ro-src"></div><div class="ro-dst"></div>';
      b.querySelector(".ro-src").textContent = it.sourceText || "";
      b.querySelector(".ro-dst").textContent = it.translatedText || "";
      b.onclick = function () { setInput(it.sourceText || ""); window.scrollTo({ top: 0, behavior: "smooth" }); };
      box.appendChild(b);
    });
  }
  var recentBox = null, recentSig = "";
  function ensureHomeLayers() {
    var h1 = Array.prototype.slice.call(document.querySelectorAll("h1")).find(visible);
    if (!h1 || h1.textContent.trim() !== "翻译") return;
    if (document.getElementById("ro-home")) {
      var sig = JSON.stringify(load("history", []).slice(0, 3).map(function (x) { return x.id; }));
      if (recentBox && sig !== recentSig) { recentSig = sig; renderRecent(recentBox); }
      return;
    }
    var anchor = Array.prototype.slice.call(document.querySelectorAll("h2")).find(function (e) { return e.textContent.trim() === "AI 查词"; });
    if (!anchor || !anchor.parentNode) return;
    var sec = document.createElement("div"); sec.id = "ro-home";
    var h = document.createElement("h2"); h.className = "ro-h ro-sec"; h.textContent = "快捷场景"; sec.appendChild(h);
    var grid = document.createElement("div"); grid.className = "ro-grid";
    SCENES.forEach(function (s) {
      var c = document.createElement("button"); c.type = "button"; c.className = "ro-card";
      c.innerHTML = '<span class="ro-ic"></span><b></b><span></span>';
      c.querySelector(".ro-ic").textContent = s[0];
      c.querySelector("b").textContent = s[1];
      c.children[2].textContent = s[2];
      c.onclick = s[3];
      grid.appendChild(c);
    });
    sec.appendChild(grid);
    var h2 = document.createElement("h2"); h2.className = "ro-h ro-sec"; h2.textContent = "最近使用"; sec.appendChild(h2);
    recentBox = document.createElement("div"); recentBox.className = "ro-recent"; sec.appendChild(recentBox);
    recentSig = JSON.stringify(load("history", []).slice(0, 3).map(function (x) { return x.id; }));
    renderRecent(recentBox);
    anchor.parentNode.insertBefore(sec, anchor);
  }

  /* ---------- 结果区操作栏 + 骨架屏 ---------- */
  function resultSection() { return document.querySelector("section.card-accent"); }
  function resultText(sec) {
    if (!sec) return "";
    var t = (sec.innerText || "").replace(/\s+/g, " ").trim();
    t = t.replace(/^译文\s*/, "");
    if (!t || t.indexOf("译文会显示在这里") >= 0 || t.indexOf("翻译中") >= 0 || t.indexOf("翻译失败") >= 0) return "";
    t = t.replace(/切换语气或场景，还能对比多个译文版本/g, "").trim();
    return t;
  }
  function speak(text) {
    var lang = /[\u4e00-\u9fff]/.test(text) ? "zh" : "en";
    if (window.TTSManager && window.TTSManager.speak) { window.TTSManager.speak(text, lang); toast("正在朗读"); return; }
    if ("speechSynthesis" in window) {
      speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(text); u.lang = lang === "zh" ? "zh-CN" : "en-US";
      speechSynthesis.speak(u); toast("正在朗读");
    } else toast("当前浏览器不支持朗读");
  }
  function copyText(text, msg) {
    function done() { toast(msg || "已复制"); }
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, function () { fallback(); });
    else fallback();
    function fallback() {
      var ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta);
      ta.select(); try { document.execCommand("copy"); done(); } catch (e) { toast("复制失败，请长按译文选择"); }
      ta.remove();
    }
  }
  var lastResult = "";
  function ensureResultBar() {
    var sec = resultSection(); if (!sec) return;
    var loading = (sec.innerText || "").indexOf("翻译中") >= 0;
    var skel = sec.querySelector(".ro-skel");
    if (loading && !skel) {
      skel = document.createElement("div"); skel.className = "ro-skel"; skel.setAttribute("aria-label", "翻译加载中");
      skel.innerHTML = "<i></i><i></i><i></i>"; sec.appendChild(skel);
    } else if (!loading && skel) skel.remove();

    var text = resultText(sec);
    var bar = sec.querySelector(".ro-actions");
    if (!text) { if (bar) bar.remove(); lastResult = ""; return; }
    if (bar && text === lastResult) return;
    lastResult = text;
    if (bar) bar.remove();
    bar = document.createElement("div"); bar.className = "ro-actions";
    [["复制", function () { copyText(text); }],
     ["朗读", function () { speak(text); }],
     ["分享", function () {
        if (navigator.share) navigator.share({ text: text }).catch(function () {});
        else copyText(text, "已复制，可粘贴分享");
      }],
     ["反向", function () { setInput(text); toast("已填入译文，反向翻译中"); }],
     ["收藏", function () {
        var items = load("history", []);
        var it = items.find(function (x) { return x.translatedText === text; });
        if (it) { it.favorite = !it.favorite; save("history", items); toast(it.favorite ? "已收藏到我的收藏" : "已取消收藏"); }
        else {
          var ta = mainTextarea();
          items.unshift({ id: Date.now(), sourceText: ta ? ta.value : "", translatedText: text, fromLang: "auto", toLang: "auto", kind: "text", favorite: true, createdAt: new Date().toISOString() });
          save("history", items); toast("已收藏到我的收藏");
        }
      }]].forEach(function (a) {
      var b = document.createElement("button"); b.type = "button"; b.textContent = a[0]; b.onclick = a[1]; bar.appendChild(b);
    });
    sec.appendChild(bar);
  }

  /* ---------- 语音状态明确：波形 + 计时 + 语言对 ---------- */
  var voiceStart = null, voiceTimer = null;
  function ensureVoiceStatus() {
    var h1 = Array.prototype.slice.call(document.querySelectorAll("h1")).find(visible);
    if (!h1 || h1.textContent.trim() !== "对话") { voiceStart = null; return; }
    var pairEl = Array.prototype.slice.call(document.querySelectorAll("p,div")).find(function (e) {
      return e.children.length === 0 && (e.textContent || "").indexOf("当前自动配对") >= 0;
    });
    var bigBtn = Array.prototype.slice.call(document.querySelectorAll("button")).find(function (b) {
      return /点这里说话|正在听|停止|说话中/.test(b.textContent || "");
    });
    var listening = !!(bigBtn && /正在听|停止|说话中/.test(bigBtn.textContent || ""));
    var pill = document.getElementById("ro-voice");
    if (!pill) {
      if (!pairEl) return;
      pill = document.createElement("div"); pill.id = "ro-voice"; pill.className = "ro-voice";
      pill.innerHTML = '<div class="ro-wave"><i></i><i></i><i></i><i></i><i></i></div><div class="ro-vs"></div><div class="ro-vt">00:00</div>';
      pairEl.parentNode.insertBefore(pill, pairEl);
    }
    var pair = pairEl ? pairEl.textContent.replace("当前自动配对：", "").split("。")[0] : "中文 ↔ 英语";
    var bodyT = document.body.innerText || "";
    var state = listening ? "正在聆听" : /翻译中|识别中/.test(bodyT) ? "翻译中" : /正在朗读/.test(bodyT) ? "朗读中" : /识别失败|麦克风.*拒绝|无法识别/.test(bodyT) ? "出错，请重试" : "待机";
    pill.querySelector(".ro-vs").textContent = state + " · " + pair + (listening ? " · 再点一次结束" : " · 点上方按钮开始");
    pill.classList.toggle("on", listening);
    if (listening && !voiceStart) {
      voiceStart = Date.now();
      clearInterval(voiceTimer);
      voiceTimer = setInterval(function () {
        var el = document.querySelector("#ro-voice .ro-vt"); if (!el || !voiceStart) return;
        var s = Math.floor((Date.now() - voiceStart) / 1000);
        el.textContent = String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
      }, 500);
    } else if (!listening && voiceStart) {
      voiceStart = null; clearInterval(voiceTimer);
      var vt = pill.querySelector(".ro-vt"); if (vt) vt.textContent = "00:00";
    }
  }

  /* ---------- 设置分组 ---------- */
  var GROUPS = [["外观模式", "外观与辅助功能"], ["朗读语速", "语音与音频"], ["自动朗读译文", "翻译偏好"]];
  function ensureSettingsGroups() {
    if (!document.body.innerText || document.body.innerText.indexOf("外观模式") < 0) return;
    GROUPS.forEach(function (g) {
      if (document.querySelector('[data-ro-group="' + g[1] + '"]')) return;
      var label = Array.prototype.slice.call(document.querySelectorAll("*")).find(function (e) {
        return visible(e) && (e.textContent || "").trim() === g[0] && e.querySelectorAll("*").length <= 2;
      });
      if (!label) return;
      var card = label;
      for (var i = 0; i < 5 && card.parentElement; i++) {
        card = card.parentElement;
        if (card.tagName === "SECTION" || /card/.test(card.className || "")) break;
      }
      if (!card.parentNode) return;
      var h = document.createElement("div"); h.className = "ro-group"; h.dataset.roGroup = g[1]; h.textContent = g[1];
      card.parentNode.insertBefore(h, card);
    });
  }

  /* 已有复制按钮即时确认 */
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("button");
    if (b && (b.textContent || "").trim() === "复制" && !b.closest(".ro-actions")) setTimeout(function () { toast("已复制"); }, 60);
  }, true);


  /* ---------- 历史：搜索 / 置顶 / 批量删除 ---------- */
  function ensureHistoryTools() {
    var heads = Array.prototype.slice.call(document.querySelectorAll("*")).filter(function (e) {
      return visible(e) && (e.textContent || "").trim() === "翻译历史" && e.querySelectorAll("*").length <= 2;
    });
    if (!heads.length || document.getElementById("ro-hist-tools")) return;
    var clearBtn = Array.prototype.slice.call(document.querySelectorAll("button")).find(function (b) { return visible(b) && (b.textContent || "").trim() === "清空历史"; });
    if (!clearBtn) return;
    var bar = document.createElement("div"); bar.id = "ro-hist-tools";
    bar.style.cssText = "display:flex;gap:8px;margin:12px 0;flex-wrap:wrap";
    bar.innerHTML = '<button type="button" id="ro-hist-batch" style="border-radius:12px;border:1px solid var(--border,#263650);background:var(--surface-alt,#16233c);color:var(--text,#e2e8f0);padding:10px 16px">批量删除</button>';
    clearBtn.parentNode.insertBefore(bar, clearBtn);
    var batchMode = false;
    function items() {
      return Array.prototype.slice.call(document.querySelectorAll("main ul li")).filter(visible);
    }
    bar.querySelector("#ro-hist-batch").onclick = function () {
      batchMode = !batchMode;
      this.textContent = batchMode ? "删除所选" : "批量删除";
      if (!batchMode) {
        var checked = Array.prototype.slice.call(document.querySelectorAll(".ro-hist-check:checked"));
        if (checked.length) {
          var texts = checked.map(function (c) { return c.dataset.text; });
          save("history", load("history", []).filter(function (x) { return texts.indexOf(x.sourceText + "|" + x.translatedText) < 0; }));
          checked.forEach(function (c) { var card = c.closest("[data-ro-hist]"); if (card) card.remove(); });
          toast("已删除 " + checked.length + " 条");
        }
        document.querySelectorAll(".ro-hist-check,.ro-hist-pin").forEach(function (e) { e.remove(); });
        return;
      }
      toast("勾选要删除的记录，再点删除所选");
      decorate();
    };
    function decorate() {
      var pinned = load("pinned-history", []);
      items().forEach(function (e) {
        if (e.dataset.roHist) return; e.dataset.roHist = "1";
        var lines = (e.innerText || "").split("\n").map(function (x) { return x.trim(); }).filter(Boolean);
        var key = (lines[0] || "") + "|" + (lines[1] || "");
        var pin = document.createElement("button"); pin.type = "button"; pin.className = "ro-hist-pin";
        pin.textContent = pinned.indexOf(key) >= 0 ? "📌 已置顶" : "置顶";
        pin.style.cssText = "border-radius:8px;border:1px solid var(--border,#263650);background:none;color:var(--dim,#94a3b8);padding:6px 12px;margin:8px 0 0;font-size:13px";
        pin.onclick = function (ev) {
          ev.stopPropagation();
          var p2 = load("pinned-history", []);
          if (p2.indexOf(key) >= 0) { p2 = p2.filter(function (x) { return x !== key; }); pin.textContent = "置顶"; }
          else { p2.unshift(key); pin.textContent = "📌 已置顶"; if (e.parentNode) e.parentNode.insertBefore(e, e.parentNode.firstChild); toast("已置顶"); }
          save("pinned-history", p2);
        };
        e.appendChild(pin);
        if (pinned.indexOf(key) >= 0 && e.parentNode) e.parentNode.insertBefore(e, e.parentNode.firstChild);
      });
      if (batchMode) items().forEach(function (e) {
        if (e.querySelector(".ro-hist-check")) return;
        var lines = (e.innerText || "").split("\n").map(function (x) { return x.trim(); }).filter(Boolean);
        var c = document.createElement("input"); c.type = "checkbox"; c.className = "ro-hist-check";
        c.dataset.text = (lines[0] || "") + "|" + (lines[1] || "");
        c.style.cssText = "width:22px;height:22px;margin:8px 8px 0 0;vertical-align:middle";
        e.insertBefore(c, e.firstChild);
      });
    }
    decorate();
    bar._decorate = decorate;
  }

  /* ---------- 方言进语言选择器 + 双显示 ---------- */
  function ensureDialectInSelector() {
    var dialog = Array.prototype.slice.call(document.querySelectorAll('[role="dialog"],[aria-modal="true"]')).find(visible);
    if (!dialog || dialog.querySelector("#ro-dialect-sel")) return;
    if ((dialog.innerText || "").indexOf("源语言") < 0 && (dialog.innerText || "").indexOf("目标语言") < 0) return;
    var box = document.createElement("div"); box.id = "ro-dialect-sel"; box.style.cssText = "padding:12px 16px 4px";
    box.innerHTML = '<div style="font-size:13px;color:var(--dim,#94a3b8);margin-bottom:8px">方言（点选后在翻译页方言栏使用）</div>';
    var row = document.createElement("div"); row.style.cssText = "display:flex;gap:8px;flex-wrap:wrap";
    [["玉山话", "yushan"], ["河南话", "henan"], ["郑州话", "zhengzhou"], ["洛阳话", "luoyang"], ["四川话", "sichuan"], ["粤语", "cantonese"]].forEach(function (d) {
      var b = document.createElement("button"); b.type = "button"; b.textContent = d[0];
      b.style.cssText = "border-radius:12px;border:1px solid var(--border,#263650);background:var(--surface-alt,#16233c);color:var(--text,#e2e8f0);padding:10px 16px";
      b.onclick = function () {
        var close = Array.prototype.slice.call(dialog.querySelectorAll("button")).find(function (x) { return /关闭|×|✕/.test(x.textContent || "") || x.getAttribute("aria-label") === "关闭"; });
        if (close) close.click(); else document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
        setTimeout(function () {
          var sel = document.getElementById("dBarLang");
          if (sel) { sel.value = d[1]; sel.dispatchEvent(new Event("change", { bubbles: true })); sel.scrollIntoView({ behavior: "smooth", block: "center" }); toast("已选" + d[0] + "，在方言栏打字或开麦"); }
        }, 350);
      };
      row.appendChild(b);
    });
    box.appendChild(row);
    dialog.insertBefore(box, dialog.firstChild);
  }
  function ensureDialectDual() {
    [["dBarOut", "dBarIn"], ["dOut", "dIn"]].forEach(function (pair) {
      var out = document.getElementById(pair[0]), inp = document.getElementById(pair[1]);
      if (!out || !inp || out.style.display === "none") return;
      var result = (out.innerText || "").trim();
      if (!result || result.indexOf("译文会出现") >= 0 || result.indexOf("原文：") === 0 || out.dataset.roDual === result) return;
      var src = (inp.value || "").trim(); if (!src || src === result) return;
      out.dataset.roDual = result;
      out.innerHTML = "";
      var a = document.createElement("div"); a.style.cssText = "font-size:14px;color:var(--dim,#94a3b8);margin-bottom:6px"; a.textContent = "原文：" + src;
      var b = document.createElement("div"); b.textContent = result;
      out.appendChild(a); out.appendChild(b);
    });
  }

  /* ---------- 字幕回到最新 ---------- */
  function ensureSubtitleLatest() {
    var list = document.getElementById("pv-sub-list");
    if (!list || !list.children.length) return;
    var panel = document.getElementById("pv-panel");
    if (!panel || panel.querySelector("#ro-sub-latest")) return;
    var b = document.createElement("button"); b.type = "button"; b.id = "ro-sub-latest"; b.textContent = "↓ 回到最新字幕";
    b.style.cssText = "position:sticky;bottom:12px;float:right;border-radius:999px;border:1px solid var(--border,#263650);background:var(--accent,#0a7cff);color:#fff;padding:10px 18px;font-weight:600;z-index:5";
    b.onclick = function () {
      var last = list.lastElementChild;
      if (last) last.scrollIntoView({ behavior: "smooth", block: "center" });
      toast("已回到最新字幕");
    };
    list.parentNode.insertBefore(b, list.nextSibling);
  }

  /* ---------- 弱网：离线提示 + 恢复自动重试（保留输入） ---------- */
  var offlineShown = false;
  window.addEventListener("offline", function () { offlineShown = true; toast("网络已断开，输入已保留，恢复后自动重试"); });
  window.addEventListener("online", function () {
    toast("网络已恢复");
    if (offlineShown) { offlineShown = false; setTimeout(function () { clickText("重试", true); }, 600); }
  });

  /* ---------- 防抖状态：输入中提示 ---------- */
  var debounceTimer = null;
  document.addEventListener("input", function (e) {
    if (!e.target || e.target.tagName !== "TEXTAREA" || !visible(e.target)) return;
    var sec = resultSection(); if (!sec) return;
    var note = sec.querySelector(".ro-debounce");
    if (!note) {
      note = document.createElement("div"); note.className = "ro-debounce";
      note.style.cssText = "font-size:13px;color:var(--dim,#94a3b8);margin-top:8px";
      sec.appendChild(note);
    }
    note.textContent = "输入中…停顿后自动翻译";
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(function () { if (note) note.textContent = ""; }, 1200);
  }, true);

  function tick() { try { ensureHomeLayers(); ensureResultBar(); ensureVoiceStatus(); ensureSettingsGroups(); ensureHistoryTools(); ensureDialectInSelector(); ensureDialectDual(); ensureSubtitleLatest(); var hb=document.getElementById('ro-hist-tools'); if(hb&&hb._decorate)hb._decorate(); } catch (e) {} }
  setInterval(tick, 700);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", tick); else tick();
})();
