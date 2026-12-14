# S09.6 复现说明
数据不在本目录复制，脚本按仓库相对路径读取 `../s09-5/data/hkcancor_{train,val,test}.jsonl`。
干净环境（仓库根目录）：
```bash
git clone https://github.com/fuzhuangjun207/ai-translation-full.git
cd ai-translation-full && git checkout s09-6-validation-repro
python3 -m pip install "numpy==1.26.4"   # 或已有 numpy>=1.24
python3 s09-6/validate_data.py          # 写 s09-6/validation_result.json，全部一致退出码0
python3 s09-6/train_tiny_neural_lm.py   # 写 s09-6/artifacts/{tiny_neural_lm.npz,train_log.json}
```
固定种子42；未知字符（val/test中train未见字）映射id 0。HKCanCor CC BY-4.0，署名见 s09-5 报告。
