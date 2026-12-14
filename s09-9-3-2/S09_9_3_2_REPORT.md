# S09.9.3.2 缓存修复与 iPhone 真机验收准备报告

等待 GPT 独立审查，不宣布通过。未改正式 gh-pages，未部署正式站，未合并，
未联系机构/个人，未招募，未发新邮件，未付费算力。
基线 s09-9-3-1-browser-e2e a84dd972d184382f32f34c8bce4f839ba9623fe9
分支 s09-9-3-2-iphone-preview

## 一、Service Worker 缓存修复（sw.js）

问题（S09.9.3.1 附带发现）：旧 sw.js 只对 js/css/html/navigate 网络优先，
其余（含 lexical_index.json）cache-first，旧索引可能被永久供出，
靠 SHA256 校验拒绝但用户会一直看到加载失败。

修复：
- `lexical_index.json` 改为**网络优先**：在线永远向网络取新索引
  （`cache:"reload"` 绕过 HTTP 缓存），成功后写入独立**版本化缓存**
  `ai-translation-lexical-5e04c1f2-v1`（名字含预期索引 SHA256 前缀；
  索引更新时同步换缓存名+预期哈希，旧缓存 activate 时清理）。
- HTTP 错误（如 404）原样返回明示，不用缓存静默掩盖；
  只有网络失败（离线）才回退版本化缓存；无缓存时返回明确 503 JSON。
- activate 保留 shell 缓存与 lexical 缓存，清理其余旧缓存。
- dialect-lexical.js 索引 fetch 改 `cache:'reload'`；
  **SHA256 校验保留不变**（预期
  5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e / 11,726,586 字节），
  网络或缓存副本都必须校验通过才使用，失败不阻断整句/Gemini/OCR。

## 二、缓存策略浏览器 E2E（s09-9-3-2/tests/cache_e2e.test.js）

Chromium/Playwright + 本地 HTTP + 390×844 iPhone 尺寸仿真，**不是真机**。
11/11 PASS（logs/cache_e2e.log + cache_e2e_result.json）：
1. 旧缓存（shell+lexical 两处预置损坏索引）在线检索：网络优先取新索引，
   matched + SHA256校验通过，旧缓存不遮蔽。
2. 版本化缓存被更新为正确索引（哈希/字节实测一致）。
3. 离线：索引从版本化缓存回退（200/11,726,586 字节）；整句翻译仍出「唔该你」。
4. 离线且缓存已清：明确 503，不静默供错数据。
5. 恢复网络：重新取到新索引。
6. 服务器发布坏/旧索引：SHA256 mismatch 拒绝使用，整句仍可用；
   服务器更新为正确索引后，不清缓存重试即 matched（更新索引场景）。
   首轮此项 FAIL 系测试竞态（句中辅助的第二次加载未结束就点重试，
   加入在飞的坏加载）；已修正为等 indexStats=failed 后再更新服务器，
   如实记录，非产品缺陷、未改断言放水。
7. Gemini/OCR 全局对象回归存在；主流程无 pageerror。

回归：S09.9.3.1 浏览器 E2E 20/20（logs/browser_e2e_regression.log）；
Node formal_page 词级 50/50 + 整句通道 10/10（logs/node_formal_page.log）；
sw.js/dialect-lexical.js/batch5.js/pro-vision.js/ocr-cdn.js/dialect.js
语法 OK（logs/syntax_gemini_ocr.log）。本轮未改 Gemini/OCR/普通翻译文件。

## 三、独立真机预览（待批准，未部署）

拟地址 `https://fuzhuangjun207.github.io/s09932-iphone-test/`
（独立仓库 s09932-iphone-test，当前不存在、打不开属正常）。
部署方式、真机 9 项步骤（粤语/广州查「太阳」、no_match、整句+词级并行、
关开/刷新、飞行模式、横竖屏滚动输入、普通翻译/Gemini/OCR）、
录屏与设备/iOS/时间/失败日志要求见 IPHONE_TEST_PLAN.md。
**等待用户批准后再创建独立测试站开放**；不修改正式 gh-pages
（853ef7499a53b64f6c7134401d36a51ae410230e），不部署生产。

## 四、PENDING（如实）

- iPhone 15 Pro Max Safari 真机：PENDING（无真机执行，无录屏）。
- Gemini 拍照识物/OCR/普通翻译真实调用：PENDING
  （仅语法+全局对象回归；真实调用需用户 Key/真机，未泄露任何 Key）。
- 词级检索通过率 ≠ 整句翻译准确率；不宣称方言模型训练完成。

## 五、数据口径不变

全国词级索引 25,150 条；29 个市/县级调查地点；桂南平话 0；
乡镇/行政村/自然村 0；正式可训练文本 0；可训练音频 0。
