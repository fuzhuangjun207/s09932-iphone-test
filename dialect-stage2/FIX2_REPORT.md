# S04 第二阶段第二轮补充整改报告

日期：2026-12-14。仓库 `fuzhuangjun207/ai-translation-full`，新独立分支
`dialect-stage2-fix2`，基线（父提交）`dialect-stage2-fix`
`f9fe28b49a53dba7afced2d5f7d227a4507245ed`。未改 gh-pages
（`853ef7499a53b64f6c7134401d36a51ae410230e`）、未部署、未覆盖 v79
与历史证据；未采集真实语料、未训练、未进第三阶段。
**真实方言数据仍为 0**，全部测试为合成数据。
**本报告不宣布第二阶段通过，等待独立复审。**

## P0-01 来源权利变更立即失效（分用途）

- `data_source` 与 `source_authorization` 各新增五用途
  `pending_text/audio/commercial/ai_training/redistribution`。
- 实质权利变更触发器按影响范围置 pending：license/proof/
  rights_status/有效期/撤销/status 变更 -> 五用途全部 pending；
  `commercial_use`/`redistribution`/`scope_*` 变更 -> 只 pending
  对应用途。可用视图逐用途检查 pending，变更后立即退出受影响
  用途集，不沿用旧 confirmed；无关用途不受影响。
- 复审队列记录 `affected_scopes`；复审批准是单独一步清除 pending
  （须 session 操作者+依据，与权利变更同批清除被拒），入审计并
  按范围结案队列；复审拒绝不清除 pending，不得恢复。批准只恢复
  获批范围，且恢复后仍须满足实际授权范围（批准不等于授权）。

## P0-02 语料精确绑定授权与同意

- 视图与全部触发器删除 `(id IS NULL OR ...)` 借用逻辑，只认
  `sa.auth_id = corpus.source_authorization_id` 与
  `k.consent_id = corpus.consent_id`。
- 有发音人语料 `consent_id` 为空入库/更新被拒；granted/B 语料
  `source_authorization_id` 为空被拒；consent 的 speaker、授权的
  source 不匹配被拒；同一发音人多份同意、同一来源多份授权不得
  互相借用（绑 text-only 同意不进商业集、绑 commercial forbidden
  授权不进商业/导出集，音频登记同理）。
- UPDATE 改 speaker/consent/source/auth 任一绑定均重新校验；
  A 升级、granted 置位、用途集入集、音频登记均走精确绑定视图/触发器。
- 新增 `corpus_origin` 显式数据类型：有发音人须 `speaker_field`，
  无发音人须 `public_dataset/legacy/ai_draft`，不得以空字段绕过；
  C 级候选可暂无授权记录但永不进可用集。

## P1-03 发音人墓碑完整传播

- 可用视图排除 speaker/consent/corpus/source/auth 任一墓碑关联数据，
  speaker 墓碑后关联语料/音频立即退出全部用途集。
- `tombstone_violations` 新增 speaker（仍有未撤回同意/语料/音频）
  与 source_authorization 违规检出。
- `tools/replay_tombstones.py`：speaker 墓碑重放传播到全部
  consent（撤回）/corpus（撤回）/audio（待删）并逐实体建墓碑；
  同意撤回传播改为精确 consent_id，不再按 speaker 扩大；
  重放后校验全部用途集无墓碑数据。旧备份测试含真实关联
  1 发音人 + 2 语料 + 1 音频，重放后全退出、违规 0。
- 已墓碑发音人同 ID 重插、新同意、新语料、换绑复活均被拒；
  source/auth/consent 墓碑同理。

## 测试证据（真实 SQLite 文件库，原始 SQL）

- 新增 `tests/test_stage2_fix2.py`：**39/39 PASS**，文件库
  `evidence/stage2_fix2.sqlite`，JSON `evidence/stage2_fix2_results.json`，
  原始日志 `evidence/stage2_fix2_raw_log.txt`。覆盖任务书全部反向
  测试：权利变更退出/拒绝不恢复/批准只恢复获批范围、空 consent/
  空 auth 绑定被拒、错误绑定被拒、多同意/多授权不借用、UPDATE
  改绑重校验、speaker 墓碑重放全退出、质量检查器 0 复活、旧备份
  墓碑有效。
- 回归（适配精确绑定与分用途失效口径，历史证据文件未覆盖）：
  `test_stage2_remediation.py` 81/81、`test_stage2.py` 16/16、
  `test_db_hard_constraints.py` 21/21，日志
  `evidence/stage2_fix2_*_log.txt`。
- 质量检查器新增精确绑定违规与 pending 权利实体统计，DB 模式输出
  `evidence/stage2_fix2_quality_db.json`。
- SHA256 清单 `evidence/SHA256SUMS-fix2.txt`（清单本身除外）。

## 修改文件

`schema.sql`（v2->v3）、`tools/replay_tombstones.py`、
`tools/dialect_quality_check.py`、`tests/test_stage2_fix2.py`（新增）、
三套旧测试（适配新口径）、`MIGRATION.md`、
`AUTHORIZATION_AND_CONSENT.md`、`templates/corpus_collection.csv`
（新增 corpus_origin 列）、本报告与上述证据。

## 局限

数据库不能核验外部授权证明真伪；拥有库文件写权限者可绕过触发器，
生产须最小权限+审计外送。真实语料/录音/当地核验仍为 0，同意书
法律审查、玉山定点采集 PENDING。
