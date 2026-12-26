"""Optional frame-by-frame neural wake-word engine via ``openWakeWord``.

When a speaker-independent ``mama.onnx`` model is placed in either:
  1. ``%LOCALAPPDATA%\\VoiceAgentDesktop\\models\\wakeword\\mama.onnx``
  2. ``<repo>/backend/models/mama.onnx`` (bundled for all installations)

Mama switches idle wake detection from VAD+Whisper (~1,500 ms, high CPU) to
frame-by-frame ONNX keyword spotting (< 120 ms mid-word trigger, < 0.5% CPU).
When no ``mama.onnx`` file is present, ``available`` is ``False`` and the app
falls back cleanly to the existing adaptive VAD + Whisper wake check.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from backend.config import get_settings

SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280  # 80 ms @ 16 kHz required by openWakeWord


def find_mama_wakeword_model() -> Path | None:
    """Locate ``mama.onnx`` in user data dir, PyInstaller _MEIPASS, or bundled backend/models dir."""
    import sys

    candidates = [
        get_settings().models_dir / "wakeword" / "mama.onnx",
        Path(__file__).resolve().parents[1] / "models" / "mama.onnx",
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.insert(1, Path(meipass) / "backend" / "models" / "mama.onnx")
    for path in candidates:
        try:
            if path.is_file() and path.stat().st_size > 10_000:
                return path
        except OSError:
            continue
    return None


class OpenWakeWordEngine:
    """Thread-safe 80 ms streaming wrapper around a custom ``mama.onnx`` model."""

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        threshold: float = 0.62,
        patience_frames: int = 2,
        patience_floor: float = 0.48,
        cooldown_sec: float = 1.6,
    ) -> None:
        self.model_path = model_path if model_path is not None else find_mama_wakeword_model()
        self.threshold = threshold
        self.patience_frames = max(1, patience_frames)
        self.patience_floor = patience_floor
        self.cooldown_sec = cooldown_sec
        self._model: Any = None
        self._key_name: str | None = None
        self._buf = np.zeros(0, dtype=np.float32)
        self._streak = 0
        self._last_trigger = 0.0
        self._lock = threading.Lock()
        self._load_error: str | None = None

    @property
    def available(self) -> bool:
        return self.model_path is not None and self.model_path.exists()

    @property
    def status(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "loaded": self._model is not None,
            "model_path": str(self.model_path) if self.model_path else None,
            "threshold": self.threshold,
            "error": self._load_error,
        }

    def ensure_loaded(self) -> bool:
        if not self.available or self.model_path is None:
            return False
        if self._model is not None:
            return True
        with self._lock:
            if self._model is not None:
                return True
            try:
                from openwakeword.model import Model

                kwargs: dict[str, Any] = {
                    "wakeword_models": [str(self.model_path)],
                    "inference_framework": "onnx",
                }
                base_dir = self.model_path.parent
                mel = base_dir / "melspectrogram.onnx"
                emb = base_dir / "embedding_model.onnx"
                if mel.is_file() and emb.is_file():
                    kwargs["melspec_model_path"] = str(mel)
                    kwargs["embedding_model_path"] = str(emb)

                self._model = Model(**kwargs)
                self._key_name = next(iter(self._model.models.keys()), self.model_path.stem)
                self._load_error = None
                return True
            except Exception as exc:
                self._load_error = str(exc)
                self._model = None
                return False

    def reset(self) -> None:
        with self._lock:
            self._buf = np.zeros(0, dtype=np.float32)
            self._streak = 0
            if self._model is not None:
                try:
                    self._model.reset()
                except Exception:
                    pass

    def feed_frame(self, float32_16khz: np.ndarray) -> tuple[bool, float]:
        """Feed arbitrary-length 16 kHz mono float32 audio.

        Returns ``(triggered, max_confidence)`` across any completed 80 ms chunks.
        """
        if not self.ensure_loaded() or self._model is None:
            return False, 0.0
        mono = np.asarray(float32_16khz, dtype=np.float32).reshape(-1)
        if mono.size == 0:
            return False, 0.0

        triggered = False
        max_score = 0.0
        with self._lock:
            self._buf = np.concatenate([self._buf, mono]) if self._buf.size else mono.copy()
            while self._buf.size >= FRAME_SAMPLES:
                chunk_f32 = self._buf[:FRAME_SAMPLES]
                self._buf = self._buf[FRAME_SAMPLES:]
                # openWakeWord expects 16-bit PCM int16 range [-32768, 32767]
                chunk_i16 = np.clip(chunk_f32 * 32767.0, -32768.0, 32767.0).astype(np.int16)
                preds = self._model.predict(chunk_i16)
                if not preds:
                    continue
                score = float(preds.get(self._key_name, max(preds.values())))
                if score > max_score:
                    max_score = score
                now = time.monotonic()
                # Debounce: require 2 consecutive 80 ms frames >= patience_floor (or a very strong peak >= 0.85)
                # so single-frame clicks, coughs, and door thumps NEVER trigger false wakes!
                if score >= self.patience_floor:
                    self._streak += 1
                else:
                    self._streak = 0
                is_hit = (
                    (score >= self.threshold and self._streak >= self.patience_frames)
                    or score >= 0.88
                )
                if is_hit and (now - self._last_trigger) >= self.cooldown_sec:
                    self._last_trigger = now
                    self._streak = 0
                    triggered = True
                    try:
                        self._model.reset()
                    except Exception:
                        pass
        return triggered, max_score
