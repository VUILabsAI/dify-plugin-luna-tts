import re
from collections.abc import Generator
from urllib.parse import parse_qs, urlsplit

import httpx
from dify_plugin import Tool
from dify_plugin.entities import ParameterOption
from dify_plugin.entities.tool import ToolInvokeMessage
from dify_plugin.file.file import File

from luna_api import LunaAPIError
from translator_api import (
    MAX_FILE_BYTES,
    SOURCE_LANGUAGES,
    TARGET_LANGUAGES,
    input_pcm,
    list_preset_voices,
    require_interpretation_key,
    translate,
)

TEXT_ONLY = "text-only"
DIFY_FILES_ORIGINS = frozenset({
    ("https", "upload.dify.ai"),
    ("https", "cloud.dify.ai"),
    ("https", "api.dify.ai"),
    ("http", "api:5001"),
})
SIGNED_FILE_PATH = re.compile(r"/files/(?:[a-f0-9-]{36}/file-preview|tools/[a-f0-9-]{36}\.wav)")
LANGUAGE_LABELS = {
    "zh": ("Chinese", "中文"),
    "en": ("English", "英文"),
    "ja": ("Japanese", "日语"),
    "ko": ("Korean", "韩语"),
    "pt": ("Portuguese", "葡萄牙语"),
    "de": ("German", "德语"),
    "fr": ("French", "法语"),
    "ru": ("Russian", "俄语"),
    "es": ("Spanish", "西班牙语"),
    "it": ("Italian", "意大利语"),
    "ms": ("Malay", "马来语"),
    "yue": ("Cantonese", "粤语"),
    "id": ("Indonesian", "印度尼西亚语"),
    "th": ("Thai", "泰语"),
    "ar": ("Arabic", "阿拉伯语"),
    "vi": ("Vietnamese", "越南语"),
    "ur": ("Urdu", "乌尔都语"),
    "tr": ("Turkish", "土耳其语"),
    "sw": ("Swahili", "斯瓦希里语"),
}


class TranslateAudioTool(Tool):
    def _fetch_parameter_options(self, parameter: str) -> list[ParameterOption]:
        if parameter in ("source_language", "target_language"):
            allowed = SOURCE_LANGUAGES if parameter == "source_language" else TARGET_LANGUAGES
            return [
                ParameterOption(value=code, label={"en_US": names[0], "zh_Hans": names[1]})
                for code, names in LANGUAGE_LABELS.items() if code in allowed
            ]
        if parameter == "voice_id":
            voices = list_preset_voices(require_interpretation_key(self.runtime.credentials))
            options = [ParameterOption(value=TEXT_ONLY, label={"en_US": "Text only", "zh_Hans": "仅译文"})]
            for voice_id, (name, language) in voices.items():
                options.append(ParameterOption(
                    value=voice_id,
                    label={"en_US": f"{voice_id} ({language})", "zh_Hans": f"{name} · {voice_id} ({language})"},
                ))
            return options
        return []

    def _invoke(self, tool_parameters: dict) -> Generator[ToolInvokeMessage, None, None]:
        api_key = require_interpretation_key(self.runtime.credentials)
        source = tool_parameters.get("source_language")
        target = tool_parameters.get("target_language")
        voice_id = tool_parameters.get("voice_id")
        if not isinstance(source, str) or source not in SOURCE_LANGUAGES:
            raise LunaAPIError("Select a supported source language.")
        if not isinstance(target, str) or target not in TARGET_LANGUAGES or target == source:
            raise LunaAPIError("Choose a supported target language distinct from the source language.")
        if not isinstance(voice_id, str) or not voice_id:
            raise LunaAPIError("Select a translated voice or Text only.")

        recording = input_pcm(_download_recording(tool_parameters.get("recording")))
        voice = None if voice_id == TEXT_ONLY else voice_id
        if voice is not None and voice not in list_preset_voices(api_key):
            raise LunaAPIError("The selected interpretation preset voice is unavailable.")
        result = translate(api_key, recording, source, target, voice)
        yield self.create_text_message(result.text)
        yield self.create_variable_message("request_id", result.request_id)
        yield self.create_variable_message("audio_status", result.audio_status)
        if result.wav is not None:
            yield self.create_blob_message(
                blob=result.wav, meta={"mime_type": "audio/wav", "filename": "luna-translation.wav"}
            )


def _download_recording(file: object) -> bytes:
    if not isinstance(file, File):
        raise LunaAPIError("Upload a WAV recording through Dify.")
    if file.size is not None and file.size > MAX_FILE_BYTES:
        raise LunaAPIError("Upload a WAV file no larger than 6 MiB.")
    try:
        target = urlsplit(file.url)
        signature = parse_qs(target.query, max_num_fields=12)
        trusted = (
            (target.scheme, target.netloc.lower()) in DIFY_FILES_ORIGINS
            and SIGNED_FILE_PATH.fullmatch(target.path) is not None
            and not target.fragment
            and all(len(signature.get(key, [])) == 1 for key in ("timestamp", "nonce", "sign"))
        )
    except ValueError:
        trusted = False
    if not trusted:
        raise LunaAPIError("Upload a WAV in Dify Cloud or from the standard Dify internal file service.")

    try:
        with httpx.stream(
            "GET", target.geturl(), timeout=httpx.Timeout(8, connect=4), follow_redirects=False,
        ) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_bytes():
                if len(content) + len(chunk) > MAX_FILE_BYTES:
                    raise LunaAPIError("Upload a WAV file no larger than 6 MiB.")
                content.extend(chunk)
    except httpx.HTTPError:
        raise LunaAPIError("Could not download the uploaded Dify file. Upload it again.") from None
    return bytes(content)
