"""Unit tests for pure-NumPy offline Personal Voice Match speaker verification."""

from __future__ import annotations

import numpy as np

from backend.audio.voice_match import (
    build_profile_from_samples,
    extract_speaker_embedding,
    verify_voice_match,
)


def _synth_voice(f0_hz: float, *, dur_s: float = 1.2, sr: int = 16000, formants: tuple[float, float] = (520.0, 1480.0)) -> np.ndarray:
    t = np.linspace(0.0, dur_s, int(sr * dur_s), endpoint=False, dtype=np.float32)
    # Periodic glottal-like harmonic series shaped by 2 vocal-tract resonances
    sig = np.zeros_like(t)
    for k in range(1, 18):
        freq = f0_hz * k
        if freq >= sr * 0.45:
            break
        w1 = np.exp(-0.5 * ((freq - formants[0]) / 180.0) ** 2)
        w2 = np.exp(-0.5 * ((freq - formants[1]) / 320.0) ** 2)
        sig += (0.15 + w1 + 0.7 * w2) * np.sin(2.0 * np.pi * freq * t)
    sig /= np.max(np.abs(sig)) + 1e-8
    return (sig * 0.5).astype(np.float32)


def test_voice_match_accepts_same_speaker_and_rejects_different() -> None:
    s1 = extract_speaker_embedding(_synth_voice(125.0, formants=(460.0, 1250.0)))
    s2 = extract_speaker_embedding(_synth_voice(128.0, formants=(470.0, 1270.0)))
    s3 = extract_speaker_embedding(_synth_voice(122.0, formants=(455.0, 1240.0)))
    assert s1 is not None and s2 is not None and s3 is not None

    profile = build_profile_from_samples([s1.tolist(), s2.tolist(), s3.tolist()])
    assert profile["enrolled"] is True
    assert profile["consistency_pct"] > 90.0

    same_ok, same_sim, _ = verify_voice_match(
        _synth_voice(126.0, formants=(465.0, 1260.0)), profile, sensitivity="balanced"
    )
    diff_ok, diff_sim, _ = verify_voice_match(
        _synth_voice(265.0, formants=(780.0, 2350.0)), profile, sensitivity="balanced"
    )
    assert same_ok is True
    assert diff_ok is False
    assert same_sim > diff_sim


def test_voice_match_never_locks_out_when_unenrolled() -> None:
    ok, sim, _ = verify_voice_match(np.zeros(4000, dtype=np.float32), None)
    assert ok is True
    assert sim == 1.0


def test_voice_match_rejects_silence() -> None:
    assert extract_speaker_embedding(np.zeros(16000, dtype=np.float32)) is None
