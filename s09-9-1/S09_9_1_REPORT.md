# S09.9.1 全国方言词级数据正式入库与独立复现报告
等待GPT独立审查，不宣布通过。未改正式gh-pages，未部署，未合并，未联系机构/个人，未招募，未发新邮件，未付费算力。

基线 s09-9-national-lexical b480b932403602ac3e4b425bf2547820852341e4
分支 s09-9-1-ingest-repro

## 正式入库（实际文件，非仅报告）
三源均为CC-BY-4.0，raw/保留forms/languages/parameters/LICENSE/README/metadata，clean/为规范化JSONL，ATTRIBUTION.md保留署名。
- beidasinitic 18059条/18地点 forms 2252433字节 SHA256 1e7e56677076da4936e2247fc08b5dc905f24030a115b87c0dbdde894481ca68；clean 7427203字节 SHA256 cfabbf4d78ad06b18b707892818f101c3eff12758a63885f7d26ec03c98abdcf
  地点：厦门1078 福州1067 苏州1053 北京1038 扬州1028 广州1027 潮州1026 温州1003 成都1000 南昌996 沈阳995 济南979 梅县976 长沙974 合肥960 西安958 昆明955 阳江946
- liusinitic 4302条/19地点 forms 567187字节 SHA256 7496caf7dd62373791d700c0eb05e154ed7f8d7f9c8a41fb5a9b060a07c70fca；clean 1635141字节 SHA256 ed80f0096da65f3989ed7ff0ff50107cd8b1f68ced2c646dce4603bf63358d27
- houchinese 2789条/15地点 forms 381075字节 SHA256 e87436fd1de60ff85faca41d833ca0f50ef570719507b02434717c2d27cc1f5a；clean 1103429字节 SHA256 9319b1dc050e438b84883941375b98776c22f492d27fe5891220cbce07ffc71d
合计25150条词级记录（跨源重叠保留来源与异读，精确重复键2个，未简单覆盖）。词级≠自然对话/音频/语音训练。

## 复现与强制校验
scripts/download_and_clean.py 仓库相对路径，一键下载/复用raw并生成clean+manifest.json。
scripts/validate.py 断言行数18059/4302/2789、总25150、forms SHA256、LICENSE存在、JSONL字段与license，失败非零退出。
本地实跑：download_and_clean OK total 25150；validate 三源PASS，VALIDATION PASS。
GitHub Actions工作流未能提交：当前令牌无workflow权限，tree创建返回404；已移除工作流文件，Actions运行记录无，不冒充。本地校验日志如上。

## 桂南平话专项（仍0）
实际搜索3组：桂南/南宁平话词表许可、横县/宾阳/邕宁语料、Guinan Pinghua dataset。
结果：Wiktionary南宁亭子字音规范（散列条目，非成套可下载数据集）、南宁老口同音字表3542字（来源书目，无明确开放许可）、
Michigan音系库CC BY-NC-SA非商用、ELAR协商访问（此前）、语保平台需授权。无明确CC/商业训练许可的成套可下载文件。
桂南平话可训练仍0，未以桂北桂林203条冒充。

## 训练门槛与口径
词级数据可用于词汇查询/读音对照/检索，不冒充句级语料。未新增句级/音频A类，未启动新训练，粤语LoRA待费用批准。
口径不变：候选52/授权文本候选5/可训练文本正式0（8394句待确认、词级待判定）/可训练音频0。
