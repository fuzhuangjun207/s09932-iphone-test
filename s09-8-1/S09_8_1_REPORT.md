# S09.8.1 复现整改与2445条词级语料验收报告
等待GPT独立审查，不宣布通过。基线 s09-8-lexical-ingest 11279a99b07644c31eea731d75db5c46b99f366a。未改gh-pages(853ef7499a53b64f6c7134401d36a51ae410230e)，未部署合并，未联系/招募/发邮件，无云算力费用。

## 整改
- clean.py 改仓库相对路径(脚本目录定位 raw/clean)，删除固定/tmp路径；干净克隆(深度1检出基线)实跑退出码0，日志 run_log.txt。
- WikiHan晋语字音 place 改标「未标注具体地区(WikiHan Jin列)」，不虚构地区；因此 jin_wikihan_chars.jsonl 哈希由 6686062254443ee6b9d495d7c42c3e2b28d9da05e8076fda2739a4e8cd490572 变为 eb00d91ff67e260299c66ebba509bdd5c6464357ad1a0b619d1f9d5757689bf1，行数内容不变。
- 其余5个clean文件重跑哈希与基线逐一相同：hui_jixi 5dc61eb47b97fd97e070d93ad187547f0af790f1e68e99186a00a98994115e7b；hui_shexian 4e8c1ead069821195445c43003f55cf60d29eff424f7bc69fbc9edcca816c8f1；jin_taiyuan_hou 21cc0ba3be2949d855924c4a727f466d7d4d82ee01c81da649ed747d6d88e562；jin_taiyuan_liu 05421bae21ed2dca576b4e79be9c51d494862975176934c6286c3b01a48a1c82；pinghua_guilin_guibei 6d15e9079f436a6afb05c682e2a7b763f1fd7bede38a3bfef26bb44f848a4f00。
- qc_experiment.json 因新增多值明细哈希更新为 58adcdc93d76e7b9cf0ffaa3a6bb1b35b2a8f9874d4790481d05e59c910db31a。

## 多值对照修复(不再字典覆盖)
by_param/by_text 改多值列表。同Parameter_ID多词形数：绩溪19、太原liu25、桂林0、歙县44、太原hou47、WikiHan0，全部保留。
- liusinitic三地共同Parameter_ID 203个复核一致，逐条明细在 qc_experiment.json 的 liusinitic_common_detail。
- 太原两源Parameter_ID体系不同，共同ID仅1；按词形对照共同词形13，IPA完全一致4(二/你/四/我)，明细 taiyuan_detail。与S09.8报告口径一致，此前脚本实验字段曾误记为共同ID口径，现已分开标注。

## 自动化校验(validate.py，退出码0，validation_result.json/validate_log.txt)
许可证文件3个齐全；逐行字段(text/ipa/dialect/place/source/license)空值0；重复记录0。
行数/唯一记录/同字异读文本数：绩溪223/223/5，歙县192/192/3，太原liu234/234/2，太原hou201/201/3，WikiHan1392/1392/26，桂北平话203/203/3。合计2445条词级/字音级，非自然对话语料，不计对话训练量；可用于词汇查询/读音对照/检索实验，未宣称语音识别/对话翻译/微调完成。可训练文本正式口径仍0(词级待判定)，可训练音频0。

## 其他方言继续搜索(本轮1组)
桂南平话/闽语/官话开放许可搜索：MinSpeech闽南2237h未标注+1778h标注(论文口径，许可待核未下载)；WenetSpeech-Min约10000h声称(权利链待核)；密歇根中国音系库CC BY-NC-SA非商用排除；yubao_sites语保元数据待核。无新增A类入库，桂南平话仍0。
