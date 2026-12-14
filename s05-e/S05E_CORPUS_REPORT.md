# S05-E 全国方言真实语料建设报告（2026-12-14）
等待GPT审查,不宣布通过。不改gh-pages/正式站,未合并部署,未下载训练,未索凭据。

## S05-D验收材料
分支 s05-d-authorized-corpus HEAD b2a6872e96444d4667f13de14fa1981956900cd0 父 f127794e378d1f405afdd82226c8b0371180e5db
文件 s05-d/S05D_AUTHORIZED_CORPUS_REPORT.md
统计分开:候选46/授权文本候选3/授权音频候选1/已核验真实0/可训练0/真实点0
可训练0原因:未下载入库质检去重署名登记,词表/句子与任务匹配未评估。

## S05-E新增搜索(真实执行3组:吴/客闽/赣湘)
|#|资源|方言|类型|授权|结论|
|47|UD_Shanghainese-ShUD universaldependencies.org/treebanks/wuu_shud|吴语上海|983句8584词日常口语标注文本|CC BY-SA 4.0(源语料MagicData另有衍生许可)|新增授权文本候选,SA义务登记|
|48|FLORES+ Wu oldi.org/cards/flores/wuu_Hans|吴语崇明|英译吴语文本|CC-BY-SA-4.0|翻译文本非自然表达,不计真实语料|
|49|WXDPC吴语多地区语料 MDPI论文|吴语多点|约21h语音|CC BY-NC 4.0声称|非商用音频候选,下载渠道待核|
|50|MinSpeech HF scbz/minspeech|闽南语|转写标注+YouTube音频|标注CC BY-NC-SA;音频无授权|标注非商用候选,音频排除|
|51|formospeech hakkaradio_news_clean|客家话五腔|约234h新闻语音转写|门控,模型CC BY-NC,数据许可待核|候选不计授权|
|52|浏阳北乡赣方言称谓研究 Hans CC BY 4.0|赣语浏阳|田野调查称谓词文本|CC BY 4.0|新增授权文本候选,词表层|

## 统计
累计候选52(46+6)/明确授权文本候选5(CLDF/HKCanCor/Tatoeba/UD上海话/浏阳赣语)/授权音频候选1(CommonVoice CC0未取得)/非商用音频候选2(WXDPC/MinSpeech标注)/已核验真实0/可训练文本0/可训练音频0/真实点0
覆盖:粤吴闽客赣有授权文本候选;湘徽晋平话授权语料仍缺。不能冒充全国覆盖。
去重:6条与46条URL/名称无重复;FLORES/MinSpeech音频/机翻类排除真实训练。
质量门:training_eligible需rights=approved+quality=passed+署名/撤回登记,当前0条满足。

## 下一步
UD/HKCanCor小样本许可原文登记入库质检;湘徽晋平话定向CC搜索;CommonVoice官方渠道。
A方言继续 B直播不受影响 C现有冻结。
