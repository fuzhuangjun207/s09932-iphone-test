# S04 第二阶段 fix6: 内部权限开关信任边界整改报告

基线: dialect-stage2-fix5 `b2f0f8d77d77711fcbb3d99d2949e65357eab396`
新分支: dialect-stage2-fix6 (独立 worktree, 不覆盖 fix5/历史证据)
正式 gh-pages 冻结未改, 未部署, 未覆盖 v79, 未进第三阶段,
不自行宣布第二阶段通过。真实方言数据仍为 0, 全部合成数据。

## P0 问题与修复
`session_context.internal_audit_write` 原为普通可更新字段, 多个守卫
触发器依赖它区分内部/外部写入, 普通 SQL 置 1 即可绕过审计直写、
队列身份、pending/周期/逐用途状态保护。

修复 = 可信连接 authorizer + schema fail-closed, 不是换开关:
1. 新增 `tools/trusted_connection.py` (应用唯一受支持写入口): 宿主
   注册 `dialect_trusted_connection()` 并安装 connection authorizer。
   authorizer 以 trigger_or_view_name 区分普通外部 SQL 与触发器内部
   写入; 外部 SQL 被拒 (SQLITE_DENY / DatabaseError: not authorized):
   改 session 内部字段、增删 session 行、直写 audit_log/
   record_version_log、改队列身份字段 (review_id/source_id/auth_id/
   reason/affected_scopes/cycle_id/created_at/created_by/
   created_basis)、删队列行、改 data_source/source_authorization 的
   pending_cycle* 与 review_status_<purpose>、改删 review_approval、
   DDL (CREATE/DROP/ALTER 表/视图/触发器/索引)、ATTACH/DETACH、
   危险 PRAGMA (writable_schema 等)。触发器内部审计、队列自动创建、
   凭证流程不受影响 (E 组回归证明)。
2. schema v7 新增 session 守卫触发器引用宿主函数: 未经可信连接打开
   的原始连接无此函数, UPDATE internal_audit_write/scratch_cycle
   直接报错 (no such function, fail-closed); session 行删除、伪造
   插入 (internal=1)、改 id 亦被触发器拒绝。
3. 全部测试与墓碑重放写连接改走可信连接; 只读检查 (mode=ro) 不变。
   测试 rejected 助手改捕获 sqlite3.Error (authorizer 拒绝为
   DatabaseError 而非 IntegrityError), 断言未降低。

## 安全边界 (如实)
- 普通应用调用方: 只能经可信连接提交 SQL, 不能伪造内部权限。
- 受信任数据库连接: 宿主进程代码持有 authorizer 与函数注册; 失效
  处理为语句级拒绝, 不部分提交。
- 特权人员: 拥有数据库文件写权限、能以任意工具打开文件或替换宿主
  代码者可绕过一切触发器/authorizer; 本机制不宣称防特权篡改,
  生产须文件权限 + 最小权限服务账号 + 审计外送/WORM 存储。

## 测试 (真实 SQLite 文件库 + 原始 SQL)
新增 `tests/test_stage2_fix6.py` 40/40 PASS:
- A 内部开关攻击 14 项: 可信连接处置 internal/scratch、删/伪造
  session 行、直写两审计表、DROP/CREATE 触发器、writable_schema、
  ATTACH 均被拒; 原始连接置 internal/scratch 因宿主函数缺失失败。
- B 自我审批绕过 8 项: 篡改 created_by/created_basis/cycle_id/
  affected_scopes、自批凭证、先置标志再篡改组合攻击均被拒。
- C 旧周期重用 7 项: 改 pending_cycle 回旧周期、改逐用途状态、
  伪造 pending、借旧凭证清新 pending、改已结案队列身份/状态被拒。
- D 队列/凭证保护 6 项: 改/删凭证、伪造权限后删凭证、删队列被拒。
- E 正常流程 6 项: 独立批准+结案+独立清除恢复、全用途变更五
  pending、五用途分别恢复、审计完整、内部标志复位。

回归 (断言未降低): fix2 39/39、remediation 81/81、stage2 16/16、
hard constraints 21/21、fix3 16/16、fix4 32/32、fix5 114/114。
回归证据文件未覆盖历史版本 (日志以 stage2_fix6_ 前缀另存)。

证据: evidence/stage2_fix6.sqlite / stage2_fix6_results.json /
stage2_fix6_raw_log.txt / stage2_fix6_quality_db.json /
stage2_fix6_test_*_log.txt (七套回归) / SHA256SUMS-fix6.txt。
迁移说明见 MIGRATION.md v6->v7。
