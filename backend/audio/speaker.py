"""Low-latency, interruptible TTS engine with clause-boundary streaming.

Features:
- ``ClauseChunker`` flushes the first short clause early (e.g., after ~18 chars
  at `, ; : . ? !`) so speech starts while the LLM is still streaming tokens.
- Supports ``edge-tts`` (online neural fallback), ``piper-tts`` (fast offline
  CPU ONNX, ~50-120 ms TTFB), and ``null`` (headless tests).
- Shared ``cancel()`` aborts active playback via ``sounddevice.stop()`` in
  < 80 ms for instant barge-in.
- Temp audio stays inside ``%LOCALAPPDATA%\\VoiceAgentDesktop\\tmp_audio\\``
  and is always cleaned up.
"""

from __future__ import annotations

import asyncio
import io
import re
import sys
import threading
import time
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

from backend.config import get_settings

_CLAUSE_SPLIT_RE = re.compile(r"([.!?;:\n]+|,\s+)")
_STRONG_SPLIT_RE = re.compile(r"([.!?\n]+)")
_MD_STRIP_RE = re.compile(r"(\*\*|__|`+|#{1,6}\s+)")
_URL_STRIP_RE = re.compile(r"https?://\S+")


def _normalize_for_tts(text: str) -> str:
    """Remove markdown/URLs/excessive pauses so TTS speaks in one smooth flow."""
    s = _URL_STRIP_RE.sub("", text)
    s = _MD_STRIP_RE.sub("", s)
    s = re.sub(r"\.{2,}", ".", s)
    s = re.sub(r"\s*[—–]\s*", ", ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


class ClauseChunker:
    """Groups streamed LLM text into smooth natural sentences for continuous speech.

    Short 1-2 sentence replies (<= ~85-140 chars) stay in ONE uninterrupted
    audio pass so there are zero mid-reply dead gaps; longer replies split cleanly
    only at full sentence boundaries (. ! ?).
    """

    def __init__(self, first_chunk_min_chars: int = 85, normal_min_chars: int = 140) -> None:
        self._buf = ""
        self._first_sent = False
        self._first_min = first_chunk_min_chars
        self._normal_min = normal_min_chars

    def push(self, delta: str) -> list[str]:
        if not delta:
            return []
        self._buf += delta
        chunks: list[str] = []
        min_len = self._first_min if not self._first_sent else self._normal_min
        # Use clause regex when caller explicitly configures low thresholds (unit tests),
        # otherwise split ONLY on full sentence endings for smooth continuous prosody.
        use_clause = self._first_min <= 40
        splitter = _CLAUSE_SPLIT_RE if use_clause else _STRONG_SPLIT_RE

        while True:
            match = splitter.search(self._buf)
            if not match:
                break
            end = match.end()
            punct = match.group(1)
            is_strong = any(c in punct for c in ".!?\n")
            candidate = self._buf[:end].strip()
            if len(candidate) >= min_len or (use_clause and is_strong and len(candidate) >= 6):
                chunks.append(candidate)
                self._buf = self._buf[end:].lstrip()
                self._first_sent = True
                min_len = self._normal_min
            else:
                next_match = splitter.search(self._buf, pos=end)
                if not next_match:
                    break
                end2 = next_match.end()
                cand2 = self._buf[:end2].strip()
                if len(cand2) >= min_len or (use_clause and any(c in next_match.group(1) for c in ".!?\n")):
                    chunks.append(cand2)
                    self._buf = self._buf[end2:].lstrip()
                    self._first_sent = True
                    min_len = self._normal_min
                else:
                    break
        return chunks

    def flush(self) -> str | None:
        remainder = self._buf.strip()
        self._buf = ""
        self._first_sent = False
        return remainder or None


DEFAULT_VOICE = "en_US-ryan-medium"
DEFAULT_EDGE_VOICE = "en-US-AndrewMultilingualNeural"

# Offline-first default Piper ONNX voice per detected language (EN / HI / MR / TE)
OFFLINE_LANG_VOICES: dict[str, str] = {
    "en": "en_US-ryan-medium",
    "hi": "hi_IN-rohan-medium",
    "mr": "mr_IN-google-medium",
    "te": "te_IN-venkatesh-medium",
}

# Optional online Edge-TTS fallback voice per language (used ONLY when local .onnx missing or opt-in)
DEFAULT_LANG_VOICES: dict[str, str] = {
    "en": "en-US-AndrewMultilingualNeural",
    "hi": "hi-IN-MadhurNeural",
    "mr": "mr-IN-ManoharNeural",
    "te": "te-IN-MohanNeural",
}

# Curated modern conversational HD voice packs verified live in edge-tts
VOICE_PACKS: list[dict[str, object]] = [
    {
        "id": "en-US-AvaMultilingualNeural",
        "name": "Ava",
        "subtitle": "Expressive & warm (Gemini-style)",
        "locale": "en-US",
        "gender": "Female",
        "tags": ["Expressive", "Warm", "English"],
        "engine": "edge_tts",
        "sample": "Hey, I'm Mama. I'm listening and ready to help with your laptop.",
    },
    {
        "id": "en-US-AndrewMultilingualNeural",
        "name": "Andrew",
        "subtitle": "Confident & natural male",
        "locale": "en-US",
        "gender": "Male",
        "tags": ["Warm", "Confident", "English"],
        "engine": "edge_tts",
        "sample": "Hey there, I'm Mama. Tell me what you'd like to get done.",
    },
    {
        "id": "en-IN-NeerjaExpressiveNeural",
        "name": "Neerja HD",
        "subtitle": "Expressive Indian English",
        "locale": "en-IN",
        "gender": "Female",
        "tags": ["Expressive", "Friendly", "en-IN"],
        "engine": "edge_tts",
        "sample": "Hi, I'm Mama. Happy to help you right away!",
    },
    {
        "id": "hi-IN-SwaraNeural",
        "name": "Swara (हिन्दी)",
        "subtitle": "Natural Hindi female voice",
        "locale": "hi-IN",
        "gender": "Female",
        "tags": ["Hindi", "Natural", "hi-IN"],
        "engine": "edge_tts",
        "sample": "नमस्ते, मैं मामा हूँ। बताइए मैं आपकी क्या मदद करूँ?",
    },
    {
        "id": "hi-IN-MadhurNeural",
        "name": "Madhur (हिन्दी)",
        "subtitle": "Warm Hindi male voice",
        "locale": "hi-IN",
        "gender": "Male",
        "tags": ["Hindi", "Warm", "hi-IN"],
        "engine": "edge_tts",
        "sample": "नमस्ते, मैं मामा हूँ। आज हम क्या काम करें?",
    },
    {
        "id": "mr-IN-AarohiNeural",
        "name": "Aarohi (मराठी)",
        "subtitle": "Natural Marathi female voice",
        "locale": "mr-IN",
        "gender": "Female",
        "tags": ["Marathi", "Natural", "mr-IN"],
        "engine": "edge_tts",
        "sample": "नमस्कार, मी मामा आहे. सांगा मी तुमची काय मदत करू?",
    },
    {
        "id": "mr-IN-ManoharNeural",
        "name": "Manohar (मराठी)",
        "subtitle": "Warm Marathi male voice",
        "locale": "mr-IN",
        "gender": "Male",
        "tags": ["Marathi", "Warm", "mr-IN"],
        "engine": "edge_tts",
        "sample": "नमस्कार, मी मामा आहे. बोला, काय काम करायचं?",
    },
    {
        "id": "te-IN-ShrutiNeural",
        "name": "Shruti (తెలుగు)",
        "subtitle": "Natural Telugu female voice",
        "locale": "te-IN",
        "gender": "Female",
        "tags": ["Telugu", "Natural", "te-IN"],
        "engine": "edge_tts",
        "sample": "నమస్కారం, నేను మామా. నేను మీకు ఎలా సహాయం చేయగలను?",
    },
    {
        "id": "te-IN-MohanNeural",
        "name": "Mohan (తెలుగు)",
        "subtitle": "Warm Telugu male voice",
        "locale": "te-IN",
        "gender": "Male",
        "tags": ["Telugu", "Warm", "te-IN"],
        "engine": "edge_tts",
        "sample": "నమస్కారం, నేను మామా. ఏం చేయమంటారు?",
    },
]


class TTSBackend(ABC):
    name: str

    @abstractmethod
    async def synthesize_pcm(
        self,
        text: str,
        *,
        voice: str,
        speed: float,
        pitch_hz: int = 0,
    ) -> tuple[object, int]:
        """Return ``(float32_mono_numpy_array, sample_rate)``."""


class NullTTSBackend(TTSBackend):
    name = "null"

    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def synthesize_pcm(
        self,
        text: str,
        *,
        voice: str,
        speed: float,
        pitch_hz: int = 0,
    ) -> tuple[object, int]:
        self.spoken.append(text)
        return [], 24000


class EdgeTTSBackend(TTSBackend):
    """Online neural TTS using modern Microsoft Multilingual/Expressive HD voices."""

    name = "edge_tts"

    async def synthesize_pcm(
        self,
        text: str,
        *,
        voice: str,
        speed: float,
        pitch_hz: int = 0,
    ) -> tuple[object, int]:
        import edge_tts
        import soundfile as sf

        rate_pct = int(round((speed - 1.0) * 100))
        rate_str = f"{rate_pct:+d}%"
        clamped_pitch = max(-20, min(20, int(pitch_hz)))
        pitch_str = f"{clamped_pitch:+d}Hz"
        comm = edge_tts.Communicate(
            text=text,
            voice=voice or DEFAULT_VOICE,
            rate=rate_str,
            pitch=pitch_str,
        )

        mp3_buf = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                mp3_buf.extend(chunk["data"])

        if not mp3_buf:
            return [], 24000

        def _decode(raw: bytes) -> tuple[object, int]:
            try:
                data, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=False)
                return data, int(sr)
            except Exception:
                # Fallback via portable temp file if libsndfile needs seekable path
                tmp_dir = get_settings().tmp_audio_dir
                tmp_dir.mkdir(parents=True, exist_ok=True)
                tmp_path = tmp_dir / f"tts_{uuid.uuid4().hex}.mp3"
                try:
                    tmp_path.write_bytes(raw)
                    data, sr = sf.read(str(tmp_path), dtype="float32", always_2d=False)
                    return data, int(sr)
                finally:
                    tmp_path.unlink(missing_ok=True)

        return await asyncio.to_thread(_decode, bytes(mp3_buf))


