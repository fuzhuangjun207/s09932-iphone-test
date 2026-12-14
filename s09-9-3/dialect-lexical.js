/* S09.9.3 Formal dialect-page lexical integration.
   Lazily loaded by dialect.js only when the formal 方言翻译 panel opens.
   Loads the S09.9.2 retriever + 25,150-record index on first use (11.7MB,
   not on home-page load). Word-level candidate explanations only:
   sentence translation still goes through dialect.js convert()/translateAPI,
   Gemini vision (batch5.js/pro-vision.js) and OCR are untouched.
   All record text is rendered with textContent, never innerHTML. */
(function (global) {
  'use strict';
  var INDEX_URL = './s09-9-2/data/lexical_index.json';
  var RETRIEVER_URL = './s09-9-2/lexical-retrieval.js';
  var EXPECTED_TOTAL = 25150;
  var EXPECTED_INDEX_SHA256 = '5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e';
  var EXPECTED_INDEX_BYTES = 11726586;
  var indexStats = { status: 'not_loaded', bytes: 0, sha256: '', expected_sha256: EXPECTED_INDEX_SHA256, load_ms: null, error: '' };

  /* Existing formal-page dialect key -> lexical dialect / preferred locality.
     preferredRegion only re-ranks; it never relabels another locality as the
     selected one. Unmapped/ambiguous keys stay unmapped (honest granularity). */
  var KEY_MAP = {
    yushan:     { dialect: '吴语', preferredRegion: '玉山', note: '索引无玉山地点，以下为其他吴语地点，不冒充玉山话' },
    cantonese:  { dialect: '粤语', preferredRegion: '广州' },
    sichuan:    { dialect: '官话', preferredRegion: '成都' },
    dongbei:    { dialect: '官话', preferredRegion: '' },
    henan:      { dialect: '官话', preferredRegion: '', note: '索引无河南地点' },
    zhengzhou:  { dialect: '官话', preferredRegion: '郑州', note: '索引无郑州地点，以下为其他官话地点' },
    luoyang:    { dialect: '官话', preferredRegion: '洛阳', note: '索引无洛阳地点，以下为其他官话地点' },
    shaanxi:    { dialect: '官话', preferredRegion: '西安' },
    shanghai:   { dialect: '吴语', preferredRegion: '上海' },
    minnan:     { dialect: '闽语', preferredRegion: '厦门' },
    hakka:      { dialect: '客家话', preferredRegion: '梅县' },
    hunan:      { dialect: '湘语', preferredRegion: '长沙' },
    jiangxi:    { dialect: '赣语', preferredRegion: '南昌' },
    shandong:   { dialect: '官话', preferredRegion: '济南' },
    shanxi:     { dialect: '晋语', preferredRegion: '太原' },
    yunnan:     { dialect: '官话', preferredRegion: '昆明' },
    guizhou:    { dialect: '官话', preferredRegion: '贵阳' },
    beijing:    { dialect: '官话', preferredRegion: '北京' },
    chongqing:  { dialect: '官话', preferredRegion: '成都', note: '索引无重庆地点，成都为同属西南官话的邻近地点，不冒充重庆话' },
    anhui:      { dialect: '', preferredRegion: '', note: '安徽含江淮官话与徽语，未自动对应；可在下方选徽语（绩溪/歙县）或官话（合肥）' },
    guangxi:    { dialect: '', preferredRegion: '', note: '广西含粤语与平话，未自动对应；桂南平话无数据，桂林为桂北平话' },
    fujian:     { dialect: '', preferredRegion: '', note: '福建含闽语多片，未自动对应；可在下方选闽语及厦门/福州/潮州' },
    zhejiang:   { dialect: '吴语', preferredRegion: '', note: '索引浙江地点为杭州/温州' },
    jiangsu:    { dialect: '', preferredRegion: '', note: '江苏含官话与吴语，未自动对应；可在下方选扬州（官话）或苏州（吴语）' }
  };
  function mapDialectKey(key) {
    return KEY_MAP[key] || { dialect: '', preferredRegion: '', note: '该选项未建立词级索引对应，可在下方手动选方言/地区' };
  }

  /* Pure search wrapper (Node-testable): explicit region/dialect filters are
     hard filters; preferredRegion only sorts matching locality first. */
  function searchLexical(retriever, query, sel) {
    sel = sel || {};
    var filters = { limit: 200 };
    if (sel.dialect) filters.dialect = sel.dialect;
    if (sel.region) filters.region = sel.region;
    if (sel.source) filters.source = sel.source;
    var r = retriever.search(query, filters);
    var pref = sel.preferredRegion || '';
    var results = r.results.slice();
    if (pref) results.sort(function (a, b) {
      return (b.region_zh === pref ? 1 : 0) - (a.region_zh === pref ? 1 : 0) || b.score - a.score;
    });
    return {
      status: r.status, query: query, total: r.total,
      results: results.slice(0, sel.limit || 20),
      preferredRegion: pref,
      preferredHit: pref ? results.some(function (x) { return x.region_zh === pref; }) : null,
      sources_used: r.sources_used, disclaimer: r.disclaimer, attribution: r.attribution
    };
  }

  /* Sentence auxiliary: concepts found in the sentence, searched under the
     selected dialect. Never produces a sentence translation. */
  function auxiliary(retriever, text, key) {
    var m = mapDialectKey(key);
    var found = retriever.matchUserInput(text, m.dialect ? { dialect: m.dialect, limit: 5 } : { limit: 5 });
    return { status: found.status, matched_concepts: found.matched_concepts,
      candidates: found.candidates, mapping: m, disclaimer: found.disclaimer };
  }

  var retrieverPromise = null;
  function loadRetriever() {
    if (retrieverPromise) return retrieverPromise;
    retrieverPromise = new Promise(function (resolve, reject) {
      function sha256Hex(buf) {
        if (!global.crypto || !global.crypto.subtle) return Promise.reject(new Error('WebCrypto SHA256 unavailable (needs secure context)'));
        return global.crypto.subtle.digest('SHA-256', buf).then(function (h) {
          return Array.prototype.map.call(new Uint8Array(h), function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
        });
      }
      function fetchIndex() {
        var t0 = Date.now(); indexStats.status = 'loading'; indexStats.error = '';
        fetch(INDEX_URL, { cache: 'reload' }).then(function (r) { // S09.9.3.2: revalidate; SW network-first, SHA256 still verified below
          if (!r.ok) throw new Error('index HTTP ' + r.status);
          return r.arrayBuffer();
        }).then(function (buf) {
          indexStats.bytes = buf.byteLength;
          return sha256Hex(buf).then(function (hex) {
            indexStats.sha256 = hex;
            if (hex !== EXPECTED_INDEX_SHA256)
              throw new Error('index SHA256 mismatch: got ' + hex + ' expected ' + EXPECTED_INDEX_SHA256 + ' (损坏索引已拒绝使用)');
            var index = JSON.parse(new TextDecoder('utf-8').decode(buf));
            if (!index.records || index.records.length !== EXPECTED_TOTAL)
              throw new Error('index records ' + (index.records || []).length + ' != ' + EXPECTED_TOTAL);
            indexStats.status = 'verified'; indexStats.load_ms = Date.now() - t0;
            resolve(global.LexicalRetrieval.createRetriever(index));
          });
        }).catch(function (e) {
          indexStats.status = 'failed'; indexStats.load_ms = Date.now() - t0; indexStats.error = e.message;
          reject(e);
        });
      }
      if (global.LexicalRetrieval) { fetchIndex(); return; }
      var s = document.createElement('script');
      s.src = RETRIEVER_URL; s.onload = fetchIndex;
      s.onerror = function () { reject(new Error('retriever load failed')); };
      document.body.appendChild(s);
    });
    retrieverPromise.catch(function () { retrieverPromise = null; });
    return retrieverPromise;
  }

  function el(tag, text, css) {
    var e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (css) e.style.cssText = css;
    return e;
  }
  var INPUT_CSS = 'width:100%;box-sizing:border-box;padding:11px;border-radius:12px;background:var(--surface,#fbfdfe);color:var(--text,#14304a);border:1px solid var(--border,rgba(61,124,168,.35));margin:4px 0 10px';
  var LABEL_CSS = 'font-size:13px;color:var(--dim,#41617e)';

  function attach(panel, getKey) {
    if (panel.querySelector('#dLexBox')) return;
    var box = el('div', null, 'background:var(--surface,#fbfdfe);border:1px solid var(--border,rgba(61,124,168,.35));border-radius:16px;padding:14px;margin:16px 0');
    box.id = 'dLexBox'; box.style.maxWidth = '640px'; box.style.margin = '16px auto';
    panel.appendChild(box);
    box.appendChild(el('div', '📚 词级资料检索（25,150条 · 词汇/读音候选解释）', 'font-weight:700;font-size:16px;margin-bottom:6px'));
    box.appendChild(el('div',
      '数据：lexibank/beidasinitic、lexibank/liusinitic、SequenceComparison/houchinese（CC BY 4.0，保留署名）。' +
      '仅为词级匹配，不是整句翻译或语音识别；整句仍走上方原有翻译通道。无匹配时如实提示，不编造。IPA读音仅供展示参考，不参与语音合成；朗读只用设备系统声线（粤语须zh-HK声线，无声线时明示不可用、不以普通话代替）。' +
      '覆盖29个地点（市/县级调查点），无乡镇级数据；桂南平话（南宁等）无数据，桂林为桂北平话。',
      'color:var(--dim,#41617e);font-size:13px;line-height:1.6;margin-bottom:10px'));
    var status = el('div', '词级索引未加载（点“检索”或“翻译”时按需加载，不占首页流量）', 'color:var(--text,#14304a);font-size:13px;margin-bottom:10px');
    status.id = 'dLexStatus'; box.appendChild(status);

    function labelled(label, control) {
      box.appendChild(el('label', label, LABEL_CSS)); box.appendChild(control); return control;
    }
    var dialectSel = labelled('方言', el('select', null, INPUT_CSS)); dialectSel.id = 'dLexDialect';
    var regionSel = labelled('地区（地点）', el('select', null, INPUT_CSS)); regionSel.id = 'dLexRegion';
    var sourceSel = labelled('来源', el('select', null, INPUT_CSS)); sourceSel.id = 'dLexSource';
    [['', '全部方言']].concat(['官话','吴语','闽语','粤语','客家话','赣语','湘语','晋语','徽语','平话'].map(function (d) { return [d, d]; }))
      .forEach(function (o) { var op = el('option', o[1]); op.value = o[0]; dialectSel.appendChild(op); });
    var regions = ['北京','南京','合肥','哈尔滨','成都','扬州','昆明','沈阳','济南','荣成','西安','贵阳',
      '上海','杭州','温州','苏州','厦门','潮州','福州','广州','阳江','梅县','南昌','长沙','娄底','太原','绩溪','歙县','桂林'];
    [['', '全部地区']].concat(regions.map(function (r) { return [r, r]; }))
      .concat([['南宁', '南宁（桂南平话 · 无数据）'], ['横县', '横县（桂南平话 · 无数据）'], ['宾阳', '宾阳（桂南平话 · 无数据）']])
      .forEach(function (o) { var op = el('option', o[1]); op.value = o[0]; regionSel.appendChild(op); });
    [['', '全部来源'], ['beidasinitic', 'beidasinitic'], ['liusinitic', 'liusinitic'], ['houchinese', 'houchinese']]
      .forEach(function (o) { var op = el('option', o[1]); op.value = o[0]; sourceSel.appendChild(op); });

    var query = labelled('词汇 / 读音（IPA）/ 概念', el('input', null, INPUT_CSS));
    query.id = 'dLexQuery'; query.placeholder = '如：太阳 / 太陽 / sun / IPA读音';
    var btn = el('button', '检索词级资料', 'background:var(--accent,#1f6fae);color:#fff;border:0;border-radius:999px;padding:12px 22px;font-weight:700');
    btn.id = 'dLexGo'; box.appendChild(btn);
    var out = el('div', null, 'margin-top:12px;line-height:1.7;font-size:15px'); out.id = 'dLexOut'; box.appendChild(out);

    function render(res, note) {
      out.textContent = '';
      status.textContent = res.status === 'matched'
        ? '检索状态：matched · 共 ' + res.total + ' 条（显示前 ' + res.results.length + ' 条）' +
          (res.preferredRegion ? ' · 优先地区 ' + res.preferredRegion + (res.preferredHit ? ' 已排前' : ' 无该地点数据，未冒充') : '')
        : '检索状态：no_match · 无匹配（不编造方言词汇）';
      if (note) out.appendChild(el('div', note, 'color:var(--warm,#b45a24);font-size:13px;margin-bottom:8px'));
      res.results.forEach(function (r) {
        var line = (r.concept_zh || r.concept_en || '') + ' · ' + r.region_zh + '（' + r.dialect_zh + '）读音 ' +
          r.form_ipa + ' · 来源 ' + r.source + ' · ' + r.license;
        out.appendChild(el('div', line, 'border-bottom:1px solid var(--border,rgba(61,124,168,.35));padding:6px 0'));
      });
      out.appendChild(el('div', res.disclaimer + ' ' + res.attribution, 'color:var(--dim,#41617e);font-size:12px;margin-top:8px'));
    }

    btn.onclick = function () {
      var q = query.value.trim(); if (!q) { status.textContent = '请先输入词汇或读音'; return; }
      status.textContent = '正在加载并校验词级索引（SHA256）…';
      loadRetriever().then(function (R) {
        render(searchLexical(R, q, { dialect: dialectSel.value, region: regionSel.value, source: sourceSel.value }));
        status.textContent += ' · 索引 ' + indexStats.bytes + ' 字节 SHA256校验通过 ' + indexStats.load_ms + 'ms';
      }).catch(function (e) { status.textContent = '词级索引加载失败：' + e.message + '（整句翻译不受影响）'; });
    };

    /* Sync lexical dialect from the formal page selection (priority, not lock). */
    function syncFromPage() {
      var m = mapDialectKey(getKey());
      if (m.dialect) dialectSel.value = m.dialect;
      status.textContent = '已按上方所选方言优先检索' + (m.dialect ? '：' + m.dialect : '（未自动对应）') +
        (m.preferredRegion ? ' · 优先地点 ' + m.preferredRegion : '') + (m.note ? '。' + m.note : '');
    }
    syncFromPage();
    return { syncFromPage: syncFromPage, render: render, statusEl: status, outEl: out };
  }

  /* Called by dialect.js after sentence translation: appends auxiliary
     lexical candidates under the result; failure never breaks translation. */
  function showAuxiliary(panel, text, key) {
    var handle = panel.__lexHandle;
    if (!handle) return Promise.resolve(null);
    return loadRetriever().then(function (R) {
      var aux = auxiliary(R, text, key);
      var out = handle.outEl; out.textContent = '';
      handle.statusEl.textContent = aux.status === 'matched'
        ? '句中词级候选：' + aux.matched_concepts.join('、') + '（整句译文在上方，走原有通道）'
        : '句中无词级概念匹配（no_match，不编造；整句译文在上方）';
      if (aux.mapping.note) out.appendChild(el('div', aux.mapping.note, 'color:var(--warm,#b45a24);font-size:13px;margin-bottom:8px'));
      aux.candidates.forEach(function (c) {
        c.results.slice(0, 3).forEach(function (r) {
          out.appendChild(el('div',
            (r.concept_zh || r.concept_en) + ' · ' + r.region_zh + '（' + r.dialect_zh + '）读音 ' + r.form_ipa +
            ' · 来源 ' + r.source + ' · ' + r.license,
            'border-bottom:1px solid var(--border,rgba(61,124,168,.35));padding:6px 0'));
        });
      });
      return aux;
    }).catch(function (e) {
      handle.statusEl.textContent = '词级辅助加载失败：' + e.message + '（整句翻译不受影响）';
      return null;
    });
  }

  var api = { mapDialectKey: mapDialectKey, searchLexical: searchLexical, auxiliary: auxiliary,
    attach: attach, showAuxiliary: showAuxiliary, loadRetriever: loadRetriever, EXPECTED_TOTAL: EXPECTED_TOTAL,
    EXPECTED_INDEX_SHA256: EXPECTED_INDEX_SHA256, EXPECTED_INDEX_BYTES: EXPECTED_INDEX_BYTES, indexStats: indexStats };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.DialectLexical = api;
})(typeof window !== 'undefined' ? window : globalThis);
