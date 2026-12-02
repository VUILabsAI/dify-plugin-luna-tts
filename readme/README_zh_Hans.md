# 宇生月伴 Luna-TTS 与同传

在 Dify 工作流中使用 Luna-TTS 1.5 生成语音，或使用 Luna Translator 翻译上传的录音。

## 安装和配置

1. 按 [VUI Labs 快速开始](https://doc.vuilabs.cn/guides/quickstart/) 创建中国区项目 API Key。
2. 在 Dify 中安装插件。在测试环境可通过「插件 → 通过本地文件安装」上传 `.difypkg`。
3. 为插件配置项目 API Key。保存凭据时会发起一次短文本合成验证，可能消耗 API 额度。Dify 插件运行环境需要能够通过 HTTPS 访问 `api.vuilabs.cn`。

## 最小示例

在工作流新增文本输入及「生成语音」节点，将输入绑定到节点的「文本」，从下拉列表选中文音色。在输出节点选择该工具的 `files` 输出，运行「欢迎使用宇生月伴语音合成。」即可取得 WAV 文件。

单次文本上限为 500 个加权字符，中日韩文字通常按两个字符计算，换行不计。[合成接口文档](https://doc.vuilabs.cn/api-reference/text-to-speech/) · [插件隐私说明](../PRIVACY.md)

## 翻译录音

在「宇生月伴 Luna-TTS 与同传」里配置有同传权限和可用额度的中国区同传 API Key，留空时使用 TTS Key。通过 Dify 上传最长 30 秒、最大 6 MiB 的 PCM16 WAV，支持 8–48 kHz 单声道或双声道。在「翻译语音」节点绑定录音，选择源语言、目标语言及预置译音音色，或选择「仅译文」。译文在 `text`，译音在 `files`，另有 `request_id` 和 `audio_status`。

在 Dify 内使用已上传的文件，完成后输出结果。麦克风实时翻译和字幕见 [Luna Translator 开源应用](https://github.com/VUILabsAI/Luna-Translator)。[同传 v3 API 文档](https://doc.vuilabs.cn/api-reference/realtime-interpretation/)
