# S04 第三阶段 V2.1 完整修订文档

## 1. 背景与基线
- 仓库 fuzhuangjun207/ai-translation-full；公开署名 MR FU。
- 正式线上冻结 gh-pages v76 `853ef7499a53b64f6c7134401d36a51ae410230e`；deploy-candidate-v79 `7a9cf84b968229401a32782a6037f293607b25bf`；均未修改/部署/合并。
- 第二阶段冻结 fix16 `1e34b2bed885eaa375f77c7448b84660d66086f6`，schema v7 不变；未创建 fix17/schema v8，未修改冻结分支与历史证据。
- 第三阶段规划：V1 `ed08ae2275db76ed0664c60a8b7ec8cbe5e7ea7f`、V2 `04b84c1642a4d773e8e816eebcb02b6246b7bd4b`、V2.1 `a9d4a8fbb9f02ef8879bebb4b70dc2e7fb29b813` + `32f03092491b4a2ac24d1c925a75a9f22722cfc9`。本修订在 `dialect-stage3-planning` 新提交，新增 `v21-revision/`，保留 `v21/` 原文件与证据。
- 真实方言数据采集/真实记录/真实方言点均为 0。

## 2. 本轮整改目标
基于 V2.1 交付真正可运行的全国互联网多渠道方言资源管理基础模块：代码、数据库结构、自动化测试、可复核证据齐备，不只写设计文档。重点整改：授权边界拆分、gate() 全入口强制、四状态状态机、撤回与派生数据追踪。

## 3. 渠道与合法搜索计划
11 类渠道（抖音、快手、B站、微信视频号、小红书、地方论坛/地方网站、播客及音频平台、地方广播电视台、高校/研究机构公开资源、政府公开文化资料、权利人授权提供）为种子数据存入 `channel` 表；`register_channel()` 提供扩展机制（slug 校验、访问规则不得含绕过类标记）。`search_plan(province, city, county, township, dialect_keyword)` 按省/市/县/乡镇/方言关键词为每渠道生成合法搜索入口（`fetches_content=False`），方法仅限 `manual_or_platform_authorized_search_only`/`public_catalog_browse`/`rights_holder_provided`；`validate_search_entry()` 拒绝非法方法、非 http(s) 入口及含 bypass/paywall/crack/bulk_download/scrape/绕过登录/批量下载等标记的入口。搜索计划不抓取、不下载平台内容。

## 4. 资源登记与去重
`register_resource()` 只建发现记录（状态 A）：链接、平台、标题、创作者、发布时间（严格日期）、内容类型、公开状态（仅记录，不等于授权）、省市县乡镇、候选方言点、方言类别、判断依据、data_class（real/synthetic/unknown）。无候选点或无依据时 classification=unknown，不猜测。URL 规范化（去 utm/spm/from/share/ref 等跟踪参数）唯一去重；文件 SHA256 相同生成 `same_content_sha256` 关联；标题指纹（NFKC+去空白标点后 SHA256）相同生成 `same_title_fingerprint_suspect_repost` 疑似搬运关联。人工纠正 `correct_classification()` 必须给依据与操作者，写入 `correction_log` 与审计。

## 5. 授权边界（详见 02）
九项权限分别设置：video_download 视频文件下载、audio_extract 音频提取、audio_save 音频保存、transcribe 转写、annotate 标注、ai_training AI训练、commercial_use 商业使用、public_display 公开展示、redistribution 再分发。创作者授权不能自动代表实际发音人：除裸视频文件下载外，其余八项均须创作者+发音人各自授权；同名创作者/发音人须登记 `same_person_verified:<依据>` 才接受。下载授权不解释为提取/保存声音授权。背景音乐、影视片段、其他发言人、第三方素材、字幕登记为 third_party_content 权利人（含 subtype）及授权范围；机构权利人单独登记。第三方状态默认 `pending_review`，无法确认时不得默认无第三方权利人，全部受门禁操作拒绝；`none_confirmed` 必须有依据+证据，`present` 必须有说明且登记各权利人。每项授权必须有授权主体、范围、证据、有效期限（起止）、撤回条件、记录人、记录时间，缺一拒绝登记为 granted；证据无效/过期/撤回均使 gate 拒绝并返回明确原因。

