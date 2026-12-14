# S04 第二阶段 fix14 整改报告

分支 `dialect-stage2-fix14`，直接父提交 (fix13)
`cb0200a3878afdcc765a137e1983439658c02bee`（远程核实一致；
fix14 完整 SHA 见分支头与交付回复，报告内不自引用）。
`gh-pages` 冻结 `853ef7499a53b64f6c7134401d36a51ae410230e`、
`deploy-candidate-v79`
`7a9cf84b968229401a32782a6037f293607b25bf` 均未修改、未部署。
schema v7 未改。真实方言数据采集仍为 0；本轮"真实口径"记录/点/
注册表均为测试构造（来源链完整以验证统计逻辑），不是真实方言
覆盖。不采集、不生成、不训练真实方言数据，不进入第三阶段。
本报告不宣布第二阶段通过，等待 GPT 独立审查。fix11 目录清理
完整所有权/混合逐条分类、fix12 四链独立核验/孤立点拒绝、
fix13 DB 四链文本复审/JSON 注册表可信边界未回退。系统对克隆
内容发出执行风险提示时，已按用户事先授权（后续自主同意、
无需再问）继续处理仓库内容并在此注明。

日期语义核实（schema v7，不擅自改变）：`data_source.expires_at`、
`source_authorization.valid_from`、`source_authorization.valid_to`
在 schema 中均为可空 `TEXT`（无 `NOT NULL`）。因此 NULL 按现有
可空语义允许（来源无到期界、授权无起止界），DB 与 JSON 一致；
空字符串/空白字符串不是 NULL，一律按非法日期拒绝。非 NULL
日期必须恰为 `YYYY-MM-DD` 且为真实日历日期；拒绝 `not-a-date`、
`2026-13-40`、`2026-02-30`、空/空白、带时间后缀与非规范格式，
不再做字符串截取/字符串比较判定有效期。

## P1-1 DB 来源有效期拒绝非法日期

修复前：`tools/dialect_quality_check.py` 的 `_chain_problems()`
对 `data_source.expires_at` 做 `str(...)[:10] < today` 字符串
截取比较，`not-a-date` 等非法日期可被当作未来日期错误通过。

修复后（差异见 `evidence/stage2_fix14_logic_diff.txt`）：

1. 新增严格日期解析 `_parse_strict_date()`（正则
   `^\d{4}-\d{2}-\d{2}$` + `datetime.date.fromisoformat` 真实
   日历校验）与 DB/JSON 共用的 `_date_problem()`；`_chain_problems()`
   对四链各自 `expires_at` 调用同一规则：非法/空白报
   `<chain>_source_expiry_invalid_date:<值>`，合法但已过期报
   `<chain>_source_expired:<值>`，合法未到期才继续核验其他条件，
   NULL 按可空语义允许。撤销仍报
   `<chain>_source_revoked_or_expired`。
2. 任一链来源日期异常 → `unknown` 并给具体原因，只进
   `unknown_*`，不计真实覆盖与真实 `total_points`；孤立方言点
   point/admin/class 来源日期异常同样不计真实 `total_points`。

## P1-2 DB 授权有效期拒绝非法日期

修复前：`_valid_auth_sql()` 与 `_classify_db_record()` 对
`valid_from`/`valid_to` 做字符串比较，非法日期可能进入有效
授权候选集合或被当作在有效期内。

修复后：

1. SQL 层严格校验：`_valid_auth_sql()` 经 `_strict_date_sql()`
   要求非 NULL 的 `valid_from`/`valid_to` 满足 `length(x)=10`
   且 `date(x)=x` 往返一致且年份非 `0000`，再与 `date('now')`
   比较。`not-a-date`/`2026-13-40`（`date()` 为 NULL）、
   `2026-02-30`（`date()` 规范化为 `2026-03-02`，往返不一致）、
   空字符串、带时间后缀均被拒绝，非法授权不得进入有效授权
   候选集合（不是只在 Python 层检查）。NULL 按可空语义允许。
2. Python 层具体原因：无有效候选时，`check_db()` 另查绑定该
   `source_id` 的全部授权并逐条核验日期，报
   `<chain>_authorization_valid_from_invalid_date:<值>`、
   `<chain>_authorization_valid_to_invalid_date:<值>`、
   `<chain>_authorization_valid_from_not_yet_effective:<值>`
   （未生效）、`<chain>_authorization_valid_to_expired:<值>`
   （已过期），同时保留历史汇总原因
   `<chain>_source_authorization_missing_or_invalid`，不以笼统
   无有效授权掩盖非法日期。非法授权被候选集排除后，同源另有
   合法授权仍可判 `real`（候选集排除语义）。
