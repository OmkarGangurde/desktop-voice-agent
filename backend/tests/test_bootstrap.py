"""Unit tests for offline bootstrap status, Piper catalog, and Edge-TTS ↔ Piper fallback."""

from __future__ import annotations

from pathlib import Path

from backend.system.bootstrap import PIPER_VOICES, delete_piper_voice, get_setup_status
from backend.audio.speaker import PiperTTSBackend


def test_piper_voice_catalog_covers_all_four_languages() -> None:
    langs = {v["lang"] for v in PIPER_VOICES}
    assert langs == {"en", "hi", "mr", "te"}
    for v in PIPER_VOICES:
        assert v["onnx_url"].startswith("https://huggingface.co/rhasspy/piper-voices/")
        assert v["json_url"].endswith(".onnx.json")
        assert v["size_mb"] > 10


def test_setup_status_shape() -> None:
    st = get_setup_status()
    assert "ollama_installed" in st
    assert "ollama_running" in st
    assert "whisper_base_present" in st
    assert "piper_voices" in st
    assert len(st["piper_voices"]) == 4
    assert isinstance(st["jobs"], dict)


def test_delete_unknown_piper_voice_raises() -> None:
    try:
        delete_piper_voice("nonexistent-voice")
        raise AssertionError("Should have raised ValueError")
    except ValueError:
        pass


def test_piper_resolve_matches_language_prefix(tmp_path: Path, monkeypatch) -> None:
    pdir = tmp_path / "piper"
    pdir.mkdir()
    hi_file = pdir / "hi_IN-priyamvada-medium.onnx"
    hi_file.write_bytes(b"fake")
    en_file = pdir / "en_US-amy-medium.onnx"
    en_file.write_bytes(b"fake")

    class _FakeSettings:
        models_dir = tmp_path

    monkeypatch.setattr("backend.audio.speaker.get_settings", lambda: _FakeSettings())
    backend = PiperTTSBackend()
    assert backend._resolve_model("hi-IN-SwaraNeural") == hi_file
    assert backend._resolve_model("en-US-AvaMultilingualNeural") == en_file
