# Luna-TTS and Translator for Dify privacy notice

When you run the tool, the plugin sends the supplied text, selected system voice ID, model ID, and requested WAV format to the VUI Labs China synthesis endpoint at `api.vuilabs.cn`. The request uses the project API key saved in Dify's credential settings. When a credential is saved, the plugin sends a fixed sample phrase to the same endpoint to validate synthesis access. The separate public voice catalog request sends only the model ID and uses no API key.

The plugin does not maintain a database or write the key, synthesis text, or audio to local files or application logs. It returns the resulting WAV audio to Dify, which may retain workflow inputs, outputs, and files based on the deployment's settings and policies. Use your organization's approved data and settings when supplying workflow text.

For translation, the plugin reads the audio file from Dify's signed file service and sends the audio samples, language choices, and optional preset voice to the VUI Labs China interpretation endpoint over WSS. The interpretation API key is sent to the VUI Labs catalog request and WebSocket handshake only. The plugin returns translated text, optional synthesized WAV, audio status, and request ID to Dify. Use audio you have permission to process. The tool uses preset voices for translated speech.

Speech generation and translation workflow requests include the same fixed `dify` channel label so VUI Labs can count usage by tool. Credential checks and voice catalog requests omit this label.

VUI Labs processes the request to generate the speech. Service-side data handling is described in the [VUI Labs privacy policy](https://vuilabs.cn/privacy). For questions about this integration, contact [api@vuilabs.cn](mailto:api@vuilabs.cn).
