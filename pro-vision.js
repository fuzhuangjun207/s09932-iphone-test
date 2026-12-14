/*!
 * pro-vision.js — 翻译站 Pro 视觉 / 字幕模块（独立自包含文件）
 *
 * 功能：
 *  1) 图片覆盖翻译：上传/拖拽图片 → Tesseract.js (CDN) OCR 带 bbox →
 *     逐块翻译（Google gtx 优先，MyMemory 兜底）→ 译文覆盖在原图位置，
 *     可直接点击编辑 → Canvas 合成导出 PNG。
 *  2) 实时摄像头翻译：getUserMedia 预览 → 定时截帧 OCR + 翻译覆盖，
 *     开始/停止、单帧翻译、权限错误明确提示。
 *  3) 字幕中心增强：导入/粘贴 SRT·VTT·纯文本，样式设置（字号/颜色/
 *     背景/位置），点击单词查词，逐句 / 全部回放 TTS（复用
 *     window.TTSManager，如存在），导出 TXT / SRT / PDF（打印）。
 *
 * 用法：在页面任意位置引入本文件即可（无需改宿主代码）：
 *   <script src="pro-vision.js"></script>
 * 右下角会出现「Pro 视觉」按钮，点击打开多页签面板。
 *
 * 宿主可选集成 API：window.ProVision = { open, close, toggle,
 *   setSubtitles(list), addSubtitle(item), translateText(text, target) }
 *   list 元素形如 { start, end, text, translation }（start/end 为秒，可省略）。
 *
 * 限制：OCR 依赖 CDN 与网络，首次加载语言包较慢；摄像头需 HTTPS/localhost
 * 且用户授权；免费翻译接口有频率/长度限制；PDF 为浏览器打印另存。
 */
