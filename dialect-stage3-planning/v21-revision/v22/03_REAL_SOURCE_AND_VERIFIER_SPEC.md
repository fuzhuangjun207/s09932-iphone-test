# 真实来源规范 + 母语核验规范（V2.2）

## 1. 真实来源：声明 ≠ 生效

- `register_resource(data_class="real")` 只登记声明：`claimed_data_class=real`，有效 `data_class=unknown`，`data_class_status=pending_review`。数据库触发器禁止插入或直改有效 `data_class='real'`。
- `synthetic` 是安全降级，登记即生效、永不进 D、不可升级为 real；`unknown` 永不进 D。
- 测试夹具必须 `is_test_fixture=True` 标注（默认标签 `TEST_FIXTURE_NOT_REAL_DATA`），统计单列，永不计入真实语料/批准真实数。

## 2. 来源证据登记与审核

`submit_source_evidence` 必填：来源类型（`rights_holder_provided`/`platform_authorized_intake`/`institution_archive`/`government_public`/`university_research`/`broadcast_archive`/`other_documented`）、原始资源标识、取得方式、授权证据引用、文件 SHA256、证据引用、证据 SHA256、登记人；可选文件版本标签、原始文件派生记录 ID、是否测试夹具。状态 `pending_review`，有效分类不变。

`review_source_evidence`：独立 `source_reviewer`（≠登记人）审核，记录审核人/时间/依据/被审文件 SHA256。批准前强校验绑定：证据属于该资源、文件 SHA256 等于资源当前原始文件（`content_sha256`）、派生 ID（若给）等于当前原始文件派生记录。来源哈希不匹配、资源尚无接收文件、证据字节哈希不匹配，均拒绝批准。批准后有效分类才变 `real`（经单次守卫行），`data_class_history` 记录旧/新分类与状态、依据、操作者、审核者、来源证据 ID。

`invalidate_source_evidence`：独立审核人使证据失效时，有效 `real` 降回 `unknown/pending_review`，历史保留，纪元递增，导出复检阻断。

D 条件（转换与导出时均复检）：有效 `real` + 仍有已批准且仍绑定当前文件版本的来源证据 + 方言点已确认 + 核验与质检全满足 + 核心链/标注/训练授权证据已审核有效。

## 3. 母语核验人身份与资格

`register_verifier_identity` 必填：核验人标识、姓名、身份依据、资格依据、资格证据引用、资格证据 SHA256、方言点范围、提交人。资格状态 `pending_review`；凭参数自称母语者/合格无效。

`review_verifier_qualification`：独立 `verifier_qualification_reviewer` 审核（不得为提交人或核验人本人），记录审核人/时间/依据/被审证据哈希；证据字节哈希不匹配拒绝。身份资格未审核（pending/rejected）不得进 C/D。

## 4. 核验记录绑定

`add_verification` 必填并校验：已登记核验人身份 ID（伪造/未登记拒绝）、确认方言点（非 unknown）、IPA/声调/普通话释义完成标记、核验材料引用 + 材料 SHA256、核验范围、方言点、核验时间、音频派生 ID + 音频 SHA256（必须等于资源当前授权接收音频，错误音频版本提交即拒绝）。提交经 `annotate` gate。

C/D 复检（`_verification_reasons`）：资格已批准、被审资格哈希一致、方言点在资格范围内、材料引用/哈希齐全、范围/时间齐全、IPA/声调/释义齐全、音频派生 ID/SHA256/版本仍为当前版本。材料缺失、版本不匹配、资格未过、范围不符，任一拒绝 C/D 并给出机读原因。音频变更后旧核验自动 stale，须对新音频重新核验。
