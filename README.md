# Luna-TTS by VUI Labs

Generate a WAV file inside a Dify workflow using Luna-TTS 1.5 and a VUI Labs system voice.

## Setup

1. Create a [VUI Labs China project API key](https://doc.vuilabs.cn/guides/quickstart/).
2. Install the Luna-TTS plugin in Dify. For local evaluation, use **Plugins → Install via Local File** and select the `.difypkg` file.
3. Authorize **Luna-TTS by VUI Labs** with the project key. Saving the credential sends one short synthesis request, which can consume VUI Labs API credits. The [API pricing details](https://doc.vuilabs.cn/price/) apply to synthesis.

## Network requirements

The Dify plugin runtime needs outbound HTTPS access to `api.vuilabs.cn`. Use a Dify version at or above the minimum declared in the manifest. Local builds are unsigned and intended for development or test installation.

## Workflow example

1. Add a text input named `announcement`.
2. Add the **Generate speech** tool. Bind **Text** to the input and choose a system voice for that language.
3. In the workflow **Output** node, expose the tool's `files` output.
4. Run the workflow with a short example such as `Welcome to the VUI Labs voice demo.` and an English voice. The output is one WAV file.

The tool uses system voices from the [live Luna-TTS 1.5 catalog](https://doc.vuilabs.cn/api-reference/system-voice/). Text may contain up to 500 weighted characters. Chinese, Japanese, and Korean letters count as two, and line breaks do not count. Request limits and options are described in the [synthesis API reference](https://doc.vuilabs.cn/api-reference/text-to-speech/).

The [plugin privacy notice](PRIVACY.md) explains how text, credentials, and generated audio are handled.

## Development

Use Python 3.12. From the plugin source root, install `requirements.txt` and run `python -m unittest discover -s tests -v`. For a Dify development session, use its [remote debugging workflow](https://docs.dify.ai/en/develop-plugin/getting-started/cli).

[Plugin source repository](https://github.com/VUILabsAI/dify-plugin-luna-tts) · [Support](mailto:api@vuilabs.cn)
