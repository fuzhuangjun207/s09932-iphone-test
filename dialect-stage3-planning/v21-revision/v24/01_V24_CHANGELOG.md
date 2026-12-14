# V2.4 变更说明

基线 V2.3 `b3c606bf1967972223078162da05e82866c8e3f6`（父
`d1541304ed360882cf5f1c265f50fae9f7813b48`，远程历史核实）。

## 问题一：二次读取校验失败后磁盘报告仍“看似通过”

- 旧行为（V2.3 `tests/run_all.py`）：报告以 `all_suites_accepted=true` 落盘后，
  二次读取校验失败仅打印错误并使退出码非零；磁盘 JSON/原始日志/SHA256 清单
  仍对应一份无错误记录的通过报告，审查者只看文件会误判。
- 新规则：二次读取（先读新鲜 HEAD、再读磁盘 JSON）校验失败或读取异常时：
  `all_suites_accepted=false`；`run_validation_errors` 追加
  `final_report_reread_validation_failed:<原因>` 及每条具体错误（含
  `head_final_mismatch`/`commit_sha_mismatch` 等 HEAD 不一致）；
  `head_final` 更新为二次读取时的实际 HEAD、`head_unchanged` 按四字段相等重算；
  置 `final_report_reread_validation_failed=true`；原始日志追加
  `[final_report_reread_validation_failed]` 段（逐条 `reread_error=`、
  `head_final_updated=`、`all_suites_accepted=false`、
  `report_rewritten_as_failure=true`）；重新持久化
  `test_results.json`/`test_raw_log.txt`/`production_stats.json`；
  SHA256 清单在最终落盘之后生成；进程非零退出。
- 代码：`tests/run_all.py:main()` 的 `persist_report()` 与二次读取段。
- 测试：`test_v24_final_report.py` 01（第一次写入成功、二次读取 HEAD 改变：
  断言退出码非零、磁盘 JSON 记录失败、`all_suites_accepted=false`、errors 含
  HEAD 不一致、`head_final` 更新、日志记录、不留看似通过报告）、
  05（落盘后磁盘 `head_final` 被篡改，二次读取捕获并重写失败报告）。

## 问题二：validate_final_report 不校验 head_final 且写入时机过晚

- 旧行为：校验 `commit_sha`/`head_before`/`head_after` 与每套 SHA/run_id，
  不校验 `head_final`；主流程最终校验后才 `combined["head_final"]=...`。
- 新规则：`validate_final_report()` 校验四字段全部等于实际 HEAD
  （`final_report_commit_sha_mismatch`/`head_before_mismatch`/
  `head_after_mismatch`+`head_changed_during_run`/`head_final_mismatch`，
  缺失同拒绝）、`head_unchanged is True`、`all_suites_accepted is True`、
  `run_validation_errors` 为空、每套 `commit_sha`/`run_id`/
  `expected_commit_sha`/`expected_run_id`/退出码/计数一致且无 FAIL/BLOCKED。
  主流程与 `run_suites()` 均在最终校验前把 `head_final` 写入报告对象。
- 代码：`tests/run_all.py:validate_final_report()`、`run_suites()`、`main()`。
- 测试：`test_v24_final_report.py` 02（四字段逐一篡改+删除 head_final 拒绝）、
  03（每套 SHA/run_id 与接受状态篡改拒绝）、04（head_final 读取即变化时首次
  落盘已是失败报告）、06（HEAD 不变时通过报告一致且可复验）；
  `test_v23_sha_binding.py` 06 篡改清单同步新增三字段。

## 保留与未改

V2.3 全部机制保留（见 README）；注册表行为不变，仅模块改名与版本串
`v24-revision-1`（两处版本断言同步）。V2.1/V2.2/V2.3 文件证据未覆盖；
schema v7/gh-pages/deploy-candidate-v79 未触碰；无 fix17/schema v8；
真实方言数据 0，夹具不计真实覆盖。
