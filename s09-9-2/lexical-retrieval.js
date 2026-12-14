/* S09.9.2 dialect lexical retrieval module (independent; does not replace
   the existing translation channel, Gemini vision or OCR).
   Works in browser (window.LexicalRetrieval) and Node (module.exports).
   Word-level matches only: results are candidate lexical explanations with
   source/license/region/variant readings, NOT sentence translation or ASR. */
(function (global) {
  'use strict';
  var TONES = /[⁰¹²³⁴⁵⁶⁷⁸⁹⁻₋₀₁₂₃₄₅₆₇₈₉]/g;
  function norm(s) { return String(s == null ? '' : s).toLowerCase().replace(/\s+/g, ''); }
  function normIpa(s) { return norm(s).replace(TONES, '').replace(/[+*\/]/g, ''); }

  function createRetriever(index) {
    var records = index.records || [];
    var meta = index.meta || {};
    function passes(r, f) {
      if (f.region && !(r.region_zh === f.region || r.region_id === f.region || r.region_en === f.region)) return false;
      if (f.dialect && !(r.dialect_zh === f.dialect || r.dialect_en === f.dialect)) return false;
      if (f.source && r.source !== f.source) return false;
      return true;
    }
    function score(r, q, qIpa) {
      var s = 0;
      if (q && (norm(r.concept_zh) === q || norm(r.concept_zh_trad) === q || norm(r.concept_en) === q)) s = Math.max(s, 100);
      if (qIpa && normIpa(r.form_ipa) === qIpa) s = Math.max(s, 90);
      if (q && q.length >= 1 && (norm(r.concept_zh).indexOf(q) >= 0 || norm(r.concept_zh_trad).indexOf(q) >= 0 || norm(r.concept_en).indexOf(q) >= 0)) s = Math.max(s, 60);
      if (qIpa && qIpa.length >= 2 && normIpa(r.form_ipa).indexOf(qIpa) >= 0) s = Math.max(s, 50);
      if (q && (norm(r.region_zh) === q || norm(r.dialect_zh) === q || norm(r.region_en) === q || norm(r.dialect_en) === q)) s = Math.max(s, 30);
      return s;
    }
    function search(query, filters) {
      filters = filters || {};
      var limit = filters.limit || 20;
      var q = norm(query), qIpa = normIpa(query);
      var hits = [];
      for (var i = 0; i < records.length; i++) {
        var r = records[i];
        if (!passes(r, filters)) continue;
        var s = q ? score(r, q, qIpa) : 1;
        if (s > 0) hits.push({ score: s, record: r });
      }
      hits.sort(function (a, b) { return b.score - a.score; });
      var sources = {};
      hits.forEach(function (h) { sources[h.record.source] = true; });
      return {
        status: hits.length ? 'matched' : 'no_match',
        query: query, filters: filters, total: hits.length,
        results: hits.slice(0, limit).map(function (h) {
          var r = h.record;
          return { score: h.score, concept_zh: r.concept_zh, concept_en: r.concept_en,
            form_ipa: r.form_ipa, segments: r.segments, region_zh: r.region_zh,
            dialect_zh: r.dialect_zh, source: r.source, repo: r.repo, license: r.license,
            original_id: r.original_id };
        }),
        sources_used: Object.keys(sources).sort(),
        disclaimer: '词级资料匹配结果，仅作词汇/读音候选解释，不是完整句子翻译或语音识别。',
        attribution: meta.attribution || '',
      };
    }
    /* Translation-enhancement hook: find known lexical concepts inside a
       user sentence and return candidate explanations. The sentence itself
       still goes through the existing translation channel unchanged. */
    function matchUserInput(text, filters) {
      filters = filters || {};
      var concepts = {};
      records.forEach(function (r) {
        if (r.concept_zh && r.concept_zh.length >= 2 && text.indexOf(r.concept_zh) >= 0) concepts[r.concept_zh] = true;
      });
      var found = Object.keys(concepts).sort(function (a, b) { return b.length - a.length; });
      return {
        status: found.length ? 'matched' : 'no_match',
        matched_concepts: found,
        candidates: found.map(function (c) { return search(c, filters); }),
        disclaimer: '仅为句中词级候选解释，整句翻译仍走原有翻译通道。',
      };
    }
    function facets() {
      var regions = {}, dialects = {}, sources = {};
      records.forEach(function (r) {
        regions[r.region_zh] = (regions[r.region_zh] || 0) + 1;
        dialects[r.dialect_zh] = (dialects[r.dialect_zh] || 0) + 1;
        sources[r.source] = (sources[r.source] || 0) + 1;
      });
      return { total: records.length, regions: regions, dialects: dialects, sources: sources, meta: meta };
    }
    return { search: search, matchUserInput: matchUserInput, facets: facets };
  }
  var api = { createRetriever: createRetriever };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.LexicalRetrieval = api;
})(typeof window !== 'undefined' ? window : globalThis);
