# S04 第二阶段 fix12 整改报告

分支 `dialect-stage2-fix12`，直接父提交 (fix11)
`e82d394100190ac884e7bcdaf5fd6b758397b7fe`（fix10
`c44ef9e16e9b73b94066984a596783a4bbe0a69e`）。`gh-pages` 冻结
`853ef7499a53b64f6c7134401d36a51ae410230e`、
`deploy-candidate-v79`
`7a9cf84b968229401a32782a6037f293607b25bf` 均未修改、未部署。
schema v7 未改。真实方言数据采集仍为 0；本轮"真实口径"记录/点
均为测试构造（来源链完整以验证统计逻辑），不是真实方言覆盖。
不采集、不训练、不进入第三阶段。本报告不宣布第二阶段通过，
等待独立审查。fix11 目录清理完整所有权与混合逐条分类未回退。

## P1 无来源方言点不能认定真实

修复前：无记录孤立方言点只要 `admin_data_version` 非空，且
`point_source_id is None` 或（有许可证且权利 confirmed），即判
`real` 并计入 `coverage_summary_points.total_points` 真实口径——
无来源反而认定真实；且记录分类未核验方言点来源与语料来源的
关系，`admin_division.source_id` 未获取验证，分类来源还被要求
与语料来源相同（假设同一 source_id）。

修复后（`tools/dialect_quality_check.py`，差异见
`evidence/stage2_fix12_logic_diff.txt`）：

1. 四条来源链分别获取、分别核验，不混为一个来源：
   语料 `corpus_record.source_id`、方言点
   `dialect_point.source_id`、行政区划
   `admin_division.source_id`、语料分类
   `dialect_classification.source_id`。SQL 分别 JOIN 各自
   `data_source`（名称/类型/许可证/授权证明/权利状态/撤销/
   过期/待复审），并分别子查询各自有效授权（`granted` + 文本
   复审 `approved` + `scope_text=allowed` + 无待复审 + 未撤销
   + 在有效期内）；语料授权另须与记录绑定且当前有效。
2. 每条链完整才可证明真实：来源记录存在、许可证与授权证明
   齐全、权利 `confirmed`、未撤销/未过期/无待复审、有效授权
   存在。任一链 `source_id` 缺失 / 来源不存在 / 权利未确认 /
   授权缺失或无效 → `unknown` 并输出具体原因（如
   `point_source_missing`、`point_source_not_found:<id>`、
   `point_source_rights_not_confirmed`、
   `point_source_authorization_missing_or_invalid`、
   `admin_source_missing`、`class_source_not_found:<id>`），
   只进 `unknown_*`，不计真实覆盖与真实 `total_points`。
3. `admin_data_version` 只是区划数据版本标记，不构成来源
   证明：无记录、无 `point_source_id` 的孤立方言点一律
   `unknown`（原因含
   `admin_data_version_alone_does_not_prove_real_point`）。
   孤立点须方言点 + 区划（及已登记分类）来源链完整才按真实
   方言点统计；合成孤立点只进 `synthetic_fixture_*`。
4. 允许不同来源：四链 `source_id` 互异但各自完整时按实际
   核验判 `real`，不错误拒绝；不一致且任一链未核验时不得
   直接 `real`。逐条输出 `source_chain`（四链各自
   source_id/名称/许可证/证明/权利/有效授权 ID/问题清单），
   `point_classification_detail` 给出每点类别、是否孤立、
   原因与三链详情；`source_counts_by_classification`（语料）
   与 point/admin/class 三组来源计数、按点分类的来源计数、
   `point_classification_counts` 可互相核对。
   `contains_*`/`mixed_data` 同时考虑记录与方言点分类。
5. JSON 输入同口径：真实口径记录须补齐 point/admin/class
   来源链字段（`*_source_id/license/proof/rights_status/
   authorization_id`、`*_authorization_status=granted`、
   `*_auth_scope_text=allowed`）并分别核验；JSON 报告新增
   `point_classification`、`coverage_summary_points` 与各链
   来源计数。历史夹具（stage2/remediation/fix10/fix11 的真实
   口径 JSON、fix11 DB 区划 `source_id`）补齐完整来源链，
   原断言条数/点数/覆盖强度不变——不是以改夹具掩盖缺失，
   缺失场景由 fix12 新增回归逐项验证为 `unknown`。

## 新增回归（fix12，19/19）

`tests/test_stage2_fix12.py`，逐项 JSON 见
`evidence/stage2_fix12_results.json`，原始日志
`evidence/stage2_fix12_raw_log.txt`：

- 孤立点：无 `point_source_id` → unknown；有 ID 但来源不
  存在 → unknown；权利未确认 → unknown；无有效授权 →
  unknown；完整链 → 真实方言点（`total_points=1`，
  `real_dialect_data=0`）；区划来源缺失 → unknown。
- 记录：点来源与语料不一致且点链权利未确认 → unknown；
  区划来源缺失 → unknown；分类来源不存在 → unknown；
  四链互异各自完整 → real（四组来源计数各 1）。
- 合成点（记录点 + 孤立点）只进 synthetic（真实口径全零，
  `synthetic_total_points=2`）；混合库真实记录不受合成/未知
  点影响（真实 `total_points=1`、`real_dialect_data=1`）；
  3 个未知来源点不污染真实 `total_points`；纯真实/纯合成/
  纯未知、CLI、JSON 同口径均验证
  `classification_counts`、`point_classification`、
  `coverage_summary_points`、`real_dialect_data`、
  `source_counts_by_classification` 关系正确。

纯真实/纯合成/混合/未知统计汇总见
`evidence/stage2_fix12_regression_summary.json` 的
`statistics`；孤立点与来源不一致逐项详情在
`stage2_fix12_results.json` 的 `evidence` 各场景
`point_classification_detail` / `classification.source_chain`。

## 历史回归（全部保留，断言不降低）

PASS/FAIL/BLOCKED 分开统计，BLOCKED 不算 PASS；本轮
blocked=0、failed=0：

- fix12 新增 19/19；fix11 40/40；fix10 22/22；
  fix9 真实 systemd 部署 24/24（专用一次性 VM 授权标记：
  root 标记文件 + 环境授权，测试后清理标记与固定路径，
  核实全部 absent、unit `LoadState=not-found`，见
  `evidence/stage2_fix12_systemd_cleanup.json`）；
  fix8 24/24；fix7 44/44；fix6 40/40；fix5 114/114；
  fix4 32/32；fix3 16/16；fix2 39/39；
  remediation 81/81；stage2 16/16；hard constraints 21/21。
- 各套原始日志 `evidence/stage2_fix12_test_*_log.txt`，
  汇总 `evidence/stage2_fix12_regression_summary.json`，
  systemd 证据库 `evidence/stage2_fix12.sqlite` 及其质量
  检查 `evidence/stage2_fix12_quality_db.json`（合成 1 条、
  真实 0、真实 `total_points=0`、合成点 1），
  SHA256 清单 `evidence/SHA256SUMS-fix12.txt`，
  分支比较 `evidence/stage2_fix12_branch_compare.txt`。
