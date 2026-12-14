# S04 第二阶段 fix9 整改报告: systemd 生产目录权限与真实部署集成验收

基线: dialect-stage2-fix8 `e5ffcde0d7ee42c2876e4a09aa89110b55882a5c`
(GitHub ls-remote 核实, 非猜测)
新分支: dialect-stage2-fix9 (独立分支, 未覆盖 fix8/历史证据)
正式 gh-pages 冻结未改, 未部署正式网站, 未覆盖 v79, 未进
第三阶段, 不宣布第二阶段通过. 真实方言数据仍为 0, 合成数据.
schema 仍 v7 未改.

## P1 修复: StateDirectory 所属组

fix8 unit 为 Group=dialect-operator +
SupplementaryGroups=dialect-runtime, 但 StateDirectory 由
systemd 按 User:Group 创建, /var/lib/dialect 实际组为运维组,
与部署文档 operator:runtime 0710 不一致, 运行时用户 (主组
runtime, 不在运维组) 在 0710 下无穿越权限.

fix9 改为 User=dialect-operator、Group=dialect-runtime、
SupplementaryGroups=dialect-operator。StateDirectory 随之
operator:runtime 0710; RuntimeDirectory 同为
operator:runtime 但 0700, 运行时组无任何权限, socket 仍
operator 0600 + SO_PEERCRED peer UID 校验。服务进程补充组
不赋予运行时用户权限; 运行时用户未加入运维组; 未放宽目录
至 0770/0777。fix6/7/8 authorizer、fail-closed、逐用途
凭证/周期/独立批准/独立清 pending 全部保留。

## 真实部署测试 (tests/test_stage2_fix9.py, 24/24 PASS)

root harness 在真实 systemd (PID 1) 上: 创建独立系统账号
dialect-operator(999)/dialect-runtime(997), 部署运维代码
0700/0600 与运行时客户端, 预置 root:root 0755 的
/var/lib/dialect 模拟 fix8 错误归属, 安装仓库 unit,
systemd-analyze verify 通过, systemctl start 实际启动。

- 进程: Uid 999 (运维), Gid 992 (运行时组), Groups 992 993。
- StateDirectory 启动后校正为 operator:runtime 0710;
  RuntimeDirectory operator:runtime 0700; socket 0600。
- 运维身份经 socket 初始化; DB/journal operator:runtime 0660。
- 运行时身份可信连接业务写入、五用途可用、单用途商业退出、
  独立批准结案清除 pending、旧周期凭证不可复用、审计完整;
  关闭重开仍可读写; 写入后 DB/journal 仍 0660。
- 运行时攻击全被实际权限拒绝: 列 DB 目录、创建/删除/替换
  DB 文件、读运维代码/schema、连运维 socket 初始化、获得
  运维组/setuid; DDL/内部字段/审计/队列身份直写被拒。
- 停服后 RuntimeDirectory 清理, StateDirectory 保留 0710。
- 测试后拆除 unit 与部署目录; 证据 DB 为运行时写入后副本。

首跑 20/24: 运行时部署目录受 root umask 影响为 0700 导致
运行时读不到客户端代码 (测试部署问题, 非产品权限放宽),
显式 chmod 0755 后复跑 24/24, 断言未降低。

## 回归 (断言未降低, 证据写临时路径不覆盖历史)

fix2 39/39, remediation 81/81, stage2 16/16,
hard constraints 21/21, fix3 16/16, fix4 32/32, fix5 114/114,
fix6 40/40, fix7 44/44, fix8 24/24. 质量检查器 --db exit=0。
证据: evidence/stage2_fix9* (sqlite/JSON 含进程身份与全部
stat/原始日志/十套回归日志/质量 JSON),
SHA 清单 evidence/SHA256SUMS-fix9.txt。

## 修改文件

deploy/dialect-init.service (主组/补充组+注释)、deploy/README.md
(fix9 目录归属说明)、MIGRATION.md (fix9 节)、新增
tests/test_stage2_fix9.py、FIX9_REPORT.md 与 fix9 证据。
