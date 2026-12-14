/* 个人主页账号系统（本机账号）
   无后端：账号只存本机浏览器 localStorage，密码 SHA-256 加盐哈希存储，
   换设备/清缓存不同步，不是云端账号。无短信服务，不假装发验证码，
   用手机号或邮箱 + 密码注册登录。 */
(function () {
  "use strict";
  var UKEY = "acct_users_v1", SKEY = "acct_session_v1";
  function users() { try { return JSON.parse(localStorage.getItem(UKEY) || "{}"); } catch (e) { return {}; } }
  function saveUsers(u) { localStorage.setItem(UKEY, JSON.stringify(u)); }
  function session() { return localStorage.getItem(SKEY) || ""; }
  function me() { var p = session(); return p ? users()[p] : null; }
  function mask(p) { if(!p)return ""; if(p.indexOf("@")>0){var a=p.split("@");return a[0].slice(0,2)+"***@"+a[1];} return p.slice(0,3)+"****"+p.slice(-4); }
  function validPhone(p) { return /^1[3-9]\d{9}$/.test(p); }
  function validEmail(p) { return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(p); }
  function validId(p) { return validPhone(p) || validEmail(p); }
  function normId(p) { p=(p||"").trim(); return p.indexOf("@")>0 ? p.toLowerCase() : p; }
  function salt() { var a = new Uint8Array(8); crypto.getRandomValues(a); return Array.from(a).map(function (b) { return b.toString(16).padStart(2, "0"); }).join(""); }
  async function hash(pwd, s) {
    var data = new TextEncoder().encode(s + ":" + pwd);
    if (crypto.subtle) {
      var buf = await crypto.subtle.digest("SHA-256", data);
      return Array.from(new Uint8Array(buf)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
    }
    var h = 0; for (var i = 0; i < data.length; i++) h = (h * 31 + data[i]) >>> 0; return "fallback-" + h;
  }
  function el(tag, css, text) { var e = document.createElement(tag); if (css) e.style.cssText = css; if (text != null) e.textContent = text; return e; }
  var INP = "width:100%;box-sizing:border-box;background:#0f172a;color:#eef2ff;border:1px solid #26334d;border-radius:12px;padding:13px 14px;font-size:16px;margin:6px 0 12px";
  var BTN = "width:100%;background:#38bdf8;color:#082f49;border:0;border-radius:12px;padding:13px;font-size:16px;font-weight:700;cursor:pointer";
  var GHOST = "width:100%;background:#1b2740;color:#dbeafe;border:1px solid #2b3a5c;border-radius:12px;padding:12px;font-size:15px;cursor:pointer;margin-top:10px";

  var btn = el("button", "position:fixed;right:14px;top:calc(12px + env(safe-area-inset-top));z-index:9998;background:rgba(21,31,51,.92);color:#eef2ff;border:1px solid #2b3a5c;border-radius:999px;padding:6px 12px 6px 6px;font-size:14px;font-weight:700;display:flex;align-items:center;gap:8px;box-shadow:0 4px 16px rgba(0,0,0,.35);cursor:pointer");
  btn.id = "accountBtn";
  var panel = el("div", "position:fixed;inset:0;z-index:9999;background:#0b1220;color:#eef2ff;display:none;flex-direction:column;padding:20px;box-sizing:border-box;font-family:-apple-system,sans-serif;overflow:auto");
  panel.id = "accountPanel";
  var body = el("div", "max-width:480px;width:100%;margin:0 auto");
  panel.appendChild(body);

  function avatarNode(u, size) {
    if (u && u.avatar) { var img = el("img", "width:" + size + "px;height:" + size + "px;border-radius:50%;object-fit:cover"); img.src = u.avatar; return img; }
    var d = el("div", "width:" + size + "px;height:" + size + "px;border-radius:50%;background:#2563eb;color:#fff;display:flex;align-items:center;justify-content:center;font-size:" + Math.round(size * .42) + "px;font-weight:800", u && u.nick ? u.nick[0] : "👤");
    return d;
  }
  function refreshBtn() {
    var u = me(); btn.innerHTML = "";
    btn.appendChild(avatarNode(u, 28));
    btn.appendChild(el("span", "", u ? (u.nick || mask(session())) : "登录 / 注册"));
  }
  function msg(t, ok) { var m = body.querySelector(".acct-msg"); if (m) { m.textContent = t; m.style.color = ok ? "#4ade80" : "#f87171"; } }
  function head(title) {
    body.innerHTML = "";
    var row = el("div", "display:flex;align-items:center;justify-content:space-between;margin-bottom:8px");
    row.appendChild(el("div", "font-size:24px;font-weight:800", title));
    var x = el("button", "background:none;border:0;color:#94a3b8;font-size:22px;cursor:pointer", "✕");
    x.onclick = function () { panel.style.display = "none"; };
    row.appendChild(x); body.appendChild(row);
    body.appendChild(el("div", "font-size:13px;color:#fbbf24;line-height:1.6;margin-bottom:16px",
      "本机账号：只保存在这台设备的浏览器里，换设备/清缓存不会同步，不是云端账号。暂无短信验证码，用手机号或邮箱 + 密码登录。"));
    var m = el("div", "font-size:14px;min-height:20px;margin-bottom:8px"); m.className = "acct-msg"; body.appendChild(m);
  }
  function field(label, type, ph) {
    body.appendChild(el("label", "font-size:14px;color:#cbd5e1", label));
    var i = el("input", INP); i.type = type; i.placeholder = ph; if (type === "tel") { i.autocomplete = "username"; }
    body.appendChild(i); return i;
  }

  function showAuth(mode) {
    head(mode === "reg" ? "注册账号" : "登录账号");
    var phone = field("手机号或邮箱", "text", "11 位手机号 或 邮箱地址");
    var nick = mode === "reg" ? field("昵称（可空）", "text", "给自己起个名字") : null;
    var pwd = field("密码", "password", "至少 6 位");
    var pwd2 = mode === "reg" ? field("确认密码", "password", "再输一次") : null;
    var go = el("button", BTN, mode === "reg" ? "注册并登录" : "登录");
    go.onclick = async function () {
      var p = normId(phone.value), u = users();
      if (!validId(p)) return msg("请输入正确的手机号（11 位、1 开头）或邮箱地址");
      if (pwd.value.length < 6) return msg("密码至少 6 位");
      if (mode === "reg") {
        if (u[p]) return msg("这个账号已注册，请直接登录");
        if (pwd.value !== pwd2.value) return msg("两次密码不一致");
        var s = salt();
        u[p] = { nick: (nick.value.trim() || "用户" + (p.indexOf("@")>0 ? p.split("@")[0] : p.slice(-4))), avatar: "", salt: s, hash: await hash(pwd.value, s), created: Date.now() };
        saveUsers(u);
      } else {
        if (!u[p]) return msg("这个账号还没注册，先注册");
        if (await hash(pwd.value, u[p].salt) !== u[p].hash) return msg("密码不对");
      }
      localStorage.setItem(SKEY, p); refreshBtn(); showProfile();
    };
    body.appendChild(go);
    var sw = el("button", GHOST, mode === "reg" ? "已有账号，去登录" : "没有账号，去注册");
    sw.onclick = function () { showAuth(mode === "reg" ? "login" : "reg"); };
    body.appendChild(sw);
  }

  function showProfile() {
    var p = session(), u = me();
    if (!u) return showAuth("login");
    head("个人主页");
    var card = el("div", "background:#151f33;border-radius:20px;padding:22px;text-align:center;margin-bottom:16px");
    var av = avatarNode(u, 96); av.style.margin = "0 auto 12px"; card.appendChild(av);
    card.appendChild(el("div", "font-size:20px;font-weight:800", u.nick || "未设置昵称"));
    card.appendChild(el("div", "font-size:14px;color:#94a3b8;margin-top:4px", mask(p)));
    body.appendChild(card);

    var file = el("input"); file.type = "file"; file.accept = "image/*"; file.style.display = "none"; body.appendChild(file);
    var cropBox = el("div", "display:none;text-align:center;margin-bottom:16px");
    var canvas = el("canvas", "width:220px;height:220px;border-radius:50%;background:#0f172a;touch-action:none;cursor:grab");
    canvas.width = canvas.height = 440;
    var zoom = el("input", "width:100%;margin:12px 0"); zoom.type = "range"; zoom.min = "100"; zoom.max = "300"; zoom.value = "100";
    var saveAv = el("button", BTN, "保存头像");
    cropBox.appendChild(el("div", "font-size:14px;color:#cbd5e1;margin-bottom:10px", "拖动图片调整位置，滑杆缩放，圆形内为头像预览"));
    cropBox.appendChild(canvas); cropBox.appendChild(zoom); cropBox.appendChild(saveAv);
    body.appendChild(cropBox);
    var img = null, scale = 1, ox = 0, oy = 0, drag = null;
    function draw() {
      if (!img) return;
      var ctx = canvas.getContext("2d"), base = Math.max(440 / img.width, 440 / img.height) * scale;
      ctx.clearRect(0, 0, 440, 440);
      ctx.drawImage(img, (440 - img.width * base) / 2 + ox, (440 - img.height * base) / 2 + oy, img.width * base, img.height * base);
    }
    file.onchange = function () {
      var f = file.files[0]; if (!f) return;
      var url = URL.createObjectURL(f); img = new Image();
      img.onload = function () { scale = 1; ox = oy = 0; zoom.value = "100"; cropBox.style.display = "block"; draw(); };
      img.src = url;
    };
    zoom.oninput = function () { scale = zoom.value / 100; draw(); };
    canvas.onpointerdown = function (e) { drag = { x: e.clientX, y: e.clientY, ox: ox, oy: oy }; canvas.setPointerCapture(e.pointerId); };
    canvas.onpointermove = function (e) { if (drag) { ox = drag.ox + (e.clientX - drag.x) * 2; oy = drag.oy + (e.clientY - drag.y) * 2; draw(); } };
    canvas.onpointerup = function () { drag = null; };
    saveAv.onclick = function () {
      var out = el("canvas"); out.width = out.height = 256;
      out.getContext("2d").drawImage(canvas, 0, 0, 256, 256);
      var all = users(); all[p].avatar = out.toDataURL("image/jpeg", 0.85); saveUsers(all);
      refreshBtn(); showProfile(); msg("头像已保存", true);
    };
    var chAv = el("button", GHOST, "📷 从相册换头像"); chAv.onclick = function () { file.click(); }; body.appendChild(chAv);

    var nickIn = field("昵称", "text", "输入新昵称"); nickIn.value = u.nick || "";
    var saveNick = el("button", BTN, "保存昵称");
    saveNick.onclick = function () {
      var v = nickIn.value.trim(); if (!v) return msg("昵称不能为空");
      var all = users(); all[p].nick = v; saveUsers(all); refreshBtn(); showProfile(); msg("昵称已保存", true);
    };
    body.appendChild(saveNick);
    var out2 = el("button", GHOST + ";color:#f87171", "退出登录");
    out2.onclick = function () { localStorage.removeItem(SKEY); refreshBtn(); showAuth("login"); msg("已退出登录", true); };
    body.appendChild(out2);
  }

  btn.onclick = function () { panel.style.display = "flex"; me() ? showProfile() : showAuth("login"); };
  function mount() { document.body.appendChild(btn); document.body.appendChild(panel); refreshBtn(); }
  if (document.body) mount(); else document.addEventListener("DOMContentLoaded", mount);
  window.AccountSystem = { me: me, mask: mask, validPhone: validPhone, validEmail: validEmail, validId: validId };
})();
