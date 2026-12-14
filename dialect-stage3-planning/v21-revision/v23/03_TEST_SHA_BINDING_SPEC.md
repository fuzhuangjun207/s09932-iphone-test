# V2.3 测试 SHA 绑定规范（tests/run_all.py）

1. **HEAD 来源**：`commit_sha` 恒为运行前 `git rev-parse HEAD` 的实际值
   （40 位小写 hex）；不可读（非 git 检出等）fail-closed，退出码 2，不运行子测试。
2. **环境变量**：`S04_COMMIT_SHA` 不再是覆盖项。若存在，必须与 HEAD 完全一致；
   不一致退出码 2，不运行子测试、不写证据。缺省时直接用 HEAD。
3. **子测试绑定**：每套子进程环境 `S04_RUN_ID=<本轮>`、
   `S04_COMMIT_SHA=<HEAD>`、`S04_RESULT_JSON=<本轮隔离 staging>`；staging
   每轮清空，旧 JSON 永不读取。接受条件：退出码 0、JSON 存在合法、
   `run_id`/`commit_sha` 与本轮/HEAD 一致、计数自洽、FAIL=BLOCKED=0。
   子测试伪造 SHA 即该套与整轮拒绝；报告每套记录子 JSON 实际
   `commit_sha/run_id` 与 `expected_*`，伪造可见。
4. **合并核对**：`validate_final_report(combined, head, run_id, expected_suite_count)`
   核对最终 SHA=HEAD、run_id、`head_before=head_after=HEAD`、套数、
   每套 SHA/run_id/退出码/accepted/total、合并计数求和、FAIL=BLOCKED=0。
5. **HEAD 复读**：子测试后重读 `head_after`，最终校验再读 `head_final`，
   报告落盘后重读 JSON 再以新读 HEAD 校验；任一与运行前 HEAD 不一致整轮拒绝、
   总控非零退出。原始日志头记录 run_id/commit_sha/head_before/head_after/head_final。
6. **证据**：合并 JSON、逐套 JSON、原始日志、生产统计、SHA256 清单写入
   `evidence/`；`source_tree_sha256` 为源码树（不含 evidence）哈希，
   用于两段式绑定等价核验（见 `04`）。

新增测试 `test_v23_sha_binding.py`：环境不一致拒绝且不运行、一致允许、
缺省取 HEAD、子伪造 SHA 拒绝、期间 HEAD 变化拒绝、最终报告篡改拒绝、
`git_head()` 与实际 HEAD 一致、HEAD 不可读 fail-closed。
