"""Check that the installed audio decoder can read a browser-compatible WAV."""

import io
import wave

import pytest


def test_faster_whisper_decodes_wav_with_installed_pyav() -> None:
    pytest.importorskip("faster_whisper")
    from faster_whisper.audio import decode_audio

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\0\0" * 160)
    buffer.seek(0)

    assert decode_audio(buffer).shape == (160,)
