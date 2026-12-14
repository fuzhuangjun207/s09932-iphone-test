# S04 第二阶段 fix13 整改报告

分支 `dialect-stage2-fix13`，直接父提交 (fix12)
`fa4943168d9d45bb3532639040c5987dc5b24248`（远程核实一致；
fix13 完整 SHA 见分支头与交付回复，报告内不自引用）。
`gh-pages` 冻结 `853ef7499a53b64f6c7134401d36a51ae410230e`、
`deploy-candidate-v79`
`7a9cf84b968229401a32782a6037f293607b25bf` 均未修改、未部署。
schema v7 未改。真实方言数据采集仍为 0；本轮"真实口径"记录/点/
注册表均为测试构造（来源链完整以验证统计逻辑），不是真实方言
覆盖。不采集、不训练、不进入第三阶段。本报告不宣布第二阶段
通过，等待 GPT 独立审查。fix11 目录清理完整所有权/混合逐条
分类、fix12 四链独立核验/孤立点拒绝未回退。系统对克隆内容发出
执行风险提示时，已按用户事先授权（后续自主同意、无需再问）继续
并在此注明。

## P1-1 DB 四条来源链文本复审

修复前：`tools/dialect_quality_check.py` 的 `_chain_problems()`
只查 `pending_text`，未查各链 `data_source.review_status_text`
（默认 `pending_review`），来源文本未复审也可判 `real`。

修复后（差异见 `evidence/stage2_fix13_logic_diff.txt`）：

1. SQL 分别 JOIN 四链各自 `data_source` 并获取
   `ds/pds/ads/cds.review_status_text`（别名
   `source/point_source/admin_source/class_source_review_status_text`，
   记录与孤立点两处查询一致）；`_chain_of()` 分别提取
   `review_status_text`，不串用。
2. `_chain_problems()` 必须同时满足：
   `review_status_text == approved`（否则
   `<chain>_source_review_status_text_not_approved:<值>`）、
   `pending_text == 0`（缺失/为 1 分别报
   `pending_text_missing`/`pending_review_text`）、
   `rights_status == confirmed`、许可证与授权证明齐全、
   未撤销未过期，且存在绑定该 `source_id` 的有效文本授权
   （`granted` + 授权文本复审 `approved` + `scope_text=allowed`
   + 无待复审 + 未撤销 + 在有效期内；corpus 授权另与记录
   `source_authorization_id` 绑定并逐项核验，过期/撤销/未生效
   报 `auth_not_currently_valid`）。非 approved/缺失 → `unknown`
   并给具体原因，只进 `unknown_*`，不计真实覆盖与真实
   `total_points`。
3. 四链分别检查、允许 `source_id` 互异各自完整判 `real`，
   不退回四链同源；逐条 `source_chain` 输出四链各自
   `review_status_text/pending_text/valid_auth_id/problems`。

## P1-2 JSON 注册表可信边界

修复前：`_json_chain_problems()` 仅查记录自填字段是否填写，
自填 `source_id/authorization_id/granted` 字符串即可判 `real`。

修复后：

1. 明确可信边界：记录自填 ID/`granted`/`approved`/许可证/证明
   只是待核验声明，不是证明。JSON 判 `real` 必须另有可验证
   来源注册表 + 授权注册表，由可信调用方以
   `check(..., source_registry=..., authorization_registry=...)`、
   顶层 `{"records": [...], "source_registry": [...],
   "authorization_registry": [...]}` 或 CLI
   `--source-registry/--authorization-registry` 独立文件提供。
   注册表是调用方断言的可信参考数据，检查器核验记录与注册表
   实体的一致性/绑定，不能证明注册表外部真实性。
2. 来源实体须含 `source_id`/名称/类型/许可证/授权证明/权利
   状态/撤销/到期/`review_status_text`/`pending_text`；授权
   实体须含 `authorization_id/source_id`/授权状态/
   `review_status_text/scope_text/valid_from/valid_to`/撤销/
   `pending_text`。逐链（corpus/point/admin/class）验证来源与
   授权实体存在（虚假 ID 报 `<chain>_source_not_found:<id>` /
   `<chain>_authorization_not_found:<id>`，不能证明存在）、授权
   `source_id` 与该链 `source_id` 完全匹配（否则
   `authorization_source_mismatch`）、`granted`、文本复审
   `approved`、`scope_text allowed`、未撤销、无待复审、在
   有效期（过期/未生效分别报具体日期原因）；corpus 授权还须
   与记录 `source_authorization_id` 绑定且 `source_id` 与
   `corpus_record.source_id` 一致。自填声明与注册表不一致报
   `registry_mismatch`，不采信自填值；注册表合成标记判合成。
