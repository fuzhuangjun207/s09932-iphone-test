# S04 第三阶段 V2.3 变更说明

基线：`d1541304ed360882cf5f1c265f50fae9f7813b48`（V2.2，分支 `dialect-stage3-planning`）。
V2.3 在 `v21-revision/v23/` 新增文件，不覆盖 V2.1/V2.2 原始文件与证据。真实数据仍为 0，不宣布通过。

## 阻断一：证据文件强制核验

旧问题：V2.2 `_check_evidence_bytes()` 在 `evidence_bytes=None` 时直接返回登记哈希，五接口
`review_authorization / review_source_evidence / review_verifier_qualification /
review_audio_qc / review_third_party` 不出示证据文件即可批准，记录的“已审哈希”是登记哈希的复制。

新规则（`resource_registry_v23.py: Registry._verify_evidence`，五接口统一调用）：
- 必须二选一（或两者都给且一致）：① 实际证据文件字节 `evidence_bytes`
  （第三方为 `check_material_bytes`），须为非空 bytes/bytearray/memoryview，
  重算 SHA256 必须与登记哈希一致；字符串（含哈希字符串）拒绝。
  ② 受控定位符 `evidence_locator`，经构造时部署注入的可信受控证据存储
  `Registry(evidence_store=..., evidence_store_id=...)` 读取；读取结果必须含
  同一定位符、读取成功、实际 SHA256、版本、读取时间（合法且不超前）、
  与本次审核一致的审核人+依据、与登记一致的证据引用；存储若返回内容字节，
  重算须等于其声明的实际 SHA256；实际 SHA256 须等于登记哈希。
- 只传哈希（如 `reviewed_evidence_sha256`/`evidence_sha256` 与登记一致但无文件）、
  不传文件、调用方自带 `evidence_read_result` dict、无注入存储时给定位符、
  存储读取失败/元数据任一不符、错字节：全部 `GateDenied`，状态保持
  `pending_review`；`decision="reject"` 无文件同样拒绝（不能无文件结案）。
- 记录实际验证哈希：授权 `reviewed_evidence_sha256`、来源新增
  `reviewed_evidence_sha256`（与 `reviewed_file_sha256` 分开）、资格
  `reviewed_evidence_sha256`、质检 `human_review_evidence_sha256`、第三方新增
  `third_party_reviewed_evidence_sha256`，均写重算/实际值而非复制登记值；
  返回值含 `verified_evidence_sha256` 与 `evidence_verification`
  （method/locator/store_id/version/read_at/reviewer/basis）。
- 每次验证尝试（成功与拒绝）写入 `evidence_verification_history`
  （review_kind/target/resource/reviewer/basis/登记哈希/验证哈希/method/
  locator/store/version/read_at/outcome/reason/时间），可经
  `evidence_verification_history(target_id)` 查询。
- gate 复检补齐：第三方 `none_confirmed` 须 claim approved 且验证哈希=检查材料
  登记哈希且审核人独立；来源 approved 须验证哈希=登记证据哈希；质检 approved
  须验证哈希为合法 SHA256 且审核人独立。篡改验证哈希即重新阻断。
- 保留：角色权限、独立审核人、不能自审、审核依据必填、证据历史、授权纪元
  递增与旧令牌/旧任务失效（V2.2 机制不变）。
- 旧库 fail-closed：V2.2 独立库被 V2.3 打开时自动补列并把全部旧批准
  （授权 valid、来源 approved+real、资格 approved、质检 approved、第三方
  none_confirmed）降回 `pending_review`（real 降回 unknown），纪元递增、旧令牌
  失效，须以实际字节/受控存储复审。`migrate_v21r_db` 保守迁移不变。

测试：`test_v23_evidence.py` 01–10（五类正例 + 哈希-only/无文件/字符串/空文件/
伪造读取结果/错字节/无存储定位符/存储八类元数据反例/旧库降级/独立性）；
V2.2 的 28 项以实际证据字节重放于 `test_v22_revision_regression.py`。

## 阻断二：测试 SHA 绑定

旧问题：V2.2 `run_all.py` 以 `S04_COMMIT_SHA` 环境变量覆盖 git HEAD，
子 JSON 只与该可伪造值比对；无测试前后 HEAD 复读。

新规则（`tests/run_all.py`）：
- `commit_sha` 恒为运行前实际 `git rev-parse HEAD`；HEAD 不可读 fail-closed
  非零退出（2）且不运行子测试。
- `S04_COMMIT_SHA` 若在环境中存在，必须与 HEAD 完全一致，否则非零退出（2）
  且不运行子测试、不写证据。
- 每套子进程以 `S04_RUN_ID/S04_COMMIT_SHA=HEAD/S04_RESULT_JSON` 隔离 staging
  运行；子 JSON 的 run_id/commit_sha 须与本轮一致，伪造 SHA 拒绝；报告中
  每套 `commit_sha/run_id` 记录子 JSON 实际值（另记 expected_*），伪造可见。
- 合并核对（`validate_final_report`）：最终报告 SHA=HEAD、run_id 一致、
  head_before=head_after=HEAD、套数=预期、每套 SHA/run_id/退出码 0/accepted、
  逐套 total、合并 total/passed/failed/blocked 求和且 FAIL=BLOCKED=0。
- HEAD 在子测试后重读（head_after）、最终校验时再读（head_final）、报告落盘后
  重读 JSON 再校验；期间 HEAD 变化整轮拒绝、总控非零退出。
- 原始日志头含 run_id/commit_sha/head_before/head_after/head_final。

测试：`test_v23_sha_binding.py` 01–08（环境不一致拒绝且不运行、一致允许、
环境缺省取 HEAD、子测试伪造 SHA 拒绝、期间 HEAD 变化拒绝、最终报告
SHA/套 SHA/run_id/退出码/计数篡改拒绝、git_head 与实际 HEAD 一致、
HEAD 不可读 fail-closed）；`test_run_all_robustness.py` 9 项保留。

## 回归

V2.3 新增 18 项 + V2.2 回归 28 项 + run_all 健壮性 9 项 + V2.1 修订回归 29 项
+ 原 V2.1 22 项 = 106 项，逐项 PASS/FAIL/BLOCKED 见 `evidence/test_results.json`。
