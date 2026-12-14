# S09.6 数据独立校验、训练脚本可复现整改与 LoRA 算力准备报告
等待 GPT 独立验收，不宣布通过。未改正式 gh-pages，未部署，未合并，不替换线上模型。未联系机构/个人，未招募，未发新邮件，未绕平台限制。LoRA 未训练、未产生费用。
基线 s09-5-data-delivery 361f49630bfedee5c6b061817f1b491e9c371c3a；本分支 s09-6-validation-repro（父=基线）。

## 一、数据独立校验（实跑，仓库相对路径 ../s09-5/data/）
脚本 s09-6/validate_data.py，机器可读结果 s09-6/validation_result.json，退出码0。
逐行校验：JSON格式、字段 text/source/license/region/dialect/conversation 齐全非空、source=HKCanCor、license=CC BY-4.0、region=Hong Kong、dialect含Cantonese，错误0。
- train 8394行/1705511字节/165881字/46段 SHA256 9c8640af80dfcc22c1f75f45b6668c799d0cd93ab0df79930e1d3cb3fc81c364
- val 1117行/220291字节/19868字/6段 SHA256 43dd05812395c31f8b99f1e48aac67556d07ef879e2e5b3a0edd2f193d859ca9
- test 1290行/259700字节/25143字/6段 SHA256 72c04ec6f93edbb34ad7f33353d40e4626392355d45bf746f83fa22609e618ce
三份与 S09.5 报告逐项一致（all_match_s09_5_report=true），无不一致需解释。
对话级隔离：train/val、train/test、val/test 对话交集均为空。短句跨集共享唯一文本 train∩val 49、train∩test 43、val∩test 26（通用短应答，评估略乐观，已标注）。
未知字符：val 68种/123次、test 66种/112次（train未见字），训练脚本映射 id 0。

## 二、训练脚本整改与复现（实跑）
s09-6/train_tiny_neural_lm.py：数据改仓库相对路径 ../s09-5/data/（不再读 ~/workspace/your_files/），输出自动建 s09-6/artifacts/，固定种子42，记录 Python3.12.3/NumPy1.26.4/配置/数据哈希于 artifacts/train_log.json。README 给干净环境命令。
复跑结果与 S09.5 报告一致：vocab2414，样本165881/19868/25143；init val2415.83/test2416.62；epoch val 165.95/124.01/110.27；final test96.11；耗时195.1秒。
产物 artifacts/tiny_neural_lm.npz 801864字节 SHA256 48ac74f435db219a68b87c2a5c11aef09d52ff87c19610a8f536f298fac0b9ec，与仓库 s09-5/tiny_neural_lm.npz 哈希完全相同、逐数组 equal（maxdiff 0），确认原产物确为该脚本输出。
对照基线不变：2-gram test65.07、3-gram229.37、微型神经96.11（优于3-gram劣于2-gram，不宣称训练成功）。

## 三、LoRA 准备（未训练）
见 s09-6/LORA_PREP.md：候选 Qwen2.5-0.5B（Apache-2.0，批准时固定 revision 并核许可证原文）；任务粤语字符级语言建模；LoRA r8/alpha16/dropout0.05/lr1e-4/2-3epoch/seq256；train/val/test 严格隔离，test 仅最终评估；评估同集困惑度+基线对照（注明 tokenizer 口径差异）+人工抽检PENDING。
本机无 PyTorch/transformers/peft、无 GPU、可用内存约0.26GB，算力不足。云算力平台/预算/预计费用须先提交用户批准，未启动、未产生费用、不声称 LoRA 已训练。

## 四、其他方言并行发现（本轮实际搜索2组，未下载未入库）
- Helsinki-NLP/tatoeba_mt：含 Gan/Hakka/Xiang/Wu 等，CC-BY 2.0（Tatoeba），但官方标注仅评估/基准、训练会污染基准——不作训练集，仅可作评估候选（B类待核）。
- WikiHan：67943条读音，含客家3269/吴2877/湘1258/赣1195，CC许可——词级读音候选，许可证版本与文件逐项核验待办（B类）。
- chessy795/sino-xenic-readings：39种汉语变体，cc-by-4.0——读音对应候选，内容质量/来源待核（B类）。
- 排除：客家TTS CC BY-NC（C类非商用）；WenetSpeech-Wu 约8000h（数据集非商用口径，C类）；MagicData方言TTS-Lite CC BY-NC-ND（C类）；42册方言词典PDF仓库自认无版权（D类）。
本轮无新增A类入库，可训练文本仍8394句待GPT确认（正式口径仍0），可训练音频0。覆盖仍以香港粤语为主，不冒充全国覆盖。

## 下一步
GPT验收校验/复现后：提交云算力平台+预算待批准再跑 LoRA；B类候选逐项核许可证原文与数据文件。
