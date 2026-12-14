/* v69: 作者署名 + 关于页
   入口：①「☰ 更多 → ℹ️ 关于作者」 ② 我的→设置 署名卡
         ③ ☰更多→⚙️设置中心 署名卡
   均为菜单项/页面内卡片，不悬浮、不固定、不挡屏；
   关于面板主动打开才出现，左上有关闭与 batch13 返回箭头。 */
(function () {
  "use strict";
  var AUTHOR = "MR FU";
  var VERSION = "76";
  var SITE = "https://lumenhub.207282103.workers.dev";
  var REPO = "https://github.com/fuzhuangjun207/ai-translation-full";
  var SIGN_TEXT = "AI 全场景智能翻译 · 作者：MR FU · 协助开发：小言 · © 2026 MR FU 版权所有 · " + SITE;

  function el(tag, text, css) {
    var d = document.createElement(tag);
    if (text) d.textContent = text;
    if (css) d.style.cssText = css;
    return d;
  }

  function openAbout() {
    var old = document.getElementById("aboutAuthorPanel");
    if (old) { old.style.display = "block"; old.scrollTop = 0; return; }
    var panel = document.createElement("div");
    panel.id = "aboutAuthorPanel";
    panel.style.cssText =
      "position:fixed;inset:0;z-index:10002;overflow-y:auto;" +
      "background:var(--bg,#e8f1f8);color:var(--text,#16324a);" +
      "padding:calc(env(safe-area-inset-top,0px) + 16px) 16px 96px;box-sizing:border-box";

    var head = el("div", null, "display:flex;justify-content:space-between;align-items:center;gap:12px");
    head.appendChild(el("h2", "ℹ️ 关于", "margin:0;font-size:22px"));
    var close = el("button", "关闭",
      "background:#1e293b;color:#fff;border:0;border-radius:999px;padding:10px 18px;font-size:15px;min-height:44px;cursor:pointer");
    close.onclick = function () { panel.style.display = "none"; };
    head.appendChild(close);
    panel.appendChild(head);

    var card = el("div", null,
      "background:var(--surface,#fff);border:1px solid var(--border,#dbe7f3);" +
      "border-radius:20px;padding:22px 18px;margin-top:16px;text-align:center;" +
      "box-shadow:0 8px 28px rgba(22,50,74,.10)");
    var avatar = document.createElement("img");
    avatar.src = "./author-avatar.jpg?v=" + VERSION;
    avatar.alt = "MR FU 作者头像";
    avatar.style.cssText =
      "width:88px;height:88px;margin:0 auto 12px;border-radius:50%;display:block;" +
      "object-fit:cover;object-position:center 35%;border:3px solid var(--border,#dbe7f3);" +
      "box-shadow:0 8px 24px rgba(22,50,74,.18)";
    card.appendChild(avatar);
    card.appendChild(el("div", "AI 全场景智能翻译", "font-size:21px;font-weight:800;line-height:1.35"));
    card.appendChild(el("div", "113 种语言互译 · 语音对话 · 拍照识物 · 方言翻译",
      "font-size:13px;opacity:.72;margin-top:6px;line-height:1.6"));
    card.appendChild(el("div", "作者署名", "font-size:13px;letter-spacing:.35em;opacity:.6;margin-top:22px"));
    card.appendChild(el("div", AUTHOR, "font-size:34px;font-weight:900;letter-spacing:.12em;margin-top:4px;line-height:1.3"));
    card.appendChild(el("div", "协助开发：小言",
      "font-size:15px;font-weight:700;margin-top:6px;opacity:.85"));
    card.appendChild(el("div", "© 2026 " + AUTHOR + " 版权所有",
      "font-size:14px;font-weight:700;margin-top:8px"));
    card.appendChild(el("div", "本软件由" + AUTHOR + "策划、设计并发布。未经作者许可，请勿冒充作者或将本软件署名为他人作品。",
      "font-size:13px;opacity:.78;margin-top:10px;line-height:1.75"));
    panel.appendChild(card);

    var info = el("div", null,
      "background:var(--surface,#fff);border:1px solid var(--border,#dbe7f3);" +
      "border-radius:16px;padding:6px 16px;margin-top:12px;font-size:14px;line-height:1.7");
    [
      ["作者", AUTHOR],
      ["协助开发", "小言"],
      ["版本", "v" + VERSION],
      ["官网", SITE],
      ["GitHub 账号", "fuzhuangjun207"],
      ["源码仓库", "github.com/fuzhuangjun207/ai-translation-full"],
      ["联系作者", "207282103@qq.com"]
    ].forEach(function (r, i) {
      var row = el("div", null,
        "display:flex;justify-content:space-between;gap:16px;padding:10px 0;" +
        (i ? "border-top:1px solid var(--border,#dbe7f3)" : ""));
      row.appendChild(el("span", r[0], "opacity:.65;flex:none"));
      row.appendChild(el("span", r[1], "font-weight:700;text-align:right;word-break:break-all"));
      info.appendChild(row);
    });
    panel.appendChild(info);

    panel.appendChild(el("div",
      "如何核验作者：打开下方 GitHub 仓库，可查看该账号历次提交记录与发布时间；" +
      "仓库根目录 AUTHORS.md 与本页署名一致。截图本页即可作为作者署名凭证。",
      "font-size:13px;opacity:.75;line-height:1.75;margin-top:14px;padding:0 2px"));

    var btns = el("div", null, "display:flex;gap:10px;margin-top:14px");
    var repoBtn = el("button", "打开 GitHub 仓库",
      "flex:1;padding:13px 8px;border-radius:14px;border:0;background:#0284c7;color:#fff;" +
      "font-size:15px;font-weight:700;min-height:48px;cursor:pointer");
    repoBtn.onclick = function () { window.open(REPO, "_blank"); };
    var copyBtn = el("button", "复制署名",
      "flex:1;padding:13px 8px;border-radius:14px;border:1px solid var(--border,#cbd5e1);" +
      "background:var(--surface,#fff);color:var(--text,#16324a);" +
      "font-size:15px;font-weight:700;min-height:48px;cursor:pointer");
    copyBtn.onclick = function () {
      var done = function () { copyBtn.textContent = "已复制 ✓"; setTimeout(function () { copyBtn.textContent = "复制署名"; }, 1600); };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(SIGN_TEXT).then(done, function () { window.prompt("长按复制署名", SIGN_TEXT); });
      } else window.prompt("长按复制署名", SIGN_TEXT);
    };
    btns.appendChild(repoBtn); btns.appendChild(copyBtn);
    panel.appendChild(btns);
    var mailBtn = el("button", "✉️ 发邮件联系作者",
      "width:100%;margin-top:10px;padding:13px 8px;border-radius:14px;border:0;" +
      "background:#0f766e;color:#fff;font-size:15px;font-weight:700;min-height:48px;cursor:pointer");
    mailBtn.onclick = function () { window.location.href = "mailto:207282103@qq.com?subject=" + encodeURIComponent("AI 全场景智能翻译 · 联系作者"); };
    panel.appendChild(mailBtn);
    panel.appendChild(el("div", SIGN_TEXT,
      "text-align:center;font-size:12px;opacity:.55;margin-top:22px;line-height:1.7;word-break:break-all"));
    document.body.appendChild(panel);
  }

  function signCard(dark) {
    var card = el("div", null,
      "background:" + (dark ? "#111c30" : "var(--surface,#fff)") +
      ";border:1px solid " + (dark ? "#263650" : "var(--border,#dbe7f3)") +
      ";border-radius:16px;padding:14px;margin-top:12px;color:" + (dark ? "#e2e8f0" : "var(--text,#16324a)"));
    card.id = "authorSignCard";
    card.appendChild(el("div", "ℹ️ 关于作者", "font-weight:700;font-size:16px"));
    card.appendChild(el("div", "AI 全场景智能翻译 · 作者：" + AUTHOR,
      "font-size:15px;font-weight:700;margin-top:8px"));
    card.appendChild(el("div", "协助开发：小言 · © 2026 " + AUTHOR + " 版权所有 · 版本 v" + VERSION,
      "font-size:13px;opacity:.72;margin-top:4px;line-height:1.6"));
    var b = el("button", "打开关于页",
      "margin-top:10px;padding:10px 18px;border-radius:999px;border:0;background:#0284c7;" +
      "color:#fff;font-size:14px;font-weight:700;min-height:44px;cursor:pointer");
    b.onclick = openAbout;
    card.appendChild(b);
    return card;
  }

  function inject() {
    /* ① 更多菜单项（more-menu refresh 会重建菜单，缺失时补回） */
    var menu = document.getElementById("moreMenu");
    if (menu && !menu.querySelector("#aboutAuthorItem")) {
      var item = el("button", "ℹ️ 关于作者",
        "display:block;width:100%;text-align:left;background:none;border:0;color:#e2e8f0;" +
        "padding:12px 14px;font-size:15px;border-radius:10px;min-height:44px;cursor:pointer");
      item.id = "aboutAuthorItem";
      item.onclick = function (e) {
        e.stopPropagation();
        menu.style.display = "none";
        openAbout();
      };
      menu.appendChild(item);
    }
    /* ② 我的→设置 页面（与功能使用卡同一锚点，随页面滚动） */
    if (!document.querySelector("#root #authorSignCard")) {
      var els = [].slice.call(document.querySelectorAll("*")).filter(function (e) {
        return e.children.length <= 1 && (e.textContent || "").trim() === "外观模式";
      });
      if (els.length) {
        var sec = els[0].closest(".space-y-3") || els[0].parentElement;
        if (sec && !sec.querySelector("#authorSignCard")) sec.appendChild(signCard(false));
      }
    }
    /* ③ 设置中心面板末尾 */
    var h2 = [].slice.call(document.querySelectorAll("h2")).filter(function (e) {
      return e.textContent.indexOf("设置中心") >= 0;
    })[0];
    if (h2) {
      var panel = h2;
      while (panel && panel !== document.body && getComputedStyle(panel).position !== "fixed") panel = panel.parentElement;
      if (panel && panel !== document.body && !panel.querySelector("#authorSignCard")) {
        panel.appendChild(signCard(true));
      }
    }
  }

  inject();
  new MutationObserver(function () { inject(); })
    .observe(document.documentElement, { childList: true, subtree: true });
  window.__batch14 = { version: VERSION, author: AUTHOR, openAbout: openAbout };
})();
