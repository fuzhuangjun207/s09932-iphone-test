# 最终报告落盘一致性规范（V2.4）

## 不变量

任一时刻磁盘上的 `evidence/test_results.json` 必须自洽：要么是可被
`validate_final_report(report, 实际HEAD, run_id)` 接受的通过报告
（四 SHA 字段全等于实际 HEAD、每套 SHA/run_id 一致、退出码全 0、
FAIL=BLOCKED=0、`all_suites_accepted=true`、`run_validation_errors=[]`），
要么是明确的失败报告（`all_suites_accepted=false` 且
`run_validation_errors` 非空记录原因）。禁止“进程失败但文件通过”。

## 流程（tests/run_all.py:main）

1. 读实际 HEAD 为 `commit_sha`；`S04_COMMIT_SHA` 若存在必须全等，否则
   非零退出且不运行子测试；HEAD 不可读 fail-closed。
2. 子测试绑定 run_id+HEAD；测试后重读 HEAD，变化整轮拒绝。
3. 读 `head_final` 并**先写入报告对象**，重算 `head_unchanged`，再
   `validate_final_report`；失败则记录错误、`all_suites_accepted=false`。
4. 持久化 JSON/原始日志/生产统计（日志头含四 SHA 与
   `all_suites_accepted=`）。
5. 二次读取：先读新鲜 HEAD，再读磁盘 JSON 并校验。失败/异常时按
   `01_V24_CHANGELOG.md` 问题一重写失败报告并重新持久化，非零退出。
6. SHA256 清单在最终落盘后生成，覆盖最终版报告文件。

## 校验函数契约

`validate_final_report(combined, head, run_id, expected_suite_count=None)`
返回错误列表，空列表才接受。校验：四 SHA 字段全等实际 HEAD、
run_id、套数、每套 SHA/run_id/expected_*/退出码/接受/计数、
合并计数、无 FAIL/BLOCKED、`head_unchanged/all_suites_accepted` 为真、
`run_validation_errors` 为空。篡改任一字段（含删除 `head_final`）拒绝。
