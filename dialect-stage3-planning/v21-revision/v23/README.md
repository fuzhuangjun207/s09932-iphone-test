# S04 第三阶段 V2.3 整改交付（v21-revision/v23）

基线提交 `d1541304ed360882cf5f1c265f50fae9f7813b48`（分支 `dialect-stage3-planning`，V2.2）。
本目录为**新增** V2.3 修订子目录；V2.1/V2.2 原始文件与证据（`../v21/`、`../resource_registry_v21r.py`、`../v22/` 等）原样保留、未覆盖、未改动。
独立库版本 `v23-revision-1`（非第二阶段 schema v7）。**真实方言数据仍为 0**；全部夹具构造并标注 `is_test_fixture`，不计真实覆盖。本交付提交独立审查，不自行宣布通过。

## 两个阻断项整改

1. **证据文件强制核验**：`review_authorization`、`review_source_evidence`、`review_verifier_qualification`、`review_audio_qc`、`review_third_party` 五接口必须取得实际证据文件字节（重算 SHA256 与登记哈希一致）或经部署注入的可信受控证据存储读取（受控定位符、读取成功、实际 SHA256、版本、读取时间、审核人、依据、登记引用全部核对；存储返回内容字节时再重算）。只传哈希、不传文件、调用方自带“读取结果”、无可信存储的定位符、错字节/错元数据全部拒绝并保持 `pending_review`（含 reject 决定无文件时同样拒绝）。记录的是实际验证哈希，不再复制登记哈希。详见 `02_EVIDENCE_FILE_VERIFICATION_SPEC.md`。
2. **测试 SHA 绑定**：`tests/run_all.py` 的 `commit_sha` 恒来自实际 `git rev-parse HEAD`；`S04_COMMIT_SHA` 若存在必须与 HEAD 完全一致否则非零退出且不运行子测试；每套子测试绑定 HEAD+run_id，子 JSON SHA 伪造拒绝；合并核对 HEAD/run_id/每套 SHA/套数/计数/退出码；测试后重读 HEAD，前后不一致整轮拒绝；最终报告落盘后重读再校验。详见 `03_TEST_SHA_BINDING_SPEC.md`。

保留：独立审核人、角色权限、不能自审、证据历史（新增 `evidence_verification_history` 记录每次验证尝试）、授权纪元与令牌失效、A–D 状态机、撤回级联等 V2.2 全部机制。预 V2.3（V2.2）库被 V2.3 打开时，旧批准（可能未见证据文件）全部降回 `pending_review` 须以实际字节/受控存储复审（fail-closed）。

## 文件清单

- `01_V23_CHANGELOG.md`：变更说明（旧问题 → 新规则 → 代码位置 → 测试）。
- `02_EVIDENCE_FILE_VERIFICATION_SPEC.md`：五接口证据核验规范与受控存储契约。
- `03_TEST_SHA_BINDING_SPEC.md`：测试总控 SHA 绑定规范。
- `04_ISOLATION_AND_TWO_STAGE_BINDING.md`：冻结隔离核对 + 最终提交两段式等价可核验绑定说明。
- `resource_registry_v23.py`：可运行模块（标准库 only）；`schema.sql`：独立库结构。
- `tests/test_v23_evidence.py`（10 项）、`tests/test_v23_sha_binding.py`（8 项）、`tests/test_v22_revision_regression.py`（V2.2 的 28 项以实际证据字节重放，断言不降）、`tests/test_run_all_robustness.py`（9 项）、`tests/test_v21_revision_regression.py`（29 项）、`tests/test_original22_regression.py`（22 项）、`tests/run_all.py`。合计 106 项。
- `evidence/`：合并 JSON、原始日志、逐套 JSON、生产统计、SHA256 清单（run_id/commit_sha 见 `evidence/test_results.json`）。

运行：`python3 resource_registry_v23.py [db路径]`；测试：`python3 tests/run_all.py`（须在 git 检出内，HEAD 不可读时 fail-closed 非零退出）。

边界：不批量下载、不绕登录/付费/反爬、不联系任何人、不发申请、不购买、不采集真实声音、不未授权训练、不改 schema v7/gh-pages/v79、不合并部署、无 fix17/schema v8。
