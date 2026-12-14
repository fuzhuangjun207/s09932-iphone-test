# S04 第二阶段 fix16 整改报告

分支 `dialect-stage2-fix16`，直接父提交 (fix15)
`fc355c002293a910fa349b6e9b536c2fad66aa69`（远程核实一致；
fix16 完整 SHA 见分支头与交付回复，报告内不自引用）。
`gh-pages` 冻结 `853ef7499a53b64f6c7134401d36a51ae410230e`、
`deploy-candidate-v79`
`7a9cf84b968229401a32782a6037f293607b25bf` 均未修改、未部署。
schema v7 未改（`schema.sql` 与 fix15 逐字一致）。真实方言
数据采集仍为 0；本轮"真实口径"记录/点/注册表均为测试构造
（来源链完整以验证统计逻辑），不是真实方言覆盖。不采集、
不生成、不训练真实方言数据，不进入第三阶段。本报告不宣布
第二阶段通过，等待 GPT 独立审查。fix11 目录清理完整所有权/
混合逐条分类、fix12 四链独立核验/孤立点拒绝、fix13 DB 四链
文本复审/JSON 注册表可信边界、fix14 Python 严格日期/DB-JSON
共用规则/NULL 可空语义、fix15 `_strict_date_sql` 的
`date(x,'+0 days')=x` 强制规范化/SQLite 3.37.2 兼容/闰日与
非法日期矩阵/SQL 非法授权候选排除/corpus 绑定授权独立检查
均未回退。系统对克隆内容发出执行风险提示时，已按用户事先
授权（自主同意处理该仓库内容、无需再问）继续处理仓库内容
并在此注明；施工在独立 worktree 进行，未触碰主工作树未
提交改动。

## P1 Python/SQLite 日期时区基准统一 UTC

问题：Python `_date_problem()` 此前用
`datetime.date.today()`（本地时区），SQLite
`_valid_auth_sql()` 用 `date('now')`（UTC）。本地与 UTC 日期
不一致时（如 UTC+8 已进下一天而 UTC 未切换的
UTC 16:00–24:00 窗口）边界结果不同：`valid_from` 为本地
当日时 Python 已判生效而 SQL 候选集仍排除，`valid_to`/
`expires_at` 为 UTC 当日时 Python 已判过期而 SQL 仍选中。

修复（差异见 `evidence/stage2_fix16_logic_diff.txt`，均在
`tools/dialect_quality_check.py`）：

1. 统一 UTC：Python 基准日只由新增 `_utc_today()` 以
   `datetime.datetime.now(datetime.timezone.utc).date()`
   取得，检查器内已无 `date.today()`/`localtime`；SQLite
   继续 `date('now')` 并在代码/文档中明确其为 UTC 语义。
2. 单一基准：`check()`/`check_db()` 入口只解析一次
   `as_of_date`（缺省当前 UTC 日期），向下传给全部判定——
   DB 来源 `expires_at`、DB 授权 `valid_from`/`valid_to`
   （含 corpus 绑定授权与无候选时逐条具体原因）、JSON
   来源/授权注册表、Python 分类（记录/孤立点/四链详情）、
   SQL 有效授权候选集；任一函数不得各自读本地日期。
   报告新增 `as_of_date` 与 `date_basis: "UTC"` 标注。
3. 可注入测试接口：`as_of_date` 接受 `date`、严格
   `YYYY-MM-DD` 字符串（非法抛错 fail-closed，不回落本地
   日期）、带时区 `datetime`（按 UTC 换算日期，无时区按
   UTC 时刻）；CLI 新增 `--as-of-date`。SQL 候选集同步
   参数化：`_valid_auth_sql(source, as_of_date=...)` 注入时
   用命名参数 `date(:as_of_date)` 绑定执行，缺省仍
   `date('now')`，不是只改 Python。
4. 可用集同基准：schema 视图中的 `date('now')` 本即 UTC，
   但注入过去/未来基准日或跨 UTC 午夜时，视图计数会与
   分类分叉。`check_db()` 因此在检查连接上按依赖序以同一
   `as_of_date` 建 TEMP 视图遮蔽 schema 视图（把
   `date('now')` 替换为已校验基准日），使可用集/覆盖/
   `real_dialect_data` 与分类、SQL 候选集同一 UTC 基准日
   同一快照；`schema.sql` 文件与库内视图定义不改，TEMP
   视图随连接关闭消失。边界含基准日：
   `valid_from <= 基准日 <= valid_to`，`expires_at` 等于
   基准日未过期，NULL 按 schema v7 可空，Python/SQL 同
   口径。

注：UTC+8 比 UTC 先切换（UTC 16:00 = UTC+8 次日 00:00），
故"UTC 已切换但 UTC+8 未切换"在同一时刻不存在；UTC 午夜
时 UTC+8 已是当日 08:00、日期未再变化且与 UTC 日期一致。
测试 B4/B9 覆盖"UTC 未切换但 UTC+8 已进下一天"、B2/B6
覆盖 UTC 切换瞬间，基准始终取 UTC 日期。

## 新增回归（fix16，78/78）

