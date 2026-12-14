# 来源授权与发音人同意说明（S04 第二阶段整改，schema v2）

状态：数据库层强制已落地并有合成数据反向测试；**尚未采集真实语料、未有真实
发音人签署、未训练**。本文件不构成法律意见，正式采集/商业/训练前须法律与
伦理审查。数据库只能校验授权记录的范围/期限/复审状态齐全，不能核验外部
证明文件真伪或签署人权限——那是登记与复审流程的责任。

## 1. 来源授权：已知 ≠ 权利确认

- `data_source` 只登记来源已知信息。`authorization_proof` 非空**不构成授权**。
- 权利确认以 `source_authorization` 记录为准：许可名、证明引用、五范围
  （文字/录音/商业/AI训练/再分发，每范围 `allowed/forbidden/unknown/
  needs_application`）、状态、复审状态、有效期、授权人、依据，缺一不可。
- 只有 `status=granted + review_status=approved + 未撤销 + 在有效期内 +
  对应范围=allowed`，且来源层 `license` 非空、`rights_status=confirmed`、
  未撤销/未到期，语料才进相应用途可用集。商业与再分发另查来源层
  `commercial_use/redistribution=allowed`（双层，任一层 unknown/forbidden/
  needs_application 即不进相应用途集）。
- B 级入库即要求有效文字授权；C 级只要求来源已知（`source_id+point_id`），
  权利未确认时只进 `candidate_corpus`，`corpus_rights_state` 明确区分
  `source_known` 与 `rights_confirmed_text`。
- `authorization_status='granted'` 不能手动改出：插入或更新置 granted 时
  触发器核查真实授权记录范围 + 发音人文字同意，无则拒绝。A 级升级同理，
  另须当地核验 `correct`。
- 来源/授权撤销或到期、同意撤回或到期：可用视图联查即时自动退出，
  不依赖同步语料行。撤销不可逆。
- 授权或来源权利字段任何变更：必须先设 `session_context.actor/basis`，
  触发器记录前后值/操作者/时间/依据入 `audit_log`，入
  `authorization_review_queue`，且授权置 `pending_review`——复审通过前
  不生效（fail-closed）。复审结论同样审计并结案队列。

## 2. 发音人同意五范围独立

| 范围 | 字段 | 无此范围的后果（数据库层） |
|---|---|---|
| 文字 | `scope_text` | 不进 `usable_text_corpus`；以 granted 入库被拒；入文字用途集被拒 |
| 录音 | `scope_audio` | 音频登记被拒；不进 `usable_audio` |
| 商业 | `scope_commercial` | 不进 `usable_commercial_corpus`；入商业用途集被拒 |
| AI训练 | `scope_ai_training` | 不进 `usable_training_corpus`；入训练用途集被拒 |
| 再分发 | `scope_redistribution` | 不进 `usable_export_corpus`；入导出用途集被拒 |

- 默认全否、逐项勾选；五范围全空的同意记录禁止登记；同意不存在、已撤回
  或已到期，一律不进任何可用集。
- 范围互不推导：`scope_audio=1, scope_text=0` 只进音频集，不进文字集
  （音频可用不要求文字范围，但要求录音同意 + 来源录音授权 + 质量 pass）。
- 公开数据集语料无发音人时不查同意，但仍须来源授权对应范围。
- 撤回：置 `withdrawn_at`（须操作者+依据）后文字/音频/商业/训练/导出
  全退出，自动建墓碑，撤回不可逆、撤回后范围不可再改。

## 3. 用途集与覆盖口径

- 用途集成员表 `dataset_membership` 入集触发器逐项查对应可用视图，
  无范围授权在数据库层被拒绝入集，不是仅靠视图看不见。成员在撤回/撤销
  后可能变 stale，质量检查器 DB 模式会列出待清理成员。
- 覆盖统一从可用视图取：`point_coverage` 条数口径区分候选/建档/真实
  （可用 A/B）/核验（可用 A）/录音/商业/训练/导出；`coverage_summary`
  点数口径一律 `COUNT(DISTINCT point_id)`，区分候选点/建档点/真实点/
  核验点/录音点。质量检查器条数与点数分开报告。

## 4. 审计、墓碑与恢复

- `audit_log`/`record_version_log` append-only：普通 UPDATE/DELETE/直写
  插入被触发器拒绝；语料增/改/升级/撤回、授权/同意/音频/墓碑/用途集
  变更自动留痕（前后值、操作者、UTC 时间、依据）。语料每次更新必须
  `version=version+1`。
- 墓碑 `data_deletion_log` 状态只能
  `pending -> primary_deleted -> backup_purged -> verified` 单向推进，
  跳级/回退/改实体/删除被拒；各阶段时间戳与复核人必填。
- 恢复备份：开放读取前必须先用 `tools/replay_tombstones.py` 导出主库
  墓碑并重放到恢复库，`tombstone_violations` 为空、写
  `backup_restore_log` 后才可开放。已墓碑 ID 重新插入被拒，防复活。
- 局限：拥有数据库文件写权限者可绕过触发器。生产须最小权限、审计
  外送/WORM、备份加密与双人审批，本 schema 不宣称防特权篡改。

## 第二轮补充: 精确绑定与权利变更失效 (v3)

- 有发音人语料必须绑定自己的 consent_id, granted/B 语料必须绑定
  自己的 source_authorization_id; 空绑定不得借用同一发音人/同一来源
  的其他同意/授权记录 (视图与触发器均只认精确 ID)。C 级候选可暂无
  授权记录, 但永不进可用集, 置 granted/升级前必须补绑。
