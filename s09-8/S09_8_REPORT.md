# S09.8 徽语、晋语、平话词级语料正式入库与实验报告
等待GPT独立审查，不宣布通过。基线 s09-6-validation-repro 2e6461915a9ab1d9bf0e3c51b96d94c1723db00c，保留S09.7证据(76115126c0d575597f26e5a15f223c10fa872eb7)。未改gh-pages(853ef7499a53b64f6c7134401d36a51ae410230e)，未部署合并，未联系/招募/发邮件，无云算力费用。

## 实际文件入库(s09-8/raw/ + clean/)
下载日期2026-12-14，原始URL raw.githubusercontent.com/{repo}/master/...
- lexibank/liusinitic CC-BY-4.0：forms.csv 567187B SHA256 7496caf7dd62373791d700c0eb05e154ed7f8d7f9c8a41fb5a9b060a07c70fca；languages.csv 2333B 4e796ba750c9e93e86c2398a8bc4199b6501888b181276ca2c46de13575ccec0；LICENSE(CC BY 4.0全文) 18652B
- SequenceComparison/houchinese CC-BY-4.0：forms.csv 381075B e87436fd1de60ff85faca41d833ca0f50ef570719507b02434717c2d27cc1f5a；languages.csv 1269B 54dcbfb9827e38c7892232b27d7f559ac0ad17cb6f3294dc963325d360ca9492；LICENSE 18652B
- cmu-llab/wikihan CC0-1.0：wikihan-ipa.tsv 1117700B d6f3917736b4f86db80d893d4f4a6047b9ea59581b53aef81dd1588afbf2c6c9；LICENSE 7048B
哈希与S09.7实测一致。署名：liusinitic/houchinese须CC BY署名原作者与来源(Liu2007/Hou2004)；WikiHan CC0。

## 清洗结果(clean/*.jsonl，脚本clean.py，原始与清洗两套保留)
按(汉字,IPA,Parameter_ID)去重，同字异读保留，不按汉字去重。空值0。
- 徽语绩溪 hui_jixi 223条/唯一词形218
- 徽语歙县 hui_shexian 192/189（与绩溪分开）
- 晋语太原(liu) 234/232；太原(hou) 201/198（两源分开）
- 晋语WikiHan字音 1392条/唯一字1366（原始Jin非占位1409行，精确重复17条去除；1410为含表头计数，差异查明。单字读音非词汇/句子）
- 平话桂北桂林 203/200（不冒充桂南；桂南ELAR仍许可BLOCKED未取得）
合计词级/字音级2445条。均为词级，非对话句子。

## 词级实验(qc_experiment.json)
- liusinitic三地(绩溪/太原/桂林)共同Parameter_ID 203个，可做同概念跨地区读音对照。
- 太原两源Parameter_ID体系不同(共同仅1)，改按词形对照：共同词形13，IPA完全一致4(差异源于调查年代/记音体系，保留不合并)。
- 确定性80/20划分汉字->IPA查表检索：各集test命中0（词形基本不重叠，查表不能泛化），如实报告，不宣称具备对话识别/翻译能力。价值在词汇查询与读音对照库。

## 全国其他方言并行
本轮未新增其他方言入库；覆盖口径不变：粤语8394句待确认、客家词级、吴赣湘闽官话候选、徽晋平话词级新增。统计：候选52/授权文本候选5/可训练文本正式0(词级2445待GPT判定计入)/可训练音频0。
## 下一步
审查确认词级计入口径后做词汇-发音检索小实验；继续官话八片/闽语与桂南平话开放源搜索。
