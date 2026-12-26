"""Unit tests for multilingual 'Mama' wake-word gate."""

from __future__ import annotations

from backend.tools.wake_word import extract_wake_command


def test_wake_word_english_and_variants() -> None:
    assert extract_wake_command("Mama, what time is it?") == (True, "what time is it?")
    assert extract_wake_command("Hey Mama open Chrome") == (True, "open Chrome")
    assert extract_wake_command("OK maama, mute") == (True, "mute")
    assert extract_wake_command("Hey Momma, open Chrome") == (True, "open Chrome")
    assert extract_wake_command("Momma") == (True, "")
    assert extract_wake_command("Mama") == (True, "")
    assert extract_wake_command("Hey Mama!") == (True, "")
    assert extract_wake_command("Mapa!") == (True, "")
    assert extract_wake_command("Hey there Mama") == (True, "")


def test_wake_word_hindi_marathi_telugu() -> None:
    assert extract_wake_command("मामा समय क्या हुआ?") == (True, "समय क्या हुआ?")
    assert extract_wake_command("हे मामा क्रोम खोलो") == (True, "क्रोम खोलो")
    assert extract_wake_command("మామా టైమ్ ఎంత?") == (True, "టైమ్ ఎంత?")
    assert extract_wake_command("మామా") == (True, "")


def test_background_chatter_ignored_outside_followup() -> None:
    assert extract_wake_command("let's grab coffee after the meeting") == (False, "")
    assert extract_wake_command("did you send the email yet?") == (False, "")
    # Repeated-syllable hallucinations & non-word prefixes MUST NOT activate Mama
    assert extract_wake_command("మామామామా.") == (False, "")
    assert extract_wake_command("మామామా.") == (False, "")
    assert extract_wake_command("mama mama mama") == (False, "")
    assert extract_wake_command("mamacita hello") == (False, "")
    assert extract_wake_command("Mama, mama mama") == (False, "")
    # Inside 10s follow-up window, no need to repeat "Mama"
    assert extract_wake_command("and check my battery", in_follow_up_window=True) == (
        True,
        "and check my battery",
    )


def test_whisper_hallucination_guard() -> None:
    from backend.main import _is_whisper_hallucination

    assert _is_whisper_hallucination("Windows voice assistant commands.", -0.2) is True
    assert _is_whisper_hallucination("hello there", -1.45) is True
    assert _is_whisper_hallucination("who created you", -0.95, no_speech_prob=0.1, language="en") is False
    assert _is_whisper_hallucination("hello there", -0.3, no_speech_prob=0.75) is True
    assert _is_whisper_hallucination("안녕", -0.2, language="ko") is True
    assert _is_whisper_hallucination("Mama, check battery", -0.2, no_speech_prob=0.1, language="en") is False


def test_hybrid_wake_whisper_fallback_gate(tmp_path) -> None:
    import asyncio
    import numpy as np
    from unittest.mock import AsyncMock, MagicMock

    import backend.main as main_mod
    from backend.audio.listener import TranscriptResult
    from backend.memory.store import AppStore

    ctx = main_mod.RuntimeContext()
    ctx.store = AppStore(tmp_path / "wake_test.sqlite")
    ctx.store.update_preferences({"wake_word_enabled": True, "onboarding_completed": True})
    ctx.compute_setup_gate = lambda: {"complete": True}  # type: ignore[method-assign]
    ctx._follow_up_until_monotonic = 0.0
    ctx._last_whisper_wake_monotonic = 0.0
    ctx.wake_engine = MagicMock()
    ctx.wake_engine.status = {"loaded": True}
    ctx.transcriber = MagicMock()
    ctx.transcriber.transcribe = AsyncMock(
        return_value=TranscriptResult(
            text="Mama",
            language="en",
            duration_ms=120,
            beam_size_used=1,
            avg_logprob=-0.4,
            no_speech_prob=0.05,
        )
    )
    ctx.hub.set_state = AsyncMock()  # type: ignore[method-assign]

    async def _run() -> None:
        # 1) Long TV/YouTube monologue (> 3.6s) -> skipped, Whisper NOT called
        long_tv = np.full(16000 * 5, 0.08, dtype=np.float32)
        await ctx.handle_spoken_utterance(long_tv)
        assert ctx.transcriber.transcribe.call_count == 0

        # 2) Quiet distant noise (rms < 0.012) -> skipped, Whisper NOT called
        quiet = np.full(16000 * 1, 0.004, dtype=np.float32)
        await ctx.handle_spoken_utterance(quiet)
        assert ctx.transcriber.transcribe.call_count == 0

        # 3) Short near-field "Mama" (1.0s, rms=0.08) -> passes gate, wakes Mama!
        with_chime = main_mod.play_wake_chime
        main_mod.play_wake_chime = lambda: None  # type: ignore[assignment]
        try:
            near = np.full(16000 * 1, 0.08, dtype=np.float32)
            await ctx.handle_spoken_utterance(near)
        finally:
            main_mod.play_wake_chime = with_chime  # type: ignore[assignment]
        assert ctx.transcriber.transcribe.call_count == 1
        assert ctx._follow_up_until_monotonic > 0.0

    asyncio.run(_run())
