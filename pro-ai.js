/*!
 * pro-ai.js — 翻译站 Pro · AI / 音视频模块（独立自包含文件，无构建依赖）
 *
 * 用法：
 *   <div data-pro-ai></div>
 *   <script src="pro-ai.js"></script>
 *   或手动：ProAI.mount(document.getElementById('app'))
 *
 * 功能：LLM 自带 Key 设置（Gemini / OpenAI 兼容 baseURL+model+key，仅存 localStorage）、
 *       AI 润色 / 情境改写 / 文化解释 / 误解检测 / 会议摘要 / 口语陪练对话、
 *       音频文件本地 Whisper 转写（transformers.js）+ 翻译、
 *       SRT 导入 / 逐条编辑时间与文本 / 翻译 / 导出、系统限制说明。
 *
 * 免费通道（2026-12-12 curl 实测）：
 *   POST https://text.pollinations.ai/openai  model:"openai"（匿名档，CORS: *）
 *   实测可正常返回；连续快速请求曾返回 HTTP 402（匿名额度/限流），间隔后恢复。
 *   因此默认启用但明确标注来源、可在设置中关闭；失败时提示改用自带 Key。
 *   注意：使用免费通道时，输入文本会发送到 Pollinations 服务器处理，勿输入敏感内容。
 *
 * 无假功能原则：没有可用通道时明确报错并引导去设置，绝不用本地模板冒充 AI 结果。
 */
