import audioop
import io
import json
import logging
import math
import re
import sys
import time
import wave
from array import array
from dataclasses import dataclass, field

from websockets.exceptions import InvalidStatus, WebSocketException
from websockets.sync.client import ClientConnection, connect

from luna_api import DIFY_CHANNEL_HEADERS, LunaAPIError, get_json, require_api_key

SOURCE_LANGUAGES = frozenset("zh en ja ko pt de fr ru es it ms yue id th".split())
TARGET_LANGUAGES = SOURCE_LANGUAGES | frozenset("ar vi ur tr sw".split())
INPUT_RATE = 16000
OUTPUT_RATE = 24000
MAX_AUDIO_SECONDS = 30
MAX_FILE_BYTES = 6 * 1024 * 1024
FRAME_BYTES = INPUT_RATE * 2 // 10
TRANSLATOR_ENDPOINT = "wss://api.vuilabs.cn/v1/interpret/stream"
REQUEST_ID = re.compile(r"[a-zA-Z0-9_-]{1,96}")
WS_LOGGER = logging.getLogger("vuilabs.luna_translator.websocket")
WS_LOGGER.setLevel(logging.WARNING)

STREAM_ERRORS = {
    "permission_denied": "The VUI Labs key does not have interpretation access.",
    "quota_exhausted": "The VUI Labs project has no available interpretation quota.",
    "concurrency_limited": "The interpretation service is busy. Try again later.",
    "unsupported_language": "Select a supported source and target language.",
    "invalid_voice": "Select an available interpretation preset voice.",
    "voice_unavailable": "Select an available interpretation preset voice.",
}


@dataclass(frozen=True)
class Translation:
    text: str
    wav: bytes | None
    request_id: str
    audio_status: str


def require_interpretation_key(credentials: dict) -> str:
    if credentials.get("interpretation_api_key"):
        return require_api_key({"api_key": credentials["interpretation_api_key"]})
    return require_api_key(credentials)


def list_preset_voices(api_key: str) -> dict[str, tuple[str, str]]:
    result = get_json("/v1/interpret/voices", params={"source": "model"}, api_key=api_key)
    if result.get("succeed") is not True:
        if result.get("error_code") in (10003, 10004):
            raise LunaAPIError("The VUI Labs key is invalid or does not have interpretation access.")
        raise LunaAPIError("The Luna Translator voice directory is unavailable.")

    data = result.get("data")
    rows = data.get("voices") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise LunaAPIError("The Luna Translator voice directory returned an unexpected response.")
    voices = {}
    for row in rows:
        if isinstance(row, dict) and isinstance(voice_id := row.get("id"), str) and voice_id:
            voices[voice_id] = (row.get("name") or voice_id, row.get("language") or "und")
    if not voices:
        raise LunaAPIError("No Luna Translator preset voices are available.")
    return voices


def input_pcm(wav: bytes) -> bytes:
    if len(wav) > MAX_FILE_BYTES:
        raise LunaAPIError("Upload a WAV file no larger than 6 MiB.")
    try:
        with wave.open(io.BytesIO(wav), "rb") as source:
            channels, width, rate, frames = source.getparams()[:4]
            if width != 2 or channels not in (1, 2) or not 8000 <= rate <= 48000:
                raise LunaAPIError("Use PCM16 WAV with one or two channels and an 8–48 kHz sample rate.")
            if not 0 < frames <= rate * MAX_AUDIO_SECONDS:
                raise LunaAPIError("Upload a nonempty WAV recording no longer than 30 seconds.")
            pcm = source.readframes(frames)
    except (EOFError, wave.Error):
        raise LunaAPIError("Upload a readable PCM16 WAV file.") from None
    if len(pcm) != frames * width * channels:
        raise LunaAPIError("The uploaded WAV is incomplete.")
    if channels == 2:
        pcm = audioop.tomono(pcm, 2, 0.5, 0.5)
    if rate != INPUT_RATE:
        pcm, _ = audioop.ratecv(pcm, 2, 1, rate, INPUT_RATE, None)
    return pcm


def translate(api_key: str, pcm: bytes, source: str, target: str, voice: str | None) -> Translation:
    if source not in SOURCE_LANGUAGES or target not in TARGET_LANGUAGES:
        raise LunaAPIError("Select a supported source and target language.")
    if source == target:
        raise LunaAPIError("Choose different source and target languages.")
    if not 0 < len(pcm) <= INPUT_RATE * 2 * MAX_AUDIO_SECONDS or len(pcm) % 2:
        raise LunaAPIError("The recording did not produce valid translation input.")

    start = {
        "action": "start",
        "source_lang": source,
        "target_lang": target,
        "enable_tts": voice is not None,
    }
    if voice is not None:
        start.update(voice_mode="preset", voice=voice)

    result = _SessionResult()
    try:
        with connect(
            TRANSLATOR_ENDPOINT,
            additional_headers={"X-API-Key": api_key, **DIFY_CHANNEL_HEADERS},
            open_timeout=8,
            close_timeout=1,
            ping_timeout=None,
            compression=None,
            proxy=None,
            logger=WS_LOGGER,
        ) as socket:
            socket.send(json.dumps(start))
            _wait_for(socket, result, "started", time.monotonic() + 15)
            _send_recording(socket, result, pcm)
            socket.send('{"action":"finish"}')
            _wait_for(socket, result, "completed", time.monotonic() + 25)
    except InvalidStatus as exc:
        messages = {
            401: "The VUI Labs key is invalid.",
            403: STREAM_ERRORS["permission_denied"],
            429: STREAM_ERRORS["concurrency_limited"],
        }
        raise LunaAPIError(messages.get(exc.response.status_code, "Could not open a Luna Translator session.")) from None
    except (TimeoutError, OSError, WebSocketException):
        raise result.error("The Luna Translator connection closed or timed out before completion.") from None
    return result.translation(with_audio=voice is not None)


