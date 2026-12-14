/* v64: 拍照OCR整段翻译 — 过滤乱码段,合并全文译文显示在识别结果顶部。
   OCR原文/译文只用 textContent 写入,不拼 innerHTML。 */
(function () {
  "use strict";
  var COMMON = { SALE:1, MENU:1, EXIT:1, OPEN:1, CLOSED:1, WELCOME:1, HELLO:1, THANK:1, THANKS:1, FREE:1, NEW:1, HOT:1, WIFI:1, WC:1, PUSH:1, PULL:1, STOP:1, GO:1, OK:1, YES:1, NO:1, ON:1, OFF:1, IN:1, OUT:1 };
  function isGarbage(raw) {
    var s = String(raw || "").trim();
    if (!s) return true;
    var compact = s.replace(/\s+/g, "");
    var cjk = (compact.match(/[\u3400-\u9fff\uf900-\ufaff]/g) || []).length;
    var letters = (compact.match(/[A-Za-z]/g) || []).length;
    var digits = (compact.match(/[0-9]/g) || []).length;
    var meaningful = cjk + letters + digits;
    if (!meaningful) return true;                       // 纯符号: . | ( =
    if (meaningful / compact.length < 0.5) return true; // 符号占一半以上
    // v72:整段乱码词过半,即使夹几个中文也算乱码(朋友截图那种)
    var toks = s.split(/\s+/).filter(Boolean);
    if (toks.length >= 6 && window.__ocrCdn && window.__ocrCdn.tokenGarbage) {
      var g = toks.filter(window.__ocrCdn.tokenGarbage).length;
      if (g / toks.length >= 0.5) return true;
    }
    if (cjk >= 2) return false;                         // 有中文实词就保留
    if (compact.length <= 2) return true;               // L / ET / 单字碎片
    if (!cjk && !digits) {
      var tokens = s.split(/[^A-Za-z]+/).filter(Boolean);
      var upper = tokens.filter(function (t) { return t === t.toUpperCase(); });
      var vowels = (compact.match(/[aeiouAEIOU]/g) || []).length;
      var known = tokens.some(function (t) { return COMMON[t.toUpperCase()]; });
      // 全大写无义串(如 NEXFERR):无小写、元音少、不是常见招牌词
      if (!known && upper.length === tokens.length && tokens.length <= 2 &&
          !/[a-z]/.test(compact) && vowels / Math.max(letters, 1) < 0.4) return true;
      if (!/[a-z]/.test(compact) && /[^A-Za-z\s]/.test(s) && !known) return true;
    }
    return false;
  }
  function joinParts(parts) {
    var out = "";
    parts.forEach(function (p) {
      p = String(p || "").trim();
      if (!p) return;
      if (!out) { out = p; return; }
      // 上一段没句末标点就接续成整段;中文结尾不加空格,英文加空格
      out += (/[。！？.!?；;：:]$/.test(out) ? "\n" : (/[\u3400-\u9fff]$/.test(out) ? "" : " ")) + p;
    });
    return out;
  }
  function process() {
    var heads = document.querySelectorAll("h2");
    for (var h = 0; h < heads.length; h++) {
      var title = heads[h].textContent || "";
      if (title.indexOf("识别结果") < 0 && title.indexOf("文档译文") < 0) continue;
      var box = heads[h].closest("div.mt-5") || heads[h].parentElement.parentElement;
      if (!box) continue;
      var ul = box.querySelector("ul");
      if (!ul) continue;
      var rows = ul.querySelectorAll(":scope > li");
      var keptTrans = [], keptSrc = [], dropped = 0;
      rows.forEach(function (li) {
        var spans = li.querySelectorAll("button span span");
        var src = spans[0] ? spans[0].textContent : "";
        var dst = spans[1] ? spans[1].textContent : "";
        if (isGarbage(src)) {
          dropped++;
          if (li.style.display !== "none") li.style.display = "none";
          li.setAttribute("data-b15-garbage", "1");
        } else {
          if (li.style.display === "none" && li.getAttribute("data-b15-garbage")) li.style.display = "";
          keptSrc.push(src); keptTrans.push(dst);
        }
      });
      // 选中段对照若是乱码也藏起来
      var sel = box.querySelector('section[aria-label="选中段落对照"]');
      if (sel) {
        var ps = sel.querySelectorAll("p");
        var selSrc = ps[1] ? ps[1].textContent : "";
        sel.style.display = isGarbage(selSrc) ? "none" : "";
      }
      if (!keptTrans.length) {
        // v72:全部乱码被过滤,不显示乱码,提示重拍
        var rc = box.querySelector("#b15-full");
        var rsig = "retake>>" + dropped;
        if (!rc) {
          rc = document.createElement("section"); rc.id = "b15-full";
          rc.className = "card-accent bubble-in mt-3 p-5";
          var hd = box.firstElementChild;
          if (hd && hd.nextSibling) box.insertBefore(rc, hd.nextSibling); else box.appendChild(rc);
        }
        if (rc.getAttribute("data-sig") !== rsig) {
          rc.setAttribute("data-sig", rsig); rc.textContent = "";
          var rp = document.createElement("p");
          rp.className = "text-[17px] font-medium leading-relaxed";
          rp.textContent = "这张没识别清楚（已隐藏乱码）。请靠近文字、光线充足、别反光倾斜，再拍一次。";
          rc.appendChild(rp);
        }
        continue;
      }
      var full = joinParts(keptTrans);
      var sig = keptSrc.join("|") + ">>" + full + ">>" + dropped;
      var card = box.querySelector("#b15-full");
      if (card && card.getAttribute("data-sig") === sig) continue;
      if (!card) {
        card = document.createElement("section");
        card.id = "b15-full";
        card.setAttribute("aria-label", "全文译文");
        card.className = "card-accent bubble-in mt-3 p-5";
        var head = box.firstElementChild;
        if (head && head.nextSibling) box.insertBefore(card, head.nextSibling);
        else box.appendChild(card);
      }
      card.setAttribute("data-sig", sig);
      card.textContent = "";
      var tag = document.createElement("p");
      tag.className = "inline-flex items-center gap-1.5 rounded-full bg-[var(--surface)]/70 px-2.5 py-0.5 text-xs font-semibold text-[var(--accent)]";
      tag.textContent = "📄 全文译文（整段合并" + (dropped ? "，已过滤 " + dropped + " 段乱码" : "") + "）";
      var body = document.createElement("p");
      body.setAttribute("dir", "auto");
      body.className = "mt-2.5 whitespace-pre-wrap text-[19px] font-medium leading-relaxed";
      body.textContent = full;
      var bar = document.createElement("div");
      bar.className = "mt-3 flex items-center justify-end gap-1.5";
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "press inline-flex items-center gap-1 rounded-full bg-[var(--surface)]/70 px-3 py-1.5 text-sm font-medium text-[var(--accent)]";
      btn.textContent = "复制全文译文";
      btn.addEventListener("click", function () {
        var done = function () { btn.textContent = "已复制 ✓"; setTimeout(function () { btn.textContent = "复制全文译文"; }, 1500); };
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(full).then(done, done);
        else done();
      });
      bar.appendChild(btn);
      card.appendChild(tag); card.appendChild(body); card.appendChild(bar);
    }
  }
  var timer = null;
  function schedule() { clearTimeout(timer); timer = setTimeout(process, 120); }
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", process);
  else process();
  window.__b15 = { isGarbage: isGarbage, joinParts: joinParts };
})();
