# 数据来源及授权矩阵
权限：页面公开状态（仅记录，不等于授权）、下载保存、音频提取、转写标注、AI训练、商业使用、公开展示、再分发；每项含期限与撤回条件。
权利人：creator / speaker / third_party_content（BGM、影视片段）/ institution。
门禁（resource_registry.REQUIRED_HOLDERS）：下载/提取需创作者；转写/训练/商用/展示/再分发需创作者+发音人各自 granted+证据+在有效期+未撤回；存在第三方内容权利人时其亦须 granted。任一缺失 gate 返回具体原因，动作禁止。
