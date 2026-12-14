# S04 第二阶段第三轮整改报告: 复审批准与 Pending 解除强制绑定

基线: `dialect-stage2-fix3` `b9c292f5c76630543947f45ba1a3c859da407c8e`
新分支: `dialect-stage2-fix4`(schema v4 -> v5)
正式 `gh-pages` 未改、未部署、未覆盖 v79 与历史证据;真实方言数据仍为 0,
全部合成数据,不采集、不训练、不进入第三阶段。不自行宣布第二阶段通过。

## P0 问题与修复

原 `trg_source_auth_pending_clear_guard` / `trg_source_pending_clear_guard`
只要求 session actor+basis 且禁止与权利变更同批,提供 actor/basis 即可
直接清零五种 pending,不要求复审已批准、队列已结案。

修复(数据库触发器层,`data_source` 与 `source_authorization` 两层同规则):

1. 权利变更逐用途入队:复审队列由一行多用途改为一行一用途
   (`affected_scopes` 为单个用途),并生成新的 `pending_cycle`
   (实体新增列,队列新增 `cycle_id`);全用途实质权利变更同时把实体
   `review_status` 置 `pending_review`(data_source 新增该列),
   单用途 scope 变更不撤销无关用途。
2. 清某用途 pending 必须同时满足:session actor+basis;本次更新不含
   权利变更、`review_status` 变更或 `pending_cycle` 变更(独立步骤);
   实体 `review_status='approved'`;当前 `pending_cycle` 该用途最新
   复审队列行已 `resolved` 结案且结案人/时间/依据齐全。仅
   actor/basis、`pending_review`/`rejected`、队列
   pending/in_review/rejected、借旧周期 resolved 行,均被拒绝。
3. 队列 `resolved` 结案本身须 actor+basis+结案人/时间/依据,且实体
   `review_status` 已先 approved;队列行只能以 pending 入队并绑定实体
   当前周期与 pending 用途,身份字段不可改,终局不可改判;拒绝后
   重新复审须新建队列行。批准不再自动结案队列,清 pending 不再
   自动结案队列;`review_status='rejected'` 时未结案队列行一并
   rejected。队列批准/拒绝入审计。
4. 五用途逐行审批、逐行恢复,一用途获批不恢复其他用途;批准后仍须
   满足实际授权范围/有效期/撤销状态/来源权利/发音人同意(可用视图
   继续把关,批准不等于授权)。
5. 手动置 pending 或改 `pending_cycle` 被拒(只能权利变更失效触发器
   内部写入);`review_status` 变更与权利变更或 pending 解除同批被拒。

## 测试(真实 SQLite 文件库,原始 SQL)

新增 `tests/test_stage2_fix4.py` **32/32 PASS**,覆盖任务书全部反向
测试:actor/basis 单独清、pending_review、rejected、队列
pending/in_review、批准但范围 forbidden、批准且范围 allowed 仅恢复
获批用途、五用途分别审批恢复、两层(data_source/source_authorization)、
权利变更与批准同批、批准与解除同批、旧周期批准借用、队列结案缺
依据、手动 pending/cycle、队列以 resolved 插入。

回归(旧测试适配新批准流程:先 review approved + 逐用途队列 resolved,
再单独清 pending;断言未降低,fix3 队列断言改为逐用途五行覆盖五用途):
fix2 39/39、remediation 81/81、stage2 16/16、hard constraints 21/21、
fix3 16/16。证据在 `evidence/stage2_fix4*`(sqlite/JSON/原始日志/
五套回归日志/质量检查 JSON),SHA 清单 `evidence/SHA256SUMS-fix4.txt`。

## 修改文件

`schema.sql`(v5)、`tests/test_stage2_fix4.py`(新增)、
`tests/test_stage2_fix2.py`/`test_stage2_fix3.py`/
`test_stage2_remediation.py`(适配批准流程)、
`AUTHORIZATION_AND_CONSENT.md`、`MIGRATION.md`(v4->v5)、本报告与证据。

## 未完成

真实语料/录音/当地核验仍 0;同意书法律审查、对象存储与权限落地、
玉山实地定点 PENDING。等待 GPT 独立审查。
