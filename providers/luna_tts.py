from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from luna_api import DEFAULT_VOICE_ID, LunaAPIError, require_api_key, synthesize
from translator_api import list_preset_voices, require_interpretation_key


class LunaTTSProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict) -> None:
        try:
            tts_key = credentials.get("api_key")
            interpretation_key = credentials.get("interpretation_api_key")
            if not tts_key and not interpretation_key:
                raise LunaAPIError("Configure a VUI Labs TTS or interpretation API key.")
            if tts_key:
                synthesize(require_api_key(credentials), "你好", DEFAULT_VOICE_ID)
            if interpretation_key:
                list_preset_voices(require_interpretation_key(credentials))
        except LunaAPIError as exc:
            raise ToolProviderCredentialValidationError(str(exc)) from None
