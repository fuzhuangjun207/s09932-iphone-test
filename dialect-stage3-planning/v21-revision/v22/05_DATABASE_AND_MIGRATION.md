# 数据库结构与迁移说明（V2.2 独立规划库，非 schema v7）

独立 SQLite 库，`registry_meta.schema_version='v22-revision-1'`，不读不写第二阶段 schema v7。完整 DDL 见 `schema.sql`（由 `resource_registry_v22.SCHEMA` 生成）。

## 新增/扩展表与字段

- `actor_authority(actor_id, role, granted_by, basis, evidence_ref, evidence_sha256, status, created_at, revoked_at)`：审核权限，admin 播种 + admin 授予。
- `resource` 扩展：`claimed_data_class`、`data_class_status`（unknown/pending_review/approved_real/synthetic_confirmed/rejected）、`is_test_fixture`、`fixture_label`、`current_audio_derived_id/sha256`、`audio_version`、`current_original_derived_id`、第三方核查材料字段（`third_party_claim_status`、材料引用/哈希、方法、范围、提交人、审核人/时间/依据）。
- `rights_holder.identity_ref`：授权主体绑定锚点。
- `authorization` 扩展：`scope_permissions`、`authorization_subject_ref`、`evidence_file_sha256`、`reviewer/reviewed_at/review_basis/reviewed_evidence_sha256`；`evidence_status` 默认 `pending_review`。
- `authorization_history` 扩展：证据引用、证据文件 SHA256、证据状态、审核人。
- `source_evidence`：来源类型、原始资源标识、取得方式、授权证据引用、文件 SHA256/版本/派生 ID、证据引用/哈希、夹具标记、状态、登记人、审核人/时间/依据/被审文件哈希。
- `data_class_history`：分类变更历史（旧/新分类与状态、依据、操作者、审核者、来源证据 ID）。
- `verifier_identity`：身份/资格依据与证据、方言点范围、提交人、资格状态、资格审核人/时间/依据/被审哈希。
- `verification` 扩展：核验人身份 ID、材料引用/哈希、范围、方言点、音频派生 ID/SHA256/版本、核验时间、提交人。
- `qc_result` 扩展：派生 ID、音频 SHA256/版本、人声存在性、自动原因、人工复核状态/审核人/时间/依据/证据、记录状态（active/invalidated/rejected_binding）、失效时间/原因、提交人。
- `_gate_token.invalidated/invalidated_reason`：证据变更显式失效旧令牌。
- `_data_class_guard` + 触发器：插入/直改有效 `data_class='real'` 中止，须经已批准来源证据审核的单次守卫行。原有 state 触发器保留（插入须 A、直改 state 中止）。

其余表（channel、duplicate_link、correction_log、state_history、job、derived_artifact、dataset_version/membership、model_training、withdrawal_report、cleanup_log、audit_log）沿用 V2.1 修订设计。

## 迁移（V2.1 修订库 → V2.2）

`migrate_v21r_db(src, dst, bootstrap_admins=None)`（别名 `migrate_v21_db`）保守迁移：资源重启 A + 第三方 `pending_review`；旧 `real` 降为声明（有效 unknown/pending_review，须重新提交来源证据并独立审核）；`synthetic` 保留；旧授权证据一律 `pending_review` 待重新审核（状态降为 pending，除已 revoked/denied）；旧核验/质检不作为有效记录带入（缺 V2.2 身份/材料/音频绑定，须重做）。schema v7 数据库不在迁移范围内，未触碰。迁移由 V2.2 测试 26 覆盖。