- 来源 license/proof/rights_status/有效期/撤销变更 -> 五用途全部
  pending 退出; commercial_use/redistribution/scope_* 变更 -> 只退
  出对应用途。复审批准逐用途清除 pending 后才恢复, 且恢复后仍须
  满足该用途的实际授权范围 (批准不等于授权)。
- speaker 墓碑: 视图层立即排除全部关联语料/音频;
  tombstone_violations 检出未传播关联; 备份重放传播到全部
  consent/corpus/audio 并逐实体建墓碑; 已墓碑发音人不得以同 ID、
  新同意、新语料或换绑方式复活。

## license_text_ref 失效整改 (v4)

- `license_text_ref` 是许可证文本引用, 与 license_name/proof_ref 同为
  实质权利字段: 单独变更(值->值、NULL->值)即五用途全部 pending
  退出可用集, 入复审队列(affected_scopes=全部五用途), 审计保存
  变更前后引用。`granted_by`/`supersedes_auth_id` 同理。
  复审批准必须是独立操作(不得与权利变更同批清除 pending),
  拒绝不恢复, 批准后仍须满足真实授权范围。

## 复审批准与 pending 解除强制绑定 (v5)

- 权利变更按受影响用途逐行入复审队列(一行一用途), 并生成新的
  `pending_cycle`; 全用途实质权利变更同时把实体 `review_status`
  置 `pending_review`(单用途 scope 变更不撤销无关用途)。
- 清除某用途 pending 必须同时满足: session actor+basis; 本次更新
  不含权利变更、review_status 变更或 pending_cycle 变更(独立步骤);
  实体 `review_status='approved'`; 当前 pending_cycle 该用途最新
  复审队列行已 `resolved` 结案且结案人/时间/依据齐全。仅有
  actor/basis、review_status 为 pending_review/rejected、队列为
  pending/in_review/rejected、或借用旧周期 resolved 行, 均被数据库
  触发器拒绝。data_source 与 source_authorization 两层同规则。
- 队列 resolved 结案本身须 actor+basis+结案人/时间/依据, 且实体
  review_status 已先 approved; 队列行只能以 pending 入队并绑定实体
  当前周期与 pending 用途, 身份字段不可改, 终局不可改判。拒绝后
  重新复审须新建队列行。五用途逐行审批、逐行恢复, 一用途获批
  不恢复其他用途; 批准后仍须满足实际授权范围/有效期/撤销状态/
  来源权利/发音人同意(可用视图继续把关)。

## 单用途复审凭证 (v6, fix5)

- 每用途独立周期与状态: `pending_cycle_<purpose>` /
  `review_status_<purpose>`(data_source 与 source_authorization 两层)。
  任一权利字段变更(含单用途 `scope_*`、`commercial_use`、
  `redistribution`)只推进受影响用途的新周期、置其 pending 与逐用途
  `pending_review`, 并把实体汇总 `review_status` 置 `pending_review`;
  未受影响用途的周期/状态/队列/凭证不受影响(不误伤、不借用)。
  可用视图按逐用途状态把关, 汇总 `review_status` 不再是批准依据。
- 批准凭证 `review_approval`: 绑定实体、队列行、当前逐用途周期与
  用途, 含批准人/日期/依据; 只能针对当前周期当前 pending 用途的
  未结案队列行创建, 批准人/依据须与 session actor/basis 一致、日期
  为当日、批准人不得为该周期权利变更人且依据不得与权利变更依据
  相同(批准与权利变更不得同批/同一人); 凭证不可改/删, 一队列行
  一凭证, 创建入审计并把逐用途状态置 `approved`(不自动清 pending)。
- 队列 `resolved` 必须有绑定本队列行/当前周期/该用途的凭证, 且
  结案人/时间/依据与凭证完全一致; 旧周期批准、旧汇总
  `review_status='approved'`、手动汇总 approved(有 pending 时被拒)
  均不能结案。清 pending 必须有本周期本用途凭证 + 队列已 resolved,
  且为独立后续操作(session basis 不同于凭证依据, 同一更新不含
  权利/review/周期变更)。拒绝后重新复审须新建队列行再发凭证。
- 批准不等于授权: 恢复仍须满足真实授权范围/有效期/撤销/来源权利/
  发音人同意(可用视图继续把关)。

## v7 (fix6): 内部权限开关信任边界
`session_context.internal_audit_write` 不再可由普通 SQL 设置: 可信连接
authorizer 拒绝外部 SQL 改内部字段/直写审计/改队列身份与逐用途周期状态/
执行 DDL; 未经可信连接打开时 schema 守卫因宿主函数缺失 fail-closed。
详见 `tools/trusted_connection.py` 与 `FIX6_REPORT.md`。真实方言数据仍为 0。

## fix7 初始化与运行时连接安全边界
普通运行时连接无初始化窗口: `connect()` 不接受 schema/SQL 参数,
打开即锁定 authorizer 并校验完整初始化, 否则拒绝。初始化是独立
运维步骤 (部署环境变量授权 + 固定 schema 哈希 + 原子建库 + 不
返回连接), 普通调用方经运行时连接无法开启初始化权限, 也无法在
初始化阶段执行 DROP TRIGGER/改内部标志/直写审计/改 pending_cycle。
能设置部署环境、执行运维代码或直接写数据库文件者为特权人员,
本机制不宣称防御其篡改。真实方言数据仍为 0。

## fix8 初始化权限边界

数据库初始化/迁移只能由独立运维账号经 Unix socket 初始化服务
执行 (peer UID 校验), 环境变量不构成认证. 运行时账号不能通过
设置环境变量、导入模块、调用函数或普通 SQL 获得初始化权限.
拥有运维账号/DB 文件写权限/宿主程序替换权者为特权人员, 本
机制不宣称防御其篡改.
