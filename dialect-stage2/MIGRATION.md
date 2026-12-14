# Schema v1 -> v2 迁移说明（S04 第二阶段整改）

基线：`dialect-stage2` 分支 `fe5f1b8619c664288ac222d15ea4304b308b1d51`
（schema v1）。本整改在独立分支 `dialect-stage2-fix` 上进行，未改
gh-pages、未部署、未覆盖 v79、未覆盖历史证据文件（旧证据对应 v1 schema
哈希，保留原样；新证据用新文件名）。

## 变更总览

新增表：`schema_version`、`session_context`、`source_authorization`、
`audit_log`、`authorization_review_queue`、`dataset_membership`、
`backup_restore_log`。
新增列：`data_source.rights_status/revoked_at/expires_at`；
`consent_record.scope_redistribution/expires_at`；
`corpus_record.consent_id/source_authorization_id`；
`record_version_log.before_json/after_json`（change_type 增加 `upgrade`）。
`audio_file.consent_id/speaker_id` 改为 NOT NULL。
新增视图：`usable_text_corpus`（`usable_corpus` 为其别名）、
`usable_commercial_corpus`、`usable_training_corpus`、`usable_export_corpus`、
`candidate_corpus`、`archived_corpus`、`corpus_rights_state`、
`tombstone_violations`；`point_coverage/coverage_summary/grade_stats`
口径重做（条数/点数分开，全部从可用视图取）。
触发器由 6 个增至 50+：授权/同意五范围、granted 与 A 升级核查、审计
append-only、墓碑状态机、用途集入集、物理删除拒绝等，见 schema.sql 注释。

## 迁移步骤（fail-closed，不自动继承 v1 可用状态）

v1 库没有真实授权记录，v1 的 `authorization_status='granted'` 与
`authorization_proof` 非空在 v2 下**不构成授权**。因此不提供原地
ALTER 脚本冒充迁移；按以下顺序重建：

1. 备份 v1 库并导出墓碑/撤回清单（v1 `data_deletion_log` + withdrawn
   语料/音频 + 已撤回同意），恢复/重建后先重放（见下）。
2. 用 v2 `schema.sql` 建新库，连接须 `PRAGMA foreign_keys=ON;
   PRAGMA recursive_triggers=OFF;`，写事务前设
   `session_context.actor/basis`。
3. 导入行政区划/分类/方言点/发音人；同意记录补 `scope_redistribution`
   （v1 未采集该范围时填 0，不得推导为 1），范围全空者不得导入为有效同意。
4. 逐来源登记 `source_authorization`（许可、证明、五范围、有效期、
   授权人、依据），经复审 `approved` 后，来源层置
   `license/rights_status=confirmed` 及商业/再分发四态。未登记者
   权利保持 unknown，相关语料只进候选集。
5. 语料以 B/C、`authorization_status='pending'` 导入（A 不得直插；
   B 须先有有效文字授权），核对 `consent_id/source_authorization_id`
   关联；授权齐全后再置 granted；有 correct 核验记录者再升级 A。
   每次更新 `version=version+1`。
6. 音频须有 `scope_audio=1` 的有效同意与来源录音授权才可登记。
7. 重放第 1 步墓碑清单，确认 `tombstone_violations` 为空；跑
   `tools/dialect_quality_check.py --db <库>` 与三套测试留证据。

## 备份恢复

```bash
python3 tools/replay_tombstones.py export <主库.sqlite> tombstones.json
# 恢复旧备份到 restored.sqlite 后、开放读取前:
python3 tools/replay_tombstones.py replay restored.sqlite tombstones.json <操作者> <依据>
# 退出码非 0 或 tombstone_violations 非空: 不得开放读取
```

## 应用适配要点

- 读产品数据只读可用视图，不直读 `corpus_record`；商业/训练/导出分别
  读对应视图或经 `dataset_membership` 入集。
- 覆盖展示区分条数与点数、候选/建档/真实/核验/录音，不得用建档或
  候选冒充真实覆盖。
- 审计时间 UTC；`actor='unattributed'` 的审计行须在质量检查中清零
  （授权类变更无操作者已被触发器拒绝）。

## Schema v2 -> v3 (第二轮补充整改, dialect-stage2-fix2)

- 新增列: `data_source.pending_*` / `source_authorization.pending_*`
  (五用途复审待定标记, 默认 0)、`corpus_record.corpus_origin`
  (默认 public_dataset; 有发音人须 speaker_field, 无发音人须
  public_dataset/legacy/ai_draft 显式类型)、
  `authorization_review_queue.affected_scopes`。
