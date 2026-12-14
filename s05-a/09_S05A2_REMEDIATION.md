# S05-A.2 独立审查整改

基线：`s05-a1-remediation` b9d705f9a714d60b3e43525b71679f6bddc49164。整改分支 `s05-a2-remediation`。不修改 dialect-stage2-fix16、dialect-stage3-planning、gh-pages、deploy-candidate-v79、schema v7、S04 V2.1–V2.4 历史文件；不下载真实平台音视频、不联系创作者/说话人/机构、不发送授权申请、不购买数据、不真实训练、不合并部署。真实数据统计为 0，夹具不计入。不宣布通过，等待 GPT 审查。

## 1. claimed 身份不得误计 confirmed

身份状态三级：

- `unknown`：无创作者显示名，身份未知。
- `claimed`：仅自声明显示名，**未经独立核验**（待核验）。登记时有显示名默认即 `claimed`。
- `confirmed`：有独立身份核验证据。只能通过 `confirm_creator_identity(resource_id, evidence_id, reviewer, basis)` 达成：证据记录真实存在、属于当前资源、类型为身份核验类（`creator_identity` / `identity_verification` / `official_account_verification` / `institution_identity` / `creator_identity_verification`）、已独立审核批准、非 hash-only、非合成夹具证据，且身份审核人独立于证据提交人/资源提交人/创作者本人。

规则：

- 登记时自声明 `confirmed` 直接拒绝；`identity_basis` 只是备注字符串，**不能只填字符串就算核验**，必须关联真实证据记录（`identity_evidence_id`）。
- 有效身份判定 `effective_identity_status()` 每次重算证据绑定；旧数据/直插行只有字符串依据的 `confirmed` 一律降级为 `claimed`。
- `independent_source_analysis()` 只有有效 `confirmed` 分组计入 `confirmed_independent_source_count`；`claimed` 计入 `claimed_identity_group_count`（待核验），`unknown` 计入 `unknown_identity_group_count`，两者合计 `pending_identity_verification_group_count`，均不计已确认。
- 配对 `confirmed_distinct` 要求双方均有效 `confirmed` 且身份证据不同；`claimed+claimed`、`claimed+confirmed`、`unknown+claimed` 均为 `unknown_identity`，不得仅凭显示名判断独立。`claimed+confirmed` 时已确认数只计 confirmed 一方（1），不能确认多来源佐证。
- 身份审核撤销 `revoke_creator_identity()` 或身份证据撤回/失效后，重新计算独立来源统计，依赖该身份的交叉验证结论自动降级为 `unknown / pending_review`；审核时亦实时重算，不认过期计数。

## 2. 语音比对双方证据绑定

`add_speech_comparison()` 每次真实比对明确 `resource_a_id / resource_b_id`，并分别绑定 `evidence_a_ids / evidence_b_ids`（旧 `evidence_ids` 平铺列表按证据所属资源拆分，仍逐侧校验）：

- A 须有属于 A 的已批准语音/标注证据，B 同理；证据必须属于当前一侧资源，不能用对方或第三方资源证据替代；同一证据/同一资源证据供双方拒绝；缺任意一方拒绝真实比对且拒绝 `speech_verified`，不得因任意一方有批准证据就认为整个比较有支撑。
- 类型必须符合比较类型：转写比较须转写证据（`speech_transcript` 等）；声母/韵母/声调比较须标注证据（`phonetic_annotation` 等）；词汇对应须词汇标注证据；音频特征比较须真实合法音频特征来源（`audio_feature` 证据）及提取版本（`extractor_version`），缺提取版本拒绝。
- `synthetic_fixture` 证据不能进入真实语音验证；合成夹具比对标注 `synthetic_fixture`，不计真实、不能 `speech_verified`。待审核（pending）/hash-only 证据拒绝。
- 双方证据均有效才允许进入待审核（`status=pending_review`）；保存每方证据 ID、SHA256、资源 ID、来源链接（`source_url`，缺省为资源原始链接）、内容版本（`content_version`，缺省为证据 SHA256）、证据类型、提取版本与比较方法版本（`evidence_binding` 快照 + `method_version`）。
- `speech_verified` 审核时重新校验双方绑定（旧数据/直插的一侧证据行同样被拒）；证据撤回/失效（`revoke_evidence()` 或审核拒绝）后相关比对标记 `invalidated`，结论重新审核/降级为 `unknown / pending_review`。

## 3. 审核人身份生产限制（仅隔离测试）

当前 `reviewer` / `submitted_by` 主要是**字符串**，自审检查只是字符串相等比较，可被冒充，**不是真实身份认证，仅限隔离测试**，不得宣传为生产级可信身份（代码常量 `REVIEWER_IDENTITY_LIMITATION`，`production_grade_trusted_identity=False`，生产统计中一并暴露）。本轮不开发真实账号系统。

生产接入要求（上线前必须完成）：

1. **认证账号**：OIDC/SSO 登录、多因素认证、审核人身份核验（实名/机构归属），审核动作绑定认证账号 ID 而非显示名字符串。
2. **角色权限**：RBAC 最小权限，按审核类型（证据/身份/授权/许可证/交叉验证）分别授权，禁止越权批准。
3. **独立审核**：职责分离由账号体系强制执行——提交人、证据提交人、权利人、审核人不得为同一认证账号，系统层面拦截而非字符串比较。
4. **操作日志**：不可篡改的审计日志绑定账号、动作、证据哈希与时间，支持事后追溯与复核。
5. **账号撤销**：账号停用/离职/权限回收须即时生效，会话与令牌同步撤销；被撤销账号的历史批准须触发重新审核。
6. **权限审计**：定期权限审计与审核资格复认证，异常批准（批量、越权、自审尝试）告警与冻结。

## 测试

保留原 S05-A 与 S05-A.1 全部套件（夹具按新身份/双方证据语义更新，意图不变：claimed 不再计 confirmed、确认身份改走证据绑定、语音比对改双方证据），新增 `tests/test_s05a2_remediation.py` 18 项专项覆盖两阻断与全部拒绝路径，已加入 `tests/run_all.py` 全量回归。证据绑定实际 Git HEAD（见 evidence/ 与交付报告）；生产真实统计为 0。
