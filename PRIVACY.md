# Luna-TTS for Dify privacy notice

When you run the tool, the plugin sends the supplied text, selected system voice ID, model ID, and requested WAV format to the VUI Labs China synthesis endpoint at `api.vuilabs.cn`. The request uses the project API key saved in Dify's credential settings. When a credential is saved, the plugin sends a fixed sample phrase to the same endpoint to validate synthesis access. The separate public voice catalog request sends only the model ID and uses no API key.

The plugin does not maintain a database or write the key, synthesis text, or audio to local files or application logs. It returns the resulting WAV audio to Dify, which may retain workflow inputs, outputs, and files based on the deployment's settings and policies. Use your organization's approved data and settings when supplying workflow text.

VUI Labs processes the request to generate the speech. Service-side data handling is described in the [VUI Labs privacy policy](https://vuilabs.cn/privacy). For questions about this integration, contact [api@vuilabs.cn](mailto:api@vuilabs.cn).