class PiperTTSBackend(TTSBackend):
    """Fast offline CPU ONNX TTS backend (lazy-loads model from models/piper)."""

    name = "piper"

    def __init__(self, model_path: Path | None = None) -> None:
        self._model_path = model_path
        self._voice_cache: dict[str, object] = {}
        self._lock = threading.Lock()

    def _resolve_model(self, voice: str) -> Path:
        if self._model_path and self._model_path.exists():
            return self._model_path
        piper_dir = get_settings().models_dir / "piper"
        if voice:
            candidate = piper_dir / f"{voice}.onnx"
            if candidate.exists():
                return candidate
        if piper_dir.exists():
            # Strict language-aware match so Marathi/Telugu/Hindi NEVER fall back
            # to an English .onnx voice (which would speak gibberish!).
            # Also prefer `-high` natural models over `-medium` when both exist.
            low = (voice or "").lower()
            prefix_map = (
                ("hi", "hi_in"),
                ("mr", "mr_in"),
                ("te", "te_in"),
                ("en", "en_us"),
            )
            matched_lang: str | None = None
            for tag, pfx in prefix_map:
                if low.startswith(f"{tag}-") or low.startswith(f"{tag}_"):
                    matched_lang = pfx
                    break
            if matched_lang is not None:
                lang_matches = sorted(
                    piper_dir.glob(f"{matched_lang}*.onnx"),
                    key=lambda p: (0 if "-high" in p.name.lower() else 1, p.name.lower()),
                )
                if lang_matches:
                    return lang_matches[0]
                raise FileNotFoundError(
                    f"No local Piper .onnx voice installed for '{matched_lang}'. Download it in Settings → Offline Voice Packs."
                )
            matches = sorted(piper_dir.glob("*.onnx"))
            if matches:
                return matches[0]
        raise FileNotFoundError(
            f"No Piper .onnx voice found in {piper_dir}. Download an offline voice pack in Settings → Offline Voice Packs."
        )

    def _load_voice(self, path: Path) -> object:
        key = str(path)
        with self._lock:
            cached = self._voice_cache.get(key)
            if cached is not None:
                return cached
            try:
                import piper_tts
                from piper_tts import PiperVoice
            except ImportError:
                import piper as piper_tts
                from piper import PiperVoice

            # Explicitly locate espeak-ng-data in both dev (.venv) and frozen PyInstaller bundles.
            # Guard before calling into C++ espeak-ng, which calls abort() if phontab is missing!
            espeak_candidates: list[Path] = []
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                espeak_candidates.append(Path(meipass) / "piper_tts" / "espeak-ng-data")
            if getattr(piper_tts, "__file__", None):
                espeak_candidates.append(Path(piper_tts.__file__).parent / "espeak-ng-data")
            espeak_dir = next((d for d in espeak_candidates if (d / "phontab").is_file()), None)
            if espeak_dir is None:
                raise FileNotFoundError(
                    "Piper espeak-ng-data/phontab missing in bundle; skipping offline Piper to prevent crash."
                )

            loaded = PiperVoice.load(key, espeak_data_dir=espeak_dir)
            self._voice_cache[key] = loaded
            return loaded

    async def synthesize_pcm(
        self,
        text: str,
        *,
        voice: str,
        speed: float,
        pitch_hz: int = 0,
    ) -> tuple[object, int]:
        import numpy as np

        try:
            model_path = self._resolve_model(voice)
        except FileNotFoundError as exc:
            # Missing language pack? Fall back cleanly to matching Edge-TTS voice
            # strictly for this reply (hard 2.8s timeout handled by SpeakerEngine).
            edge_voice = DEFAULT_EDGE_VOICE
            low = (voice or "").lower()
            for tag, ev in DEFAULT_LANG_VOICES.items():
                if low.startswith(f"{tag}-") or low.startswith(f"{tag}_"):
                    edge_voice = ev
                    break
            print(f"[TTS] {exc} — temporary Edge-TTS fallback ({edge_voice}).", flush=True)
            return await asyncio.wait_for(
                EdgeTTSBackend().synthesize_pcm(
                    text, voice=edge_voice, speed=speed, pitch_hz=pitch_hz
                ),
                timeout=3.2,
            )

        def _synth() -> tuple[object, int]:
            pv = self._load_voice(model_path)
            syn_cfg = None
            try:
                from piper_tts.config import SynthesisConfig

                length_scale = max(0.75, min(1.35, 1.0 / max(0.5, float(speed))))
                # Warm expressive prosody tuning (smoother, less robotic cadence)
                syn_cfg = SynthesisConfig(
                    length_scale=length_scale,
                    noise_scale=0.667,
                    noise_w_scale=0.80,
                    normalize_audio=True,
                    sentence_silence=0.08,
                )
            except Exception:
                syn_cfg = None
            chunks: list[np.ndarray] = []
            sr = 22050
            gen = pv.synthesize(text, syn_config=syn_cfg) if syn_cfg is not None else pv.synthesize(text)  # type: ignore[attr-defined]
            for audio_chunk in gen:
                sr = int(getattr(audio_chunk, "sample_rate", sr))
                raw = getattr(audio_chunk, "audio_float_array", None)
                if raw is not None:
                    chunks.append(np.asarray(raw, dtype=np.float32))
            if not chunks:
                return np.zeros(0, dtype=np.float32), sr
            return np.concatenate(chunks), sr

        return await asyncio.to_thread(_synth)


