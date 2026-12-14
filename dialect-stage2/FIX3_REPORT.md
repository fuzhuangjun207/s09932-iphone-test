# S04 第二阶段 license_text_ref 失效整改报告

等待 GPT 独立审查。不宣布第二阶段通过，未进第三阶段，未改正式
gh-pages（853ef7499a53b64f6c7134401d36a51ae410230e），未部署，
未覆盖 v79 与历史证据。真实方言数据仍为 0，全部合成数据。

- 仓库：fuzhuangjun207/ai-translation-full
- 新分支：dialect-stage2-fix3（基线 dialect-stage2-fix2 e399a14766df75b52b009ca3fd4a06ec14ad7877）
- Schema：v3 -> v4，SHA256 bbffe2a4fe4a212aba64c75e1f32db7e0476ab00b9790dba3fd4e4e21cb85b11

## P0-01 修复

`source_authorization.license_text_ref` 纳入权利变更失效机制：

1. `trg_source_auth_audit_update` WHEN 条件新增
   `license_text_ref IS NOT`（值->值、NULL->值均触发）。
2. 变更时五用途 pending 全置 1，文字/音频/商业/AI训练/再分发
   可用集立即排除受影响数据。
3. 复审队列 `affected_scopes='text,audio,commercial,ai_training,redistribution'`。
4. 审计 before/after JSON 保存变更前后 `license_text_ref`
   （创建审计亦补齐）。
5. 复审批准独立操作：pending 清除守卫新增 license_text_ref
   同批变更拒绝；review_status 触发器新增权利字段不变条件，
   不得与权利变更同批批准。复审拒绝不清除 pending，不恢复。

## 同类字段排查

- `granted_by`、`supersedes_auth_id`：同为授权证明/谱系字段，
  一并纳入五用途 pending + 队列 + 审计前后值。
- `data_source.authorization_proof`：触发器原已覆盖失效，
  本轮补齐审计 before/after 引用。
- 其余权利字段复核无遗漏：license_name、proof_ref、五 scope、
  status、valid_from/valid_to、revoked_at（source_authorization）；
  license、commercial_use、redistribution、rights_status、
  revoked_at、expires_at、authorization_proof（data_source）；
  consent_record.document_ref 为不可变（transition 触发器拒绝修改）。

## 测试（真实 SQLite 文件库）

新增 `tests/test_stage2_fix3.py` 16/16 PASS，覆盖任务书全部要求：
单独由 license_text_ref 触发（其他权利字段快照不变）、五用途退出
（含 usable_audio）、队列 affected_scopes 全五用途、审计前后引用、
同批清除 pending 被拒、复审拒绝不恢复、批准恢复、批准后仍须满足
真实范围（commercial=forbidden 仍退出）、NULL->值触发、granted_by
与 authorization_proof 同类字段。

回归（未降低断言）：fix2 39/39、remediation 81/81、stage2 16/16、
hard constraints 21/21，全部 exit=0。

证据：`evidence/stage2_fix3.sqlite`（SHA256 902bd1f4ea6c3bc3b42cf31376648f6fbf497b33e7a9dd2f1e30ade4597a8da2）、
`evidence/stage2_fix3_results.json`、`evidence/stage2_fix3_raw_log.txt`、
四套回归日志 `evidence/stage2_fix3_test_*_log.txt`、
SHA 清单 `evidence/SHA256SUMS-fix3.txt`。

修改文件：schema.sql、tests/test_stage2_fix3.py（新增）、
MIGRATION.md、AUTHORIZATION_AND_CONSENT.md、本报告、证据文件。
