# 音频删除、权限控制与备份清理设计（第二阶段，未落地真实音频）

状态：设计已定，尚无真实音频、对象存储或生产权限系统；不得据此宣称已上线。

## 存储与权限
- 音频本体存私有对象存储，数据库 `audio_file` 只存 `file_ref` 索引、SHA256、质量/撤回/删除状态；报告与公开页面不放直链。
- 角色最小权限：采集员仅上传自己方言点；审核员只读待核验；数据管理员处理撤回/删除；应用服务账号只读 `usable_audio` 对应对象；公众无直接列举权限。
- 读取经服务端鉴权后发短时签名 URL（建议 ≤5 分钟、单对象），禁止公开桶、禁止目录列举；传输 TLS、静态加密，密钥与数据分离保管。
- 发音人联系方式与语料库隔离存储，语料库仅匿名 `speaker_id`；导出默认脱敏并记录审计日志。

## 撤回与删除流程
1. 收到撤回：立即置 `consent_record.withdrawn_at`，相关语料/音频经 `usable_corpus`/`usable_audio` 视图即时退出（数据库触发器保证撤回不可逆）。
2. 音频置 `withdrawn=1, deletion_status='withdrawal_pending_delete'`，写入 `data_deletion_log(status='pending')` 墓碑。
3. 删除主存储对象及 CDN/缓存副本，校验对象不存在后置 `deletion_status='deleted', deleted_at, deletion_verified_by`，墓碑转 `primary_deleted`。
4. 备份按保留期滚动清理；墓碑保留至全部备份过期并转 `backup_purged`，复核后 `verified`。备份未清前不得宣称物理删除完成。
5. 恢复任何备份前必须先重放全部墓碑（撤回/删除清单）再开放读取，防止已撤回数据复活；恢复演练须抽查墓碑对象不可读。
6. 保存期限到期、法律请求同走墓碑流程；删除失败告警并保留重试记录，不静默忽略。

## 备份
- 数据库与对象存储分别备份、加密、异地副本；备份访问需双人审批并审计。
- 定期恢复演练校验 SHA256 清单与墓碑重放；演练结果记录日期、负责人、抽查对象数。

## 数据库层强制（schema v2 整改）

`usable_audio` 继承录音同意（`scope_audio=1`、未撤回/未到期）、来源录音
授权（`scope_audio=allowed` 且复审通过、在有效期）、质量 pass 与撤回/
删除状态；无录音同意的音频登记即被触发器拒绝。墓碑状态机
pending -> primary_deleted -> backup_purged -> verified 由触发器校验，
跳级/回退/删除被拒。恢复备份必须先运行
`tools/replay_tombstones.py` 重放墓碑并确认 `tombstone_violations`
为空、写入 `backup_restore_log` 后才可开放读取。
