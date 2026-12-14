# S05-B 第一阶段：真实公开方言资源搜索接入

基线：`s05-a2-remediation` 1d383027b018144cc3cdfbaf9fd322308b7aef3b（限定范围验收通过）。
独立分支 `s05-b-real-search`，只新增 `s05-b/`，不改 S05-A/A.1/A.2、schema v7、gh-pages、v79，不合并、不部署、不训练。

## 本轮真实执行（2026-12-14，江西赣语样板）
- 实际执行 15 组公开搜索（抖音/B站/快手/贴吧/小红书 site: 查询、GitHub/HF/研究资料、宜春/景德镇/抚州/吉安/泰和/南昌等关键词），逐组记录渠道、关键词、时间、入口、结果数、候选链接与失败/访问限制，见 `data/real_search_batch_2026-12-14.json`。
- 登记真实候选链接 20 条（抖音2、B站5、GitHub2、HF数据集1、高校/研究3、地方网站3、搜索引擎参考条目4），全部写入 S05-A 登记系统且仅为 **A 级**；重复导入幂等去重。
- 快手/贴吧/小红书公开索引无相关结果；微信视频号/X/Reddit 无合法自动搜索接口，记录为 access_limited_manual_only，未绕登录/付费墙/验证码/反爬。
- 未下载任何音视频、未提取音频、未转写、未联系任何人、未发送申请、未购买、未训练。候选链接数不是真实方言数据量：已授权 0、已核验真实 0、可训练 0、真实方言点 0、确认独立来源 0。

## 模块
- `discovery_search/connectors.py`：19 渠道接入评估；GitHub/HF/Zenodo/OpenAlex 官方公开 API 连接器（429 记录失败不硬重试）；无合法 API 渠道拒绝自动化、只保留人工公开链接登记。
- `discovery_search/store.py`：搜索运行与候选链接分离存储；导入 S05-A Registry（A 级、unknown 不编造、URL 规范化去重、重复导入不污染）。
- `tests/test_s05b_search.py` 12 项；`tests/run_all.py` 含 S05-A 全量回归（隔离副本运行，不触历史证据），绑定 run_id 与实际 git HEAD。

## 运行
```bash
python3 s05-b/tests/run_all.py
```

## S05-B2.1（浏览器接管适配层）
见 `03_BROWSER_HANDOFF_B21.md`：页面状态检测、搜索结果提取、Playwright/CDP 与通用适配器、工单-任务持久绑定、原子领取/退避恢复、两段式证据绑定。真实抖音/快手/B站登录搜索仍 BLOCKED（待父代理 live browser + 用户本人登录），夹具测试不冒充真实接管；候选 22 条 A 级，已授权/已核验/可训练/真实点均为 0。
