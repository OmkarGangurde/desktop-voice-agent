"""Warm, low-latency (<10 ms) Apple-Siri-style ascending dual-tone wake chime."""

from __future__ import annotations

import threading

_cached_chime: tuple[object, int] | None = None
_lock = threading.Lock()


def _build_chime() -> tuple[object, int]:
    import numpy as np

    sr = 24000
    dur = 0.14
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)

    # Gentle two-note harmonic shimmer (E5 -> B5) with smooth cosine fade
    part1 = np.sin(2.0 * np.pi * 659.25 * t) * np.exp(-t * 22.0) * 0.18
    t2 = np.maximum(0.0, t - 0.045)
    mask2 = (t >= 0.045).astype(np.float32)
    part2 = mask2 * np.sin(2.0 * np.pi * 987.77 * t2) * np.exp(-t2 * 18.0) * 0.14
    wave = part1 + part2

    # Smooth 8 ms attack & 20 ms release to prevent clicks
    att = int(sr * 0.008)
    rel = int(sr * 0.020)
    wave[:att] *= np.linspace(0.0, 1.0, att, dtype=np.float32)
    wave[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)
    return wave.astype(np.float32), sr


def play_wake_chime() -> None:
    """Play soft wake chime asynchronously without blocking the event loop."""
    global _cached_chime
    try:
        import sounddevice as sd

        with _lock:
            if _cached_chime is None:
                _cached_chime = _build_chime()
            wave, sr = _cached_chime
        sd.play(wave, samplerate=sr, blocking=False)
    except Exception:
        try:
            import winsound

            winsound.Beep(660, 75)
        except Exception:
            pass
