# S04 第三阶段 V2.2 方案变更说明

基线：`44979f7f0bac2ad26502b27f2c5d75553c7fe671`（V2.1 修订，分支 `dialect-stage3-planning`）。V2.2 在 `v21-revision/v22/` 新增文件，不覆盖 V2.1 原始文件与证据。独立库版本 `v22-revision-1`（非第二阶段 schema v7）。真实数据仍为 0，不宣布通过。

## 通用机制：审核权限与独立性

- 审核人权限存 `actor_authority` 表，角色：`admin`、`authorization_reviewer`、`source_reviewer`、`verifier_qualification_reviewer`、`qc_reviewer`、`third_party_reviewer`、`identity_reviewer`。
- `admin` 只能由部署配置 `Registry(bootstrap_admins=[...])` 播种；无 admin 时无人能批准任何审核（默认拒绝）。只有 admin 能授予审核角色（须依据 + 证据引用 + 证据 SHA256），任何人不能凭参数自称审核人/合格核验人，admin 不能给自己授予审核角色。
- 每次审核都校验：审核人持有对应角色、审核人与提交/登记人不同（独立）、审核依据非空；出示证据字节时其 SHA256 必须与登记哈希一致。审核人、审核时间、依据、被审哈希全部落库并写审计。

## 1. real 自我声明整改

旧问题：`register_resource(data_class="real")` 直接生效，C→D 只看该字段，测试夹具与真实数据无区分。
新规则：
- 登记时 `real` 仅为声明：`claimed_data_class=real`，有效 `data_class=unknown`，`data_class_status=pending_review`。SQLite 触发器禁止插入/直改 `data_class='real'`（须经审核守卫行）。
- 真实来源证据 `submit_source_evidence`：来源类型、原始资源标识、取得方式、授权证据引用、文件 SHA256、文件版本标签/派生记录 ID、证据引用+SHA256、登记人、是否测试夹具；状态 `pending_review`。
- `review_source_evidence`：独立 `source_reviewer` 审核；批准前校验文件 SHA256 与资源当前原始文件版本一致（绑定资源 + 文件版本），哈希不匹配拒绝批准。批准后有效分类才变 `real`，分类变更写入 `data_class_history`（旧/新分类、状态、依据、操作者、审核者、来源证据 ID、时间）。
- D 必须：有效 `real` 且仍有已批准、仍绑定当前文件版本的来源证据（导出时复检）。`synthetic` 为安全降级立即生效且永不进 D、不可再升级为 real；`unknown` 永不进 D。
- `invalidate_source_evidence`：证据失效/替换时 real 降回 `unknown/pending_review`，历史保留，纪元递增。
- 测试夹具 `is_test_fixture=1` + `fixture_label` 明确标注；统计单列，`real_corpus_trainable`/`approved_real` 只计非夹具，夹具即使走完模拟链进 D 也不算真实语料。
测试：`test_v22_revision.py` 01–06、23、24、26。

## 2. 母语核验真实性整改

旧问题：`add_verification(verifier_ref, is_native_speaker=True)` 凭参数自称母语者，无身份/资格/材料/音频绑定。
新规则：
- `register_verifier_identity`：核验人独立身份记录（标识、姓名、身份依据、资格依据、资格证据引用+SHA256、方言点范围、提交人），资格状态 `pending_review`。
- `review_verifier_qualification`：独立 `verifier_qualification_reviewer` 审核（不得为提交人或核验人本人），记录审核人/时间/依据/被审证据哈希。
- `add_verification`：必须引用已登记核验人身份、核验材料引用+SHA256、核验时间、范围、确认方言点、IPA/声调/普通话释义，并绑定资源当前音频派生 ID + SHA256 + 音频版本；伪造核验人、空材料、错误音频版本在提交时拒绝。
- C/D 复检：资格已批准、被审哈希一致、方言点在资格范围内、材料齐全、音频绑定仍为当前版本；任一不满足拒绝（材料缺失/版本不匹配/资格未过均不能 C/D）。
测试：07–10、16。

## 3. 音频质检绑定整改

