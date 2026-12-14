# 授权矩阵与权限设计（V2.1 修订）

## 1. 九项权限（分别设置、分别授权、互不推导）
| 权限 | 含义 | 必须授权的权利人角色 | 对应操作入口 |
|---|---|---|---|
| video_download | 视频文件下载 | creator | download_video |
| audio_extract | 音频提取 | creator + speaker | extract_audio |
| audio_save | 音频保存（保存发音人声音） | creator + speaker | save_audio |
| transcribe | 转写 | creator + speaker | transcribe |
| annotate | 标注（IPA/声调/普通话释义等） | creator + speaker | annotate |
| ai_training | AI 训练 | creator + speaker | export_training_set |
| commercial_use | 商业使用 | creator + speaker | export_commercial_data |
| public_display | 公开展示 | creator + speaker | public_display |
| redistribution | 再分发 | creator + speaker | redistribute |

规则：
- 创作者授权不能自动代表实际发音人授权：除裸视频文件下载外，八项涉及声音/内容使用的权限均须发音人本人单独 granted。同名创作者与发音人登记时必须提供 `same_person_verified:<依据>`，否则拒绝登记为同一人。
- 下载视频与提取、保存发音人声音分开判断：video_download granted 不推导 audio_extract/audio_save；transcribe granted 不推导 ai_training；页面公开（visibility=public）不推导任何权限。
- 已登记的 institution（机构）与 third_party_content（第三方）权利人，对每一项被申请权限都必须各自 granted，否则拒绝（原因含角色与 subtype）。
- 同一角色登记多名权利人时，每名都必须 granted（例如多位发音人）。

## 2. 权利人登记
角色：creator 创作者、speaker 实际发音人、institution 机构、third_party_content 第三方内容权利人。第三方必须给 subtype：background_music 背景音乐、film_clip 影视片段、other_speaker 其他发言人、third_party_material 第三方素材、subtitle 字幕、other。登记含显示名、身份关系说明、登记时间，并写审计。

## 3. 第三方状态（默认 pending_review）
- 资源创建时 `third_party_status=pending_review`：无法确认是否存在背景音乐/影视片段/其他发言人/第三方素材时进入 pending_review，全部受门禁操作拒绝，不得默认没有第三方权利人。
- `none_confirmed`：必须同时提供检查依据与证据引用，否则拒绝登记。
- `present`：必须提供说明，并逐一登记对应权利人及授权范围；已声明 present 但未登记任何第三方权利人时 gate 拒绝（`third_party_present_but_no_holder_registered`）。

## 4. 每项授权的必填字段
授权主体（holder_id，必须属于该资源）、权限、状态、授权范围 scope、证据 evidence_ref（及 evidence_hash、evidence_status）、有效期限 valid_from/valid_to（严格 YYYY-MM-DD 且起≤止）、撤回条件 revoke_condition、记录人 recorded_by、记录时间 recorded_at、版本号 version（每次变更递增，历史入 authorization_history）。status=granted 时缺 scope/证据/期限/撤回条件任一，或 evidence_status 非 valid，登记即被拒绝。denied/unknown/pending 可登记为非授权状态，gate 一律不通过。

## 5. gate 拒绝原因（明确、可机读）
示例：`missing_speaker_holder_for_transcribe`、`speaker_grant_missing_for_ai_training`、`speaker_grant_expired_for_transcribe`、`creator_grant_revoked_for_ai_training`、`speaker_grant_evidence_invalid_for_annotate`、`third_party_status_pending_review`、`third_party_content[background_music]_grant_missing_for_transcribe`、`institution[institution]_grant_missing_for_transcribe`、`resource_frozen_pending_withdrawal_review`、`resource_not_found`。缺少任何必要授权时返回上述明确原因且不执行对应操作；授权缺失/未生效/过期/撤回/证据无效均拒绝。
