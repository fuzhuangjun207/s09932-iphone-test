# S04 第三阶段 V2.1 独立整改与基础模块交付（v21-revision）

基线：V2 `04b84c1642a4d773e8e816eebcb02b6246b7bd4b`、V2.1 主提交 `a9d4a8fbb9f02ef8879bebb4b70dc2e7fb29b813` + 清理提交 `32f03092491b4a2ac24d1c925a75a9f22722cfc9`（本目录直接父提交）、第二阶段冻结 fix16 `1e34b2bed885eaa375f77c7448b84660d66086f6`（schema v7 不变）。沿用独立规划分支 `dialect-stage3-planning` 新增提交；未修改第二阶段冻结分支、gh-pages（v76 `853ef7499a53b64f6c7134401d36a51ae410230e`）、deploy-candidate-v79（`7a9cf84b968229401a32782a6037f293607b25bf`）。V2.1 原目录 `../v21/` 历史文件与证据原样保留，本目录为新增修订版，不覆盖旧版。

## 交付清单对应
1. V2.1 完整修订文档：`01_V21_REVISED_PLAN.md`
2. 授权矩阵和权限设计：`02_AUTHORIZATION_MATRIX.md`
3. 数据库结构与迁移说明：`03_DATABASE_AND_MIGRATION.md` + `schema.sql`
4. 可运行资源登记模块：`resource_registry_v21r.py`（`Registry`）
5. 统一授权门禁代码：同文件 `gate()` / `_require_gate()` / `perform_operation()` / `_process_operation()`（单次令牌）
6. 四状态状态机代码：同文件 `transition()` / `_set_state()` + SQLite 触发器
7. 撤回及派生数据追踪代码：同文件 `revoke()` / `_withdrawal_cascade()` / `export_training_set()` / `register_model_training()`
8. 自动化测试脚本：`tests/test_v21_revision.py`（29 项）、`tests/test_original22_regression.py`（原 22 项等价回归）、`tests/run_all.py`
9. 完整测试结果 JSON：`evidence/test_results.json`（逐项）+ `evidence/test_raw_log.txt`（原始日志）+ `evidence/production_stats.json` + `evidence/SHA256SUMS.txt`
10. 关键代码文件路径及说明：见 `01_V21_REVISED_PLAN.md` §8
11. 分支/commit/父提交：见提交后报告与 `05_ISOLATION_REPORT.md`
12. 与第二阶段冻结版本隔离核对：`05_ISOLATION_REPORT.md`

运行：`python3 resource_registry_v21r.py [db路径]`；测试：`python3 tests/run_all.py`。

边界：模块不实现任何平台内容抓取/下载（`download_video` 仅登记已获授权的本地文件接收记录，不打开 URL）、不联系任何人、不发送授权申请、不购买数据、不采集真实声音、不训练模型、不部署、不合并。生产统计：已发现/已授权/已核验/可训练/真实语料/真实方言点均为 0；全部测试夹具为构造数据（example.invalid/合成字节），不计入真实覆盖。本交付提交 GPT 独立审查，不自行宣布第三阶段通过。
