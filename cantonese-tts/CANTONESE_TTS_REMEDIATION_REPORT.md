# 广州粤语 TTS 整改报告（S09.9.3.2 新增整改）

日期：2026-12-14（Asia/Shanghai）
基线：`s09-9-3-1-browser-e2e` `a84dd972d184382f32f34c8bce4f839ba9623fe9`
独立分支：`cantonese-tts-remediation`（完整 HEAD SHA 见交付消息；报告文件本身不自含提交 SHA）
正式线上：`gh-pages` `853ef7499a53b64f6c7134401d36a51ae410230e` 未修改、未部署、未合并。

## 结论（分开判定，不混算）

| 项目 | 结果 |
|---|---|
| 普通话 TTS 冒充粤语的路由缺陷 | **已修复**（代码 + 浏览器 E2E 20/20，见下） |
| 普通话 / 广州粤语双按钮独立切换 | **已实现**（方言面板） |
| 无粤语声线时明确不可用、不降级普通话 | **已实现**（按钮标注“不可用”+ 状态行明示 + 零朗读） |
| 10 条粤语完整句真实生成音频 | **已生成**（本地 eSpeak NG 粤语声线，机器人音质，见样本清单） |
| iPhone 15 Pro Max Safari 真机粤语朗读 | **PENDING**（无真机录屏/声线枚举，不得宣称通过） |
| 正式 App 内粤语朗读 | **PENDING**（已交付 IPA 为 v71，不含本次修复） |
| 广州口音发音/声调/语调母语验收 | **PENDING**（系统声线多为香港粤语 Sin-ji，需广州母语者听辨） |
| 粤语文字翻译质量 | 仍为词库规则替换（补了“呢个/食咗饭未/仲未/蚊”等常用词），**不是**完整广州粤语翻译，未经母语验收 |

浏览器模拟测试只证明**路由正确**，不证明真机声线存在、不证明口音达标。

## 一、原缺陷定位（引擎 / 声线 / 语言代码）

整改前实际调用链（正式 v76 与基线分支相同）：

1. `dialect.js`“朗读结果”固定 `TTSManager.speak(t,"zh")`；翻译后自动朗读固定 `__dialectSpeak(r.text,"zh")`——选粤语也传普通话标识。
2. `static-api.js` `speakNatural` 对 `zh|yue` 一律 `pickNaturalVoice("zh")` + `u.lang="zh-CN"`——粤语文本被普通话声线（如 iPhone Ting-Ting，`zh-CN`）按普通话声调朗读。
3. 百度 TTS 映射 `yue:"zh"`——系统语音失败回退的音频仍是普通话（`lan=zh`）。
4. 无粤语声线检测、无双按钮、无不可用提示，静默冒充。

## 二、整改内容

### `static-api.js`（TTSManager）

- 新增 `isCantoneseVoice(v)` 严格判定：语言标签为 `yue*`/`zh-yue*`/`zh-HK`/`*-Hant-HK`，或声线名明确含 Cantonese/Sin-ji/粵語/广东话。`zh-CN` 普通话声线（Ting-Ting）、`zh-TW`（Mei-Jia）**永不**算粤语。
- 新增 `pickCantoneseVoice()`（优先 `yue`/`zh-HK`/Sin-ji/本地声线）、`getCantoneseVoice()`、`getMandarinVoice()`、`speakCantonese()`、`speakMandarin()`；`getVoices()` 返回 name/lang/voiceURI/localService/default。
- `speak(text,"yue"|"zh-HK")` 只走粤语声线：`u.voice=` 粤语声线、`u.lang=` 该声线实际 lang（如 `zh-HK`）；返回 `{ok,engine:"system-cantonese",lang,voice}`。
- **无粤语声线时硬停止**：返回 `{ok:false,error:"cantonese-voice-unavailable"}`，页面 toast 明示“当前设备没有可用的粤语语音…未改用普通话朗读”，不排队任何普通话音频。粤语 synth 启动失败同样只报错、不回退。
- 普通话池排除粤语声线（zh-HK/Sin-ji 不进普通话池），普通话朗读保持 `zh-CN`。
- 删除百度映射 `yue:"zh"`；`ttsUrl/ttsUrls` 对 yue 返回空，`pump()` 拒绝为 yue 播放任何云端音频；`synthFallback` 对 yue 只用粤语声线。
- `synthesizeSpeech(lang:"yue")`：有粤语声线则系统粤语朗读并返回声线信息；无声线返回 `ok:false` 明示不可用，**不返回普通话音频**。

