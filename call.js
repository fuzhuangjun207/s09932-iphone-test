/* 软件内语音通话实时翻译：WebRTC + PeerJS 免费云信令
   普通电话声音系统不允许截取，此为软件内通话：双方打开同一链接即可。
   本地 Web Speech 识别 -> PeerJS data channel -> 对方端翻译成其语言显示双语字幕并可选朗读。 */
(function () {
  "use strict";
  var LANGS = [
    ["zh-CN", "中文"], ["en-US", "English"], ["ja-JP", "日本語"], ["ko-KR", "한국어"],
    ["fr-FR", "Français"], ["de-DE", "Deutsch"], ["es-ES", "Español"], ["ru-RU", "Русский"],
    ["pt-BR", "Português"], ["it-IT", "Italiano"], ["ar-SA", "العربية"], ["hi-IN", "हिन्दी"],
    ["th-TH", "ไทย"], ["vi-VN", "Tiếng Việt"], ["id-ID", "Bahasa Indonesia"]
  ];
  var peer = null, dataConn = null, mediaCall = null, localStream = null, recog = null;
  var myLang = localStorage.getItem("callMyLang") || "zh-CN";
  var speakOn = localStorage.getItem("callSpeak") !== "0";
  var inCall = false, muted = false, lastInterim = 0;
  var callMode = localStorage.getItem("callMode") === "video" ? "video" : "voice"; // voice=语音 video=视频(开摄像头)
  var camOn = true;

  function el(tag, css, text) {
    var e = document.createElement(tag);
    if (css) e.style.cssText = css;
    if (text != null) e.textContent = text;
    return e;
  }
  function shortLang(l) { return l.split("-")[0]; }

  var btn = el("button",
    "display:none!important;position:fixed;right:14px;bottom:150px;z-index:9998;background:#0ea5e9;color:#fff;border:0;" +
    "border-radius:999px;padding:10px 14px;font-size:14px;font-weight:700;box-shadow:0 4px 16px rgba(0,0,0,.35)",
    "📞 通话翻译");
  btn.id = "callTranslateBtn";

  var panel = el("div",
    "position:fixed;inset:0;z-index:9999;background:var(--bg,#e8f2f8);color:var(--text,#14304a);display:none;" +
    "flex-direction:column;padding:18px;padding-top:calc(18px + env(safe-area-inset-top));box-sizing:border-box;font-family:-apple-system,sans-serif;overflow:auto");
  panel.id = "callTranslatePanel";

  var title = el("div", "font-size:22px;font-weight:800;margin-bottom:6px", "📞 通话实时翻译");
  var notice = el("div", "font-size:13px;color:var(--dim,#41617e);background:var(--surface,#fbfdfe);border:1px solid var(--border,#3d7ca82e);border-radius:14px;padding:12px;line-height:1.6;margin-bottom:12px",
    "说明：普通电话的声音系统不允许截取，没法直接翻译。这是软件内通话——先选语音或视频（视频会打开摄像头），你创建房间把链接发给对方，对方打开链接加入，双方就能边通话边看双语字幕。语音识别需 Chrome / Safari，并允许麦克风（视频还需允许摄像头）。");
  var status = el("div", "font-size:14px;font-weight:600;color:var(--accent,#1f6fae);margin:8px 0;line-height:1.6", "未连接");
  status.id = "callStatus";

  var row1 = el("div", "display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:8px 0");
  var langSel = el("select", "font-size:16px;padding:10px;border-radius:10px;border:1px solid var(--border,#3d7ca82e);background:var(--surface,#fbfdfe);color:var(--text,#14304a)");
  langSel.id = "callMyLang";
  LANGS.forEach(function (l) {
    var o = el("option", "", l[1]); o.value = l[0];
    if (l[0] === myLang) o.selected = true;
    langSel.appendChild(o);
  });
  langSel.onchange = function () {
    myLang = langSel.value;
    localStorage.setItem("callMyLang", myLang);
    if (inCall) startRecog();
  };
  var speakLabel = el("label", "font-size:14px;display:flex;gap:6px;align-items:center");
  var speakChk = el("input"); speakChk.type = "checkbox"; speakChk.checked = speakOn; speakChk.id = "callSpeakChk";
  speakChk.onchange = function () { speakOn = speakChk.checked; localStorage.setItem("callSpeak", speakOn ? "1" : "0"); };
  speakLabel.appendChild(speakChk);
  speakLabel.appendChild(document.createTextNode("译文朗读"));
  row1.appendChild(el("span", "font-size:14px", "我说："));
  row1.appendChild(langSel);
  row1.appendChild(speakLabel);

  var modeRow = el("div", "display:flex;gap:8px;align-items:center;margin:8px 0");
  modeRow.appendChild(el("span", "font-size:14px", "通话方式："));
  function modeBtn(mode, text) {
    var b = el("button", "border:1px solid var(--border,#3d7ca82e);border-radius:999px;padding:10px 18px;font-size:15px;font-weight:700", text);
    b.id = mode === "video" ? "callModeVideoBtn" : "callModeVoiceBtn";
    b.onclick = function () { setMode(mode); };
    return b;
  }
  var voiceModeBtn = modeBtn("voice", "🎙 语音通话");
  var videoModeBtn = modeBtn("video", "📹 视频通话");
  modeRow.appendChild(voiceModeBtn); modeRow.appendChild(videoModeBtn);
  function paintMode() {
    [[voiceModeBtn, "voice"], [videoModeBtn, "video"]].forEach(function (pair) {
      var on = callMode === pair[1];
      pair[0].style.background = on ? "var(--accent,#1f6fae)" : "var(--surface,#fbfdfe)";
      pair[0].style.color = on ? "var(--on-accent,#fff)" : "var(--text,#14304a)";
    });
  }
  function setMode(mode) {
    callMode = mode;
    localStorage.setItem("callMode", mode);
    paintMode();
    if (!inCall) setStatus(mode === "video" ? "视频通话：创建/加入时将打开摄像头" : "语音通话：只开麦克风，不开摄像头");
  }
  paintMode();

  function bigBtn(text, bg, fg) {
    return el("button",
      "background:" + bg + ";color:" + (fg || "#fff") + ";border:1px solid var(--border,#3d7ca82e);border-radius:12px;padding:12px 16px;font-size:16px;font-weight:700", text);
  }
  var createBtn = bigBtn("创建房间", "var(--accent,#1f6fae)", "var(--on-accent,#fff)"); createBtn.id = "callCreateBtn";
  var copyBtn = bigBtn("复制邀请链接", "var(--surface-alt,#d8eaf4)", "var(--text,#14304a)"); copyBtn.id = "callCopyBtn"; copyBtn.style.display = "none";
  var roomInput = el("input", "font-size:16px;padding:12px;border-radius:12px;border:1px solid var(--border,#3d7ca82e);background:var(--surface,#fbfdfe);color:var(--text,#14304a);flex:1;min-width:140px");
  roomInput.placeholder = "输入房间号直接进（如 12345，双方输同一个号）或粘贴邀请链接"; roomInput.id = "callRoomInput";
  var joinBtn = bigBtn("进入房间", "#059669"); joinBtn.id = "callJoinBtn";
  var muteBtn = bigBtn("静音", "var(--surface-alt,#d8eaf4)", "var(--text,#14304a)"); muteBtn.id = "callMuteBtn"; muteBtn.style.display = "none";
  var camBtn = bigBtn("关摄像头", "var(--surface-alt,#d8eaf4)", "var(--text,#14304a)"); camBtn.id = "callCamBtn"; camBtn.style.display = "none";
  var hangBtn = bigBtn("挂断", "#dc2626"); hangBtn.id = "callHangBtn"; hangBtn.style.display = "none";
  var closeBtn = bigBtn("关闭", "var(--surface-alt,#d8eaf4)", "var(--text,#14304a)"); closeBtn.id = "callCloseBtn";

  var row2 = el("div", "display:flex;gap:8px;flex-wrap:wrap;margin:8px 0");
  row2.appendChild(createBtn); row2.appendChild(copyBtn); row2.appendChild(muteBtn); row2.appendChild(camBtn); row2.appendChild(hangBtn); row2.appendChild(closeBtn);
  var row3 = el("div", "display:flex;gap:8px;flex-wrap:wrap;margin:8px 0");
  row3.appendChild(roomInput); row3.appendChild(joinBtn);

  var roomInfo = el("div", "font-size:14px;color:var(--dim,#41617e);word-break:break-all;margin:6px 0");
  roomInfo.id = "callRoomInfo";
  var subs = el("div", "flex:1;overflow:auto;margin-top:10px;display:flex;flex-direction:column;gap:10px");
  subs.id = "callSubtitles";
  var remoteAudio = el("audio"); remoteAudio.autoplay = true; remoteAudio.playsInline = true; remoteAudio.id = "callRemoteAudio";
  var videoWrap = el("div", "position:relative;display:none;margin:8px 0;border-radius:16px;overflow:hidden;background:#0b1c2c;aspect-ratio:4/3;max-height:46vh;width:100%");
  videoWrap.id = "callVideoWrap";
  var remoteVideo = el("video", "width:100%;height:100%;object-fit:cover;display:block");
  remoteVideo.autoplay = true; remoteVideo.playsInline = true; remoteVideo.id = "callRemoteVideo";
  var localVideo = el("video", "position:absolute;right:10px;bottom:10px;width:28%;max-width:130px;aspect-ratio:3/4;object-fit:cover;border-radius:12px;border:2px solid rgba(255,255,255,.85);transform:scaleX(-1);background:#123");
  localVideo.autoplay = true; localVideo.playsInline = true; localVideo.muted = true; localVideo.id = "callLocalVideo";
  var videoHint = el("div", "position:absolute;left:10px;bottom:10px;color:#fff;font-size:13px;background:rgba(0,0,0,.45);border-radius:999px;padding:4px 10px", "等待对方画面…");
  videoHint.id = "callVideoHint";
  videoWrap.appendChild(remoteVideo); videoWrap.appendChild(localVideo); videoWrap.appendChild(videoHint);

  [title, notice, modeRow, row1, row2, row3, status, roomInfo, videoWrap, subs, remoteAudio].forEach(function (n) { panel.appendChild(n); });

  function setStatus(s) { status.textContent = s; }
  function addSub(who, original, translated) {
    var card = el("div", "background:var(--surface,#fbfdfe);border:1px solid var(--border,#3d7ca82e);border-radius:14px;padding:12px");
    card.appendChild(el("div", "font-size:12px;color:var(--dim,#41617e)", who));
    if (translated) card.appendChild(el("div", "font-size:20px;font-weight:700;line-height:1.5", translated));
    card.appendChild(el("div", "font-size:15px;color:var(--dim,#41617e);line-height:1.5", original));
    subs.appendChild(card);
    subs.scrollTop = subs.scrollHeight;
    return card;
  }

  function translate(text, from, to) {
    if (shortLang(from) === shortLang(to)) return Promise.resolve(text);
    var g = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=" + shortLang(from) +
      "&tl=" + shortLang(to) + "&dt=t&q=" + encodeURIComponent(text);
    return fetch(g).then(function (r) { return r.json(); }).then(function (j) {
      return (j[0] || []).map(function (s) { return s[0]; }).join("");
    }).catch(function () {
      var m = "https://api.mymemory.translated.net/get?q=" + encodeURIComponent(text) +
        "&langpair=" + shortLang(from) + "|" + shortLang(to);
      return fetch(m).then(function (r) { return r.json(); })
        .then(function (j) { return j.responseData.translatedText; });
    });
  }

  function speak(text, lang) {
    if (!speakOn || !text) return;
    try {
      if (window.TTSManager && window.TTSManager.speak) { window.TTSManager.speak(text, shortLang(lang)); return; }
    } catch (e) { /* fall through */ }
    try {
      var u = new SpeechSynthesisUtterance(text);
      u.lang = lang;
      speechSynthesis.speak(u);
    } catch (e) { /* no TTS available */ }
  }

  function onRemoteText(msg) {
    if (msg && msg.type === "renegotiate" && msg.sdp && mediaCall && mediaCall.peerConnection) {
      var pc = mediaCall.peerConnection;
      pc.setRemoteDescription(msg.sdp).then(function () { return pc.createAnswer(); })
        .then(function (ans) { return pc.setLocalDescription(ans); })
        .then(function () { if (dataConn && dataConn.open) dataConn.send({ type: "renegotiate-answer", sdp: pc.localDescription }); })
        .catch(function () {});
      return;
    }
    if (msg && msg.type === "renegotiate-answer" && msg.sdp && mediaCall && mediaCall.peerConnection) {
      mediaCall.peerConnection.setRemoteDescription(msg.sdp).catch(function () {});
      return;
    }
    if (!msg || msg.type !== "subtitle" || !msg.text) return;
    translate(msg.text, msg.lang || "en-US", myLang).then(function (tr) {
      addSub("对方", msg.text, tr);
      if (msg.final) speak(tr, myLang);
    }).catch(function () { addSub("对方（翻译失败）", msg.text, ""); });
  }

  function startRecog() {
    var R = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!R) { setStatus("此浏览器不支持语音识别，请用 Chrome / Safari 打开；通话语音仍可用。"); return; }
    stopRecog();
    recog = new R();
    recog.lang = myLang;
    recog.continuous = true;
    recog.interimResults = true;
    recog.onresult = function (ev) {
      for (var i = ev.resultIndex; i < ev.results.length; i++) {
        var res = ev.results[i];
        var text = res[0].transcript.trim();
        if (!text) continue;
        if (res.isFinal) {
          addSub("我", text, "");
          if (dataConn && dataConn.open) dataConn.send({ type: "subtitle", text: text, lang: myLang, final: true });
        } else if (Date.now() - lastInterim > 1200) {
          lastInterim = Date.now();
          if (dataConn && dataConn.open) dataConn.send({ type: "subtitle", text: text, lang: myLang, final: false });
        }
      }
    };
    recog.onend = function () { if (inCall && !muted) { try { recog.start(); } catch (e) {} } };
    recog.onerror = function (e) {
      if (e.error === "not-allowed") setStatus("麦克风/识别权限被拒绝，请在浏览器设置里允许。");
    };
    try { recog.start(); } catch (e) { /* already started */ }
  }
  function stopRecog() {
    if (recog) { var r = recog; recog = null; r.onend = null; try { r.stop(); } catch (e) {} }
  }

  function friendlyError(err) {
    var t = err && err.type;
    if (t === "peer-unavailable") return "找不到这个房间：房间号不对，或对方还没创建/已经离开。请核对房间号（双方要输同一个号），或让对方点「创建房间」后把邀请链接发给你。";
    if (t === "unavailable-id") return "房间号被占用，正在换一个重试…";
    if (t === "network" || t === "server-error" || t === "socket-error" || t === "socket-closed")
      return "连接服务器连不上（网络问题），请换个网络或稍后再试。";
    if (t === "browser-incompatible") return "此浏览器不支持通话，请用 Chrome / Safari 打开。";
    if (t === "invalid-id") return "房间号格式不对：应是 aitrans- 开头的一串，如 aitrans-abc123。";
    return "连接出错，请检查网络后重试。";
  }
  function parseRoom(raw) {
    var v = (raw || "").trim();
    if (!v) return "";
    var m = v.match(/[?&]call=([^&\s]+)/);
    if (m) { try { v = decodeURIComponent(m[1]); } catch (e) { v = m[1]; } }
    return v.trim();
  }
  function loadPeerJS() {
    if (window.Peer) return Promise.resolve();
    var sources = [
      "https://cdn.staticfile.org/peerjs/1.5.4/peerjs.min.js",
      "https://cdn.bootcdn.net/ajax/libs/peerjs/1.5.4/peerjs.min.js",
      "https://cdn.jsdelivr.net/npm/peerjs@1.5.4/dist/peerjs.min.js",
      "https://unpkg.com/peerjs@1.5.4/dist/peerjs.min.js"
    ];
    return new Promise(function (resolve, reject) {
      var i = 0;
      (function next() {
        if (window.Peer) { resolve(); return; }
        if (i >= sources.length) { reject(new Error("peerjs load failed")); return; }
        var sc = document.createElement("script");
        var done = false;
        var timer = setTimeout(function () { if (!done) { done = true; next(); } }, 8000);
        sc.src = sources[i++];
        sc.onload = function () { if (!done) { done = true; clearTimeout(timer); window.Peer ? resolve() : next(); } };
        sc.onerror = function () { if (!done) { done = true; clearTimeout(timer); next(); } };
        document.head.appendChild(sc);
      })();
    });
  }

  function getMic() {
    if (callMode !== "video") return navigator.mediaDevices.getUserMedia({ audio: true, video: false });
    return navigator.mediaDevices.getUserMedia({
      audio: true,
      video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } }
    }).catch(function (err) {
      // 摄像头被拒/不存在时降级纯语音,不让通话直接失败
      if (err && /NotAllowed|Permission|NotFound|Overconstrained/.test(err.name || "")) {
        setStatus("摄像头没打开（未允许或无摄像头），已改语音通话");
        return navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      }
      throw err;
    });
  }
  function showLocalVideo(stream) {
    var hasVideo = !!(stream && stream.getVideoTracks && stream.getVideoTracks().length);
    camOn = hasVideo;
    camBtn.textContent = hasVideo ? "关摄像头" : "开摄像头";
    if (hasVideo || callMode === "video") {
      videoWrap.style.display = "block";
      localVideo.srcObject = hasVideo ? stream : null;
      localVideo.style.display = hasVideo ? "block" : "none";
    }
  }
  function hideVideo() {
    videoWrap.style.display = "none";
    remoteVideo.srcObject = null;
    localVideo.srcObject = null;
    videoHint.textContent = "等待对方画面…";
    videoHint.style.display = "";
  }

  function wireData(conn) {
    dataConn = conn;
    conn.on("data", onRemoteText);
    conn.on("open", function () { setStatus("已连接，开始说话吧"); });
    conn.on("close", function () { setStatus("对方已断开"); });
  }
  function wireCall(call) {
    mediaCall = call;
    call.on("stream", function (stream) {
      remoteAudio.srcObject = stream;
      remoteAudio.play().catch(function () {});
      if (stream.getVideoTracks && stream.getVideoTracks().length) {
        videoWrap.style.display = "block";
        remoteVideo.srcObject = stream;
        remoteVideo.muted = true; // 声音走 remoteAudio,避免双份回声
        remoteVideo.play().catch(function () {});
        videoHint.style.display = "none";
      }
      setStatus("通话中 · 实时字幕翻译开启");
    });
    call.on("close", function () { setStatus("通话结束"); });
  }
  function setInCallUI(on) {
    inCall = on;
    muteBtn.style.display = on ? "" : "none";
    camBtn.style.display = on ? "" : "none";
    if (!on) hideVideo();
    hangBtn.style.display = on ? "" : "none";
    createBtn.style.display = on ? "none" : "";
    joinBtn.style.display = on ? "none" : "";
  }

  function makePeer(id) {
    return loadPeerJS().then(function () {
      return new Promise(function (resolve, reject) {
        peer = id ? new Peer(id) : new Peer();
        var opened = false;
        peer.on("open", function (pid) { opened = true; resolve(pid); });
        peer.on("error", function (err) {
          if (!opened) { reject(err); return; }
          if (err && err.type === "peer-unavailable") { failJoin(err); return; }
          setStatus(friendlyError(err));
        });
        peer.on("connection", wireData);
        peer.on("call", function (call) {
          getMic().then(function (stream) {
            localStream = stream;
            showLocalVideo(stream);
            call.answer(stream);
            wireCall(call);
            setInCallUI(true);
            startRecog();
          }).catch(function () { setStatus("需要允许麦克风才能通话"); });
        });
      });
    });
  }

  var inviteLink = "";
  createBtn.onclick = function () {
    setStatus("正在创建房间…");
    var room = "aitrans-" + Math.random().toString(36).slice(2, 8);
    makePeer(room).then(function (pid) {
      inviteLink = location.origin + location.pathname + "?call=" + encodeURIComponent(pid) + "&mode=" + callMode;
      roomInfo.textContent = "房间号：" + pid;
      copyBtn.style.display = "";
      setStatus("房间已创建，把邀请链接发给对方，等对方加入…");
      return getMic().then(function (stream) { localStream = stream; showLocalVideo(stream); }).catch(function () {});
    }).catch(function (err) {
      if (err && err.type === "unavailable-id") { setStatus(friendlyError(err)); createBtn.onclick(); return; }
      setStatus(err && err.type ? friendlyError(err) : "创建失败：通话组件加载或网络有问题，请换个网络稍后再试。");
    });
  };
  copyBtn.onclick = function () {
    var done = function () { setStatus("邀请链接已复制，发给对方打开即可"); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(inviteLink).then(done).catch(function () { prompt("复制邀请链接", inviteLink); });
    } else { prompt("复制邀请链接", inviteLink); }
  };
  var joinTimer = null;
  function failJoin(err) {
    if (joinTimer) { clearTimeout(joinTimer); joinTimer = null; }
    stopRecog();
    if (mediaCall) { try { mediaCall.close(); } catch (e) {} }
    if (dataConn) { try { dataConn.close(); } catch (e) {} }
    if (localStream) localStream.getTracks().forEach(function (t) { t.stop(); });
    if (peer) { try { peer.destroy(); } catch (e) {} }
    peer = dataConn = mediaCall = localStream = null;
    setInCallUI(false);
    setStatus(friendlyError(err));
  }
  function joinRoom(room) {
    roomInput.value = room;
    setStatus("正在进入房间 " + room + " …");
    joinBtn.disabled = true;
    makePeer(null).then(function () {
      var conn = peer.connect(room, { reliable: true });
      wireData(conn);
      joinTimer = setTimeout(function () {
        if (!inCall) failJoin({ type: "peer-unavailable" });
      }, 15000);
      conn.on("open", function () {
        if (joinTimer) { clearTimeout(joinTimer); joinTimer = null; }
        setInCallUI(true);
        setStatus("已连接，开始说话吧");
        startRecog();
      });
      return getMic();
    }).then(function (stream) {
      localStream = stream;
      showLocalVideo(stream);
      if (peer && !peer.destroyed) wireCall(peer.call(room, stream));
    }).catch(function (err) {
      if (err && err.name && /NotAllowed|Permission/.test(err.name + err.message))
        setStatus("需要允许麦克风才能通话，请在浏览器设置里允许后重试。");
      else if (err && err.type) setStatus(friendlyError(err));
      else setStatus("进入失败：通话组件加载或网络有问题，请换个网络稍后再试。");
      if (!inCall && peer) { try { peer.destroy(); } catch (e) {} peer = null; }
    }).then(function () { joinBtn.disabled = false; });
  }
  function normalizeRoom(raw) {
    var v = parseRoom(raw);
    if (!v) return "";
    if (/^aitrans-[a-z0-9]+$/i.test(v)) return v.toLowerCase();
    var code = v.toLowerCase().replace(/[^a-z0-9]/g, "");
    return code ? "aitrans-" + code : "";
  }
  // 输入房间号直接进:先到的人自动建房等待,后到的人自动加入;双方输同一个号即可
  function enterRoom() {
    var room = normalizeRoom(roomInput.value);
    if (!room) { setStatus("先输入房间号（如 12345，双方输同一个号），或点「创建房间」生成邀请链接。"); return; }
    roomInput.value = room.replace(/^aitrans-/, "");
    setStatus("正在进入房间 " + roomInput.value + " …");
    joinBtn.disabled = true;
    makePeer(room).then(function (pid) {
      inviteLink = location.origin + location.pathname + "?call=" + encodeURIComponent(pid) + "&mode=" + callMode;
      roomInfo.textContent = "房间号：" + roomInput.value + "（让对方也输这个号进入，或发邀请链接）";
      copyBtn.style.display = "";
      setStatus("已进入房间 " + roomInput.value + "，等对方输同一个房间号进来…");
      joinBtn.disabled = false;
      return getMic().then(function (stream) { localStream = stream; showLocalVideo(stream); }).catch(function () {});
    }).catch(function (err) {
      joinBtn.disabled = false;
      if (err && err.type === "unavailable-id") {
        // 房间已有人建好 -> 直接加入
        if (peer) { try { peer.destroy(); } catch (e) {} peer = null; }
        joinRoom(room);
        return;
      }
      setStatus(err && err.type ? friendlyError(err) : "进入失败：通话组件加载或网络有问题，请换个网络稍后再试。");
      if (peer) { try { peer.destroy(); } catch (e) {} peer = null; }
    });
  }
  joinBtn.onclick = enterRoom;
  roomInput.addEventListener("keydown", function (e) { if (e.key === "Enter") enterRoom(); });
  muteBtn.onclick = function () {
    muted = !muted;
    if (localStream) localStream.getAudioTracks().forEach(function (t) { t.enabled = !muted; });
    muteBtn.textContent = muted ? "取消静音" : "静音";
    if (muted) stopRecog(); else if (inCall) startRecog();
  };
  camBtn.onclick = function () {
    var tracks = localStream ? localStream.getVideoTracks() : [];
    if (tracks.length) {
      camOn = !camOn;
      tracks.forEach(function (t) { t.enabled = camOn; });
      camBtn.textContent = camOn ? "关摄像头" : "开摄像头";
      localVideo.style.display = camOn ? "block" : "none";
      setStatus(camOn ? "摄像头已开" : "摄像头已关（对方看不到你，语音字幕照常）");
      return;
    }
    // 语音通话中途开摄像头:取视频轨加入现有连接并重新协商
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } } })
      .then(function (vs) {
        var track = vs.getVideoTracks()[0];
        if (!track) return;
        if (!localStream) localStream = vs; else localStream.addTrack(track);
        callMode = "video"; localStorage.setItem("callMode", "video"); paintMode();
        showLocalVideo(localStream);
        var pc = mediaCall && mediaCall.peerConnection;
        if (pc && pc.addTrack) {
          pc.addTrack(track, localStream);
          return pc.createOffer().then(function (offer) { return pc.setLocalDescription(offer); }).then(function () {
            if (dataConn && dataConn.open) dataConn.send({ type: "renegotiate", sdp: pc.localDescription });
          });
        }
      })
      .then(function () { setStatus("摄像头已开"); })
      .catch(function () { setStatus("摄像头没打开：请允许摄像头权限后重试"); });
  };
  hangBtn.onclick = function () {
    stopRecog();
    if (mediaCall) mediaCall.close();
    if (dataConn) dataConn.close();
    if (localStream) localStream.getTracks().forEach(function (t) { t.stop(); });
    if (peer) peer.destroy();
    peer = dataConn = mediaCall = localStream = null;
    setInCallUI(false);
    setStatus("已挂断");
  };
  closeBtn.onclick = function () { panel.style.display = "none"; };
  btn.onclick = function () { panel.style.display = "flex"; };

  function mount() {
    document.body.appendChild(btn);
    document.body.appendChild(panel);
    var params = new URLSearchParams(location.search);
    var q = params.get("call");
    if (q) {
      panel.style.display = "flex";
      roomInput.value = q.replace(/^aitrans-/, "");
      if (params.get("mode") === "video" || params.get("mode") === "voice") setMode(params.get("mode"));
      setStatus("已填好房间号，选好通话方式和你的语言，点「进入房间」开始" + (callMode === "video" ? "视频" : "语音") + "通话");
    }
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount);

  window.CallTranslate = { open: function () { panel.style.display = "flex"; }, _translate: translate };
})();
