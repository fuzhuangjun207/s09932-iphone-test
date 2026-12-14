#!/usr/bin/env node
/* Build s09-9-2/data/lexical_index.json from s09-9-1 clean JSONL joined with
   raw languages.csv (region/dialect) and parameters.csv (Chinese gloss).
   Repo-relative: node s09-9-2/scripts/build_retrieval_index.js
   Word-level lexical data only; not sentence translation / ASR data. */
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const ROOT = path.resolve(__dirname, '..', '..');
const OpenCC = require(path.join(ROOT, 'opencc-t2cn.js'));
const t2s = OpenCC.Converter({ from: 'tw', to: 'cn' });

function parseCsv(text) {
  const rows = []; let row = [], cur = '', q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"' && text[i + 1] === '"') { cur += '"'; i++; }
      else if (c === '"') q = false;
      else cur += c;
    } else if (c === '"') q = true;
    else if (c === ',') { row.push(cur); cur = ''; }
    else if (c === '\n') { row.push(cur.replace(/\r$/, '')); rows.push(row); row = []; cur = ''; }
    else cur += c;
  }
  if (cur !== '' || row.length) { row.push(cur); rows.push(row); }
  const head = rows[0];
  return rows.slice(1).filter(r => r.length > 1).map(r => Object.fromEntries(head.map((h, i) => [h, r[i] || ''])));
}
const sha = b => crypto.createHash('sha256').update(b).digest('hex');
// houchinese languages.csv has no ChineseName/DialectGroup columns; curated
// mapping below is labelled as such in every record (dialect_source field).
const CURATED = {
  Beijing: ['北京', 'Mandarin'], Changsha: ['长沙', 'Xiang'], Chengdu: ['成都', 'Mandarin'],
  Guangzhou: ['广州', 'Yue'], Guixian: ['贵阳', 'Mandarin'], Hangzhou: ['杭州', 'Wu'],
  Hefei: ['合肥', 'Mandarin'], Jinan: ['济南', 'Mandarin'], Kunming: ['昆明', 'Mandarin'],
  Meixian: ['梅县', 'Hakka'], Nanchang: ['南昌', 'Gan'], Shanghai: ['上海', 'Wu'],
  Shexian: ['歙县', 'Hui'], Taiyuan: ['太原', 'Jin'], Xiamen: ['厦门', 'Min'],
};
const DIALECT_ZH = { Mandarin: '官话', Yue: '粤语', Wu: '吴语', Gan: '赣语', Xiang: '湘语',
  Min: '闽语', Hakka: '客家话', Hui: '徽语', Jin: '晋语', Pinghua: '平话' };
const SOURCES = ['beidasinitic', 'liusinitic', 'houchinese'];
const records = []; const metaSources = {};
for (const src of SOURCES) {
  const base = path.join(ROOT, 's09-9-1');
  const langs = Object.fromEntries(parseCsv(fs.readFileSync(path.join(base, 'raw', src, 'languages.csv'), 'utf8')).map(r => [r.ID, r]));
  const params = Object.fromEntries(parseCsv(fs.readFileSync(path.join(base, 'raw', src, 'parameters.csv'), 'utf8')).map(r => [r.ID, r]));
  const cleanBuf = fs.readFileSync(path.join(base, 'clean', src + '.jsonl'));
  const lines = cleanBuf.toString('utf8').trim().split('\n');
  metaSources[src] = { rows: lines.length, clean_sha256: sha(cleanBuf), license: 'CC-BY-4.0' };
  for (const line of lines) {
    const r = JSON.parse(line);
    const lang = langs[r.language_id] || {};
    const curated = CURATED[r.language_id] || [];
    const regionZh = t2s(lang.ChineseName || curated[0] || r.language_name || '');
    const dialect = lang.DialectGroup || curated[1] || '';
    const conceptZhTrad = (params[r.parameter_id] || {}).Chinese_Gloss || '';
    records.push({
      source: src, repo: r.repo, license: r.license, record_type: r.record_type,
      region_id: r.language_id, region_en: r.language_name, region_zh: regionZh,
      dialect_en: dialect, dialect_zh: DIALECT_ZH[dialect] || dialect,
      dialect_source: lang.DialectGroup ? 'raw_languages_csv' : 'curated_mapping_s09_9_2',
      parameter_id: r.parameter_id, concept_en: r.concept,
      concept_zh_trad: conceptZhTrad, concept_zh: conceptZhTrad ? t2s(conceptZhTrad) : '',
      form_ipa: r.form, segments: r.segments, original_id: r.original_id,
    });
  }
  console.log(src, lines.length);
}
if (records.length !== 25150) throw new Error('total ' + records.length + ' != 25150');
const index = {
  meta: {
    generated: '2026-12-14', total: records.length, sources: metaSources,
    record_type: 'lexical_word_level',
    note: '词级资料匹配（词汇/读音/概念），不是完整句子翻译，也不是语音识别结果。',
    attribution: 'lexibank/beidasinitic, lexibank/liusinitic, SequenceComparison/houchinese — CC BY 4.0',
  },
  records,
};
const out = path.join(ROOT, 's09-9-2', 'data', 'lexical_index.json');
fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, JSON.stringify(index));
const buf = fs.readFileSync(out);
console.log('index', out, buf.length, 'bytes sha256', sha(buf), 'records', records.length);
