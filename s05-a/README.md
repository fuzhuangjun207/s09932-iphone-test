# S05-A 全国方言资源发现系统（含 S05-A.1 / S05-A.2 独立审查整改）

全国方言资源自动发现、来源登记、地区识别、重复检测、授权状态管理与人工审核基础设施。**不是训练阶段**：候选链接数量不得当作真实方言数据量。生产真实数据为 0，等待 GPT 独立审查，不自行宣布通过。

基线：`dialect-stage3-planning` ee04379f0d1f794a728fb19d4cae558148b55a50（S04 V2.4 已验收）；S05-A 提交 1d22680c8c99762752bd306921b493d14eae0e67；S05-A.1 整改分支 `s05-a1-remediation`（证据绑定/说话人权限拆分/语音交叉验证/独立来源统计/许可证逐用途，见 `08_S05A1_REMEDIATION.md`）；S05-A.2 整改分支 `s05-a2-remediation`（claimed 身份不计 confirmed、语音比对双方证据绑定、审核人字符串仅隔离测试，见 `09_S05A2_REMEDIATION.md`）。不修改 schema v7、gh-pages、deploy-candidate-v79 与 V2.1–V2.4 历史文件；不合并、不部署。

## 快速运行
```bash
python3 cli.py channels
python3 cli.py plan --levels province --jiangxi-sample --summary-only
python3 cli.py plan --levels province --out /tmp/plan.json
python3 cli.py license --name CC-BY-NC-4.0 --use commercial
python3 cli.py init-db --db /tmp/s05a.db --save-plan
python3 cli.py register --db /tmp/s05a.db --url https://example.org/p/1 --channel local_forums_sites --title 示例
python3 cli.py stats            # 生产统计（全 0）
python3 tests/run_all.py        # 全量测试（含 V2.4 回归副本运行）
```

## 文件
- `01_DESIGN.md` 设计文档；`02_CHANNEL_CATALOG.md` 20 类渠道目录
- `03_SEARCH_PLAN.md` 地区搜索计划；`04_DATABASE_DESIGN.md` 数据库设计
- `05_AUTHORIZATION_GATES.md` 授权状态门禁（含 GitHub/数据集许可）
- `06_DEDUP_REGION_VERIFICATION.md` 去重与地区核验
- `07_COMPLIANCE_AND_LIMITS.md` 合规与未解决限制
- `08_S05A1_REMEDIATION.md` S05-A.1 独立审查整改说明
- `09_S05A2_REMEDIATION.md` S05-A.2 独立审查整改说明（claimed/双方证据/审核人限制）
- `data/channels.json` / `data/regions.json` 结构化数据
- `discovery/` 可运行模块；`schema.sql` 独立 SQLite schema（非 schema v7）
- `tests/` 测试与 run_all 总控；`evidence/` 测试报告/日志/SHA 清单/生产统计
