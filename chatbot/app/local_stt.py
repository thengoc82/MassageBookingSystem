"""Offline speech-to-text (faster-whisper) for when no OpenAI key is configured."""

import asyncio
import importlib.util
import os
import tempfile
from typing import Any

_HINT_VI = "Đặt lịch massage, chi nhánh, dịch vụ, số điện thoại, mười ba giờ, hai người."


def local_stt_installed() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


class LocalWhisper:
    """Loads the model on first use (the first call downloads it) and runs one clip at a time."""

    def __init__(self, model_name: str = "small", device: str = "cpu", compute_type: str = "int8") -> None:
        self._model_name = model_name
        self._device = device
        self._compute_type = compute_type
        self._model: Any = None
        self._lock = asyncio.Lock()

    def _load(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(self._model_name, device=self._device, compute_type=self._compute_type)
        return self._model

    def _run(self, audio: bytes, extension: str, locale: str | None) -> str:
        model = self._load()
        handle, path = tempfile.mkstemp(suffix=f".{extension}")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(audio)
            vi = locale == "vi"
            segments, _ = model.transcribe(
                path,
                language="vi" if vi else None,
                initial_prompt=_HINT_VI if vi else None,
                beam_size=5,
                vad_filter=True,  # drops silence and breathing, which cause hallucinated text
                condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
        finally:
            os.unlink(path)

    async def transcribe(self, audio: bytes, extension: str, locale: str | None) -> str:
        async with self._lock:
            return await asyncio.to_thread(self._run, audio, extension, locale)
