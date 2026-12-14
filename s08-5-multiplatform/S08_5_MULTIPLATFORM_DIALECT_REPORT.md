# S08.5 多平台公开方言数据发现与交叉验证报告

等待 GPT 独立审查，不宣布通过。未联系机构/个人，未招募，未发新邮件，未绕登录/验证码/付费墙，未下载平台音视频，未改正式 gh-pages，未部署合并，未训练。

基线：候选52 / 授权文本候选5 / 取得音频0 / 可训练音频0 / 可训练文本0（口径不变，本轮新增候选登记不计语料）。

## 实际执行搜索（2026-12-14）
1. 抖音粤语教学：公开索引找到合集，词例 边=哪、嘢=东西、冇=没有、咩=什么、畀=给、唔=不。来源 https://www.douyin.com/video/7693215816896401018 等。公开可访问≠可下载/训练，创作者版权，无训练授权，仅作词汇线索登记，不提取音频。
2. 快手南昌/长沙：公开索引未返回可核快手视频直链，多为二手文章；站内搜索此前登录 BLOCKED。本轮快手有效候选0，不伪造。
3. B站赣湘：公开索引多为二手教程文章，未取得可核B站视频条目与字幕授权；长沙话声调视频线索见 Language Log。无训练授权，不下载。
4. GitHub专项（查许可证/数据文件，非只仓库名）：
   - cmu-llab/wikihan https://github.com/cmu-llab/wikihan ：67943条，粤16727/客3269/吴2877，CC许可证（具体版本待逐文件核），文本读音数据，可作词汇/读音训练候选，未下载入库。
   - rayyamhk/Cantonese.md https://github.com/rayyamhk/Cantonese.md ：代码MIT，数据CC0，读音表CC BY 4.0，文本候选，未入库。
   - rime方言输入法：粤CC-BY-4.0、吴/客GPL-3.0，词库候选，GPL不进商业集。
5. Hugging Face：
   - WenetSpeech-Yue 21800h声称，CC BY-NC-4.0非商用，商业BLOCKED。
   - HKCanCor CC BY 4.0，10801句约23万词，仅文本无完整音频。
   - MagicData粤语TTS-Lite 10分钟54句，CC BY-NC-ND，非商用排除（HF标签apache与README冲突，按严口径）。
   - AlienKevin/cantone 34489条合成音节（Amazon/Apple/Google/Microsoft TTS生成），MIT标注但为机器生成且权利链存疑，排除真实语料。
   - chessy795/yue-slang-lexicon CC BY 4.0，13338条港式俚语词表，文本候选。
6. Zenodo：HK Content Corpus https://zenodo.org/records/16882352 ，CC BY，10.1GB港式粤语/繁中文本，来源含新闻论坛爬取，底层权利链待核，未下载； intended use含训练但不等于底层授权全清。

## 跨平台交叉比对（词例，证据强度）
- 唔/冇/咩/嘢/畀/边：抖音教学合集与HKCanCor/粤语词典常识一致，证据中（平台标题+授权文本候选），待授权文本入库逐条对齐后升级。
- 南昌恰饭/搞么斯：二手文章单源，证据弱，待核验，不作标准答案。
- 长沙话声调：学术博客+视频线索，证据弱-中，无转写授权。
矛盾项：MagicData许可标签冲突、cantone合成冒充真实风险，均标记待核验/排除。

## 音频处理
合法取得音频0，未做ASR，未提取平台音频。真实音频/字幕/人工转写/AI转写四类均0入库。

## 覆盖统计
粤语线索最集中（文本授权候选新增wikihan/Cantonese.md/yue-slang/HKContent），赣湘仅弱线索，吴客有读音词库候选，徽晋平话本轮0新增。全国覆盖未达成，不冒充。

## 训练路线区分
词汇文本候选：wikihan、HKCanCor、Cantonese.md、yue-slang（均未入库质检，可训练仍0）；语音训练音频0；翻译释义候选同文本类；仅测试：FLEURS yue。
下一步需批准：小样本下载上述CC文本核哈希/去重/署名入库；平台视频只作线索不下载训练；等Mozilla回复。
