# S05–S08.5 公开数据发现专项审计

日期：2026-12-14。边界：只合法公开源自动搜索/获取；不联系机构/个人、不招募、不发新邮件（Mozilla 已批准邮件等待回复）、不绕登录/验证码/付费墙。不改 gh-pages、不部署、不合并。等待 GPT 独立审查，不宣布通过。

## 结论先行
当前主要是**商业训练许可不足 + 唯一 CC0 大源官方入口失效**，不是公开数据源不存在，也不是下载/解析能力缺陷。
- 粤语公开音频其实很多（WenetSpeech-Yue 21,800h 声称、Common Voice 307.44h 公布、FLEURS、HKCanCor 文本等），但大库多为 CC BY-NC 非商用或付费/签协议。
- 唯一明确 CC0 可商用训练的 Common Voice yue：用户 iPhone 实测官方链接 404、登录后站内搜 Cantonese 100 结果无该集；本次自动请求该 URL 返回 HTTP 200 HTML（与用户真机 404 不一致，疑似地区/登录态/版本切换差异，未取得下载文件，不能据此说已恢复）。
- 自动获取能力：GitHub/HF API、HTTP 状态、许可标签核查均正常工作（见下实测）；未下载是许可/入口/政策原因，不是解析缺陷。FLEURS train 文件实际可取得但未下载（见复核）。

统计不变：候选 52 / 授权文本候选 5 / 实际取得音频 0 条 0 小时 / 可训练音频 0 / 可训练文本 0。

## 1. 实际搜索过的数据源与入口（真正执行 vs 计划 vs 登记）
真正执行过的公开搜索/访问（有报告或实测记录）：
- GitHub 仓库页：ASLP-lab/WenetSpeech-Yue、fcbond/hkcancor；GitHub/HF/Zenodo/搜索引擎多组方言查询（S05 公开发现 10 组、S05-C 36 条逐条 HTTP 实测 200 共 31 条）。
- Hugging Face 数据集卡/API：ASLP-lab/WenetSpeech-Yue、google/fleurs、nanyang-technological-university-singapore/hkcancor、MagicData 方言 TTS 等。
- Mozilla Data Collective 数据集页 + 用户真机登录后站内搜索 Cantonese。
- 学术/官方页：CUCorpora、HKUST MDCC、HKNSC、TalkBank/PyCantonese、CanSpeak、Words.hk、MYCanCor、ELRA 等许可页（S08.4/S08.5）。
- 平台公开页：抖音/快手/B站公开搜索（S05-B，登录后站内搜索 BLOCKED，未绕过）。
仅生成计划未执行：S05-A 18200 条搜索计划、20 渠道框架、S06 流水线设计、S08.2 采集系统原型（未部署）、机构邮件草稿（未发送）。
仅登记候选链接：52 条候选中未逐条下载核验文件者；候选数≠语料数。

## 2. 四项逐项复核（2026-12-14 本次实测）
1. WenetSpeech-Yue https://github.com/ASLP-lab/WenetSpeech-Yue HTTP200。21,800h 页面声称；代码 Apache-2.0，数据集 CC BY-NC-4.0 非商用。未下载原因：许可不符合商业训练，非入口失效。
2. Common Voice yue https://mozilladatacollective.com/datasets/cmu5x3i5w00d6o107yvwox9lg 本次自动请求 HTTP200，用户真机 404 且站内搜不到。CC0-1.0 允许商用训练，平台禁再托管/识别说话人。未取得原因：官方入口对用户失效/需账号条款，邮件等待回复；不用镜像。
3. FLEURS https://huggingface.co/datasets/google/fleurs HF API 实测 200，license cc-by-4.0，1004 文件含 train/dev/test tar.gz，即文件实际可取得。此前登记为评估集不进训练；另有研究指出 FLEURS yue_hk 文本几乎全为标准书面中文而非口语粤语，作粤语口语训练质量不匹配。未下载原因：项目政策（防评估污染）+ 文本口径问题，非获取能力缺陷。若 GPT 批准，可只下 yue train 小样本核时长/转写再决定。
4. HKCanCor HF API 实测 200，license cc-by-4.0，仅 3 文件（README/脚本），无完整音频。计授权文本候选，不计音频。未取得音频原因：完整录音未公开。

## 3. 其他来源未取得原因分类
- 非商用许可：WenetSpeech-Yue、TalkBank CC BY-NC-SA、HKNSC CC BY-NC、Words.hk、MagicData NC-ND、KeSpeech、ShefCE。
- 付费/签协议：CUCorpora 约70h、ELRA Speecon、HKUST MDCC research only 须签许可、CanSpeak 录音受限须签 DUA。
- 只有文本：HKCanCor、CLDF 核心词 CC BY、UD 上海话等 5 条授权文本候选，未入库质检故可训练文本 0。
- 官方入口失效：Common Voice yue（用户实测）。
- 登录受限未绕过：抖音/快手/B站登录后搜索、Common Voice 下载账号流程。

## 4. 未调查/新线索（本次搜索发现，未下载）
- doanhlt/cabin-asr-distill-data（HF，cc-by-4.0 标签，含 yue 62.71h 声称）：蒸馏数据，来源含 Common Voice/FLEURS 等，权利链与转写质量未核，S08.3 已排除蒸馏集，不计。
- CantoMap GPL-3.0、GigaSpeechBench CC-BY 声称：许可/原始权利链未逐项核，不进商业集。
结论：无新增可直接合法商用下载的粤语音频。

## 5. 判定
公开数据源：不缺（量大）。商业训练许可：缺（核心瓶颈）。自动获取能力：正常（API/HTTP/许可核查可跑，FLEURS 文件可达）；真正卡点是许可筛选标准（商用）+ Common Voice 官方入口失效 + 未批准下载 FLEURS/HKCanCor 文本小样本入库。
下一步建议（需 GPT/用户批准）：等 Mozilla 回复；或批准 FLEURS yue train + HKCanCor 文本小样本下载核验（哈希/时长/转写），仍不冒充口语粤语训练成果；或放宽为非商用研究路线另行批准。

工程：独立分支 s05-s08-5-public-data-audit（父 s08-5-recruitment e26b7c51296c80cda9f51a6e03470c864fe5fabe），仅新增本报告，gh-pages 853ef7499a53b64f6c7134401d36a51ae410230e 未改。