旧问题：`audio_qc_wav` 对任意 WAV 算 RMS/削波即通过，多人/BGM/噪声为 unknown 仍可支撑 C/D，无人声判断，无音频版本绑定。
新规则：
- 当前授权接收音频：`extract_audio`/`save_audio` 成功后登记为 `current_audio_derived_id/sha256/audio_version`；新音频使旧质检自动 `invalidated`（历史保留）、旧核验变 stale。
- `audio_qc_wav(derived_id, expected_sha256)`：文件 SHA256 必须等于当前音频派生记录；无关 WAV、错误派生 ID、错误期望哈希均记录为 `rejected_binding` 尝试并拒绝，不能取得 C/D。
- 自动信号检查：时长、削波、RMS/静音、主频能量比（FFT 峰值 3-bin 占比 >0.90 判纯正弦/单频信号）。纯正弦波、静音自动失败，人工审核不可推翻。
- 人声存在性、多人、BGM、噪声提交时只能 `unknown`（提交人不可自确认）；`review_audio_qc` 由独立 `qc_reviewer` 以依据+证据哈希确认 `present/single_confirmed/absent_confirmed/acceptable_confirmed`；unknown/多人/BGM 存在/噪声过大均不能批准、不能进 C/D。无法自动判断的项一律进人工复核，不默认通过。
- C/D 须同时满足：自动质检通过 + 绑定当前音频版本 + 人工复核批准。
测试：11–16。

## 4. 同名身份整改

旧问题：`identity_relation.startswith("same_person_verified")` 即接受，空依据可过。
新规则：同名创作者/发音人必须严格匹配
`same_person_verified:reviewer=<id>;evidence_ref=<ref>;evidence_sha256=<64hex>;basis=<非空依据>`，
且 reviewer 持有 `identity_reviewer` 权限并独立于登记人。仅前缀、只有冒号、空依据、缺审核人/证据、无权限审核人全部拒绝。
测试：17（8 种无效 + 1 种有效）。

## 5. 授权证据审核整改

旧问题：`grant(evidence_status="valid")` 提交即生效；第三方 `none_confirmed` 只需非空 basis+evidence 字符串。
新规则：
- `grant()` 为提交：新证据恒 `pending_review`，传 `evidence_status="valid"` 视为伪造自批直接拒绝；必须有范围（且范围明确覆盖该权限）、证据引用、证据文件 SHA256、有效期起止、撤回条件；授权主体必须绑定权利人 `identity_ref`。
- `review_authorization()`：独立 `authorization_reviewer` 才能标 `valid`/`rejected`，记录审核人/时间/依据/被审证据文件 SHA256；出示字节或声明哈希与登记不一致拒绝。gate 复检：证据 pending/rejected、被审哈希与当前证据哈希不一致（替换/篡改）、范围不覆盖、主体绑定不符、过期/未生效/撤回，全部拒绝并给出机读原因。
- 第三方 `none_confirmed`：提交须可复核检查材料（材料引用+SHA256+检查方法+检查范围），提交后仍 `pending_review` 并阻断 gate；独立 `third_party_reviewer` 审核材料（字节哈希须一致）后才生效。`present` 立即阻断并须登记第三方权利人。
- 历史保留：`authorization_history` 记录每次提交/审核/替换的旧新状态、版本、操作者、证据引用/哈希/状态、审核人。证据变更递增 `auth_epoch` 并显式失效全部未用 gate 令牌；待运行任务运行时复检纪元与 gate，旧任务不能继续。
测试：18–22。

## 6. tests/run_all.py 整改

旧问题：子进程失败仍读上次 evidence JSON 合并，退出码不参与判定，无运行 ID/提交绑定。
新规则（`tests/run_all.py`，可导入 `run_suites()` 供模拟测试）：
- 每轮生成新 `run_id`；每套子进程以环境变量 `S04_RUN_ID/S04_COMMIT_SHA/S04_RESULT_JSON` 指向本轮隔离 staging 目录，运行前整目录清理，绝不读上次 JSON。
- 接受条件：子进程退出码 0、结果文件存在、JSON 合法、run_id 与 commit_sha 与本轮一致、`total=len(results)=passed+failed+blocked`、逐项计数与汇总一致、failed=blocked=0。任一 exit_code 非零不得 PASS。
- 失败/超时/异常/结果缺失/JSON 损坏/绑定不一致 → 总控非零退出。合并 JSON 绑定 run_id、commit_sha（运行时 git HEAD）、逐套退出码与计数、源码树哈希、生产统计；原始日志含 run_id/commit_sha。
测试：`test_run_all_robustness.py` 01–09（模拟子进程失败/超时/缺失/损坏/旧 JSON 残留/绑定不一致/计数不一致/启动失败）。

## 回归

原 V2.1 22 项与 V2.1 修订 29 项以副本形式在新 runner 下运行，针对未改动的旧模块，断言不降（diff 仅导入路径、证据输出隔离与 run 绑定字段）。V2.2 新增 28 + 9 项，合计 88 项，逐项 PASS/FAIL/BLOCKED 见 `evidence/test_results.json`。
