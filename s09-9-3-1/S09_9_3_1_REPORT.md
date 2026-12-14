# S09.9.3.1 浏览器端到端验收与运行时完整性整改报告
等待GPT独立审查，不宣布通过。未改正式gh-pages，未部署，未合并，未联系机构/个人，未招募，未发新邮件，未付费算力。
基线 s09-9-3-formal-page-integration ffadc8b85a5ee88a0b514163a3fa5d2439c3d8d0
分支 s09-9-3-1-browser-e2e

## 一、索引运行时完整性（s09-9-3/dialect-lexical.js，SHA256 80e0ae676990d60279876570058dce17579ce5249781222c72a7f39272b72f65）
- 此前只断言 records=25150。现 fetch arrayBuffer 后用 WebCrypto SHA-256 校验全文件：
  预期 5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e / 11,726,586字节，
  不匹配抛错拒绝使用损坏索引，状态区明示 got/expected；校验通过后才 JSON.parse + 条数断言。
- DialectLexical.indexStats 记录 status/bytes/sha256/expected/load_ms/error；检索状态行显示字节数、校验结果、耗时。
- WebCrypto 不可用（非安全上下文）时明确报错拒绝索引，不降级为不校验；整句/Gemini/OCR 不受影响。
- 失败后 retrieverPromise 清空，可重试（沿用既有逻辑，E2E 失败场景验证）。

## 二、真实浏览器 E2E（s09-9-3-1/tests/browser_e2e.test.js，日志 logs/browser_e2e.log + browser_e2e_result.json）
Chromium(Playwright) + 本地HTTP(127.0.0.1安全上下文) + iPhone尺寸视口390×844仿真。**不是iPhone Safari真机。**
20/20 PASS：
1. 正式入口「☰更多→🗣方言翻译」打开面板，dialect-lexical.js 懒加载 attach 成功；首次检索前 indexStats=not_loaded（首页/开面板不下载11.7MB）。
2. 方言切换粤语、地区广州、查询「太阳」matched共2条，IPA jit²²tʰɐu²¹₃₅、来源、CC-BY-4.0 齐全；状态行「索引11726586字节 SHA256校验通过 457ms」。
3. 来源筛选 beidasinitic 后结果只含该来源。
4. 查询不存在词 → no_match 如实提示，不编造。
5. 整句「谢谢你，我想看太阳」→ dOut「唔该你，我想睇太阳」（原通道），词级候选独立显示太阳，未覆盖整句译文。
6. 关闭再打开：#dLexBox 恰1个，无重复区域。
7. 刷新后重新打开面板正常；./s09-9-3/dialect-lexical.js 与 ./s09-9-2/lexical-retrieval.js 均200；SW已注册(swRegistered=true)。
8. 主流程无 pageerror。
失败场景（context.route 拦截，含SW请求；首轮用page.route时SW缓存绕过拦截导致假通过，已修正并如实记录）：
9. 索引内容篡改（合法JSON、哈希不符）→「index SHA256 mismatch…损坏索引已拒绝使用」，整句翻译仍出「唔该你」。
10. 索引404 → 加载失败明示，整句仍可用。
11. lexical-retrieval.js 加载失败 → 明示，整句仍可用。
12. dialect-lexical.js 本身加载失败 → 无词级区，面板与整句仍可用。
附带发现：sw.js 对 .json 走 cache-first，旧索引可能被SW缓存供出；现SHA256校验会拒绝与预期不符的旧/坏索引并明示，不会静默用错数据。正式部署时索引更新须同步更新预期哈希（或升SW版本）。

## 三、测试分开统计（不混算）
- Node模块：s09-9-3 formal_page 50/50词级+10/10整句通道（logs/node_formal_page.log）；s09-9-2 retrieval回归见 logs/node_retrieval_regression.log。
  已删除 formal_page.test.js 中无判断价值的冗余条件 `? true : true`，改为 total===0 真实断言。
- 浏览器E2E：20/20（上）。
- 整句翻译回归：E2E第5/9-12项 + Node整句通道10/10；无金标，不宣称方言整句准确率。
- Gemini/OCR回归：本轮未改 batch5.js/pro-vision.js/ocr-cdn.js/index.html（git diff仅 dialect-lexical.js + formal_page.test.js + 新增s09-9-3-1/）；
  四文件 node --check 语法OK；浏览器内 window.ProVision、window.__ocrCdn 均为object，普通翻译UI存在。
  未做真实Gemini拍照/OCR识别调用（需Key/真机），该项仍PENDING，不冒充。
- iPhone Safari真机：PENDING（无真机执行）。材料见 iphone-materials/ 四张390×844仿真截图
  （01粤语广州太阳 matched+SHA校验、02 no_match、03整句+词级并行、04索引SHA失败整句仍可用），
  真机步骤：部署到独立测试站后 iPhone Safari 打开→更多→方言翻译→选粤语→词级区选粤语/广州查「太阳」→查不存在词→输入整句看译文与候选并行→录屏。本轮未部署测试站。

## 四、数据口径不变
词级索引25,150条、29个市/县级调查地点、桂南平话0、乡镇/行政村/自然村0、可训练文本正式0、可训练音频0。继续合法公开搜索的既有结论不变，本轮未新增数据源。
