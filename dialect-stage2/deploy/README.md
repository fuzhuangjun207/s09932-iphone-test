# 方言数据库初始化部署权限 (fix8/fix9)

真实操作系统身份隔离, 环境变量不承担认证:

- 账号: `dialect-operator` (运维) 与 `dialect-runtime` (运行时服务)
  为两个独立系统账号; 运行时服务不得以运维账号运行, 不得加入
  运维组, 不得获得 sudo/容器特权.
- 运维代码: `/opt/dialect-operator/` (含 `tools/init_service.py`、
  `tools/init_database.py`、`tools/trusted_connection.py`、
  `schema.sql`) 所有者 `dialect-operator`, 目录 0700、文件 0600.
  运行时账号无权读取初始化代码与 schema.
- 运行时部署只包含 `trusted_connection.py` 与客户端
  `init_database.py` (无初始化逻辑/schema).
- socket: `/run/dialect-operator/` 0700 运维独占, socket 0600;
  服务端 SO_PEERCRED 校验 peer UID == 运维 UID.
- DB 目录: `/var/lib/dialect` 所有者 `dialect-operator:dialect-runtime`
  0710 (运行时仅穿越, 不能建/删/替换文件); DB 与预创建 journal
  文件 `dialect-operator:dialect-runtime` 0660, 可信连接使用
  PERSIST journal 使运行时无需目录写权限即可写事务.
- 初始化: 运维账号经客户端请求 daemon (或部署任务以运维账号
  启动 daemon 后请求); 固定 schema SHA256 校验、临时文件完整
  校验、原子落位. 运行时伪造环境变量/import/CLI/直连 socket
  均被文件权限与 peer UID 校验拒绝 (fix8 测试证据).
- 边界: 拥有运维账号、DB 文件写权限或能替换宿主程序者为特权
  人员; 生产须最小权限账号、文件权限、审计外送/WORM 兜底.

- systemd 目录归属 (fix9): unit 中 `User=dialect-operator`、
  `Group=dialect-runtime`、`SupplementaryGroups=dialect-operator`。
  StateDirectory 由 systemd 按 User:Group 创建/校正, 故
  `/var/lib/dialect` 最终为 `dialect-operator:dialect-runtime`
  0710; SupplementaryGroups 不决定目录所属组, 不能用它代替主组。
  RuntimeDirectory `/run/dialect-operator` 为
  `dialect-operator:dialect-runtime` 0700, 运行时组无任何权限,
  仍不能穿越 socket 目录。运行时用户不得加入运维组; 服务进程
  的补充组不赋予运行时用户任何权限。真实 systemd 启动、进程
  UID/GID/补充组、目录与 DB/journal stat、运行时读写与权限
  攻击见 tests/test_stage2_fix9.py 证据。

- 部署测试防误删 (fix10): tests/test_stage2_fix9.py 只允许在明确
  标记的专用一次性 VM 运行 (显式环境授权标记
  `DIALECT_STAGE2_DISPOSABLE_VM` + root 所有的标记文件
  `/etc/dialect-stage2-disposable-vm`, 测试自身永不创建标记).
  入口只读 preflight: 已有 unit/数据库目录/部署文件任一存在或
  systemd 已知该 unit, 立即 BLOCKED, 不停服、不删文件、不覆盖
  数据库. 清理只针对本次创建且 inode/SHA256 复核通过的资源
  (tests/_deployment_guard.py), 不符者保留并报告. 生产机器
  不得放置标记文件, 不得运行该部署测试.