(function (global) {
  'use strict';

  /* ---------------- 常量与设置 ---------------- */
  var LS_KEY = 'proai.settings.v1';
  var FREE_ENDPOINT = 'https://text.pollinations.ai/openai';
  var FREE_MODEL = 'openai';
  var FREE_LABEL = '免费通道 · Pollinations（匿名档，可能限流）';

  var PRESETS = {
    free:     { label: '免费通道（Pollinations，无需 Key）', baseURL: FREE_ENDPOINT, model: FREE_MODEL },
    gemini:   { label: 'Google Gemini（OpenAI 兼容端点）', baseURL: 'https://generativelanguage.googleapis.com/v1beta/openai', model: 'gemini-2.5-flash' },
    openai:   { label: 'OpenAI', baseURL: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
    deepseek: { label: 'DeepSeek', baseURL: 'https://api.deepseek.com/v1', model: 'deepseek-chat' },
    qwen:     { label: '通义千问（阿里云百炼兼容模式）', baseURL: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus' },
    custom:   { label: '自定义（OpenAI 兼容）', baseURL: '', model: '' }
  };

  var DEFAULTS = { provider: 'free', baseURL: '', model: '', apiKey: '', freeEnabled: true };

  function loadSettings() {
    try {
      var raw = global.localStorage && global.localStorage.getItem(LS_KEY);
      if (!raw) return Object.assign({}, DEFAULTS);
      var s = JSON.parse(raw);
      return {
        provider: PRESETS[s.provider] ? s.provider : 'free',
        baseURL: String(s.baseURL || ''), model: String(s.model || ''),
        apiKey: String(s.apiKey || ''), freeEnabled: s.freeEnabled !== false
      };
    } catch (e) { return Object.assign({}, DEFAULTS); }
  }
  function saveSettings(s) {
    try { global.localStorage.setItem(LS_KEY, JSON.stringify(s)); return true; }
    catch (e) { return false; }
  }
  function clearSettings() {
    try { global.localStorage.removeItem(LS_KEY); } catch (e) {}
  }

  /* 当前生效通道：返回 {kind:'free'|'byok'|'none', label, reason} */
  function activeChannel(s) {
    s = s || loadSettings();
    if (s.provider !== 'free') {
      if (s.apiKey && s.baseURL && s.model) {
        return { kind: 'byok', label: '自带 Key · ' + (PRESETS[s.provider] ? PRESETS[s.provider].label : s.provider) + ' / ' + s.model };
      }
      return { kind: 'none', label: '未配置完成', reason: '已选择「' + PRESETS[s.provider].label + '」，但 baseURL / model / API Key 有未填写项。请到「设置」补全，或切回免费通道。' };
    }
    if (s.freeEnabled) return { kind: 'free', label: FREE_LABEL };
    return { kind: 'none', label: '无可用通道', reason: '免费通道已关闭且未配置自带 Key。请到「设置」填写 Gemini / OpenAI 兼容服务的 baseURL、model 与 API Key，或重新开启免费通道。' };
  }

  /* ---------------- LLM 调用（真调用，无模板兜底） ---------------- */
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  function chatOnce(url, headers, body, timeoutMs) {
    var ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, timeoutMs || 90000) : null;
    return fetch(url, {
      method: 'POST', headers: headers, body: JSON.stringify(body),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function (resp) {
      if (timer) clearTimeout(timer);
      return resp.text().then(function (text) {
        var data = null;
        try { data = JSON.parse(text); } catch (e) {}
        if (!resp.ok) {
          var msg = (data && data.error && (data.error.message || data.error)) || text.slice(0, 300) || ('HTTP ' + resp.status);
          var err = new Error('HTTP ' + resp.status + '：' + msg);
          err.status = resp.status;
          throw err;
        }
        var content = data && data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
        if (typeof content !== 'string' || !content.trim()) {
          throw new Error('服务返回了空内容（响应格式可能与 OpenAI 兼容协议不一致）。原始响应片段：' + text.slice(0, 200));
        }
        return content.trim();
      });
    }, function (e) {
      if (timer) clearTimeout(timer);
      if (e && e.name === 'AbortError') throw new Error('请求超时（90 秒）。免费通道高峰时较慢，可重试或改用自带 Key。');
      throw new Error('网络请求失败：' + (e && e.message ? e.message : e) + '。可能是网络不可达、服务商未开放浏览器跨域（CORS），或被本地网络拦截。');
    });
  }

  /**
   * chat(messages) -> Promise<{text, channelLabel}>
   * 无可用通道时直接抛错（引导去设置），不生成任何假结果。
   */
  function chat(messages, opts) {
    opts = opts || {};
    var s = loadSettings();
    var ch = activeChannel(s);
    if (ch.kind === 'none') return Promise.reject(new Error(ch.reason));
    var temperature = typeof opts.temperature === 'number' ? opts.temperature : 0.7;

    if (ch.kind === 'free') {
      var attempt = function (n) {
        return chatOnce(FREE_ENDPOINT, { 'Content-Type': 'application/json' },
          { messages: messages, model: FREE_MODEL, temperature: temperature })
          .catch(function (err) {
            // 402/429/5xx 多为匿名额度与限流：退避重试 2 次后明确报错
            if ((err.status === 402 || err.status === 429 || err.status >= 500) && n < 2) {
              return sleep(3000 * (n + 1)).then(function () { return attempt(n + 1); });
            }
            if (err.status === 402 || err.status === 429) {
              throw new Error('免费通道（Pollinations 匿名档）当前额度受限/被限流（HTTP ' + err.status + '）。请稍后再试，或到「设置」填写自己的 API Key（Gemini / OpenAI 兼容）获得稳定通道。');
            }
            throw err;
          });
      };
      return attempt(0).then(function (text) { return { text: text, channelLabel: ch.label }; });
    }

    var base = s.baseURL.replace(/\/+$/, '');
    var url = /\/chat\/completions$/.test(base) ? base : base + '/chat/completions';
    return chatOnce(url,
      { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + s.apiKey },
      { messages: messages, model: s.model, temperature: temperature })
      .then(function (text) { return { text: text, channelLabel: ch.label }; })
      .catch(function (err) {
        if (err.status === 401 || err.status === 403) {
          throw new Error('API Key 被服务商拒绝（HTTP ' + err.status + '）。请检查 Key 是否正确、是否已开通该模型权限。原始信息：' + err.message);
        }
        if (err.status === 404) {
          throw new Error('接口或模型不存在（HTTP 404）。请检查 baseURL 与 model 名称。原始信息：' + err.message);
        }
        throw err;
      });
  }

  /* Google gtx 非官方翻译（仅 SRT 逐条翻译的可选引擎，明确标注非官方） */
  function translateGtx(text, sl, tl) {
    var url = 'https://translate.googleapis.com/translate_a/single?client=gtx&sl=' +
      encodeURIComponent(sl || 'auto') + '&tl=' + encodeURIComponent(tl) + '&dt=t&q=' + encodeURIComponent(text);
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error('Google gtx 非官方端点 HTTP ' + r.status + '（可能被限流）');
      return r.json();
    }).then(function (data) {
      var out = (data[0] || []).map(function (seg) { return seg[0] || ''; }).join('');
      if (!out) throw new Error('Google gtx 返回空译文');
      return out;
    });
  }

  /* ---------------- SRT 纯函数（可单测） ---------------- */
  function parseTime(str) {
    if (typeof str === 'number') return str;
    var m = String(str).trim().match(/^(?:(\d+):)?(\d{1,2}):(\d{1,2})[,.](\d{1,3})$/);
    if (!m) {
      var m2 = String(str).trim().match(/^(\d+(?:\.\d+)?)s?$/);
      return m2 ? parseFloat(m2[1]) : NaN;
    }
    var ms = (m[4] + '000').slice(0, 3);
    return (+(m[1] || 0)) * 3600 + (+m[2]) * 60 + (+m[3]) + (+ms) / 1000;
  }
  function formatTime(sec, sep) {
    sep = sep || ',';
    if (!isFinite(sec) || sec < 0) sec = 0;
    var ms = Math.round((sec - Math.floor(sec)) * 1000);
    var total = Math.floor(sec);
    if (ms === 1000) { ms = 0; total += 1; }
    var h = Math.floor(total / 3600), mi = Math.floor((total % 3600) / 60), s = total % 60;
    function p(n, l) { return String(n).padStart(l, '0'); }
    return p(h, 2) + ':' + p(mi, 2) + ':' + p(s, 2) + sep + p(ms, 3);
  }
  function parseSRT(text) {
    var clean = String(text || '').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
    var blocks = clean.split(/\n\s*\n/);
    var cues = [];
    blocks.forEach(function (block) {
      var lines = block.split('\n').filter(function (l) { return l.trim() !== ''; });
      if (!lines.length) return;
      var timeIdx = lines.findIndex(function (l) { return l.indexOf('-->') !== -1; });
      if (timeIdx === -1) return;
      var parts = lines[timeIdx].split('-->');
      var start = parseTime(parts[0]), end = parseTime((parts[1] || '').trim().split(/\s+/)[0]);
      var body = lines.slice(timeIdx + 1).join('\n').trim();
      cues.push({ start: isFinite(start) ? start : 0, end: isFinite(end) ? end : 0, text: body, translation: '' });
    });
    return cues;
  }
  function formatSRT(cues, mode) {
    // mode: 'source' | 'translation' | 'bilingual'
    return cues.map(function (c, i) {
      var body;
      if (mode === 'translation') body = c.translation || c.text;
      else if (mode === 'bilingual') body = c.text + (c.translation ? '\n' + c.translation : '');
      else body = c.text;
      return (i + 1) + '\n' + formatTime(c.start) + ' --> ' + formatTime(c.end) + '\n' + body;
    }).join('\n\n') + '\n';
  }
  function formatVTT(cues, mode) {
    var body = cues.map(function (c) {
      var t = mode === 'translation' ? (c.translation || c.text)
        : mode === 'bilingual' ? c.text + (c.translation ? '\n' + c.translation : '') : c.text;
      return formatTime(c.start, '.') + ' --> ' + formatTime(c.end, '.') + '\n' + t;
    }).join('\n\n');
    return 'WEBVTT\n\n' + body + '\n';
  }
  function validateCues(cues) {
    var issues = [];
    cues.forEach(function (c, i) {
      if (!isFinite(c.start) || !isFinite(c.end)) issues.push({ index: i, msg: '时间格式无效' });
      else if (c.end <= c.start) issues.push({ index: i, msg: '结束时间 ≤ 开始时间' });
      if (i > 0 && isFinite(c.start) && isFinite(cues[i - 1].end) && c.start < cues[i - 1].end) {
        issues.push({ index: i, msg: '与上一条时间重叠' });
      }
      if (!String(c.text || '').trim()) issues.push({ index: i, msg: '文本为空' });
    });
    return issues;
  }

  /* ---------------- DOM 工具 ---------------- */
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function download(filename, content, mime) {
    var blob = content instanceof Blob ? content : new Blob([content], { type: mime || 'text/plain;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }
  function copyText(text, btn) {
    var done = function () { if (btn) { var o = btn.textContent; btn.textContent = '已复制'; setTimeout(function () { btn.textContent = o; }, 1200); } };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
    } else { fallbackCopy(text); done(); }
  }
  function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    ta.remove();
  }

/* ---------------- 样式（作用域 pai-，跟随系统深/浅色） ---------------- */
var CSS = [
'.pai{--pai-bg:transparent;--pai-card:#fff;--pai-text:#17202b;--pai-muted:#64748b;--pai-border:#dbe3ec;--pai-accent:#2563eb;--pai-accent-text:#fff;--pai-soft:#eef4ff;--pai-warn:#b45309;--pai-warn-bg:#fff7e6;--pai-err:#b91c1c;--pai-err-bg:#fef2f2;--pai-ok:#15803d;font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;color:var(--pai-text);max-width:920px;margin:0 auto;padding:12px;box-sizing:border-box}',
'@media (prefers-color-scheme:dark){.pai{--pai-card:#151c26;--pai-text:#e6edf5;--pai-muted:#94a7bb;--pai-border:#2b3a4d;--pai-accent:#3b82f6;--pai-soft:#1b2a42;--pai-warn:#fbbf24;--pai-warn-bg:#2b2110;--pai-err:#f87171;--pai-err-bg:#2c1518;--pai-ok:#4ade80}}',
'.pai *{box-sizing:border-box}',
'.pai-head{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:10px}',
'.pai-title{font-size:19px;font-weight:700;margin:0}',
'.pai-badge{font-size:12px;padding:4px 10px;border-radius:999px;background:var(--pai-soft);color:var(--pai-accent);border:1px solid var(--pai-border)}',
'.pai-badge.pai-bad{background:var(--pai-err-bg);color:var(--pai-err)}',
'.pai-tabs{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}',
'.pai-tab{border:1px solid var(--pai-border);background:var(--pai-card);color:var(--pai-text);padding:8px 14px;border-radius:999px;cursor:pointer;font-size:14px}',
'.pai-tab[aria-selected="true"]{background:var(--pai-accent);color:var(--pai-accent-text);border-color:var(--pai-accent)}',
'.pai-card{background:var(--pai-card);border:1px solid var(--pai-border);border-radius:14px;padding:16px;margin-bottom:12px}',
'.pai-card h3{margin:0 0 8px;font-size:16px}.pai-card h4{margin:14px 0 6px;font-size:14px}',
'.pai-note{font-size:13px;color:var(--pai-muted);line-height:1.65;margin:6px 0}',
'.pai-warn{background:var(--pai-warn-bg);color:var(--pai-warn);border-radius:10px;padding:10px 12px;font-size:13px;line-height:1.65;margin:8px 0}',
'.pai-err{background:var(--pai-err-bg);color:var(--pai-err);border-radius:10px;padding:10px 12px;font-size:13px;line-height:1.65;margin:8px 0;white-space:pre-wrap;word-break:break-word}',
'.pai-ok{color:var(--pai-ok);font-size:13px;margin:8px 0}',
'.pai label{display:block;font-size:13px;font-weight:600;margin:10px 0 4px}',
'.pai input[type=text],.pai input[type=password],.pai input[type=url],.pai select,.pai textarea{width:100%;padding:10px;border:1px solid var(--pai-border);border-radius:10px;background:var(--pai-card);color:var(--pai-text);font-size:14px;font-family:inherit}',
'.pai textarea{min-height:96px;resize:vertical;line-height:1.6}',
'.pai-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}',
'.pai-row>*{flex:0 1 auto}.pai-grow{flex:1 1 160px}',
'.pai-btn{border:1px solid var(--pai-border);background:var(--pai-card);color:var(--pai-text);padding:9px 16px;border-radius:10px;cursor:pointer;font-size:14px}',
'.pai-btn:hover{border-color:var(--pai-accent);color:var(--pai-accent)}',
'.pai-btn:disabled{opacity:.55;cursor:not-allowed}',
'.pai-primary{background:var(--pai-accent);color:var(--pai-accent-text);border-color:var(--pai-accent)}',
'.pai-primary:hover{color:var(--pai-accent-text);filter:brightness(1.08)}',
'.pai-small{padding:5px 10px;font-size:12px;border-radius:8px}',
'.pai-out{white-space:pre-wrap;word-break:break-word;line-height:1.75;font-size:15px;background:var(--pai-soft);border-radius:10px;padding:12px;margin-top:10px;min-height:24px}',
'.pai-out:empty{display:none}',
'.pai-src{font-size:12px;color:var(--pai-muted);margin-top:6px}',
'.pai-check{display:flex;gap:8px;align-items:flex-start;font-size:13px;margin-top:10px;line-height:1.6}',
'.pai-check input{margin-top:3px}',
'.pai-chat{max-height:420px;overflow:auto;display:flex;flex-direction:column;gap:8px;padding:4px 0}',
'.pai-msg{max-width:88%;padding:10px 12px;border-radius:14px;line-height:1.65;font-size:14px;white-space:pre-wrap;word-break:break-word}',
'.pai-msg-me{align-self:flex-end;background:var(--pai-accent);color:var(--pai-accent-text)}',
'.pai-msg-ai{align-self:flex-start;background:var(--pai-soft)}',
'.pai-msg-fix{align-self:flex-start;background:var(--pai-warn-bg);color:var(--pai-warn);font-size:13px}',
'.pai-tablewrap{overflow:auto;max-height:560px;border:1px solid var(--pai-border);border-radius:10px;margin-top:10px}',
'.pai table{width:100%;border-collapse:collapse;font-size:13px;min-width:640px}',
'.pai th,.pai td{border-bottom:1px solid var(--pai-border);padding:6px;vertical-align:top;text-align:left}',
'.pai td input[type=text]{padding:6px;font-size:12px;font-variant-numeric:tabular-nums}',
'.pai td textarea{min-height:44px;padding:6px;font-size:13px}',
'.pai tr.pai-invalid td{background:var(--pai-err-bg)}',
'.pai-progress{height:8px;background:var(--pai-soft);border-radius:99px;overflow:hidden;margin-top:8px;display:none}',
'.pai-progress>i{display:block;height:100%;width:0;background:var(--pai-accent);transition:width.3s}',
'.pai-limits h4{margin-top:16px}.pai-limits p{font-size:13.5px;line-height:1.75;color:var(--pai-text);margin:4px 0}',
'.pai-limits.pai-tag{display:inline-block;font-size:11px;padding:2px 8px;border-radius:99px;background:var(--pai-err-bg);color:var(--pai-err);margin-left:6px;vertical-align:2px}',
'@media (max-width:560px){.pai{padding:8px}.pai-msg{max-width:96%}}'
].join('\n');

function injectCSS() {
if (document.getElementById('pai-style')) return;
var st = document.createElement('style');
st.id = 'pai-style'; st.textContent = CSS;
document.head.appendChild(st);
}

/* 通用：带状态的 AI 结果区 */
function resultBox(parent) {
var err = el('div', 'pai-err'); err.style.display = 'none';
var out = el('div', 'pai-out');
var src = el('div', 'pai-src');
var row = el('div', 'pai-row');
var copyBtn = el('button', 'pai-btn pai-small', '复制结果'); copyBtn.type = 'button';
copyBtn.style.display = 'none';
copyBtn.addEventListener('click', function () { copyText(out.textContent, copyBtn);});
row.appendChild(copyBtn);
parent.appendChild(err); parent.appendChild(out); parent.appendChild(src); parent.appendChild(row);
return {
loading: function (btn, label) {
err.style.display = 'none'; src.textContent = '';
out.textContent = '正在调用 AI，请稍候…（免费通道可能需要 5–30 秒）';
copyBtn.style.display = 'none';
if (btn) { btn.disabled = true; btn.dataset.old = btn.textContent; btn.textContent = label || '生成中…';}
},
success: function (res, btn) {
out.textContent = res.text;
src.textContent = '来源：' + res.channelLabel + ' · AI 生成内容请自行核对';
copyBtn.style.display = '';
if (btn) { btn.disabled = false; btn.textContent = btn.dataset.old || btn.textContent;}
},
fail: function (e, btn, goSettings) {
out.textContent = '';
err.textContent = '失败：' + (e && e.message? e.message: e);
err.style.display = '';
if (goSettings) {
var b = el('button', 'pai-btn pai-small', '去设置 API Key');
b.type = 'button'; b.style.marginLeft = '8px';
b.addEventListener('click', goSettings);
err.appendChild(document.createElement('br')); err.appendChild(b);
}
if (btn) { btn.disabled = false; btn.textContent = btn.dataset.old || btn.textContent;}
}
};
}

var LANGS = ['简体中文', '繁體中文', 'English', '日本語', '한국어', 'Français', 'Deutsch', 'Español', 'Русский', 'العربية', 'Português', 'Italiano'];
function langSelect(def) {
var s = document.createElement('select');
LANGS.forEach(function (l) { var o = el('option', null, l); o.value = l; if (l === def) o.selected = true; s.appendChild(o);});
return s;
}
function selectOf(options, def) {
var s = document.createElement('select');
options.forEach(function (l) { var o = el('option', null, l); o.value = l; if (l === def) o.selected = true; s.appendChild(o);});
return s;
}

/* ---------------- 主挂载 ---------------- */
function mount(root) {
if (!root) throw new Error('ProAI.mount 需要一个 DOM 元素');
injectCSS();
root.innerHTML = '';
var wrap = el('div', 'pai');
root.appendChild(wrap);

var head = el('div', 'pai-head');
head.appendChild(el('h2', 'pai-title', 'Pro · AI / 音视频'));
var badge = el('span', 'pai-badge');
head.appendChild(badge);
wrap.appendChild(head);

var tabsBar = el('div', 'pai-tabs'); tabsBar.setAttribute('role', 'tablist');
wrap.appendChild(tabsBar);
var panels = {};
var TABS = [
['ai', 'AI 助手'], ['practice', '口语陪练'], ['audio', '音频转写'],
['srt', 'SRT 字幕编辑'], ['settings', '设置'], ['limits', '系统限制说明']
];
function showTab(id) {
TABS.forEach(function (t) {
panels[t[0]].style.display = t[0] === id? '': 'none';
tabsBar.querySelector('[data-tab="' + t[0] + '"]').setAttribute('aria-selected', t[0] === id? 'true': 'false');
});
refreshBadge();
}
TABS.forEach(function (t) {
var b = el('button', 'pai-tab', t[1]);
b.type = 'button'; b.dataset.tab = t[0]; b.setAttribute('role', 'tab');
b.addEventListener('click', function () { showTab(t[0]);});
tabsBar.appendChild(b);
var p = el('div'); p.style.display = 'none';
panels[t[0]] = p; wrap.appendChild(p);
});
function refreshBadge() {
var ch = activeChannel();
badge.textContent = '当前通道：' + ch.label;
badge.className = 'pai-badge' + (ch.kind === 'none'? ' pai-bad': '');
}
var goSettings = function () { showTab('settings');};

buildAI(panels.ai, goSettings);
buildPractice(panels.practice, goSettings);
var srtApi = buildSRT(panels.srt, goSettings);
buildAudio(panels.audio, goSettings, function (cues) { srtApi.loadCues(cues); showTab('srt');});
buildSettings(panels.settings, refreshBadge);
buildLimits(panels.limits);
showTab('ai');
return { showTab: showTab, refreshBadge: refreshBadge};
}

/* ---------------- AI 助手（润色/改写/文化/误解/会议摘要） ---------------- */
function buildAI(panel, goSettings) {
var TASKS = {
polish: {
label: 'AI 润色', btn: '润色',
hint: '把一段文字（原文或已有译文）润色得更自然地道，并说明改动原因。',
fields: ['tone', 'targetLang'],
prompt: function (v) {
return [
{ role: 'system', content: '你是专业翻译与语言润色专家。只做润色，不改变原意，不添加原文没有的信息。'},
{ role: 'user', content: '请把下面这段文字润色为自然地道的「' + v.targetLang + '」，语气：' + v.tone + '。\n输出格式：\n\n（润色结果）\n\n（逐条简要说明改了什么、为什么，用简体中文）\n\n原文：\n' + v.text}
];
}
},
rewrite: {
label: '情境改写', btn: '改写',
hint: '按使用场景与语气重写：邮件、简历、社交、学术、面试、客服等。',
fields: ['scene', 'tone', 'targetLang'],
prompt: function (v) {
return [
{ role: 'system', content: '你是跨文化沟通写作专家，熟悉不同场景的表达规范。'},
{ role: 'user', content: '请把下面内容改写为适合「' + v.scene + '」场景的「' + v.targetLang + '」表达，语气：' + v.tone + '。保留全部关键信息，不编造。\n输出格式：\n\n（结果）\n\n（用简体中文简要说明场景规范与措辞选择）\n\n原文：\n' + v.text}
];
}
},
culture: {
label: '文化解释', btn: '解释',
hint: '解释习语、梗、礼仪、禁忌等背后的文化背景，以及在对方文化里怎么说才得体。',
fields: ['targetLang'],
prompt: function (v) {
return [
{ role: 'system', content: '你是跨文化沟通顾问，解释准确、不刻板化，区分事实与常见说法。'},
{ role: 'user', content: '请用简体中文解释下面这段话/这个表达的文化背景（如涉及「' + v.targetLang + '」文化请重点说明）：\n1. 字面意思与真实含义\n2. 文化/历史背景\n3. 使用场合与禁忌（对谁能说、对谁不能说）\n4. 在对方语言里地道的对应说法（给出例句）\n\n内容：\n' + v.text}
];
}
},
misunderstanding: {
label: '误解检测', btn: '检测',
hint: '检查一段话在跨文化沟通中是否容易被误解（直译陷阱、语气过冲、歧义、禁忌）。',
fields: ['targetLang'],
prompt: function (v) {
return [
{ role: 'system', content: '你是跨文化沟通风险审查员。只指出真实存在的误解风险，没有风险就明确说没有，不要为凑数编造。'},
{ role: 'user', content: '下面这段话准备发给「' + v.targetLang + '」母语者。请用简体中文审查：\n1. 风险等级（低/中/高）与一句话结论\n2. 逐条指出可能被误解之处：原文片段 → 对方可能的理解 → 原因\n3. 给出修改后的安全版本（保持原意）\n\n内容：\n' + v.text}
];
}
},
meeting: {
label: '会议摘要', btn: '生成摘要',
hint: '粘贴会议转写文本（可先在「音频转写」页转写再粘贴），生成摘要、决议与待办。',
fields: ['targetLang'],
prompt: function (v) {
return [
{ role: 'system', content: '你是会议纪要助手。只根据提供的转写文本总结，不编造未提及的人名、时间与决议；听不清/不确定的地方标注「（转写不确定）」。'},
{ role: 'user', content: '请用「' + v.targetLang + '」输出会议纪要：\n\n（条目）\n（条目；无则写「无明确决议」）\n（事项 — 负责人 — 期限；未提及写「未提及」）\n\n\n会议转写：\n' + v.text}
];
}
}
};

var card = el('div', 'pai-card');
card.appendChild(el('h3', null, 'AI 助手'));
var taskSel = selectOf(Object.keys(TASKS).map(function (k) { return TASKS[k].label;}));
var taskKeys = Object.keys(TASKS);
card.appendChild(el('label', null, '任务类型'));
card.appendChild(taskSel);
var hint = el('p', 'pai-note');
card.appendChild(hint);

var fieldWrap = el('div');
card.appendChild(fieldWrap);
var sceneSel = selectOf(['正式邮件', '求职简历', '社交聊天', '学术写作', '面试自我介绍', '客服回复', '商务谈判', '产品文案']);
var toneSel = selectOf(['自然地道', '正式', '口语化', '商务', '礼貌委婉', '幽默', '简洁直接']);
var langSel = langSelect('English');
function fieldRow(labelText, control) {
var d = el('div', 'pai-grow');
d.appendChild(el('label', null, labelText)); d.appendChild(control);
return d;
}
var sceneRow = fieldRow('场景', sceneSel), toneRow = fieldRow('语气', toneSel), langRow = fieldRow('目标语言', langSel);
var optRow = el('div', 'pai-row');
optRow.appendChild(sceneRow); optRow.appendChild(toneRow); optRow.appendChild(langRow);
fieldWrap.appendChild(optRow);

card.appendChild(el('label', null, '输入内容'));
var input = document.createElement('textarea');
input.placeholder = '粘贴或输入要处理的内容…';
card.appendChild(input);
var charNote = el('div', 'pai-src', '0 字');
input.addEventListener('input', function () { charNote.textContent = input.value.length + ' 字';});
card.appendChild(charNote);

var row = el('div', 'pai-row');
var runBtn = el('button', 'pai-btn pai-primary', '开始'); runBtn.type = 'button';
var clearBtn = el('button', 'pai-btn', '清空'); clearBtn.type = 'button';
row.appendChild(runBtn); row.appendChild(clearBtn);
card.appendChild(row);
var box = resultBox(card);
panel.appendChild(card);

function currentTask() { return TASKS[taskKeys[taskSel.selectedIndex]];}
function syncTask() {
var t = currentTask();
hint.textContent = t.hint;
sceneRow.style.display = t.fields.indexOf('scene') >= 0? '': 'none';
toneRow.style.display = t.fields.indexOf('tone') >= 0? '': 'none';
langRow.style.display = t.fields.indexOf('targetLang') >= 0? '': 'none';
runBtn.textContent = t.btn;
}
taskSel.addEventListener('change', syncTask);
syncTask();
clearBtn.addEventListener('click', function () { input.value = ''; charNote.textContent = '0 字';});

runBtn.addEventListener('click', function () {
var text = input.value.trim();
if (!text) { box.fail(new Error('请先输入内容。'), null); return;}
var v = { text: text, scene: sceneSel.value, tone: toneSel.value, targetLang: langSel.value};
box.loading(runBtn);
chat(currentTask().prompt(v)).then(function (res) { box.success(res, runBtn);},
function (e) { box.fail(e, runBtn, goSettings);});
});
}

  /* ---------------- 口语陪练（真 LLM 对话 + 纠错；语音输入/朗读为浏览器能力） ---------------- */
  function buildPractice(panel, goSettings) {
    var card = el('div', 'pai-card');
    card.appendChild(el('h3', null, '口语陪练对话'));
    card.appendChild(el('p', 'pai-note', 'AI 按场景与你用目标语言对话，并纠正你的表达。纠错基于文本，不做发音评分（原因见「系统限制说明」）。'));

    var optRow = el('div', 'pai-row');
    var sceneWrap = el('div', 'pai-grow');
    sceneWrap.appendChild(el('label', null, '练习场景'));
    var sceneSel = selectOf(['日常闲聊', '餐厅点餐', '机场出行', '酒店入住', '购物砍价', '职场面试', '商务会议', '看医生', '旅行问路']);
    sceneWrap.appendChild(sceneSel);
    var langWrap = el('div', 'pai-grow');
    langWrap.appendChild(el('label', null, '练习语言'));
    var langSel = langSelect('English');
    langWrap.appendChild(langSel);
    var levelWrap = el('div', 'pai-grow');
    levelWrap.appendChild(el('label', null, '难度'));
    var levelSel = selectOf(['初级（慢、简单句）', '中级（日常速度）', '高级（地道表达与习语）']);
    levelWrap.appendChild(levelSel);
    optRow.appendChild(sceneWrap); optRow.appendChild(langWrap); optRow.appendChild(levelWrap);
    card.appendChild(optRow);

    var startRow = el('div', 'pai-row');
    var startBtn = el('button', 'pai-btn pai-primary', '开始新对话'); startBtn.type = 'button';
    var speakCheckWrap = el('label', 'pai-check');
    var speakCheck = document.createElement('input'); speakCheck.type = 'checkbox'; speakCheck.checked = true;
    speakCheckWrap.appendChild(speakCheck);
    speakCheckWrap.appendChild(document.createTextNode('自动朗读 AI 回复（浏览器语音合成）'));
    startRow.appendChild(startBtn); startRow.appendChild(speakCheckWrap);
    card.appendChild(startRow);

    var chatBox = el('div', 'pai-chat');
    card.appendChild(chatBox);
    var errBox = el('div', 'pai-err'); errBox.style.display = 'none';
    card.appendChild(errBox);

    var inputRow = el('div', 'pai-row');
    var input = document.createElement('input');
    input.type = 'text'; input.placeholder = '用练习语言输入你的回复，回车发送…';
    input.className = 'pai-grow';
    var micBtn = el('button', 'pai-btn', '🎤 语音输入'); micBtn.type = 'button';
    var sendBtn = el('button', 'pai-btn pai-primary', '发送'); sendBtn.type = 'button';
    inputRow.appendChild(input); inputRow.appendChild(micBtn); inputRow.appendChild(sendBtn);
    card.appendChild(inputRow);
    var srcNote = el('div', 'pai-src');
    card.appendChild(srcNote);
    panel.appendChild(card);

    var history = []; // {role, content} 发给 LLM 的完整上下文
    var busy = false;

    var SR = global.SpeechRecognition || global.webkitSpeechRecognition;
    if (!SR) {
      micBtn.disabled = true;
      micBtn.title = '当前浏览器不支持语音识别';
      srcNote.textContent = '当前浏览器不支持语音识别（Web Speech），请打字练习；Chrome / Edge / Safari 新版通常支持。';
    } else {
      micBtn.addEventListener('click', function () {
        var rec = new SR();
        rec.lang = langSel.value === 'English' ? 'en-US' : langSel.value === '日本語' ? 'ja-JP' : langSel.value === '한국어' ? 'ko-KR' : 'zh-CN';
        rec.interimResults = false;
        micBtn.disabled = true; micBtn.textContent = '聆听中…';
        rec.onresult = function (e) { input.value = e.results[0][0].transcript; };
        rec.onerror = function (e) { showErr('语音识别失败：' + e.error + '（可能未授权麦克风或浏览器服务不可达）'); };
        rec.onend = function () { micBtn.disabled = false; micBtn.textContent = '🎤 语音输入'; };
        try { rec.start(); } catch (e) { micBtn.disabled = false; micBtn.textContent = '🎤 语音输入'; }
      });
    }

    function showErr(msg) {
      errBox.textContent = msg; errBox.style.display = '';
      var b = el('button', 'pai-btn pai-small', '去设置');
      b.type = 'button'; b.style.marginLeft = '8px';
      b.addEventListener('click', goSettings);
      errBox.appendChild(b);
    }
    function addMsg(cls, text) {
      var m = el('div', 'pai-msg ' + cls, text);
      chatBox.appendChild(m);
      chatBox.scrollTop = chatBox.scrollHeight;
      return m;
    }
    function speak(text) {
      if (!speakCheck.checked || !global.speechSynthesis) return;
      try {
        global.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(text);
        u.lang = langSel.value === 'English' ? 'en-US' : langSel.value === '日本語' ? 'ja-JP' : langSel.value === '한국어' ? 'ko-KR' : 'zh-CN';
        global.speechSynthesis.speak(u);
      } catch (e) {}
    }
    function systemPrompt() {
      return '你是一位耐心口语陪练老师。场景：「' + sceneSel.value + '」，练习语言：「' + langSel.value + '」，难度：「' + levelSel.value + '」。' +
        '规则：1) 主要用练习语言与学习者对话，每次回复 1-3 句并以一个问题结尾推动对话；' +
        '2) 若学习者上一句有语法/用词错误，先单独一行以「✏️ 纠正：」开头，用简体中文简要纠正并给出正确说法，然后再继续对话；没错则不要纠正行；' +
        '3) 用词难度匹配所选等级；4) 不要输出与陪练无关的内容，不要自称真人。';
    }
    function turn(userText) {
      if (busy) return;
      busy = true; sendBtn.disabled = true; startBtn.disabled = true;
      errBox.style.display = 'none';
      var thinking = addMsg('pai-msg-ai', '…');
      chat(history).then(function (res) {
        thinking.remove();
        // 把纠正行与对话正文分开显示
        var lines = res.text.split('\n');
        var fix = lines.filter(function (l) { return l.trim().indexOf('✏️') === 0; });
        var body = lines.filter(function (l) { return l.trim().indexOf('✏️') !== 0; }).join('\n').trim();
        fix.forEach(function (f) { addMsg('pai-msg-fix', f.trim()); });
        addMsg('pai-msg-ai', body || res.text);
        history.push({ role: 'assistant', content: res.text });
        srcNote.textContent = '来源：' + res.channelLabel;
        speak(body || res.text);
      }).catch(function (e) {
        thinking.remove();
        showErr('陪练回复失败：' + e.message);
        // 失败时回滚刚加入的用户消息，避免上下文错位
        if (userText && history.length && history[history.length - 1].role === 'user') history.pop();
      }).then(function () {
        busy = false; sendBtn.disabled = false; startBtn.disabled = false;
      });
    }
    startBtn.addEventListener('click', function () {
      chatBox.innerHTML = '';
      history = [
        { role: 'system', content: systemPrompt() },
        { role: 'user', content: '（开始练习，请你先用练习语言打招呼并开启场景对话）' }
      ];
      turn(null);
    });
    function send() {
      var text = input.value.trim();
      if (!text) return;
      if (!history.length) { showErr('请先点「开始新对话」。'); return; }
      addMsg('pai-msg-me', text);
      history.push({ role: 'user', content: text });
      input.value = '';
      turn(text);
    }
    sendBtn.addEventListener('click', send);
    input.addEventListener('keydown', function (e) { if (e.key === 'Enter') send(); });
  }

  /* ---------------- 音频文件转写（浏览器本地 Whisper）+ 翻译 ---------------- */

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
  var whisperCache = {}; // modelId -> Promise<pipeline>
  function loadWhisper(modelId, onProgress) {
    if (whisperCache[modelId]) return whisperCache[modelId];
    var dlProg = makeModelDlProgress(function (pct) { if (onProgress) onProgress('', pct); }, (/small/.test(modelId) ? 240 : /base/.test(modelId) ? 80 : 40) * 1024 * 1024);
    var p = import('https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.5.2').then(function (tf) {
      tf.env.allowLocalModels = false;
      return tf.pipeline('automatic-speech-recognition', modelId, {
        dtype: 'q8',
        progress_callback: function (info) { dlProg.update(info); }
      }).then(function (pipe) { dlProg.finish(); return pipe; });
    });
    // 失败不缓存，允许重试
    p.catch(function () { delete whisperCache[modelId]; });
    whisperCache[modelId] = p;
    return p;
  }

  function decodeTo16kMono(file) {
    return file.arrayBuffer().then(function (buf) {
      var AC = global.AudioContext || global.webkitAudioContext;
      if (!AC) throw new Error('当前浏览器不支持 Web Audio，无法解码音频。');
      var ctx = new AC();
      return ctx.decodeAudioData(buf).then(function (audio) {
        var duration = audio.duration;
        var offline = new OfflineAudioContext(1, Math.ceil(duration * 16000), 16000);
        var src = offline.createBufferSource();
        src.buffer = audio;
        src.connect(offline.destination);
        src.start();
        return offline.startRendering().then(function (rendered) {
          ctx.close();
          return { samples: rendered.getChannelData(0), duration: duration };
        });
      }, function () {
        ctx.close();
        throw new Error('音频解码失败：浏览器无法解码该文件格式。请换用 mp3 / wav / m4a / ogg / webm 等常见格式（部分视频容器、加密或损坏文件无法解码）。');
      });
    });
  }

  function buildAudio(panel, goSettings, sendToSRT) {
    var card = el('div', 'pai-card');
    card.appendChild(el('h3', null, '音频文件转写 + 翻译'));
    card.appendChild(el('p', 'pai-note',
      '上传音频（或含音轨的视频），在你的浏览器本地用 Whisper 模型转写，音频不上传服务器。' +
      '首次使用需从 CDN / Hugging Face 下载模型（tiny 约 40MB、base 约 80MB，量化版），之后浏览器缓存；' +
      '中国大陆网络下载可能较慢或失败。长音频转写耗时与设备性能相关，手机上建议先用 tiny 模型试短音频。'));

    card.appendChild(el('label', null, '选择音频 / 视频文件'));
    var fileInput = document.createElement('input');
    fileInput.type = 'file';
    fileInput.accept = 'audio/*,video/*,.mp3,.wav,.m4a,.ogg,.webm,.mp4,.mov';
    card.appendChild(fileInput);
    var fileNote = el('div', 'pai-src');
    card.appendChild(fileNote);

    var optRow = el('div', 'pai-row');
    var modelWrap = el('div', 'pai-grow');
    modelWrap.appendChild(el('label', null, 'Whisper 模型（本地运行）'));
    var modelSel = document.createElement('select');
    [['Xenova/whisper-tiny', 'whisper-tiny（快，精度一般）'],
     ['Xenova/whisper-base', 'whisper-base（较准，较慢）'],
     ['Xenova/whisper-small', 'whisper-small（更准，下载大、很慢）']].forEach(function (pair) {
      var o = el('option', null, pair[1]); o.value = pair[0]; modelSel.appendChild(o);
    });
    modelWrap.appendChild(modelSel);
    var srcWrap = el('div', 'pai-grow');
    srcWrap.appendChild(el('label', null, '音频语言'));
    var srcSel = document.createElement('select');
    [['', '自动检测'], ['chinese', '中文'], ['english', 'English'], ['japanese', '日本語'], ['korean', '한국어']].forEach(function (pair) {
      var o = el('option', null, pair[1]); o.value = pair[0]; srcSel.appendChild(o);
    });
    srcWrap.appendChild(srcSel);
    var tgtWrap = el('div', 'pai-grow');
    tgtWrap.appendChild(el('label', null, '翻译为'));
    var tgtSel = langSelect('简体中文');
    tgtWrap.appendChild(tgtSel);
    optRow.appendChild(modelWrap); optRow.appendChild(srcWrap); optRow.appendChild(tgtWrap);
    card.appendChild(optRow);

    var row = el('div', 'pai-row');
    var runBtn = el('button', 'pai-btn pai-primary', '开始转写'); runBtn.type = 'button';
    var translateBtn = el('button', 'pai-btn', '翻译转写文本'); translateBtn.type = 'button'; translateBtn.disabled = true;
    var toSrtBtn = el('button', 'pai-btn', '带时间轴送到 SRT 编辑'); toSrtBtn.type = 'button'; toSrtBtn.disabled = true;
    row.appendChild(runBtn); row.appendChild(translateBtn); row.appendChild(toSrtBtn);
    card.appendChild(row);

    var progressWrap = el('div', 'pai-progress');
    var progressBar = el('i');
    progressWrap.appendChild(progressBar);
    card.appendChild(progressWrap);
    var status = el('div', 'pai-src');
    card.appendChild(status);
    var errBox = el('div', 'pai-err'); errBox.style.display = 'none';
    card.appendChild(errBox);

    card.appendChild(el('label', null, '转写结果（可编辑）'));
    var transcript = document.createElement('textarea');
    transcript.placeholder = '转写完成后显示在这里…';
    card.appendChild(transcript);
    var transRow = el('div', 'pai-row');
    var copyT = el('button', 'pai-btn pai-small', '复制转写'); copyT.type = 'button';
    var dlT = el('button', 'pai-btn pai-small', '下载 TXT'); dlT.type = 'button';
    transRow.appendChild(copyT); transRow.appendChild(dlT);
    card.appendChild(transRow);

    card.appendChild(el('label', null, '译文'));
    var translation = document.createElement('textarea');
    translation.placeholder = '点「翻译转写文本」后显示在这里…';
    card.appendChild(translation);
    var srcNote = el('div', 'pai-src');
    card.appendChild(srcNote);
    panel.appendChild(card);

    var lastCues = null;
    copyT.addEventListener('click', function () { copyText(transcript.value, copyT); });
    dlT.addEventListener('click', function () { download('transcript.txt', transcript.value); });
    fileInput.addEventListener('change', function () {
      var f = fileInput.files && fileInput.files[0];
      fileNote.textContent = f ? ('已选择：' + f.name + '（' + (f.size / 1048576).toFixed(2) + ' MB）') : '';
    });

    function fail(e) {
      errBox.textContent = '失败：' + (e && e.message ? e.message : e);
      errBox.style.display = '';
      progressWrap.style.display = 'none';
      runBtn.disabled = false; runBtn.textContent = '开始转写';
    }

    runBtn.addEventListener('click', function () {
      var f = fileInput.files && fileInput.files[0];
      errBox.style.display = 'none';
      if (!f) { fail(new Error('请先选择音频文件。')); return; }
      runBtn.disabled = true; runBtn.textContent = '处理中…';
      translateBtn.disabled = true; toSrtBtn.disabled = true;
      progressWrap.style.display = ''; progressBar.style.width = '2%';
      status.textContent = '正在解码音频…';

      decodeTo16kMono(f).then(function (decoded) {
        status.textContent = '音频时长 ' + decoded.duration.toFixed(1) + ' 秒。正在加载 Whisper 模型（首次需下载）…';
        return loadWhisper(modelSel.value, function (file, pct, mb, tot) {
          progressBar.style.width = Math.max(2, pct) + '%';
          status.textContent = '下载语音模型 ' + pct + '%（已下载 ' + (mb||0).toFixed(1) + ' / ' + (tot||0).toFixed(1) + ' MB）…';
        }).then(function (transcriber) {
          progressBar.style.width = '100%';
          status.textContent = '模型就绪，正在本地转写…（时长越长越久，请勿关闭页面）';
          var opts = { chunk_length_s: 30, stride_length_s: 5, return_timestamps: true, task: 'transcribe' };
          if (srcSel.value) opts.language = srcSel.value;
          return transcriber(decoded.samples, opts);
        });
      }).then(function (result) {
        progressWrap.style.display = 'none';
        runBtn.disabled = false; runBtn.textContent = '开始转写';
        transcript.value = (result && result.text ? result.text : '').trim();
        lastCues = null;
        if (result && Array.isArray(result.chunks) && result.chunks.length) {
          lastCues = result.chunks.map(function (c) {
            var ts = c.timestamp || [0, 0];
            return { start: ts[0] || 0, end: ts[1] != null ? ts[1] : (ts[0] || 0) + 2, text: String(c.text || '').trim(), translation: '' };
          }).filter(function (c) { return c.text; });
          toSrtBtn.disabled = !lastCues.length;
        }
        if (!transcript.value) {
          status.textContent = '转写完成，但未识别到语音内容（可能是静音、音量太低或语言选错）。';
        } else {
          status.textContent = '转写完成（本地 Whisper ' + modelSel.value.replace('Xenova/', '') + '，时间轴 ' + (lastCues ? lastCues.length : 0) + ' 段）。识别结果请人工核对。';
          translateBtn.disabled = false;
        }
      }).catch(function (e) {
        if (e && /fetch|network|import|Failed/i.test(String(e.message || e))) {
          fail(new Error('模型下载/加载失败：' + e.message + '。多为网络无法访问 jsDelivr / Hugging Face（大陆网络常见），或设备内存不足。可换网络重试，或改用更小的 tiny 模型。'));
        } else fail(e);
      });
    });

    translateBtn.addEventListener('click', function () {
      var text = transcript.value.trim();
      if (!text) return;
      errBox.style.display = 'none';
      translateBtn.disabled = true; translateBtn.textContent = '翻译中…';
      // 长文本分段（每段约 1500 字）逐段真调用，避免单次超限
      var chunks = [];
      var rest = text;
      while (rest.length > 1500) {
        var cut = rest.lastIndexOf('。', 1500);
        if (cut < 500) cut = rest.lastIndexOf('. ', 1500);
        if (cut < 500) cut = 1500;
        chunks.push(rest.slice(0, cut + 1)); rest = rest.slice(cut + 1);
      }
      chunks.push(rest);
      var out = [], label = '';
      var seq = Promise.resolve();
      chunks.forEach(function (chunk, i) {
        seq = seq.then(function () {
          status.textContent = '翻译中 ' + (i + 1) + '/' + chunks.length + ' 段…';
          return chat([
            { role: 'system', content: '你是专业译者。只输出译文，不解释、不加引号。' },
            { role: 'user', content: '把下面内容翻译为「' + tgtSel.value + '」，保持段落与语气：\n\n' + chunk }
          ], { temperature: 0.3 }).then(function (res) { out.push(res.text); label = res.channelLabel; });
        });
      });
      seq.then(function () {
        translation.value = out.join('\n');
        srcNote.textContent = '译文来源：' + label;
        status.textContent = '翻译完成。';
      }).catch(function (e) {
        errBox.textContent = '翻译失败：' + e.message;
        errBox.style.display = '';
        var b = el('button', 'pai-btn pai-small', '去设置 API Key');
        b.type = 'button'; b.style.marginLeft = '8px';
        b.addEventListener('click', goSettings);
        errBox.appendChild(document.createElement('br')); errBox.appendChild(b);
      }).then(function () {
        translateBtn.disabled = false; translateBtn.textContent = '翻译转写文本';
      });
    });

    toSrtBtn.addEventListener('click', function () {
      if (lastCues && lastCues.length) sendToSRT(lastCues);
    });
  }

  /* ---------------- SRT 时间轴编辑 ---------------- */
  function buildSRT(panel, goSettings) {
    var card = el('div', 'pai-card');
    card.appendChild(el('h3', null, 'SRT 字幕时间轴编辑'));
    card.appendChild(el('p', 'pai-note', '导入 .srt 文件或粘贴字幕文本，逐条修改开始/结束时间与文本，翻译后导出原文 / 译文 / 双语 SRT（或 VTT）。全部在浏览器本地处理。'));

    var importRow = el('div', 'pai-row');
    var fileInput = document.createElement('input');
    fileInput.type = 'file'; fileInput.accept = '.srt,.vtt,text/plain';
    var sampleBtn = el('button', 'pai-btn pai-small', '载入示例'); sampleBtn.type = 'button';
    importRow.appendChild(fileInput); importRow.appendChild(sampleBtn);
    card.appendChild(importRow);

    card.appendChild(el('label', null, '或粘贴 SRT 文本'));
    var paste = document.createElement('textarea');
    paste.placeholder = '1\n00:00:01,000 --> 00:00:03,500\nHello world\n\n2\n…';
    paste.style.minHeight = '72px';
    card.appendChild(paste);
    var parseRow = el('div', 'pai-row');
    var parseBtn = el('button', 'pai-btn', '解析粘贴内容'); parseBtn.type = 'button';
    parseRow.appendChild(parseBtn);
    card.appendChild(parseRow);

    var toolRow = el('div', 'pai-row');
    var addBtn = el('button', 'pai-btn pai-small', '＋ 添加一条'); addBtn.type = 'button';
    var sortBtn = el('button', 'pai-btn pai-small', '按开始时间排序'); sortBtn.type = 'button';
    var shiftInput = document.createElement('input');
    shiftInput.type = 'text'; shiftInput.value = '0.5'; shiftInput.style.width = '76px';
    shiftInput.setAttribute('aria-label', '整体偏移秒数');
    var shiftPlus = el('button', 'pai-btn pai-small', '全部延后'); shiftPlus.type = 'button';
    var shiftMinus = el('button', 'pai-btn pai-small', '全部提前'); shiftMinus.type = 'button';
    var checkBtn = el('button', 'pai-btn pai-small', '检查时间轴'); checkBtn.type = 'button';
    toolRow.appendChild(addBtn); toolRow.appendChild(sortBtn);
    toolRow.appendChild(el('span', 'pai-src', '偏移(秒)')); toolRow.appendChild(shiftInput);
    toolRow.appendChild(shiftPlus); toolRow.appendChild(shiftMinus); toolRow.appendChild(checkBtn);
    card.appendChild(toolRow);

    var transRow = el('div', 'pai-row');
    var tgtWrap = el('div', 'pai-grow');
    tgtWrap.appendChild(el('label', null, '翻译为'));
    var tgtSel = langSelect('简体中文');
    tgtWrap.appendChild(tgtSel);
    var engineWrap = el('div', 'pai-grow');
    engineWrap.appendChild(el('label', null, '翻译引擎'));
    var engineSel = document.createElement('select');
    [['llm', 'AI 通道（免费 Pollinations / 自带 Key）'], ['gtx', 'Google gtx 非官方端点（逐条，可能限流）']].forEach(function (pair) {
      var o = el('option', null, pair[1]); o.value = pair[0]; engineSel.appendChild(o);
    });
    engineWrap.appendChild(engineSel);
    transRow.appendChild(tgtWrap); transRow.appendChild(engineWrap);
    card.appendChild(transRow);

    var actionRow = el('div', 'pai-row');
    var translateAllBtn = el('button', 'pai-btn pai-primary', '翻译全部字幕'); translateAllBtn.type = 'button';
    var exportSrc = el('button', 'pai-btn', '导出原文 SRT'); exportSrc.type = 'button';
    var exportTrans = el('button', 'pai-btn', '导出译文 SRT'); exportTrans.type = 'button';
    var exportBi = el('button', 'pai-btn', '导出双语 SRT'); exportBi.type = 'button';
    var exportVtt = el('button', 'pai-btn', '导出双语 VTT'); exportVtt.type = 'button';
    actionRow.appendChild(translateAllBtn); actionRow.appendChild(exportSrc);
    actionRow.appendChild(exportTrans); actionRow.appendChild(exportBi); actionRow.appendChild(exportVtt);
    card.appendChild(actionRow);

    var status = el('div', 'pai-src');
    card.appendChild(status);
    var errBox = el('div', 'pai-err'); errBox.style.display = 'none';
    card.appendChild(errBox);

    var tableWrap = el('div', 'pai-tablewrap');
    card.appendChild(tableWrap);
    panel.appendChild(card);

    var cues = [];

    function showErr(msg, withSettings) {
      errBox.textContent = msg; errBox.style.display = '';
      if (withSettings) {
        var b = el('button', 'pai-btn pai-small', '去设置 API Key');
        b.type = 'button'; b.style.marginLeft = '8px';
        b.addEventListener('click', goSettings);
        errBox.appendChild(document.createElement('br')); errBox.appendChild(b);
      }
    }

    function persistCues() { try { localStorage.setItem('batch1.cues.v1', JSON.stringify(cues)); } catch (e) {} }
    function render() {
      persistCues(); // E1 字幕(含已译)持久化,刷新不丢
      tableWrap.innerHTML = '';
      if (!cues.length) {
        status.textContent = '尚未导入字幕。';
        return;
      }
      var issues = validateCues(cues);
      var badIdx = {};
      issues.forEach(function (it) { badIdx[it.index] = true; });
      status.textContent = '共 ' + cues.length + ' 条字幕' + (issues.length ? '，发现 ' + issues.length + ' 处问题（红色行）：' +
        issues.slice(0, 5).map(function (it) { return '第' + (it.index + 1) + '条' + it.msg; }).join('；') + (issues.length > 5 ? '…' : '') : '，时间轴检查无问题。');

      var table = document.createElement('table');
      var thead = document.createElement('thead');
      var htr = document.createElement('tr');
      ['#', '开始', '结束', '原文', '译文', '操作'].forEach(function (h) { htr.appendChild(el('th', null, h)); });
      thead.appendChild(htr); table.appendChild(thead);
      var tbody = document.createElement('tbody');

      cues.forEach(function (cue, i) {
        var tr = document.createElement('tr');
        if (badIdx[i]) tr.className = 'pai-invalid';
        tr.appendChild(el('td', null, String(i + 1)));

        [['start'], ['end']].forEach(function (pair) {
          var td = document.createElement('td');
          var inp = document.createElement('input');
          inp.type = 'text'; inp.value = formatTime(cue[pair[0]]);
          inp.setAttribute('aria-label', '第' + (i + 1) + '条' + (pair[0] === 'start' ? '开始' : '结束') + '时间');
          inp.addEventListener('change', function () {
            var v = parseTime(inp.value);
            if (!isFinite(v)) { showErr('第 ' + (i + 1) + ' 条时间格式无效：「' + inp.value + '」。正确格式如 00:01:23,456'); inp.value = formatTime(cue[pair[0]]); return; }
            cue[pair[0]] = v; errBox.style.display = 'none'; render();
          });
          td.appendChild(inp); tr.appendChild(td);
        });

        [['text'], ['translation']].forEach(function (pair) {
          var td = document.createElement('td');
          var ta = document.createElement('textarea');
          ta.value = cue[pair[0]] || '';
          ta.addEventListener('change', function () { cue[pair[0]] = ta.value; render(); });
          td.appendChild(ta); tr.appendChild(td);
        });

        var ops = document.createElement('td');
        var mk = function (label, fn) {
          var b = el('button', 'pai-btn pai-small', label); b.type = 'button';
          b.style.margin = '0 4px 4px 0';
          b.addEventListener('click', fn); ops.appendChild(b);
        };
        mk('译此条', function () { translateCues([i]); });
        mk('复制条', function () { cues.splice(i + 1, 0, Object.assign({}, cue)); render(); });
        mk('删除', function () { cues.splice(i, 1); render(); });
        tr.appendChild(ops);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      tableWrap.appendChild(table);
    }

    function loadCues(newCues, note) {
      cues = newCues || [];
      errBox.style.display = 'none';
      render();
      if (note) status.textContent = note + ' ' + status.textContent;
    }

    fileInput.addEventListener('change', function () {
      var f = fileInput.files && fileInput.files[0];
      if (!f) return;
      f.text().then(function (text) {
        var parsed = parseSRT(text.replace(/^WEBVTT[^\n]*\n/, ''));
        if (!parsed.length) { showErr('未能从文件解析出字幕条目，请确认是标准 SRT/VTT 格式。'); return; }
        loadCues(parsed, '已导入 ' + f.name + '。');
      }).catch(function (e) { showErr('读取文件失败：' + e.message); });
    });
    parseBtn.addEventListener('click', function () {
      var parsed = parseSRT(paste.value);
      if (!parsed.length) { showErr('未能解析出字幕条目，请检查格式（时间行需含 -->）。'); return; }
      loadCues(parsed, '已解析粘贴内容。');
    });
    sampleBtn.addEventListener('click', function () {
      paste.value = '1\n00:00:01,000 --> 00:00:03,500\nHello, welcome to the meeting.\n\n2\n00:00:04,000 --> 00:00:07,200\nToday we will discuss the new product launch.\n\n3\n00:00:07,800 --> 00:00:10,000\nPlease feel free to ask questions.\n';
      loadCues(parseSRT(paste.value), '已载入示例。');
    });
    addBtn.addEventListener('click', function () {
      var last = cues[cues.length - 1];
      var start = last ? last.end + 0.5 : 0;
      cues.push({ start: start, end: start + 2, text: '', translation: '' });
      render();
    });
    sortBtn.addEventListener('click', function () { cues.sort(function (a, b) { return a.start - b.start; }); render(); });
    function shift(sign) {
      var d = parseFloat(shiftInput.value);
      if (!isFinite(d) || d === 0) { showErr('偏移秒数无效，请输入如 0.5 或 2。'); return; }
      cues.forEach(function (c) { c.start = Math.max(0, c.start + sign * d); c.end = Math.max(0, c.end + sign * d); });
      render();
    }
    shiftPlus.addEventListener('click', function () { shift(1); });
    shiftMinus.addEventListener('click', function () { shift(-1); });
    checkBtn.addEventListener('click', render);

    function translateCues(indexes) {
      if (!indexes.length) { showErr('没有可翻译的字幕，请先导入。'); return Promise.resolve(); }
      errBox.style.display = 'none';
      translateAllBtn.disabled = true;
      var done = 0, label = '';

      function progress() { status.textContent = '翻译中 ' + done + '/' + indexes.length + ' 条…'; }
      progress();

      var job;
      if (engineSel.value === 'gtx') {
        var tlMap = { '简体中文': 'zh-CN', '繁體中文': 'zh-TW', 'English': 'en', '日本語': 'ja', '한국어': 'ko', 'Français': 'fr', 'Deutsch': 'de', 'Español': 'es', 'Русский': 'ru', 'العربية': 'ar', 'Português': 'pt', 'Italiano': 'it' };
        var tl = tlMap[tgtSel.value] || 'zh-CN';
        job = indexes.reduce(function (seq, idx) {
          return seq.then(function () {
            var prot = window.__batch1 ? __batch1.protectTerms(cues[idx].text.replace(/\n/g, ' '), 'en', tl === 'zh-CN' ? 'zh' : tl) : { text: cues[idx].text.replace(/\n/g, ' '), hits: [] };
            return translateGtx(prot.text, 'auto', tl).then(function (t) {
              cues[idx].translation = window.__batch1 ? __batch1.restoreTerms(t, prot.hits, cues[idx].text).text : t;
              done++; label = 'Google gtx 非官方端点'; progress(); render();
            });
          });
        }, Promise.resolve());
      } else {
        // LLM 批量翻译：每批 15 条，编号行对应，解析失败则该批逐条重试
        var batches = [];
        for (var i = 0; i < indexes.length; i += 15) batches.push(indexes.slice(i, i + 15));
        job = batches.reduce(function (seq, batch) {
          return seq.then(function () {
            var prots = batch.map(function (idx) { return window.__batch1 ? __batch1.protectTerms(cues[idx].text.replace(/\n/g, ' '), 'en', 'zh') : { text: cues[idx].text.replace(/\n/g, ' '), hits: [] }; });
            var numbered = batch.map(function (idx, j) { return (j + 1) + '. ' + prots[j].text; }).join('\n');
            return chat([
              { role: 'system', content: '你是字幕译者。逐条翻译，保持编号与行数完全一致，每条译文占一行，不要合并、不要遗漏、不要解释。译文简洁，适合字幕阅读。' },
              { role: 'user', content: '把下面 ' + batch.length + ' 条字幕翻译为「' + tgtSel.value + '」，严格按相同编号逐行输出：\n\n' + numbered }
            ], { temperature: 0.3 }).then(function (res) {
              label = res.channelLabel;
              var map = {};
              res.text.split('\n').forEach(function (line) {
                var m = line.trim().match(/^(\d+)[.、)]\s*(.*)$/);
                if (m) map[+m[1]] = m[2].trim();
              });
              var missing = [];
              batch.forEach(function (idx, j) {
                if (map[j + 1]) { cues[idx].translation = window.__batch1 ? __batch1.restoreTerms(map[j + 1], prots[j].hits, cues[idx].text).text : map[j + 1]; done++; }
                else missing.push(idx);
              });
              progress(); render();
              // 编号解析缺失的逐条补译（真调用，不留空冒充）
              return missing.reduce(function (s2, idx) {
                return s2.then(function () {
                  return chat([
                    { role: 'system', content: '你是字幕译者，只输出译文一行。' },
                    { role: 'user', content: '翻译为「' + tgtSel.value + '」：' + cues[idx].text.replace(/\n/g, ' ') }
                  ], { temperature: 0.3 }).then(function (r) { cues[idx].translation = r.text; done++; progress(); render(); });
                });
              }, Promise.resolve());
            });
          });
        }, Promise.resolve());
      }

      return job.then(function () {
        status.textContent = '翻译完成 ' + done + '/' + indexes.length + ' 条。来源：' + label + '。导出前请人工核对时间轴与译文。';
        render();
      }).catch(function (e) {
        showErr('字幕翻译中断（已完成 ' + done + '/' + indexes.length + ' 条，已译部分已保留）：' + e.message, true);
        render();
      }).then(function () { translateAllBtn.disabled = false; });
    }
    translateAllBtn.addEventListener('click', function () {
      var pending = cues.map(function (c, i) { return c.translation ? -1 : i; }).filter(function (i) { return i >= 0; });
      translateCues(pending.length ? pending : cues.map(function (_, i) { return i; })); // E1 只译未译,不重复提交成功条
    });

    function guardExport() {
      if (!cues.length) { showErr('没有字幕可导出，请先导入。'); return false; }
      var issues = validateCues(cues);
      if (issues.length) showErr('提示：时间轴有 ' + issues.length + ' 处问题（见红色行），仍可导出，但播放器可能显示异常。建议先修正。');
      return true;
    }
    exportSrc.addEventListener('click', function () { if (guardExport()) download('subtitles.srt', formatSRT(cues, 'source')); });
    exportTrans.addEventListener('click', function () {
      if (!guardExport()) return;
      if (!cues.some(function (c) { return c.translation; })) { showErr('尚无译文，请先点「翻译全部字幕」。'); return; }
      download('subtitles-translated.srt', formatSRT(cues, 'translation'));
    });
    exportBi.addEventListener('click', function () { if (guardExport()) download('subtitles-bilingual.srt', formatSRT(cues, 'bilingual')); });
    exportVtt.addEventListener('click', function () { if (guardExport()) download('subtitles-bilingual.vtt', formatVTT(cues, 'bilingual'), 'text/vtt;charset=utf-8'); });

    try { var savedCues = JSON.parse(localStorage.getItem('batch1.cues.v1') || '[]');
      if (Array.isArray(savedCues) && savedCues.length) cues = savedCues; } catch (e) {}
    render();
    if (cues.length) status.textContent = '已恢复上次字幕 ' + cues.length + ' 条(含已译 ' + cues.filter(function (c) { return c.translation; }).length + ' 条)。';
    return { loadCues: function (c) { loadCues(c, '已从音频转写导入。'); }, getCues: function () { return cues; } };
  }

  /* ---------------- 设置（自带 Key，仅存 localStorage） ---------------- */
  function buildSettings(panel, refreshBadge) {
    var card = el('div', 'pai-card');
    card.appendChild(el('h3', null, 'AI 通道设置'));
    card.appendChild(el('p', 'pai-note',
      '两种通道二选一：① 免费通道（Pollinations 匿名档，无需 Key，2026-12-12 实测可用但会限流，文本会发送到其服务器）；' +
      '② 自带 Key：填入 Gemini / OpenAI 兼容服务的 baseURL、model 与 API Key，浏览器直连服务商。' +
      'Key 只保存在本机浏览器 localStorage，不经过本站服务器（本站为静态页，无服务器）。'));

    card.appendChild(el('label', null, '服务商'));
    var providerSel = document.createElement('select');
    Object.keys(PRESETS).forEach(function (k) {
      var o = el('option', null, PRESETS[k].label); o.value = k; providerSel.appendChild(o);
    });
    card.appendChild(providerSel);

    var byokWrap = el('div');
    byokWrap.appendChild(el('label', null, 'baseURL（OpenAI 兼容接口根地址）'));
    var baseInput = document.createElement('input');
    baseInput.type = 'url'; baseInput.placeholder = '如 https://generativelanguage.googleapis.com/v1beta/openai';
    byokWrap.appendChild(baseInput);
    byokWrap.appendChild(el('label', null, 'model（模型名）'));
    var modelInput = document.createElement('input');
    modelInput.type = 'text'; modelInput.placeholder = '如 gemini-2.5-flash / gpt-4o-mini / deepseek-chat';
    byokWrap.appendChild(modelInput);
    byokWrap.appendChild(el('label', null, 'API Key'));
    var keyRow = el('div', 'pai-row');
    var keyInput = document.createElement('input');
    keyInput.type = 'password'; keyInput.placeholder = '粘贴你的 API Key'; keyInput.className = 'pai-grow';
    keyInput.autocomplete = 'off';
    var showBtn = el('button', 'pai-btn pai-small', '显示'); showBtn.type = 'button';
    showBtn.addEventListener('click', function () {
      keyInput.type = keyInput.type === 'password' ? 'text' : 'password';
      showBtn.textContent = keyInput.type === 'password' ? '显示' : '隐藏';
    });
    keyRow.appendChild(keyInput); keyRow.appendChild(showBtn);
    byokWrap.appendChild(keyRow);
    card.appendChild(byokWrap);

    var freeWrap = el('label', 'pai-check');
    var freeCheck = document.createElement('input'); freeCheck.type = 'checkbox';
    freeWrap.appendChild(freeCheck);
    freeWrap.appendChild(document.createTextNode('启用免费通道（Pollinations）。关闭后，未配置自带 Key 时 AI 功能将明确提示去设置，不会生成假结果。'));
    card.appendChild(freeWrap);

    card.appendChild(el('div', 'pai-warn',
      '⚠️ Key 安全须知：Key 存在 localStorage，同一浏览器里能运行脚本的页面理论上可读到它。' +
      '请勿在公用/他人设备上保存 Key；建议为本工具单独建一个可随时吊销、设额度上限的 Key；用完可在下方「清除全部设置」删除。'));

    var row = el('div', 'pai-row');
    var saveBtn = el('button', 'pai-btn pai-primary', '保存设置'); saveBtn.type = 'button';
    var testBtn = el('button', 'pai-btn', '测试连接（真实调用一次）'); testBtn.type = 'button';
    var clearBtn = el('button', 'pai-btn', '清除全部设置（含 Key）'); clearBtn.type = 'button';
    row.appendChild(saveBtn); row.appendChild(testBtn); row.appendChild(clearBtn);
    card.appendChild(row);

    var status = el('div', 'pai-src');
    card.appendChild(status);
    var errBox = el('div', 'pai-err'); errBox.style.display = 'none';
    card.appendChild(errBox);
    panel.appendChild(card);

    function fill() {
      var s = loadSettings();
      providerSel.value = s.provider;
      baseInput.value = s.baseURL || (PRESETS[s.provider] ? PRESETS[s.provider].baseURL : '');
      modelInput.value = s.model || (PRESETS[s.provider] ? PRESETS[s.provider].model : '');
      keyInput.value = s.apiKey || '';
      freeCheck.checked = s.freeEnabled;
      syncVisibility();
      status.textContent = '当前通道：' + activeChannel(s).label;
    }
    function syncVisibility() {
      byokWrap.style.display = providerSel.value === 'free' ? 'none' : '';
      freeWrap.style.display = providerSel.value === 'free' ? '' : 'none';
    }
    providerSel.addEventListener('change', function () {
      var p = PRESETS[providerSel.value];
      if (providerSel.value !== 'custom' && providerSel.value !== 'free') {
        baseInput.value = p.baseURL; modelInput.value = p.model;
      }
      syncVisibility();
    });

    function collect() {
      return {
        provider: providerSel.value,
        baseURL: baseInput.value.trim(),
        model: modelInput.value.trim(),
        apiKey: keyInput.value.trim(),
        freeEnabled: freeCheck.checked
      };
    }
    saveBtn.addEventListener('click', function () {
      var s = collect();
      errBox.style.display = 'none';
      if (s.provider !== 'free') {
        if (!/^https?:\/\//.test(s.baseURL)) { errBox.textContent = 'baseURL 需以 http:// 或 https:// 开头。'; errBox.style.display = ''; return; }
        if (!s.model) { errBox.textContent = '请填写 model（模型名）。'; errBox.style.display = ''; return; }
        if (!s.apiKey) { errBox.textContent = '请填写 API Key；没有 Key 可切回免费通道。'; errBox.style.display = ''; return; }
      }
      if (!saveSettings(s)) { errBox.textContent = '保存失败：浏览器拒绝写入 localStorage（可能为无痕模式或存储已满）。'; errBox.style.display = ''; return; }
      status.textContent = '已保存到本机 localStorage。当前通道：' + activeChannel(s).label;
      refreshBadge();
    });
    testBtn.addEventListener('click', function () {
      // 先保存再测，保证测的是当前填写内容
      saveSettings(collect());
      refreshBadge();
      errBox.style.display = 'none';
      testBtn.disabled = true; testBtn.textContent = '测试中…';
      status.textContent = '正在真实调用一次（发送「请只回复：连接成功」）…';
      chat([{ role: 'user', content: '请只回复四个字：连接成功' }], { temperature: 0 })
        .then(function (res) {
          status.textContent = '✅ 连接成功。通道：' + res.channelLabel + '；模型回复：「' + res.text.slice(0, 60) + '」';
        })
        .catch(function (e) {
          status.textContent = '';
          errBox.textContent = '❌ 连接失败：' + e.message;
          errBox.style.display = '';
        })
        .then(function () { testBtn.disabled = false; testBtn.textContent = '测试连接（真实调用一次）'; });
    });
    clearBtn.addEventListener('click', function () {
      clearSettings();
      fill(); refreshBadge();
      status.textContent = '已清除全部设置（含 Key），恢复为免费通道默认状态。';
    });

    fill();
  }

  /* ---------------- 系统限制说明 ---------------- */
  function buildLimits(panel) {
    var card = el('div', 'pai-card pai-limits');
    card.appendChild(el('h3', null, '系统限制说明（为什么有些功能做不到）'));
    card.appendChild(el('p', 'pai-note',
      '本站是纯静态网页：没有服务器、没有账号系统、没有付费 API 额度。下面逐项说明哪些能力在当前形态下不可实现、' +
      '需要什么条件才能实现、以及现在可用的替代方案。本站不提供假按钮：做不到的功能不会用模板或随机数冒充。'));

    var ITEMS = [
      ['真·同声传译（边听边译、语音进语音出，延迟 1–3 秒）', '当前不可实现',
        '真同传需要流式语音识别 + 流式翻译 + 流式语音合成全链路（音频边采集边上传边返回），且要持续付费的云服务额度与低延迟网络。静态网页里浏览器语音识别是「说完一句才出结果」，再加翻译与合成，端到端约数秒，属于交替传译，冒充同传是误导。',
        '替代：用语音对话/实时字幕做交替传译；要真同传需接入付费流式服务（如各云厂商同传 API）并有后端转发与计费。'],
      ['全局采集（翻译其他 App 的声音、系统音频、电话/会议软件内声音）', '浏览器做不到',
        '网页只能访问用户明确授权的麦克风，读不到系统混音、其他 App 或通话的音频流，这是操作系统与浏览器的安全隔离。桌面端「共享标签页音频」也仅限用户手动选择的浏览器标签页，且移动端基本不支持。',
        '替代：把会议/视频的音频文件下载后用「音频转写」处理；或外放后用麦克风收音（效果受环境影响）。真全局采集需原生桌面/移动应用 + 系统级权限。'],
      ['账号、会员、云同步、多设备历史', '无后端不可实现',
        '账号与同步需要服务器、数据库、登录与支付体系。当前所有数据（设置、Key、历史）只存本机浏览器 localStorage，换设备/清缓存即丢失，也无法做会员权益校验。',
        '替代：重要内容用导出功能自行备份。真账号体系需自建后端与域名、支付与合规资质。'],
      ['口语发音评分（音素级打分）', '无专业服务不可实现',
        '发音评分需要专门的语音评测模型对每个音素打分。拿「识别文本与原文的相似度」冒充发音分是假功能，本站不做。口语陪练只做文本层面的语法/用词纠正。',
        '替代：听 AI 朗读跟读对比；真评分需接入付费语音评测 API。'],
      ['免费 AI 通道的稳定性与隐私', '可用但有限制',
        '默认免费通道为 Pollinations 匿名档（2026-12-12 实测可用）：无 SLA、会限流（实测连续请求返回 HTTP 402）、速度与模型可能变化；输入文本会发送到其服务器处理，请勿输入密码、证件号等敏感内容。',
        '替代：在「设置」填入自己的 Gemini / OpenAI 兼容 Key，获得稳定通道与各自服务商的隐私条款。'],
      ['浏览器直连各家 LLM 的跨域（CORS）限制', '取决于服务商',
        '自带 Key 模式由浏览器直接请求服务商接口。若某服务商未开放浏览器跨域访问，请求会被浏览器拦截并在本页明确报错，这不是 Key 错误。',
        '替代：换用开放 CORS 的兼容服务商，或自建一个转发代理（需服务器）。'],
      ['音频转写的精度、速度与模型下载', '本地模型有限制',
        '转写在浏览器本地跑 Whisper tiny/base/small 量化模型：精度低于云端大模型，方言、噪声、多人重叠说话效果差；首次需下载模型（约 40MB 起），大陆网络访问模型 CDN 可能慢或失败；长音频在手机上可能很慢甚至内存不足。说话人分离（谁说了什么）本地小模型做不到。',
        '替代：短音频先试 tiny；重要会议纪要请人工核对转写；高精度需云端 ASR 服务（付费 + 后端）。'],
      ['后台持续录音 / 会议全程记录', '网页做不到',
        '网页切到后台、锁屏后，浏览器会暂停或杀掉页面，无法可靠地长时录音。',
        '替代：用系统录音机/会议软件录制后，上传文件到「音频转写」。真后台录音需原生 App。'],
      ['视频字幕烧录、配音合成、在线视频链接解析', '静态站不可实现',
        '烧录与合成需要媒体处理算力与大文件处理，浏览器端不可靠；解析下载在线视频还涉及平台条款与版权，本站不做。',
        '替代：导出双语 SRT 后用剪映/PR 等工具挂载或烧录字幕。'],
      ['离线翻译', '当前形态不可实现',
        '浏览器端可跑的翻译小模型质量与体积未经验证，宣称「离线翻译」会误导。音频转写模型下载后可离线识别，但翻译与 AI 功能仍需联网。',
        '替代：联网使用；真离线需原生 App 内置翻译模型包。']
    ];

    ITEMS.forEach(function (it) {
      var h = el('h4', null, it[0]);
      h.appendChild(el('span', 'pai-tag', it[1]));
      card.appendChild(h);
      card.appendChild(el('p', null, '为什么：' + it[2]));
      card.appendChild(el('p', null, it[3]));
    });
    panel.appendChild(card);
  }

  /* ---------------- 导出与自动挂载 ---------------- */
  var api = {
    mount: mount,
    chat: chat,
    translateGtx: translateGtx,
    loadSettings: loadSettings,
    saveSettings: saveSettings,
    activeChannel: activeChannel,
    parseSRT: parseSRT,
    formatSRT: formatSRT,
    formatVTT: formatVTT,
    parseTime: parseTime,
    formatTime: formatTime,
    validateCues: validateCues,
    PRESETS: PRESETS,
    FREE_ENDPOINT: FREE_ENDPOINT
  };
  global.ProAI = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;

  if (typeof document !== 'undefined') {
    var autoMount = function () {
      document.querySelectorAll('[data-pro-ai]').forEach(function (node) {
        if (!node.dataset.proAiMounted) { node.dataset.proAiMounted = '1'; mount(node); }
      });
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', autoMount);
    else autoMount();
  }
})(typeof window !== 'undefined' ? window : globalThis);
