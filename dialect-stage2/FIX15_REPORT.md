# S04 第二阶段 fix15 整改报告

分支 `dialect-stage2-fix15`，直接父提交 (fix14)
`1749f98460db00c6f53d0fbba1123ed5c4a9339d`（远程核实一致；
fix15 完整 SHA 见分支头与交付回复，报告内不自引用）。
`gh-pages` 冻结 `853ef7499a53b64f6c7134401d36a51ae410230e`、
`deploy-candidate-v79`
`7a9cf84b968229401a32782a6037f293607b25bf` 均未修改、未部署。
schema v7 未改。真实方言数据采集仍为 0；本轮"真实口径"记录/点/
注册表均为测试构造（来源链完整以验证统计逻辑），不是真实方言
覆盖。不采集、不生成、不训练真实方言数据，不进入第三阶段。
本报告不宣布第二阶段通过，等待 GPT 独立审查。fix11 目录清理
完整所有权/混合逐条分类、fix12 四链独立核验/孤立点拒绝、
fix13 DB 四链文本复审/JSON 注册表可信边界、fix14 Python 严格
日期/DB-JSON 共用规则/NULL 可空语义未回退。系统对克隆内容发出
执行风险提示时，已按用户事先授权（后续自主同意、无需再问）继续
处理仓库内容并在此注明。

## P1 SQLite 旧版本日期规范化兼容性

问题实测（不是推断）：本机 SQLite 3.45.1 对
`date('2026-02-30')` 规范化为 `2026-03-02`，fix14 的
`length(x)=10 AND date(x)=x AND substr(x,1,4)<>'0000'` 可拒绝；
但官方 `sqlite-amalgamation-3370200.zip`（SHA256
`cb25df0fb90b77be6660f6ace641bbea88f3d0441110d394ce418f35f7561bb0`）
本地编译的 SQLite **3.37.2** 实测
`date('2026-02-30') = '2026-02-30'`（不规范化、原样返回），
fix14 表达式在旧版对 `2026-02-30/31`、`2026-04-31`、
`2026-06-31`、`2025-02-29`、`2099-02-30` 全部误判为真（=1），
不存在的日历日期可进入 SQL 有效授权候选集。

修复（差异见 `evidence/stage2_fix15_logic_diff.txt`）：
`tools/dialect_quality_check.py` 的 `_strict_date_sql()` 叠加
强制规范化比较，现为
`(length(x) = 10 AND date(x) = x AND date(x, '+0 days') = x
AND substr(x, 1, 4) <> '0000')`。
旧版实测 `date('2026-02-30', '+0 days') = '2026-03-02'`，与原值
不一致而拒绝；合法闰日 `2024-02-29`、月末 `2026-02-28`、未来
闰日 `2028-02-29` 规范化后不变而放行。不依赖 `date()` 默认
规范化行为，新旧版本同口径。保留原 `date(x)=x` 使 fix14 历史
静态断言字面不改、断言不减少（fix14 套件 49/49 原样通过，未
修改任何历史测试文件）。`length=10`（拒绝空/空白/带时间后缀）、
年份非 `0000`、NULL 按 schema v7 可空语义（表达式对 NULL 非真，
调用方单独放行）、有效期边界与 `date('now')` 比较均保留；与
Python `_parse_strict_date` 逐值边界对照一致（fix15 B 组）。
双版本逐值矩阵见 `evidence/stage2_fix15_old_sqlite_compat.txt`
与回归汇总 `old_sqlite_matrix` /
`sql_python_matrix_current_sqlite`。

## 新增回归（fix15，82/82）

`tests/test_stage2_fix15.py`（真实 SQLite 文件库 + 原始 SQL
构造，沿用 `_operator_init`/trusted connection 与 fix14 构造
方式；可选环境 `DIALECT_OLD_SQLITE_BIN` 指向旧版二进制时另以该
二进制实测同一表达式矩阵，本轮以 3.37.2 实测运行），逐项 JSON
见 `evidence/stage2_fix15_results.json`，原始日志
`evidence/stage2_fix15_raw_log.txt`。每场景核对
`classification_counts`、`point_classification`、
`point_classification_counts`、`coverage_summary_points`、
`real_dialect_data`、四链各自来源计数、`contains_*`/`mixed_data`；
非法日期不污染真实 `total_points`/`real_dialect_data`/来源统计：

