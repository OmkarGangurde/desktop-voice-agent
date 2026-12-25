"""Unit tests for backend.audio.speaker & backend.audio.listener."""

from __future__ import annotations

import asyncio

import numpy as np

from backend.audio.listener import (
    FRAME_SAMPLES,
    AdaptiveEndpointDetector,
    AudioRingBuffer,
    VoiceListener,
    resample_to_16k,
)
from backend.audio.speaker import ClauseChunker, NullTTSBackend, SpeakerEngine


def test_clause_chunker_streams_first_clause_early() -> None:
    chunker = ClauseChunker(first_chunk_min_chars=18, normal_min_chars=36)
    out = chunker.push("Sure, opening Visual Studio Code now. ")
    assert out[0] == "Sure, opening Visual Studio Code now."
    # Second chunk waits until sentence/min length
    assert chunker.push("Wait, ") == []
    out2 = chunker.push("let me also check your volume level!")
    assert out2 == ["Wait, let me also check your volume level!"]
    assert chunker.flush() is None


def test_ring_buffer_preserves_trailing_pre_roll() -> None:
    buf = AudioRingBuffer(pre_roll_ms=100, sample_rate=1000)  # max 100 samples
    buf.push(np.arange(60, dtype=np.float32))
    buf.push(np.arange(60, 120, dtype=np.float32))
    drained = buf.drain()
    assert drained.size == 100
    assert int(drained[0]) == 20
    assert int(drained[-1]) == 119
    assert buf.drain().size == 0


def test_endpoint_detector_and_barge_in_rms_fallback() -> None:
    vad = AdaptiveEndpointDetector(
        min_speech_ms=64,
        min_silence_ms=96,
        rms_fallback_threshold=0.05,
    )
    # Force RMS fallback without loading external model
    vad._vad_loaded = True
    vad._vad = None

    barge_in_fired = []
    utterances = []
    listener = VoiceListener(
        on_utterance=lambda a: utterances.append(a),
        on_barge_in=lambda: barge_in_fired.append(True),
        vad_silence_ms=96,
    )
    listener.vad = vad
    listener.set_assistant_speaking(True)

    quiet = np.zeros(FRAME_SAMPLES, dtype=np.float32)
    loud = np.full(FRAME_SAMPLES, 0.2, dtype=np.float32)

    listener.feed_frame(quiet)  # pre-roll
    # Sustained loud near-field speech (5 frames / ~160 ms) triggers barge-in
    for _ in range(5):
        listener.feed_frame(loud)
    assert barge_in_fired == [True]

    listener.feed_frame(quiet)
    listener.feed_frame(quiet)
    listener.feed_frame(quiet)  # crosses 96 ms -> utterance ended
    assert len(utterances) == 1
    assert utterances[0].size >= FRAME_SAMPLES * 5


def test_speaker_cancel_skips_synthesis() -> None:
    backend = NullTTSBackend()
    speaker = SpeakerEngine(backend=backend)
    speaker.cancel()
    ok = asyncio.run(speaker.speak_text("Should not speak"))
    assert ok is False
    assert backend.spoken == []


def test_resample_to_16k_wasapi_rates() -> None:
    # 48 kHz (exact 3:1 integer ratio)
    in_48k = np.ones(4800, dtype=np.float32) * 0.5
    out_48 = resample_to_16k(in_48k, 48000.0)
    assert out_48.size == 1600
    assert np.allclose(out_48, 0.5, atol=1e-5)

    # 44.1 kHz (arbitrary ratio interpolation)
    in_44k = np.sin(np.linspace(0, 2 * np.pi, 4410, dtype=np.float32))
    out_44 = resample_to_16k(in_44k, 44100.0)
    assert out_44.size == 1600
    assert np.isfinite(out_44).all()


def test_clause_chunker_default_keeps_short_replies_continuous() -> None:
    chunker = ClauseChunker()
    # Short multi-clause reply stays unsplit until flush so TTS speaks continuously in one pass
    assert chunker.push("Okay, sure. ") == []
    assert chunker.push("The Nifty 50 is up today, trading near 25,400.") == []
    assert chunker.flush() == "Okay, sure. The Nifty 50 is up today, trading near 25,400."


def test_speaker_edge_offline_circuit_breaker(monkeypatch) -> None:
    from unittest.mock import AsyncMock

    from backend.audio.speaker import EdgeTTSBackend

    backend = EdgeTTSBackend()
    edge_calls = {"n": 0}
    piper_calls = {"n": 0}

    async def _fail_edge(*_args, **_kwargs):
        edge_calls["n"] += 1
        raise ConnectionError("network down")

    async def _ok_piper(*_args, **_kwargs):
        piper_calls["n"] += 1
        return np.ones(240, dtype=np.float32), 24000

    monkeypatch.setattr(backend, "synthesize_pcm", _fail_edge)
    speaker = SpeakerEngine(backend=backend)
    monkeypatch.setattr(speaker._piper_fallback, "_resolve_model", lambda _v: "fake.onnx")
    monkeypatch.setattr(speaker._piper_fallback, "synthesize_pcm", _ok_piper)

    res1 = asyncio.run(speaker.synthesize_text("First sentence."))
    res2 = asyncio.run(speaker.synthesize_text("Second sentence."))
    assert res1 is not None and res2 is not None
    # Edge-TTS is only attempted ONCE before the 60s circuit breaker routes straight to Piper
    assert edge_calls["n"] == 1
    assert piper_calls["n"] == 2