- 存量库迁移: 先备份并导出墓碑; 加列后逐条回填 corpus_origin
  (speaker_id 非空 -> speaker_field); 检查精确绑定违规
  (speaker 无 consent_id、granted/B 无 source_authorization_id、
  consent/auth 与 speaker/source 不匹配) —— 违规行不得靠借用同主体
  其他记录修复, 须补绑真实对应记录或撤回; 再重建视图/触发器
  (以 v3 schema.sql 为准), 重放墓碑, 跑质量检查器与四套测试。
- 权利变更语义: 来源/授权实质权利字段变更按受影响用途置 pending,
  对应用途立即退出可用集; 复审批准是单独一步清除 pending
  (须操作者+依据), 拒绝则不清除。商业字段变更不撤销文字等无关用途。

## Schema v3 -> v4 (license_text_ref 失效整改, dialect-stage2-fix3)

- 无新增列。`source_authorization.license_text_ref`、`granted_by`、
  `supersedes_auth_id` 纳入实质权利字段: 任一变更 -> 五用途 pending
  立即退出可用集 + 复审队列(affected_scopes=全部五用途) + 审计保存
  变更前后引用; 复审批准须独立一步清除 pending, 拒绝不恢复,
  批准后仍须满足真实授权范围。`data_source.authorization_proof`
  变更审计补齐前后引用。存量库只需重建相关触发器(以 v4 schema.sql
  为准), 无数据回填; 重建后跑 fix3 与四套旧测试。

## Schema v4 -> v5 (复审批准与 pending 解除绑定, dialect-stage2-fix4)

- 新增列: `data_source.review_status`(默认 pending_review)、
  `data_source.pending_cycle`、`source_authorization.pending_cycle`、
  `authorization_review_queue.cycle_id`。
- 存量库迁移: 先备份并导出墓碑; 加列后, 存量 pending=1 的实体须
  人工核定当前周期并逐用途补建 pending 复审队列行(cycle_id 与实体
  pending_cycle 一致), 不得直接清 pending 或借旧队列行结案;
  review_status 按实际复审结论回填, 无结论保持 pending_review。
  再重建视图/触发器(以 v5 schema.sql 为准), 重放墓碑, 跑质量
  检查器与 fix4 及五套旧测试。
- 语义变更: 复审队列由一行多用途改为逐用途一行; 清 pending 强制
  绑定 review_status=approved + 当前周期该用途队列 resolved 结案,
  仅 actor/basis 不再足够; 权利变更、复审批准、pending 解除三者
  必须分步执行。

## Schema v5 -> v6 (单用途复审凭证, dialect-stage2-fix5)

- 新增表 `review_approval`(逐用途审批凭证, 不可改/删, 一队列行一凭证);
  新增列: 两实体各 `pending_cycle_<purpose>` 与
  `review_status_<purpose>`(五用途), 队列 `created_by/created_basis`,
  `session_context.scratch_cycle`(触发器内部)。
- 设计选择: 逐用途周期而非实体单周期推进。单用途变更只推进受影响
  用途周期, 未受影响用途旧队列/凭证继续有效; 凭证同时绑定
  queue_id+cycle_id+purpose+实体, 旧周期凭证不能结案新队列、不能清
  新 pending。汇总 `review_status` 任一权利变更即置 pending_review,
  但可用视图改按逐用途状态把关, 故单用途变更不误伤其他用途;
  手动汇总 approved 在任一用途 pending 时被拒, 不能替代凭证。
- 存量库迁移: 先备份并导出墓碑; 加列/加表后, 存量 pending=1 用途须
  人工核定并回填其 `pending_cycle_<purpose>`(与现有队列行 cycle_id
  一致)与 `review_status_<purpose>='pending_review'`, 队列行回填
  `created_by/created_basis`(权利变更人/依据, 无记录者不得发凭证,
  须重新入队); 无 pending 用途逐用途状态按汇总 review_status 回填。
  不得为存量已 resolved 队列补造凭证冒充本周期批准。再重建视图/
  触发器(以 v6 schema.sql 为准), 重放墓碑, 跑质量检查器与 fix5
  及六套旧测试。
- 语义变更: 批准流程变为 凭证 -> 队列 resolved(结案人/时间/依据与
  凭证一致) -> 独立清 pending(basis 不同于凭证依据); 批准人不得为
  权利变更人。SQLite 触发器无法识别事务提交边界, "同批"以同一语句
  及同一操作者/依据强制分离; 每一步均由触发器顺序校验。

## v6 -> v7 (fix6 内部权限信任边界)
- 新增 `tools/trusted_connection.py`: 应用访问数据库的唯一受支持入口。
  宿主注册函数 `dialect_trusted_connection()` 并安装 connection
  authorizer, 区分普通外部 SQL (trigger_or_view_name 为空) 与触发器
  内部写入。普通 SQL 不能改 `session_context.internal_audit_write/
  scratch_cycle`、不能增删 session 行、不能直写 audit_log/
  record_version_log、不能改队列身份字段、不能改 pending_cycle*/
  review_status_<purpose>、不能改删 review_approval、不能执行 DDL/
  ATTACH/危险 PRAGMA 拆守卫。拒绝为 SQLITE_DENY (DatabaseError:
  not authorized), 语句不执行。
