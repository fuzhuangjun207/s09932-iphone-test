/* 「我的」页登录合并：移除右上角小头像按钮，访客大卡即登录入口；
   登录后大卡显示头像+昵称，点大卡进个人主页（换头像/昵称/退出）。 */
(function () {
  "use strict";
  function hideSmallBtn() {
    var b = document.getElementById("accountBtn");
    if (b) b.style.display = "none";
  }
  function findGuestCard() {
    var nodes = document.querySelectorAll("div,section,article");
    for (var i = 0; i < nodes.length; i++) {
      var t = nodes[i].textContent || "";
      if (t.indexOf("访客用户") >= 0 && t.indexOf("会员中心") >= 0 && nodes[i].children.length <= 6 && !nodes[i].querySelector("nav")) {
        // 取包含头像图标与文案的最小卡片容器
        var card = nodes[i];
        while (card.parentElement && (card.parentElement.textContent || "").indexOf("翻译次数") < 0 && card.offsetHeight < 90) card = card.parentElement;
        return card;
      }
    }
    return null;
  }
  function currentUser() {
    try {
      var s = localStorage.getItem("acct_session_v1") || "";
      var users = JSON.parse(localStorage.getItem("acct_users_v1") || "{}");
      return s && users[s] ? { id: s, u: users[s] } : null;
    } catch (e) { return null; }
  }
  function mask(p) {
    if (!p) return "";
    if (p.indexOf("@") > 0) { var a = p.split("@"); return a[0].slice(0, 2) + "***@" + a[1]; }
    return p.slice(0, 3) + "****" + p.slice(-4);
  }
  function openAccount() {
    var b = document.getElementById("accountBtn");
    if (b) { b.click(); return; }
    var p = document.getElementById("accountPanel");
    if (p) p.style.display = "flex";
  }
  function decorate(card) {
    if (!card || card.dataset.acctMerged) { update(card); return; }
    card.dataset.acctMerged = "1";
    card.style.cursor = "pointer";
    card.setAttribute("role", "button");
    card.title = "登录 / 个人主页";
    card.addEventListener("click", function (e) {
      // 切页/底部导航点击不误弹登录：只响应卡片内部、非按钮非导航的直接点击
      var t = e.target;
      if (!card.contains(t)) return;
      if (t.closest && t.closest("button,nav,[role='tab'],[role='navigation'],a")) return;
      if (card.querySelector("nav")) return;
      openAccount();
    });
    update(card);
  }
  function update(card) {
    if (!card) return;
    var cur = currentUser();
    var texts = card.querySelectorAll("*");
    texts.forEach(function (n) {
      if (n.children.length) return;
      var t = (n.textContent || "").trim();
      if (cur) {
        if (t === "访客用户") n.textContent = cur.u.nick || "我的账号";
        else if (/^免费版/.test(t)) n.textContent = mask(cur.id) + " · 点此管理头像与昵称";
      } else {
        if (t && t !== "访客用户" && /点此管理/.test(t)) n.textContent = "免费版 · 全部功能开放 · 点此登录";
      }
    });
    if (cur && cur.u.avatar) {
      var icon = card.querySelector("svg,img");
      if (icon && icon.tagName !== "IMG") {
        var img = document.createElement("img");
        img.src = cur.u.avatar;
        img.style.cssText = "width:64px;height:64px;border-radius:50%;object-fit:cover";
        icon.replaceWith(img);
      } else if (icon) icon.src = cur.u.avatar;
    }
    if (!cur) {
      var has = card.textContent.indexOf("点此登录") >= 0;
      if (!has) {
        texts.forEach(function (n) {
          if (!n.children.length && /^免费版/.test((n.textContent || "").trim()))
            n.textContent = "免费版 · 全部功能开放 · 点此登录（手机号/邮箱）";
        });
      }
    }
  }
  function tick() { hideSmallBtn(); decorate(findGuestCard()); }
  var mo = new MutationObserver(function () { tick(); });
  function start() {
    tick();
    mo.observe(document.body, { childList: true, subtree: true });
    setInterval(tick, 1500);
    window.addEventListener("storage", tick);
  }
  if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
})();