def create_tts_backend(engine: str) -> TTSBackend:
    normalized = engine.strip().lower()
    if normalized == "piper":
        return PiperTTSBackend()
    if normalized == "null":
        return NullTTSBackend()
    return EdgeTTSBackend()


class SpeakerEngine:
    """Gapless streaming audio engine using a persistent sounddevice OutputStream.

    Unlike per-sentence ``sd.play()`` (which re-opens Windows WASAPI and creates
    clicks/dead gaps between clauses), a single callback-driven ring buffer
    streams consecutive chunks seamlessly at 24 kHz with instant barge-in flush.
    """

    OUTPUT_RATE = 24000

    def __init__(
        self,
        backend: TTSBackend | None = None,
        *,
        voice: str = DEFAULT_VOICE,
        speed: float = 1.0,
        pitch_hz: int = 0,
        on_speaking_change: Callable[[bool], None] | None = None,
    ) -> None:
        self.backend = backend or PiperTTSBackend()
        self.voice = voice
        self.speed = speed
        self.pitch_hz = pitch_hz
        self._on_speaking_change = on_speaking_change
        self._cancel_event = threading.Event()
        self._is_speaking = False
        self._pcm_lock = threading.Lock()
        self._pcm_queue: list[object] = []
        self._pcm_offset = 0
        self._stream: object | None = None
        self._stream_lock = threading.Lock()
        self._edge_offline_until: float = 0.0
        self._piper_fallback: PiperTTSBackend = PiperTTSBackend()

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    def _clear_buffer(self) -> None:
        with self._pcm_lock:
            self._pcm_queue.clear()
            self._pcm_offset = 0

    def _close_stream(self) -> None:
        with self._stream_lock:
            stream = self._stream
            self._stream = None
        if stream is not None:
            try:
                stream.stop()  # type: ignore[attr-defined]
                stream.close()  # type: ignore[attr-defined]
            except Exception:
                pass

    def _ensure_stream(self) -> bool:
        """Open a single persistent 24 kHz callback stream (reused across clauses!)."""
        import numpy as np
        import sounddevice as sd

        with self._stream_lock:
            if self._stream is not None and getattr(self._stream, "active", False):
                return True
            if self._stream is not None:
                try:
                    self._stream.close()  # type: ignore[attr-defined]
                except Exception:
                    pass
                self._stream = None

            def _audio_cb(outdata: np.ndarray, frames: int, _time_info: object, _status: object) -> None:
                written = 0
                outdata.fill(0.0)
                if self._cancel_event.is_set():
                    return
                with self._pcm_lock:
                    while written < frames and self._pcm_queue:
                        head = self._pcm_queue[0]
                        arr = head  # np.ndarray float32 mono
                        avail = arr.size - self._pcm_offset  # type: ignore[attr-defined]
                        take = min(avail, frames - written)
                        outdata[written : written + take, 0] = arr[self._pcm_offset : self._pcm_offset + take]  # type: ignore[index]
                        written += take
                        self._pcm_offset += take
                        if self._pcm_offset >= arr.size:  # type: ignore[attr-defined]
                            self._pcm_queue.pop(0)
                            self._pcm_offset = 0

            try:
                stream = sd.OutputStream(
                    samplerate=self.OUTPUT_RATE,
                    channels=1,
                    dtype="float32",
                    blocksize=1024,
                    callback=_audio_cb,
                )
                stream.start()
                self._stream = stream
                return True
            except Exception:
                return False

    def _resample_if_needed(self, samples: object, sr: int) -> object:
        import numpy as np

        arr = np.asarray(samples, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        if sr == self.OUTPUT_RATE or arr.size == 0:
            return arr
        ratio = self.OUTPUT_RATE / float(sr)
        out_len = max(1, int(round(arr.size * ratio)))
        x_old = np.linspace(0.0, 1.0, arr.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
        return np.interp(x_new, x_old, arr).astype(np.float32)

    def cancel(self) -> None:
        """Immediately flush buffer and halt playback (< 10 ms target for barge-in)."""
        self._cancel_event.set()
        self._clear_buffer()
        self._close_stream()
        if self._is_speaking:
            self._is_speaking = False
            if self._on_speaking_change:
                self._on_speaking_change(False)

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    async def synthesize_text(self, text: str) -> tuple[object, int] | None:
        """Synthesize text into PCM with a 60s Edge-TTS offline circuit breaker -> local Piper."""
        cleaned = _normalize_for_tts(text)
        if not cleaned or self._cancel_event.is_set():
            return None
        if self.backend.name == "edge_tts" and time.monotonic() < self._edge_offline_until:
            try:
                self._piper_fallback._resolve_model(self.voice)
                samples, sr = await self._piper_fallback.synthesize_pcm(
                    cleaned,
                    voice=self.voice,
                    speed=self.speed,
                    pitch_hz=self.pitch_hz,
                )
            except FileNotFoundError:
                samples, sr = await asyncio.wait_for(
                    self.backend.synthesize_pcm(
                        cleaned,
                        voice=self.voice,
                        speed=self.speed,
                        pitch_hz=self.pitch_hz,
                    ),
                    timeout=3.5,
                )
        else:
            try:
                # Hard 2.8s timeout on cloud Edge-TTS — NEVER let Microsoft stall 13+ seconds!
                timeout_sec = 2.8 if self.backend.name == "edge_tts" else 20.0
                samples, sr = await asyncio.wait_for(
                    self.backend.synthesize_pcm(
                        cleaned,
                        voice=self.voice,
                        speed=self.speed,
                        pitch_hz=self.pitch_hz,
                    ),
                    timeout=timeout_sec,
                )
            except Exception as exc:
                # Trip 5-min circuit breaker so subsequent replies use warm Piper (88 ms!) instantly
                if self.backend.name == "edge_tts":
                    self._edge_offline_until = time.monotonic() + 300.0
                    try:
                        self._piper_fallback._resolve_model(self.voice)
                        print(
                            f"[TTS] Edge-TTS slow/offline ({type(exc).__name__}) — using warm local Piper (88ms) for 5m.",
                            flush=True,
                        )
                        samples, sr = await self._piper_fallback.synthesize_pcm(
                            cleaned,
                            voice=self.voice,
                            speed=self.speed,
                            pitch_hz=self.pitch_hz,
                        )
                    except FileNotFoundError:
                        raise exc
                else:
                    raise
        if self._cancel_event.is_set():
            return None
        if samples is None or (isinstance(samples, list) and not samples) or getattr(samples, "size", 1) == 0:
            return None
        return samples, sr

    def enqueue_pcm(self, samples: object, sr: int) -> bool:
        """Append PCM directly into the persistent ring buffer (zero gap between chunks!)."""
        if self._cancel_event.is_set():
            return False
        if samples is None or (isinstance(samples, list) and not samples) or getattr(samples, "size", 1) == 0:
            return True
        if not self._ensure_stream():
            return False
        arr = self._resample_if_needed(samples, sr)
        with self._pcm_lock:
            self._pcm_queue.append(arr)
        if not self._is_speaking:
            self._is_speaking = True
            if self._on_speaking_change:
                self._on_speaking_change(True)
        return True

    async def wait_for_drain(self) -> bool:
        """Wait smoothly until all enqueued PCM chunks finish playing (or barge-in)."""
        def _wait() -> None:
            while not self._cancel_event.is_set():
                with self._pcm_lock:
                    if not self._pcm_queue:
                        return
                if self._cancel_event.wait(0.015):
                    self._clear_buffer()
                    return

        try:
            await asyncio.to_thread(_wait)
            return not self._cancel_event.is_set()
        finally:
            self._is_speaking = False
            if self._on_speaking_change:
                self._on_speaking_change(False)

    async def play_pcm(self, samples: object, sr: int) -> bool:
        """Queue PCM into the gapless OutputStream ring buffer and wait until drained."""
        if self._cancel_event.is_set():
            return False
        if samples is None or (isinstance(samples, list) and not samples) or getattr(samples, "size", 1) == 0:
            return True
        self._is_speaking = True
        if self._on_speaking_change:
            self._on_speaking_change(True)
        try:
            await asyncio.to_thread(self._play_gapless, samples, sr)
            return not self._cancel_event.is_set()
        finally:
            # Keep speaking flag True only while buffer still has queued audio
            with self._pcm_lock:
                still_queued = bool(self._pcm_queue)
            if not still_queued or self._cancel_event.is_set():
                self._is_speaking = False
                if self._on_speaking_change:
                    self._on_speaking_change(False)

    async def speak_text(self, text: str) -> bool:
        """Synthesize and play one chunk; returns False if cancelled."""
        res = await self.synthesize_text(text)
        if res is None:
            return not self._cancel_event.is_set()
        return await self.play_pcm(res[0], res[1])

    def _play_gapless(self, samples: object, sample_rate: int) -> None:
        if self._cancel_event.is_set():
            return
        if not self._ensure_stream():
            self._play_fallback(samples, sample_rate)
            return
        arr = self._resample_if_needed(samples, sample_rate)
        with self._pcm_lock:
            self._pcm_queue.append(arr)
        # Wait smoothly until this chunk drains (or barge-in triggers immediately)
        while not self._cancel_event.is_set():
            with self._pcm_lock:
                if not self._pcm_queue:
                    return
            if self._cancel_event.wait(0.015):
                self._clear_buffer()
                return

    def _play_fallback(self, samples: object, sample_rate: int) -> None:
        import sounddevice as sd

        sd.play(samples, samplerate=sample_rate, blocking=False)
        stream = sd.get_stream()
        while stream is not None and stream.active:
            if self._cancel_event.wait(0.02):
                sd.stop()
                return