def _wait_for(socket: ClientConnection, result: "_SessionResult", expected: str, deadline: float) -> None:
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        event = result.consume(socket.recv(timeout=remaining))
        if event == expected:
            return
        if event == "completed":
            raise result.error("Luna Translator finished before it could accept audio.")


def _send_recording(socket: ClientConnection, result: "_SessionResult", pcm: bytes) -> None:
    for offset in range(0, len(pcm), FRAME_BYTES):
        frame = pcm[offset:offset + FRAME_BYTES]
        socket.send(frame)
        deadline = time.monotonic() + len(frame) / (INPUT_RATE * 2)
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                message = socket.recv(timeout=remaining)
            except TimeoutError:
                break
            if result.consume(message) == "completed":
                raise result.error("Luna Translator finished before the recording ended.")


@dataclass
class _SessionResult:
    request_id: str = ""
    segments: dict[int, str] = field(default_factory=dict)
    audio: bytearray = field(default_factory=bytearray)
    pending_audio: tuple[int, int] | None = None
    resampling_state: tuple | None = None
    sample_rate: int | None = None
    speech_failed: bool = False

    def error(self, message: str) -> LunaAPIError:
        return LunaAPIError(f"{message} Request ID: {self.request_id}." if self.request_id else message)

    def consume(self, message: bytes | str) -> str | None:
        if isinstance(message, bytes):
            self._consume_audio(message)
            return None
        if self.pending_audio is not None:
            raise self.error("The translation service omitted a binary audio frame.")
        try:
            event = json.loads(message)
        except ValueError:
            raise self.error("Luna Translator sent an unreadable event.") from None
        if not isinstance(event, dict):
            raise self.error("Luna Translator sent an unexpected event.")

        request_id = event.get("request_id")
        if isinstance(request_id, str) and REQUEST_ID.fullmatch(request_id):
            self.request_id = request_id
        event_type = event.get("type")
        if event_type == "translation":
            index, text = event.get("index"), event.get("text")
            if type(index) is not int or index < 0 or not isinstance(text, str):
                raise self.error("Luna Translator returned an invalid translation segment.")
            self.segments[index] = text
        elif event_type in ("speech", "speech_chunk"):
            info = event.get("audio")
            if not isinstance(info, dict):
                raise self.error("Luna Translator omitted audio metadata.")
            rate, samples = info.get("sample_rate"), info.get("samples")
            if type(rate) is not int or rate not in (16000, 24000) or type(samples) is not int or samples <= 0:
                raise self.error("Luna Translator returned invalid audio metadata.")
            self.pending_audio = rate, samples
        elif event_type == "tts_error" or (event_type == "speech_done" and event.get("code") == "tts_failed"):
            self.speech_failed = True
        elif event_type == "error":
            code = event.get("code")
            message = STREAM_ERRORS.get(code) if isinstance(code, str) else None
            raise self.error(message or "Luna Translator reported a session error.")
        return event_type

    def _consume_audio(self, message: bytes) -> None:
        if self.pending_audio is None or len(message) != self.pending_audio[1] * 4:
            raise self.error("Luna Translator sent an unexpected binary audio frame.")
        rate, _ = self.pending_audio
        self.pending_audio = None
        samples = array("f")
        samples.frombytes(message)
        if sys.byteorder != "little":
            samples.byteswap()
        if not all(math.isfinite(sample) for sample in samples):
            raise self.error("Luna Translator sent invalid audio samples.")
        pcm = array("h", (round(max(-1.0, min(1.0, sample)) * 32767) for sample in samples))
        if sys.byteorder != "little":
            pcm.byteswap()
        data = pcm.tobytes()
        if rate != self.sample_rate:
            self.resampling_state = None
            self.sample_rate = rate
        if rate != OUTPUT_RATE:
            data, self.resampling_state = audioop.ratecv(data, 2, 1, rate, OUTPUT_RATE, self.resampling_state)
        if len(self.audio) + len(data) > MAX_FILE_BYTES:
            raise self.error("The translated audio exceeded the supported size.")
        self.audio.extend(data)

    def translation(self, *, with_audio: bool) -> Translation:
        text = "\n".join(self.segments[index].strip() for index in sorted(self.segments)).strip()
        if not text:
            raise self.error("Luna Translator returned no translated text.")
        if not with_audio:
            return Translation(text, None, self.request_id, "not_requested")
        if self.speech_failed or not self.audio:
            return Translation(text, None, self.request_id, "unavailable")

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as audio:
            audio.setparams((1, 2, OUTPUT_RATE, 0, "NONE", "not compressed"))
            audio.writeframes(self.audio)
        return Translation(text, buffer.getvalue(), self.request_id, "complete")
