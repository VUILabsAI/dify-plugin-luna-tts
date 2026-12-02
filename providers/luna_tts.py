from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from luna_api import DEFAULT_VOICE_ID, LunaAPIError, require_api_key, synthesize


class LunaTTSProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict) -> None:
        try:
            api_key = require_api_key(credentials)
            synthesize(api_key, "你好", DEFAULT_VOICE_ID)
        except LunaAPIError as exc:
            raise ToolProviderCredentialValidationError(str(exc)) from None