3. corpus 绑定授权单独严格校验：即使同 `source_id` 另有合法
   授权，记录绑定的授权日期非法/过期/未生效仍判 `unknown`
   并报具体原因与历史汇总 `auth_not_currently_valid`。
4. corpus/point/admin/class 四条来源链统一同一规则；JSON
   注册表来源 `expires_at` 与授权 `valid_from`/`valid_to` 改用
   同一 `_date_problem()`（含空字符串由原"允许"收紧为非法，
   与 DB 同口径），JSON 规则不宽于 DB。历史夹具无空字符串/
   带时间后缀日期依赖，无需修改历史夹具、未降低任何断言。

## 新增回归（fix14，49/49）

`tests/test_stage2_fix14.py`（真实 SQLite 文件库 + 原始 SQL
构造，沿用 `_operator_init`/trusted connection 与 fix13 构造
方式），逐项 JSON 见 `evidence/stage2_fix14_results.json`，
原始日志 `evidence/stage2_fix14_raw_log.txt`。每场景核对
`classification_counts`、`point_classification`、
`point_classification_counts`、`coverage_summary_points`、
`real_dialect_data`、`source_counts_by_classification`、
point/admin/class 各自来源计数、`contains_real_data/
contains_unknown_data/mixed_data`；非法/过期/未生效不污染
真实 `total_points`：

- DB 来源日期：合法未来 `expires_at` 允许继续核验 `real`；
  合法过去、`not-a-date`、`2026-13-40`、`2099-02-30`、
  空字符串、空白字符串、带时间后缀均 `unknown` 并报具体
  原因（其余三链 problems 为空，证明隔离）；NULL 允许 `real`。
- DB 授权日期：合法有效期 `real` 且 SQL 候选选中；
  `valid_from` 未来、`valid_to` 过去、两端 `not-a-date`、
  两端非法年月日、两端空字符串、空白、带时间后缀均
  `unknown`、具体原因、SQL 候选 `valid_auth_id` 为空；
  NULL/NULL 允许 `real`；非法授权被排除且同源合法授权可
  `real`；corpus 绑定授权非法即使同源另有合法授权仍
  `unknown`。
- 四条来源链：corpus/point/admin/class 来源日期异常各一、
  授权日期异常各一，均 `unknown`；四链互异但日期均合法仍
  `real`；任意一条异常不得 `real`。孤立方言点 point/admin/
  class 来源日期异常各一均 `unknown` 不计真实 `total_points`，
  三链日期均合法的孤立点计真实点。
- JSON/DB 同口径：同一组合法日期（来源未来到期、授权
  NULL 界）JSON 与 DB 均 `real`；非法日期、来源过期、授权
  未生效、授权过期、授权非法、空字符串日期 JSON 与 DB 均
  `unknown` 且具体原因一致、分类/点分类/覆盖/真实量一致。
- 混合真实/非法日期未知/合成隔离，真实 `total_points` 不被
  污染；CLI DB 非法来源日期 `unknown`、真实 total=0。
- 静态检查：严格校验在生产检查器内、无字符串截取比较、SQL
  候选集严格校验、schema 三日期字段可空未改、fix11/fix12/
  fix13 机制标记不回退。

real/synthetic/unknown 三类统计（纯真实/纯未知/混合，DB 与
JSON）与非法/过期/未生效日期 DB/JSON 对照证据见
`evidence/stage2_fix14_regression_summary.json` 的
`statistics` / `date_parity_evidence` 及 results 各场景
`source_chain`。

## 历史回归（全部保留，断言不降低）

PASS/FAIL/BLOCKED 分开统计，BLOCKED 不算 PASS；本轮
blocked=0、failed=0：

- fix14 新增 49/49；fix13 41/41；fix12 19/19；fix11 40/40；
  fix10 22/22；fix9 真实 systemd 部署 24/24（专用一次性 VM
  授权标记：root 标记文件 + 环境授权，测试后清理标记与固定
  路径，核实全部 absent、unit `LoadState=not-found`，见
  `evidence/stage2_fix14_systemd_cleanup.json`）；
  fix8 24/24；fix7 44/44；fix6 40/40；fix5 114/114；
  fix4 32/32；fix3 16/16；fix2 39/39；
  remediation 81/81；stage2 16/16；hard constraints 21/21。
- 各套原始日志 `evidence/stage2_fix14_test_*_log.txt`，
  汇总 `evidence/stage2_fix14_regression_summary.json`，
  systemd 证据库 `evidence/stage2_fix14.sqlite` 及其质量
  检查 `evidence/stage2_fix14_quality_db.json`（合成 1 条、
  真实 0、真实 `total_points=0`、合成点 1），
  SHA256 清单 `evidence/SHA256SUMS-fix14.txt`，
  分支比较 `evidence/stage2_fix14_branch_compare.txt`。
