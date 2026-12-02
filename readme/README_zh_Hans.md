# 宇生月伴 Luna-TTS

在 Dify 工作流中，使用 Luna-TTS 1.5 和宇生月伴系统音色将文本转换为 WAV 文件。

## 安装和配置

1. 按 [VUI Labs 快速开始](https://doc.vuilabs.cn/guides/quickstart/) 创建中国区项目 API Key。
2. 在 Dify 中安装插件。在测试环境可通过「插件 → 通过本地文件安装」上传 `.difypkg`。
3. 为插件配置项目 API Key。保存凭据时会发起一次短文本合成验证，可能消耗 API 额度。Dify 插件运行环境需要能够通过 HTTPS 访问 `api.vuilabs.cn`。

## 最小示例

在工作流新增文本输入及「生成语音」节点，将输入绑定到节点的「文本」，从下拉列表选中文音色。在输出节点选择该工具的 `files` 输出，运行「欢迎使用宇生月伴语音合成。」即可取得 WAV 文件。

单次文本上限为 500 个加权字符，中日韩文字通常按两个字符计算，换行不计。[合成接口文档](https://doc.vuilabs.cn/api-reference/text-to-speech/) · [插件隐私说明](../PRIVACY.md)
