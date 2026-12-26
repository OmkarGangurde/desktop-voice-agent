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
    assert "wakeword_model_present" in st
    assert "piper_voices" in st
    assert len(st["piper_voices"]) == 9
    assert {v["lang"] for v in st["piper_voices"]} == {"en", "hi", "mr", "te"}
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


def test_resumable_download_sends_range_and_completes(tmp_path: Path, monkeypatch) -> None:
    from backend.system import bootstrap

    dest = tmp_path / "voice.onnx"
    part = dest.with_suffix(".onnx.part")
    part.write_bytes(b"hello ")
    seen_headers: list[dict[str, str]] = []

    class _FakeResp:
        status_code = 206
        headers = {"content-range": "bytes 6-10/11", "content-length": "5"}

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def raise_for_status(self):
            pass

        def iter_bytes(self, chunk_size=131072):
            yield b"world"

    def _fake_stream(_method, _url, headers=None, **_kw):
        seen_headers.append(dict(headers or {}))
        return _FakeResp()

    monkeypatch.setattr(bootstrap.httpx, "stream", _fake_stream)
    prog: list[tuple[int, int]] = []
    total = bootstrap._download_file_resumable(
        "https://example.com/voice.onnx",
        dest,
        lambda d, t, _s: prog.append((d, t)),
    )
    assert seen_headers[0]["Range"] == "bytes=6-"
    assert total == 11
    assert dest.read_bytes() == b"hello world"
    assert not part.exists()
    assert prog[-1] == (11, 11)


def test_pause_job_sets_cancel_event_and_status() -> None:
    from backend.system import bootstrap

    ev = bootstrap._new_cancel_event("piper:test_pause")
    bootstrap._set_job("piper:test_pause", status="running", progress_pct=42.0, message="Downloading…")
    res = bootstrap.pause_job("piper:test_pause")
    assert res["ok"] is True
    assert res["status"] == "paused"
    assert ev.is_set() is True
    assert bootstrap._get_jobs_dict()["piper:test_pause"]["status"] == "paused"
