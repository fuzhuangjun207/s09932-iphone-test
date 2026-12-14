# 数据库结构与迁移说明（独立规划库，非 schema v7）

## 1. 定位
本模块使用独立 SQLite 文件（`registry_meta.schema_version='v21-revision-1'`），不读不写第二阶段 schema v7 数据库，不构成生产迁移。完整 DDL 见 `schema.sql`（由 `resource_registry_v21r.SCHEMA` 生成）。

## 2. 表清单
- `registry_meta`：独立库版本标记。
- `channel(id,name,kind,access_rule,created_by,created_at)`：11 渠道种子 + 扩展登记。
- `resource`：发现登记全字段；`normalized_url` 唯一；`classification_status` unknown/candidate/manually_corrected；`third_party_status` pending_review/none_confirmed/present + 依据/证据；`state` A-D；`data_class` real/synthetic/unknown；`frozen` 撤回冻结；`auth_epoch` 授权纪元；SHA256/标题指纹。
- `rights_holder(id,resource_id,role,subtype,display_name,identity_relation,created_at)`：创作者/发音人/机构/第三方，唯一键 (resource,role,name)。
- `authorization`：每资源×权利人×权限一行；scope/evidence_ref/evidence_hash/evidence_status/version/valid_from/valid_to/revoke_condition/revoked/recorded_by/recorded_at；唯一键 (resource,holder,permission)。
- `authorization_history`：每次授权变更的旧/新状态、版本、操作者、原因、时间。
- `verification`：母语核验人、是否当地母语者、确认点/类别、IPA/声调/释义完成标记。
- `qc_result`：WAV SHA256/时长/采样率/削波/RMS/多人/BGM/噪声/通过。
- `duplicate_link`：URL/SHA256/标题指纹重复与疑似搬运关联及原因。
- `correction_log`：人工纠正字段、旧/新值、依据、操作者。
- `state_history`：每次状态变化前后状态、操作者、原因、时间。
- `_state_guard`：状态机单次守卫行，配合触发器禁止直改 state（插入资源必须为 A；state 变更无匹配守卫行则 RAISE(ABORT)；变更后守卫行自动消费删除）。
- `job`：任务操作/权限/操作者/状态/auth_epoch/证据版本绑定/结果引用。
- `_gate_token`：令牌哈希、资源/操作/操作者/auth_epoch/证据版本/过期/已用标记。
- `derived_artifact`：派生数据（original_resource/original_audio/transcript/ipa_annotation/tone_annotation/mandarin_gloss/training_dataset_version/model_training_version）、父级、版本、SHA256、状态 active/withdrawn_blocked。
- `dataset_version` + `dataset_membership`：训练数据集版本及成员 included/excluded_withdrawn；版本状态 active/contaminated_requires_new_version。
- `model_training`：模型训练版本、所用数据集、状态 trained/deployed、处理状态 handling_status。
- `withdrawal_report`：撤回报告 JSON 全文；`cleanup_log`：逐项清理动作与结果。
- `audit_log`：resource_id、holder_ids、operation、permission、decision allow/deny、actor、evidence_versions、detail、时间。

## 3. 迁移（V2.1 独立库 → 修订版）
`migrate_v21_db(src, dst)`：复制 resource/rights_holder/authorization。保守原则：迁移资源一律重启 A_discovered + third_party pending_review，须重新过门禁与状态机，不自动升级；旧权限名映射 download_save→video_download、transcribe_annotate→transcribe；旧授权因缺 scope/valid_from，除已 revoked/denied 外一律降为 pending + evidence unverified，不能静默通过更严的 gate，须补齐证据后重新登记。迁移已由测试 28 覆盖。schema v7 数据库不在迁移范围内，未触碰。
