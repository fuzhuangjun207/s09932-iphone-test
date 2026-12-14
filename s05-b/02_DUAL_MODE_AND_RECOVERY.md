# S05-B2 双模式直连 + 登录接管 + 任务恢复（2026-12-14）

## 双模式
- **直连模式（direct）**：官方公开 API（GitHub/HF/Zenodo/OpenAlex）或合法公开搜索索引记录，无需登录、不使用 Cookie。
- **登录接管模式（login_takeover）**：抖音/快手/B站/小红书/微信视频号/贴吧/X/Reddit/Kaggle 站内搜索需登录时使用。流程：系统生成接管工单 → **用户本人在浏览器亲自登录**（扫码/短信均用户操作）→ 系统以浏览器页面状态验证已登录（仅回复“已登录”不够，S05-B2.1 强化）→ 仅在可见页面内搜索、登记公开链接/元数据 → 候选仍为 A 级。
- 硬规则（代码强制）：绝不收集/保存密码、验证码、Cookie、Token（字段出现即拒绝）；出现验证码/风控暂停交还用户，不绕过；付费墙停止；限流暂停不硬重试；不下载、不提取音频、不转写、不训练。工单 30 分钟过期需重新登录。

## 2026-12-14 三平台真实验证（直连模式实际执行）
- 抖音 `site:douyin.com 南昌话 方言 江西`：找到候选，新增 https://www.douyin.com/video/7690783857637129442（南昌话/景德镇话，索引日期异常故发布时间 unknown）。
- 快手 `site:kuaishou.com 江西方言 南昌话`：12 条索引全部无关，**无相关候选**；下一步建议登录接管站内搜索，等待用户登录。
- B站 `site:bilibili.com 南昌话 江西方言`：找到候选，新增 https://www.bilibili.com/video/BV14q4y1T7CS；垃圾 SEO 搜索页已排除。
- 累计候选 22 条（原 20 + 新增 2），全部 A 级；已授权/已核验真实/可训练/真实方言点仍为 0。
- 其余 16 平台状态见 `data/platform_status_2026-12-14.json`（19 平台逐项：直连状态、接管状态、证据、限制）。

## 任务恢复
- `discovery_search/tasks.py`：SQLite 持久任务队列，task_key=hash(渠道|模式|关键词) 幂等入队；领取→running+心跳；进程崩溃后 `recover_stale()` 把超时 running 恢复为 pending（尝试次数上限内），completed 永不重跑；失败指数退避重试；登录接管任务停在 awaiting_user_login，用户确认登录后恢复 running。
- 测试覆盖崩溃恢复（关库重开）、退避、耗尽、接管停靠/恢复，见 `tests/test_s05b2_dual_mode.py` 12 项。

> S05-B2.1 整改见 `03_BROWSER_HANDOFF_B21.md`（真实接管 BLOCKED 待用户登录，代码+夹具交付）。