### `dialect.js`（方言面板）

- 单个“朗读结果”改为双按钮：**普通话朗读** / **广州粤语朗读**，可独立切换、读同一译文对照。
- 新增声线状态行：显示实际检测到的普通话声线名（lang）与粤语声线名（lang）；无粤语声线时按钮变“广州粤语朗读（不可用）”，状态行明示不会用普通话代替并提示下载粤语（香港）语音。`voiceschanged` 时自动刷新。
- 自动朗读按目标路由：普通话→粤语结果用 `yue`，方言→普通话结果用 `zh`，英文用 `en`；粤语不可用时状态行明示且不朗读。
- 朗读文本改用保存的纯译文（`__dialectLastResult`），避免其他模块在译文区追加“原文：…”后被一并朗读（实测发现的既有污染）。
- 粤语词库补常用词：这个→呢个、那个→嗰个、吃饭了吗→食咗饭未、我还没吃→我仲未食、一百二十三块钱→一百二十三蚊 等（仍是规则词库，未覆盖保留原文并标注）。

## 三、iOS 粤语声线与引擎评估

- iOS 系统粤语声线通常为 **Sin-ji（`zh-HK`）**，普通话为 Ting-Ting（`zh-CN`）。本次代码按此严格筛选并在面板显示实际声线名/lang 供截图核对；但用户 iPhone 是否已下载/在 Safari 中暴露 Sin-ji，**必须真机枚举确认**，本次未取得真机证据，记 PENDING。下载路径（供真机测试时操作）：设置 → 辅助功能 → 朗读内容 → 声音 → 中文（香港）→ 下载。
- 若 Safari 可用而 App（WKWebView）不暴露粤语声线，需原生 `AVSpeechSynthesizer` 以 `zh-HK` 声线桥接，单独真机验证；本次未实施原生桥接。
- 云端备选（未启动、需单独批准费用/绑卡/商用条款）：Azure `zh-HK`（HiuGaai/HiuMaan/WanLung）、Google Cloud `yue-HK`。均为香港口音，与广州口音接近但不等同。非官方 Edge/Google Translate TTS 端点不作为正式方案，本次未使用。
- 本地开源：eSpeak NG `yue` 声线可离线生成粤语（见样本），但机器人音质，不适合作为产品朗读引擎；香港粤语神经 TTS 开源候选的权重许可/数据来源/手机性能未核验，不直接接入。

## 四、10 条粤语样本（真实生成，机器人音质）

引擎：eSpeak NG 1.51 本地开源，声线 `yue` Chinese_(Cantonese) `sit/yue`，语速 150，WAV 单声道 22050Hz。生成脚本 `cantonese-tts/generate_samples.py`，清单 `cantonese-tts/samples/manifest.json`（含 IPA 带声调、时长、SHA256）。
**边界**：这是本地共振峰合成，证明粤语读音/声调可生成；不是 iPhone Sin-ji、不是自然人声、不证明广州口音达标。

