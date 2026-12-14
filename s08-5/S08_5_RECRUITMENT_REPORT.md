# S08.5 粤语真实语料首批招募与获取报告

日期：2026-12-14（Asia/Shanghai）
状态：等待 GPT 独立验收，不宣布通过。未改正式 gh-pages，未部署，未合并，未训练，未向任何机构发送邮件（Mozilla 已批准邮件除外，见下）。

## 1. 实际成果统计（目标 ≠ 成果）

| 项目 | 目标 | 实际 |
|---|---|---|
| 联系机构（本阶段新联系） | — | 0 |
| 机构回复 | — | 0 |
| 招募参与者 | 10 名 | 0 名 |
| 录音文件 | 累计 ≥1 小时 | 0 个 / 0 小时 |
| 训练授权通过 | — | 0 条 |
| 可训练音频 | — | 0 条 |
| 可训练文本 | — | 0 条 |

口径不变：候选 52 / 授权文本候选 5 / 可训练 0。页面、招募目标、候选链接、模拟录音均未计入真实数据。

Mozilla 跟进：commonvoice@mozilla.com 邮件已于 2026-12-14 经用户批准发送（询问粤语 27.0 页面 404、恢复时间、CC0-1.0 商业训练范围、官方替代渠道），截至本报告无回复。官方公布 279,396 条 / 307.44 小时 / validated 210.78 小时 / 1,188 说话人只是公布规模，实际取得 0 条；第三方镜像不冒充官方，未下载。

## 2. 可联系机构清单（公开来源核实，未联系）

以下均为 2026-12-14 公开搜索核实的真实机构/资源；联系方式只列公开页面明示的官方渠道。未经用户批准，不发送、不公开发布招募。

### 2.1 高校与研究机构

1. **香港中文大学 CUCorpora（DSP and Speech Technology Laboratory, 电子工程学系）**
- 资源：约 70 小时粤语朗读语音 + 汉字/粤语音素转写（CUSYL/CUWORD/CUSENT/CUDIGIT/CUCMD）。
- 许可：分商业 / 工业研究 / 学术研究三类授权，需签 end user license agreement 并付授权费（银行汇票付 CUHK）；样本仅供 preview。
- 合作条件：付费商业授权，与免费无卡原则冲突，仅在用户批准预算后评估。
- 来源：http://dsp.ee.cuhk.edu.hk/license_cucorpora.php
2. **香港中文大学 吴多泰中国语文研究中心（T.T. Ng Chinese Language Research Centre）**
- 方向：粤方言国际研讨会主办方之一，粤语研究网络入口。
- 官方联系：clrc@cuhk.edu.hk（页面明示 general inquiries）。
- 来源：https://cuhk.edu.hk/ics/clrc/yue_dialects/
3. **香港科技大学 HKUST MDCC（Multi-Domain Cantonese Corpus）**
- 资源：73.6 小时香港粤语有声书朗读 + 转写，六个领域。
- 许可：须签署 MDCC_LICENSE 后邮件申请访问；公开说明为 research purposes only，商业训练未获明确许可，不得进商业训练集；有声书原始版权链待核。
- 来源：https://www.atlas-data.ai/eval/resource/mdcc ；论文 https://ar5iv.labs.arxiv.org/html/2201.02419
4. **香港树仁大学 HKNSC（Hong Kong Narrative Speech Corpus）**
- 资源：132 篇粤语叙事（172 名说话人中含双语者），文本版经 JOHD Dataverse 发布。
- 许可：CC BY-NC 4.0，非商业，商业训练 BLOCKED；完整音频商业许可未核实。
- 官方联系：论文通讯 yyang@hksyu.edu（香港树仁大学中国语言文学系）。
- 来源：https://storage.googleapis.com/jnl-up-j-johd-files/journals/1/articles/313/67ed254491cf7.pdf
5. **香港大学语言学系 Language Development Lab（LDL）**
- 方向：公开招募粤语母语参与者做语言实验（当前页面列 2 项研究），可作为了解合规招募/伦理流程的参照，非语料供应商。
- 官方联系：ldlhku@gmail.com（页面明示报名邮箱）。
- 来源：https://ldl.linguistics.hku.hk/participate
6. **香港语言学学会 LSHK**
- 方向：非营利学术团体，粤拼制定者，会员遍布香港各大学；适合咨询粤语研究社群与招募规范，不直接提供语料授权。
- 官方渠道：https://lshk.org/constitution/（通讯地址 GPO Box 9772, Hong Kong）；粤语语言学论坛 FoCaL 公开邮箱 focalhongkong@gmail.com。
7. **Sheffield 大学 ShefCE**
- 资源：粤英双语语料，粤语约 12 小时（31 名香港学生）。
- 许可：免费供学术研究/教学/非商业使用，须签 data request form，商业训练 BLOCKED。
- 来源：https://www.selectdataset.com/dataset/dea091847743ff60c5f573227d978430

