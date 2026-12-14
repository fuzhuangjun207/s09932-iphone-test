# S09.9.3.3 广州粤语朗读整改 + 主题默认修复报告

日期：2026-12-14。等待 GPT 独立审查与用户 iPhone 真机复测，不宣布通过。

## 用户真机结论（iPhone 15 Pro Max Safari，独立测试站）
- 方言页面/入口/粤语·广州·「太阳」词级检索：通过。
- 语音朗读：失败，实际播放普通话。
- 截图页面深色，默认应 glacier 浅蓝白 + 80% 字号。

## 根因
1. 测试站源 s09-9-3-2-iphone-preview（454f4e24）未包含粤语 TTS 修复（修复在 cantonese-tts-remediation 3c3fc67a）。旧代码 dialect.js 固定 speak(t,"zh")，static-api.js 对 yue 一律普通话声线 zh-CN，百度映射 yue:"zh"，无声线检测、无双按钮，静默以普通话冒充。
2. 主题：主页默认确为 glacier（index.html 首屏脚本 + themes.js），但方言面板与词级检索区硬编码深色（#0a0f1a/#111c30/#16233c 等），不跟随 data-appearance，故截图深色。非用户设置问题。

## 本次整合（独立分支 s09-9-3-3-cantonese-tts）
- 基线测试站源 454f4e24，合并 cantonese-tts-remediation 3c3fc67a（合并提交 ac1e1d9，无冲突）。
- TTS：严格粤语声线判定（yue*/zh-yue*/zh-HK/*-Hant-HK 或 Sin-ji/Cantonese 名；zh-CN/zh-TW 永不算粤语）；普通话/广州粤语双按钮独立切换；状态行显示实际声线名与 lang；无粤语声线时按钮标注（不可用）并明示，零朗读、不降级普通话；删除百度 yue:"zh" 回退；自动朗读按目标路由（粤语结果 yue / 普通话结果 zh）。
- IPA 明示：词级区新增说明「IPA读音仅供展示参考，不参与语音合成；朗读只用设备系统声线（粤语须 zh-HK 声线，无声线时明示不可用、不以普通话代替）」。
- 主题：dialect.js 方言面板、s09-9-3/dialect-lexical.js 词级区全部改用主题变量 var(--bg/--surface/--surface-alt/--text/--dim/--border/--accent/--success) 并带 glacier 浅色兜底；默认浅蓝白，用户选深色主题时跟随深色（全站联动）。
- 缓存：测试构建升版 index 资源 ?v=76→?v=77、SW CACHE ai-translation-shell-v77-test / VERSION 77-test，避免已访问用户被旧缓存供旧代码；词级索引网络优先+版本化缓存+SHA256 校验不变。
- 10 条粤语样本 cantonese-tts/samples/cantonese-01..10.wav + manifest.json（本地开源 eSpeak NG yue 生成，机器人音质，非 iPhone Sin-ji，不证明广州口音达标，不计可训练音频）。

## 浏览器 E2E 实测（Chromium 仿真，非真机）
- 粤语 TTS 路由 cantonese-tts/tests/browser_e2e.test.js：20/20 PASS。有 Sin-ji(zh-HK) 时粤语按钮/自动朗读用 Sin-ji，普通话用 Ting-Ting(zh-CN)；无粤语声线时明示不可用、零朗读不降级，普通话仍正常。
- 词级浏览器 E2E s09-9-3-1/tests/browser_e2e.test.js：20/20 PASS（广州太阳 matched、SHA 校验、失败不阻断整句等）。
- 缓存 E2E s09-9-3-2/tests/cache_e2e.test.js：11/11 PASS（种子缓存名随 SW 升版更新为 v77-test；旧名会触发 SW 自动刷新，属预期升级行为）。
- 主题默认实测（全新上下文无保存设置）：data-appearance=glacier、localStorage glacier/80、zoom 0.8、方言面板背景 rgb(232,242,248) 浅蓝白、文字 rgb(20,48,74)。

## 保护项
词级索引 25,150 条与 SHA256 5e04c1f2… 不变；整句翻译、Gemini 拍照、OCR 文件未改（真实调用 PENDING）；正式 gh-pages 853ef749 未改，未部署正式站、未合并正式。

## PENDING（真机）
- iPhone Safari 是否暴露 zh-HK Sin-ji 声线、实际粤语发音/声调、双按钮切换、录屏证据：待用户复测。
- 若状态行显示「粤语声线：未检测到」，需在 iPhone 设置中下载粤语（香港）语音后重试；在此之前粤语朗读明示不可用，不以普通话代替。
- 广州母语者听辨（Sin-ji 为香港口音与广州差异）：PENDING。
- 正式 App（已交付 v71 不含修复）真机：PENDING。

## 口径不变
词级 25150 / 29 地点 / 桂南平话 0 / 乡镇村 0 / 可训练文本正式 0 / 可训练音频 0。LoRA 待费用批准。

## 部署与自测（独立测试站，用户已批准该站）
- 分支 s09-9-3-3-cantonese-tts HEAD 0451f449bbce4bf0433f80af9137e2157eae4bc4，提交 https://github.com/fuzhuangjun207/ai-translation-full/commit/0451f449bbce4bf0433f80af9137e2157eae4bc4
- 测试站 https://fuzhuangjun207.github.io/s09932-iphone-test/ 已更新：部署提交 d17ef5803bc15d237e8b66a3f1f03ed8d199fa25，部署树与源树一致 c40b1c1f8bc12e9eb37946ccf10b00343b5e727e，Pages built 无错误。
- HTTP 自测：/ 200、dialect.js?v=77、含广州粤语朗读双按钮与主题变量、static-api.js 含严格粤语声线判定、sw.js VERSION 77-test、词级索引 11726586 字节 SHA256 5e04c1f28d260e1ce838a0ca783b566161105c4c8133673551f6facdac5bdf1e 一致。
- 正式 gh-pages 复核仍 853ef7499a53b64f6c7134401d36a51ae410230e，未改未合并正式。

## iPhone 真机复测步骤（一步一步）
1. 在 Safari 完全关闭旧测试站标签页，重新打开 https://fuzhuangjun207.github.io/s09932-iphone-test/ （若仍旧版，关掉 Safari 再开一次，页面会自动刷新到新版）。
2. 先看颜色：首页和方言页应是浅蓝白，不再是深色。截图发回。
3. 点右上角「☰ 更多」→「🗣 方言翻译」。
4. 方言选「粤语 · 广东/香港」，方向「普通话 → 方言」，输入：谢谢你，这个多少钱？点「翻译」。
5. 看译文下方声线状态行，截图发回：应写明普通话声线和粤语声线名称（例如 Sin-ji zh-HK）；若写「粤语声线：未检测到…不可用」，也截图，这说明手机还没下载粤语语音，按提示去系统设置下载粤语（香港）语音后再试。
6. 点「广州粤语朗读」听发音，再点「普通话朗读」对比，两次声音应明显不同；录屏（含声音）发回。
7. 词级检索：方言粤语、地区广州、查「太阳」，应 matched 2 条带 IPA/来源（IPA 仅展示，不参与朗读）。
8. 输入不存在的词检索，应提示无匹配、不编造。
