# S04 第三阶段 V2.2 整改交付（v21-revision/v22）

基线提交 `44979f7f0bac2ad26502b27f2c5d75553c7fe671`（分支 `dialect-stage3-planning`）。本目录为在 `dialect-stage3-planning/v21-revision/` 原有目录基础上**新增**的 V2.2 修订子目录；V2.1 原始文件（`../v21/`、`../resource_registry_v21r.py`、`../tests/`、`../evidence/` 等）原样保留、未覆盖、未改动。

## 六项整改对应

1. **real 自我声明**：`register_resource(data_class="real")` 只登记为 `claimed_data_class=real`，有效 `data_class=unknown`、`data_class_status=pending_review`；须经真实来源证据登记 + 独立审核（`submit_source_evidence`/`review_source_evidence`）才生效。详见 `03_REAL_SOURCE_AND_VERIFIER_SPEC.md`。
2. **母语核验真实性**：核验人独立身份与资格记录、资格独立审核、核验材料/范围/方言点/音频版本 SHA256 绑定。详见 `03`。
3. **音频质检绑定**：质检绑定原始音频派生记录 ID + SHA256 + 音频版本，与当前授权接收音频一致；人声存在性、多人/BGM/噪声须人工复核；纯正弦波/静音自动失败且人工不可推翻；音频变更旧质检自动失效。详见 `04_AUDIO_QC_SPEC.md`。
4. **同名身份**：严格 `same_person_verified:reviewer=<id>;evidence_ref=<ref>;evidence_sha256=<64hex>;basis=<非空>`，审核人须有 `identity_reviewer` 权限且独立于登记人。详见 `02`。
5. **授权证据审核**：提交与审核拆开，新证据默认 `pending_review`，伪造 `valid` 拒绝；只有有 `authorization_reviewer` 权限的独立审核人可标 `valid`；第三方 `none_confirmed` 须可复核检查材料 + 独立审核。详见 `02_AUTHORIZATION_EVIDENCE_REVIEW_SPEC.md`。
6. **tests/run_all.py**：每轮隔离 staging、清理旧结果、子进程退出码 0 才接受、失败/超时/异常/缺失/损坏 JSON 总控非零退出、每套绑定本轮运行 ID 与提交 SHA 并合并核对。详见 `01_V22_CHANGELOG.md` §6。

## 文件清单

- `01_V22_CHANGELOG.md`：V2.2 方案变更说明（逐项：旧问题 → 新规则 → 代码位置 → 测试）。
- `02_AUTHORIZATION_EVIDENCE_REVIEW_SPEC.md`：授权证据审核规范（含同名身份、第三方核查）。
- `03_REAL_SOURCE_AND_VERIFIER_SPEC.md`：真实来源规范 + 母语核验规范。
- `04_AUDIO_QC_SPEC.md`：音频质检规范。
- `05_DATABASE_AND_MIGRATION.md` + `schema.sql`：独立库结构（`v22-revision-1`，非 schema v7）与迁移。
- `06_ISOLATION_AND_LIMITS.md`：与 schema v7 / gh-pages / v79 隔离核对；哪些只是登记、哪些经证据审核、哪些仍需人工复核。
- `resource_registry_v22.py`：可运行模块（`Registry`，标准库 only）。
- `tests/test_v22_revision.py`（28 项）、`tests/test_run_all_robustness.py`（9 项）、`tests/test_v21_revision_regression.py`（原 V2.1 修订 29 项，断言不变）、`tests/test_original22_regression.py`（原 V2.1 22 项，断言不变）、`tests/run_all.py`。
- `evidence/`：合并 JSON、原始日志、逐套 JSON、生产统计、SHA256 清单（运行 ID 与提交 SHA 见 `evidence/test_results.json`）。

运行：`python3 resource_registry_v22.py [db路径]`；测试：`python3 tests/run_all.py`。

边界：不批量下载平台内容、不绕登录/付费/反爬、不联系任何人、不发申请、不购买、不采真实声音、不未授权训练、不改第二阶段冻结/schema v7/gh-pages/v79、不合并部署、无 fix17/schema v8。**真实数据仍为 0**；全部测试夹具为构造数据并明确标注 `is_test_fixture`，不计入真实覆盖。本交付提交独立审查，不自行宣布通过。
