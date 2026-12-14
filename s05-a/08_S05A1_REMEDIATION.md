# S05-A.1 独立审查整改

基线：`s05-a-dialect-discovery` 1d22680c8c99762752bd306921b493d14eae0e67（父规划基线 ee04379f0d1f794a728fb19d4cae558148b55a50）。整改分支 `s05-a1-remediation`。不修改 dialect-stage2-fix16、dialect-stage3-planning、gh-pages、deploy-candidate-v79、schema v7、S04 V2.1–V2.4 历史文件；不下载真实平台音视频、不联系任何人、不发申请、不购买、不训练、不合并部署。真实数据统计为 0，夹具不计入。不宣布通过，等待 GPT 审查。

## 1. record_authorization() 证据绑定
- 证据提交时声明 `grantor_type` / `grantor_label` / `covered_scopes`（`submit_evidence` 新参数；`auth_<grantor>` kind 可推断类型，但覆盖范围必须显式声明）。
- `record_authorization()` 对 granted / not_applicable 强制校验（`_validate_evidence_binding`）：evidence_id 真实存在、属于当前资源、已独立审核批准（审核人 ≠ 提交人/记录人/授权人）、证据权利人类型与授权人类型一致、标签一致、覆盖范围覆盖全部申请 scope、同一证据未被其他授权绑定。任一不满足拒绝并审计。
- 创作者证据不能冒充说话人、第三方不能冒充创作者（反之亦然）；无关证据（如 license_text）不能支撑授权；同一无关/同一证据重复绑定多权利人被拒。
- Gate B 重新校验全部绑定，旧数据/直插行缺证据或绑定无效不能进 B。

## 2. 说话人 AI 训练权限拆分
- 说话人 scope 分别检查：`personal_info_processing`、`ai_training`、`audio_extraction`、`transcription`、`commercial_use`、`public_display`、`redistribution`（`SPEAKER_D_SCOPES`，`speaker_scope_status()` / `assert_speaker_scope_allowed()`）。
- 创作者 ≠ 说话人；个人信息同意 ≠ 声音/个人信息 AI 训练同意；许可证不能代替说话人任一 scope。任一说话人 scope 未授权禁进 D（保守生产门禁：非商用-only 资源在商用/展示/再分发未明确前停留在 C）。
- 声音克隆 `voice_cloning`、合成音色 `synthetic_voice_timbre`、对外声音生成 `external_voice_generation` 为说话人专属单独用途授权，`ai_training` 不蕴含，创作者/第三方不能代授（`assert_voice_purpose_allowed()`）。

## 3. 真正跨平台交叉验证
- 区分元数据一致与语音一致：无真实语音证据时最高结论 `metadata_consistent`；`confirm_speech_verified` 无合格语音证据直接拒绝。
- 每项语音对照（`add_speech_comparison`）关联具体两个资源、原始来源（original_source_a/b）、独立性依据、证据 ID 与证据来源；交叉验证 items 逐资源记录原始来源/独立性依据/身份状态/是否原创/搬运指向。
- 支持转写文本对照、词汇对应（词→方言形式）、声母/韵母/声调标注对照（逐维度一致率）；预留版本化音频特征接口 `AudioFeatureComparator`（基类拒绝伪造判断，`CosineAudioFeatureComparator` v1 仅比较调用方提供的特征向量）。
- 自动判断留置信度、方法名+版本、证据来源；`speech_verified` 还须 ≥2 确认独立原始来源、无冲突、置信度 ≥0.6、已批准证据绑定被对照资源、独立人工审核。人工构造测试音频/文本标注 `synthetic_fixture`，只能得到 fixture 状态，不计真实、不能 speech_verified。

## 4. 独立来源统计
- 配对分类：`confirmed_distinct` / `confirmed_same` / `unknown_identity` / `possible_repost` / `same_creator` / `same_speaker`（`independent_source_analysis()`，含 pair 计数与分组明细）。
- 未知身份不算确认独立来源（`independent_source_count` 只计确认数）；搬运多平台只算一原始来源；同创作者（含同名）跨平台不自动算两独立来源；同一说话人只算一来源。
- 资源新增身份字段：`creator_identity_status`（unknown/claimed/confirmed，confirmed 须 identity_basis）、`original_source_ref`、`repost_of_resource_id`。

## 5. 许可证逐用途判断
- `evaluate_license()` 返回逐用途 `permissions`：下载保存 / 转写 / 修改标注 / 音频提取 / AI 训练 / 商用 / 公开展示 / 再分发分别判断，不统一映射训练权限（如 ND 可逐字下载/再分发但不可转写/标注/训练；NC 可非商用训练但不可商用）。
- CC-NC / SA / ND / 自定义 / 含第三方语音（`contains_third_party_voice`）标记 `manual_review_required` + 原因；人工审核批准时须显式 `conditions_acknowledged=True`，否则拒绝。
- 许可证不证明上传者有权授权所有说话人声音：`license_proves_uploader_authority_over_speakers=False`；商用/AI 训练等用途同时要求说话人对应 scope（`assert_use_allowed()` / `assert_commercial_use_allowed()`）；含第三方语音的下载记录在说话人未授权对应用途时拒绝。

## 测试
保留原 S05-A 全部套件（夹具按新绑定/说话人 scope 更新，意图不变），新增 `tests/test_s05a1_remediation.py` 22 项专项（含全部拒绝路径），已加入 `tests/run_all.py` 全量回归。证据绑定实际最终 Git HEAD（见 evidence/ 与交付报告）；生产真实统计为 0。
