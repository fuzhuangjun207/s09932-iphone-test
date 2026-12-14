/* v72: OCR引擎多源备用 + 乱码质量把关。
   - 语言包多源:fastly/gcore/jsdelivr/statically/gh-proxy,逐源切换;
   - 识别结果先评分(置信度+乱码词比例+中文占比),乱码不直接返回:
     自动换预处理图(放大/灰度/对比拉伸)重识别,再换 chi_sim 单语+刷新语言包缓存重试;
   - 全部尝试仍乱码时标记 __lowQuality,上层不显示乱码、提示重拍。 */
(function () {
  "use strict";
  if (window.__ocrCdn) return;
  var SETS = [
    { name: "npmmirror",
      script: "https://cdn.npmmirror.com/packages/tesseract.js/5.1.1/files/dist/tesseract.min.js",
      workerPath: "https://cdn.npmmirror.com/packages/tesseract.js/5.1.1/files/dist/worker.min.js",
      corePath: "https://cdn.npmmirror.com/packages/tesseract.js-core/5.1.0/files",
      langPath: "https://fastly.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main", gzip: false },
    { name: "staticfile",
      script: "https://cdn.staticfile.org/tesseract.js/5.0.5/tesseract.min.js",
      workerPath: "https://cdn.staticfile.org/tesseract.js/5.0.5/worker.min.js",
      corePath: "https://cdn.npmmirror.com/packages/tesseract.js-core/5.1.0/files",
      langPath: "https://cdn.statically.io/gh/tesseract-ocr/tessdata_fast/main", gzip: false },
    { name: "bootcdn",
      script: "https://cdn.bootcdn.net/ajax/libs/tesseract.js/5.0.5/tesseract.min.js",
      workerPath: "https://cdn.bootcdn.net/ajax/libs/tesseract.js/5.0.5/worker.min.js",
      corePath: "https://cdn.npmmirror.com/packages/tesseract.js-core/5.1.0/files",
      langPath: "https://gcore.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main", gzip: false },
    { name: "fastly",
      script: "https://fastly.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js",
      workerPath: "https://fastly.jsdelivr.net/npm/tesseract.js@5/dist/worker.min.js",
      corePath: "https://fastly.jsdelivr.net/npm/tesseract.js-core@v5",
      langPath: "https://fastly.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main", gzip: false },
    { name: "gcore",
      script: "https://gcore.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js",
      workerPath: "https://gcore.jsdelivr.net/npm/tesseract.js@5/dist/worker.min.js",
      corePath: "https://gcore.jsdelivr.net/npm/tesseract.js-core@v5",
      langPath: "https://gcore.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main", gzip: false },
    { name: "ghproxy",
      script: "https://fastly.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js",
      workerPath: "https://fastly.jsdelivr.net/npm/tesseract.js@5/dist/worker.min.js",
      corePath: "https://fastly.jsdelivr.net/npm/tesseract.js-core@v5",
      langPath: "https://gh-proxy.com/https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main", gzip: false },
    { name: "jsdelivr",
      script: "https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js",
      workerPath: "https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/worker.min.js",
      corePath: "https://cdn.jsdelivr.net/npm/tesseract.js-core@v5",
      langPath: "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main", gzip: false }
  ];
  var loadPromise = null, chosen = null;
  function loadScript(src, timeoutMs) {
    return new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      var done = false;
      var timer = setTimeout(function () { if (!done) { done = true; s.remove(); reject(new Error("timeout")); } }, timeoutMs || 8000);
      s.src = src;
      s.onload = function () { if (!done) { done = true; clearTimeout(timer); window.Tesseract ? resolve() : reject(new Error("no global")); } };
      s.onerror = function () { if (!done) { done = true; clearTimeout(timer); s.remove(); reject(new Error("load fail")); } };
      document.head.appendChild(s);
    });
  }
  function load() {
    if (window.Tesseract) return Promise.resolve(window.Tesseract);
    if (loadPromise) return loadPromise;
    var chain = Promise.reject(new Error("start"));
    SETS.forEach(function (set) {
      chain = chain.catch(function () {
        return loadScript(set.script, 8000).then(function () { chosen = set; return window.Tesseract; });
      });
    });
    loadPromise = chain.catch(function (e) { loadPromise = null; throw new Error("OCR 组件加载失败（已尝试 " + SETS.length + " 个来源），请检查网络后重试。"); });
    return loadPromise;
  }
  function options(extra) {
    var set = chosen || SETS[0];
    var o = { workerPath: set.workerPath, corePath: set.corePath, langPath: set.langPath, gzip: set.gzip };
    if (extra) for (var k in extra) o[k] = extra[k];
    return o;
  }
  /* ---------- 质量评分:乱码词比例 / 中文量 / 置信度 ---------- */
  var COMMON = { SALE:1,MENU:1,EXIT:1,OPEN:1,CLOSED:1,WELCOME:1,HELLO:1,THANKS:1,FREE:1,WIFI:1,PUSH:1,PULL:1,STOP:1,NOTICE:1,DAY:1,ONE:1,UNDER:1,FORCE:1,DISTRICT:1 };
  function tokenGarbage(tok) {
    var t = String(tok || "");
    if (!t) return true;
    if (/[\u3400-\u9fff]/.test(t)) return false;               // 含中文不算乱码词
    if (/[{}@\\|<>~^`_=\[\]]/.test(t)) return true;            // 怪符号
    var letters = (t.match(/[A-Za-z]/g) || []).length;
    var digits = (t.match(/[0-9]/g) || []).length;
    if (!letters && !digits) return true;                      // 纯标点
    if (letters && digits && letters <= 2) return true;        // 0g / 7" 类碎片
    if (letters >= 3) {
      var vowels = (t.match(/[aeiouAEIOU]/g) || []).length;
      if (!COMMON[t.toUpperCase()] && vowels / letters < 0.2) return true; // 无元音串
      if (/[a-z][A-Z]|[A-Z]{2,}[a-z]/.test(t) && !COMMON[t.toUpperCase()]) return true; // 大小写乱串
    }
    if (t.length <= 2 && letters && !COMMON[t.toUpperCase()]) return true; // 单/双字母碎片
    return false;
  }
  function quality(text, confidence) {
    var s = String(text || "").trim();
    var cjk = (s.match(/[\u3400-\u9fff]/g) || []).length;
    var tokens = s.split(/\s+/).filter(Boolean);
    var garbage = tokens.filter(tokenGarbage).length;
    var ratio = tokens.length ? garbage / tokens.length : 1;
    var conf = typeof confidence === "number" ? confidence : -1;
    // 可接受:中文实词够多,或乱码比例低且置信不差
    var ok = s.length >= 2 && ((cjk >= 8 && ratio < 0.6) || (ratio < 0.35 && conf >= 45) || (cjk >= 3 && ratio < 0.4));
    // 乱码主导:不该显示
    var bad = !s || ratio >= 0.5 || (conf >= 0 && conf < 35 && cjk < 5) || (tokens.length >= 8 && cjk < 3 && ratio >= 0.4);
    var score = (ok ? 100 : 0) + cjk * 2 + (conf > 0 ? conf : 0) - ratio * 120;
    return { ok: ok, bad: bad, ratio: ratio, cjk: cjk, tokens: tokens.length, conf: conf, score: score };
  }
  /* ---------- 预处理:放大 + 灰度 + 对比拉伸 ---------- */
  function preprocess(image) {
    return new Promise(function (resolve) {
      try {
        var img = new Image();
        img.onload = function () {
          try {
            var longSide = Math.max(img.width, img.height) || 1;
            var scale = longSide < 1800 ? Math.min(2.2, 1800 / longSide) : Math.min(1, 2400 / longSide);
            var c = document.createElement("canvas");
            c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
            var x = c.getContext("2d", { willReadFrequently: true });
            x.imageSmoothingEnabled = true; x.imageSmoothingQuality = "high";
            x.drawImage(img, 0, 0, c.width, c.height);
            var d = x.getImageData(0, 0, c.width, c.height), p = d.data;
            var hist = new Array(256).fill(0), grays = new Uint8Array(c.width * c.height);
            for (var i = 0, j = 0; i < p.length; i += 4, j++) {
              var g = (p[i] * 0.299 + p[i + 1] * 0.587 + p[i + 2] * 0.114) | 0;
              grays[j] = g; hist[g]++;
            }
            var total = grays.length, lo = 0, hi = 255, acc = 0;
            for (var a = 0; a < 256; a++) { acc += hist[a]; if (acc > total * 0.02) { lo = a; break; } }
            acc = 0;
            for (var b = 255; b >= 0; b--) { acc += hist[b]; if (acc > total * 0.02) { hi = b; break; } }
            var range = Math.max(1, hi - lo);
            for (var m = 0, n = 0; m < p.length; m += 4, n++) {
              var v = Math.max(0, Math.min(255, ((grays[n] - lo) * 255 / range) | 0));
              p[m] = p[m + 1] = p[m + 2] = v; p[m + 3] = 255;
            }
            x.putImageData(d, 0, 0);
            resolve(c);
          } catch (e) { resolve(null); }
        };
        img.onerror = function () { resolve(null); };
        if (typeof image === "string") img.src = image;
        else if (image && image.toDataURL) img.src = image.toDataURL("image/png");
        else if (image instanceof Blob) img.src = URL.createObjectURL(image);
        else resolve(null);
      } catch (e) { resolve(null); }
    });
  }
  function tryOnce(T, set, image, langs, extra) {
    var o = { workerPath: set.workerPath, corePath: set.corePath, langPath: set.langPath, gzip: set.gzip };
    if (extra) for (var k in extra) o[k] = extra[k];
    return T.recognize(image, langs, o);
  }
  function recognize(image, langs, extra) {
    return load().then(function (T) {
      var start = Math.max(0, SETS.indexOf(chosen));
      var order = SETS.slice(start).concat(SETS.slice(0, start));
      var best = null, bestQ = null, lastErr = null;
      function consider(r) {
        var q = quality(r && r.data && r.data.text, r && r.data && r.data.confidence);
        if (!bestQ || q.score > bestQ.score) { best = r; bestQ = q; }
        return q;
      }
      // 第一轮:原图逐源尝试(源挂了才换源;拿到结果先评分)
      var chain = Promise.reject(new Error("start")), got = false;
      order.forEach(function (set) {
        chain = chain.catch(function () {
          if (got) throw new Error("done");
          return tryOnce(T, set, image, langs, extra).then(function (r) {
            got = true; chosen = set; consider(r); return r;
          }, function (e) { lastErr = e; throw e; });
        });
      });
      return chain.catch(function () { return null; }).then(function () {
        if (!best) throw lastErr || new Error("OCR 识别失败");
        if (bestQ.ok) { best.data.__quality = bestQ; return best; }
        // 第二轮:预处理图重识别(中文文档最常见失败是图太小/对比弱)
        return preprocess(image).then(function (canvas) {
          var attempts = [];
          if (canvas) attempts.push({ img: canvas, langs: langs, extra: extra });
          // 第三轮:chi_sim 单语 + 刷新语言包缓存(防旧缓存语言包损坏/缺失)
          if (canvas && /chi_sim/.test(langs)) {
            var ex = {}; if (extra) for (var k in extra) ex[k] = extra[k];
            ex.cacheMethod = "refresh";
            attempts.push({ img: canvas, langs: "chi_sim", extra: ex });
          }
          var seq = Promise.resolve();
          attempts.forEach(function (at) {
            seq = seq.then(function () {
              if (bestQ.ok) return null;
              // 本轮换下一个语言包来源,避开可能挂掉的源
              var idx = (SETS.indexOf(chosen) + 1) % SETS.length;
              return tryOnce(T, SETS[idx], at.img, at.langs, at.extra).then(function (r) {
                chosen = SETS[idx]; consider(r);
              }, function () { /* 本轮失败保留已有结果 */ });
            });
          });
          return seq.then(function () {
            best.data.__quality = bestQ;
            if (bestQ.bad) best.data.__lowQuality = true; // 上层:不显示乱码,提示重拍
            return best;
          });
        });
      });
    });
  }
  function createWorker(langs, logger) {
    return load().then(function (T) {
      var start = Math.max(0, SETS.indexOf(chosen));
      var order = SETS.slice(start).concat(SETS.slice(0, start));
      var chain = Promise.reject(new Error("start")), lastErr = null;
      order.forEach(function (set) {
        chain = chain.catch(function () {
          var o = { workerPath: set.workerPath, corePath: set.corePath, langPath: set.langPath, gzip: set.gzip };
          if (logger) o.logger = logger;
          return Promise.resolve(T.createWorker(langs, 1, o)).then(function (w) { chosen = set; return w; },
            function (e) { lastErr = e; throw e; });
        });
      });
      return chain.catch(function () { throw lastErr || new Error("OCR 引擎启动失败"); });
    });
  }
  window.__ocrCdn = { load: load, options: options, recognize: recognize, createWorker: createWorker, sets: SETS,
    quality: quality, tokenGarbage: tokenGarbage, preprocess: preprocess,
    chosenName: function () { return chosen ? chosen.name : null; } };
})();