## 6. gate() 强制门禁（详见 04）
九个操作入口（download_video、extract_audio、save_audio、transcribe、annotate、export_training_set、export_commercial_data、public_display、redistribute）统一经 `perform_operation()`→`gate()`（默认拒绝）→单次令牌→`_process_operation()`。底层处理函数无有效令牌直接调用一律拒绝；令牌绑定资源/操作/操作者/授权纪元/证据版本、5 分钟过期、单次使用。授权任何变更递增 `auth_epoch`，旧令牌与待运行任务（`create_job`/`run_job` 运行时复检）不能继续使用过期授权。允许与拒绝均写审计，绑定资源ID、权利人ID、权限类型、授权证据版本、操作者。未登记资源的下载请求（`request_download`）直接拒绝；模块不实现平台抓取/下载。

## 7. 四状态、撤回与统计（详见 04）
A 仅发现 / B 已授权 / C 已核验 / D 可训练，显式逐级转换、禁止跳级与自动升级；直接改数据库 state 字段被 SQLite 触发器中止。B 须核心链授权（下载/提取/保存/转写，含第三方清理）；C 另须当地母语者核验、方言点确认、IPA、声调、普通话释义、音频质检通过；D 另须 real 数据、训练+标注授权、方言点非 unknown、全部质量门槛；synthetic/unknown 永不进 D。撤回立即冻结任务与资源、降级至 A、标记全部派生数据、从可用训练集排除、生成模型影响报告与清理记录。统计四状态与 real/synthetic/unknown 分开；生产分项均为 0。

## 8. 关键代码路径
- `resource_registry_v21r.py`：唯一可运行模块。`CHANNELS/PERMISSIONS/OPERATIONS/REQUIRED_HOLDERS/STATES` 常量与授权矩阵；`SCHEMA` 独立库结构；`Registry.search_plan/validate_search_entry/register_channel` 合法搜索；`register_resource/declare_third_party/correct_classification` 登记去重纠正；`add_holder/grant` 权利人与授权；`gate/_require_gate` 门禁；`perform_operation` 及九个命名入口、`_issue_token/_process_operation` 令牌防绕过；`create_job/run_job` 任务纪元绑定；`add_verification/audio_qc_wav` 核验质检；`transition/_set_state` 状态机；`export_training_set/register_model_training/derived_artifacts` 派生关联；`revoke/_withdrawal_cascade/unfreeze` 撤回追踪；`stats/production_stats/migrate_v21_db` 统计与迁移。
- `schema.sql`：由模块 SCHEMA 生成的独立库 DDL（非 schema v7）。
- `tests/test_v21_revision.py`：29 项逐项测试（真实 SQLite 文件库）；`tests/test_original22_regression.py`：原 V2.1 22 项等价回归（断言不降低，不覆盖原证据）；`tests/run_all.py`：子进程运行两套、原始日志、合并 JSON、生产统计、SHA256 清单。
- `evidence/`：`test_results.json`（合并逐项）、`test_results_v21_revision.json`、`test_results_original22.json`、`test_raw_log.txt`、`production_stats.json`、`SHA256SUMS.txt`。

## 9. 严格禁止事项执行情况
未批量下载任何平台内容；未绕过登录/付费墙/访问控制/反爬；未联系创作者/发音人/高校/机构；未发送授权申请；未购买数据或产生费用；未采集真实个人声音；未使用未授权内容训练 AI（导出仅生成数据集版本记录，D 状态+训练授权双门禁）；未修改 schema v7、gh-pages、v79；未合并分支或部署。测试夹具未计入真实方言数据。

## 10. 已知限制（供独立审查）
- 同一数据库文件的直接写权限持有者理论上可伪造 `_state_guard` 行绕过触发器；触发器防的是应用层/误操作直改，生产部署需配合数据库权限与审计复核（本轮为独立规划库）。
- `download_video` 不执行网络下载，仅登记授权后的本地接收；真实取文件流程须在获得具体授权后另行批准实施。
- 音频质检为基础 WAV 检查（时长/削波/RMS/SHA256），多人/BGM/噪声仍为 unknown，须人工或模型复核后才能支撑 C/D 的质量判断（当前 C/D 另有母语核验与第三方声明门禁）。
- 撤回清理记录明确区分“注册表内阻断/排除”与“注册表外物理副本须操作者确认删除”，不虚报已删除。
