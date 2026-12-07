from collections.abc import Generator

from dify_plugin import Tool
from dify_plugin.entities import ParameterOption
from dify_plugin.entities.tool import ToolInvokeMessage

from luna_api import LunaAPIError, list_system_voices, require_api_key, synthesize, validate_text


class GenerateSpeechTool(Tool):
    def _fetch_parameter_options(self, parameter: str) -> list[ParameterOption]:
        if parameter != "voice_id":
            return []

        return [
            ParameterOption(
                value=voice_id,
                label={
                    "en_US": f"{voice_id} ({language})",
                    "zh_Hans": f"{name} · {voice_id} ({language})",
                },
            )
            for voice_id, (name, language) in list_system_voices().items()
        ]

    def _invoke(self, tool_parameters: dict) -> Generator[ToolInvokeMessage, None, None]:
        api_key = require_api_key(self.runtime.credentials)
        speech_text = validate_text(tool_parameters.get("text"))
        voice_id = tool_parameters.get("voice_id")
        if not isinstance(voice_id, str) or not voice_id.strip():
            raise LunaAPIError("Select a Luna-TTS 1.5 system voice.")
        if voice_id not in list_system_voices():
            raise LunaAPIError("The selected system voice is unavailable. Refresh the voice options.")

        audio = synthesize(api_key, speech_text, voice_id, from_workflow=True)
        yield self.create_blob_message(
            blob=audio,
            meta={"mime_type": "audio/wav", "filename": "luna-tts.wav"},
        )
