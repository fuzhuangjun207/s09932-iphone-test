# 数据库设计（独立 SQLite，非 schema v7）

Schema 见 `schema.sql`（与 `discovery/registry.py` 内 SCHEMA 一致，测试校验）。

| 表 | 用途 |
|---|---|
| channels | 20 类渠道目录（种子数据来自 data/channels.json） |
| regions | 地区层级节点（省/市/县/乡镇/候选方言点） |
| search_tasks | 搜索任务与搜索记录（状态/执行人/时间/结果） |
| resources | 候选资源全字段（见下） |
| resource_speakers | 说话人（与创作者分离：所在地、可信程度、与创作者关系、个人信息同意状态） |
| authorizations | 授权记录（授权方类型、范围、期限、撤回条件、证据） |
| evidence_files | 证据文件（字节重算 SHA256/可信存储/仅哈希待核、独立审核） |
| reviews | 人工审核（真实性/方言点/说话人/语音内容/数据质量） |
| license_checks | GitHub/数据集许可检查（仓库标识、许可证、证据、商用/再分发/训练、独立审核） |
| download_records | 合法下载记录（原始URL、时间、大小、文件SHA256、许可证快照哈希、下载依据） |
| duplicate_candidates | 重复/搬运/冲突线索待人工审核 |
| audit_log | 哈希链审计日志（prev_hash/entry_hash，可验篡改） |

resources 字段：唯一ID、原始URL、规范化URL、URL指纹、标题、标题指纹、来源平台、创作者及所在地、发布时间、发现时间、内容类型、候选省市县乡、候选方言点、地区判断依据/置信/状态、说话人信息及可信程度、音频/视频/字幕是否存在、是否可能多人、是否含背景音乐或影视、来源证据、授权状态、门禁状态、真实性状态、核验状态、数据来源（生产候选/合成夹具）、去重指纹、文件SHA256、合法取得依据、访问方式、登记人。未知一律 `unknown`，不编造。
