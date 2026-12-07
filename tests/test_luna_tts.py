import io
import json
import unittest
import wave
from unittest.mock import patch

import httpx
from dify_plugin import DifyPluginEnv
from dify_plugin.core.plugin_registration import PluginRegistration
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

import luna_api
from providers.luna_tts import LunaTTSProvider
from tools.generate_speech import GenerateSpeechTool


def sample_wav():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x00\x01" * 12)
    return buffer.getvalue()


def catalog_response():
    qinyao = {"voiceId": "qinyao", "name": "沁瑶", "language": "zh-CN", "status": 1}
    disabled = {"voiceId": "retired", "name": "Retired", "status": 0}
    return httpx.Response(
        200,
        json={
            "succeed": True,
            "data": {"fullConfigs": [{"voices": [qinyao, disabled]}, {"voices": [qinyao]}]},
        },
    )


class LunaTTSTest(unittest.TestCase):
    def set_transport(self, handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        stream_patch = patch("luna_api.httpx.stream", client.stream)
        stream_patch.start()
        self.addCleanup(stream_patch.stop)

    def test_sdk_registers_tool_and_dynamic_voice_parameter(self):
        registry = PluginRegistration(DifyPluginEnv())
        provider = registry.tools_configuration[0]
        tool = provider.tools[0]
        self.assertEqual(registry.configuration.name, "luna_tts")
        self.assertEqual(tool.identity.name, "generate_speech")
        self.assertEqual(tool.parameters[1].type.value, "dynamic-select")

    def test_catalog_voice_options_are_enabled_and_deduplicated(self):
        def handler(request):
            self.assertEqual(request.url.host, "api.vuilabs.cn")
            self.assertEqual(request.url.params["model_id"], "luna-tts-1.5")
            self.assertNotIn("x-api-key", request.headers)
            return catalog_response()

        self.set_transport(handler)
        options = GenerateSpeechTool.from_credentials({}).fetch_parameter_options("voice_id")
        self.assertEqual([option.value for option in options], ["qinyao"])
        self.assertIn("沁瑶", options[0].label.zh_hans)

    def test_valid_synthesis_returns_dify_wav_blob(self):
        expected_wav = sample_wav()

        def handler(request):
            if request.method == "GET":
                self.assertNotIn("x-vui-client-channel", request.headers)
                return catalog_response()
            self.assertEqual(request.url.path, "/v1/text-to-speech")
            self.assertEqual(request.headers["x-api-key"], "test-key")
            self.assertEqual(request.headers["x-vui-client-channel"], "dify")
            self.assertEqual(
                json.loads(request.content),
                {
                    "generate_text": "你好",
                    "model_id": "luna-tts-1.5",
                    "voice_id": "qinyao",
                    "audio_format": "wav",
                },
            )
            return httpx.Response(200, headers={"Content-Type": "audio/wav"}, content=expected_wav)

        self.set_transport(handler)
        tool = GenerateSpeechTool.from_credentials({"api_key": "test-key"})
        (message,) = list(tool.invoke({"text": " 你好 ", "voice_id": "qinyao"}))
        self.assertEqual(message.type.value, "blob")
        self.assertEqual(message.message.blob, expected_wav)
        self.assertEqual(message.meta, {"mime_type": "audio/wav", "filename": "luna-tts.wav"})

    def test_credential_check_handles_http_200_auth_error(self):
        def handler(request):
            self.assertNotIn("x-vui-client-channel", request.headers)
            return httpx.Response(
                200, json={"succeed": False, "error_code": 10003, "error_message": "suppressed"}
            )

        self.set_transport(handler)
        with self.assertRaisesRegex(ToolProviderCredentialValidationError, "invalid or not authorized"):
            LunaTTSProvider().validate_credentials({"api_key": "test-key"})

    def test_user_input_uses_weighted_limit(self):
        limit = "𠮷あ한ー" * 62 + "中文"
        self.assertEqual(luna_api.validate_text(f" {limit}\n "), limit)
        with self.assertRaisesRegex(luna_api.LunaAPIError, "500 weighted"):
            luna_api.validate_text(limit + "a")
        with self.assertRaisesRegex(luna_api.LunaAPIError, "text"):
            luna_api.validate_text("\n ")

    def test_tool_rejects_unlisted_voice_without_synthesis(self):
        def handler(request):
            self.assertEqual(request.method, "GET")
            return catalog_response()

        self.set_transport(handler)
        tool = GenerateSpeechTool.from_credentials({"api_key": "test-key"})
        with self.assertRaisesRegex(luna_api.LunaAPIError, "voice is unavailable"):
            list(tool.invoke({"text": "Hi", "voice_id": "retired"}))

    def test_synthesis_reports_voice_incompatibility(self):
        self.set_transport(
            lambda request: httpx.Response(200, json={"succeed": False, "error_code": 12913})
        )
        with self.assertRaisesRegex(luna_api.LunaAPIError, "voice is incompatible"):
            luna_api.synthesize("test-key", "Hi", "qinyao")

    def test_synthesis_rejects_corrupt_and_truncated_wav(self):
        for content in (b"fake audio", sample_wav()[:-2]):
            with self.subTest(content=content):
                with patch(
                    "luna_api._request",
                    return_value=("audio/wav", content),
                ):
                    with self.assertRaisesRegex(luna_api.LunaAPIError, "WAV file"):
                        luna_api.synthesize("test-key", "Hi", "qinyao")

    def test_response_cannot_redirect_a_key(self):
        def handler(request):
            self.assertEqual(request.url.host, "api.vuilabs.cn")
            return httpx.Response(307, headers={"Location": "https://example.com/"})

        self.set_transport(handler)
        with self.assertRaisesRegex(luna_api.LunaAPIError, "HTTP 307"):
            luna_api.synthesize("test-key", "Hi", "qinyao")

    def test_synthesis_handles_network_timeout(self):
        def handler(request):
            raise httpx.ReadTimeout("timeout", request=request)

        self.set_transport(handler)
        with self.assertRaisesRegex(luna_api.LunaAPIError, "timed out"):
            luna_api.synthesize("test-key", "Hi", "qinyao")


if __name__ == "__main__":
    unittest.main()
