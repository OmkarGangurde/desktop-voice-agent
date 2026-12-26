"""Unit tests verifying offline-first defaults, strict Piper language matching, and wake-word wrapper."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from backend.audio.speaker import PiperTTSBackend
from backend.audio.wakeword import OpenWakeWordEngine
from backend.config import get_settings
from backend.memory.store import DEFAULT_PREFERENCES


def test_offline_first_defaults() -> None:
    assert DEFAULT_PREFERENCES["tts_engine"] == "piper"
    assert DEFAULT_PREFERENCES["tts_voice"] == "en_US-ryan-medium"
    assert DEFAULT_PREFERENCES["routing_mode"] == "auto_hybrid"
    assert DEFAULT_PREFERENCES["auto_cloud_escalate"] is False


def test_piper_strict_language_matching_and_high_preference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    piper_dir = tmp_path / "piper"
    piper_dir.mkdir(parents=True)
    (piper_dir / "en_US-ryan-medium.onnx").write_bytes(b"0" * 1024)
    (piper_dir / "en_US-ryan-high.onnx").write_bytes(b"0" * 1024)

    import backend.audio.speaker as sp_mod

    class _FakeSettings:
        models_dir = tmp_path

    monkeypatch.setattr(sp_mod, "get_settings", lambda: _FakeSettings())
    backend = PiperTTSBackend()

    # Exact match returns requested medium voice
    assert backend._resolve_model("en_US-ryan-medium").name == "en_US-ryan-medium.onnx"
    # Generic English request prefers -high over -medium
    assert backend._resolve_model("en-US-AndrewMultilingualNeural").name == "en_US-ryan-high.onnx"
    # Missing Marathi/Telugu pack raises instead of speaking English gibberish!
    with pytest.raises(FileNotFoundError):
        backend._resolve_model("mr_IN-google-medium")
    with pytest.raises(FileNotFoundError):
        backend._resolve_model("te_IN-venkatesh-medium")


def test_openwakeword_wrapper_graceful_when_model_missing(tmp_path: Path) -> None:
    missing = tmp_path / "mama.onnx"
    engine = OpenWakeWordEngine(model_path=missing)
    assert engine.available is False
    triggered, score = engine.feed_frame(np.zeros(1280, dtype=np.float32))
    assert triggered is False
    assert score == 0.0
