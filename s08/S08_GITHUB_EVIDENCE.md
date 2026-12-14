# S08 粤语真实语音语料突破 — GitHub 独立验收证据

等待 GPT 独立审查，不宣布通过。不启动 S09，不重复建设搜索框架。
未下载、未提取、未训练任何音视频；未修改正式 gh-pages，未部署，未合并。

## 1-3. 分支、SHA 与提交链接

- 说明（如实）：S08 原报告交付时未推送 GitHub、无分支无 SHA。本证据为验收补交，
  新建独立分支提交本文件，提交后分支/HEAD/父提交以 GitHub 实际记录为准，
  并在交付消息中给出完整 40 位 SHA 与提交链接。
- 仓库：fuzhuangjun207/ai-translation-full
- 分支：s08-cantonese-corpus
- 父提交（基线）：e7451af105ad1fb3183ba2f537a2d2481a4bc37a
  （s05-e-acceptance，S05-E 验收材料）
- 正式 gh-pages 未改：853ef7499a53b64f6c7134401d36a51ae410230e

## 4. 本阶段实际搜索的数据源与搜索记录

实际执行（公开渠道，无登录、无凭据）：
- GitHub：ASLP-lab/WenetSpeech-Yue 仓库、fcbond/hkcancor 仓库页面与许可
- Hugging Face：ASLP-lab/WenetSpeech-Yue、google/fleurs、
  nanyang-technological-university-singapore/hkcancor 数据集卡与 license 标签
- Mozilla Data Collective：Common Voice yue 数据集页
- 学术/官方页面交叉核对许可表述（WenetSpeech-Yue 论文与仓库说明）
- 链接可访问性实测（2026-12-14，HTTP 状态）：
  - https://github.com/ASLP-lab/WenetSpeech-Yue → 200
  - https://huggingface.co/datasets/ASLP-lab/WenetSpeech-Yue → 200
  - https://github.com/fcbond/hkcancor → 200
  - https://huggingface.co/datasets/google/fleurs → 200
  - https://mozilladatacollective.com/datasets/cmu5x3i5w00d6o107yvwox9lg → 200
  页面可访问 ≠ 音频已取得；本阶段实际取得音频 0 条。

## 5-6. 粤语音频数据集、来源链接、授权原文与训练许可范围

### 5.1 WenetSpeech-Yue
- 来源：https://github.com/ASLP-lab/WenetSpeech-Yue
  数据集：https://huggingface.co/datasets/ASLP-lab/WenetSpeech-Yue
- 规模（页面声称，未下载核实）：21,800 小时粤语语音，多维标注
- 授权：代码 Apache-2.0；数据集 CC BY-NC-4.0
  （Creative Commons Attribution-NonCommercial 4.0 International）
- 训练许可范围：非商业研究训练可用（须署名）；商业使用不允许。
  本项目按可商用口径登记 → 商用 BLOCKED，未下载、未训练。
  另：音频源自公开媒体，原始权利链需逐项核，未核前不入库。

### 5.2 Mozilla Common Voice yue（粤语）
- 来源：https://mozilladatacollective.com/datasets/cmu5x3i5w00d6o107yvwox9lg
- 授权：数据 CC0-1.0（Creative Commons Zero v1.0 Universal），
  允许训练、微调与商业使用；平台条款禁止重新托管/再分享数据集、
  禁止识别说话人身份，现经 Mozilla Data Collective 分发、需账号取得。
- 状态：未取得（未登录下载），实际取得 0 条；不用第三方镜像冒充官方渠道。

### 5.3 FLEURS yue_hant_hk（Google）
- 来源：https://huggingface.co/datasets/google/fleurs
- 授权：CC BY-4.0，允许使用须署名。
- 定位：评估基准（few-shot evaluation），本项目只作评估用途登记，
  不计入训练语料，避免污染评估集；未下载。

### 5.4 HKCanCor 香港粤语语料库
- 来源：https://github.com/fcbond/hkcancor
- 授权：CC BY-4.0（转写文本，约 23 万词，1997-1998 录制对话转写）
- 状态：完整音频未公开发布，仅有少量声音样本；计文本候选，不计音频。

### 5.5 排除项
- MagicData 粤语 TTS：CC BY-NC-ND，非商用且禁止演绎 → 排除
- KeSpeech：非商用、禁分发 → 排除（且为官话子方言，非粤语）

## 7. 实际可访问粤语音频数量、总时长与转写数量

- 实际取得并入库的粤语音频：0 条，0 小时
- 实际取得转写：0 条（HKCanCor 文本未下载入库）
- 页面声称规模仅作候选登记：WenetSpeech-Yue 21,800h（非商用）、
  Common Voice yue（CC0，未取得）、FLEURS yue 评估集、HKCanCor 文本约23万词
- 统计口径：候选 5 类 / 商用授权通过音频 0 / 可训练音频 0 / 可训练文本 0

## 8. 可训练数据仍为 0 的具体原因

1. 最大粤语音频 WenetSpeech-Yue 为 CC BY-NC-4.0，非商用，与商用口径冲突；
2. 唯一明确 CC0 可商用训练的 Common Voice yue 需经官方渠道账号取得，
   本阶段未取得，且禁止再托管，不能用镜像替代；
3. FLEURS 为评估集，按规范不进训练集；
4. HKCanCor 只有转写文本、完整音频未发布；
5. 任何候选都未完成下载、去重、转写质检、说话人切分与署名/撤回登记，
   未达到 training_eligible 门槛，故可训练如实为 0，不以候选数冒充。

## 9. 代码变更、自动化测试与实际运行记录

- 代码变更：无。本阶段仅新增本证据文件 s08/S08_GITHUB_EVIDENCE.md，
  未改任何现有功能代码，未改 gh-pages，未部署，未合并。
- 自动化测试：无代码变更，无测试可跑；不以测试 PASS 冒充数据核验。
- 实际运行记录：上述 5 个来源链接 HTTP 可访问性实测均为 200（2026-12-14）；
  许可标签经 GitHub/Hugging Face/Mozilla 官方页面交叉核对。
- 未完成：Common Voice yue 官方渠道取得与小样本入库质检；
  WenetSpeech-Yue 权利链逐项核（非商用路线需另行批准）；
  真实粤语微调未启动，待数据达门槛（有效音频≥10h 等）后另行批准。

## 口径声明

累计候选口径不变：S05-E 候选 52 / 授权文本候选 5 / 可训练 0；
S08 粤语专项不新增可训练数据。等待 GPT 独立审查，不宣布通过。
