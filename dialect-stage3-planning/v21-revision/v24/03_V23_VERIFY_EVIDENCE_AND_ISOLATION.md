# V2.3 推送后复验凭证 + 隔离与两段式绑定（V2.4）

## V2.3 最终提交推送后复验（补交凭证）

- 被测源码 SHA：`b3c606bf1967972223078162da05e82866c8e3f6`
  （分支 `dialect-stage3-planning`，直接父
  `d1541304ed360882cf5f1c265f50fae9f7813b48`，远程 git 历史核实；
  任务书 V2.2 父 SHA 笔误以远程为准）。
- 方法：全新独立克隆检出被测 SHA，确认 HEAD 一致后运行完整六套测试
  （证据输出至克隆外目录，克隆工作树保持干净）。
- 结果：run_id `run-74218fe0b62f4c0a8a3424d3680b1b3c`；
  `commit_sha/head_before/head_after/head_final` 全等于被测 SHA；
  六套 run_id 一致、exit_code 全 0、106/106 PASS、FAIL=0、BLOCKED=0；
  `source_tree_sha256=6e9313c55789b225a208418e676404dca5862341acf62bac1df247a2aa27e9e9`
  与 V2.3 第一阶段（提交内）证据一致。
- 可访问路径（单独证据分支，仅含证据文件）：
  分支 `s04-v23-verify-evidence-b3c606b`，证据提交
  `9848552098df088cf386b0f529f0a5aeede45f40`
  （**证据提交 SHA 不是被测源码 SHA，不得冒充**）。
  - `https://github.com/fuzhuangjun207/ai-translation-full/blob/s04-v23-verify-evidence-b3c606b/verify_test_results.json`
    SHA256 `9f52d654df55f911bb20ec799296f17be45967de75e7c0445ca463f26459a1e9`
  - `https://github.com/fuzhuangjun207/ai-translation-full/blob/s04-v23-verify-evidence-b3c606b/verify_test_raw_log.txt`
    SHA256 `d88385046b8caad9b4439742aef93fd67f7077071244e26b4e592dd6d3176def`
  - `https://github.com/fuzhuangjun207/ai-translation-full/blob/s04-v23-verify-evidence-b3c606b/verify_SHA256SUMS.txt`
    SHA256 `7f810852ccb1fa625b792eba3dd71121881a07eb01e6fd2b8969c21ac7dc6333`
    （清单内含 JSON/日志/README 三文件哈希，可 `sha256sum -c` 校验；
    raw 下载把 `blob` 换成 `raw` 或用
    `https://raw.githubusercontent.com/fuzhuangjun207/ai-translation-full/s04-v23-verify-evidence-b3c606b/<文件名>`）

## 两段式绑定（V2.4 同理）

提交内证据不可能绑定包含它自身的提交 SHA（自引用）。第一段（提交内
`evidence/`）绑定基线父提交且 `source_tree_sha256` 固定被测源码；
第二段推送后在全新克隆/worktree 检出最终提交复验，四 SHA 字段全等于
最终提交、`source_tree_sha256` 与第一段相同，凭证放单独证据分支并注明
被测源码 SHA 与证据提交 SHA 的区别。

## 冻结隔离（作业前远程核对）

- `origin/gh-pages` = `853ef7499a53b64f6c7134401d36a51ae410230e`
- `origin/deploy-candidate-v79` = `7a9cf84b968229401a32782a6037f293607b25bf`
- `origin/dialect-stage2-fix16` = `1e34b2bed885eaa375f77c7448b84660d66086f6`
  （schema v7）
- 仅在 `dialect-stage3-planning` 新增 `v21-revision/v24/`；不改 schema v7、
  gh-pages、deploy-candidate-v79；不覆盖 V2.1/V2.2/V2.3 历史文件证据；
  无 fix17/schema v8；不合并部署；不触主工作树未提交改动（独立克隆作业）。
- 边界：不下载平台内容、不绕登录/付费/反爬、不联系任何人、不发申请、
  不购买、不采集真实声音、不未授权训练。真实方言数据 0，夹具不计真实覆盖。