(function () {
  'use strict';
  if (window.__ProVisionLoaded) return;
  window.__ProVisionLoaded = true;

  var TESSERACT_CDN = 'multi-source via ocr-cdn.js (npmmirror/staticfile/bootcdn/fastly/gcore/jsdelivr)';
  var VERSION = '1.0.0';

  /* ---------------- 通用工具 ---------------- */
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function clamp(n, a, b) { return Math.max(a, Math.min(b, n)); }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function fmtTime(sec) {
    if (sec == null || isNaN(sec)) return '--:--';
    sec = Math.max(0, Math.floor(sec));
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? pad2(h) + ':' : '') + pad2(m) + ':' + pad2(s);
  }
  function fmtSrtTime(sec) {
    sec = Math.max(0, sec || 0);
    var ms = Math.round((sec - Math.floor(sec)) * 1000);
    var t = Math.floor(sec);
    return pad2(Math.floor(t / 3600)) + ':' + pad2(Math.floor((t % 3600) / 60)) + ':' +
      pad2(t % 60) + ',' + ('00' + ms).slice(-3);
  }
  function downloadBlob(blob, filename) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
  }
  function fetchTimeout(url, ms) {
    var ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, ms || 9000) : null;
    return fetch(url, ctrl ? { signal: ctrl.signal } : undefined).then(function (r) {
      if (timer) clearTimeout(timer);
      return r;
    }, function (e) { if (timer) clearTimeout(timer); throw e; });
  }
  function store(key, val) {
    try {
      if (val === undefined) return JSON.parse(localStorage.getItem(key) || 'null');
      localStorage.setItem(key, JSON.stringify(val));
    } catch (e) { return null; }
  }

  /* ---------------- 翻译：Google gtx 优先，MyMemory 兜底 ---------------- */
  var translateCache = new Map();
  function detectLang(text) {
    if (/[\u3040-\u30ff]/.test(text)) return 'ja';
    if (/[\uac00-\ud7af]/.test(text)) return 'ko';
    if (/[\u4e00-\u9fff]/.test(text)) return 'zh-CN';
    if (/[\u0400-\u04ff]/.test(text)) return 'ru';
    if (/[\u0600-\u06ff]/.test(text)) return 'ar';
    return 'en';
  }
  function translateViaGtx(text, target, source) {
    var url = 'https://translate.googleapis.com/translate_a/single?client=gtx&sl=' +
      encodeURIComponent(source || 'auto') + '&tl=' + encodeURIComponent(target) +
      '&dt=t&q=' + encodeURIComponent(text);
    return fetchTimeout(url, 9000).then(function (r) {
      if (!r.ok) throw new Error('gtx HTTP ' + r.status);
      return r.json();
    }).then(function (data) {
      if (!data || !Array.isArray(data[0])) throw new Error('gtx 响应异常');
      var out = data[0].map(function (seg) { return (seg && seg[0]) || ''; }).join('');
      if (!out) throw new Error('gtx 空译文');
      return out;
    });
  }
  function translateViaMyMemory(text, target, source) {
    var src = (!source || source === 'auto') ? detectLang(text) : source;
    if (src === target) return Promise.resolve(text);
    var url = 'https://api.mymemory.translated.net/get?q=' + encodeURIComponent(text.slice(0, 480)) +
      '&langpair=' + encodeURIComponent(src + '|' + target);
    return fetchTimeout(url, 9000).then(function (r) {
      if (!r.ok) throw new Error('MyMemory HTTP ' + r.status);
      return r.json();
    }).then(function (data) {
      var out = data && data.responseData && data.responseData.translatedText;
      if (!out || /QUERY LENGTH LIMIT|INVALID|NO QUERY/i.test(out)) {
        throw new Error('MyMemory 无可用译文');
      }
      return out;
    });
  }
  function translateText(text, target, source) {
    text = String(text || '').trim();
    if (!text) return Promise.resolve('');
    target = target || 'zh-CN';
    var key = (source || 'auto') + '|' + target + '|' + text;
    if (translateCache.has(key)) return Promise.resolve(translateCache.get(key));
    return translateViaGtx(text, target, source).catch(function () {
      return translateViaMyMemory(text, target, source);
    }).then(function (out) {
      translateCache.set(key, out);
      return out;
    });
  }
  /* 并发受限的逐块翻译，避免免费接口限流 */
  function translateBlocks(blocks, target, onProgress) {
    var idx = 0, done = 0;
    function worker() {
      if (idx >= blocks.length) return Promise.resolve();
      var b = blocks[idx++];
      return translateText(b.text, target).then(function (out) {
        b.translated = out;
      }).catch(function () {
        b.translated = b.text; /* 单块失败保留原文，不中断整体 */
        b.failed = true;
      }).then(function () {
        done++;
        if (onProgress) onProgress(done, blocks.length);
        return worker();
      });
    }
    var lanes = [];
    for (var i = 0; i < Math.min(3, blocks.length); i++) lanes.push(worker());
    return Promise.all(lanes).then(function () { return blocks; });
  }

  /* ---------------- TTS：复用 window.TTSManager，否则 speechSynthesis ---------------- */
  function speak(text, lang) {
    text = String(text || '').trim();
    if (!text) return Promise.resolve();
    lang = lang || detectLang(text);
    var mgr = window.TTSManager;
    if (mgr) {
      var methods = ['speak', 'speakText', 'play', 'tts', 'read', 'say'];
      for (var i = 0; i < methods.length; i++) {
        if (typeof mgr[methods[i]] === 'function') {
          try {
            var r = mgr[methods[i]](text, lang);
            if (r && typeof r.then === 'function') return r.catch(function () { return speakFallback(text, lang); });
            /* 管理器无完成回调时按字数估算时长，供逐句连播 */
            return new Promise(function (res) { setTimeout(res, clamp(text.length * 220, 900, 12000)); });
          } catch (e) { break; }
        }
      }
    }
    return speakFallback(text, lang);
  }
  function speakFallback(text, lang) {
    return new Promise(function (resolve) {
      if (!('speechSynthesis' in window)) { resolve(); return; }
      try {
        window.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(text);
        u.lang = lang === 'zh-CN' ? 'zh-CN' : lang;
        u.rate = 0.95;
        var voices = window.speechSynthesis.getVoices() || [];
        var prefix = u.lang.slice(0, 2).toLowerCase();
        for (var i = 0; i < voices.length; i++) {
          if ((voices[i].lang || '').toLowerCase().indexOf(prefix) === 0) { u.voice = voices[i]; break; }
        }
        u.onend = resolve; u.onerror = resolve;
        window.speechSynthesis.speak(u);
        setTimeout(resolve, clamp(text.length * 400, 4000, 30000)); /* 兜底防卡死 */
      } catch (e) { resolve(); }
    });
  }
  function stopSpeak() {
    try { if (window.TTSManager && typeof window.TTSManager.stop === 'function') window.TTSManager.stop(); } catch (e) {}
    try { if ('speechSynthesis' in window) window.speechSynthesis.cancel(); } catch (e) {}
  }

  /* ---------------- Tesseract.js 懒加载与 OCR ---------------- */
  var tessLoadPromise = null, tessWorker = null, tessWorkerLang = null;
  function loadTesseract() {
    // v65 多源备用:国内镜像优先,逐源超时切换(ocr-cdn.js)
    if (window.Tesseract) return Promise.resolve(window.Tesseract);
    if (tessLoadPromise) return tessLoadPromise;
    tessLoadPromise = window.__ocrCdn.load().catch(function (e) { tessLoadPromise = null; throw e; });
    return tessLoadPromise;
  }
  function getWorker(lang, onProgress) {
    return loadTesseract().then(function (Tesseract) {
      if (tessWorker && tessWorkerLang === lang) return tessWorker;
      var logger = function (m) {
        if (onProgress && m && typeof m.progress === 'number') {
          onProgress(m.status || '识别中', m.progress);
        }
      };
      var old = tessWorker;
      tessWorker = null; tessWorkerLang = null;
      var terminateOld = old ? Promise.resolve(old.terminate()).catch(function () {}) : Promise.resolve();
      return terminateOld.then(function () {
        /* v5: createWorker(lang, oem, options)；失败则尝试 v4 风格 */
        return window.__ocrCdn.createWorker(lang, logger).catch(function () {
          return Promise.resolve(Tesseract.createWorker(window.__ocrCdn.options({ logger: logger }))).then(function (w) {
            return Promise.resolve(w.loadLanguage(lang))
              .then(function () { return w.initialize(lang); })
              .then(function () { return w; });
          });
        });
      }).then(function (w) {
        tessWorker = w; tessWorkerLang = lang;
        return w;
      });
    });
  }
  /* 从 Tesseract 结果提取带 bbox 的行级文本块 */
  function extractBlocks(data) {
    var blocks = [];
    function push(text, bbox, conf) {
      text = String(text || '').replace(/\s+/g, ' ').trim();
      if (!text || !bbox) return;
      if (typeof conf === 'number' && conf < 25) return;
      blocks.push({
        id: 'b' + blocks.length + '_' + Date.now().toString(36),
        text: text, translated: '', failed: false,
        bbox: { x0: bbox.x0, y0: bbox.y0, x1: bbox.x1, y1: bbox.y1 },
        confidence: conf
      });
    }
    if (data && Array.isArray(data.blocks) && data.blocks.length) {
      data.blocks.forEach(function (blk) {
        (blk.paragraphs || []).forEach(function (p) {
          (p.lines || []).forEach(function (line) { push(line.text, line.bbox, line.confidence); });
        });
      });
    }
    if (!blocks.length && data && Array.isArray(data.lines)) {
      data.lines.forEach(function (line) { push(line.text, line.bbox, line.confidence); });
    }
    if (!blocks.length && data && Array.isArray(data.words)) {
      /* 只有词级结果时按纵向重叠聚合成行 */
      var words = data.words.filter(function (w) { return w.text && w.bbox; })
        .sort(function (a, b) { return (a.bbox.y0 - b.bbox.y0) || (a.bbox.x0 - b.bbox.x0); });
      var cur = null;
      words.forEach(function (w) {
        var h = w.bbox.y1 - w.bbox.y0;
        if (cur && Math.abs(w.bbox.y0 - cur.bbox.y0) < Math.max(8, h * 0.6)) {
          cur.text += ' ' + w.text;
          cur.bbox.x1 = Math.max(cur.bbox.x1, w.bbox.x1);
          cur.bbox.y0 = Math.min(cur.bbox.y0, w.bbox.y0);
          cur.bbox.y1 = Math.max(cur.bbox.y1, w.bbox.y1);
        } else {
          cur = { text: w.text, bbox: { x0: w.bbox.x0, y0: w.bbox.y0, x1: w.bbox.x1, y1: w.bbox.y1 }, confidence: w.confidence };
          blocks.push(cur);
        }
      });
      blocks = blocks.map(function (b, i) {
        return { id: 'bw' + i, text: b.text.trim(), translated: '', failed: false, bbox: b.bbox, confidence: b.confidence };
      }).filter(function (b) { return b.text; });
    }
    return blocks;
  }
  function ocrRecognize(source, lang, onProgress) {
    return getWorker(lang, onProgress).then(function (worker) {
      var attempt;
      try { attempt = worker.recognize(source, {}, { blocks: true, text: true }); }
      catch (e) { attempt = Promise.reject(e); }
      return Promise.resolve(attempt).catch(function () {
        return worker.recognize(source);
      });
    }).then(function (res) {
      return extractBlocks(res && res.data ? res.data : res);
    });
  }

  /* ---------------- 状态与设置 ---------------- */
  var saved = store('pro-vision-settings') || {};
  var state = {
    open: false, tab: 'image',
    ocrLang: saved.ocrLang || 'eng',
    targetLang: saved.targetLang || 'zh-CN',
    image: { url: null, name: '', natW: 0, natH: 0, blocks: [], showOverlay: true, busy: false },
    camera: { stream: null, timer: null, busy: false, auto: true, intervalSec: 3, blocks: [], frameW: 0, frameH: 0, gen: 0, pendingManual: false, fails: 0 },
    subs: [], subSelected: -1, playingAll: false,
    subStyle: Object.assign(
      { fontSize: 22, color: '#ffffff', bg: '#000000', bgOpacity: 0.65, position: 'bottom', bold: true },
      saved.subStyle || {})
  };
  function saveSettings() {
    store('pro-vision-settings', {
      ocrLang: state.ocrLang, targetLang: state.targetLang, subStyle: state.subStyle
    });
  }

  var OCR_LANGS = [
    ['eng', '英文'], ['chi_sim', '简体中文'], ['chi_sim+eng', '中英混合'],
    ['chi_tra', '繁体中文'], ['jpn', '日文'], ['kor', '韩文'],
    ['fra', '法文'], ['deu', '德文'], ['spa', '西班牙文'], ['rus', '俄文'], ['ara', '阿拉伯文']
  ];
  var TARGET_LANGS = [
    ['zh-CN', '简体中文'], ['zh-TW', '繁体中文'], ['en', 'English'], ['ja', '日本語'],
    ['ko', '한국어'], ['fr', 'Français'], ['de', 'Deutsch'], ['es', 'Español'],
    ['ru', 'Русский'], ['ar', 'العربية'], ['pt', 'Português'], ['it', 'Italiano']
  ];
  function langOptions(list, current) {
    return list.map(function (p) {
      return '<option value="' + esc(p[0]) + '"' + (p[0] === current ? ' selected' : '') + '>' + esc(p[1]) + '</option>';
    }).join('');
  }

  /* ---------------- UI 骨架 ---------------- */
  var CSS = [
    '#pv-root{position:fixed;inset:0;pointer-events:none;z-index:2147483000;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;color:#e8ecf4}',
    '#pv-root *{box-sizing:border-box}',
    '#pv-fab{display:none;align-items:center;gap:7px;border:1px solid rgba(125,211,252,.55);background:linear-gradient(135deg,#0b1220,#12304a);color:#e0f2fe;padding:11px 16px;border-radius:999px;cursor:pointer;font-size:14px;font-weight:700;box-shadow:0 10px 28px rgba(0,0,0,.45)}',
    '#pv-fab:hover{filter:brightness(1.25)}',
    '#pv-panel{display:none;position:fixed;inset:0;width:100%;height:100dvh;flex-direction:column;background:#0a0f1a;pointer-events:auto;padding-top:env(safe-area-inset-top);border:1px solid rgba(125,211,252,.35);border-radius:16px;box-shadow:0 24px 60px rgba(0,0,0,.6);overflow:hidden}',
    '#pv-panel.pv-open{display:flex}',
    '.pv-head{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid rgba(148,163,184,.25)}',
    '.pv-head b{font-size:15px;flex:1}.pv-head small{color:#94a3b8;font-weight:400}',
    '.pv-x{background:none;border:0;color:#cbd5e1;font-size:20px;cursor:pointer;line-height:1;padding:2px 6px}',
    '.pv-tabs{display:flex;gap:6px;padding:10px 12px 0}',
    '.pv-tab{flex:1;padding:9px 4px;border-radius:10px 10px 0 0;border:1px solid rgba(148,163,184,.25);border-bottom:0;background:rgba(30,41,59,.55);color:#cbd5e1;cursor:pointer;font-size:13.5px;font-weight:600}',
    '.pv-tab.pv-active{background:rgba(14,116,233,.28);color:#fff;border-color:rgba(125,211,252,.6)}',
    '.pv-body{flex:1;overflow-y:auto;padding:14px;border-top:1px solid rgba(125,211,252,.35)}',
    '.pv-page{display:none}.pv-page.pv-active{display:block}',
    '.pv-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}',
    '.pv-row label{font-size:12.5px;color:#94a3b8}',
    '.pv-select,.pv-input,.pv-textarea{background:#0f1a2c;color:#e8ecf4;border:1px solid rgba(148,163,184,.4);border-radius:8px;padding:7px 9px;font-size:13px}',
    '.pv-textarea{width:100%;min-height:88px;resize:vertical;line-height:1.55}',
    '.pv-btn{background:linear-gradient(135deg,#0284c7,#2563eb);color:#fff;border:0;border-radius:9px;padding:8px 14px;font-size:13px;font-weight:700;cursor:pointer}',
    '.pv-btn:hover{filter:brightness(1.15)}.pv-btn:disabled{opacity:.45;cursor:not-allowed;filter:none}',
    '.pv-btn.pv-ghost{background:rgba(51,65,85,.8);color:#e2e8f0;border:1px solid rgba(148,163,184,.4)}',
    '.pv-btn.pv-danger{background:linear-gradient(135deg,#dc2626,#991b1b)}',
    '.pv-btn.pv-sm{padding:5px 10px;font-size:12px;border-radius:7px}',
    '.pv-status{font-size:12.5px;color:#7dd3fc;min-height:18px;margin:6px 0;white-space:pre-wrap;word-break:break-word}',
    '.pv-status.pv-err{color:#fca5a5}',
    '.pv-progress{height:6px;background:rgba(51,65,85,.8);border-radius:99px;overflow:hidden;display:none;margin:6px 0}',
    '.pv-progress i{display:block;height:100%;width:0;background:linear-gradient(90deg,#38bdf8,#818cf8);transition:width .25s}',
    '.pv-drop{border:1.6px dashed rgba(125,211,252,.55);border-radius:12px;padding:20px 12px;text-align:center;color:#a5c8e8;font-size:13.5px;cursor:pointer;background:rgba(14,116,233,.07)}',
    '.pv-drop.pv-over{background:rgba(14,116,233,.22);color:#fff}',
    '.pv-stage{position:relative;width:100%;margin-top:10px;border-radius:10px;overflow:hidden;background:#020617;line-height:0}',
    '.pv-stage img,.pv-stage video{width:100%;display:block}',
    '.pv-stage video{height:100%;object-fit:cover}',
    '.pv-overlay{position:absolute;inset:0;line-height:normal}',
    '.pv-block{position:absolute;background:rgba(255,255,255,.93);color:#0f172a;border-radius:3px;padding:1px 3px;overflow:hidden;word-break:break-word;line-height:1.25;box-shadow:0 1px 4px rgba(0,0,0,.35);outline:none;cursor:text}',
    '.pv-block:focus{background:#fef9c3;z-index:5;overflow:visible;min-height:1.4em}',
    '.pv-block.pv-failed{background:rgba(254,226,226,.94)}',
    '.pv-pair{display:flex;gap:8px;align-items:flex-start;padding:8px;border:1px solid rgba(148,163,184,.22);border-radius:9px;margin:6px 0;background:rgba(15,26,44,.65)}',
    '.pv-pair .pv-orig{flex:1;font-size:12.5px;color:#94a3b8;word-break:break-word;padding-top:6px}',
    '.pv-pair input{flex:1.2}',
    '.pv-hint{font-size:12px;color:#7c8aa0;line-height:1.6;margin:8px 0}',
    '.pv-sub-preview{position:relative;height:170px;border-radius:12px;overflow:hidden;background:linear-gradient(160deg,#1e293b,#0b3b5e 55%,#312e81);display:flex;padding:14px;margin:10px 0}',
    '.pv-sub-preview.pv-pos-top{align-items:flex-start;justify-content:center}',
    '.pv-sub-preview.pv-pos-center{align-items:center;justify-content:center}',
    '.pv-sub-preview.pv-pos-bottom{align-items:flex-end;justify-content:center}',
    '.pv-sub-line{text-align:center;border-radius:8px;padding:4px 14px;max-width:94%;line-height:1.45;word-break:break-word}',
    '.pv-sub-item{padding:9px 10px;border:1px solid rgba(148,163,184,.22);border-radius:10px;margin:6px 0;background:rgba(15,26,44,.65);cursor:pointer}',
    '.pv-sub-item.pv-sel{border-color:#38bdf8;background:rgba(14,116,233,.16)}',
    '.pv-sub-meta{display:flex;gap:8px;align-items:center;font-size:11.5px;color:#7c8aa0;margin-bottom:4px}',
    '.pv-sub-meta .pv-sp{flex:1}',
    '.pv-word{cursor:pointer;border-radius:3px;padding:0 1px}.pv-word:hover{background:rgba(56,189,248,.35);color:#fff}',
    '.pv-sub-trans{font-size:13px;color:#a5d8ff;margin-top:3px;line-height:1.5}',
    '.pv-lookup{display:none;border:1px solid rgba(125,211,252,.5);background:rgba(8,47,73,.75);border-radius:11px;padding:11px 13px;margin:10px 0;font-size:13px;line-height:1.65}',
    '.pv-lookup b{font-size:16px}.pv-lookup .pv-phon{color:#7dd3fc;margin-left:8px}',
    '.pv-style-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px 14px;margin:8px 0}',
    '.pv-style-grid label{font-size:12.5px;color:#94a3b8;display:flex;align-items:center;gap:8px}',
    '.pv-style-grid input[type=range]{flex:1;min-width:0}',
    '.pv-style-grid input[type=color]{width:38px;height:28px;border:0;background:none;padding:0;cursor:pointer}',
    '@media (max-width:560px){.pv-style-grid{grid-template-columns:1fr}#pv-panel{height:100dvh}}'
  ].join('\n');

  var root, el = {};
  function $(sel) { return root.querySelector(sel); }
  function setStatus(page, msg, isErr) {
    var node = el[page + 'Status'];
    if (!node) return;
    node.textContent = msg || '';
    node.classList.toggle('pv-err', !!isErr);
  }
  function setProgress(page, ratio) {
    var bar = el[page + 'Progress'];
    if (!bar) return;
    if (ratio == null) { bar.style.display = 'none'; return; }
    bar.style.display = 'block';
    bar.firstElementChild.style.width = Math.round(clamp(ratio, 0, 1) * 100) + '%';
  }

  function buildUI() {
    var style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);

    root = document.createElement('div');
    root.id = 'pv-root';
    root.innerHTML =
      '<div id="pv-panel" role="dialog" aria-label="Pro 视觉与字幕">' +
        '<div class="pv-head"><b>Pro 视觉 / 字幕 <small>v' + VERSION + '</small></b>' +
          '<button class="pv-x" id="pv-close" aria-label="关闭">×</button></div>' +
        '<div class="pv-tabs">' +
          '<button class="pv-tab pv-active" data-tab="image">图片翻译</button>' +
          '<button class="pv-tab" data-tab="camera">摄像头实时</button>' +
          '<button class="pv-tab" data-tab="subs">字幕中心</button>' +
        '</div>' +
        '<div class="pv-body">' +

        /* ---- 图片页 ---- */
        '<section class="pv-page pv-active" id="pv-page-image">' +
          '<div class="pv-drop" id="pv-drop">把图片拖到这里，或用下方按钮选择<br><small>支持 JPG / PNG / WebP，译文将覆盖在原文位置</small></div>' +
          '<div class="pv-row"><button class="pv-btn" id="pv-pick-album">从相册选择</button>' +
            '<button class="pv-btn pv-ghost" id="pv-pick-camera">拍照</button>' +
            '<button class="pv-btn pv-ghost" id="pv-pick-file">选择文件</button></div>' +
          '<input type="file" id="pv-file" accept="image/*" aria-label="从相册选择图片" hidden>' +
          '<input type="file" id="pv-file-camera" accept="image/*" capture="environment" aria-label="拍照" hidden>' +
          '<input type="file" id="pv-file-doc" accept="image/jpeg,image/png,image/webp,image/gif,.jpg,.jpeg,.png,.webp,.gif" aria-label="选择图片文件" hidden>' +
          '<div class="pv-row"><label>原文语言</label><select class="pv-select" id="pv-ocr-lang">' + langOptions(OCR_LANGS, state.ocrLang) + '</select>' +
            '<label>译为</label><select class="pv-select pv-target">' + langOptions(TARGET_LANGS, state.targetLang) + '</select></div>' +
          '<div class="pv-row"><button class="pv-btn" id="pv-img-ocr" disabled>识别并翻译</button>' +
            '<button class="pv-btn pv-ghost" id="pv-img-toggle" disabled>隐藏译文</button>' +
            '<button class="pv-btn pv-ghost" id="pv-img-copy" disabled>复制译文</button>' +
            '<button class="pv-btn pv-ghost" id="pv-img-save" disabled>保存图片</button></div>' +
          '<div class="pv-progress" id="pv-image-progress"><i></i></div>' +
          '<div class="pv-status" id="pv-image-status"></div>' +
          '<div class="pv-stage" id="pv-img-stage" style="display:none"><img id="pv-img" alt="待翻译图片">' +
            '<div class="pv-overlay" id="pv-img-overlay"></div></div>' +
          '<p class="pv-hint">覆盖在图上的译文可直接点击修改；下方列表也可编辑，两处实时同步。保存图片会把译文合成进原图导出 PNG。</p>' +
          '<div id="pv-img-list"></div>' +
        '</section>' +

        /* ---- 摄像头页 ---- */
        '<section class="pv-page" id="pv-page-camera">' +
          '<div class="pv-row"><label>原文语言</label><select class="pv-select pv-ocr-lang2">' + langOptions(OCR_LANGS, state.ocrLang) + '</select>' +
            '<label>译为</label><select class="pv-select pv-target">' + langOptions(TARGET_LANGS, state.targetLang) + '</select>' +
            '<label>间隔</label><select class="pv-select" id="pv-cam-interval">' +
              '<option value="2">2 秒</option><option value="3" selected>3 秒</option><option value="5">5 秒</option><option value="8">8 秒</option></select></div>' +
          '<div class="pv-row"><button class="pv-btn" id="pv-cam-start">开始摄像头</button>' +
            '<button class="pv-btn pv-danger" id="pv-cam-stop" disabled>停止</button>' +
            '<button class="pv-btn pv-ghost" id="pv-cam-snap" disabled>翻译当前帧</button>' +
            '<label><input type="checkbox" id="pv-cam-auto" checked> 定时自动翻译</label></div>' +
          '<div class="pv-progress" id="pv-camera-progress"><i></i></div>' +
          '<div class="pv-status" id="pv-camera-status">摄像头画面仅在本机处理；截帧图片只用于 OCR 识别。需在 HTTPS 或 localhost 下使用。</div>' +
          '<div class="pv-stage" id="pv-cam-stage" style="display:none;aspect-ratio:4/3">' +
            '<video id="pv-video" playsinline muted autoplay></video>' +
            '<div class="pv-overlay" id="pv-cam-overlay"></div></div>' +
          '<div id="pv-cam-list"></div>' +
          '<p class="pv-hint">提示：把镜头对准路牌、菜单、包装等文字，尽量保持稳定、光线充足。OCR 在本机运行，间隔太短可能跟不上识别速度，系统会自动跳过未完成的轮次。</p>' +
        '</section>' +

        /* ---- 字幕页 ---- */
        '<section class="pv-page" id="pv-page-subs">' +
          '<textarea class="pv-textarea" id="pv-sub-input" placeholder="粘贴字幕：支持 SRT / VTT 格式，或一行一句的纯文本…"></textarea>' +
          '<div class="pv-row"><button class="pv-btn" id="pv-sub-parse">导入文本</button>' +
            '<button class="pv-btn pv-ghost" id="pv-sub-file-btn">导入文件</button>' +
            '<input type="file" id="pv-sub-file" accept=".srt,.vtt,.txt" hidden>' +
            '<button class="pv-btn pv-ghost" id="pv-sub-page">从页面抓取</button>' +
            '<button class="pv-btn pv-ghost" id="pv-sub-sample">示例</button></div>' +
          '<div class="pv-row"><label>译为</label><select class="pv-select pv-target">' + langOptions(TARGET_LANGS, state.targetLang) + '</select>' +
            '<button class="pv-btn pv-ghost" id="pv-sub-translate-all">翻译全部</button>' +
            '<button class="pv-btn pv-ghost" id="pv-sub-play-all">逐句连播</button>' +
            '<button class="pv-btn pv-ghost" id="pv-sub-stop">停止朗读</button></div>' +
          '<div class="pv-status" id="pv-subs-status"></div>' +
          '<div class="pv-lookup" id="pv-lookup"></div>' +
          '<div class="pv-sub-preview pv-pos-bottom" id="pv-sub-preview"><div class="pv-sub-line" id="pv-sub-preview-line">字幕预览（点击下方任意一句）</div></div>' +
          '<div class="pv-style-grid">' +
            '<label>字号 <input type="range" id="pv-st-size" min="14" max="40" step="1"><span id="pv-st-size-v"></span></label>' +
            '<label>位置 <select class="pv-select" id="pv-st-pos"><option value="top">顶部</option><option value="center">居中</option><option value="bottom">底部</option></select></label>' +
            '<label>文字颜色 <input type="color" id="pv-st-color"></label>' +
            '<label>背景颜色 <input type="color" id="pv-st-bg"></label>' +
            '<label>背景不透明度 <input type="range" id="pv-st-opacity" min="0" max="1" step="0.05"><span id="pv-st-opacity-v"></span></label>' +
            '<label><input type="checkbox" id="pv-st-bold"> 粗体</label>' +
          '</div>' +
          '<div class="pv-row"><span style="font-size:12.5px;color:#94a3b8">导出：</span>' +
            '<button class="pv-btn pv-ghost pv-sm" id="pv-exp-txt">TXT</button>' +
            '<button class="pv-btn pv-ghost pv-sm" id="pv-exp-srt">SRT</button>' +
            '<button class="pv-btn pv-ghost pv-sm" id="pv-exp-pdf">PDF（打印）</button></div>' +
          '<p class="pv-hint">点击字幕中的任意单词可查词（英文含音标与释义）；每句右侧可单独朗读或翻译。</p>' +
          '<div id="pv-sub-list"></div>' +
        '</section>' +

        '</div></div>' +
      '<button id="pv-fab" aria-label="打开 Pro 视觉与字幕面板">' +
        '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><circle cx="12" cy="12" r="3.2"/></svg>' +
        'Pro 视觉</button>';
    document.body.appendChild(root);

    el.panel = $('#pv-panel');
    el.imageStatus = $('#pv-image-status'); el.cameraStatus = $('#pv-camera-status'); el.subsStatus = $('#pv-subs-status');
    el.imageProgress = $('#pv-image-progress'); el.cameraProgress = $('#pv-camera-progress');

    bindEvents();
    if (!window.__pvReleaseOnHide) { window.__pvReleaseOnHide = true;
      document.addEventListener('visibilitychange', function(){ if(document.hidden && state.camera.stream){ stopCamera(); setStatus('camera','已切后台，摄像头已释放，回来点开启继续。'); }});
      window.addEventListener('pagehide', function(){ if(state.camera.stream) stopCamera(); });
    }
    applySubStyle();
    renderSubs();
  }

  function switchTab(tab) {
    if (tab !== 'camera' && state.camera.stream) { stopCamera(); setStatus('camera','已切页，摄像头已释放。'); }
    state.tab = tab;
    root.querySelectorAll('.pv-tab').forEach(function (t) {
      t.classList.toggle('pv-active', t.getAttribute('data-tab') === tab);
    });
    root.querySelectorAll('.pv-page').forEach(function (p) {
      p.classList.toggle('pv-active', p.id === 'pv-page-' + tab);
    });
  }
  function setOpen(open) {
    state.open = open;
    el.panel.classList.toggle('pv-open', open);
    if (!open) stopCamera(); /* 关闭面板即释放摄像头，避免后台占用 */
  }

  /* ---------------- 覆盖块渲染（图片 / 摄像头共用） ---------------- */
  function renderBlocks(overlay, blocks, refW, refH, editable, onEdit) {
    overlay.innerHTML = '';
    if (!refW || !refH) return;
    blocks.forEach(function (b) {
      var d = document.createElement('div');
      d.className = 'pv-block' + (b.failed ? ' pv-failed' : '');
      d.style.left = (b.bbox.x0 / refW * 100) + '%';
      d.style.top = (b.bbox.y0 / refH * 100) + '%';
      d.style.width = Math.max(4, (b.bbox.x1 - b.bbox.x0) / refW * 100) + '%';
      d.style.minHeight = Math.max(2.5, (b.bbox.y1 - b.bbox.y0) / refH * 100) + '%';
      d.setAttribute('data-hfrac', String((b.bbox.y1 - b.bbox.y0) / refH));
      d.title = '原文：' + b.text;
      d.textContent = b.translated || b.text;
      if (editable) {
        d.contentEditable = 'true';
        d.spellcheck = false;
        d.addEventListener('input', function () {
          b.translated = d.textContent.trim();
          if (onEdit) onEdit(b);
        });
        d.addEventListener('click', function (e) { e.stopPropagation(); });
      }
      overlay.appendChild(d);
    });
    fitBlockFonts(overlay);
  }
  function fitBlockFonts(overlay) {
    var h = overlay.clientHeight;
    if (!h) return;
    overlay.querySelectorAll('.pv-block').forEach(function (d) {
      var frac = parseFloat(d.getAttribute('data-hfrac') || '0.04');
      d.style.fontSize = clamp(h * frac * 0.82, 10, 30) + 'px';
    });
  }

  /* ---------------- 图片翻译 ---------------- */
  function loadImageFile(file) {
    if (!file) return;
    if (!/^image\//.test(file.type)) { setStatus('image', '请选择图片文件（JPG / PNG / WebP 等）。', true); return; }
    if (file.size > 20 * 1024 * 1024) { setStatus('image', '图片超过 20MB，请压缩后再试。', true); return; }
    if (state.image.url) URL.revokeObjectURL(state.image.url);
    state.image.url = URL.createObjectURL(file);
    state.image.name = file.name || 'image';
    state.image.blocks = [];
    var img = $('#pv-img');
    img.onload = function () {
      state.image.natW = img.naturalWidth;
      state.image.natH = img.naturalHeight;
      $('#pv-img-stage').style.display = 'block';
      $('#pv-img-overlay').innerHTML = '';
      $('#pv-img-list').innerHTML = '';
      $('#pv-img-ocr').disabled = false;
      $('#pv-img-save').disabled = false;
      setStatus('image', '已载入图片（' + img.naturalWidth + '×' + img.naturalHeight + '），点击「识别并翻译」。');
    };
    img.onerror = function () { setStatus('image', '图片载入失败，文件可能已损坏。', true); };
    img.src = state.image.url;
  }
  function renderImageList() {
    var list = $('#pv-img-list');
    list.innerHTML = '';
    state.image.blocks.forEach(function (b) {
      var row = document.createElement('div');
      row.className = 'pv-pair';
      row.innerHTML = '<div class="pv-orig">' + esc(b.text) + '</div>';
      var input = document.createElement('input');
      input.className = 'pv-input';
      input.value = b.translated || '';
      input.setAttribute('aria-label', '译文（可编辑）');
      input.addEventListener('input', function () {
        b.translated = input.value;
        var overlay = $('#pv-img-overlay');
        var idx = state.image.blocks.indexOf(b);
        var node = overlay.children[idx];
        if (node) node.textContent = b.translated;
      });
      var btn = document.createElement('button');
      btn.className = 'pv-btn pv-ghost pv-sm';
      btn.textContent = '朗读';
      btn.addEventListener('click', function () { speak(b.translated || b.text, state.targetLang); });
      row.appendChild(input); row.appendChild(btn);
      list.appendChild(row);
    });
    var has = state.image.blocks.length > 0;
    $('#pv-img-toggle').disabled = !has;
    $('#pv-img-copy').disabled = !has;
  }
  function runImageOcr() {
    if (!state.image.url || state.image.busy) return;
    state.image.busy = true;
    var btn = $('#pv-img-ocr');
    btn.disabled = true;
    setProgress('image', 0.02);
    setStatus('image', '正在加载 OCR 引擎与语言包（首次较慢）…');
    ocrRecognize(state.image.url, state.ocrLang, function (status, p) {
      setProgress('image', p * 0.7);
      setStatus('image', 'OCR ' + status + ' ' + Math.round(p * 100) + '%');
    }).then(function (blocks) {
      if (gen !== state.camera.gen) return null; /* 已停止/切页，丢弃结果 */
      state.camera.fails = 0;
      if (!blocks.length) {
        setStatus('image', '未识别到文字。可尝试：换原文语言、提高图片清晰度，或裁剪放大文字区域。', true);
        setProgress('image', null);
        return null;
      }
      state.image.blocks = blocks;
      setStatus('image', '识别到 ' + blocks.length + ' 处文字，正在逐块翻译…');
      return translateBlocks(blocks, state.targetLang, function (done, total) {
        setProgress('image', 0.7 + 0.3 * done / total);
        setStatus('image', '翻译中 ' + done + ' / ' + total);
      });
    }).then(function (blocks) {
      if (!blocks || gen !== state.camera.gen) return;
      state.image.showOverlay = true;
      $('#pv-img-toggle').textContent = '隐藏译文';
      $('#pv-img-overlay').style.display = 'block';
      renderBlocks($('#pv-img-overlay'), blocks, state.image.natW, state.image.natH, true, function () {
        renderImageList();
      });
      renderImageList();
      var failed = blocks.filter(function (b) { return b.failed; }).length;
      setStatus('image', '完成：共 ' + blocks.length + ' 块' +
        (failed ? '，其中 ' + failed + ' 块翻译失败已保留原文（红底），可手动编辑。' : '。点击图上译文可修改。'));
      setProgress('image', null);
    }).catch(function (e) {
      setProgress('image', null);
      setStatus('image', '识别失败：' + (e && e.message ? e.message : e) + '。请检查网络后重试。', true);
    }).then(function () {
      state.image.busy = false;
      btn.disabled = false;
    });
  }
  /* Canvas 合成导出：原图 + 译文块（白底覆盖原文，自动换行/缩字号） */
  function wrapText(ctx, text, maxWidth) {
    var lines = [], line = '';
    var tokens = /[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]/.test(text)
      ? text.split('') : text.split(/(\s+)/);
    tokens.forEach(function (tok) {
      var test = line + tok;
      if (ctx.measureText(test).width > maxWidth && line.trim()) {
        lines.push(line.trim()); line = tok.trim() ? tok : '';
      } else line = test;
    });
    if (line.trim()) lines.push(line.trim());
    return lines.length ? lines : [text];
  }
  function saveTranslatedImage() {
    if (!state.image.url) return;
    var img = $('#pv-img');
    var canvas = document.createElement('canvas');
    canvas.width = state.image.natW; canvas.height = state.image.natH;
    var ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    state.image.blocks.forEach(function (b) {
      var x = b.bbox.x0, y = b.bbox.y0;
      var w = Math.max(24, b.bbox.x1 - b.bbox.x0), h = Math.max(16, b.bbox.y1 - b.bbox.y0);
      var pad = Math.max(2, h * 0.08);
      ctx.fillStyle = 'rgba(255,255,255,0.94)';
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x - pad, y - pad, w + pad * 2, h + pad * 2, 4);
      else ctx.rect(x - pad, y - pad, w + pad * 2, h + pad * 2);
      ctx.fill();
      var text = b.translated || b.text;
      var fontSize = clamp(h * 0.85, 11, 64), lines = [];
      while (fontSize > 10) {
        ctx.font = '600 ' + fontSize + 'px "PingFang SC","Microsoft YaHei",sans-serif';
        lines = wrapText(ctx, text, w);
        if (lines.length * fontSize * 1.25 <= h + pad * 2) break;
        fontSize -= 1;
      }
      ctx.fillStyle = '#0f172a';
      ctx.textBaseline = 'top';
      lines.forEach(function (line, i) {
        ctx.fillText(line, x, y + i * fontSize * 1.25, w);
      });
    });
    canvas.toBlob(function (blob) {
      if (!blob) { setStatus('image', '导出失败：浏览器无法生成图片。', true); return; }
      var base = (state.image.name || 'image').replace(/\.[^.]+$/, '');
      downloadBlob(blob, base + '-translated.png');
      setStatus('image', '已导出合成图片（PNG，原图分辨率）。');
    }, 'image/png');
  }

  /* ---------------- 摄像头实时翻译 ---------------- */
  function cameraErrorMessage(e) {
    var name = e && e.name;
    if (!window.isSecureContext) {
      return '当前页面不是安全上下文，浏览器禁止使用摄像头。请通过 HTTPS 或 localhost 打开本页后再试。';
    }
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
      return '摄像头权限被拒绝。请点击浏览器地址栏左侧的权限/锁图标，将「摄像头」改为允许，然后重新点击「开始摄像头」。';
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      return '未检测到摄像头设备。请确认摄像头已连接、未被禁用，再重试。';
    }
    if (name === 'NotReadableError' || name === 'TrackStartError') {
      return '摄像头被其他应用占用或无法读取。请关闭正在使用摄像头的应用（如会议软件）后重试。';
    }
    if (name === 'OverconstrainedError') return '摄像头不支持请求的分辨率，已自动降级仍失败，请换一个摄像头重试。';
    if (name === 'SecurityError') return '浏览器安全策略阻止了摄像头访问（可能在 iframe 中且未授予 allow="camera"）。';
    if (name === 'AbortError') return '摄像头启动被中断，请重试。';
    return '摄像头启动失败：' + ((e && e.message) || e || '未知错误');
  }
  function startCamera() {
    if (state.camera.stream) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus('camera', '此浏览器不支持 getUserMedia，无法使用摄像头翻译。请换用最新版 Chrome / Edge / Safari，并通过 HTTPS 打开。', true);
      return;
    }
    setStatus('camera', '正在请求摄像头权限…');
    navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 960 } },
      audio: false
    }).then(function (stream) {
      state.camera.stream = stream;
      var video = $('#pv-video');
      video.srcObject = stream;
      return video.play().then(function () {
        var stage = $('#pv-cam-stage');
        stage.style.display = 'block';
        if (video.videoWidth && video.videoHeight) {
          stage.style.aspectRatio = video.videoWidth + ' / ' + video.videoHeight;
        }
        $('#pv-cam-start').disabled = true;
        $('#pv-cam-stop').disabled = false;
        $('#pv-cam-snap').disabled = false;
        setStatus('camera', '摄像头已开启' + (state.camera.auto ? '，将定时截帧识别翻译。' : '，点击「翻译当前帧」识别。'));
        scheduleCameraTick(600);
      });
    }).catch(function (e) {
      setStatus('camera', cameraErrorMessage(e), true);
    });
  }
  function stopCamera() {
    state.camera.gen++; state.camera.busy=false; state.camera.pendingManual=false;
    if (state.camera.timer) { clearTimeout(state.camera.timer); state.camera.timer = null; }
    if (state.camera.stream) {
      state.camera.stream.getTracks().forEach(function (t) { t.stop(); });
      state.camera.stream = null;
    }
    var video = root && $('#pv-video');
    if (video) video.srcObject = null;
    if (root) {
      $('#pv-cam-start').disabled = false;
      $('#pv-cam-stop').disabled = true;
      $('#pv-cam-snap').disabled = true;
      setProgress('camera', null);
    }
  }
  function scheduleCameraTick(delay) {
    if (state.camera.timer) clearTimeout(state.camera.timer);
    if (!state.camera.stream || !state.camera.auto) return;
    state.camera.timer = setTimeout(function () {
      captureAndTranslate().then(function () {
        scheduleCameraTick(Math.max(state.camera.intervalSec, Math.min(15,3*state.camera.fails)) * 1000);
      });
    }, delay == null ? state.camera.intervalSec * 1000 : delay);
  }
  function captureAndTranslate() {
    var video = $('#pv-video');
    if (!state.camera.stream || !video.videoWidth) return Promise.resolve();
    if (state.camera.busy) { state.camera.pendingManual = true; setStatus('camera','上一轮识别中，已排队，完成后立即识别当前帧…'); return Promise.resolve(); }
    state.camera.busy = true;
    var gen = state.camera.gen;
    var scale = Math.min(1, 1280 / video.videoWidth);
    var canvas = document.createElement('canvas');
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
    state.camera.frameW = canvas.width;
    state.camera.frameH = canvas.height;
    setProgress('camera', 0.1);
    setStatus('camera', '正在识别当前画面…');
    return ocrRecognize(canvas, state.ocrLang, function (status, p) {
      setProgress('camera', p * 0.7);
    }).then(function (blocks) {
      if (gen !== state.camera.gen) return null; /* 已停止/切页，丢弃结果 */
      state.camera.fails = 0;
      if (!blocks.length) {
        state.camera.blocks = [];
        $('#pv-cam-overlay').innerHTML = '';
        $('#pv-cam-list').innerHTML = '';
        setStatus('camera', '当前画面未识别到文字，调整角度/距离后继续…');
        setProgress('camera', null);
        return null;
      }
      return translateBlocks(blocks, state.targetLang, function (done, total) {
        setProgress('camera', 0.7 + 0.3 * done / total);
      });
    }).then(function (blocks) {
      if (!blocks || gen !== state.camera.gen) return;
      state.camera.blocks = blocks;
      renderBlocks($('#pv-cam-overlay'), blocks, state.camera.frameW, state.camera.frameH, false, null);
      $('#pv-cam-list').innerHTML = blocks.map(function (b) {
        return '<div class="pv-pair"><div class="pv-orig">' + esc(b.text) + '</div>' +
          '<div style="flex:1.2;font-size:13px;padding-top:6px">' + esc(b.translated || b.text) + '</div></div>';
      }).join('');
      setStatus('camera', '已翻译 ' + blocks.length + ' 处文字' +
        (state.camera.auto ? '，' + state.camera.intervalSec + ' 秒后自动刷新。' : '。'));
      setProgress('camera', null);
    }).catch(function (e) {
      if (gen !== state.camera.gen) return;
      setProgress('camera', null);
      state.camera.fails++;
      setStatus('camera', '识别失败：' + (e && e.message ? e.message : e) + (state.camera.auto ? '，' + Math.min(15,3*state.camera.fails) + ' 秒后自动重试（连续失败'+state.camera.fails+'次）' : '，可点「翻译当前帧」重试'), true);
    }).then(function () {
      if (gen === state.camera.gen) state.camera.busy = false;
      if (state.camera.pendingManual && state.camera.stream) { state.camera.pendingManual=false; captureAndTranslate(); }
    });
  }

  /* ---------------- 字幕中心 ---------------- */
  function parseTimestamp(s) {
    var m = String(s).trim().match(/(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})/);
    if (!m) return null;
    return (+(m[1] || 0)) * 3600 + (+m[2]) * 60 + (+m[3]) + (+(m[4] + '00').slice(0, 3)) / 1000;
  }
  function parseSubtitles(raw) {
    raw = String(raw || '').replace(/\r\n?/g, '\n').trim();
    if (!raw) return [];
    var subs = [];
    if (/-->/.test(raw)) { /* SRT / VTT */
      raw.split(/\n\s*\n/).forEach(function (chunk) {
        var lines = chunk.split('\n').map(function (l) { return l.trim(); }).filter(Boolean);
        var timeIdx = -1;
        for (var i = 0; i < lines.length; i++) if (lines[i].indexOf('-->') >= 0) { timeIdx = i; break; }
        if (timeIdx < 0) return;
        var parts = lines[timeIdx].split('-->');
        var text = lines.slice(timeIdx + 1).join(' ')
          .replace(/<[^>]+>/g, '').replace(/\{[^}]+\}/g, '').trim();
        if (!text) return;
        subs.push({
          start: parseTimestamp(parts[0]), end: parseTimestamp(parts[1]),
          text: text, translation: ''
        });
      });
      return subs;
    }
    return raw.split('\n').map(function (l) { return l.trim(); }).filter(Boolean)
      .map(function (text, i) { return { start: i * 3, end: i * 3 + 2.8, text: text, translation: '' }; });
  }
  function setSubtitles(list) {
    state.subs = (list || []).map(function (s, i) {
      return {
        start: (s.start == null ? i * 3 : s.start),
        end: (s.end == null ? (s.start == null ? i * 3 + 2.8 : s.start + 2.8) : s.end),
        text: String(s.text || ''), translation: String(s.translation || '')
      };
    }).filter(function (s) { return s.text; });
    state.subSelected = state.subs.length ? 0 : -1;
    if (root) renderSubs();
    return state.subs.length;
  }
  function hexToRgba(hex, alpha) {
    var m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return 'rgba(0,0,0,' + alpha + ')';
    var n = parseInt(m[1], 16);
    return 'rgba(' + (n >> 16 & 255) + ',' + (n >> 8 & 255) + ',' + (n & 255) + ',' + alpha + ')';
  }
  function applySubStyle() {
    var st = state.subStyle;
    $('#pv-st-size').value = st.fontSize;
    $('#pv-st-size-v').textContent = st.fontSize + 'px';
    $('#pv-st-color').value = st.color;
    $('#pv-st-bg').value = st.bg;
    $('#pv-st-opacity').value = st.bgOpacity;
    $('#pv-st-opacity-v').textContent = Math.round(st.bgOpacity * 100) + '%';
    $('#pv-st-pos').value = st.position;
    $('#pv-st-bold').checked = !!st.bold;
    var preview = $('#pv-sub-preview');
    preview.className = 'pv-sub-preview pv-pos-' + st.position;
    var line = $('#pv-sub-preview-line');
    line.style.fontSize = st.fontSize + 'px';
    line.style.color = st.color;
    line.style.background = hexToRgba(st.bg, st.bgOpacity);
    line.style.fontWeight = st.bold ? '700' : '400';
    root.querySelectorAll('.pv-sub-text').forEach(function (node) {
      node.style.fontSize = Math.max(13, st.fontSize - 4) + 'px';
      node.style.color = st.color === '#ffffff' ? '#f1f5f9' : st.color;
      node.style.fontWeight = st.bold ? '600' : '400';
    });
    saveSettings();
  }
  function updatePreview() {
    var s = state.subs[state.subSelected];
    $('#pv-sub-preview-line').textContent = s
      ? (s.text + (s.translation ? '\n' + s.translation : ''))
      : '字幕预览（点击下方任意一句）';
    $('#pv-sub-preview-line').style.whiteSpace = 'pre-line';
  }
  function wordsHtml(text) {
    /* 逐词可点击：英文按词、CJK 按字、其余按空白切分 */
    return text.split(/(\s+)/).map(function (part) {
      if (!part || /^\s+$/.test(part)) return ' ';
      if (/[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]/.test(part) && part.length > 1 && !/[A-Za-z]/.test(part)) {
        return part.split('').map(function (ch) {
          return '<span class="pv-word" data-word="' + esc(ch) + '">' + esc(ch) + '</span>';
        }).join('');
      }
      var clean = part.replace(/^[^A-Za-zÀ-ÿ']+|[^A-Za-zÀ-ÿ']+$/g, '');
      return '<span class="pv-word" data-word="' + esc(clean || part) + '">' + esc(part) + '</span>';
    }).join('');
  }
  function renderSubs() {
    var list = $('#pv-sub-list');
    list.innerHTML = '';
    if (!state.subs.length) {
      list.innerHTML = '<p class="pv-hint">暂无字幕。粘贴文本后点「导入文本」，或点「示例」快速体验。</p>';
      updatePreview();
      return;
    }
    state.subs.forEach(function (s, i) {
      var item = document.createElement('div');
      item.className = 'pv-sub-item' + (i === state.subSelected ? ' pv-sel' : '');
      item.innerHTML =
        '<div class="pv-sub-meta"><span>#' + (i + 1) + '</span><span>' + fmtTime(s.start) + ' → ' + fmtTime(s.end) + '</span><span class="pv-sp"></span></div>' +
        '<div class="pv-sub-text">' + wordsHtml(s.text) + '</div>' +
        (s.translation ? '<div class="pv-sub-trans">' + esc(s.translation) + '</div>' : '');
      var meta = item.querySelector('.pv-sub-meta');
      var speakBtn = document.createElement('button');
      speakBtn.className = 'pv-btn pv-ghost pv-sm'; speakBtn.textContent = '朗读';
      speakBtn.addEventListener('click', function (e) {
        e.stopPropagation(); selectSub(i); speak(s.text, detectLang(s.text));
      });
      var transBtn = document.createElement('button');
      transBtn.className = 'pv-btn pv-ghost pv-sm'; transBtn.textContent = s.translation ? '重译' : '翻译';
      transBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        transBtn.disabled = true; transBtn.textContent = '…';
        translateText(s.text, state.targetLang).then(function (out) {
          s.translation = out; renderSubs(); updatePreview();
        }).catch(function () {
          setStatus('subs', '该句翻译失败，请检查网络或稍后再试。', true);
          transBtn.disabled = false; transBtn.textContent = '翻译';
        });
      });
      meta.appendChild(speakBtn); meta.appendChild(transBtn);
      item.addEventListener('click', function () { selectSub(i); });
      item.querySelectorAll('.pv-word').forEach(function (w) {
        w.addEventListener('click', function (e) {
          e.stopPropagation();
          selectSub(i);
          lookupWord(w.getAttribute('data-word'));
        });
      });
      list.appendChild(item);
    });
    applySubStyle();
    updatePreview();
  }
  function selectSub(i) {
    state.subSelected = i;
    root.querySelectorAll('.pv-sub-item').forEach(function (node, idx) {
      node.classList.toggle('pv-sel', idx === i);
    });
    updatePreview();
  }
  function lookupWord(word) {
    word = String(word || '').trim();
    if (!word) return;
    var box = $('#pv-lookup');
    box.style.display = 'block';
    box.innerHTML = '正在查询「' + esc(word) + '」…';
    var isEnglish = /^[A-Za-z][A-Za-z'-]*$/.test(word);
    var dictPromise = isEnglish
      ? fetchTimeout('https://api.dictionaryapi.dev/api/v2/entries/en/' + encodeURIComponent(word.toLowerCase()), 8000)
          .then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
      : Promise.resolve(null);
    Promise.all([dictPromise, translateText(word, state.targetLang).catch(function () { return ''; })])
      .then(function (results) {
        var dict = results[0], trans = results[1];
        var html = '<b>' + esc(word) + '</b>';
        var entry = Array.isArray(dict) ? dict[0] : null;
        if (entry && entry.phonetic) html += '<span class="pv-phon">' + esc(entry.phonetic) + '</span>';
        if (trans && trans.toLowerCase() !== word.toLowerCase()) {
          html += '<div>译文：' + esc(trans) + '</div>';
        }
        if (entry && Array.isArray(entry.meanings)) {
          entry.meanings.slice(0, 3).forEach(function (m) {
            var def = m.definitions && m.definitions[0] && m.definitions[0].definition;
            if (def) html += '<div><i>' + esc(m.partOfSpeech || '') + '</i> ' + esc(def) + '</div>';
          });
        }
        if (!entry && !trans) html += '<div>未查到释义，可尝试选中整句翻译。</div>';
        box.innerHTML = html;
        var btn = document.createElement('button');
        btn.className = 'pv-btn pv-ghost pv-sm';
        btn.textContent = '朗读该词';
        btn.style.marginTop = '6px';
        btn.addEventListener('click', function () { speak(word, detectLang(word)); });
        box.appendChild(btn);
      });
  }
  function playAllSubs() {
    if (!state.subs.length) { setStatus('subs', '暂无字幕可朗读。', true); return; }
    if (state.playingAll) return;
    state.playingAll = true;
    var i = 0;
    function next() {
      if (!state.playingAll || i >= state.subs.length) {
        state.playingAll = false;
        setStatus('subs', i >= state.subs.length ? '逐句连播完成。' : '已停止朗读。');
        return;
      }
      selectSub(i);
      setStatus('subs', '朗读中 ' + (i + 1) + ' / ' + state.subs.length);
      speak(state.subs[i].text, detectLang(state.subs[i].text)).then(function () { i++; next(); });
    }
    next();
  }
  function exportSubs(kind) {
    if (!state.subs.length) { setStatus('subs', '暂无字幕可导出，请先导入。', true); return; }
    if (kind === 'txt') {
      var txt = state.subs.map(function (s) {
        return '[' + fmtTime(s.start) + '] ' + s.text + (s.translation ? '\n' + s.translation : '');
      }).join('\n\n');
      downloadBlob(new Blob(['\ufeff' + txt], { type: 'text/plain;charset=utf-8' }), 'subtitles.txt');
      setStatus('subs', '已导出 TXT。');
    } else if (kind === 'srt') {
      var srt = state.subs.map(function (s, i) {
        return (i + 1) + '\n' + fmtSrtTime(s.start) + ' --> ' + fmtSrtTime(s.end) + '\n' +
          s.text + (s.translation ? '\n' + s.translation : '');
      }).join('\n\n') + '\n';
      downloadBlob(new Blob(['\ufeff' + srt], { type: 'text/plain;charset=utf-8' }), 'subtitles.srt');
      setStatus('subs', '已导出 SRT（双语：原文 + 译文）。');
    } else if (kind === 'pdf') {
      printSubsPdf();
    }
  }
  function printSubsPdf() {
    var st = state.subStyle;
    var rows = state.subs.map(function (s, i) {
      return '<div class="row"><div class="meta">#' + (i + 1) + '　' + fmtTime(s.start) + ' → ' + fmtTime(s.end) + '</div>' +
        '<div class="text">' + esc(s.text) + '</div>' +
        (s.translation ? '<div class="trans">' + esc(s.translation) + '</div>' : '') + '</div>';
    }).join('');
    var html = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>字幕导出</title>' +
      '<style>body{font-family:"PingFang SC","Microsoft YaHei",sans-serif;margin:36px;color:#111}' +
      'h1{font-size:20px}.row{padding:10px 0;border-bottom:1px solid #ddd;page-break-inside:avoid}' +
      '.meta{color:#888;font-size:12px;margin-bottom:4px}' +
      '.text{font-size:' + st.fontSize + 'px;font-weight:' + (st.bold ? '700' : '400') + ';line-height:1.5}' +
      '.trans{color:#2563eb;font-size:15px;margin-top:3px;line-height:1.5}' +
      '@media print{body{margin:18mm}}</style></head><body><h1>字幕（共 ' + state.subs.length + ' 句）</h1>' +
      rows + '</body></html>';
    var win = window.open('', '_blank');
    if (win) {
      win.document.open(); win.document.write(html); win.document.close();
      win.focus();
      setTimeout(function () { try { win.print(); } catch (e) {} }, 350);
      setStatus('subs', '已打开打印预览，在打印对话框中选择「另存为 PDF」。');
    } else {
      /* 弹窗被拦截时用隐藏 iframe 打印 */
      var iframe = document.createElement('iframe');
      iframe.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
      document.body.appendChild(iframe);
      iframe.contentDocument.open();
      iframe.contentDocument.write(html);
      iframe.contentDocument.close();
      setTimeout(function () {
        try { iframe.contentWindow.focus(); iframe.contentWindow.print(); } catch (e) {}
        setTimeout(function () { iframe.remove(); }, 2000);
      }, 350);
      setStatus('subs', '弹窗被拦截，已改用页面内打印；在对话框中选择「另存为 PDF」。');
    }
  }

  /* ---------------- 事件绑定 ---------------- */
  function bindEvents() {
    $('#pv-fab').addEventListener('click', function () { setOpen(!state.open); });
    $('#pv-close').addEventListener('click', function () { setOpen(false); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && state.open) setOpen(false);
    });
    root.querySelectorAll('.pv-tab').forEach(function (t) {
      t.addEventListener('click', function () { switchTab(t.getAttribute('data-tab')); });
    });
    /* 语言选择三处同步 */
    function syncTargets() {
      root.querySelectorAll('.pv-target').forEach(function (s) { s.value = state.targetLang; });
    }
    root.querySelectorAll('.pv-target').forEach(function (s) {
      s.addEventListener('change', function () {
        state.targetLang = s.value; syncTargets(); saveSettings();
      });
    });
    function onOcrLang(v) {
      state.ocrLang = v;
      $('#pv-ocr-lang').value = v;
      root.querySelector('.pv-ocr-lang2').value = v;
      saveSettings();
    }
    $('#pv-ocr-lang').addEventListener('change', function () { onOcrLang(this.value); });
    root.querySelector('.pv-ocr-lang2').addEventListener('change', function () { onOcrLang(this.value); });

    /* 图片 */
    var drop = $('#pv-drop'), fileInput = $('#pv-file');
    /* 相册/拍照/文件拆分中文按钮分别触发，避免 iOS 合并系统菜单 */
    drop.addEventListener('click', function () { fileInput.click(); });
    $('#pv-pick-album').addEventListener('click', function () { fileInput.click(); });
    $('#pv-pick-camera').addEventListener('click', function () { $('#pv-file-camera').click(); });
    $('#pv-pick-file').addEventListener('click', function () { $('#pv-file-doc').click(); });
    [fileInput, $('#pv-file-camera'), $('#pv-file-doc')].forEach(function (inp) {
      inp.addEventListener('change', function () { loadImageFile(inp.files[0]); inp.value = ''; });
    });
    ['dragover', 'dragenter'].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add('pv-over'); });
    });
    ['dragleave', 'drop'].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove('pv-over'); });
    });
    drop.addEventListener('drop', function (e) {
      var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      loadImageFile(f);
    });
    $('#pv-img-ocr').addEventListener('click', runImageOcr);
    $('#pv-img-toggle').addEventListener('click', function () {
      state.image.showOverlay = !state.image.showOverlay;
      $('#pv-img-overlay').style.display = state.image.showOverlay ? 'block' : 'none';
      this.textContent = state.image.showOverlay ? '隐藏译文' : '显示译文';
      if (state.image.showOverlay) fitBlockFonts($('#pv-img-overlay'));
    });
    $('#pv-img-copy').addEventListener('click', function () {
      var text = state.image.blocks.map(function (b) { return b.translated || b.text; }).join('\n');
      function done() { setStatus('image', '译文已复制到剪贴板。'); }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () {
          setStatus('image', '复制失败，请从下方列表手动复制。', true);
        });
      } else setStatus('image', '当前浏览器不支持自动复制，请从下方列表手动复制。', true);
    });
    $('#pv-img-save').addEventListener('click', saveTranslatedImage);

    /* 摄像头 */
    $('#pv-cam-start').addEventListener('click', startCamera);
    $('#pv-cam-stop').addEventListener('click', function () {
      stopCamera();
      setStatus('camera', '摄像头已停止。');
    });
    $('#pv-cam-snap').addEventListener('click', function () { captureAndTranslate(); });
    $('#pv-cam-auto').addEventListener('change', function () {
      state.camera.auto = this.checked;
      if (this.checked) scheduleCameraTick(300);
      else if (state.camera.timer) { clearTimeout(state.camera.timer); state.camera.timer = null; }
    });
    $('#pv-cam-interval').addEventListener('change', function () {
      state.camera.intervalSec = parseInt(this.value, 10) || 3;
      if (state.camera.stream && state.camera.auto) scheduleCameraTick(state.camera.intervalSec * 1000);
    });

    /* 字幕导入 */
    $('#pv-sub-parse').addEventListener('click', function () {
      var subs = parseSubtitles($('#pv-sub-input').value);
      if (!subs.length) { setStatus('subs', '未解析到字幕，请粘贴 SRT / VTT 或一行一句的文本。', true); return; }
      setSubtitles(subs);
      setStatus('subs', '已导入 ' + subs.length + ' 句字幕。');
    });
    $('#pv-sub-file-btn').addEventListener('click', function () { $('#pv-sub-file').click(); });
    $('#pv-sub-file').addEventListener('change', function () {
      var f = this.files[0];
      this.value = '';
      if (!f) return;
      f.text().then(function (text) {
        $('#pv-sub-input').value = text;
        var subs = parseSubtitles(text);
        if (!subs.length) { setStatus('subs', '文件中未解析到字幕。', true); return; }
        setSubtitles(subs);
        setStatus('subs', '已从文件导入 ' + subs.length + ' 句字幕。');
      }).catch(function () { setStatus('subs', '文件读取失败。', true); });
    });
    $('#pv-sub-page').addEventListener('click', function () {
      var nodes = document.querySelectorAll('[data-subtitle],[data-caption],.subtitle,.subtitles,.caption,.captions');
      var lines = [];
      nodes.forEach(function (n) {
        if (root.contains(n)) return;
        String(n.textContent || '').split('\n').forEach(function (l) {
          l = l.trim(); if (l) lines.push(l);
        });
      });
      if (!lines.length) {
        setStatus('subs', '页面上未找到字幕元素（[data-subtitle] / .subtitle / .caption 等）。宿主页面也可调用 ProVision.setSubtitles([...]) 注入。', true);
        return;
      }
      setSubtitles(lines.map(function (text, i) { return { start: i * 3, end: i * 3 + 2.8, text: text }; }));
      setStatus('subs', '已从页面抓取 ' + lines.length + ' 句字幕。');
    });
    $('#pv-sub-sample').addEventListener('click', function () {
      var sample = '1\n00:00:01,000 --> 00:00:04,000\nWelcome to the translation station.\n\n' +
        '2\n00:00:04,500 --> 00:00:08,000\nClick any word to look it up in the dictionary.\n\n' +
        '3\n00:00:08,500 --> 00:00:12,000\nYou can change the subtitle style and export it.';
      $('#pv-sub-input').value = sample;
      setSubtitles(parseSubtitles(sample));
      setStatus('subs', '已载入示例字幕，试试点击单词查词。');
    });
    $('#pv-sub-translate-all').addEventListener('click', function () {
      if (!state.subs.length) { setStatus('subs', '暂无字幕可翻译。', true); return; }
      var btn = this; btn.disabled = true;
      var blocks = state.subs.map(function (s) { return { text: s.text, translated: '', _sub: s }; });
      translateBlocks(blocks, state.targetLang, function (done, total) {
        setStatus('subs', '翻译中 ' + done + ' / ' + total);
      }).then(function () {
        blocks.forEach(function (b) { b._sub.translation = b.translated; });
        renderSubs();
        setStatus('subs', '全部翻译完成。');
      }).catch(function () {
        setStatus('subs', '翻译失败，请检查网络后重试。', true);
      }).then(function () { btn.disabled = false; });
    });
    $('#pv-sub-play-all').addEventListener('click', playAllSubs);
    $('#pv-sub-stop').addEventListener('click', function () {
      state.playingAll = false; stopSpeak();
      setStatus('subs', '已停止朗读。');
    });

    /* 字幕样式 */
    $('#pv-st-size').addEventListener('input', function () {
      state.subStyle.fontSize = parseInt(this.value, 10); applySubStyle();
    });
    $('#pv-st-color').addEventListener('input', function () { state.subStyle.color = this.value; applySubStyle(); });
    $('#pv-st-bg').addEventListener('input', function () { state.subStyle.bg = this.value; applySubStyle(); });
    $('#pv-st-opacity').addEventListener('input', function () {
      state.subStyle.bgOpacity = parseFloat(this.value); applySubStyle();
    });
    $('#pv-st-pos').addEventListener('change', function () { state.subStyle.position = this.value; applySubStyle(); });
    $('#pv-st-bold').addEventListener('change', function () { state.subStyle.bold = this.checked; applySubStyle(); });

    /* 导出 */
    $('#pv-exp-txt').addEventListener('click', function () { exportSubs('txt'); });
    $('#pv-exp-srt').addEventListener('click', function () { exportSubs('srt'); });
    $('#pv-exp-pdf').addEventListener('click', function () { exportSubs('pdf'); });

    window.addEventListener('resize', function () {
      if (root) {
        fitBlockFonts($('#pv-img-overlay'));
        fitBlockFonts($('#pv-cam-overlay'));
      }
    });
  }

  /* ---------------- 对外 API 与启动 ---------------- */
  window.ProVision = {
    version: VERSION,
    open: function (tab) { if (root) { setOpen(true); if (tab) switchTab(tab); } },
    close: function () { if (root) setOpen(false); },
    toggle: function () { if (root) setOpen(!state.open); },
    setSubtitles: setSubtitles,
    addSubtitle: function (item) {
      var list = state.subs.concat([item || {}]);
      return setSubtitles(list);
    },
    translateText: translateText
  };

  if (document.body) buildUI();
  else document.addEventListener('DOMContentLoaded', buildUI);
})();
