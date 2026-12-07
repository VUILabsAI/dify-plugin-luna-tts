import io
import json
import unicodedata
import wave

import httpx

API_ORIGIN = "https://api.vuilabs.cn"
DIFY_CHANNEL_HEADERS = {"X-VUI-Client-Channel": "dify"}
MODEL_ID = "luna-tts-1.5"
DEFAULT_VOICE_ID = "qinyao"
TEXT_LIMIT = 500
JSON_LIMIT = 1024 * 1024
WAV_LIMIT = 16 * 1024 * 1024
DOUBLE_WEIGHT_NAMES = (
    "CJK UNIFIED IDEOGRAPH",
    "CJK COMPATIBILITY IDEOGRAPH",
    "HIRAGANA",
    "KATAKANA",
    "HALFWIDTH KATAKANA",
    "HENTAIGANA",
    "HANGUL",
    "HALFWIDTH HANGUL",
)

API_ERRORS = {
    10000: "VUI Labs reported a synthesis error. Try again later.",
    10001: "VUI Labs rejected the text or voice. Check the input and try again.",
    10003: "The API key is invalid or not authorized for this request.",
    10005: "VUI Labs rate limit reached. Try again later.",
    10006: "VUI Labs timed out while generating speech.",
    10013: "VUI Labs rejected the text or voice. Check the input and try again.",
    10014: "VUI Labs concurrency limit reached. Try again later.",
    12913: "The selected voice is incompatible with Luna-TTS 1.5.",
    20002: "VUI Labs is temporarily unavailable. Try again later.",
    20003: "The VUI Labs project has insufficient balance.",
}

HTTP_ERRORS = {
    401: API_ERRORS[10003],
    402: API_ERRORS[20003],
    403: API_ERRORS[10003],
    429: API_ERRORS[10005],
}


class LunaAPIError(RuntimeError):
    """An actionable error safe to display in Dify."""


def require_api_key(credentials: dict) -> str:
    api_key = credentials.get("api_key")
    if not isinstance(api_key, str) or not api_key.strip():
        raise LunaAPIError("Configure a VUI Labs China API key in Dify.")
    api_key = api_key.strip()
    if any(not 33 <= ord(character) <= 126 for character in api_key):
        raise LunaAPIError("The VUI Labs API key contains invalid characters.")
    return api_key


def validate_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LunaAPIError("Enter the text to read aloud.")

    value = value.strip()
    weight = 0
    for character in value:
        if character in "\r\n":
            continue
        name = unicodedata.name(character, "")
        weight += 2 if name.startswith(DOUBLE_WEIGHT_NAMES) else 1
        if weight > TEXT_LIMIT:
            raise LunaAPIError("Shorten the text to 500 weighted characters or fewer.")
    return value


def list_system_voices() -> dict[str, tuple[str, str]]:
    result = get_json("/api/tts/v1/voice/config", params={"model_id": MODEL_ID})
    if result.get("succeed") is not True:
        raise LunaAPIError("The VUI Labs system voice directory is unavailable.")

    data = result.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("fullConfigs"), list):
        raise LunaAPIError("The VUI Labs voice directory returned an unexpected response.")

    voices: dict[str, tuple[str, str]] = {}
    for group in data["fullConfigs"]:
        if not isinstance(group, dict) or not isinstance(group.get("voices"), list):
            continue
        for voice in group["voices"]:
            if not isinstance(voice, dict) or voice.get("status") != 1:
                continue
            voice_id = voice.get("voiceId")
            if isinstance(voice_id, str) and voice_id:
                voices.setdefault(
                    voice_id,
                    (voice.get("name") or voice_id, voice.get("language") or "und"),
                )
    if not voices:
        raise LunaAPIError("No Luna-TTS 1.5 system voices are available.")
    return voices


def get_json(path: str, *, params: dict, api_key: str | None = None) -> dict:
    _, content = _request(
        "GET",
        API_ORIGIN + path,
        timeout=8,
        params=params,
        headers={"X-API-Key": api_key} if api_key else {},
    )
    return _parse_json(content)


def synthesize(api_key: str, speech_text: str, voice_id: str, *, from_workflow: bool = False) -> bytes:
    headers = {"X-API-Key": api_key}
    if from_workflow:
        headers.update(DIFY_CHANNEL_HEADERS)
    content_type, content = _request(
        "POST",
        API_ORIGIN + "/v1/text-to-speech",
        timeout=45,
        allow_wav=True,
        headers=headers,
        json={
            "model_id": MODEL_ID,
            "voice_id": voice_id,
            "generate_text": speech_text,
            "audio_format": "wav",
        },
    )
    if content_type == "application/json":
        result = _parse_json(content)
        error_code = result.get("error_code")
        if isinstance(error_code, int) and error_code in API_ERRORS:
            raise LunaAPIError(API_ERRORS[error_code])
        raise LunaAPIError("VUI Labs did not return speech audio.")

    try:
        with wave.open(io.BytesIO(content), "rb") as audio:
            expected_bytes = audio.getnframes() * audio.getnchannels() * audio.getsampwidth()
            if not expected_bytes or expected_bytes != len(audio.readframes(audio.getnframes())):
                raise LunaAPIError("VUI Labs returned an empty or incomplete WAV file.")
    except (EOFError, wave.Error):
        raise LunaAPIError("VUI Labs returned an invalid WAV file.") from None
    return content


def _request(
    method: str,
    url: str,
    *,
    timeout: int,
    allow_wav: bool = False,
    **kwargs,
) -> tuple[str, bytes]:
    try:
        with httpx.stream(
            method,
            url,
            timeout=httpx.Timeout(timeout, connect=5),
            follow_redirects=False,
            **kwargs,
        ) as response:
            if not response.is_success:
                error = HTTP_ERRORS.get(response.status_code)
                raise LunaAPIError(error or f"VUI Labs returned HTTP {response.status_code}.")

            content_type = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
            if content_type == "application/json":
                limit = JSON_LIMIT
            elif allow_wav and content_type == "audio/wav":
                limit = WAV_LIMIT
            else:
                raise LunaAPIError("VUI Labs returned an unexpected response format.")

            content = bytearray()
            for chunk in response.iter_bytes():
                if len(content) + len(chunk) > limit:
                    raise LunaAPIError("The VUI Labs response exceeded the supported size.")
                content.extend(chunk)
            return content_type, bytes(content)
    except httpx.TimeoutException:
        raise LunaAPIError("The request to VUI Labs timed out.") from None
    except httpx.RequestError:
        raise LunaAPIError("Could not reach VUI Labs. Check the Dify instance network.") from None


def _parse_json(content: bytes) -> dict:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, ValueError):
        raise LunaAPIError("VUI Labs returned unreadable JSON.") from None
    if not isinstance(payload, dict):
        raise LunaAPIError("VUI Labs returned an unexpected JSON response.")
    return payload
