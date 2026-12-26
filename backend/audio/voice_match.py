"""Lightweight, 100% offline Personal Voice Match (speaker verification).

Zero PyTorch / zero external models / zero network:
- Computes a compact L2-normalized acoustic speaker embedding using pure NumPy
  (voiced-frame pre-emphasis + 26-band Mel filterbank + MFCC C1..C12 mean/std +
  delta-MFCC std + low/mid/high harmonic energy ratios + spectral centroid/BW).
- Runs in < 2 ms on CPU and stores ~1 KB locally inside ``config.sqlite``.
- Works **on top** of the universal speaker-independent ``mama.onnx`` wake word
  (or the VAD+Whisper wake detector) so owners can lock activation to their
  own voice and reject TV / roommates automatically.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

SAMPLE_RATE = 16000
N_FFT = 512
HOP_LENGTH = 160  # 10 ms
WIN_LENGTH = 400  # 25 ms
N_MELS = 26
N_MFCC = 13
TARGET_SAMPLES = 3

SENSITIVITY_THRESHOLDS: dict[str, float] = {
    "relaxed": 0.72,
    "balanced": 0.80,
    "strict": 0.86,
}

_MEL_BANK_CACHE: dict[tuple[int, int, int], np.ndarray] = {}
_DCT_CACHE: dict[tuple[int, int], np.ndarray] = {}


def _hz_to_mel(hz: float) -> float:
    return 2595.0 * math.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel: float) -> float:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _get_mel_filterbank(sr: int = SAMPLE_RATE, n_fft: int = N_FFT, n_mels: int = N_MELS) -> np.ndarray:
    key = (sr, n_fft, n_mels)
    cached = _MEL_BANK_CACHE.get(key)
    if cached is not None:
        return cached
    f_min = 80.0
    f_max = min(7600.0, sr * 0.5)
    mels = np.linspace(_hz_to_mel(f_min), _hz_to_mel(f_max), n_mels + 2)
    hz = np.array([_mel_to_hz(float(m)) for m in mels], dtype=np.float32)
    bins = np.floor((n_fft + 1) * hz / sr).astype(int)
    n_freqs = n_fft // 2 + 1
    bank = np.zeros((n_mels, n_freqs), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = int(bins[m - 1]), int(bins[m]), int(bins[m + 1])
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for k in range(max(0, left), min(n_freqs, center)):
            bank[m - 1, k] = (k - left) / float(center - left)
        for k in range(max(0, center), min(n_freqs, right)):
            bank[m - 1, k] = (right - k) / float(right - center)
    _MEL_BANK_CACHE[key] = bank
    return bank


def _get_dct_matrix(n_mfcc: int = N_MFCC, n_mels: int = N_MELS) -> np.ndarray:
    key = (n_mfcc, n_mels)
    cached = _DCT_CACHE.get(key)
    if cached is not None:
        return cached
    mat = np.zeros((n_mfcc, n_mels), dtype=np.float32)
    scale = math.sqrt(2.0 / n_mels)
    for i in range(n_mfcc):
        for j in range(n_mels):
            mat[i, j] = scale * math.cos(math.pi * i * (j + 0.5) / n_mels)
    _DCT_CACHE[key] = mat
    return mat


def extract_speaker_embedding(audio_float32: np.ndarray, *, sr: int = SAMPLE_RATE) -> np.ndarray | None:
    """Return a 41-dim L2-normalized speaker embedding, or ``None`` if too quiet/short."""
    arr = np.asarray(audio_float32, dtype=np.float32).reshape(-1)
    if arr.size < int(sr * 0.22):
        return None
    # Normalize peak first for mic-gain independence — reject silent/virtual-mic noise!
    peak = float(np.max(np.abs(arr)))
    if peak < 0.02:
        return None
    overall_rms = float(np.sqrt(np.mean(arr * arr) + 1e-12))
    if overall_rms < 0.006:
        return None
    arr = arr / peak

    # Pre-emphasis sharpens vocal-tract formants
    emph = np.empty_like(arr)
    emph[0] = arr[0]
    emph[1:] = arr[1:] - 0.97 * arr[:-1]

    # Slice into overlapping frames & keep ONLY voiced/active speech frames
    win = np.hanning(WIN_LENGTH).astype(np.float32)
    n_frames = 1 + max(0, (emph.size - WIN_LENGTH) // HOP_LENGTH)
    if n_frames < 8:
        return None

    frames = []
    for i in range(n_frames):
        seg = emph[i * HOP_LENGTH : i * HOP_LENGTH + WIN_LENGTH]
        if seg.size < WIN_LENGTH:
            break
        rms = float(np.sqrt(np.mean(seg * seg) + 1e-12))
        frames.append((rms, seg))

    if not frames:
        return None
    max_rms = max(r for r, _ in frames)
    voiced = [seg * win for r, seg in frames if r >= max(0.035, max_rms * 0.20)]
    if len(voiced) < 6:
        return None

    mat = np.stack(voiced, axis=0)  # (T, WIN_LENGTH)
    spec = np.abs(np.fft.rfft(mat, n=N_FFT, axis=1)) ** 2  # (T, n_freqs)
    mel_bank = _get_mel_filterbank(sr, N_FFT, N_MELS)
    mel_energy = np.maximum(spec @ mel_bank.T, 1e-10)
    log_mel = np.log(mel_energy)

    dct = _get_dct_matrix(N_MFCC, N_MELS)
    mfcc = log_mel @ dct.T  # (T, 13)
    # Drop C0 (overall loudness) so shouting/whispering shifts timbre far less
    c = mfcc[:, 1:]  # (T, 12)
    if c.shape[0] >= 3:
        delta = np.diff(c, axis=0)
        delta_std = np.std(delta, axis=0)
    else:
        delta_std = np.zeros(12, dtype=np.float32)

    c_mean = np.mean(c, axis=0)  # 12
    c_std = np.std(c, axis=0)    # 12

    # Frequency-band vocal-pitch / timbre energy ratios + spectral centroid & spread
    freqs = np.fft.rfftfreq(N_FFT, d=1.0 / sr).astype(np.float32)
    mag = np.sqrt(spec + 1e-12)
    total_e = np.maximum(np.sum(spec, axis=1), 1e-10)
    b1 = float(np.mean(np.sum(spec[:, (freqs >= 80) & (freqs < 200)], axis=1) / total_e))
    b2 = float(np.mean(np.sum(spec[:, (freqs >= 200) & (freqs < 450)], axis=1) / total_e))
    b3 = float(np.mean(np.sum(spec[:, (freqs >= 450) & (freqs < 1200)], axis=1) / total_e))

    mag_sum = np.maximum(np.sum(mag, axis=1), 1e-10)
    centroid = np.sum(mag * freqs[None, :], axis=1) / mag_sum
    bw = np.sqrt(np.maximum(np.sum(mag * (freqs[None, :] - centroid[:, None]) ** 2, axis=1) / mag_sum, 1e-10))
    cent_norm = float(np.mean(centroid) / (sr * 0.5))
    bw_norm = float(np.mean(bw) / (sr * 0.5))

    # Weight timbre (c_mean) higher than variance/bands for crisp cosine separation
    vec = np.concatenate(
        [
            c_mean * 1.4,
            c_std * 0.7,
            delta_std * 0.5,
            np.array([b1 * 3.0, b2 * 3.0, b3 * 2.5, cent_norm * 4.0, bw_norm * 3.0], dtype=np.float32),
        ]
    ).astype(np.float32)
    norm = float(np.linalg.norm(vec))
    if norm < 1e-8:
        return None
    return vec / norm


def cosine_similarity(a: np.ndarray | list[float], b: np.ndarray | list[float]) -> float:
    va = np.asarray(a, dtype=np.float32).reshape(-1)
    vb = np.asarray(b, dtype=np.float32).reshape(-1)
    if va.size == 0 or va.size != vb.size:
        return 0.0
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom < 1e-8:
        return 0.0
    return float(max(-1.0, min(1.0, float(np.dot(va, vb)) / denom)))


def build_profile_from_samples(samples: list[list[float]]) -> dict[str, Any]:
    """Build normalized centroid profile + consistency metric from enrolled samples."""
    valid = [np.asarray(s, dtype=np.float32) for s in samples if len(s) > 0]
    if not valid:
        raise ValueError("No valid voice samples provided.")
    centroid = np.mean(np.stack(valid, axis=0), axis=0)
    norm = float(np.linalg.norm(centroid))
    if norm < 1e-8:
        raise ValueError("Voice profile norm too small.")
    centroid = centroid / norm
    sims = [cosine_similarity(v, centroid) for v in valid]
    consistency = round(float(np.mean(sims)) * 100.0, 1)
    return {
        "samples": [[round(float(x), 5) for x in v.tolist()] for v in valid],
        "centroid": [round(float(x), 5) for x in centroid.tolist()],
        "sample_count": len(valid),
        "target_samples": TARGET_SAMPLES,
        "enrolled": len(valid) >= TARGET_SAMPLES,
        "consistency_pct": consistency,
    }


def verify_voice_match(
    audio_float32: np.ndarray,
    profile: dict[str, Any] | None,
    *,
    sensitivity: str = "balanced",
) -> tuple[bool, float, float]:
    """Return ``(matched, similarity, threshold)`` for an incoming utterance.

    Always returns ``(True, 1.0, thr)`` if no complete profile is enrolled so the
    user is never accidentally locked out.
    """
    thr = SENSITIVITY_THRESHOLDS.get(sensitivity, SENSITIVITY_THRESHOLDS["balanced"])
    if not profile or not profile.get("enrolled") or not profile.get("centroid"):
        return True, 1.0, thr
    emb = extract_speaker_embedding(audio_float32)
    if emb is None:
        return False, 0.0, thr
    sim = cosine_similarity(emb, profile["centroid"])
    return sim >= thr, sim, thr
