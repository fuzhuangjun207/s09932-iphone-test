# S09.9.2 全国方言词级数据强校验与翻译页面检索接入报告
等待GPT独立审查，不宣布通过。未改正式gh-pages，未部署，未合并，未联系机构/个人，未招募，未发新邮件，未付费算力，未改现有翻译/Gemini拍照/OCR通道。
基线 s09-9-1-ingest-repro e37f958ce1f902092d3d026296baa9f72069a256
分支 s09-9-2-strong-validation-retrieval

## 一、强校验整改
- 新增 s09-9-1/scripts/expected.py：三源全部raw文件（forms/languages/parameters/LICENSE/README/metadata）字节数+SHA256、三份clean JSONL字节数+SHA256、行数18059/4302/2789、总25150、语言数18/19/15、异读键1675/371/580、精确重复键2，全部钉死。
- download_and_clean.py：复用本地raw前必须核对预期SHA256；不匹配打印MISMATCH并重新下载、再次校验；下载后仍不匹配硬失败（assert，非零退出），不静默复用损坏文件。生成clean后断言clean SHA256/字节数。
- validate.py：三份clean JSONL SHA256/字节数强制断言；raw/LICENSE/README/metadata/manifest/ATTRIBUTION对应关系校验（manifest文件集/字节/哈希/URL、LICENSE含Creative Commons Attribution 4.0、README含CC-BY-4.0、metadata license=CC-BY-4.0、ATTRIBUTION含仓库名与CC BY 4.0）；必需字段非空、逐地点计数与manifest一致、异读保留键数、精确重复键数硬assert，失败非零退出。
- 负向实测（logs/negative_tests.log）：副本中损坏liusinitic/forms.csv → 检出MISMATCH、重新下载、恢复钉死哈希7496caf7…；副本中损坏clean JSONL → validate断言失败exit=1。
- GitHub Actions：本轮实际尝试提交工作流被远端拒绝（OAuth令牌无workflow scope），工作流已移除，无Actions运行记录，不伪造。干净克隆复现日志 logs/clean_clone_repro.log（克隆HEAD b6cc86dd…，四命令exit=0，重建索引哈希与入仓一致，git status仅__pycache__）。

## 二、词级检索接入（独立模块，不覆盖现有翻译通道）
- s09-9-2/scripts/build_retrieval_index.js：clean JSONL join raw languages.csv（地区/方言区）与parameters.csv（Chinese_Gloss繁体经仓库opencc-t2cn.js转简体），生成 data/lexical_index.json 11726586字节 SHA256 5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e，25150条。houchinese无ChineseName/DialectGroup列，地区/方言用标注来源的curated_mapping_s09_9_2补齐，每条记录保留dialect_source字段区分。
- s09-9-2/lexical-retrieval.js（SHA256 bf6a00077d6cbd8f5cc6b5f7aeac1b35a213e0d0437681b290cba3721a296186）：按地区/方言/词条（中文繁简/英文概念）/读音（IPA去声调符号）/概念/来源检索；结果保留来源仓库、CC-BY-4.0许可、地区、方言、异读（同概念多条并列不覆盖）、original_id；matchUserInput从用户句中找已知概念作候选解释，整句仍走原翻译通道。明确标注词级匹配不是完整句子翻译/语音识别。
- s09-9-2/index.html 独立测试页：可观察检索状态（加载条数/方言覆盖/matched/no_match）、数据来源与CC BY署名说明、地区/方言/来源筛选。未部署，未接入正式站页面。
- 方言分布：官话10673 闽语3841 吴语2845 粤语2356 湘语1650 赣语1413 客家话1319 晋语435 徽语415 平话203（桂林桂北）。
- 独立测试集 tests/retrieval.test.js 16例（logs/retrieval_test_result.json）：接入前0/16，接入后16/16。含繁简（太阳/太陽）、地区（广州2条）、方言（晋/徽/平话各1条）、来源筛选、句中概念钩子（我想看太阳和月亮→太阳,月亮）。
- 失败/无法匹配如实记录：houchinese无Chinese_Gloss，中文查询「太阳」+source=houchinese 为no_match（英文sun可命中52条）；region=南宁 no_match（桂南平话仍0）；量子计算机、整句英文 no_match。

## 三、桂南平话专项（仍0）
本轮实际搜索2组：南宁/桂南平话词表数据集许可、Guinan Pinghua dataset GitHub/HuggingFace。
结果：ELAR Wucun Pinghua（南宁五村，约15h音频+5h视频，协商访问、无商业训练许可）；Internet Archive《南宁平话词典》扫描（出版物扫描，无开放许可）；Wiktionary南宁亭子字音（散列条目，非成套数据集）；Zenodo粤-平话声调数据集论文（底层语保数据受限）；汉字吧南宁华联同音字表994字（来源书目，无明确开放许可）。无明确许可、可实际下载的成套桂南平话数据，可训练仍0，未以桂北桂林203条冒充。

## 四、口径
词级25150条≠句级/音频训练数据。可训练文本正式0（8394句待确认、词级待判定），可训练音频0。未启动新训练，粤语LoRA待费用批准。未发现新增句级/音频A类。
