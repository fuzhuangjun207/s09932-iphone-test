# S05-B2.1 浏览器登录接管适配层 + 任务队列修复 + 证据绑定（2026-12-14）

## 真实状态（不夸大）
- **抖音/快手/B站真实登录后站内搜索：BLOCKED**。通用子代理不能操作 live browser；真实验证必须由父代理 live-browser 任务打开官方入口、**用户本人亲自登录**、回传页面 snapshot 后由系统验证。本轮只交付可运行代码 + 本地 HTML 夹具测试，**夹具通过 ≠ 真实接管成功**。
- 已有直连候选 22 条全部 A 级；已授权 0、已核验真实 0、可训练 0、真实方言点 0、确认独立来源 0。未下载/提取/转写/训练任何未授权资源。

## 代码
- `discovery_search/browser_handoff.py`
  - 平台入口/搜索 URL 模板：抖音 `https://www.douyin.com/`、搜索 `https://www.douyin.com/search/{query}`；快手 `https://www.kuaishou.com/`、搜索 `https://www.kuaishou.com/search/video?searchKey={query}`；B站 `https://www.bilibili.com/`、搜索 `https://search.bilibili.com/all?keyword={query}`。模板未经真实登录验证，工单注明重定向时改用站内搜索框并记录实际 URL。
  - `detect_page_state()`：页面状态检测（logged_in_accessible / login_required / login_expired / captcha_or_risk / rate_limited / paywall / unknown），fail-closed；域名不符或证据不足绝不判已登录。**用户回复“已登录”不构成验证**，必须有页面证据（强登录标记 + 弱标记/搜索结果佐证）。
  - `extract_search_results()`：DOM/链接提取，仅平台内容 URL（抖音 /video/<id>、快手 /short-video/<id>、B站 /video/BV…），去跟踪参数、去重、标题地区线索（江西/城市/方言候选），未知保持 unknown，候选 gate A。
  - `PlaywrightCDPAdapter`：`chromium.connect_over_cdp()` 附着用户自己启动并登录的浏览器，复用已有 context/page；从不读 Cookie/存储、从不输入凭据；Playwright/CDP 不可用时抛 `BrowserAdapterUnavailable` 记录 BLOCKED，不伪造会话。本机未装 Playwright，该路径只测了不可用分支。
  - `GenericBrowserAdapter`：父代理 live-browser 以 goto/snapshot 回调接入同一接口。`FixtureBrowserAdapter` 仅夹具，snapshot 标记 `source=fixture`。
  - `BrowserHandoffService`：工单创建（幂等）、verify_login（页面证据）、ingest/ingest_callback（生产只接受 `source=live_browser`，夹具回填被拒；去重登记 gate A）、pause/resume（恢复须重新页面验证）/stop、登录过期 relogin（新工单绑同一任务）。
  - `build_parent_browser_work_orders()`：3 平台 × 江西方言/南昌话/赣语 = 9 张工单，含入口 URL、搜索 URL、步骤、停止条件、回填 schema，状态 BLOCKED_AWAITING_USER_LOGIN_AND_LIVE_BROWSER。机器可读版见 `data/browser_handoff_status_2026-12-14.json`。
- `discovery_search/tasks.py`（队列修复）
  - 原子领取：`BEGIN IMMEDIATE` + 条件更新 `WHERE status='pending'`，多 worker（独立连接）不重复领取；worker_id/heartbeat/lease 盖章。
  - 崩溃恢复：过期心跳 running → pending + 指数退避（60/120/240…上限3600），尝试耗尽 → failed；completed 永不重跑、不可 fail。
  - 工单持久化：`takeover_tickets` 表 1:1 绑定任务（状态/验证证据/暂停原因/过期/被取代关系），重启不丢失；旧库自动迁移加列。
  - 同关键词+平台+模式重复入队不重复（查询归一化）；暂停/恢复/停止/登录过期重接管均为条件更新。
- `discovery_search/dual_mode.py`：`confirm_user_logged_in` 必须传 snapshot/detection 页面证据，裸确认抛 `login_verification_required`；凭据字段递归拒绝；新增 paused_login_expired。

## 父代理执行工单（真实接管时）
1. 对每张工单：live browser 打开 entry_url → 用户本人登录（扫码/短信均用户操作，不得索取密码/验证码/Cookie/Token）→ 打开 search_url 或站内搜索关键词。
2. 回传 `{"ticket_id","channel_id","query","snapshot":{"url","title","visible_text","links":[{"href","text"}],"source":"live_browser","captured_at"}}` 给 `BrowserHandoffService.ingest_callback()`（队列/存储须为持久化 DB 路径）。
3. 验证码/风控 → paused_captcha 交还用户；登录墙/过期 → paused_login_expired 后 relogin；限流 → paused_rate_limit；付费墙停止该条；用户说停 → cancelled。
4. 系统验证 logged_in_accessible 后才提取公开链接/标题/地区线索，去重登记 gate A；不得下载提取训练。

## 证据绑定（两段式）
- 提交内证据（`s05-b/evidence/`）：提交前运行，`commit_sha`=基线父提交、`evidence_stage=precommit_baseline_bound`、绑定 `source_tree_hash`（s05-a+s05-b 源码、排除全部 evidence 目录）。明确标注不是最终 HEAD 验证，禁止沿用父提交结果冒充。
- 推送后全新克隆在最终 SHA 重跑全部套件（`evidence_stage=fresh_clone_final_head`，工作树须干净），每套 commit_sha/run_id/head_before/head_after/head_final/source_tree_hash 一致且 source_tree_hash 与提交内相同；证据单独提交到证据分支，证据 SHA ≠ 被测 SHA，报告中明确区分。原始日志与清单 SHA256 见 evidence_manifest.json / SHA256SUMS.txt。

## 测试
`python3 s05-b/tests/run_all.py`：S05-B 12 + S05-B2 12 + S05-B2.1 20 + S05-A 全量回归 100（隔离副本，inner run_id/commit 单独记录不冒充外层 HEAD）。
