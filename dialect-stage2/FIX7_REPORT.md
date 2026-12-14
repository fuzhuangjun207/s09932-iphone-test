# S04 第二阶段 fix7: 可信连接初始化窗口整改报告

基线: dialect-stage2-fix6 `ff82af65b11ae181e9aab46329bb838b4f785698`
新分支: dialect-stage2-fix7 (独立 worktree, 不覆盖 fix6/历史证据)
正式 gh-pages 冻结未改, 未部署, 未覆盖 v79, 未进第三阶段,
不自行宣布第二阶段通过。真实方言数据仍为 0, 全部合成数据。
schema 未改 (仍 v7, SHA256
`3469c6fc445d922a04987d88fece7f3c92d8132b8ff53fe1cc5fb2209122b9f4`)。

## P0 问题
fix6 `trusted_connection.connect(path, schema_sql=...)` 先
executescript(schema_sql) 后 set_authorizer, 初始化阶段无 authorizer
保护; 能调用 connect 并传入任意 schema_sql 的普通调用方可在该窗口
执行不受约束的 SQL (DROP TRIGGER/改 internal_audit_write/直写
audit_log/改 pending_cycle 等)。

## 修复: 运行时与初始化彻底分离
1. 运行时 `tools/trusted_connection.py::connect(path)`:
   - 不接受 schema_sql 或任何初始化参数 (传入即 TypeError);
   - 文件不存在直接拒绝且不创建空文件; `:memory:`/URI 拒绝;
   - 注册宿主函数后立即安装 authorizer, 再执行任何 SQL (含 PRAGMA
     与校验查询), 返回给调用方时已锁定;
   - 校验完整初始化: schema_version=7、19 表、88 触发器 (含关键
     守卫)、14 视图、session 行; 未初始化/部分初始化/错误版本
     关闭连接 fail-closed 拒绝, 不得作业务库使用。
2. 运维初始化 `tools/init_database.py` (独立部署入口, 不是把
   schema_sql 换名搬到普通公开函数):
   - 须部署环境 `DIALECT_DB_INIT_AUTHORIZED=operator` (只注入部署
     任务环境, 运行时服务环境不得设置; 普通调用方经运行时连接
     提交 SQL 无法设置宿主环境), 无/错值一律拒绝;
   - 只用仓库固定 schema.sql 且 SHA256 钉住校验, CLI 拒绝
     `--schema`/额外 SQL 参数, 不接受任意 SQL;
   - 拒绝覆盖已有文件; 同目录临时文件建库 -> 完整校验 (版本/表/
     触发器/视图/session/integrity/foreign_key + 经运行时连接打开
     验证 authorizer) -> chmod 0600 -> os.link 原子落位; 任一步
     失败删除临时文件, 目标不产生部分初始化库, 无临时残留;
   - 初始化连接不返回调用方 (只返回结果字典), 宿主函数注册只在
     运维进程临时连接内, 不给目标库留永久内部权限; 之后只能经
     运行时 connect (authorizer 已装) 访问;
   - 迁移 `--migrate` 同为运维入口且 fail-closed: 当前无捆绑迁移
     脚本, 对已有/部分库一律拒绝且文件不变; 未来迁移须固定脚本+
     哈希钉住+临时副本校验后原子替换。
3. fix6 authorizer/fail-closed 触发器与 fix5 逐用途凭证/周期绑定/
   独立批准/独立清 pending 机制全部保留 (C 组 + 全回归证明)。
4. 旧测试建库方式适配: 改为模拟部署任务以运维入口建库后运行时
   connect (test_stage2 由 :memory: 改临时文件库), 断言未降低。

## 安全边界 (如实)
- 普通应用调用方: 只能经运行时 connect 提交 SQL, 无初始化窗口,
  不能开启初始化权限, 不能伪造内部权限。
- 运维初始化: 独立部署进程+环境授权+固定 schema 哈希+原子落位。
- 特权人员: 能设置部署环境/执行运维代码/替换宿主程序/直接写
  数据库文件者可绕过一切触发器与 authorizer; 本机制不宣称防御
  其篡改, 生产须文件权限+最小权限服务账号+审计外送/WORM。

## 测试 (真实 SQLite 文件库 + 原始 SQL)
新增 `tests/test_stage2_fix7.py` 44/44 PASS:
- A 初始化攻击 13 项: 运行时传 schema_sql TypeError 且不建文件、
  不存在文件/:memory: 拒绝、初始化 CLI 无/错运维环境拒绝、import
  直调 initialize_database 无环境拒绝、--schema/额外 SQL 参数
  拒绝、无环境迁移拒绝、部分初始化/空文件运行时拒绝。
- B 正常初始化 17 项: 运维 CLI 成功、版本7/表19/触发器88/视图14、
  关键触发器、0600、钉住哈希一致、初始化后 DDL/内部标志/审计
  直写/pending_cycle 均被 authorizer 拒、初始化不返回连接、
  第二库同样锁定、拒绝覆盖且原库哈希不变、错误版本拒绝、迁移
  fail-closed 且文件不变、部分库迁移后仍不可用。
- C 正常流程 7 项: 五用途可用、权利变更队列、独立批准+结案+
  独立清除、旧周期凭证不能清新 pending、本周期恢复、五用途
  分别恢复、审计完整标志复位。
- D 生命周期 7 项: 重开 authorizer 仍拒 DDL/内部标志、正常写入、
  父目录不存在初始化失败无文件、无临时残留、目录路径拒绝、
  全部攻击后主库完好。

回归 (断言未降低, 日志 stage2_fix7_ 前缀另存不覆盖历史):
fix2 39/39、remediation 81/81、stage2 16/16、hard constraints
21/21、fix3 16/16、fix4 32/32、fix5 114/114、fix6 40/40,
质量检查器 exit=0。

证据: evidence/stage2_fix7.sqlite / stage2_fix7_results.json /
stage2_fix7_raw_log.txt / stage2_fix7_quality_db.json /
stage2_fix7_test_*_log.txt (八套回归) / SHA256SUMS-fix7.txt。
迁移与边界说明见 MIGRATION.md fix7 节、
AUTHORIZATION_AND_CONSENT.md fix7 节。
