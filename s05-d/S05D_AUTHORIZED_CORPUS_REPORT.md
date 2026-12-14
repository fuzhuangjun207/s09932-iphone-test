# S05-D 全国方言授权语料报告（2026-12-14）

等待GPT独立审查,不宣布通过。不改gh-pages/v79/冻结分支,未合并部署,未下载训练音视频,未索取凭据。

## S05-C验收准备
- 分支 s05-c-verification,完整SHA f127794e378d1f405afdd82226c8b0371180e5db,父 d0256001b8f1024e693d117ec3f7ceb3ec4a4e5e
- 文件 s05-c/S05C_VERIFICATION_REPORT.md、s05-c/verification_2026-12-14.json(39条逐条记录)
- 统计严格分开:候选39 / HTTP200可访问31 / 许可核实1 / 授权登记1(文本) / 已核验真实0 / 可训练0 / 真实点0

## 首条授权文本逐项
- CLDF《现代汉语方言核心词·特征词集》Liu/Wang/Bai 2007,CLDF版 Lexibank liusinitic,Zenodo DOI 10.5281/zenodo.13254682(v1.4),GitHub lexibank/liusinitic
- 内容:约19城市203义项核心词词表+IPA读音(搜索证据),非自然句子/对话,非音频
- 地区/类别:全国多点词表,含晋语太原/湘语娄底/徽语绩溪等条目示例;具体点位以数据集languages表为准,未逐点核验故真实点仍0
- 授权:CC BY-4.0,署名后可复制/改编/商用/再分发;CC BY不禁止机器学习训练与微调(须署名、标改动)。文本授权不等于音频授权。
- 真实性:2007年出版调查词表数字化,非AI生成;但为词表非表达语料,可能含调查转写规范化,不能当自然口语。
- 为何可训练仍0:未实际下载入库、未做字段/去重/质量评分、未建署名与撤回记录、词表与目标任务(识别/翻译句子)不匹配。授权≠已入库可训练。

## S05-D新增授权搜索(真实执行4组)
|#|资源|方言|类型|授权|训练/商用|结论|
|---|---|---|---|---|---|---|
|40|HKCanCor 香港粤语语料 HF nanyang-technological-university-singapore/hkcancor|粤语香港|转写对话10801句约23万词|CC BY-4.0|允许,须署名|新增授权文本候选,待入库质检|
|41|Tatoeba 句子库 tatoeba.org/en/downloads|粤语等|句子+译文|CC BY 2.0 FR,部分CC0;音频逐条许可|文本允许须署名;音频逐条核|新增授权文本候选,逐句许可登记|
|42|Common Voice yue/zh-HK/zh-TW|粤语等|朗读语音+文本|数据CC0-1.0;MDC平台禁再托管/禁识别说话人,需账号|CC0允许训练商用;不得镜像再分发数据集|授权音频候选,走官方渠道,未下载|
|43|HK Content Corpus Zenodo/HF SolarisCipher/hk_content_corpus|港式粤语文本|爬取文本8源|页面称CC BY,源站权利链待核|待核|候选,不计授权|
|44|粤语维基文本 hon9kon9ize/yue-wiki-pl-bert|粤语|维基文本176177行|CC BY-SA(推定)|允许须署名相同方式共享|候选,许可字段待实查|
|45|Cantonese-Mandarin translations botisan-ai|粤-普平行|机器翻译平行句|CC BY-NC-SA|非商用;机翻非真实表达|排除真实语料,仅参考|
|46|g2p-Cantonese-aggregate|粤语|68500词+注音|继承CC-BY等混合|逐源待核|候选不计授权|

## 分库与治理设计
- 文本库/音频库分开,授权字段分开:license_id,license_version,attribution,ml_training,finetune,commercial,redistribute,source_url,doi,accessed_at,revocation_status
- 训练集隔离:仅 rights_status=approved 且 quality_status=passed 入 train;撤回时按 source_id 隔离并记录受影响模型版本
- 质量评分:来源可信度/母语证据/地区明确度/转写完整度/重复率/AI生成嫌疑,低于阈值不入训练
- 去重:文本规范化哈希+近重复;音频指纹(获授权下载后)

## 统计更新
候选46(39+7) / 明确授权文本登记候选3(CLDF/HKCanCor/Tatoeba文本) / 授权音频候选1(Common Voice CC0,未取得) / 已核验真实0 / 可训练0 / 真实点0。徽语/赣语/湘语等授权语料仍缺,粤语最集中,不能冒充全国覆盖。

## 下一步
1 HKCanCor/Tatoeba粤语子集许可原文登记后小样本入库质检;2 Common Voice官方账号渠道(需用户本人注册时再报);3 赣湘吴客闽定向找CC授权文本;4 CLDF词表署名入库作词表层不作句子训练。
A方言继续 B直播不受影响 C现有冻结。
