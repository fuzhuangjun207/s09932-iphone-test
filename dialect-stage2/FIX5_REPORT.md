# S04 第二阶段 fix5 整改报告: 单用途复审凭证

基线: `dialect-stage2-fix4` `f22d10c199a94fc65bed5d59fe2bf5eecef37e80`
新分支: `dialect-stage2-fix5`(schema v5 -> v6), 独立 worktree 完成。
正式 `gh-pages` 未改、未部署、未覆盖 v79 与 fix4/历史证据; 真实方言
数据仍为 0, 全部合成数据, 不采集、不训练、不进入第三阶段。
不自行宣布第二阶段通过, 等待独立审查。

## P0 问题与修复

- P0-01 `source_authorization` 只改单 `scope_*` 时 pending 入队但汇总
  `review_status` 仍 `approved`; P0-02 `data_source` 只改
  `commercial_use`/`redistribution` 同理; P0-03 队列结案只查汇总
  `approved`, 旧批准可用于新周期结案清 pending。

设计选择(最小且正确): **逐用途周期 + 逐用途状态 + 绑定队列的凭证**,
而非实体单周期推进——单用途变更若推进实体单周期, 会使其他用途未结案
队列/凭证失效(误伤); 逐用途周期使新周期只影响受影响用途。

1. 两实体各新增 `pending_cycle_<purpose>`、`review_status_<purpose>`
   (五用途)。任一权利字段变更(含单用途 `scope_*`、`commercial_use`、
   `redistribution`, 及 license/proof/granted_by/status/有效期/撤销/
   rights_status/expires_at/authorization_proof 等全用途字段)只推进
   受影响用途新周期、置其 pending 与逐用途 `pending_review`, 并把
   汇总 `review_status` 置 `pending_review`(失效条件补齐); 未受影响
   用途周期/状态/队列/凭证不变。可用视图改按逐用途状态把关, 故只改
   商业只退出商业(派生视图随 text 的既有口径除外), 不误伤其他用途。
   手动汇总 `approved` 在任一用途 pending 时被触发器拒绝, 不能替代
   逐用途凭证; 插入时伪造逐用途状态/周期/pending 被拒。
2. 新增凭证表 `review_approval`: 实体类型/id、source/auth、queue_id
   (唯一)、cycle_id、purpose、批准人/日期/依据、decision=approved。
   触发器保护: 只能针对当前逐用途周期、当前 pending 用途的未结案
   队列行创建; 批准人/依据须与 session actor/basis 一致、日期为当日;
   批准人不得为该周期权利变更人(queue.created_by, 由触发器写入)、
   依据不得与权利变更依据相同(批准与权利变更不得同批/同一人);
   不可改/删/重复; 创建入审计并置逐用途状态 approved, 不自动清
   pending。旧周期/旧队列/用途或实体不匹配的凭证一律被拒。
3. 队列 `resolved` 必须有绑定本队列行+当前周期+该用途的凭证, 且
   结案人/时间/依据与凭证完全一致、实体/授权/用途/cycle 与当前逐
   用途周期一致; 仅旧汇总 approved 不能结案。队列身份字段
   (cycle_id/affected_scopes/created_by 等)不可改, 终局不可改判,
   重复同周期同用途队列行、旧周期队列行、未 pending 用途队列行被拒;
   有凭证的队列不得改判 rejected。拒绝后重新复审须新建队列行。
4. 清 pending 必须同时满足: 本周期本用途凭证存在 + 该用途最新队列
   行已 resolved 且与凭证一致 + 逐用途状态 approved + 独立后续操作
   (同一更新不含权利/review/周期变更, session basis 不同于凭证
   依据; 批准与清 pending 同批被拒)。仅批准一用途只恢复该用途。
5. 批准不等于授权: 真实授权范围/有效期/撤销/来源权利/发音人同意
   仍由可用视图独立把关(forbidden 批准后仍不进集, 双层 pending
   须两层分别批准)。

局限: SQLite 触发器无法识别事务提交边界, "同批"以同一语句及同一
操作者/依据强制分离实现, 每一步均由触发器顺序校验; 批准日期粒度
为日。拥有数据库文件写权限者可绕过触发器(同既有声明), 生产须配合
最小权限与审计外送。

## 测试(真实 SQLite 文件库, 原始 SQL)

新增 `tests/test_stage2_fix5.py` **114/114 PASS**:
- auth 五用途逐项只改单 scope: 先建旧周期批准, 再变更; 验证仅该
  用途 pending+新周期+逐用途 pending_review、汇总 pending_review、
  其他用途不误伤; 无凭证 resolved、借旧周期凭证、新队列配旧
  cycle、无批准清 pending、手动汇总 approved、同批清 pending 均被
  拒; 本周期凭证后仅该用途恢复。
- ds 只改 commercial_use、redistribution 同上逐项; 其他来源权利
  字段 license/authorization_proof/expires_at/rights_status 逐项
  全用途失效、仅 text 批准不错误恢复其余; revoked 终局。
- 未受影响用途周期不推进、旧队列不失效; 多用途同时变更逐用途
  恢复; 拒绝后重新复审; 双层 pending 分别批准; forbidden 批准
  不进集。
- 直接 SQL 篡改: 改旧队列 resolved 结案人/状态、改 cycle_id/
  affected_scopes/created_by、删队列/凭证、改凭证、重复凭证/队列、
  伪造批准人/时间/依据/用途/实体、权利变更人自批、同 basis 批准、
  同一语句权利+批准/批准+清 pending、插入伪造逐用途状态/周期,
  全部被拒。

回归全部保留、断言未降低: fix2 39/39、remediation 81/81、
stage2 16/16、hard constraints 21/21、fix3 16/16、fix4 32/32。
旧测试适配: 批准 helper 改为 凭证->队列 resolved->不同 basis 清
pending(fix2/fix3/remediation/fix4); 队列拒绝的 resolution_basis
改为与 session basis 一致(fix2/fix3); fix4 两处"汇总 approved 后
队列未结案清 pending"改为"凭证已批准后队列未结案清 pending"。
证据在 `evidence/stage2_fix5*`(sqlite/JSON/原始日志/六套回归日志/
质量检查 JSON), SHA 清单 `evidence/SHA256SUMS-fix5.txt`。

## 修改文件

`schema.sql`(v6)、`tests/test_stage2_fix5.py`(新增)、
`tests/test_stage2_fix2.py`/`test_stage2_fix3.py`/`test_stage2_fix4.py`/
`test_stage2_remediation.py`(适配凭证流程)、
`AUTHORIZATION_AND_CONSENT.md`、`MIGRATION.md`(v5->v6)、本报告与证据。

## 未完成

真实语料/录音/当地核验仍 0; 同意书法律审查、对象存储与权限落地、
玉山实地定点 PENDING。等待 GPT 独立审查。
