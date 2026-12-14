# S04 第三阶段 V2.4 整改交付（v21-revision/v24）

基线提交 `b3c606bf1967972223078162da05e82866c8e3f6`（分支 `dialect-stage3-planning`，V2.3；
其直接父提交经远程 git 历史核实为 `d1541304ed360882cf5f1c265f50fae9f7813b48`，任务书中
V2.2 父 SHA 笔误以远程实际历史为准）。本目录为**新增** V2.4 修订子目录；V2.1/V2.2/V2.3
原始文件与证据原样保留、未覆盖、未改动。独立库版本 `v24-revision-1`（非第二阶段
schema v7）。**真实方言数据仍为 0**；全部夹具构造并标注 `is_test_fixture`，不计真实
覆盖。本交付提交独立审查，不自行宣布通过。

## 本轮两问题整改

1. **最终报告落盘失败状态不一致**：V2.3 中报告落盘后二次读取校验失败时，仅进程
   非零退出，磁盘 JSON 仍是 `all_suites_accepted=true`、无错误记录的“看似通过”
   报告。V2.4：二次读取校验失败时把磁盘报告重写为失败报告——
   `all_suites_accepted=false`、原因追加进 `run_validation_errors`（含
   `final_report_reread_validation_failed:...` 与具体 HEAD 不一致错误）、
   `head_final`/`head_unchanged` 更新为最新实际 HEAD/状态、原始日志记录
   `[final_report_reread_validation_failed]` 及 `all_suites_accepted=false`、
   重新持久化 JSON/日志/生产统计、SHA256 清单在最终落盘后生成、非零退出。
2. **`validate_final_report()` 校验缺口**：V2.3 不校验 `head_final`，且主流程在
   最终校验之后才写入 `head_final`。V2.4：校验 `commit_sha`/`head_before`/
   `head_after`/`head_final` 全部等于实际 HEAD（各自独立错误名，缺失亦拒绝）、
   每套 SHA/run_id（含 expected_*）一致、退出码/计数/接受状态一致；
   `head_final` 在最终校验前写入报告对象；篡改 `head_final` 被拒绝。

## V2.3 机制完整保留

五类证据强制核验（实际字节或可信受控存储、只传哈希拒绝）、可信存储契约、
V2.2 旧批准打开时降级 `pending_review`、HEAD 绑定（环境 SHA 必须等于实际 HEAD、
子测试伪造 SHA 拒绝、期间 HEAD 变化整轮拒绝）、A/B/C/D 状态机、撤回/派生数据
追踪、生产/夹具隔离、独立审核人/角色权限/不能自审/证据历史/授权纪元。
注册表模块仅改名 `resource_registry_v24.py` 与版本串 `v24-revision-1`，行为不变。

## 文件清单

- `01_V24_CHANGELOG.md`：变更说明（旧问题 → 新规则 → 代码位置 → 测试）。
- `02_FINAL_REPORT_PERSISTENCE_SPEC.md`：最终报告落盘一致性规范。
- `03_V23_VERIFY_EVIDENCE_AND_ISOLATION.md`：V2.3 推送后复验凭证（单独证据分支）
  + 冻结隔离 + 两段式绑定说明。
- `resource_registry_v24.py`、`schema.sql`。
- `tests/run_all.py`（7 套）、`tests/test_v24_final_report.py`（新增 6 项）、
  `tests/test_v23_evidence.py`（10）、`tests/test_v23_sha_binding.py`（8，篡改
  清单新增 head_before/head_after/head_final）、
  `tests/test_v22_revision_regression.py`（28）、
  `tests/test_run_all_robustness.py`（9）、
  `tests/test_v21_revision_regression.py`（29）、
  `tests/test_original22_regression.py`（22）。合计 112 项。
- `evidence/`：合并 JSON、原始日志、逐套 JSON、生产统计、SHA256 清单。

运行：`python3 tests/run_all.py`（须在 git 检出内，HEAD 不可读时 fail-closed）。

边界：不批量下载、不绕登录/付费/反爬、不联系任何人、不发申请、不购买、不采集
真实声音、不未授权训练、不改 schema v7/gh-pages/v79、不合并部署、无 fix17/schema v8。