3. 无可验证注册表 → fail-closed `unknown`，原因含
   `json_source_registry_unverifiable`；空注册表则实体不存在
   `unknown`。JSON 规则与 DB 一致、不更宽松。JSON 报告新增
   `json_source_registry_verifiable`、注册表计数与逐条
   `source_chain`（含注册表实体与 problems）。

历史夹具修改说明：stage2/remediation/fix10/fix11/fix12 的真实
口径 JSON 夹具补齐独立来源+授权注册表实体（原自填字段保留作
待核验声明），原断言条数/点数/覆盖强度不变；fix12 区划权利
未确认场景改用独立区划来源实体（注册表 `rights_status=unknown`），
因自填 `unknown` 与注册表 `confirmed` 不一致只会报 mismatch，
不能证明权利未确认。不是以改夹具掩盖缺失，缺失/待审/虚假 ID
场景由 fix13 新增回归逐项验证为 `unknown`。

## 新增回归（fix13，41/41）

`tests/test_stage2_fix13.py`，逐项 JSON 见
`evidence/stage2_fix13_results.json`，原始日志
`evidence/stage2_fix13_raw_log.txt`。每场景核对
`classification_counts`、`point_classification`、
`point_classification_counts`、`coverage_summary_points`、
`real_dialect_data`、`source_counts_by_classification`、
point/admin/class 各自来源计数、`contains_real_data/
contains_unknown_data/mixed_data`；待审/无效/无法验证不污染
真实 `total_points`：

- DB：四链 approved 且互异完整 `real`；corpus/point/admin/
  class 各自 `pending_review` → `unknown`（其余三链 problems
  为空，证明不串用）；四链分别 `rejected` 不得 `real`；
  `pending_text=1` 不得 `real`；来源复审通过但授权待审不得
  `real`；授权过期/撤销/未生效、corpus 绑定授权过期不得
  `real`；孤立点 point 链待复审 `unknown`；混合真实/待审
  未知隔离；纯合成隔离；CLI 待复审 `unknown`。
- JSON：仅完整自填字符串无注册表不能 `real`；
  `source_id` 不存在、`authorization_id` 不存在、授权属另一
  `source_id`、来源文本复审 pending/rejected、授权文本复审
  pending/rejected、授权过期/撤销/未生效、`scope_text` 不
  允许、来源 `pending_text=1`、自填 approved 但注册表 pending
  均 `unknown`；四链独立完整授权正确绑定才 `real`；空注册表
  fail-closed；corpus 绑定不符 `unknown`；混合真实/未知/合成
  隔离；CLI 带注册表 `real`、无注册表 `unknown`。

real/synthetic/unknown 三类统计（纯真实/纯合成/纯未知/混合，
DB 与 JSON）见 `evidence/stage2_fix13_regression_summary.json`
的 `statistics`；DB 四链复审证据与 JSON 注册表绑定证据见同文件
`db_four_chain_review_evidence` / `json_registry_binding_evidence`
及 results 各场景 `source_chain`。

## 历史回归（全部保留，断言不降低）

PASS/FAIL/BLOCKED 分开统计，BLOCKED 不算 PASS；本轮
blocked=0、failed=0：

- fix13 新增 41/41；fix12 19/19；fix11 40/40；fix10 22/22；
  fix9 真实 systemd 部署 24/24（专用一次性 VM 授权标记：
  root 标记文件 + 环境授权，测试后清理标记与固定路径，
  核实全部 absent、unit `LoadState=not-found`，见
  `evidence/stage2_fix13_systemd_cleanup.json`）；
  fix8 24/24；fix7 44/44；fix6 40/40；fix5 114/114；
  fix4 32/32；fix3 16/16；fix2 39/39；
  remediation 81/81；stage2 16/16；hard constraints 21/21。
- 各套原始日志 `evidence/stage2_fix13_test_*_log.txt`，
  汇总 `evidence/stage2_fix13_regression_summary.json`，
  systemd 证据库 `evidence/stage2_fix13.sqlite` 及其质量
  检查 `evidence/stage2_fix13_quality_db.json`（合成 1 条、
  真实 0、真实 `total_points=0`、合成点 1），
  SHA256 清单 `evidence/SHA256SUMS-fix13.txt`，
  分支比较 `evidence/stage2_fix13_branch_compare.txt`。