### 2.2 已核数据集许可结论（复核，无新增商业可用音频）

- WenetSpeech-Yue：21,800 小时声称，数据集 CC BY-NC-4.0，非商业，商业 BLOCKED。https://github.com/ASLP-lab/WenetSpeech-Yue
- HKCanCor：CC BY 4.0，10,801 句约 23 万词转写文本，完整录音未公开，只计授权文本候选不计音频。https://huggingface.co/datasets/nanyang-technological-university-singapore/hkcancor
- TalkBank 粤语集：CC BY-NC-SA 3.0，商业 BLOCKED。http://docs.pycantonese.org/v4.0.0/data.html
- Common Voice yue：CC0-1.0 但官方入口 404、站内搜不到，取得 0，等 Mozilla 回复。

结论：本轮未发现新的、明确允许商业模型训练且可免费合法取得的粤语音频数据集。商业可用路径只有：(a) Mozilla 官方恢复后 CC0 下载；(b) CUCorpora 等付费商业授权（需预算批准）；(c) 自建自愿参与者授权录音。

## 3. 招募说明（可直接分享文本，入口链接待部署批准）

>
> 我们正在建设粤语语音识别与翻译功能，诚邀粤语使用者自愿参与录音。
> - 内容：用手机朗读指定短句，或录制日常自然表达，每次约 5–10 分钟。
> - 隐私：只记录匿名编号和地区/口音（如香港、广州、佛山），不要求真实姓名，不识别说话人身份。
> - 授权分开选择，默认全部不勾选：① 保存录音用于质检；② 用于模型训练；③ 用于商业产品；④ 再分发给第三方。您可以只同意其中一部分，拒绝任何一项都不影响参与体验。
> - 撤回：随时可申请撤回，撤回后原始录音删除并排除后续训练（已训练模型的影响会如实说明）。
> - 参与入口：[待采集页部署批准后填入链接]
> - 说明：录音不会用于声音克隆；如未来涉及克隆将另行单独征得同意。

手机录音入口现状：S08.2 采集页原型已具备手机录音、分项授权（默认不勾）、质检/去重/撤回导出，但未公开部署、无服务端入库与隐私方案，录音只存本机。因此当前没有可分享的真实入口链接，不伪造链接；部署需用户批准 + 服务端隐私方案（存储位置、保留期、访问控制、删除流程）。

## 4. 机构联系邮件草稿（未发送，待批准）

主题：粤语语音语料合作与授权咨询

> 您好，我们正在开发 AI 翻译软件的粤语语音识别功能，希望咨询贵机构粤语语音语料的合作与授权方式：
> 1. 语料是否允许用于机器学习模型训练与微调？是否允许商业产品使用？
> 2. 授权形式（开放许可 / 签署协议 / 付费授权）与费用范围？
> 3. 音频时长、说话人数、转写形式及地区/口音分布？
> 4. 是否可先取得小样本做质量评估？
> 我们承诺按授权范围使用，不识别说话人身份，不超范围再分发。期待回复，谢谢。

发送对象建议顺序（批准后逐个发送并记录）：CUHK 吴多泰中心 clrc@cuhk.edu.hk → HKNSC 通讯 yyang@hksyu.edu（确认音频与商业条款）→ LSHK/FoCaL focalhongkong@gmail.com（社群与招募规范咨询）。CUCorpora 为付费授权，预算批准前不联系议价。

## 5. 未取得语料的原因与下一步

阻塞原因：(1) 唯一 CC0 大规模来源 Mozilla 官方入口 404 且邮件未回复；(2) 其余大语料均为非商业许可或付费商业授权；(3) 自建采集未部署、无参与者；(4) 未经批准不得联系机构/公开发布招募。

下一步（均需批准）：批准部署采集页 + 服务端隐私方案后发布招募入口，目标 10 名参与者累计 ≥1 小时；批准后按上列顺序发送机构咨询邮件并记录回复；Mozilla 回复后走官方渠道下载校验入库；付费授权仅在预算批准后评估。达 ≥10 小时 / 5,000 样本 / 50 说话人门槛前不启动微调。

## 6. 工程证据

- 独立分支：s08-5-recruitment（父 s08-4-acquisition-special 34d4fe44cbdc79fdec4517ceb78cde07d916e34c）
- 文件：s08-5/S08_5_RECRUITMENT_REPORT.md（仅新增此文件，无代码变更）
- gh-pages 未改：853ef7499a53b64f6c7134401d36a51ae410230e
- 未部署、未合并、未下载、未训练、未联系机构、未公开发布招募
