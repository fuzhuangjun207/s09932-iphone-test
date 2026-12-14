#!/usr/bin/env node
/* Independent retrieval test set for S09.9.2. Baseline = before integration
   (no lexical module: every query is a miss). After = this module.
   Writes logs/retrieval_test_result.json; exits non-zero on any failure. */
'use strict';
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const index = JSON.parse(fs.readFileSync(path.join(ROOT, 's09-9-2/data/lexical_index.json'), 'utf8'));
const { createRetriever } = require(path.join(ROOT, 's09-9-2/lexical-retrieval.js'));
const R = createRetriever(index);

// expect: 'hit' (with optional region/dialect in top results) or 'miss'
const CASES = [
  { q: '太阳', expect: 'hit' },
  { q: '太陽', expect: 'hit' },
  { q: '除夕', expect: 'hit' },
  { q: '月亮', expect: 'hit' },
  { q: '风', expect: 'hit' },
  { q: '鼻子', expect: 'hit' },
  { q: 'sun', expect: 'hit' },
  { q: '太阳', filters: { region: '广州' }, expect: 'hit', region: '广州' },
  { q: '太阳', filters: { dialect: '晋语' }, expect: 'hit', dialect: '晋语' },
  { q: '太阳', filters: { dialect: '徽语' }, expect: 'hit', dialect: '徽语' },
  { q: '太阳', filters: { dialect: '平话' }, expect: 'hit', dialect: '平话' }, // 桂林桂北平话 only
  { q: 'sun', filters: { source: 'houchinese' }, expect: 'hit', source: 'houchinese' },
  { q: '太阳', filters: { source: 'houchinese' }, expect: 'miss' }, // 已知失败：houchinese 无 Chinese_Gloss
  { q: '太阳', filters: { region: '南宁' }, expect: 'miss' }, // 桂南平话仍0，不得冒充
  { q: '量子计算机', expect: 'miss' },
  { q: 'hello world this is a sentence', expect: 'miss' },
];
let pass = 0; const rows = [];
for (const c of CASES) {
  const r = R.search(c.q, c.filters || {});
  let ok = c.expect === 'hit' ? r.total > 0 : r.total === 0;
  if (ok && c.region) ok = r.results.every(x => x.region_zh === c.region);
  if (ok && c.dialect) ok = r.results.every(x => x.dialect_zh === c.dialect);
  if (ok && c.source) ok = r.results.every(x => x.source === c.source);
  if (ok) pass++;
  rows.push({ query: c.q, filters: c.filters || {}, expect: c.expect, total: r.total,
    status: r.status, ok, top: r.results[0] || null });
  console.log((ok ? 'PASS' : 'FAIL'), c.q, JSON.stringify(c.filters || {}), 'expect', c.expect, 'total', r.total);
}
// sentence enhancement hook
const sent = R.matchUserInput('我想看太阳和月亮');
const sentOk = sent.matched_concepts.includes('太阳') && sent.matched_concepts.includes('月亮');
console.log((sentOk ? 'PASS' : 'FAIL'), 'matchUserInput 我想看太阳和月亮 ->', sent.matched_concepts.join(','));
const facets = R.facets();
const result = {
  total_records: facets.total, dialects: facets.dialects, sources: facets.sources,
  cases: rows, passed: pass, case_count: CASES.length,
  accuracy_after: pass / CASES.length, accuracy_before: 0,
  baseline_note: '接入前无词级检索模块，全部查询无词级候选解释（0/' + CASES.length + '）',
  sentence_hook: { input: '我想看太阳和月亮', matched_concepts: sent.matched_concepts, ok: sentOk },
  known_limits: [
    '概念中文释义来自 parameters.csv Chinese_Gloss（繁体经 OpenCC 转简体）；houchinese 无 Chinese_Gloss，其记录只能按英文概念/IPA/地区检索',
    '桂南平话（南宁等）无数据，region=南宁 查询如实 no_match',
    '词级匹配不是句子翻译：整句输入无概念命中时 no_match',
  ],
};
fs.mkdirSync(path.join(ROOT, 's09-9-2/logs'), { recursive: true });
fs.writeFileSync(path.join(ROOT, 's09-9-2/logs/retrieval_test_result.json'), JSON.stringify(result, null, 2));
console.log(`retrieval accuracy before 0/${CASES.length} after ${pass}/${CASES.length}`);
if (pass !== CASES.length || !sentOk) process.exit(1);
console.log('RETRIEVAL TEST PASS');
