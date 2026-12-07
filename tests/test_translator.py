import io
import json
import struct
import unittest
import wave
from collections import deque
from contextlib import nullcontext
from unittest.mock import patch

import httpx
from dify_plugin import DifyPluginEnv
from dify_plugin.core.plugin_registration import PluginRegistration
from dify_plugin.file.file import File

from luna_api import LunaAPIError
from providers.luna_tts import LunaTTSProvider
from tools.translate_audio import TranslateAudioTool, _download_recording
from translator_api import Translation, input_pcm, translate

SIGNED_URL = (
    "https://upload.dify.ai/files/11111111-2222-3333-4444-555555555555/file-preview"
    "?timestamp=1&nonce=abc&sign=xyz"
)


def recording(rate=16000, channels=1, frames=40):
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x01\x02" * frames * channels)
    return output.getvalue()


class TestSocket:
    def __init__(self, *messages):
        self.incoming = deque([
            json.dumps({"type": "session_opened", "request_id": "test_request"}),
            json.dumps({"type": "started"}),
        ])
        self.tail = messages
        self.sent = []

    def send(self, message):
        self.sent.append(message)
        if isinstance(message, str) and json.loads(message)["action"] == "finish":
            self.incoming.extend(json.dumps(row) if isinstance(row, dict) else row for row in self.tail)

    def recv(self, timeout=None):
        if not self.incoming:
            raise TimeoutError
        return self.incoming.popleft()


class TranslatorTests(unittest.TestCase):
    def test_both_tools_register(self):
        registry = PluginRegistration(DifyPluginEnv())
        self.assertIsNotNone(registry.get_tool_cls("luna_tts", "generate_speech"))
        self.assertIsNotNone(registry.get_tool_cls("luna_tts", "translate_audio"))

    def test_interpretation_only_credentials_skip_tts_synthesis(self):
        with (
            patch("providers.luna_tts.synthesize") as synthesize,
            patch("providers.luna_tts.list_preset_voices") as voices,
        ):
            LunaTTSProvider().validate_credentials({"interpretation_api_key": "interpret-test-key"})
        synthesize.assert_not_called()
        voices.assert_called_once_with("interpret-test-key")

    def test_accepts_stereo_wav_and_rejects_truncation(self):
        wav = recording(rate=24000, channels=2, frames=240)
        self.assertEqual(len(input_pcm(wav)), 320)
        with self.assertRaisesRegex(LunaAPIError, "incomplete"):
            input_pcm(wav[:-4])

    def test_translation_awaits_completion_and_pairs_binary_frames(self):
        socket = TestSocket(
            {"type": "translation", "index": 1, "text": "world"},
            {"type": "translation", "index": 0, "text": "old"},
            {"type": "translation", "index": 0, "text": "Hello"},
            {"type": "speech_chunk", "audio": {"sample_rate": 16000, "samples": 2}},
            struct.pack("<2f", 0.25, -0.25),
            {"type": "completed"},
        )
        with patch("translator_api.connect", return_value=nullcontext(socket)) as connect:
            result = translate("test-key", b"\0\0" * 2, "zh", "en", "michael")
        self.assertEqual(connect.call_args.args[0], "wss://api.vuilabs.cn/v1/interpret/stream")
        self.assertEqual(
            connect.call_args.kwargs["additional_headers"],
            {"X-API-Key": "test-key", "X-VUI-Client-Channel": "dify"},
        )
        self.assertEqual(json.loads(socket.sent[0])["voice_mode"], "preset")
        self.assertEqual(json.loads(socket.sent[-1])["action"], "finish")
        self.assertEqual(result.text, "Hello\nworld")
        self.assertEqual(result.request_id, "test_request")
        self.assertEqual(result.audio_status, "complete")
        with wave.open(io.BytesIO(result.wav)) as audio:
            self.assertEqual(audio.getframerate(), 24000)
            self.assertGreater(audio.getnframes(), 0)

    def test_text_only_omits_voice_and_audio(self):
        socket = TestSocket({"type": "translation", "index": 0, "text": "Hello"}, {"type": "completed"})
        with patch("translator_api.connect", return_value=nullcontext(socket)):
            result = translate("test-key", b"\0\0" * 2, "zh", "en", None)
        self.assertEqual(result.audio_status, "not_requested")
        request = json.loads(socket.sent[0])
        self.assertFalse(request["enable_tts"])
        self.assertNotIn("voice", request)

    def test_report_partial_speech_without_returning_incomplete_wav(self):
        socket = TestSocket(
            {"type": "translation", "index": 0, "text": "Hello"},
            {"type": "speech", "audio": {"sample_rate": 24000, "samples": 1}},
            struct.pack("<f", 0.25),
            {"type": "tts_error"},
            {"type": "completed"},
        )
        with patch("translator_api.connect", return_value=nullcontext(socket)):
            result = translate("test-key", b"\0\0" * 2, "zh", "en", "michael")
        self.assertEqual(result, Translation("Hello", None, "test_request", "unavailable"))

    def test_quota_error_is_reported_without_returning_a_result(self):
        socket = TestSocket({"type": "error", "code": "quota_exhausted", "message": "private details"})
        with patch("translator_api.connect", return_value=nullcontext(socket)):
            with self.assertRaisesRegex(LunaAPIError, "no available interpretation quota.*test_request"):
                translate("test-key", b"\0\0" * 2, "zh", "en", "michael")

    def test_remote_file_is_rejected_before_any_network_call(self):
        file = File(url=SIGNED_URL.replace("upload.dify.ai", "example.com"), type="audio")
        with patch("tools.translate_audio.httpx.stream") as download:
            with self.assertRaisesRegex(LunaAPIError, "Upload a WAV"):
                _download_recording(file)
        download.assert_not_called()

    def test_tool_downloads_dify_file_and_exposes_outputs(self):
        audio = recording()
        def serve(request):
            self.assertEqual(str(request.url), SIGNED_URL)
            self.assertNotIn("x-api-key", request.headers)
            return httpx.Response(200, content=audio)

        file = File(url=SIGNED_URL, type="audio")
        with httpx.Client(transport=httpx.MockTransport(serve)) as client:
            with (
                patch("tools.translate_audio.httpx.stream", client.stream),
                patch("tools.translate_audio.list_preset_voices", return_value={"michael": ("Michael", "en")}),
                patch("tools.translate_audio.translate", return_value=Translation("Hello", audio, "x", "complete")),
            ):
                outputs = list(TranslateAudioTool.from_credentials({"interpretation_api_key": "test-key"}).invoke({
                    "recording": file, "source_language": "zh", "target_language": "en", "voice_id": "michael",
                }))
        self.assertEqual([message.type.value for message in outputs], ["text", "variable", "variable", "blob"])
        self.assertEqual(outputs[0].message.text, "Hello")
        self.assertEqual(outputs[-1].message.blob, audio)