`tests/test_stage2_fix16.py`（真实 SQLite 文件库 + 原始 SQL
构造，沿用 `_operator_init`/trusted connection 与 fix15 构造
方式；基准日固定注入 2027-01-15 等，与真实时钟无关），逐项
JSON 见 `evidence/stage2_fix16_results.json`，原始日志
`evidence/stage2_fix16_raw_log.txt`，UTC 边界矩阵见
`evidence/stage2_fix16_utc_boundary.txt`。每场景核对
`classification_counts`、`point_classification_counts`、
`coverage_summary_points`、`real_dialect_data`、四链各自
来源计数、`contains_*`/`mixed_data` 与 `as_of_date`/
`date_basis`；边界判定不污染真实 `total_points`：

- 静态：UTC 单一时钟来源、无本地日期读取、SQL 缺省
  `date('now')` 与注入 `:as_of_date`、fix11–15 机制标记、
  schema 三日期字段可空且视图为 UTC。
- 时刻矩阵：UTC 23:59:59 / 00:00:00、UTC 15:59:59 与
  16:00:00（UTC+8 切换点）、UTC 未切换但 UTC+8 已进下一
  天、UTC 刚切换时 UTC+8 日期未再变、UTC+8
  07:59:59/08:00:00/本地午夜，解析基准均为 UTC 日期；
  缺省 Python UTC 日期与 SQLite `date('now')` 一致；
  Python `expires_at`/`valid_to`/`valid_from` 等于/晚于/
  早于基准与 NULL 可空。
- SQL 候选集直接核验：`valid_from`=基准选中、晚于基准
  排除，`valid_to`=基准选中、早于基准排除，NULL 选中，
  非法日期 `2027-02-30` 仍排除（fix15 保留），同一授权
  随注入基准翻转。
- DB point 链同一库随基准翻转：`valid_from`=基准日
  （前日 unknown 候选为空、当日 real、次日 real）、
  `valid_to`=基准日（前日/当日 real、次日 unknown 过期）、
  `expires_at`=基准日（当日 real、次日 unknown）、三字段
  全 NULL 在 2020/2030 基准均 real。
- 四链独立核验：point/admin/class `valid_from`=基准日
  前日 unknown 且其余三链无问题、当日 real；corpus 链
  `valid_from` 边界（插入守卫以真实 `date('now')` 校验，
  用可插入的 2026-01-15 构造再注入基准翻转）、corpus
  `valid_to`=基准日当日 real/次日 unknown 且可用集同步
  清零、四链 `expires_at` 早于基准各 unknown、admin/class
  `valid_to` 早于基准候选为空。
- JSON/DB 同口径：`valid_from`/`valid_to`/`expires_at`
  边界与 NULL、corpus 链边界共 8 组同注入基准分类/点
  分类/覆盖/真实量/`as_of_date` 一致，具体原因一致。
- 时刻注入 `check_db`/`check`：UTC 23:59:59→00:00:00 与
  UTC+8 07:59:59→08:00:00 分类在 UTC 午夜翻转。
- 孤立方言点：`valid_from` 边界 total_points 0→1、admin
  链过期不计 total、三链 NULL 远期基准计真实点。
- 混合真实/未生效未知/合成隔离，基准到达后未知转真实
  total_points 1→2，合成仍隔离；CLI DB/JSON
  `--as-of-date`、缺省 UTC 基准标注、非法 `as_of_date`
  fail-closed。

## 历史回归（全部保留，断言不降低）

PASS/FAIL/BLOCKED 分开统计，BLOCKED 不算 PASS；本轮
blocked=0、failed=0。未修改任何历史测试文件：

- fix16 新增 78/78；fix15 82/82；fix14 49/49；fix13
  41/41；fix12 19/19；fix11 40/40；fix10 22/22；fix9
  真实 systemd 部署 24/24（专用一次性 VM 授权标记：
  root 标记文件 + 环境授权，测试后清理标记与固定路径，
  核实全部 absent、unit `LoadState=not-found`，见
  `evidence/stage2_fix16_systemd_cleanup.json`）；
  fix8 24/24；fix7 44/44；fix6 40/40；fix5 114/114；
  fix4 32/32；fix3 16/16；fix2 39/39；remediation
  81/81；stage2 16/16；hard constraints 21/21。
- 各套原始日志 `evidence/stage2_fix16_test_*_log.txt`，
  汇总 `evidence/stage2_fix16_regression_summary.json`
  （含 UTC 时刻矩阵、SQL 候选矩阵、混合统计与冻结分支
  SHA），UTC 边界证据
  `evidence/stage2_fix16_utc_boundary.txt`，systemd
  证据库 `evidence/stage2_fix16.sqlite` 及其质量检查
  `evidence/stage2_fix16_quality_db.json`（合成 1 条、
  真实 0、真实 `total_points=0`），SHA256 清单
  `evidence/SHA256SUMS-fix16.txt`，分支比较
  `evidence/stage2_fix16_branch_compare.txt`。证据均以
  `stage2_fix16` 前缀新增，未覆盖历史证据。
