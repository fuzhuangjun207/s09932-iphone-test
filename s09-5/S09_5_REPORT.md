# S09.5 真实文本数据交付与首次神经模型实验报告

等待 GPT 独立验收，不宣布通过。未改正式 gh-pages，未部署，未合并，未联系机构/个人，未招募，未发新邮件。隔离实验，不替换线上模型。

## 数据交付（本轮提交到独立分支 s09-5-data-delivery，父 s09-4-text-review b9691361067a7ea088d6f29267ca6fc7a23f44f5）
路径 s09-5/data/：
- hkcancor_train.jsonl 8394行 1705511字节 165881字 46段对话 SHA256 9c8640af80dfcc22c1f75f45b6668c799d0cd93ab0df79930e1d3cb3fc81c364
- hkcancor_val.jsonl 1117行 220291字节 19868字 6段对话 SHA256 43dd05812395c31f8b99f1e48aac67556d07ef879e2e5b3a0edd2f193d859ca9
- hkcancor_test.jsonl 1290行 259700字节 25143字 6段对话 SHA256 72c04ec6f93edbb34ad7f33353d40e4626392355d45bf746f83fa22609e618ce
每行含 text/source=HKCanCor/license=CC BY-4.0/region=Hong Kong/dialect=Cantonese (Yue)/conversation。
来源 https://github.com/fcbond/hkcancor ，原始创建者 Luke Kang Kwong，1997-1998香港粤语对话转写。
许可 CC BY 4.0：允许商业使用与改编（含模型训练数据处理），义务署名+许可链接 https://creativecommons.org/licenses/by/4.0/ +标明改动（本交付为词形拼接句子、按对话划分）。
原始zip 961514字节 SHA256 09223963b8756254e15353cad843f8a4b0cbc4b9223dc8a8fa27fb1cf846057e（本轮重新下载复核一致）。

## 62段 vs 58段差异（已查清）
原始zip共62个文件 = 58个对话文件（utf8/FC-*）+ LICENSE + README + 2个PDF。S09.2称62段对话为口径错误，实际58段对话；句数10801与哈希无误。train46/val6/test6，同一对话不跨集（脚本实测 leakage none）。
短句跨集重合：train∩val 49个唯一文本、train∩test 43个，均为係啊/嗯等通用短应答，非对话泄漏；评估困惑度因此略乐观，已如实标注。
解析/校验脚本 s09-5/parse_hkcancor.py 可重复运行核行数/字数/哈希/对话隔离。

## 神经模型实验（实跑，如实区分）
任务：粤语字符级语言建模（非翻译、非释义，对话文本不冒充平行语料）。
环境限制：本机无 PyTorch/transformers/peft，内存约8GB且可用不足300MB，预训练大模型 LoRA 本轮未实跑，不冒充。候选基础模型（待批准算力后）：Qwen2.5-0.5B（Apache-2.0）或同级开源小模型，LoRA r=8、lr 1e-4、2-3 epoch、按对话划分同集对比。
本轮实跑：从零训练的微型神经语言模型（numpy实现，字符嵌入24维+上下文4字平均+tanh隐层64+输出词表2414，Adam lr0.005，batch512，3 epoch，train165881个字符位置，耗时195秒）。
- 训练前（随机初始化）：val困惑度2415.83，test2416.62
- epoch1 val165.95，epoch2 val124.01，epoch3 val110.27
- 最终 test困惑度96.11
- 对照基线（S09.4同划分）：2-gram test65.07，3-gram test229.37。微型神经模型优于3-gram但劣于2-gram，说明小数据+小模型未超越强统计基线，不宣称训练成功，仅证明神经管线可跑通、数据可学习。
训练脚本 s09-5/train_tiny_neural_lm.py，日志与配置见本报告，模型产物 tiny_neural_lm.npz 随分支提交（哈希见提交清单）。
粤语词汇/口语表达独立测试：本轮仅困惑度评估，生成质量与表达理解未做人工评估，PENDING，不虚报。

## 音频（独立，未转换资格）
3条CC0样本状态不变：底层权利链待审、ASR对照与逐条转写绑定PENDING，可训练音频0。文本资格不转换成音频资格。

## 统计
- 可训练文本8394句已交付数据文件，待GPT确认计入（确认前正式口径仍0）。
- 可训练音频0，取得音频3条。
- 覆盖香港粤语句级；其他方言区句级A类仍缺，不冒充全国覆盖。

## 下一步
GPT验收数据文件后：批准算力环境开展 Qwen2.5-0.5B 级 LoRA 同划分对比；音频线继续权利链/ASR核验。