- 静态与边界：`'+0 days'` 强制规范化在生产检查器内、fix11–14
  机制标记、schema 三日期字段可空；SQL 表达式与 Python 严格
  解析对 `2026-02-30/31`、`2026-04-31`、`2026-06-31`、
  `2025-02-29`、`not-a-date`、`2026-13-40`、空字符串、空白
  字符串、带时间后缀、`0000-01-01`、`2026-00-10`、`2026-01-00`、
  `2099-02-30` 全部拒绝，对 `2024-02-29`、`2026-02-28`、
  `2028-02-29` 放行，逐值一致；NULL 非真且 Python 可空放行；
  旧版 3.37.2 二进制实测同一矩阵（默认 `date()` 不规范化而
  `'+0 days'` 规范化，严格表达式拒绝不存在日期、放行合法闰日）。
- DB 来源 `expires_at` 非法矩阵 10 值（point 链隔离）均
  `unknown` 具体原因，其余三链 problems 为空。
- DB 授权 `valid_from`、`valid_to` 非法矩阵各 10 值均
  `unknown`、具体原因、**SQL 候选 `valid_auth_id` 为空**（非法
  日期不进入有效授权候选集）。
- 合法边界：`valid_from=2024-02-29/2026-02-28`、
  `valid_to=2028-02-29`、来源 `expires_at=2028-02-29`、三字段
  全 NULL 均 `real` 且候选选中；`valid_to=2026-02-28` 合法但
  已过期报 `expired` 非 `invalid_date`。
- 四条来源链：corpus/point/admin/class 来源与授权不存在日历
  日期各一均 `unknown`（corpus 链因记录插入守卫按字符串比较
  有效期，用未来字符串 `2099-02-30` 构造，检查器仍以
  `invalid_date` 拒绝；其余链用 `2026-02-30` 原值），授权异常
  时各链 SQL 候选为空。
- 孤立方言点：point/admin/class 来源 `2026-02-30`、point 授权
  `valid_from=2026-02-30` 均 `unknown` 不计真实 `total_points`；
  三链合法闰日的孤立点计真实点。
- SQL 候选集排除：`valid_from=2026-02-30` /
  `valid_to=2026-04-31` 授权被排除且同源合法授权可 `real`；
  corpus 绑定授权 `valid_to=2099-02-30` 即使同源另有合法授权
  仍 `unknown`。
- JSON/DB 同口径：来源 `2026-02-30`、授权 `2025-02-29`、
  `2026-06-31` 均双 `unknown` 具体原因一致；合法闰日与全 NULL
  均双 `real`；分类/点分类/覆盖/真实量一致。
- 混合真实/`2026-02-30` 未知/合成隔离，真实 `total_points`
  不被污染；CLI DB `valid_from=2026-02-30` `unknown`、真实
  total=0。

## 历史回归（全部保留，断言不降低）

PASS/FAIL/BLOCKED 分开统计，BLOCKED 不算 PASS；本轮
blocked=0、failed=0。未修改任何历史测试文件：

- fix15 新增 82/82；fix14 49/49；fix13 41/41；fix12 19/19；
  fix11 40/40；fix10 22/22；fix9 真实 systemd 部署 24/24
  （专用一次性 VM 授权标记：root 标记文件 + 环境授权，测试后
  清理标记与固定路径，核实全部 absent、unit
  `LoadState=not-found`，见
  `evidence/stage2_fix15_systemd_cleanup.json`）；
  fix8 24/24；fix7 44/44；fix6 40/40；fix5 114/114；
  fix4 32/32；fix3 16/16；fix2 39/39；
  remediation 81/81；stage2 16/16；hard constraints 21/21。
- 各套原始日志 `evidence/stage2_fix15_test_*_log.txt`，
  汇总 `evidence/stage2_fix15_regression_summary.json`（含当前
  SQLite 3.45.1 与旧版 3.37.2 版本及矩阵），旧版兼容证据
  `evidence/stage2_fix15_old_sqlite_compat.txt`，systemd 证据库
  `evidence/stage2_fix15.sqlite` 及其质量检查
  `evidence/stage2_fix15_quality_db.json`（合成 1 条、真实 0、
  真实 `total_points=0`），SHA256 清单
  `evidence/SHA256SUMS-fix15.txt`，分支比较
  `evidence/stage2_fix15_branch_compare.txt`。证据均以
  `stage2_fix15` 前缀新增，未覆盖历史证据。
