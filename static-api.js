/* Static GitHub Pages edition: browser-local implementation of /api/actions.
   Translation: MyMemory free API, Google gtx fallback. Data: localStorage. */
(function () {

  /* --- Simplified Chinese only (user requirement: 全部简体) ---
     Sources of traditional characters: Whisper/browser recognition,
     MyMemory/Google returning zh-TW variants, reverse-geocode city
     names, and the selectable zh-TW language. Convert at the output
     layer with OpenCC (opencc-t2cn.js, loaded before this file);
     Chinese target language is pinned to zh-CN. Strings containing
     Japanese kana are left untouched so Japanese text is not altered. */
  var __t2s = null;
  try { if (window.OpenCC) __t2s = window.OpenCC.Converter({ from: "tw", to: "cn" }); } catch (e) {}
  function toSimplified(s) {
    if (typeof s !== "string" || !s) return s;
    if (!/[\u4e00-\u9fff]/.test(s)) return s;
    if (/[\u3040-\u30ff]/.test(s)) return s; /* Japanese: leave as-is */
    if (__t2s) { try { return __t2s(s); } catch (e) {} }
    return s;
  }
  window.toSimplified = toSimplified;
  function simpDeep(v, key) {
    if (typeof v === "string") {
      if (/^(audioBase64|dataBase64|id|url|sourceUrl|createdAt|updatedAt)$/.test(key || "")) return v;
      if (/^(zh-TW|cht)$/.test(v)) return "zh-CN";
      return toSimplified(v);
    }
    if (Array.isArray(v)) return v.map(function (x) { return simpDeep(x, key); });
    if (v && typeof v === "object") {
      var o = {}; for (var k in v) o[k] = simpDeep(v[k], k); return o;
    }
    return v;
  }
  /* Interface text from other modules (pro/call/weather cards) that
     bypass /api/actions: convert displayed text nodes to simplified. */
  (function () {
    var busy = false;
    function convNode(n) {
      if (n.nodeType === 3) {
        var v = n.nodeValue;
        if (v && /[\u4e00-\u9fff]/.test(v)) { var c = toSimplified(v); if (c !== v) n.nodeValue = c; }
      } else if (n.nodeType === 1 && !/^(SCRIPT|STYLE|TEXTAREA|INPUT)$/.test(n.tagName)) {
        ["placeholder", "title", "aria-label"].forEach(function (at) {
          var v = n.getAttribute && n.getAttribute(at);
          if (v && /[\u4e00-\u9fff]/.test(v)) n.setAttribute(at, toSimplified(v));
        });
        for (var i = 0; i < n.childNodes.length; i++) convNode(n.childNodes[i]);
      }
    }
    function start() {
      if (!document.body || busy) return; busy = true;
      convNode(document.body); document.title = toSimplified(document.title);
      new MutationObserver(function (muts) {
        muts.forEach(function (m) {
          if (m.type === "characterData") convNode(m.target);
          else m.addedNodes.forEach(convNode);
        });
      }).observe(document.body, { childList: true, subtree: true, characterData: true });
    }
    if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
  })();
  /* --- Real-audio TTS: Baidu gettts direct MP3 (Google fallback) ---
     App expects {ok,audioBase64} and plays a blob: URL. Google TTS has
     no CORS header so fetch() cannot read it, but an <audio> element can
     play it cross-origin. synthesizeSpeech returns a tiny silent MP3 as
     placeholder and queues the real TTS URL; createObjectURL maps the
     resulting blob: URL to the TTS URL, and the media src setter swaps
     it in at play time. Queue order matches parallel segment synthesis. */
  var ttsQueue = [], ttsMap = {};
  var origCreateObjectURL = URL.createObjectURL.bind(URL);
  URL.createObjectURL = function (blob) {
    var u = origCreateObjectURL(blob);
    if (ttsQueue.length && blob && /audio/.test(blob.type || "")) ttsMap[u] = ttsQueue.shift();
    return u;
  };
  try {
    var srcDesc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "src");
    if (srcDesc && srcDesc.set) {
      Object.defineProperty(HTMLMediaElement.prototype, "src", {
        get: srcDesc.get,
        set: function (v) { var m = ttsMap[v]; if (m) { try { this.referrerPolicy = "no-referrer"; } catch (e) {} this.__ttsMeta = m; this.__ttsGen = (this.__ttsGen || 0) + 1; srcDesc.set.call(this, m.url); return; } if (typeof v === "string" && /gettts|translate_tts|dictvoice/.test(v)) { this.__ttsMeta = metaFromUrl(v); this.__ttsGen = (this.__ttsGen || 0) + 1; try { this.referrerPolicy = "no-referrer"; } catch (e) {} } else { this.__ttsMeta = null; } srcDesc.set.call(this, v); },
        configurable: true,
      });
    }
  } catch (e) {}
  var TTS_LANG = { zh: "zh-CN", yue: "yue", tl: "fil", he: "iw", jw: "jw", "zh-TW": "zh-CN" };
  /* Baidu TTS is reachable on China networks (Google is not).
     Verified 200 audio/mpeg for lan=zh/en/jp/kor; other lan values
     return 403, so unsupported languages fall back to Google. */
  /* Cantonese (yue) deliberately has NO Baidu mapping: lan=zh is Mandarin
     audio and must never be used to read Cantonese text. Cantonese is
     spoken only by a real Cantonese system voice (see pickCantoneseVoice);
     with no such voice it is reported unavailable, never downgraded. */
  var BAIDU_LAN = { zh: "zh", "zh-TW": "zh", en: "en", ja: "jp", ko: "kor" };
  function ttsUrl(text, lang, speed) {
    if (/^(yue|zh-hk)/i.test(lang || "")) return ""; /* no cloud URL for Cantonese: system voice only */
    var lan = BAIDU_LAN[lang || "en"];
    if (lan) {
      var spd = Math.min(7, Math.max(2, Math.round(4 * (speed || 100) / 100)));
      return "https://fanyi.baidu.com/gettts?lan=" + lan +
        "&text=" + encodeURIComponent(text.slice(0, 200)) +
        "&spd=" + spd + "&source=web";
    }
    var tl = TTS_LANG[lang] || lang || "en";
    var sp = Math.min(1, Math.max(0.24, (speed || 100) / 100));
    return "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=" +
      encodeURIComponent(tl) + "&ttsspeed=" + sp + "&q=" + encodeURIComponent(text.slice(0, 200));
  }

  /* --- Playback reliability guardian ---
     Intermittent silence causes: Baidu TTS throttling/timeouts, play()
     AbortError when a new segment replaces src, async autoplay rejection,
     and no retry in the App path. Wrap play(): watchdog 4s, retry the
     primary URL twice (cache-busted), then Youdao (en) / Google, finally
     speechSynthesis. Generation counter makes interruption clean. */
  function ttsUrls(text, lang, speed) {
    if (/^(yue|zh-hk)/i.test(lang || "")) return []; /* never build Mandarin/Google fallback URLs for Cantonese */
    var primary = ttsUrl(text, lang, speed);
    var urls = [primary, primary + (primary.indexOf("?") >= 0 ? "&" : "?") + "_r=1"];
    if ((lang || "en") === "en") urls.push("https://dict.youdao.com/dictvoice?audio=" + encodeURIComponent(text.slice(0, 200)) + "&type=2");
    var g = "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=" + encodeURIComponent(TTS_LANG[lang] || lang || "en") + "&q=" + encodeURIComponent(text.slice(0, 200));
    if (urls.indexOf(g) < 0) urls.push(g);
    return urls;
  }
  function makeMeta(text, lang, speed) { return { text: text, lang: lang || "en", speed: speed, urls: ttsUrls(text, lang, speed), url: ttsUrl(text, lang, speed) }; }
  function metaFromUrl(v) {
    try { var u = new URL(v); var text = u.searchParams.get("text") || u.searchParams.get("q") || u.searchParams.get("audio") || "";
      var lan = u.searchParams.get("lan") || u.searchParams.get("tl") || "en";
      var lang = { zh: "zh", en: "en", jp: "ja", kor: "ko" }[lan] || lan;
      var m = makeMeta(text, lang, 100); m.url = v; m.urls = [v].concat(m.urls.slice(1)); return m;
    } catch (e) { return { text: "", lang: "en", urls: [v], url: v }; }
  }
  function ttsToast(msg) {
    try { var d = document.getElementById("tts-toast"); if (!d) { d = document.createElement("div"); d.id = "tts-toast";
      d.style.cssText = "position:fixed;left:50%;transform:translateX(-50%);bottom:110px;z-index:9999;background:rgba(15,23,42,.92);color:#fff;border-radius:999px;padding:8px 16px;font-size:14px";
      document.body.appendChild(d); } d.textContent = msg; d.style.display = "block";
      clearTimeout(d.__t); d.__t = setTimeout(function () { d.style.display = "none"; }, 2600); } catch (e) {}
  }

  /* A voice counts as Cantonese only if its language tag is a Cantonese
     tag (yue*, zh-yue*, zh-HK, *-Hant-HK) or its name explicitly says
     Cantonese / Sin-ji (the iOS Cantonese voice). A zh-CN Mandarin voice
     such as Ting-Ting NEVER qualifies, however natural it sounds. */
  function isCantoneseVoice(v) {
    var lang = String((v && v.lang) || "").toLowerCase().replace(/_/g, "-");
    var name = String((v && v.name) || "").toLowerCase();
    if (/^(yue|zh-yue)(-|$)/.test(lang)) return true;
    if (lang === "zh-hk" || /^(zh|yue)-hant-hk$/.test(lang)) return true;
    if (/sin-?ji|cantonese|粵語|粤语|廣東話|广东话/.test(name)) return true;
    return false;
  }
  function pickCantoneseVoice() {
    try {
      var pool = (speechSynthesis.getVoices() || []).filter(isCantoneseVoice);
      if (!pool.length) return null;
      var score = function (v) {
        var lang = String(v.lang || "").toLowerCase(), n = String(v.name || "").toLowerCase(), s = 0;
        if (/^yue/.test(lang)) s += 40;
        if (lang === "zh-hk") s += 35;
        if (/sin-?ji/.test(n)) s += 30;
        if (/premium|enhanced|neural|natural/.test(n)) s += 20;
        if (v.localService) s += 5;
        return s;
      };
      pool.sort(function (a, b) { return score(b) - score(a); });
      return pool[0];
    } catch (e) { return null; }
  }
  function voiceInfo(v) {
    return v ? { name: v.name || "", lang: v.lang || "", voiceURI: v.voiceURI || "", localService: !!v.localService, default: !!v.default } : null;
  }
  function pickNaturalVoice(lang) {
    try {
      if (/^(yue|zh-hk)/i.test(lang || "")) return pickCantoneseVoice();
      var vs = speechSynthesis.getVoices() || [];
      var want = { zh: "zh", en: "en", ja: "ja", ko: "ko" }[lang] || lang;
      var pool = vs.filter(function (v) { return (v.lang || "").toLowerCase().indexOf(want) === 0; });
      /* Mandarin pool must exclude Cantonese voices (zh-HK / Sin-ji),
         otherwise "Mandarin" reading could silently become Cantonese. */
      if (want === "zh") pool = pool.filter(function (v) { return !isCantoneseVoice(v); });
      if (!pool.length && want !== "zh") pool = vs;
      var score = function (v) {
        var n = (v.name || "").toLowerCase(), s = 0;
        if (/xiaoxiao|yunxi|tingting|meijia|siri/.test(n)) s += 50;
        if (/premium|enhanced|neural|natural/.test(n)) s += 40;
        if (/google/.test(n)) s += 20;
        if (v.localService) s += 5;
        return s;
      };
      pool.sort(function (a, b) { return score(b) - score(a); });
      return pool[0] || null;
    } catch (e) { return null; }
  }
  function synthFallback(el, meta, gen) {
    ttsToast("朗读重试中…");
    if (!window.speechSynthesis || !meta.text) { el.dispatchEvent(new Event("ended")); return; }
    try { speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(meta.text);
      var isYueFb = /^(yue|zh-hk)/i.test(meta.lang || "");
      var nv = pickNaturalVoice(meta.lang);
      if (isYueFb && !nv) { ttsToast("当前设备没有可用的粤语语音，未改用普通话朗读"); el.dispatchEvent(new Event("ended")); return; }
      u.lang = isYueFb ? (nv.lang || "zh-HK") : meta.lang === "en" ? ((window.__voiceCtl && window.__voiceCtl.accent()) || "en-US") : ({ zh: "zh-CN", ja: "ja-JP", ko: "ko-KR" }[meta.lang] || meta.lang);
      u.rate = Math.min(1.15, Math.max(0.85, (meta.speed || 100) / 100)); u.pitch = 1; if (nv) u.voice = nv;
      var done = false;
      u.onstart = function () { if (gen === el.__ttsGen) el.dispatchEvent(new Event("playing")); };
      u.onend = u.onerror = function () { if (!done && gen === el.__ttsGen) { done = true; el.dispatchEvent(new Event("ended")); } };
      speechSynthesis.speak(u);
      setTimeout(function () { if (!done && gen === el.__ttsGen && !speechSynthesis.speaking) { done = true; ttsToast("朗读失败，请点「再听一遍」"); el.dispatchEvent(new Event("ended")); } }, 6000);
    } catch (e) { el.dispatchEvent(new Event("ended")); }
  }
  var origPlay = HTMLMediaElement.prototype.play;
  function attemptPlay(el, meta, gen, n) {
    return new Promise(function (resolve) {
      var settled = false;
      function cleanup() { el.removeEventListener("playing", onPlay); el.removeEventListener("error", onErr, true); clearTimeout(wd); }
      function onPlay() { if (gen !== el.__ttsGen || settled) return; settled = true; cleanup(); resolve(); }
      function fail() { if (settled) return; settled = true; cleanup();
        if (gen !== el.__ttsGen) { resolve(); return; }
        if (n < meta.urls.length - 1) { ttsToast("朗读重试中…");
          setTimeout(function () { if (gen !== el.__ttsGen) { resolve(); return; }
            try { el.pause(); } catch (e) {}
            srcDesc.set.call(el, meta.urls[n + 1]); try { el.load(); } catch (e) {}
            attemptPlay(el, meta, gen, n + 1).then(resolve); }, 350 * (n + 1));
        } else { synthFallback(el, meta, gen); resolve(); } }
      function onErr() { fail(); }
      el.addEventListener("playing", onPlay); el.addEventListener("error", onErr, true);
      var wd = setTimeout(function () { if (el.paused) fail(); }, 4000);
      try { el.referrerPolicy = "no-referrer"; el.preload = "auto"; } catch (e) {}
      var p; try { p = origPlay.call(el); } catch (e) { fail(); return; }
      if (p && p.catch) p.catch(function (e) {
        if (e && e.name === "AbortError" && gen !== el.__ttsGen) { settled = true; cleanup(); resolve(); }
        else fail(); });
    });
  }
  HTMLMediaElement.prototype.play = function () {
    var meta = this.__ttsMeta;
    if (!meta) return origPlay.call(this);
    if (window.speechSynthesis && speechSynthesis.speaking) speechSynthesis.cancel();
    var gen = this.__ttsGen || 0;
    return attemptPlay(this, meta, gen, 0);
  };
  var SILENT_MP3_B64 = "SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjYyLjEyLjEwMgAAAAAAAAAAAAAA//OEwAAAAAAAAAAAAEluZm8AAAAPAAAABwAAA2AAVVVVVVVVVVVVVVVVVVVxcXFxcXFxcXFxcXFxcY6Ojo6Ojo6Ojo6Ojo6Oqqqqqqqqqqqqqqqqqqqqx8fHx8fHx8fHx8fHx8fj4+Pj4+Pj4+Pj4+Pj4///////////////////AAAAAExhdmM2Mi4yOAAAAAAAAAAAAAAAACQEIAAAAAAAAANgmVDIXAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA//NExAAAAANIAAAAAExBTUUzLjEwMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVTEFNRTMu//NExFMAAANIAAAAADEwMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVTEFNRTMu//NExKYAAANIAAAAADEwMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVTEFNRTMu//NExKwAAANIAAAAADEwMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVTEFNRTMu//NExKwAAANIAAAAADEwMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV//NExKwAAANIAAAAAFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV//NExKwAAANIAAAAAFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV";

  /* ---- Echo guard + recognition language lock ----
     Bug: user speaks Chinese, recognition flips to English and the mic
     re-captures the TTS playback, creating an echo loop ("So you're
     like, I'm not a teacher"). Fixes: (1) recognition language locked
     to Chinese by default (toggle in More menu: 中文/English/自动);
     auto mode only switches after 2 consecutive high-confidence
     results in the new language. (2) Recognition is aborted while TTS
     plays and start() is deferred until 900ms after playback ends.
     (3) Final transcripts highly similar to recently spoken TTS text
     are dropped as echo. */
  var EchoGuard = (function () {
    var mode = "zh";
    try { mode = localStorage.getItem("recog-lang-mode") || "zh"; } catch (e) {}
    if (["zh", "en", "auto"].indexOf(mode) < 0) mode = "zh";
    var speaking = false, guardUntil = 0, spoken = [], active = [], pendingLang = null, pendingCount = 0, autoLang = "zh-CN";
    function norm(s) { return (s || "").toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff]/g, ""); }
    function bigrams(s) { var m = {}; for (var i = 0; i < s.length - 1; i++) m[s.substr(i, 2)] = 1; return m; }
    function similarity(a, b) {
      a = norm(a); b = norm(b);
      if (!a || !b) return 0;
      if (a === b) return 1;
      if (a.length > 4 && b.indexOf(a) >= 0) return 0.95;
      if (b.length > 4 && a.indexOf(b) >= 0) return 0.95;
      var A = bigrams(a), B = bigrams(b), hit = 0, total = 0, k;
      for (k in A) { total++; if (B[k]) hit++; }
      for (k in B) total++;
      return total ? (2 * hit) / total : 0;
    }
    var recentFinals = [];
    function collapseRepeat(text) {
      /* "out out" / "hello hello" / "你好你好": whole transcript is the
         same unit repeated 2-3 times -> return the single unit */
      var t = (text || "").trim().replace(/\s+/g, " ");
      var words = t.split(" ");
      if (words.length >= 2 && words.length <= 6) {
        for (var n = 1; n <= words.length / 2; n++) {
          if (words.length % n) continue;
          var unit = words.slice(0, n).join(" ").toLowerCase(), ok = true;
          for (var i = n; i < words.length; i += n)
            if (words.slice(i, i + n).join(" ").toLowerCase() !== unit) { ok = false; break; }
          if (ok) return words.slice(0, n).join(" ");
        }
      }
      var c = norm(t);
      for (var k = 1; k <= c.length / 2; k++) {
        if (c.length % k) continue;
        var u = c.substr(0, k), rep = true;
        for (var j = k; j < c.length; j += k) if (c.substr(j, k) !== u) { rep = false; break; }
        if (rep && k >= 2) return u;
      }
      return null;
    }
    function isEcho(text) {
      var nowMs = Date.now();
      spoken = spoken.filter(function (s) { return nowMs - s.at < 20000; });
      var unit = collapseRepeat(text);
      var probe = unit || text;
      for (var i = 0; i < spoken.length; i++) {
        if (similarity(probe, spoken[i].text) >= 0.55) return true;
        /* short echo word ("out") contained in recently spoken TTS */
        var pn = norm(probe), sn = norm(spoken[i].text);
        if (pn.length >= 2 && pn.length <= 12 && sn.indexOf(pn) >= 0) return true;
      }
      /* repeated phrase with no matching TTS is still an echo artifact
         when it exactly repeats a short unit ("out out") */
      if (unit && norm(unit).length <= 12) return true;
      return false;
    }
    function isDuplicateFinal(text) {
      var nowMs = Date.now(), key = norm(text);
      if (!key) return false;
      recentFinals = recentFinals.filter(function (f) { return nowMs - f.at < 8000; });
      for (var i = 0; i < recentFinals.length; i++)
        if (recentFinals[i].key === key) return true;
      recentFinals.push({ key: key, at: nowMs });
      return false;
    }
    function noteSpoken(text) {
      if (text && text.trim()) spoken.push({ text: text.trim(), at: Date.now() });
      if (spoken.length > 8) spoken.shift();
    }
    function setSpeaking(on) {
      if (on) {
        speaking = true; guardUntil = Date.now() + 60000;
        active.slice().forEach(function (r) { try { r.__echoAbort(); } catch (e) {} });
      } else if (speaking) {
        speaking = false; guardUntil = Date.now() + 900;
      }
    }
    function blocked() { return speaking || Date.now() < guardUntil; }
    function lockedLang(proposed) {
      if (window.__forceZhRecog) return "zh-CN"; /* 玉山话开麦强制中文识别 */
      if (mode === "zh") return "zh-CN";
      if (mode === "en") return "en-US";
      return autoLang;
    }
    function observeResult(text, confidence) {
      if (mode !== "auto" || !text) return;
      var lang = /[\u4e00-\u9fff]/.test(text) ? "zh-CN" : /^[a-zA-Z\s.,'?!-]+$/.test(text.trim()) ? "en-US" : null;
      if (!lang || lang === autoLang) { pendingLang = null; pendingCount = 0; return; }
      if (confidence != null && confidence > 0 && confidence < 0.6) return;
      if (pendingLang === lang) pendingCount++; else { pendingLang = lang; pendingCount = 1; }
      if (pendingCount >= 2) { autoLang = lang; pendingLang = null; pendingCount = 0; }
    }
    /* Track TTS playback (audio element + speechSynthesis) */
    document.addEventListener("playing", function (e) {
      var el = e.target;
      if (el && el.__ttsMeta) { noteSpoken(el.__ttsMeta.text); setSpeaking(true); }
    }, true);
    ["ended", "pause", "error"].forEach(function (ev) {
      document.addEventListener(ev, function (e) {
        if (e.target && e.target.__ttsMeta) setSpeaking(false);
      }, true);
    });
    try {
      if (window.speechSynthesis) {
        var origSpeak = speechSynthesis.speak.bind(speechSynthesis);
        speechSynthesis.speak = function (u) {
          noteSpoken(u && u.text); setSpeaking(true);
          var done = function () { setSpeaking(false); };
          if (u) { var oe = u.onend, orr = u.onerror;
            u.onend = function (ev) { done(); if (oe) oe.call(u, ev); };
            u.onerror = function (ev) { done(); if (orr) orr.call(u, ev); }; }
          setTimeout(function () { if (!speechSynthesis.speaking) done(); }, 30000);
          return origSpeak(u);
        };
      }
    } catch (e) {}
    /* Wrap SpeechRecognition */
    var Native = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (Native) {
      var Wrapped = function () {
        var rec = new Native();
        var proposed = "zh-CN", cancelled = false, started = false;
        var origStart = rec.start.bind(rec), origAbort = rec.abort.bind(rec), origStop = rec.stop.bind(rec);
        rec.__echoAbort = function () { try { origAbort(); } catch (e) {} };
        rec.start = function () {
          cancelled = false;
          var tryStart = function () {
            if (cancelled) return;
            if (blocked()) { setTimeout(tryStart, 300); return; }
            /* overwrite whatever language the app proposed (it flips
               to English after one detection) with the locked language */
            try { rec.lang = lockedLang(proposed); } catch (e) {}
            started = true;
            if (active.indexOf(rec) < 0) active.push(rec);
            origStart();
          };
          tryStart();
        };
        rec.abort = function () { cancelled = true; started = false; origAbort(); };
        rec.stop = function () { cancelled = true; started = false; origStop(); };
        var userOnResult = null;
        Object.defineProperty(rec, "onresult", {
          get: function () { return userOnResult; },
          set: function (fn) {
            userOnResult = fn;
            /* install filtering handler on native side via addEventListener once */
            if (!rec.__echoHooked) {
              rec.__echoHooked = true;
              rec.addEventListener("result", function (ev) {
                if (!userOnResult) return;
                var keep = [];
                for (var i = ev.resultIndex || 0; i < ev.results.length; i++) {
                  var r = ev.results[i], t = r && r[0] && r[0].transcript || "";
                  if (r && r.isFinal) {
                    if (isEcho(t)) continue;
                    if (isDuplicateFinal(t)) continue;
                    if (blocked()) continue;
                    observeResult(t, r[0] && r[0].confidence);
                  }
                  keep.push(r);
                }
                if (!keep.length) return;
                var fake = { resultIndex: 0, results: keep };
                userOnResult(fake);
              });
            }
          },
          configurable: true,
        });
        return rec;
      };
      Wrapped.prototype = Native.prototype;
      window.SpeechRecognition = Wrapped;
      window.webkitSpeechRecognition = Wrapped;
    }
    /* Hidden toggle proxy: collected into More menu by more-menu.js, never shown floating */
    function label() { return "🎙 识别语言：" + (mode === "zh" ? "中文(锁定)" : mode === "en" ? "English(锁定)" : "自动"); }
    function mountBtn() {
      if (!document.body || document.getElementById("recog-lang-btn")) return;
      var b = document.createElement("button");
      b.id = "recog-lang-btn"; b.textContent = label();
      b.style.cssText = "position:fixed;display:none!important"; /* v51: no floating lock bar; entry only in More menu */
      b.onclick = function () {
        mode = mode === "zh" ? "en" : mode === "en" ? "auto" : "zh";
        try { localStorage.setItem("recog-lang-mode", mode); } catch (e) {}
        b.textContent = label();
        if (window.ttsToast) {}
        var t = document.createElement("div");
        t.textContent = "识别语言已切换：" + label().replace("🎙 识别语言：", "");
        t.style.cssText = "position:fixed;left:50%;transform:translateX(-50%);bottom:110px;z-index:9999;background:rgba(15,23,42,.95);color:#e2e8f0;padding:10px 16px;border-radius:999px;font-size:14px";
        document.body.appendChild(t); setTimeout(function () { t.remove(); }, 2200);
      };
      document.body.appendChild(b);
    }
    if (document.body) mountBtn(); else document.addEventListener("DOMContentLoaded", mountBtn);
    return { isEcho: isEcho, isDuplicateFinal: isDuplicateFinal, collapseRepeat: collapseRepeat, noteSpoken: noteSpoken, mode: function () { return mode; },
      similarity: similarity, blocked: blocked, setSpeaking: setSpeaking };
  })();
  window.__echoGuard = EchoGuard;

  var PREFIX = "ai-translation-static-v1:";
  function load(key, fallback) {
    try { var v = localStorage.getItem(PREFIX + key); return v ? JSON.parse(v) : fallback; }
    catch (e) { return fallback; }
  }
  function save(key, value) { try { localStorage.setItem(PREFIX + key, JSON.stringify(value)); } catch (e) {} }
  function nextId(key) { var n = load("seq:" + key, 0) + 1; save("seq:" + key, n); return n; }
  function now() { return new Date().toISOString(); }

  var MM = { zh: "zh-CN", "zh-TW": "zh-CN", cht: "zh-CN", yue: "zh-CN", tl: "tl", haw: "haw" };
  function mmLang(l) { return MM[l] || l; }
  function detectLang(text) {
    var t = text || "";
    if (/[\u3040-\u30ff]/.test(t)) return "ja";
    if (/[\uac00-\ud7af]/.test(t)) return "ko";
    if (/[\u4e00-\u9fff]/.test(t)) return "zh";
    if (/[\u0400-\u04ff]/.test(t)) return "ru";
    if (/[\u0600-\u06ff]/.test(t)) return "ar";
    if (/[\u0590-\u05ff]/.test(t)) return "he";
    if (/[\u0900-\u097f]/.test(t)) return "hi";
    if (/[\u0e00-\u0e7f]/.test(t)) return "th";
    if (/[\u0370-\u03ff]/.test(t)) return "el";
    return "en";
  }
  function chunks(text, max) {
    if (text.length <= max) return [text];
    var out = [], cur = "";
    text.split(/(?<=[。！？.!?…；;\n])\s*/).forEach(function (p) {
      if (!p) return;
      while (p.length > max) { if (cur) { out.push(cur); cur = ""; } out.push(p.slice(0, max)); p = p.slice(max); }
      if ((cur + p).length > max) { out.push(cur); cur = p; } else cur += p;
    });
    if (cur) out.push(cur);
    return out;
  }
  async function viaMyMemory(text, from, to) {
    var url = "https://api.mymemory.translated.net/get?q=" + encodeURIComponent(text) +
      "&langpair=" + encodeURIComponent(mmLang(from) + "|" + mmLang(to));
    var r = await fetch(url); var j = await r.json();
    var t = j && j.responseData && j.responseData.translatedText;
    if (!t || /MYMEMORY WARNING|QUERY LENGTH LIMIT|INVALID/.test(t)) throw new Error("mymemory unavailable");
    return t;
  }
  async function viaGoogle(text, from, to) {
    var url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=" +
      encodeURIComponent(mmLang(from)) + "&tl=" + encodeURIComponent(mmLang(to)) +
      "&dt=t&q=" + encodeURIComponent(text);
    var r = await fetch(url); if (!r.ok) throw new Error("google unavailable");
    var j = await r.json();
    var t = (j[0] || []).map(function (s) { return s[0] || ""; }).join("");
    if (!t) throw new Error("google empty");
    return t;
  }
  async function translateText(text, from, to) {
    if (to === "zh-TW" || to === "cht") to = "zh";
    if (!from || from === "auto") from = detectLang(text); // 源语言识别结果传给所有引擎,不默认英语
    if (!to || to === "auto") to = from === "zh" ? "en" : "zh";
    if (from === to) return to === "zh" ? toSimplified(text) : text;
    var g = load("glossary", []).find(function (x) { return x.sourceTerm === text.trim(); });
    if (g) { window.dispatchEvent(new CustomEvent("__engine",{detail:{engine:"专业词库",from:from,to:to,segments:1}}));
      return to === "zh" ? toSimplified(g.targetTerm) : g.targetTerm; }
    var pref = "auto"; try { pref = JSON.parse(localStorage.getItem("p0up-enginePref") || '"auto"'); } catch (e) {}
    var engines = pref === "google" ? [["Google", viaGoogle], ["MyMemory", viaMyMemory]]
      : [["MyMemory", viaMyMemory], ["Google", viaGoogle]];
    // 长文本按段落分段,保留段落顺序与空行
    var paras = String(text).split(/\n{2,}/), outParas = [], used = {}, segCount = 0;
    var B1 = window.__batch1 || null;
    var totalSegs = paras.reduce(function (n, p) { return n + chunks(p, 450).filter(function (x) { return x.trim(); }).length; }, 0);
    var doneSegs = 0;
    for (var pi = 0; pi < paras.length; pi++) {
      var parts = chunks(paras[pi], 450), out = [];
      for (var i = 0; i < parts.length; i++) {
        if (!parts[i].trim()) { out.push(parts[i]); continue; }
        segCount++; var done = null, lastErr = null;
        if (B1) done = B1.segGet(parts[i], from, to); // E1 成功段落盘复用,不重复提交
        if (done !== null) { used["本机段缓存"] = 1; }
        for (var attempt = 0; attempt < 2 && done === null; attempt++) { // 失败自动重试一次
          for (var ei = 0; ei < engines.length; ei++) {
            try {
              var prot = B1 ? B1.protectTerms(parts[i], from, to) : { text: parts[i], hits: [] }; // A3 译前约束
              var raw = await engines[ei][1](prot.text, from, to);
              done = B1 ? B1.restoreTerms(raw, prot.hits, parts[i]).text : raw; // A3 译后检查
              used[engines[ei][0]] = 1; break;
            }
            catch (e) { lastErr = e; }
          }
          if (done === null && attempt === 0) await new Promise(function (r) { setTimeout(r, 600); });
        }
        if (done === null) {
          if (B1) B1.taskSave({ text: String(text), from: from, to: to, doneSegs: doneSegs, totalSegs: totalSegs, failedAt: new Date().toISOString() }); // E1 保留任务
          throw lastErr || new Error("translate failed"); // 原文由调用方保留
        }
        if (B1) B1.segPut(parts[i], from, to, done);
        doneSegs++; out.push(done);
      }
      outParas.push(out.join(""));
    }
    if (B1) { var t = B1.taskGet(); if (t && t.text === String(text)) B1.taskClear(); }
    var joined = outParas.join("\n\n");
    window.dispatchEvent(new CustomEvent("__engine",{detail:{engine:Object.keys(used).join("+")||"机器翻译",from:from,to:to,segments:segCount}}));
    return to === "zh" || to === "yue" ? toSimplified(joined) : joined;
  }
  window.__translateText = translateText;
  function resolveLangs(text, from, to) {
    var f = !from || from === "auto" ? detectLang(text) : from;
    var t = !to || to === "auto" ? (f === "zh" ? "en" : "zh") : (to === "zh-TW" || to === "cht" ? "zh" : to);
    return [f, t];
  }

  var DAILY = [
    ["serendipity","/ˌserənˈdɪpəti/","n. 意外发现珍宝的运气；机缘巧合","Meeting her was pure serendipity.","遇见她纯属机缘巧合。"],
    ["resilient","/rɪˈzɪliənt/","adj. 有韧性的；能迅速恢复的","Children are often very resilient.","孩子们往往很有韧性。"],
    ["vivid","/ˈvɪvɪd/","adj. 生动的；鲜明的","He gave a vivid description of the trip.","他生动地描述了这次旅行。"],
    ["essential","/ɪˈsenʃl/","adj. 必不可少的；本质的","Water is essential for life.","水是生命必不可少的。"],
    ["curious","/ˈkjʊəriəs/","adj. 好奇的；求知欲强的","She is curious about everything.","她对一切都充满好奇。"],
    ["efficient","/ɪˈfɪʃnt/","adj. 高效的；效率高的","This is a more efficient way to work.","这是更高效的工作方式。"],
    ["grateful","/ˈɡreɪtfl/","adj. 感激的；感谢的","I am grateful for your help.","我很感激你的帮助。"],
    ["journey","/ˈdʒɜːni/","n. 旅程；历程","Life is a long journey.","人生是一段漫长的旅程。"],
    ["precise","/prɪˈsaɪs/","adj. 精确的；准确的","Please give a precise answer.","请给出准确的回答。"],
    ["harmony","/ˈhɑːməni/","n. 和谐；融洽","They live in harmony with nature.","他们与自然和谐共处。"],
    ["ambition","/æmˈbɪʃn/","n. 雄心；抱负","Her ambition is to become a doctor.","她的抱负是成为一名医生。"],
    ["delicate","/ˈdelɪkət/","adj. 精致的；脆弱的","Handle this delicate glass carefully.","小心拿这个易碎的玻璃杯。"],
    ["persist","/pəˈsɪst/","v. 坚持；持续","If you persist, you will succeed.","只要坚持，你就会成功。"],
    ["brilliant","/ˈbrɪliənt/","adj. 杰出的；明亮的","That was a brilliant idea.","那是个绝妙的主意。"]
  ];

  var CATEGORIES = [
    ["history","翻译历史","保存过的原文与译文，含收藏标记"],
    ["vocab","生词本","收藏的单词、释义与掌握状态"],
    ["glossary","专业词库","自定义术语与固定译法"],
    ["chat","对话记录","双人对话翻译的原文与译文"],
    ["qualityFeedback","翻译质量反馈","对译文的准确/不准确等评价与备注"],
    ["feedback","意见反馈","你提交的建议与问题"],
    ["settings","设置","昵称、语速、语言、主题与隐私开关"],
    ["dailyWords","每日单词缓存","每日单词（按天缓存）"],
    ["subtitles","双语字幕记录","实时双语字幕的原文与译文（按场次）"],
    ["practice","口语陪练记录","口语陪练的对话与文字反馈（无发音评分）"],
    ["wordAnalyses","单词解析缓存","单词深度解析缓存（含词典/AI 来源标记）"]
  ];
  function catData(key) {
    if (key === "settings") return load("settings", {});
    if (key === "dailyWords") return load("dailyWords", {});
    if (key === "wordAnalyses") return load("wordAnalyses", {});
    return load(key, []);
  }
  function catCount(key) { var d = catData(key); return Array.isArray(d) ? d.length : Object.keys(d).length; }
  function catClear(key) {
    if (key === "settings" || key === "dailyWords" || key === "wordAnalyses") save(key, {});
    else save(key, []);
  }

  /* ---- browser-local Whisper STT (no server, no key) ---- */
  var isWeChat = /MicroMessenger/i.test(navigator.userAgent || "");
  function sttErrorMsg(e) {
    return isWeChat
      ? "微信内置浏览器不支持语音识别。请点右上角「···」→「在浏览器打开」，用系统浏览器打开本页并允许麦克风后再试；或先打字对话。"
      : "语音识别失败：" + ((e && e.message) || e) + "。请允许麦克风、换 Chrome/Safari 打开重试，或先打字。";
  }
  function sttToast(msg) {
    var el = document.getElementById("stt-toast");
    if (!el) {
      el = document.createElement("div"); el.id = "stt-toast";
      el.style.cssText = "position:fixed;left:50%;transform:translateX(-50%);bottom:96px;z-index:9999;background:rgba(15,23,42,.95);color:#e2e8f0;padding:10px 16px;border-radius:999px;font-size:14px;max-width:88vw;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.4)";
      document.body.appendChild(el);
    }
    el.textContent = msg; el.style.display = msg ? "block" : "none";
  }

  // 模型多文件下载进度汇总：各文件各自 0-100% 直接显示会跳动回退（如1%->70%->2%）。
  // 按已下载/总字节汇总全部文件，目标值单调不回退（新文件加入使分母变大也不回退），
  // 显示值平滑追赶目标；未全部完成前封顶99%，finish()才到100%。
  function makeModelDlProgress(onShow, expectedBytes) {
    var files = {}, shown = 0, target = 0, timer = null, finished = false, lastLoaded = 0, lastTotal = 0;
    function tick() {
      timer = null;
      if (shown < target) {
        shown = Math.min(target, shown + Math.max(1, Math.ceil((target - shown) / 4)));
        onShow(shown, lastLoaded/1048576, lastTotal/1048576);
      }
      if (shown < target) timer = setTimeout(tick, 120);
    }
    function kick() { if (!timer && shown < target) timer = setTimeout(tick, 30); }
    return {
      update: function (p) {
        if (finished || !p || !p.file) return;
        if (p.status === "progress" && p.total) files[p.file] = { loaded: p.loaded || 0, total: p.total };
        else if (p.status === "done" && files[p.file]) files[p.file].loaded = files[p.file].total;
        else return;
        var loaded = 0, total = 0;
        for (var k in files) { loaded += files[k].loaded; total += files[k].total; }
        if (!total) return;
        // 分母只用真实已知总字节（各文件 total 之和），不用预估；target 单调不回退
        var denom = total;
        var pct = Math.min(99, Math.floor(loaded / denom * 100));
        lastLoaded = loaded; lastTotal = total;
        if (pct > target) target = pct; else kick();
        kick();
      },
      finish: function () {
        finished = true; target = 100;
        if (timer) { clearTimeout(timer); timer = null; }
        if (shown < 100) { shown = 100; onShow(100, lastTotal/1048576, lastTotal/1048576); }
      }
    };
  }
  var whisperPipe = null;
  async function getWhisper() {
    if (whisperPipe) return whisperPipe;
    sttToast("首次语音识别需下载识别模型（约40MB），请稍候…");
    var dlProg = makeModelDlProgress(function (pct, mb, tot) { sttToast("下载语音模型 " + pct + "%（已下载 " + mb.toFixed(1) + " / " + tot.toFixed(1) + " MB）…"); });
    var mod = await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.5.2/dist/transformers.min.js");
    mod.env.allowLocalModels = false;
    whisperPipe = await mod.pipeline("automatic-speech-recognition", "Xenova/whisper-tiny", {
      dtype: "q8",
      progress_callback: function (p) { dlProg.update(p); },
    });
    dlProg.finish();
    sttToast("正在识别…");
    return whisperPipe;
  }
  var WHISPER_LANG = { zh: "chinese", "zh-TW": "chinese", en: "english", ja: "japanese", ko: "korean", fr: "french", de: "german", es: "spanish", ru: "russian", ar: "arabic", hi: "hindi", th: "thai", it: "italian", pt: "portuguese", vi: "vietnamese", id: "indonesian" };
  async function transcribeBlob(audioBase64, mimeType, hintLangs) {
    var bin = atob(audioBase64 || "");
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    var AC = window.AudioContext || window.webkitAudioContext;
    var ctx = new AC();
    var audio = await ctx.decodeAudioData(bytes.buffer.slice(0));
    var len = Math.ceil(audio.duration * 16000);
    var off = new OfflineAudioContext(1, len, 16000);
    var src = off.createBufferSource(); src.buffer = audio; src.connect(off.destination); src.start();
    var rendered = await off.startRendering();
    var pcm = rendered.getChannelData(0);
    try { ctx.close(); } catch (e) {}
    var pipe = await getWhisper();
    var opts = { task: "transcribe", chunk_length_s: 30 };
    var hints = (hintLangs || []).filter(Boolean);
    var rmode = window.__echoGuard ? window.__echoGuard.mode() : "zh";
    if (rmode === "zh") opts.language = "chinese";
    else if (rmode === "en") opts.language = "english";
    else if (hints.length === 1 && WHISPER_LANG[hints[0]]) opts.language = WHISPER_LANG[hints[0]];
    var out = await pipe(pcm, opts);
    sttToast("");
    var text = toSimplified(((out && out.text) || "").trim());
    if (text && window.__echoGuard && window.__echoGuard.isEcho(text)) text = "";
    return { text: text, language: detectLang(text) };
  }
  /* WeChat guidance: banner + rewrite generic STT error */
  if (isWeChat) {
    var showBanner = function () {
      if (document.getElementById("wechat-tip")) return;
      var b = document.createElement("div"); b.id = "wechat-tip";
      b.style.cssText = "position:fixed;top:0;left:0;right:0;z-index:9998;background:#b45309;color:#fff;padding:10px 14px;font-size:14px;line-height:1.5;text-align:center";
      b.textContent = "微信里语音识别可能不可用：请点右上角「···」→「在浏览器打开」，并允许麦克风。打字翻译在微信里可正常用。";
      document.body.appendChild(b);
    };
    if (document.body) showBanner(); else document.addEventListener("DOMContentLoaded", showBanner);
    var rewrite = function () {
      var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      var n; while ((n = walker.nextNode())) {
        if (n.nodeValue && n.nodeValue.indexOf("录音转写暂时不可用") >= 0)
          n.nodeValue = "语音识别在微信里不可用。请点右上角「···」→「在浏览器打开」，用系统浏览器打开并允许麦克风后再试；或先打字对话。";
      }
    };
    document.addEventListener("DOMContentLoaded", function () {
      new MutationObserver(rewrite).observe(document.body, { childList: true, subtree: true, characterData: true });
    });
  }

  /* ---- Real-time weather broadcast (Open-Meteo, free, no key) ---- */
  var WMO = {0:["晴","clear skies"],1:["基本晴朗","mostly clear"],2:["多云","partly cloudy"],3:["阴","overcast"],45:["有雾","foggy"],48:["雾凇","rime fog"],51:["毛毛雨","light drizzle"],53:["毛毛雨","drizzle"],55:["毛毛雨较密","dense drizzle"],56:["冻毛毛雨","freezing drizzle"],57:["冻毛毛雨","freezing drizzle"],61:["小雨","light rain"],63:["中雨","moderate rain"],65:["大雨","heavy rain"],66:["冻雨","freezing rain"],67:["冻雨","freezing rain"],71:["小雪","light snow"],73:["中雪","moderate snow"],75:["大雪","heavy snow"],77:["雪粒","snow grains"],80:["阵雨","light rain showers"],81:["阵雨","rain showers"],82:["暴雨阵雨","violent rain showers"],85:["阵雪","snow showers"],86:["阵雪","snow showers"],95:["雷阵雨","thunderstorms"],96:["雷阵雨伴冰雹","thunderstorms with hail"],99:["雷阵雨伴冰雹","thunderstorms with hail"]};
  function isWeatherIntent(text) {
    var t = (text || "").trim();
    if (!t) return false;
    return /(天气|气温|下雨吗|下雪吗|weather|temperature outside|how (hot|cold) is it)/i.test(t) &&
      /(怎么样|如何|播报|查询|查|看|今天|现在|明天|today|now|forecast|what|how|in |的天气|天气$)/i.test(t);
  }
  function weatherTargetLang(text, fallback) {
    var t = text || "";
    if (/(英文|英语|english)/i.test(t)) return "en";
    if (/(中文|汉语|chinese)/i.test(t)) return "zh";
    if (/(日语|日文|japanese)/i.test(t)) return "ja";
    if (/(韩语|韩文|korean)/i.test(t)) return "ko";
    if (/(法语|french)/i.test(t)) return "fr";
    if (/(德语|german)/i.test(t)) return "de";
    if (/(西班牙语|spanish)/i.test(t)) return "es";
    return fallback || (detectLang(t) === "en" ? "en" : "zh");
  }
  function extractCity(text) {
    var t = (text || "").trim();
    var m = t.match(/weather\s+(?:in|for)\s+([A-Za-z][A-Za-z .'-]{1,30})/i);
    if (m) return m[1].trim();
    m = t.match(/([\u4e00-\u9fa5]{2,8}?)(?:的)?(?:今天|现在|明天)?天气/);
    if (m) {
      var c = m[1].replace(/^(帮我|请|查一下|查询|看看|看一下|播报|用英文|用中文|今天|现在|明天|我想知道|告诉我|问一下)+/, "")
        .replace(/(今天|现在|明天)$/, "");
      if (c && !/^(今天|现在|明天|怎么样|如何)$/.test(c)) return c;
    }
    return "";
  }
  function saveLastCity(loc) { try { localStorage.setItem("weather-last-city", JSON.stringify({ lat: loc.lat, lon: loc.lon, name: loc.name })); } catch (e) {} }
  function loadLastCity() { try { var j = JSON.parse(localStorage.getItem("weather-last-city") || "null"); return j && j.lat ? j : null; } catch (e) { return null; } }
  async function reverseGeocode(lat, lon) {
    try {
      var r = await fetch("https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=" + lat + "&longitude=" + lon + "&localityLanguage=zh");
      var j = await r.json();
      var name = j.locality || j.city || "";
      name = name.replace(/義/g, "义").replace(/烏/g, "乌");
      if (name) return name + (j.principalSubdivision ? "·" + j.principalSubdivision.replace(/省$/, "") : "");
    } catch (e) {}
    return "你所在位置";
  }
  async function ipLocate() {
    try {
      var r = await fetch("https://ipwho.is/");
      var j = await r.json();
      if (j && j.success && j.latitude) return { lat: j.latitude, lon: j.longitude, name: (j.city || "你所在城市") + (j.region ? "·" + j.region : ""), viaIp: true };
    } catch (e) {}
    try {
      var r2 = await fetch("https://ipapi.co/json/");
      var j2 = await r2.json();
      if (j2 && j2.latitude) return { lat: j2.latitude, lon: j2.longitude, name: (j2.city || "你所在城市") + (j2.region ? "·" + j2.region : ""), viaIp: true };
    } catch (e) {}
    return null;
  }
  function getPosition() {
    return new Promise(function (resolve) {
      if (!navigator.geolocation) return resolve(null);
      var done = false;
      var timer = setTimeout(function () { if (!done) { done = true; resolve(null); } }, 8000);
      navigator.geolocation.getCurrentPosition(
        async function (p) { if (!done) { done = true; clearTimeout(timer); var name = await reverseGeocode(p.coords.latitude, p.coords.longitude); resolve({ lat: p.coords.latitude, lon: p.coords.longitude, name: name }); } },
        function () { if (!done) { done = true; clearTimeout(timer); resolve(null); } },
        { timeout: 7000, maximumAge: 600000 });
    });
  }
  async function geocodeCity(name) {
    var r = await fetch("https://geocoding-api.open-meteo.com/v1/search?count=1&language=zh&name=" + encodeURIComponent(name));
    var j = await r.json();
    var g = j && j.results && j.results[0];
    if (!g) throw new Error("没找到城市「" + name + "」，请换个城市名再试。");
    return { lat: g.latitude, lon: g.longitude, name: g.name + (g.admin1 && g.admin1 !== g.name ? "·" + g.admin1 : "") };
  }
  async function fetchWeather(loc) {
    var url = "https://api.open-meteo.com/v1/forecast?latitude=" + loc.lat + "&longitude=" + loc.lon +
      "&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m" +
      "&daily=temperature_2m_max,temperature_2m_min,weather_code&timezone=auto&forecast_days=1";
    var r = await fetch(url);
    if (!r.ok) throw new Error("天气服务暂时不可用，请稍后再试。");
    var j = await r.json(), c = j.current || {}, d = j.daily || {};
    var code = c.weather_code;
    return { name: loc.name, lat: loc.lat, lon: loc.lon, temp: Math.round(c.temperature_2m),
      feels: Math.round(c.apparent_temperature), humidity: c.relative_humidity_2m,
      wind: Math.round(c.wind_speed_10m), code: code,
      descZh: (WMO[code] || ["未知状况"])[0], descEn: (WMO[code] || ["", "unknown conditions"])[1],
      high: Math.round((d.temperature_2m_max || [])[0]), low: Math.round((d.temperature_2m_min || [])[0]),
      time: c.time || "" };
  }
  async function weatherBroadcast(text, fallbackLang) {
    var city = extractCity(text || "");
    var loc = city ? await geocodeCity(city) : await getPosition();
    var fallbackNote = "";
    if (!loc) { loc = await ipLocate(); if (loc) fallbackNote = "（未获得精确定位，已按网络位置估算；允许定位可更准确）"; }
    if (!loc) { loc = loadLastCity(); if (loc) fallbackNote = "（未获得定位，播报上次城市" + loc.name + "；允许定位或说出城市名可更新）"; }
    if (!loc) { loc = { lat: 29.31506, lon: 120.07676, name: "义乌·浙江" }; fallbackNote = "（未获得定位，先播报义乌；请允许定位，或说出城市名可查别处）"; }
    saveLastCity(loc);
    var w = await fetchWeather(loc);
    var lang = weatherTargetLang(text || "", fallbackLang);
    var reminder = /雨|雪|雷/.test(w.descZh) ? "出门请带好雨具，注意路面湿滑。" : w.low <= 5 ? "气温偏低，出门注意添衣保暖。" : w.high >= 32 ? "天气炎热，注意防暑补水。" : w.wind >= 25 ? "风力较大，出行注意安全。" : "天气总体平稳，适合出行。";
    var zhText = "现在播报" + w.name + "天气。" + w.name + "今天" + w.descZh + "，最高气温" + w.high + "度，最低气温" + w.low + "度。现在气温" + w.temp + "度，体感" + w.feels + "度，湿度百分之" + w.humidity + "，风速每小时" + w.wind + "公里。" + reminder + fallbackNote;
    var enText = "Here is the weather forecast for " + w.name + ". " + w.name + " is " + w.descEn + " today, with a high of " + w.high + " degrees and a low of " + w.low + ". It is currently " + w.temp + " degrees, feeling like " + w.feels + ", with humidity at " + w.humidity + " percent and wind at " + w.wind + " kilometers per hour.";
    var broadcast = lang === "zh" ? zhText : lang === "en" ? enText : await translateText(zhText, "zh", lang);
    w.broadcast = broadcast; w.lang = lang; w.zhText = zhText;
    window.__lastWeather = w;
    showWeatherCard(w);
    return w;
  }
  function showWeatherCard(w) {
    var card = document.getElementById("weather-card");
    if (!card) {
      card = document.createElement("div"); card.id = "weather-card";
      card.style.cssText = "position:fixed;left:12px;right:12px;bottom:150px;z-index:9997;background:rgba(8,20,38,.96);color:#e2e8f0;border:1px solid rgba(125,211,252,.35);border-radius:20px;padding:16px 18px;box-shadow:0 12px 40px rgba(0,0,0,.5);font-size:15px;line-height:1.6";
      document.body.appendChild(card);
    }
    card.innerHTML = "";
    var title = document.createElement("div");
    title.style.cssText = "font-size:17px;font-weight:700";
    title.textContent = "🌦 " + w.name + " · " + w.descZh + " " + w.temp + "°C";
    var detail = document.createElement("div");
    detail.id = "weather-detail";
    detail.textContent = "体感 " + w.feels + "°C · 湿度 " + w.humidity + "% · 风速 " + w.wind + " km/h · 今日 " + w.low + "°C ~ " + w.high + "°C";
    var text = document.createElement("div");
    text.id = "weather-broadcast"; text.style.cssText = "margin-top:6px;color:#bae6fd";
    text.textContent = w.broadcast;
    var row = document.createElement("div"); row.style.cssText = "margin-top:10px;display:flex;gap:10px";
    var speakBtn = document.createElement("button"); speakBtn.textContent = "🔊 播报";
    speakBtn.style.cssText = "background:#0ea5e9;color:#fff;border:0;border-radius:999px;padding:8px 18px;font-size:15px";
    speakBtn.onclick = function () { if (window.TTSManager) { window.TTSManager.initFromGesture(); window.TTSManager.speak(w.broadcast, w.lang); } };
    var closeBtn = document.createElement("button"); closeBtn.textContent = "关闭";
    closeBtn.style.cssText = "background:transparent;color:#94a3b8;border:1px solid #475569;border-radius:999px;padding:8px 18px;font-size:15px";
    closeBtn.onclick = function () { card.remove(); };
    row.appendChild(speakBtn); row.appendChild(closeBtn);
    card.appendChild(title); card.appendChild(detail); card.appendChild(text); card.appendChild(row);
    card.style.display = "block";
  }
  function addWeatherButton() {
    if (document.getElementById("weather-btn") || !document.body) return;
    var b = document.createElement("button");
    b.id = "weather-btn"; b.textContent = "🌦 天气";
    b.style.cssText = "display:none!important;position:fixed;left:14px;bottom:96px;z-index:9997;background:#0369a1;color:#fff;border:0;border-radius:999px;padding:10px 16px;font-size:15px;box-shadow:0 4px 16px rgba(0,0,0,.35)";
    b.onclick = async function () {
      b.textContent = "🌦 查询中…";
      try {
        var w = await weatherBroadcast("今天天气怎么样", "zh");
        if (window.TTSManager) { window.TTSManager.initFromGesture(); window.TTSManager.speak(w.broadcast, w.lang); }
      } catch (e) { sttToast((e && e.message) || "天气查询失败"); }
      b.textContent = "🌦 天气";
    };
    document.body.appendChild(b);
  }
  if (document.body) addWeatherButton();
  else document.addEventListener("DOMContentLoaded", addWeatherButton);
  window.WeatherReport = { query: weatherBroadcast, isIntent: isWeatherIntent };

  var actions = {
    translate: async function (a) {
      if (isWeatherIntent(a.text)) {
        var w = await weatherBroadcast(a.text, a.to && a.to !== "auto" ? a.to : null);
        return { translation: w.broadcast, sentences: [], fromLang: detectLang(a.text), toLang: w.lang };
      }
      var lr = resolveLangs(a.text, a.from, a.to), from = lr[0], to = lr[1];
      var translation = await translateText(a.text, from, to);
      var sentences = [];
      if (a.sentenceBySentence) {
        var parts = a.text.split(/(?<=[。！？.!?…；;])\s*/).filter(Boolean);
        for (var i = 0; i < parts.length; i++)
          sentences.push({ source: parts[i], translation: await translateText(parts[i], from, to) });
      }
      return { translation: translation, sentences: sentences, fromLang: from, toLang: to };
    },
    enhance: async function () { throw new Error("静态版暂不支持 AI 润色/纠错（需服务端 AI），翻译功能可正常使用。"); },
    lookupWord: async function (a) {
      var word = a.word.trim(), cache = load("wordAnalyses", {});
      if (!a.refresh && cache[word.toLowerCase()]) return Object.assign({}, cache[word.toLowerCase()], { cached: true });
      var dict = null, phonetic = "", pos = "", defs = [], syn = [], ant = [];
      try {
        var r = await fetch("https://api.dictionaryapi.dev/api/v2/entries/en/" + encodeURIComponent(word));
        if (r.ok) {
          var j = await r.json(), e = j[0] || {};
          phonetic = e.phonetic || ((e.phonetics || []).find(function (p) { return p.text; }) || {}).text || "";
          (e.meanings || []).forEach(function (m) {
            if (!pos) pos = m.partOfSpeech || "";
            syn = syn.concat(m.synonyms || []); ant = ant.concat(m.antonyms || []);
            (m.definitions || []).slice(0, 3).forEach(function (d) {
              defs.push({ partOfSpeech: m.partOfSpeech || "", definition: d.definition || "", example: d.example || "" });
            });
          });
          if (defs.length) dict = { definitions: defs, synonyms: syn.slice(0, 10), antonyms: ant.slice(0, 10),
            sourceLabel: "Free Dictionary API (Wiktionary, CC BY-SA)", sourceUrl: "https://dictionaryapi.dev/" };
        }
      } catch (e) {}
      var zh = "";
      try { zh = await translateText(word, detectLang(word), "zh"); } catch (e) {}
      var result = { word: word, lang: detectLang(word), phonetic: phonetic, partOfSpeech: pos,
        sourceType: dict ? "dictionary" : "ai", cached: false, dictionary: dict,
        ai: { definitionsZh: zh ? [zh] : [], context: "", usage: "", examples: [], synonyms: syn.slice(0, 10), antonyms: ant.slice(0, 10) } };
      cache[word.toLowerCase()] = result; save("wordAnalyses", cache);
      return result;
    },
    ocrTranslate: async function (a) {
      await window.__ocrCdn.load(); // v65 多源备用,国内镜像优先
      var dataUrl = "data:" + (a.mimeType || "image/jpeg") + ";base64," + a.dataBase64;
      var out = await window.__ocrCdn.recognize(dataUrl, "chi_sim+eng");
      // v72/v73:乱码主导不显示;无文字自动识物(拍柜子显示柜子/cabinet),识物也失败才提示重拍
      if (out && out.data && out.data.__lowQuality) {
        try {
          if (window.__batch5 && window.__batch5.visionFromDataUrl) {
            var obj = await window.__batch5.visionFromDataUrl(dataUrl);
            if (obj && obj.zh) {
              var oto = a.to || "en";
              var otrans = oto === "zh" || oto === "zh-CN" ? obj.zh
                : oto === "en" && obj.en ? obj.en
                : await translateText(obj.zh, "zh", oto).catch(function () { return obj.en || obj.zh; });
              var osrc = "📸 识物：" + obj.zh + (obj.en ? "（" + obj.en + "）" : "");
              return { detectedLang: "zh", segments: [{ source: osrc, translation: otrans }],
                fullSource: osrc, fullTranslation: otrans };
            }
          }
        } catch (e) { /* 识物失败落到重拍提示 */ }
        return { detectedLang: "zh", segments: [], fullSource: "", fullTranslation: "" };
      }
      var text = ((out && out.data && out.data.text) || "").trim();
      if (!text) return { detectedLang: "en", segments: [], fullSource: "", fullTranslation: "" };
      // v64 整段翻译:先过滤乱码行,再把碎行合并成段落整段翻译,不再逐碎行翻
      var COMMON = { SALE:1, MENU:1, EXIT:1, OPEN:1, CLOSED:1, WELCOME:1, HELLO:1, THANKS:1, FREE:1, WIFI:1, PUSH:1, PULL:1, STOP:1 };
      function isGarbage(raw) {
        var s = String(raw || "").trim(); if (!s) return true;
        var compact = s.replace(/\s+/g, "");
        var cjk = (compact.match(/[\u3400-\u9fff\uf900-\ufaff]/g) || []).length;
        var letters = (compact.match(/[A-Za-z]/g) || []).length;
        var digits = (compact.match(/[0-9]/g) || []).length;
        var meaningful = cjk + letters + digits;
        if (!meaningful || meaningful / compact.length < 0.5) return true;
        if (cjk >= 2) return false;
        if (compact.length <= 2) return true;
        if (!cjk && !digits) {
          var tokens = s.split(/[^A-Za-z]+/).filter(Boolean);
          var known = tokens.some(function (t) { return COMMON[t.toUpperCase()]; });
          var vowels = (compact.match(/[aeiouAEIOU]/g) || []).length;
          if (!known && !/[a-z]/.test(compact) && tokens.length <= 2 &&
              vowels / Math.max(letters, 1) < 0.4) return true;
          if (!known && !/[a-z]/.test(compact) && /[^A-Za-z\s]/.test(s)) return true;
        }
        return false;
      }
      function cleanLine(s) {
        // 去掉中文之间的空格(OCR常把每个汉字拆开),保留英文词间空格
        return s.replace(/([\u3400-\u9fff])\s+(?=[\u3400-\u9fff])/g, "$1")
                .replace(/\s+([，。！？；：、,.!?;:])/g, "$1").trim();
      }
      var rawLines = text.split(/\n+/).map(function (x) { return x.trim(); }).filter(Boolean);
      // 有逐行置信度时,极低置信且无中文实词的行直接丢
      var confLines = (out.data && out.data.lines) || [];
      var lines = rawLines.filter(function (ln, idx) {
        if (isGarbage(ln)) return false;
        var cl = confLines[idx];
        if (cl && typeof cl.confidence === "number" && cl.confidence < 25 &&
            (ln.match(/[\u3400-\u9fff]/g) || []).length < 2) return false;
        return true;
      }).map(cleanLine);
      // v72:过滤后无有效行=识别不清,不再把乱码原文兜底显示
      if (!lines.length) return { detectedLang: "zh", segments: [], fullSource: "", fullTranslation: "" };
      // 碎行合并成段:没句末标点就接续,段长够了或遇句号才断段
      var paras = [], cur = "";
      lines.forEach(function (ln) {
        if (!cur) { cur = ln; return; }
        cur += (/[\u3400-\u9fff]$/.test(cur) || /^[\u3400-\u9fff]/.test(ln) ? "" : " ") + ln;
        if (/[。！？.!?]$/.test(ln) || cur.length >= 140) { paras.push(cur); cur = ""; }
      });
      if (cur) paras.push(cur);
      var fullSource = paras.join("\n\n");
      var from = detectLang(fullSource), to = a.to || "zh";
      var segments = [];
      for (var i = 0; i < paras.length; i++)
        segments.push({ source: paras[i], translation: from === to ? paras[i] : await translateText(paras[i], from, to) });
      return { detectedLang: from, segments: segments, fullSource: fullSource,
        fullTranslation: segments.map(function (s) { return s.translation; }).join("\n\n") };
    },
    saveTranslation: async function (a) {
      var items = load("history", []);
      var item = { id: nextId("history"), sourceText: a.sourceText, translatedText: a.translatedText,
        fromLang: a.fromLang, toLang: a.toLang, kind: a.kind || "text", favorite: false, createdAt: now() };
      items.unshift(item); save("history", items); return { id: item.id };
    },
    listHistory: async function (a) {
      var items = load("history", []);
      if (a.favoritesOnly) items = items.filter(function (x) { return x.favorite; });
      if (a.query) items = items.filter(function (x) { return (x.sourceText + x.translatedText).indexOf(a.query) >= 0; });
      if (a.lang) items = items.filter(function (x) { return x.fromLang === a.lang || x.toLang === a.lang; });
      if (a.sinceMs) items = items.filter(function (x) { return Date.parse(x.createdAt) >= a.sinceMs; });
      return { items: items };
    },
    toggleFavorite: async function (a) {
      var items = load("history", []), it = items.find(function (x) { return x.id === a.id; });
      if (it) { it.favorite = !it.favorite; save("history", items); }
      return { favorite: it ? it.favorite : false };
    },
    deleteHistory: async function (a) { save("history", load("history", []).filter(function (x) { return x.id !== a.id; })); return { ok: true }; },
    clearHistory: async function () { save("history", []); return { ok: true }; },
    listMessages: async function () { return { messages: load("chat", []) }; },
    sendMessage: async function (a) {
      var from = a.speaker === "me" ? (a.myLang || "zh") : (a.theirLang || "en");
      var to = a.speaker === "me" ? (a.theirLang || "en") : (a.myLang || "zh");
      var msg = { id: nextId("chat"), speaker: a.speaker, sourceText: a.text,
        translatedText: await translateText(a.text, from, to), fromLang: from, toLang: to, createdAt: now() };
      var items = load("chat", []); items.push(msg); save("chat", items);
      return { message: msg };
    },
    sendMessageAuto: async function (a) {
      if (isWeatherIntent(a.text)) {
        var w = await weatherBroadcast(a.text, null);
        var wmsg = { id: nextId("chat"), speaker: "them", sourceText: a.text,
          translatedText: w.broadcast, fromLang: detectLang(a.text), toLang: w.lang, createdAt: now() };
        var witems = load("chat", []); witems.push(wmsg); save("chat", witems);
        return { message: wmsg, detectedLang: wmsg.fromLang };
      }
      var my = a.myLang || "zh", their = a.theirLang || "en";
      var detected = detectLang(a.text);
      var isMe = detected === my || (detected === "zh" && (my === "zh" || my === "zh-TW"));
      var from = isMe ? my : detected, to = isMe ? their : my;
      var msg = { id: nextId("chat"), speaker: isMe ? "me" : "them", sourceText: a.text,
        translatedText: await translateText(a.text, from, to), fromLang: from, toLang: to, createdAt: now() };
      var items = load("chat", []); items.push(msg); save("chat", items);
      return { message: msg, detectedLang: from };
    },
    transcribeTranslateMessage: async function (a) {
      try {
        var t = await transcribeBlob(a.audioBase64, a.mimeType, [a.myLang, a.theirLang]);
        if (!t.text) return { ok: false, error: "empty", transcript: "", message: null, detectedLang: null };
        var r = await actions.sendMessageAuto({ text: t.text, myLang: a.myLang, theirLang: a.theirLang });
        return { ok: true, error: "", transcript: t.text, message: r.message, detectedLang: r.detectedLang };
      } catch (e) {
        return { ok: false, error: sttErrorMsg(e), transcript: "", message: null, detectedLang: null };
      }
    },
    saveMessage: async function (a) {
      var msg = { id: nextId("chat"), speaker: a.speaker, sourceText: a.sourceText, translatedText: a.translatedText,
        fromLang: a.fromLang, toLang: a.toLang, createdAt: now() };
      var items = load("chat", []); items.push(msg); save("chat", items);
      return { message: msg };
    },
    transcribeAudio: async function (a) {
      try {
        var t = await transcribeBlob(a.audioBase64, a.mimeType, a.hintLangs || []);
        return { ok: !!t.text, text: t.text, language: t.language, error: t.text ? "" : "empty" };
      } catch (e) {
        return { ok: false, text: "", language: "", error: sttErrorMsg(e) };
      }
    },
    synthesizeSpeech: async function (a) {
      var text = (a && a.text || "").trim();
      if (!text) return { ok: false, audioBase64: "", mimeType: "", error: "empty text" };
      if (/^(yue|zh-hk)/i.test((a && a.lang) || "")) {
        /* Cantonese: speak with a real Cantonese system voice, or fail
           honestly. Never return Mandarin (Baidu lan=zh) audio as Cantonese. */
        var tm = window.TTSManager;
        var cv = tm && tm.getCantoneseVoice ? tm.getCantoneseVoice() : null;
        if (!cv) return { ok: false, audioBase64: "", mimeType: "", error: "当前设备没有可用的粤语语音，粤语朗读不可用（未用普通话代替）" };
        if (window.__echoGuard) window.__echoGuard.noteSpoken(text);
        tm.speak(text, "yue");
        return { ok: true, audioBase64: SILENT_MP3_B64, mimeType: "audio/mpeg", error: "", voice: cv };
      }
      var meta = makeMeta(text, a.lang, a.speed); ttsQueue.push(meta);
      if (window.__echoGuard) window.__echoGuard.noteSpoken(text);
      try { var pre = new Audio(); pre.referrerPolicy = "no-referrer"; pre.preload = "auto"; pre.src = meta.url; pre.load(); } catch (e) {}
      return { ok: true, audioBase64: SILENT_MP3_B64, mimeType: "audio/mpeg", error: "" };
    },
    clearMessages: async function () { save("chat", []); return { ok: true }; },
    listVocab: async function () { return { items: load("vocab", []) }; },
    addVocab: async function (a) {
      var items = load("vocab", []);
      var ex = items.find(function (x) { return x.word.toLowerCase() === a.word.toLowerCase(); });
      if (ex) return { id: ex.id, existed: true };
      var item = { id: nextId("vocab"), word: a.word, lang: a.lang || "en", phonetic: a.phonetic || "",
        meaning: a.meaning || "", example: a.example || "", mastered: false, sourceType: a.sourceType || "",
        sourceLabel: a.sourceLabel || "", sourceUrl: a.sourceUrl || "", analysisSnapshot: a.analysisSnapshot || "", createdAt: now() };
      items.unshift(item); save("vocab", items); return { id: item.id, existed: false };
    },
    toggleMastered: async function (a) {
      var items = load("vocab", []), it = items.find(function (x) { return x.id === a.id; });
      if (it) { it.mastered = !it.mastered; save("vocab", items); }
      return { mastered: it ? it.mastered : false };
    },
    deleteVocab: async function (a) { save("vocab", load("vocab", []).filter(function (x) { return x.id !== a.id; })); return { ok: true }; },
    dailyWord: async function (a) {
      var cache = load("dailyWords", {});
      if (cache[a.dateKey]) return cache[a.dateKey];
      var seed = a.dateKey.split("-").reduce(function (s, x) { return s + Number(x); }, 0);
      var w = DAILY[seed % DAILY.length];
      var item = { word: w[0], phonetic: w[1], meaning: w[2], example: w[3], exampleTranslation: w[4] };
      cache[a.dateKey] = item; save("dailyWords", cache); return item;
    },
    listGlossary: async function () { return { items: load("glossary", []) }; },
    addGlossary: async function (a) {
      var items = load("glossary", []);
      var item = { id: nextId("glossary"), sourceTerm: a.sourceTerm, targetTerm: a.targetTerm, note: a.note || "", createdAt: now() };
      items.unshift(item); save("glossary", items); return { id: item.id };
    },
    deleteGlossary: async function (a) { save("glossary", load("glossary", []).filter(function (x) { return x.id !== a.id; })); return { ok: true }; },
    submitQualityFeedback: async function (a) {
      var items = load("qualityFeedback", []);
      var ex = items.find(function (x) { return x.sourceText === a.sourceText && x.translatedText === a.translatedText; });
      if (ex) { ex.rating = a.rating; ex.note = a.note || ""; ex.updatedAt = now(); save("qualityFeedback", items); return { feedback: ex, created: false }; }
      var item = { feedbackId: nextId("qualityFeedback"), translationId: a.translationId || null, sourceText: a.sourceText,
        translatedText: a.translatedText, fromLang: a.fromLang, toLang: a.toLang, scene: a.scene || "daily",
        style: a.style || "natural", rating: a.rating, note: a.note || "", createdAt: now(), updatedAt: now() };
      items.unshift(item); save("qualityFeedback", items); return { feedback: item, created: true };
    },
    getQualityFeedback: async function (a) {
      var ex = load("qualityFeedback", []).find(function (x) { return x.sourceText === a.sourceText && x.translatedText === a.translatedText; });
      return { feedback: ex || null };
    },
    listQualityFeedback: async function () { return { items: load("qualityFeedback", []) }; },
    deleteQualityFeedback: async function (a) {
      save("qualityFeedback", load("qualityFeedback", []).filter(function (x) { return x.feedbackId !== a.feedbackId; })); return { ok: true };
    },
    getSettings: async function () { return { settings: load("settings", {}) }; },
    setSetting: async function (a) { var s = load("settings", {}); s[a.key] = a.value; save("settings", s); return { ok: true }; },
    submitFeedback: async function (a) {
      var items = load("feedback", []);
      items.unshift({ id: nextId("feedback"), category: a.category || "建议", content: a.content, contact: a.contact || "", createdAt: now() });
      save("feedback", items); return { ok: true };
    },
    listFeedback: async function () {
      return { items: load("feedback", []).map(function (x) { return { id: x.id, category: x.category, content: x.content, createdAt: x.createdAt }; }) };
    },
    stats: async function () {
      var h = load("history", []), v = load("vocab", []);
      return { translations: h.length, favorites: h.filter(function (x) { return x.favorite; }).length,
        vocab: v.length, mastered: v.filter(function (x) { return x.mastered; }).length,
        glossary: load("glossary", []).length, messages: load("chat", []).length,
        qualityFeedback: load("qualityFeedback", []).length,
        subtitleSessions: load("subtitles", []).length, practiceSessions: load("practice", []).length };
    },
    createSubtitleSession: async function (a) {
      var items = load("subtitles", []);
      var s = { id: nextId("subtitles"), fromLang: a.fromLang, toLang: a.toLang, createdAt: now(), lines: [] };
      items.unshift(s); save("subtitles", items); return { id: s.id };
    },
    addSubtitleLine: async function (a) {
      var items = load("subtitles", []), s = items.find(function (x) { return x.id === a.sessionId; });
      var line = { id: nextId("subtitleLines"), sourceText: a.sourceText, translatedText: a.translatedText || "",
        status: a.status || "done", offsetMs: a.offsetMs || 0 };
      if (s) { s.lines.push(line); save("subtitles", items); }
      return { id: line.id };
    },
    updateSubtitleLine: async function (a) {
      var items = load("subtitles", []);
      items.forEach(function (s) { s.lines.forEach(function (l) { if (l.id === a.id) l.translatedText = a.translatedText; }); });
      save("subtitles", items); return { ok: true };
    },
    listSubtitleSessions: async function () {
      return { items: load("subtitles", []).map(function (s) {
        return { id: s.id, fromLang: s.fromLang, toLang: s.toLang, lineCount: s.lines.length, createdAt: s.createdAt }; }) };
    },
    getSubtitleSession: async function (a) {
      var s = load("subtitles", []).find(function (x) { return x.id === a.id; });
      return { session: s || null };
    },
    deleteSubtitleSession: async function (a) {
      save("subtitles", load("subtitles", []).filter(function (x) { return x.id !== a.id; })); return { ok: true };
    },
    practiceTurn: async function () { throw new Error("静态版暂不支持 AI 口语陪练（需服务端 AI）。"); },
    createPracticeSession: async function (a) {
      var items = load("practice", []);
      var s = { id: nextId("practice"), topic: a.topic, lang: a.lang || "en", level: a.level || "beginner", createdAt: now(), turns: [] };
      items.unshift(s); save("practice", items); return { id: s.id };
    },
    appendPracticeTurns: async function (a) {
      var items = load("practice", []), s = items.find(function (x) { return x.id === a.sessionId; });
      if (s) a.turns.forEach(function (t) {
        s.turns.push({ id: nextId("practiceTurns"), role: t.role, text: t.text, correction: t.correction || "", explanation: t.explanation || "" });
      });
      save("practice", items); return { ok: true };
    },
    listPracticeSessions: async function () {
      return { items: load("practice", []).map(function (s) {
        return { id: s.id, topic: s.topic, lang: s.lang, level: s.level, turnCount: s.turns.length, createdAt: s.createdAt }; }) };
    },
    getPracticeSession: async function (a) {
      var s = load("practice", []).find(function (x) { return x.id === a.id; });
      return { session: s || null };
    },
    deletePracticeSession: async function (a) {
      save("practice", load("practice", []).filter(function (x) { return x.id !== a.id; })); return { ok: true };
    },
    dataSummary: async function () {
      return { categories: CATEGORIES.map(function (c) {
        return { key: c[0], label: c[1], description: c[2], count: catCount(c[0]) }; }) };
    },
    exportData: async function () {
      var data = {}, counts = {};
      CATEGORIES.forEach(function (c) { data[c[0]] = catData(c[0]); counts[c[0]] = catCount(c[0]); });
      return { json: JSON.stringify({ exportedAt: now(), version: 2, counts: counts,
        history: data.history, vocab: data.vocab, glossary: data.glossary, settings: data.settings, data: data }, null, 2),
        counts: counts };
    },
    deleteDataCategory: async function (a) {
      var n = catCount(a.category); catClear(a.category); return { ok: true, deleted: n };
    },
    clearAllData: async function () {
      var deleted = {};
      CATEGORIES.forEach(function (c) { deleted[c[0]] = catCount(c[0]); catClear(c[0]); });
      return { ok: true, deleted: deleted };
    }
  };

  var origFetch = window.fetch.bind(window);
  window.fetch = async function (input, init) {
    var url = typeof input === "string" ? input : (input && input.url) || "";
    if (url.indexOf("/api/actions") >= 0) {
      try {
        var body = JSON.parse((init && init.body) || "{}");
        var fn = actions[body.action];
        if (!fn) throw new Error("未知操作: " + body.action);
        var result = simpDeep(await fn(body.args || {}));
        return new Response(JSON.stringify({ result: result }), { status: 200, headers: { "Content-Type": "application/json" } });
      } catch (e) {
        return new Response(JSON.stringify({ error: (e && e.message) || "请求失败" }),
          { status: 500, headers: { "Content-Type": "application/json" } });
      }
    }
    return origFetch(input, init);
  };
  /* Unified TTS manager: compliant user-gesture initialization (no fake
     silent-play unlock claims), queue, mutex, segmented playback,
     diagnostics log without storing full private text. */
  var ttsLog = load("tts-log", []);
  function logTts(event, detail) {
    ttsLog.push({ t: Date.now(), event: event, detail: detail || {} });
    if (ttsLog.length > 100) ttsLog = ttsLog.slice(-100);
    save("tts-log", ttsLog);
  }

  /* Cantonese naturalness: copied written Chinese (書面語) read aloud
     verbatim sounds robotic. For TTS only (display text unchanged),
     convert common written forms to spoken Cantonese, strip markdown/
     emoji/links, keep longer intonation chunks and punctuation pauses. */
  function cleanForSpeech(text){
    return String(text||"")
      .replace(/https?:\/\/\S+/g,"")
      .replace(/[#>*_`~|]/g,"")
      .replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F]/gu,"")
      .replace(/\s+/g," ").trim();
  }
  var SPOKEN_YUE=[["我们","我哋"],["我們","我哋"],["你们","你哋"],["你們","你哋"],["他们","佢哋"],["他們","佢哋"],["她们","佢哋"],["她們","佢哋"],
    ["什麼","乜嘢"],["什么","乜嘢"],["為什麼","點解"],["为什么","點解"],["怎麼","點"],["怎么","點"],["現在","而家"],["现在","而家"],
    ["今天","今日"],["明天","聽日"],["昨天","琴日"],["沒有","冇"],["没有","冇"],["不是","唔係"],["不知道","唔知"],["不要","唔好"],
    ["謝謝你","唔該你"],["谢谢你","唔該你"],["謝謝","唔該"],["谢谢","唔該"],["多少錢","幾多錢"],["多少钱","幾多錢"],
    ["這裡","呢度"],["这里","呢度"],["那裡","嗰度"],["那里","嗰度"],["這個","呢個"],["这个","呢個"],["那個","嗰個"],["那个","嗰個"],
    ["是的","係嘅"],["是","係"],["的","嘅"],["了","咗"],["不","唔"],["這","呢"],["那","嗰"],["他","佢"],["她","佢"]];
  function spokenCantonese(text){
    var t=cleanForSpeech(text);
    SPOKEN_YUE.slice().sort(function(a,b){return b[0].length-a[0].length}).forEach(function(p){ t=t.split(p[0]).join(p[1]); });
    return t;
  }
  function speechChunks(text,isYue){
    var src=isYue?spokenCantonese(text):cleanForSpeech(text);
    var parts=src.match(/[^。！？!?；;\n]+[。！？!?；;]?/g)||[src];
    var out=[];
    parts.forEach(function(p){ p=p.trim(); if(!p)return;
      while(p.length>120){ var cut=Math.max(p.lastIndexOf("，",120),p.lastIndexOf("、",120),p.lastIndexOf(",",120)); if(cut<40)cut=120; out.push(p.slice(0,cut+1)); p=p.slice(cut+1); }
      if(p)out.push(p);
    });
    return out.map(function(t){ var pause=/[。！？!?]$/.test(t)?420:/[；;]$/.test(t)?300:/[，、,]$/.test(t)?180:260; return {text:t,pause:pause}; });
  }
  var TTS = {
    unlocked: false, rate: 1, voice: "", queue: [], playing: false, paused: false, currentLang: "", currentText: "", __resume: null,
    audio: null, ctx: null, listeners: {},
    on: function (ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    emit: function (ev, data) { (this.listeners[ev] || []).forEach(function (f) { try { f(data); } catch (e) {} }); logTts(ev, data); },
    initFromGesture: function () {
      try {
        var AC = window.AudioContext || window.webkitAudioContext;
        if (AC && !this.ctx) this.ctx = new AC();
        if (this.ctx && this.ctx.state === "suspended") this.ctx.resume();
        if (!this.audio) { this.audio = new Audio(); this.audio.preload = "auto"; this.audio.referrerPolicy = "no-referrer"; }
        this.unlocked = true; try { localStorage.setItem(PREFIX + "tts-unlocked", "1"); } catch (e) {}
        this.emit("unlocked", { ctxState: this.ctx ? this.ctx.state : "none" });
        var b = document.getElementById("tts-enable-btn"); if (b) b.remove();
      } catch (e) { this.emit("unlock-error", { msg: String(e && e.message || e) }); }
    },
    speak: function (text, lang) {
      var clean = String(text || "").trim();
      /* Natural voice first for Chinese (weather forecast etc.):
         iPhone Tingting / Android Xiaoxiao system voices sound like a
         person speaking in full sentences, unlike the robotic Baidu
         MP3. Whole sentences (no clause chopping -> no 一字一顿),
         forecast pace ~210 chars/min (rate 0.92), 320ms pause between
         sentences. Falls back to Baidu audio if synth fails to start. */
      if (clean && /^(zh|yue)/.test(lang || "")) {
        if (!window.speechSynthesis) {
          if (/^(yue|zh-hk)/i.test(lang || "")) { this.emit("cantonese-unavailable", { lang: lang, reason: "no-speech-synthesis" }); ttsToast("当前设备没有可用的粤语语音，未改用普通话朗读"); return { ok: false, engine: "none", lang: lang, error: "cantonese-voice-unavailable" }; }
        } else {
          return this.speakNatural(clean, lang);
        }
      }
      var segs = chunks(clean, 90).filter(Boolean);
      segs.forEach(function (s) { TTS.queue.push({ text: s, lang: lang || "en" }); });
      this.emit("queued", { segments: segs.length, len: clean.length, lang: lang });
      this.pump();
    },
    speakNatural: function (text, lang) {
      var self = this;
      var gen = (this.__synthGen = (this.__synthGen || 0) + 1);
      try { speechSynthesis.cancel(); } catch (e) {}
      if (this.audio) { try { this.audio.pause(); } catch (e) {} }
      this.queue = []; this.playing = true;
      var isYueEarly = /^(yue|zh-hk)/i.test(lang || "");
      var chunks2 = speechChunks(text, isYueEarly);
      var sentences = chunks2.map(function(c){return c.text;});
      this.emit("queued", { segments: sentences.length, len: text.length, lang: lang, engine: "system-natural" });
      var isYue = /^(yue|zh-hk)/i.test(lang || "");
      var voice = isYue ? pickCantoneseVoice() : pickNaturalVoice("zh");
      if (isYue && !voice) {
        /* Hard stop: no Cantonese voice -> report unavailable.
           Falling back to Mandarin here was the original bug. */
        this.playing = false;
        this.emit("cantonese-unavailable", { lang: lang, reason: "no-cantonese-voice", voices: (speechSynthesis.getVoices() || []).map(function (v) { return { name: v.name, lang: v.lang }; }) });
        ttsToast("当前设备没有可用的粤语语音，请在系统设置中下载粤语（香港）语音后再试。未改用普通话朗读。");
        return { ok: false, engine: "none", lang: lang, voice: null, error: "cantonese-voice-unavailable" };
      }
      var started = false, fellBack = false;
      var fallback = function () {
        if (fellBack || gen !== self.__synthGen) return;
        fellBack = true;
        try { speechSynthesis.cancel(); } catch (e) {}
        self.playing = false;
        if (isYue) {
          /* Cantonese synth failed to start: report, do NOT queue Mandarin audio. */
          self.emit("cantonese-unavailable", { lang: lang, reason: "synth-failed-to-start", voice: voiceInfo(voice) });
          ttsToast("粤语语音启动失败，未改用普通话朗读");
          return;
        }
        self.emit("natural-fallback", { lang: lang });
        chunks(text, 90).filter(Boolean).forEach(function (s) { TTS.queue.push({ text: s, lang: lang }); });
        self.pump();
      };
      var watchdog = setTimeout(function () { if (!started) fallback(); }, 2500);
      var i = 0;
      self.paused = false; self.currentLang = lang; self.currentText = text;
      var next = function () {
        if (gen !== self.__synthGen || fellBack) return;
        if (i >= sentences.length) { clearTimeout(watchdog); self.playing = false; self.paused = false; self.currentLang = ""; self.emit("ended", {}); return; }
        var curIdx = i; var u = new SpeechSynthesisUtterance(sentences[i++]); self.__curIdx = curIdx;
        u.lang = isYue ? (voice.lang || "zh-HK") : "zh-CN";
        try { if (voice) u.voice = voice; } catch (e) {}
        u.rate = isYue ? Math.min(1.15, Math.max(0.8, (self.cantoneseRate || 1) * (self.rate || 1))) : Math.min(1.1, Math.max(0.8, 0.92 * (self.rate || 1)));
        u.pitch = 1;
        u.onstart = function () { started = true; clearTimeout(watchdog); self.emit("playing", { lang: lang, engine: isYue ? "system-cantonese" : "system-mandarin", voice: voiceInfo(voice), utteranceLang: u.lang }); };
        u.onend = function () { if (self.paused) return; setTimeout(next, chunks2[curIdx] ? chunks2[curIdx].pause : 300); };
        u.onerror = function (e) {
          if (e && (e.error === "interrupted" || e.error === "canceled")) return;
          if (!started) fallback(); else setTimeout(next, 200);
        };
        try { speechSynthesis.speak(u); } catch (e) { fallback(); }
      };
      self.__resume = function () { i = self.__curIdx || 0; self.paused = false; self.playing = true; started = true; next(); };
      next();
      return { ok: true, engine: isYue ? "system-cantonese" : "system-mandarin", lang: isYue ? (voice.lang || "zh-HK") : "zh-CN", voice: voiceInfo(voice) };
    },
    pump: function () {
      if (this.playing || !this.queue.length) return;
      var item = this.queue.shift();
      if (/^(yue|zh-hk)/i.test(item.lang || "")) {
        this.emit("cantonese-unavailable", { lang: item.lang, reason: "cloud-audio-refused" });
        ttsToast("当前设备没有可用的粤语语音，未改用普通话朗读");
        this.pump(); return;
      }
      this.playing = true;
      if (!this.audio) { this.audio = new Audio(); this.audio.referrerPolicy = "no-referrer"; }
      var self = this;
      this.audio.onplaying = function () { self.emit("playing", { lang: item.lang, len: item.text.length }); };
      this.audio.onended = function () { self.playing = false; self.emit("ended", {}); self.pump(); };
      this.audio.onerror = function () { self.emit("error-retrying", { code: self.audio.error && self.audio.error.code }); };
      this.audio.src = ttsUrl(item.text, item.lang, Math.round(this.rate * 100));
      var p = this.audio.play();
      if (p) p.catch(function (e) { self.playing = false; self.emit("play-rejected", { name: e && e.name }); });
    },
    stop: function () { this.__synthGen = (this.__synthGen || 0) + 1; this.queue = []; this.playing = false; this.paused = false; this.currentLang = ""; this.__resume = null; if (this.audio) this.audio.pause(); if (window.speechSynthesis) speechSynthesis.cancel(); this.emit("stopped", {}); },
    pause: function () {
      if (!this.playing || this.paused) return { ok: false, action: "noop" };
      this.paused = true;
      /* iOS Safari speechSynthesis.pause() is unreliable; cancel the
         current utterance and remember the sentence index so resume
         re-speaks that sentence. Works for Mandarin and Cantonese. */
      try { speechSynthesis.cancel(); } catch (e) {}
      if (this.audio) this.audio.pause();
      this.emit("paused", { lang: this.currentLang });
      return { ok: true, action: "paused", lang: this.currentLang };
    },
    resume: function () {
      if (!this.paused) return { ok: false, action: "noop" };
      if (this.__resume) { this.__resume(); this.emit("resumed", { lang: this.currentLang }); return { ok: true, action: "resumed", lang: this.currentLang }; }
      this.paused = false; if (this.audio) this.audio.play();
      this.emit("resumed", { lang: this.currentLang });
      return { ok: true, action: "resumed", lang: this.currentLang };
    },
    toggle: function (text, lang) {
      var same = this.currentLang && String(lang||"").slice(0,2) === String(this.currentLang).slice(0,2) || (this.currentLang && /^(yue|zh-hk)/i.test(lang||"") && /^(yue|zh-hk)/i.test(this.currentLang));
      if (this.playing && !this.paused && same) return this.pause();
      if (this.paused && same) return this.resume();
      var r = this.speak(text, lang);
      return { ok: !r || r.ok !== false, action: "started", lang: lang, result: r };
    },
    getState: function () { return { playing: this.playing, paused: this.paused, lang: this.currentLang }; },
    cantoneseRate: (function(){ try { var v = parseFloat(localStorage.getItem("cantonese-rate")); return (v>=0.8&&v<=1.15)?v:1; } catch(e){ return 1; } })(),
    setCantoneseRate: function (r) { this.cantoneseRate = Math.min(1.15, Math.max(0.8, r || 1)); try { localStorage.setItem("cantonese-rate", String(this.cantoneseRate)); } catch(e){} return this.cantoneseRate; },
    __prosody: { spokenCantonese: spokenCantonese, speechChunks: speechChunks, cleanForSpeech: cleanForSpeech },
    setRate: function (r) { this.rate = Math.min(2, Math.max(0.5, r || 1)); if (this.audio) this.audio.playbackRate = this.rate; },
    setVoice: function (v) { this.voice = v || ""; },
    getVoices: function () { return (window.speechSynthesis ? speechSynthesis.getVoices() : []).map(voiceInfo); },
    getCantoneseVoice: function () { return voiceInfo(pickCantoneseVoice()); },
    getMandarinVoice: function () { return voiceInfo(pickNaturalVoice("zh")); },
    isCantoneseVoice: isCantoneseVoice,
    speakCantonese: function (text) { return this.speak(text, "yue"); },
    speakMandarin: function (text) { return this.speak(text, "zh"); },
    getStatus: function () { return { unlocked: this.unlocked, playing: this.playing, queued: this.queue.length, rate: this.rate, voice: this.voice, log: ttsLog.slice(-20) }; }
  };
  window.TTSManager = TTS;
  document.addEventListener("pointerdown", function () { TTS.initFromGesture(); }, { capture: true });
  window.addEventListener("pagehide", function () { TTS.stop(); });
  if (/iPhone|iPad/.test(navigator.userAgent) && /Safari/.test(navigator.userAgent)) {
    document.addEventListener("DOMContentLoaded", function () {
      if (document.getElementById("tts-enable-btn")) return; try { if (localStorage.getItem(PREFIX + "tts-unlocked")) return; } catch (e) {}
      var b = document.createElement("button");
      b.id = "tts-enable-btn"; b.textContent = "🔊 启用朗读";
      b.style.cssText = "position:fixed;right:14px;bottom:96px;z-index:9999;background:#0ea5e9;color:#fff;border:0;border-radius:999px;padding:10px 16px;font-size:15px;box-shadow:0 4px 16px rgba(0,0,0,.35)";
      b.onclick = function () { TTS.initFromGesture(); TTS.speak("朗读已启用", "zh"); };
      document.body.appendChild(b);
    });
  }
})();
