# S04 第二阶段整改报告（GPT 审查要求，用户已批准执行）

日期：2026-12-14。仓库 `fuzhuangjun207/ai-translation-full`，独立分支
`dialect-stage2-fix`，基线（父提交）
`fe5f1b8619c664288ac222d15ea4304b308b1d51`。
未改 gh-pages、未部署、未覆盖 v79、未覆盖历史证据文件；
未采集真实语料、未训练。**本报告不宣布整改通过，等待独立复审。**
全部测试为合成数据，非真实方言语料。

## 1. P0 来源授权真正生效

- 新增 `source_authorization` 真实授权记录（许可、证明、五范围四态、
  状态、复审、有效期、授权人、依据）。B 级入库与置 `granted` 均须
  有效文字授权，仅 `authorization_proof` 非空被拒（反向测试覆盖）。
- `unknown/forbidden/needs_application` 在授权记录层或来源层任一层
  出现即不进相应用途集；商业/再分发双层检查。可用视图分用途：
  `usable_text_corpus`（`usable_corpus` 别名）、
  `usable_commercial_corpus`、`usable_training_corpus`、
  `usable_export_corpus`、`usable_audio`、`verified_corpus`。
- C 级区分来源已知与权利确认：`candidate_corpus` +
  `corpus_rights_state(source_known, rights_confirmed_text, in_usable_text)`；
  权利未知 C 只进候选集，手动改 granted 被拒。
- A 升级核查真实授权记录范围 + 文字同意 + correct 核验；手动
  granted+升级被拒。
- 来源/授权撤销或到期、同意撤回或到期，视图联查自动退出；撤销不可逆。
- 授权变更须操作者+依据，审计前后值，入复审队列，复审通过前不生效。

## 2. P0 发音人同意五范围独立

`consent_record` 增加 `scope_redistribution` 与 `expires_at`，五范围
（文字/录音/商业/AI训练/再分发）独立、默认全否、全空禁止登记。
无文字不进文字集且 granted 入库被拒；无录音音频登记被拒、不进
`usable_audio`；无商业/AI/再分发分别不进商业/训练/导出集；
`dataset_membership` 入集触发器在数据库层拒绝无范围入集。
`audio=1, text=0` 只进音频集不推导文字。同意不存在/撤回/到期全排除，
撤回全用途退出、自动建墓碑、不可逆、撤回后范围不可改。核心约束
全部在 schema 触发器/视图/CHECK 层。

## 3. P1 覆盖

`point_coverage` 全部从可用视图取：候选/建档/真实（可用 A/B）/
核验（可用 A）/录音/商业/训练/导出条数，撤回/未授权/权利不明不计；
音频继承录音同意、来源录音授权、质量与撤回状态。
`coverage_summary` 点数一律 `COUNT(DISTINCT point_id)`，区分候选点/
建档点/真实点/核验点/录音点。质量检查器条数与点数分开报告，
并检出来源/授权/同意范围与用途标记冲突、C 权利未确认、
stale 用途集成员、墓碑违规；支持 `--db` 文件库模式。

## 4. P1 审计

- 来源授权/来源权利变更触发复审队列，`audit_log` 记录前后值、
  操作者、UTC 时间、依据；无操作者/依据的授权变更被拒。
- 语料增/改/升级/撤回自动写 `record_version_log` + `audit_log`；
  更新必须 `version=version+1`。
- `audit_log`/`record_version_log` append-only：普通更新/删除/直写
  插入被拒；语料/音频/同意/来源/授权/核验/墓碑物理删除被拒。
- 墓碑状态机 `pending -> primary_deleted -> backup_purged -> verified`
  触发器校验，跳级/回退/改实体被拒，各阶段时间戳/复核人必填。
- 恢复备份先重放墓碑：`tools/replay_tombstones.py` 导出/重放，
  `tombstone_violations` 校验，`backup_restore_log` 留痕；
  已墓碑 ID 复活插入被拒。测试含旧备份复活场景重放后不复活。

## 5. 反向测试证据（真实 SQLite 文件库，原始 SQL）

- `tests/test_stage2_remediation.py`：**81/81 PASS**，文件库
  `evidence/stage2_remediation.sqlite`，JSON
  `evidence/stage2_remediation_results.json`，原始日志
  `evidence/stage2_remediation_raw_log.txt`。覆盖任务要求的至少项：
  commercial unknown 的 B 不进商业集、redistribution forbidden 不导出、
  C 权利未知不进可用、scope_text/audio/commercial/ai/redistribution
  分别拒绝对应用途、audio=1 text=0 只音频、发音人撤回全退出、
  来源撤销退出、授权变更可追溯、point_coverage 撤回后不计、
  审计不可更新删除；另含 needs_application、复审未通过、授权/同意
  到期、手动 granted、A 升级无授权、墓碑跳级、恢复重放、质量检查器
  条数/点数。
- 旧测试适配 v2 后：`tests/test_stage2.py` **16/16 PASS**
  （`evidence/stage2_remediation_test_stage2_log.txt`）；
  `tests/test_db_hard_constraints.py` **21/21 PASS**
  （`evidence/stage2_remediation_hard_constraints_log.txt`，
  输出库/JSON 在 /tmp，未覆盖历史证据）。
- 质量检查器 DB 模式输出 `evidence/stage2_remediation_quality_db.json`
  （含 pending 复审队列计数 2，为合成场景中撤销/来源变更入队未结案，
  如实保留）。

## 6. 交付文件

`schema.sql`（v2）、`tools/dialect_quality_check.py`、
`tools/replay_tombstones.py`、`tests/test_stage2_remediation.py`
（及适配后的两套旧测试）、`AUTHORIZATION_AND_CONSENT.md`、
`MIGRATION.md`、本报告、模板（含新增 `templates/source_authorization.csv`
与五范围列）、上述证据。SHA256 清单
`evidence/SHA256SUMS-remediation.txt`（清单本身除外）。

## 7. 局限与未完成（如实）

- 数据库不能核验外部授权证明真伪/签署人权限；登记与复审流程、
  法律伦理审查仍待落地。拥有库文件写权限者可绕过触发器，生产须
  最小权限 + 审计外送/WORM。
- 真实语料/录音/当地核验仍为 0；同意书法律审查、对象存储权限、
  玉山定点采集均 PENDING；第三阶段待审查批准。
- v1->v2 不自动继承可用状态，迁移须逐来源登记授权并复审
  （见 `MIGRATION.md`），未提供原地 ALTER 冒充迁移。
