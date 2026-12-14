# 授权证据审核规范（V2.2）

## 1. 提交与审核拆开

| 阶段 | 接口 | 结果 |
|---|---|---|
| 提交授权 | `grant(rid, holder_id, permission, scope, evidence_ref, evidence_file_sha256, valid_from, valid_to, revoke_condition, actor)` | 证据状态恒 `pending_review`，gate 不通过 |
| 审核证据 | `review_authorization(authorization_id, reviewer, decision, basis, evidence_bytes?, reviewed_evidence_sha256?)` | 独立审核人批准后 `valid`，拒绝后 `rejected` |

- 提交时传 `evidence_status="valid"`（或任何非 `pending_review` 值）直接拒绝：不得自批。
- 只有持有 `authorization_reviewer` 权限、且与提交人不同的审核人可标 `valid`。无权限、提交人自审、依据为空均拒绝。
- 审核记录：审核人、审核时间、审核依据、被审证据文件 SHA256（`reviewed_evidence_sha256`）。出示证据字节时哈希必须与登记一致；声明的被审哈希不一致拒绝。

## 2. 每项授权必填与绑定

授权主体（`holder_id` 必须属于该资源，且 `authorization_subject_ref` 必须等于权利人 `identity_ref`）、权限（九项分别授权、互不推导）、范围 `scope` + `scope_permissions`（必须明确覆盖所申请权限，范围不匹配提交即拒绝）、证据引用、证据文件 SHA256（64 位小写 hex）、有效期 `valid_from`/`valid_to`（严格日期）、撤回条件、记录人、记录时间、版本号。

gate 复检（任一不满足拒绝并返回机读原因）：证据 `pending_review`/`rejected`、被审哈希 ≠ 当前证据文件哈希（证据被替换/篡改）、审核记录缺失、范围不覆盖、主体绑定不符、未生效/过期/已撤回、资源冻结、第三方未清理。

## 3. 历史与失效

- `authorization_history` 保留每次提交、审核、替换、撤回：旧/新状态、版本、操作者、原因、证据引用、证据文件 SHA256、证据状态、审核人、时间。
- 证据提交/替换/审核结果变更、第三方声明变更、来源证据变更均递增 `resource.auth_epoch` 并显式失效该资源全部未用 gate 令牌（`_gate_token.invalidated=1`）；待运行任务在 `run_job` 时复检纪元与 gate，旧令牌与旧任务不能骑旧证据继续。

## 4. 第三方 none_confirmed

- 提交 `declare_third_party(status="none_confirmed", ...)` 必须提供可复核检查材料：检查依据、证据引用、检查材料引用、检查材料 SHA256、检查方法（如全时长逐帧+音频检查）、检查范围（如全资源时长）。只有非空字符串不够，缺任一拒绝。
- 提交后有效状态仍 `pending_review`，gate 拒绝（`third_party_none_confirmed_claim_pending_review`）。
- `review_third_party`：独立 `third_party_reviewer`（≠提交人）审核，出示检查材料字节时哈希须一致；批准后才 `none_confirmed`，拒绝后回到 `pending_review`。审核人/时间/依据落库。
- `present` 立即阻断，须逐一登记第三方权利人（含 subtype）并分别授权。

## 5. 同名创作者/发音人

同名登记必须提供严格格式（依据记录审核人与证据引用）：

```
same_person_verified:reviewer=<审核人id>;evidence_ref=<证据引用>;evidence_sha256=<64hex>;basis=<非空依据>
```

reviewer 须持有 `identity_reviewer` 权限且独立于登记人。仅前缀 `same_person_verified`、只有冒号、空依据、缺审核人/证据引用/哈希、审核人无权限，全部拒绝。创作者授权永不自动代表发音人。

## 6. 审核权限管理

`admin` 由部署配置播种；只有 admin 可 `grant_reviewer_role`（依据+证据引用+证据 SHA256）/`revoke_reviewer_role`；admin 不能给自己授予审核角色；无 admin 时无人可批准（默认拒绝）。
