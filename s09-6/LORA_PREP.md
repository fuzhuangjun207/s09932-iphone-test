# LoRA 实验准备（未训练，待算力/预算批准）
- 基础模型候选：Qwen/Qwen2.5-0.5B（Apache-2.0，版本以批准时 HF revision 固定并记录）；备选同级 Apache/MIT 小模型，逐一核许可证原文后定版。
- 任务：粤语字符级语言建模（HKCanCor 对话文本，非翻译平行语料，不包装成翻译监督）。
- 数据：s09-5/data train8394/val1117/test1290，对话级隔离已校验（validation_result.json）；test 只做最终评估。
- LoRA 配置（计划）：r=8, alpha=16, dropout=0.05, target=q/k/v/o proj, lr=1e-4 cosine, warmup 3%, epochs=2-3（val 早停）, seq_len=256, batch=16 (grad accum 按显存), bf16/fp16, seed=42。
- 评估：训练前后同一 test 困惑度（注意 tokenizer 与字符级 n-gram/微型神经不可直接横比，须同口径报告并注明）；对照基线 2-gram test65.07 / 3-gram 229.37 / 微型神经 test 见 train_log.json；另加粤语词汇/口语表达人工抽检（PENDING）。
- 资源估算：0.5B LoRA 单卡 8-16GB 显存可跑（量化/梯度检查点可更低）；本机无 PyTorch、可用内存约0.26GB、无 GPU，不在本机启动。
- 费用：云算力平台/预算/预计费用须先提交用户批准，本阶段未启动、未产生费用、不声称 LoRA 已训练。
- 产物计划：adapter 权重、train_log、config、数据哈希、评估 JSON 全部入独立分支 artifacts/。
