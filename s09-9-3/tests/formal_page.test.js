#!/usr/bin/env node
/* S09.9.3 formal-page integration test: 10 dialect groups x 6 case types.
   Lexical accuracy and sentence-channel results are counted separately.
   Before integration the formal page had no lexical module (0 lexical hits). */
'use strict';
const fs = require('fs'); const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const index = JSON.parse(fs.readFileSync(path.join(ROOT, 's09-9-2/data/lexical_index.json'), 'utf8'));
const { createRetriever } = require(path.join(ROOT, 's09-9-2/lexical-retrieval.js'));
const Lex = require(path.join(ROOT, 's09-9-3/dialect-lexical.js'));
const R = createRetriever(index);

// formal page sentence channel (dialect.js convert) with browser stubs
global.window = global;
global.document = { readyState: 'complete', addEventListener() {}, querySelectorAll() { return []; },
  getElementById() { return null; }, createElement() { return { style: {} }; } };
global.setInterval = () => {}; global.setTimeout = () => {};
require(path.join(ROOT, 'dialect.js'));
const convert = global.DialectTranslate.convert;

// dialect, representative locality, formal-page key (null = no existing key), sentence sample+expected substring
const GROUPS = [
  ['官话', '北京', 'beijing', '谢谢', null],
  ['吴语', '苏州', 'shanghai', '谢谢', null],
  ['闽语', '厦门', 'minnan', '谢谢', null],
  ['粤语', '广州', 'cantonese', '谢谢', '唔该'],
  ['客家话', '梅县', 'hakka', '谢谢', null],
  ['赣语', '南昌', 'jiangxi', '谢谢', null],
  ['湘语', '长沙', 'hunan', '谢谢', null],
  ['晋语', '太原', 'shanxi', '谢谢', null],
  ['徽语', '绩溪', null, null, null],       // no formal-page key yet: lexical only, labelled
  ['平话', '桂林', null, null, null],       // 桂北平话 only; 桂南=0
];
const rows = []; let lexPass = 0, lexTotal = 0, sentPass = 0, sentTotal = 0;
function check(group, type, ok, detail) {
  rows.push({ dialect: group, type, ok: !!ok, detail });
  console.log((ok ? 'PASS' : 'FAIL'), group, type, detail);
  if (type === 'sentence') { sentTotal++; if (ok) sentPass++; }
  else { lexTotal++; if (ok) lexPass++; }
}
for (const [dialect, region, key, sample, expectSub] of GROUPS) {
  // 1 vocab retrieval under dialect filter
  let r = Lex.searchLexical(R, '太阳', { dialect });
  check(dialect, 'vocab', r.status === 'matched' && r.results.every(x => x.dialect_zh === dialect),
    `太阳 total=${r.total} top=${r.results[0] ? r.results[0].region_zh + '/' + r.results[0].form_ipa : '-'}`);
  // 2 region filter (hard filter, exact locality)
  r = Lex.searchLexical(R, '太阳', { dialect, region });
  check(dialect, 'region', r.status === 'matched' && r.results.every(x => x.region_zh === region),
    `${region} total=${r.total}`);
  // 3 pronunciation display + source/license present
  r = Lex.searchLexical(R, '月亮', { dialect, region });
  check(dialect, 'pronunciation', r.results.length > 0 && r.results.every(x => x.form_ipa && x.source && x.license === 'CC-BY-4.0'),
    r.results[0] ? `月亮 ${r.results[0].region_zh} IPA=${r.results[0].form_ipa} src=${r.results[0].source}` : 'no result');
  // 4 short sentence: auxiliary concepts + original sentence channel unchanged
  const aux = Lex.auxiliary(R, '我想看太阳和月亮', key || '__none__');
  let sentOk = aux.matched_concepts.includes('太阳') && /整句/.test(aux.disclaimer);
  let sentDetail = `aux=${aux.matched_concepts.join(',')}`;
  if (key && sample) {
    const c = convert(sample, key, 'toDialect');
    sentDetail += ` convert(${sample})=${c.text} hit=${c.hit}`;
    sentOk = sentOk && c.text.length > 0 && (!expectSub || c.text.includes(expectSub));
  } else {
    sentDetail += ' 无正式页方言键：仅词级辅助，整句走原普通话/英文通道，不冒充方言整句翻译';
  }
  check(dialect, 'sentence', sentOk, sentDetail);
  // 5 no match must be honest
  r = Lex.searchLexical(R, '量子计算机', { dialect });
  check(dialect, 'no_match', r.status === 'no_match' && r.total === 0, `total=${r.total}`);
  // 6 wrong region/dialect combination must not fabricate
  const wrongRegion = dialect === '平话' ? '南宁' : '广州';
  const wrongDialect = dialect === '粤语' ? '晋语' : dialect;
  r = Lex.searchLexical(R, '太阳', { dialect: wrongDialect, region: wrongRegion });
  check(dialect, 'wrong_selection', r.status === 'no_match' && r.total === 0,
    `${wrongDialect}+${wrongRegion} total=${r.total}` + (dialect === '平话' ? '（桂南南宁无数据，未以桂林冒充）' : ''));
}
// preferred-region ranking: cantonese key prioritises 广州 within 粤语
const pref = Lex.searchLexical(R, '太阳', { dialect: '粤语', preferredRegion: '广州' });
const prefOk = pref.results[0] && pref.results[0].region_zh === '广州' && pref.preferredHit === true;
console.log((prefOk ? 'PASS' : 'FAIL'), 'preferred-region 广州 first', pref.results.map(x => x.region_zh).join(','));
// mapping honesty: anhui/guangxi not auto-mapped; yushan preferred absent labelled
const mapOk = Lex.mapDialectKey('anhui').dialect === '' && Lex.mapDialectKey('guangxi').dialect === '' &&
  /不冒充玉山/.test(Lex.mapDialectKey('yushan').note);
console.log((mapOk ? 'PASS' : 'FAIL'), 'mapping honesty anhui/guangxi/yushan');

const result = {
  total_records: index.records.length,
  lexical: { passed: lexPass, total: lexTotal, accuracy_after: lexPass / lexTotal, accuracy_before: 0,
    note: '接入前正式方言页无词级检索（0命中）；词级准确率仅指本测试集检索/筛选/读音/无匹配/错误选择' },
  sentence_channel: { passed: sentPass, total: sentTotal,
    note: '整句仍走 dialect.js convert/translateAPI 原通道；本项只验辅助概念命中+原通道未破坏，不代表方言整句翻译准确率（无金标，未评估）' },
  preferred_region_ok: prefOk, mapping_honesty_ok: mapOk, cases: rows,
  failures: rows.filter(x => !x.ok),
};
fs.mkdirSync(path.join(ROOT, 's09-9-3/logs'), { recursive: true });
fs.writeFileSync(path.join(ROOT, 's09-9-3/logs/formal_page_test_result.json'), JSON.stringify(result, null, 2));
console.log(`lexical ${lexPass}/${lexTotal} sentence-channel ${sentPass}/${sentTotal}`);
if (lexPass !== lexTotal || sentPass !== sentTotal || !prefOk || !mapOk) process.exit(1);
console.log('FORMAL PAGE TEST PASS');
