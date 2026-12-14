# 音频质检规范（V2.2）

## 1. 绑定当前授权接收音频

- `extract_audio`/`save_audio` 经 gate 成功后，该派生记录成为资源当前授权接收音频：`current_audio_derived_id`、`current_audio_sha256`、`audio_version`（递增）。
- `audio_qc_wav(rid, path, derived_id, expected_sha256?)` 经 `audio_save` gate。文件 SHA256 必须等于当前音频 SHA256，`derived_id` 必须等于当前派生 ID，期望哈希（若给）必须等于文件哈希。无关 WAV、错误派生 ID、错误 SHA256：记录 `rejected_binding` 质检尝试并拒绝，永不能取得 C/D。
- 质检记录绑定：派生记录 ID、音频 SHA256、音频版本、提交人、自动检查结果与原因、人工复核状态/审核人/时间/依据/证据。

## 2. 自动信号检查（不能证明人声）

16-bit PCM WAV：时长 ≥1s、削波比 <0.01、RMS 与静音比（静音/过弱失败）、主频能量比（Hann 窗 FFT 峰值 3-bin 能量占比 >0.90 判纯正弦/单频信号失败）。纯正弦波、静音自动失败，人工审核不可推翻（`qc_automated_failed_cannot_human_approve`）。

自动检查通过只说明信号非纯音/非静音且绑定正确，**不**证明人声存在、单人、无 BGM、噪声可接受。

## 3. 人工复核（无法自动判断一律人工，不默认通过）

- 提交时 `multi_speaker/background_music/noise` 只能 `unknown`，提交人自确认直接拒绝；人声存在性初始 `unknown_requires_human_review`。
- `review_audio_qc`：独立 `qc_reviewer`（≠质检提交人），须依据 + 证据引用 + 证据 SHA256。仅当四项全部确认才批准：`voice_presence=present`、`multi_speaker=single_confirmed`、`background_music=absent_confirmed`、`noise=acceptable_confirmed`。
- 任一项 `unknown`、多人、BGM 存在、噪声过大、人声未确认：记录未决结论、保持未批准并拒绝；该资源不能进 C/D。

## 4. C/D 条件与失效

C/D 须同时满足：质检记录 `active` + 自动通过 + 绑定当前音频派生 ID/SHA256/版本 + 人工复核 `approved` + 人声/单人/无 BGM/噪声可接受全部确认。

音频变更（新 `extract_audio`/`save_audio`）使全部旧质检自动 `invalidated`（`invalidated_at/reason` 落库，历史保留可查 `qc_history`），旧核验同时 stale；须对新音频重新质检、人工复核与母语核验后才能 C/D。