- schema 新增 session 守卫触发器引用宿主函数: 未经可信连接打开的
  连接无此函数, 触碰内部字段直接报错 (fail-closed), 不能先置
  internal_audit_write=1 再绕过其他守卫。存量库迁移: 重建触发器
  (以 v7 schema.sql 为准) 后, 所有写连接改走 trusted_connection;
  只读检查 (mode=ro) 不受影响。墓碑重放写连接已切换。
- 边界: 拥有数据库文件写权限/能替换宿主代码者为特权人员, 本机制
  不防其篡改; 生产须文件权限+最小权限服务账号+审计外送/WORM。

## fix7 初始化窗口整改 (schema 仍 v7, 无 schema 变更)
- 运行时 `trusted_connection.connect(path)` 不再接受 `schema_sql`:
  打开即安装 authorizer, 且校验库已完整初始化 (版本/表/触发器/
  视图/session 行), 文件不存在/未初始化/部分初始化/版本不符
  fail-closed 拒绝且不创建文件。存量已初始化 v7 库可直接打开,
  无需迁移; 旧调用方 `connect(path, schema_sql=...)` 必须改走运维
  初始化后以 `connect(path)` 打开。
- 建库/迁移分离为运维入口 `tools/init_database.py`: 仅部署环境
  (`DIALECT_DB_INIT_AUTHORIZED=operator`, 运行时环境不得设置) 可用;
  只用仓库固定 schema.sql 且 SHA256 钉住校验, 不接受任意 SQL/路径
  参数; 临时文件建库+完整校验后原子落位, 失败不产生部分库;
  拒绝覆盖已有文件; 不返回连接。迁移当前无捆绑脚本, 入口
  fail-closed 拒绝且文件不变; 未来迁移须固定脚本+哈希钉住+临时
  副本校验后原子替换。

## fix8 运维身份认证 (环境变量不再是授权依据)

初始化改为独立运维服务: systemd 以 `dialect-operator` 账号运行
`tools/init_service.py` (Unix socket, 目录 0700/socket 0600,
SO_PEERCRED peer UID 必须等于运维 UID); 运行时账号
`dialect-runtime` 伪造环境变量、import 客户端/核心代码、CLI 或
直连 socket 均被实际文件权限与 peer 校验拒绝. 运维代码/schema
部署于运维独占目录 0700/0600, 运行时部署不含初始化逻辑/schema.
DB 目录运维:运行时组 0710, DB/journal 0660 + PERSIST journal.
部署单元与权限清单见 `deploy/`. schema 仍 v7 未改.

## fix9 (systemd 部署目录归属, schema v7 不变)

unit 主组改为 `Group=dialect-runtime`、补充组
`SupplementaryGroups=dialect-operator`: StateDirectory 按
User:Group 创建/校正, `/var/lib/dialect` 最终
`dialect-operator:dialect-runtime` 0710。已部署的错误归属目录
在服务重启时被 systemd 校正 (fix9 测试预置 root:root 验证)。
无 schema 迁移; 运行时用户不得加入运维组。

## fix10 (测试防误删 + 合成统计隔离, schema v7 不变)

部署测试入口改为只读 preflight + 专用一次性 VM 显式授权标记:
已有 unit/数据库目录/部署文件即 BLOCKED 且零变更; 清理只删
本次创建且所有权 (inode/SHA256) 复核通过的资源. 质量检查器
合成夹具 (`--synthetic-fixture` 声明或合成标记自动判定)
输出 `synthetic_fixture=true`、`real_dialect_data=0`, 真实
覆盖口径清零, 合成计数只在 `synthetic_fixture_*` 字段下,
不统计为真实采集/当地核验/真实覆盖. 无 schema 迁移,
真实方言数据仍为 0.

## fix11 (目录完整所有权 + 混合统计隔离, schema v7 不变)

部署测试清理改为完整目录树清单: 注册递归记录每层条目
(类型/dev/inode/uid/gid/权限, 文件 SHA256, 链接目标),
清理前逐项比较, 任一新增/变化拒绝整目录保留, 确认后
fd+O_NOFOLLOW 逐项逆序删除; 内容后定的目录须 seal 允许集
封存. 质量检查器逐条分类 synthetic/real/unknown 隔离统计,
合成不进真实口径, 真实不被合成清零, 未知不冒充真实;
--synthetic-fixture 仅作声明标记. 无 schema 迁移,
真实方言数据采集仍为 0.
