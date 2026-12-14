# V2.3 隔离核对与最终提交两段式绑定说明

## 冻结隔离

- 本交付只新增 `dialect-stage3-planning/v21-revision/v23/` 文件；
  V2.1/V2.2 原始文件与证据未覆盖、未改动。
- 冻结引用不得修改：`gh-pages` `853ef7499a53b64f6c7134401d36a51ae410230e`、
  `deploy-candidate-v79` `7a9cf84b968229401a32782a6037f293607b25bf`、
  `dialect-stage2-fix16` `1e34b2bed885eaa375f77c7448b84660d66086f6`（schema v7）。
  推送前后以 `git rev-parse origin/<branch>` 复核，数值见交付报告。
- 独立库 `v23-revision-1`，不读不写 schema v7 / gh-pages / v79；
  不合并、不部署、无 fix17/schema v8。真实方言数据仍为 0，夹具不计真实覆盖。

## 两段式等价可核验绑定（诚实说明，不伪造）

提交内证据不可能绑定包含它自身的提交 SHA（自引用：写入 SHA 会改变提交内容，
从而改变 SHA）。因此采用两段式等价方案：

- **第一段（提交内证据）**：提交前在基线 HEAD
  `d1541304ed360882cf5f1c265f50fae9f7813b48` 上运行 `tests/run_all.py`，
  `evidence/test_results.json` 的 `commit_sha/head_before/head_after/head_final`
  均为该基线 SHA，并记录 `source_tree_sha256`（v23 源码树、不含 evidence 的哈希）
  与 run_id。V2.3 提交的直接父提交即该基线。
- **第二段（推送后复验）**：推送后在全新 worktree 检出最终提交，
  以最终提交为 HEAD 重跑 `tests/run_all.py`；复验合并 JSON 与原始日志的
  `commit_sha/head_*` 均为实际最终 SHA，run_id 全套一致、退出码全 0、
  FAIL=BLOCKED=0，且 `source_tree_sha256` 与第一段相同——证明最终提交中
  被测源码与第一段证据所测源码逐字节一致。复验 JSON/原始日志/SHA256 清单
  作为交付文件随报告提交（仓库外副本），其哈希在报告中列明。
- 两段关系：第一段绑定「基线父提交 + 源码树哈希」，第二段绑定「最终提交 +
  同一源码树哈希」；任一独立审查者可检出最终提交重跑并比对源码树哈希与计数，
  无需信任任何自称 SHA。
