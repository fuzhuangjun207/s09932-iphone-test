# S04 第二阶段 fix8 整改报告: 运维初始化真实 OS 身份认证

基线: dialect-stage2-fix7 `2fb219e5d4517ca5d900fa65328705dc4bb01c99`
新分支: dialect-stage2-fix8 (独立分支, 未覆盖 fix7/历史证据)
正式 gh-pages 冻结未改, 未部署, 未覆盖 v79, 未进第三阶段,
不宣布第二阶段通过. 真实方言数据仍为 0, 全部合成数据.
schema 仍 v7 未改 (SHA256 3469c6fc...).

## P0 修复: 环境变量不再是授权依据

旧 `_require_operator()` 仅检查
`DIALECT_DB_INIT_AUTHORIZED=operator`, 同进程自设环境变量即可
初始化 (fix7 B11). fix8 删除该机制, 改为真实操作系统身份隔离:

1. 独立运维初始化服务 `tools/init_service.py`: systemd 以独立
   运维账号 `dialect-operator` 运行 (deploy/dialect-init.service),
   运行时服务为另一账号 `dialect-runtime`.
2. Unix Domain Socket 位于运维独占目录 0700, socket 0600;
   服务端 SO_PEERCRED 校验 peer UID 必须等于运维 UID, 否则拒绝
   (socket 误配放宽时 peer 校验仍兜底, 测试 B1).
3. 运维代码/schema 部署于运维独占目录 0700/0600, 运行时无权
   读取; 运行时部署只含可信连接与客户端 `init_database.py`
   (无初始化逻辑/schema). 请求只允许 {action, name basename},
   无 SQL/schema/路径参数; 目标目录由服务启动参数固定.
4. 核心初始化另行校验进程 euid == 运维代码文件 owner 且目标
   目录 owner == euid 且不可 other 写; 泄露代码副本直调生产
   目录被拒 (测试 A6).
5. 固定 schema SHA256 钉住、临时文件完整校验、原子落位保留;
   DB/journal 落位运维:运行时组 0660, DB 目录 0710 (运行时仅
   穿越不能建/删/替换文件), PERSIST journal + 预创建 journal
   使运行时无需目录写权限即可写事务.
6. fix7 authorizer/fail-closed、fix5 逐用途凭证/周期绑定/独立
   批准/独立清 pending 全部保留.

边界: 拥有运维账号、DB 文件写权限或能替换宿主程序者为特权
人员, 本机制不宣称防御其篡改; 生产须最小权限账号、文件权限、
审计外送/WORM (deploy/README.md).

## 测试 (真实进程 + 真实 UID)

`tests/test_stage2_fix8.py` 24/24 PASS: root harness 降权子进程
到运维 www-data(33)/运行时 nobody(65534), 真实文件库+原始 SQL.
A 环境变量伪造 import/CLI/migrate、读运维代码/schema、泄露副本
直调、直连 socket 全被实际权限拒绝; B socket 误配 0666 时 peer
UID 仍拒绝、运维身份初始化成功 (peer_uid=33)、DB 0660、完整性/
哈希、迁移 fail-closed; C 运行时不能列/建/删 DB 目录文件、无
可复用初始化权限、不能 setuid 到运维; D 运行时可信连接 DDL/
内部字段/审计直写被拒、业务写入、权利变更+独立批准清除
pending、审计完整、daemon socket 清理.

回归 (断言未降低, 建库改走运维 daemon peer 校验):
fix2 39/39, remediation 81/81, stage2 16/16,
hard constraints 21/21, fix3 16/16, fix4 32/32, fix5 114/114,
fix6 40/40, fix7 44/44. 质量检查器 exit=0.
证据: evidence/stage2_fix8* (sqlite/JSON/原始日志/九套回归日志/
质量 JSON), SHA 清单 evidence/SHA256SUMS-fix8.txt.

## 修改文件

新增 tools/init_service.py, tests/test_stage2_fix8.py,
tests/_operator_init.py, deploy/ (systemd 单元+权限清单),
FIX8_REPORT.md 与 fix8 证据; 重写 tools/init_database.py 为
socket 客户端; trusted_connection.py 宿主设置 PERSIST journal
并更新边界说明; 九套旧测试建库适配 daemon; MIGRATION.md /
AUTHORIZATION_AND_CONSENT.md fix8 节.
