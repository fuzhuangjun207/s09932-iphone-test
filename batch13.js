/* batch13 v58: 所有全屏面板左上角返回箭头
   通用注入：扫描可见的全屏 fixed 面板，在其左上角（文档流内 sticky，
   随面板滚动吸附顶部、不悬浮挡正文）插入「‹ 返回」。
   点击优先触发面板原有关闭按钮（保留停摄像头/麦克风等清理逻辑），
   没有关闭按钮或点后仍未关时直接隐藏面板。 */
(function () {
  "use strict";
  var SEL = 'body>div,body>section,#pv-panel,.pl-panel,.p0panel,#proPanel,' +
            '[style*="position:fixed"],[style*="position: fixed"]';

  function isVisible(el) {
    var cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") return false;
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }
  function isFullscreen(el) {
    var cs = getComputedStyle(el);
    if (cs.position !== "fixed") return false;
    if (cs.pointerEvents === "none") return false; /* pv-root 等容器 */
    if (el.classList && el.classList.contains("pl-mask")) return false; /* 遮罩本身，面板在其内 */
    var r = el.getBoundingClientRect();
    return r.width >= window.innerWidth * 0.9 && r.height >= window.innerHeight * 0.8;
  }
  function findClose(panel, selfBtn) {
    var btns = panel.querySelectorAll("button");
    var fallback = null;
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      if (b === selfBtn || b.classList.contains("b13-back")) continue;
      var t = (b.textContent || "").trim();
      var label = b.getAttribute("aria-label") || "";
      var id = b.id || "";
      var exact = t === "关闭" || t === "✕" || t === "×" || t === "✕ 关闭" || label === "关闭";
      if (exact && isVisible(b)) return b;
      if (!fallback && /close/i.test(id) && isVisible(b)) fallback = b;
    }
    return fallback;
  }
  function hidePanel(panel) {
    panel.style.display = "none";
    var p = panel.parentElement;
    if (p && p.classList && p.classList.contains("pl-mask")) p.classList.remove("pl-open");
  }
  function addBack(panel) {
    if (panel.querySelector(":scope > .b13-back")) return;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "b13-back";
    btn.textContent = "‹ 返回";
    btn.setAttribute("aria-label", "返回");
    btn.style.cssText =
      "position:sticky;top:calc(env(safe-area-inset-top,0px) + 4px);z-index:6;" +
      "align-self:flex-start;display:inline-flex;align-items:center;" +
      "margin:0 0 10px;background:rgba(30,41,59,.94);color:#fff;" +
      "border:1px solid rgba(148,163,184,.45);border-radius:999px;" +
      "padding:8px 16px 8px 12px;font-size:16px;font-weight:700;line-height:1.2;" +
      "min-height:44px;cursor:pointer;box-shadow:0 2px 10px rgba(0,0,0,.3)";
    btn.addEventListener("click", function () {
      var close = findClose(panel, btn);
      if (close) close.click();
      setTimeout(function () {
        if (document.contains(panel) && isVisible(panel) && isFullscreen(panel)) hidePanel(panel);
      }, 80);
    });
    panel.insertBefore(btn, panel.firstChild);
  }
  var scanning = false;
  function scan() {
    if (scanning) return;
    scanning = true;
    try {
      var els = document.querySelectorAll(SEL);
      for (var i = 0; i < els.length; i++) {
        var el = els[i];
        if (el.id === "root") continue;
        if (isVisible(el) && isFullscreen(el)) addBack(el);
      }
    } catch (e) { /* 单个面板异常不影响其他 */ }
    scanning = false;
  }
  var timer = null;
  function schedule() {
    if (timer) return;
    timer = setTimeout(function () { timer = null; scan(); }, 120);
  }
  function start() {
    scan();
    try {
      new MutationObserver(schedule).observe(document.body, {
        childList: true, subtree: true, attributes: true, attributeFilter: ["style", "class"]
      });
    } catch (e) {}
    setInterval(scan, 1500); /* 兜底：innerHTML 重渲染后补回 */
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
