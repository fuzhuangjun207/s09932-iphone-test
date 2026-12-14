# V2.3 证据文件强制核验规范

## 适用接口（五类，统一 `_verify_evidence`）

| 接口 | 登记哈希 | 登记引用 | 字节参数 | 验证哈希落库 |
|---|---|---|---|---|
| `review_authorization` | `evidence_file_sha256` | `evidence_ref` | `evidence_bytes` | `authorization.reviewed_evidence_sha256` |
| `review_source_evidence` | `evidence_sha256` | `evidence_ref` | `evidence_bytes` | `source_evidence.reviewed_evidence_sha256`（新列） |
| `review_verifier_qualification` | `qualification_evidence_sha256` | `qualification_evidence_ref` | `evidence_bytes` | `verifier_identity.reviewed_evidence_sha256` |
| `review_audio_qc` | `evidence_sha256`（审核时声明） | `evidence_ref` | `evidence_bytes` | `qc_result.human_review_evidence_sha256` |
| `review_third_party` | `third_party_check_material_sha256` | `third_party_check_material_ref` | `check_material_bytes` | `resource.third_party_reviewed_evidence_sha256`（新列） |

五接口另统一接受 `evidence_locator`（第三方亦可 `check_material_locator`）、
`evidence_version`、`evidence_read_result`（传此参数即拒绝，见下）。

## 两种可接受的核验方式

1. **实际文件字节**：非空 `bytes/bytearray/memoryview`，重算 SHA256 必须等于
   登记哈希。哈希字符串、文本、空文件拒绝。
2. **可信受控证据存储读取**：存储只能在构造时由部署配置注入
   `Registry(evidence_store=..., evidence_store_id=...)`（callable 或带
   `read`/`read_evidence` 的对象），不是逐请求参数。审核传受控定位符，
   存储读取结果必须同时满足：
   - `locator` 与所传定位符相同；
   - 读取成功（`ok/read_success/success=True` 或 `status` 为成功值）；
   - `actual_sha256` 为合法 SHA256 且等于登记哈希；
   - `version` 非空；若审核传 `evidence_version` 须一致；
   - `read_at` 为合法 ISO 时间且不超前于当前 5 分钟以上；
   - `reviewer`、`basis` 与本次审核人、审核依据完全一致；
   - `evidence_ref` 与登记引用完全一致；
   - 若返回 `content` 字节，重算 SHA256 须等于 `actual_sha256`。
   任一不满足、读取抛错、对象不存在、无注入存储时传定位符：拒绝。

两者都给时须互相一致。调用方自带 `evidence_read_result` dict 永远不被信任
（可伪造），传即拒绝。只传哈希、不传文件同样拒绝。以上拒绝均保持
`pending_review`，含 `decision="reject"` 无文件时亦拒绝结案。

## 记录与复检

- 落库验证哈希为重算/实际值；返回值 `verified_evidence_sha256` +
  `evidence_verification{method,locator,store_id,evidence_version,read_at,reviewer,basis}`。
- 每次尝试写 `evidence_verification_history`（成功 `verified` / 拒绝 `rejected`
  + 机读原因），历史不删除。
- gate/状态复检验证哈希与登记哈希一致、审核人独立；篡改即阻断。
- 角色权限、独立审核人、不能自审、依据必填、授权纪元与令牌失效保留 V2.2 规则；
  权限/独立性校验在证据核验之前，证据核验在批准生效之前。
- V2.2 旧库打开即降级全部旧批准为 `pending_review`，须复审（见变更说明）。
