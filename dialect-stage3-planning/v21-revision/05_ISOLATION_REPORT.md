# 与第二阶段冻结版本隔离核对报告

## 核对方法
独立克隆仓库至临时目录作业，未触碰主工作树 `~/workspace/translation-site/full` 本地未提交改动；作业前后以 `git ls-remote` 远程核实各分支 SHA；本轮仅在 `dialect-stage3-planning` 新增 `dialect-stage3-planning/v21-revision/` 目录文件。

## 基线远程核实（作业开始时）
- gh-pages = `853ef7499a53b64f6c7134401d36a51ae410230e`（v76 冻结，一致）
- deploy-candidate-v79 = `7a9cf84b968229401a32782a6037f293607b25bf`（一致）
- dialect-stage2-fix16 = `1e34b2bed885eaa375f77c7448b84660d66086f6`（一致）
- dialect-stage3-planning = `32f03092491b4a2ac24d1c925a75a9f22722cfc9`（V2.1 清理提交，本轮直接父提交，一致）
- V2 `04b84c1642a4d773e8e816eebcb02b6246b7bd4b`、V2.1 主提交 `a9d4a8fbb9f02ef8879bebb4b70dc2e7fb29b813` 均为本分支祖先（git log 核实）。

## 隔离结论
- 未修改第二阶段冻结分支与历史证据；未创建 fix17，未创建 schema v8；schema v7 未变（本模块独立库 `v21-revision-1`，不读不写 schema v7）。
- 未修改 gh-pages / deploy-candidate-v79；未合并任何分支；未部署正式线上。
- V2.1 原目录 `dialect-stage3-planning/v21/` 文件与证据未覆盖、未改动（原 22 项回归写入本目录 evidence，不写回 v21）。
- 真实方言数据采集/真实记录/真实方言点均为 0；测试构造数据未计入真实覆盖；生产分项统计（已发现/已授权/已核验/可训练/真实语料/真实点）均为 0。
- 推送后远程复核结果（分支新 commit、直接父提交、gh-pages/v79/fix16 未变）见最终报告。