| 文件 | 粤语文本 | 时长 | SHA256（前16） |
|---|---|---|---|
| samples/cantonese-01.wav | 唔該你，呢個幾多錢？ | 2.527s | ff2654a96265c084 |
| samples/cantonese-02.wav | 我今日返屋企，聽日見。 | 3.023s | 2d88b7aab4dd6a28 |
| samples/cantonese-03.wav | 你食咗飯未？我仲未食。 | 3.284s | 81228db7bfcbb63c |
| samples/cantonese-04.wav | 早晨，你今日點呀？ | 2.441s | d35cfce550b95d41 |
| samples/cantonese-05.wav | 我唔知呢度係邊度。 | 2.321s | 582d5c329fab861a |
| samples/cantonese-06.wav | 呢件衫好靚，幾多錢呀？ | 2.840s | 0f3f86409167796b |
| samples/cantonese-07.wav | 我想飲水，唔該。 | 2.233s | 98a7d4558ed53566 |
| samples/cantonese-08.wav | 而家幾點鐘？我哋快啲行啦。 | 3.589s | fb4778ce2e56a5b0 |
| samples/cantonese-09.wav | 佢聽日返工，琴日休息。 | 3.024s | b66210ab94dd8ee9 |
| samples/cantonese-10.wav | 一百二十三蚊，唔該晒。 | 2.987s | 027f19f28d9f49ea |

完整 SHA256/字节数/IPA 见 manifest.json。

## 五、测试证据

1. 新增浏览器 E2E `cantonese-tts/tests/browser_e2e.test.js`（Chromium + mock 声线，非真机）：**20/20 PASS**，结果 `cantonese-tts/tests/browser_e2e_result.json`。
   - 有粤语声线（Ting-Ting zh-CN + Sin-ji zh-HK + Mei-Jia zh-TW）：状态行正确显示双声线；自动朗读粤语译文用 Sin-ji/zh-HK；普通话按钮用 Ting-Ting/zh-CN；粤语按钮用 Sin-ji/zh-HK；`speak(yue)` 返回 system-cantonese；`synthesizeSpeech(yue)` 返回粤语声线；声线分类严格（Ting-Ting/Mei-Jia 非粤语）。
   - 无粤语声线（仅 Ting-Ting）：状态行明示未检测到、按钮标注不可用；翻译后自动朗读**零输出**（不降级）；点粤语按钮零输出；`speak(yue)`/`synthesizeSpeech(yue)` 明示失败；普通话朗读仍正常。
2. 回归：既有 `s09-9-3-1/tests/browser_e2e.test.js` **20/20 PASS**（词级检索、SHA 校验、失败场景、Gemini/OCR 全局对象未破坏）。
3. `node --check static-api.js dialect.js` 语法通过。

## 六、真机验收清单（PENDING，待独立预览站批准开放后执行）

设备 iPhone 15 Pro Max，录屏包含 iOS 版本与面板声线状态行：

1. 更多 → 方言翻译，选粤语，输入“谢谢你，这个多少钱？”→ 译文 → 点“广州粤语朗读”，录真实声音并显示声线名/lang。
2. 同一译文点“普通话朗读”对照，两条声线明显不同。
3. 整句“我今天回家，明天见。”、数字“一百二十三块钱。”、日常“你吃饭了吗？我还没吃。”逐条粤语朗读。
4. 若状态行显示未检测到粤语声线：按提示下载中文（香港）语音后重测；下载前确认点粤语按钮无普通话冒充。
5. 正式 App 内重复 1–3 单独录屏（需含本次修复的新包，v71 不能代替）。
6. 广州粤语母语者听辨发音/声调/语调确认；Sin-ji 为香港口音，是否接受为“广州粤语”由母语验收判定。

## 七、边界

- 独立分支开发测试，未改 `gh-pages`、未部署、未合并、未产生费用、未联系任何机构或个人、未使用非官方 TTS 端点。
- 数据口径不变：词级索引 25,150 条、桂南平话 0、乡镇/村级 0、正式可训练文本 0、可训练音频 0。样本音频为合成演示，不计入可训练音频。
- 验收标准对照：普通话朗读正常（E2E 证明路由，真机 PENDING）；粤语朗读确为粤语声线（E2E mock 证明路由，真机 PENDING）；双语音独立切换（已实现）。**真机 + 母语听辨完成前，广州粤语朗读不得宣布验收通过。**
