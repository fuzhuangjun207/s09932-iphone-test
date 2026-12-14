# S09.9.3.4 方言翻译打不开紧急修复 + 版本统一 + 语音诊断

基线 s09-9-3-3-cantonese-tts 8a37763（代码0451f44，测试站部署d17ef580）
正式gh-pages未改 853ef7499a53b64f6c7134401d36a51ae410230e，未合并正式

## 复现
- 全新WebKit(iPhone 15 Pro Max仿真)打开线上测试站：更多→方言翻译可打开，无pageerror。问题在旧缓存/混版与入口加载时序，用户真机打不开。
- 根因1 版本不一致：index资源?v=77、SW VERSION=77-test，但index内V="76"，注册sw.js?v=76，SW_UPDATED版本比对永不相等，自动刷新失效。
- 根因2 自动刷新被堵：首载把sessionStorage sw-refresh-V预置为1，refreshOnce直接返回，旧缓存不自动更新。
- 根因3 入口时序：dialect.js在懒加载链第4位串行+requestIdleCallback等待，慢网/iOS上点更多时dialectBtn未生成，batch9卡片只提示入口加载中，表现为点方言翻译打不开。

## 修复 v78统一
- index全部资源?v=78、V="78"、注册sw.js?v=78；sw.js VERSION="78"、CACHE=ai-translation-shell-v78；dialect-lexical.js?v=78。旧SW activate清旧缓存并navigate，页面controllerchange/SW_UPDATED(78)自动刷新一次，不要求用户清数据。
- 删除sw-refresh预置堵刷新。
- dialect.js懒加载改首位并行立即加载；新增window.__openDialect按需加载兜底（失败明示）；更多菜单无方言按钮时自动补方言翻译项走兜底；batch9方言卡片失败走兜底不再只提示。
- 更多按钮/菜单改主题变量，默认glacier浅蓝白。
- 方言面板新增系统语音列表诊断：真实枚举speechSynthesis.getVoices()的name/lang/voiceURI/localService/default，voiceschanged自动刷新+重新枚举按钮，方便用户截图。无粤语声线仍明示不可用不降级。

## 自测(WebKit仿真非真机)
- 本地：更多→方言翻译面板打开，背景rgb(232,242,248)浅蓝白，普通话/广州粤语双按钮存在，语音诊断枚举4条(仿真环境en-US)，粤语按钮标不可用如实。
- 太阳检索：广州粤语命中（含jit22tʰɐu、tʰai33 iœŋ21，CC-BY-4.0）。
- 粤转普10条（词库规则，非母语验收）：唔该你呢个几多钱→谢谢你这个多少钱；我今日返屋企听日见→我今天回家明天见；你食咗饭未我仲未食→你吃饭了吗我还没吃；呢度系边度→这里系边度(部分未覆盖)；我唔知点解咁贵→我不知道为什么咁贵(部分)；早晨今日天气好好→早上好今天天气好好；佢系我朋友细路好靓→佢系我朋友孩子好漂亮(佢未覆盖)；唔好意思我唔明你讲乜嘢→不好意思我不懂你说什么；

而家几多钱一百二十三蚊→现在多少钱一百二十三块钱；拜拜等一阵见→再见等一下见。未覆盖保留原文如实标注，朗读走普通话声线，口吻真机听辨PENDING。
- 真机录音/粤语发音/粤转普口吻：PENDING等用户iPhone复测。
