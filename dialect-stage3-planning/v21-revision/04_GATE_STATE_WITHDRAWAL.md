# 统一授权门禁、四状态状态机、撤回与派生追踪

## 1. gate() 全入口强制
入口映射 OPERATIONS：download_video→video_download、extract_audio→audio_extract、save_audio→audio_save、transcribe→transcribe、annotate→annotate、export_training_set→ai_training、export_commercial_data→commercial_use、public_display→public_display、redistribute→redistribution。九个命名方法全部经 `perform_operation()` 统一路径：`gate()` 默认拒绝 → 允许才签发单次令牌 → `_process_operation(token,...)` 执行并登记派生数据。`export_training_set` 另要求每成员 state=D，任一失败整批拒绝。`add_verification` 经 annotate 门禁，`audio_qc_wav` 经 audio_save 门禁，`register_model_training` 对数据集每成员复检 ai_training。
- 默认拒绝：资源不存在、冻结、第三方 pending_review、权利人缺失、授权缺失/未生效/过期/撤回/证据无效/状态非 granted，任一成立即拒绝并返回明确原因清单。
- 防绕过：`_process_operation` 无令牌/伪造令牌/已用令牌/绑定不符/过期/授权纪元已变，一律拒绝并审计（`gate_token_missing_or_invalid_direct_call_forbidden` 等）。
- 授权变更失效：grant/revoke 递增 `resource.auth_epoch` 并递增授权 version；旧令牌失效；`create_job` 绑定 epoch+证据版本，`run_job` 运行时复检 gate 且 epoch 变化即冻结任务并拒绝，旧任务不能继续使用过期授权。
- 审计绑定：每次 allow/deny 记录资源ID、权利人ID列表、权限类型、授权证据版本映射、操作者、操作、原因、时间。
- 未登记资源下载请求直接拒绝；模块不实现平台抓取/下载，download_video 仅登记授权后的本地接收记录。

## 2. 四状态状态机
状态：A_discovered 仅发现、B_authorized 已授权、C_verified 已核验、D_trainable 可训练。`transition()` 只允许 A→B、B→C、C→D 逐级显式转换；跳级、自动升级、人工降级均拒绝（降级只经撤回级联）。每次变化写 `state_history`（操作者、时间、原因、前后状态）与审计。数据库触发器禁止直接 UPDATE state 与非 A 插入，绕过状态机在 SQLite 层中止。
- A→B：核心链 video_download/audio_extract/audio_save/transcribe 全部 gate 通过（含创作者+发音人、第三方清理、机构授权）。
- B→C：另须当地母语者核验完整（核验人、确认方言点非 unknown、IPA、声调、普通话释义）且音频质检通过，核心链授权仍有效。
- C→D：另须 data_class=real、方言点已确认非 unknown、annotate+ai_training gate 通过、核验与质检仍满足。synthetic 与 unknown 永不进入 D（明确拒绝原因）。
- 撤回：立即冻结相关任务与资源、降级至 A、阻止继续导出/训练（见 §3）；解冻须审查依据且无残留 revoked 授权。

## 3. 撤回与派生数据追踪
关联链：原始资源 original_resource → 原始音频 original_audio → 转写 transcript → IPA/声调/普通话释义标注 → 训练数据集版本 training_dataset_version（dataset_version+membership）→ 模型训练版本 model_training_version（model_training）。每次 gated 操作登记 derived_artifact（父级、版本、SHA256、状态）。
`revoke()` 级联（不只改状态为 A）：
1. 授权行标记 revoked、版本递增、历史入档、auth_epoch 递增、资源 frozen=1；
2. pending/running 任务全部 frozen；
3. 全部 active 派生数据标记 withdrawn_blocked 并逐项登记 cleanup_log（明确注册表外物理副本须操作者确认删除，不虚报）；
4. 数据集成员标记 excluded_withdrawn（从可用训练集排除），数据集版本标记 contaminated_requires_new_version，须生成新干净版本后才可再用；
5. 使用受影响数据集的模型生成影响分析：deployed 模型 handling_status=requires_takedown_pending_assessment，未部署模型 requires_retrain_without_withdrawn_data，继续使用/导出/训练被禁止直至重训或下线决策执行；
6. 状态经状态机守卫降级至 A 并记录 state_history；
7. 全过程生成 withdrawal_report（JSON 全文入库并返回），含冻结任务、派生标记、数据集、模型影响、清理记录。
