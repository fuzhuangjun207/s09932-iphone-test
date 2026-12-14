# S04 第二阶段 fix10 整改报告

分支 `dialect-stage2-fix10`，父提交 (fix9)
`3321c4181d3f76b3adb731d0b2aeab1021f6d64e`（远程核实一致）。
`gh-pages` 冻结 `853ef7499a53b64f6c7134401d36a51ae410230e`、
`deploy-candidate-v79` `7a9cf84b968229401a32782a6037f293607b25bf`
均未修改。schema v7 未改。真实方言数据仍为 0，全部合成数据；
不采集、不训练、不进入第三阶段、不部署正式网站。本报告不宣布
第二阶段通过，等待 GPT 独立审查。

## 任务一 P1：测试清理误删真实数据库风险已消除

修复前：`tests/test_stage2_fix9.py` 的 `teardown()` 在测试开始前
与结束后无条件执行，先 `systemctl stop dialect-init.service`，
再递归删除 `/var/lib/dialect`、`/opt/dialect-operator`、
`/opt/dialect-runtime`、`/run/dialect-operator` 与 unit 文件。
在已有真实部署的机器误跑会先停服再删库。

修复后（`tests/_deployment_guard.py` 新增 + fix9 入口改造，
差异见 `evidence/stage2_fix10_cleanup_logic_diff.txt`）：

1. 删除 `teardown()` 及其全部调用；fix9 入口无 `rmtree`。
2. 入口在任何变更前只读 preflight：root + systemd PID 1；
   专用一次性 VM 显式授权（环境标记
   `DIALECT_STAGE2_DISPOSABLE_VM=I-UNDERSTAND-THIS-IS-A-DISPOSABLE-VM`
   + root 所有、非组/全局可写、含令牌的标记文件
   `/etc/dialect-stage2-disposable-vm`，测试自身永不创建标记）；
   固定路径父目录非符号链接；unit、wants 链接、数据库目录、
   运维/运行时/运行目录全部不存在；systemd 对该 unit
   `LoadState=not-found`（查询失败 fail-closed）。
3. 任一不满足立即 BLOCKED（exit 2，只写证据 JSON）：不停服、
   不删文件、不覆盖数据库、不 daemon-reload。创建前状态快照
   （存在性/inode/属主/权限/文件 SHA256/目录清单/unit 状态）
   记录于证据 JSON。
4. 清理只针对本次创建资源：创建时登记 `(st_dev, st_ino)` 与
   文件 SHA256，清理前逐项复核；inode/哈希不符或被换成符号
   链接者拒绝删除并报告 `refused`（计 FAIL），不以递归删除
   掩盖状态。服务仅在本测试启动过且 unit 文件哈希一致时才停；
   daemon-reload 仅在本测试 unit 确已移除后执行。本次创建的
   系统账号仅在无拒绝项时删除，预置账号不删。异常退出走同一
   所有权清理。

破坏性回归（`tests/test_stage2_fix10.py`，22/22 PASS，
failed=0，blocked=0）：预置模拟既有完整部署（unit + 数据库
目录含 dialect.sqlite/journal + 运维/运行时/运行目录，哨兵
内容与差异化权限），已授权与未授权两种情形执行 fix9 入口，
均 BLOCKED；仅数据库目录、仅 unit 两种情形均 BLOCKED；
全部情形原文件内容/SHA256/权限/属主/目录清单与服务状态
（LoadState/ActiveState）前后快照完全一致，未被启动。
OwnedResources 行为单测：复核通过者清理、inode 被替换者
拒绝保留、内容被篡改者拒绝保留。harness 只清理自己创建且
哨兵哈希复核通过的模拟文件，清理后固定路径全 absent、
unit `LoadState=not-found`。逐项结果与前后快照见
`evidence/stage2_fix10_results.json`，原始日志
`evidence/stage2_fix10_raw_log.txt`。

## 真实 systemd 部署测试（fix9 原 24 项，24/24 PASS）

运维显式放置标记文件 + 环境授权后运行（运行后标记已移除，
固定路径全 absent，unit not-found）：PREFLIGHT OK 后真实
systemd 启动，进程 Uid 999（运维）/Gid 992（运行时组）/
Groups 992 993；StateDirectory 校正 operator:runtime 0710，
RuntimeDirectory 0700，socket 0600；运维经 socket 初始化，
DB/journal operator:runtime 0660（PERSIST 写入后仍 0660）；
运行时可信连接业务写入五用途可用、单用途退出、独立批准
结案、旧周期凭证不可复用、审计完整、重开可读写；运行时
列/建/删/替换 DB、读运维代码/schema、连 socket、setuid
攻击全被实际权限拒绝；DDL/内部字段/审计/队列身份直写被拒；
停服后 RuntimeDirectory 清理、StateDirectory 保留。清理报告
`refused=[]`，只移除了本次创建资源。日志
`evidence/stage2_fix10_systemd_raw_log.txt`，逐项 JSON
`evidence/stage2_fix10_systemd_results.json`（含 preflight
快照与 cleanup 报告），证据库 `evidence/stage2_fix10.sqlite`。

## 任务二：合成数据质量统计隔离

`tools/dialect_quality_check.py`：合成夹具经 `--synthetic-fixture`
显式声明，或库内检出明确合成标记（admin_division
data_version='synthetic'、来源 license 'Synthetic-*'、同意
document_ref='synthetic-doc'）自动判定（fail-closed，即使
忘记声明也不污染）。输出 `synthetic_fixture=true` 与独立
字段 `real_dialect_data=0`；真实口径
`coverage_summary_points` 与 `counts_records_vs_points`
（含 real_AB/training/export）全零；合成计数只出现在
`synthetic_fixture_*` 字段且内层键名加 `synthetic_` 前缀
（real_AB 改 `synthetic_grade_AB`）。不统计为真实采集、
当地核验或真实覆盖；未伪造行政区划/发音人/录音/授权证据；
issues、待审队列等业务一致性检查照常保留。证据
`evidence/stage2_fix10_quality_db.json`（对 fix10 证据库）；
fix10 测试 D1–D7 覆盖声明/自动判定/CLI/JSON 夹具/真实
口径不误清零。

## 全部回归（断言未降低，历史证据未覆盖）

fix2 39/39、remediation 81/81、stage2 16/16、hard
constraints 21/21、fix3 16/16、fix4 32/32、fix5 114/114、
fix6 40/40、fix7 44/44、fix8 24/24、fix9 systemd 部署
24/24、fix10 新增 22/22（PASS/FAIL/BLOCKED 独立统计：
22/0/0）。汇总 `evidence/stage2_fix10_regression_summary.json`，
各套原始日志 `evidence/stage2_fix10_test_*_log.txt`，
SHA256 清单 `evidence/SHA256SUMS-fix10.txt`。

## 修改文件

`tests/test_stage2_fix9.py`（preflight + 所有权清理）、
新增 `tests/_deployment_guard.py`、`tests/test_stage2_fix10.py`、
`tools/dialect_quality_check.py`（合成隔离）、
`deploy/README.md` 与 `MIGRATION.md`（fix10 节）、
本报告与 `evidence/stage2_fix10*` 证据。未改 schema、unit、
初始化/可信连接代码与任何历史证据。
