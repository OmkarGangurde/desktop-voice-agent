"""FastAPI sidecar exposing REST ``/api/*`` & multi-client ``/ws/voice`` hub.

Low-latency architecture:
- Pre-warms secrets cache, SQLite WAL store, persistent HTTP client pool, and
  non-blocking hardware profile during FastAPI lifespan startup.
- Broadcasts live voice state, throttled RMS levels, token deltas, tool status,
  and confirmation cards to ALL connected clients simultaneously (keeping the
  main Dashboard and the frameless Dynamic Island overlay strictly in sync).
- Supports instant barge-in cancelling both LLM streaming and TTS playback.
"""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

try:
    from starlette.websockets import WebSocketDisconnected as _WSDisconnected
except ImportError:
    _WSDisconnected = WebSocketDisconnect  # type: ignore[misc,assignment]

from backend.audio.chime import play_wake_chime
from backend.audio.listener import VoiceListener, WhisperTranscriber, list_input_devices
from backend.audio.speaker import (
    DEFAULT_LANG_VOICES,
    DEFAULT_VOICE,
    OFFLINE_LANG_VOICES,
    VOICE_PACKS,
    ClauseChunker,
    SpeakerEngine,
    create_tts_backend,
)
from backend.audio.wakeword import OpenWakeWordEngine
from backend.audio.voice_match import (
    SENSITIVITY_THRESHOLDS,
    TARGET_SAMPLES as VM_TARGET_SAMPLES,
    build_profile_from_samples,
    extract_speaker_embedding,
    verify_voice_match,
)
from backend.config import get_settings
from backend.memory.analytics import compute_analytics_summary
from backend.memory.knowledge import retrieve_knowledge, seed_creator_memories
from backend.memory.store import (
    DEFAULT_PREFERENCES,
    AppStore,
    IslandPosition,
    RiskTier,
    RoutingMode,
    TtsEngine,
    get_store,
)
from backend.router.llm_router import HybridLLMRouter, create_shared_http_client, is_sensitive_prompt
from backend.system.bootstrap import (
    delete_piper_voice,
    ensure_ollama_running_bg,
    get_setup_status,
    pause_job,
    start_download_piper_job,
    start_download_whisper_job,
    start_install_ollama_job,
)
from backend.system.browser_bridge import get_browser_bridge, get_extension_dir
from backend.system.hardware import apply_dedicated_gpu_preference, detect_hardware_async
from backend.system.media_session import INACTIVE_MEDIA, get_current_media, list_media_sessions
from backend.system.phone_link import (
    control_phone_call,
    get_phone_status,
    make_notification,
    open_phone_link,
    place_call,
    send_sms,
)
from backend.system.phone_watcher import WindowsNotificationWatcher
from backend.system.secrets import ProviderId, SecretVault, get_vault, validate_provider
from backend.tools.assistant_state import register_assistant_state_tools
from backend.tools.desktop_agent import register_desktop_tools
from backend.tools.fast_intent import match_fast_intent, match_fast_intents
from backend.tools.files_dev import register_files_dev_tools
from backend.tools.registry import ToolRegistry
from backend.tools.screen_vision import register_vision_tools
from backend.tools.wake_word import extract_wake_command
from backend.tools.web_search import (
    register_web_tools,
    search_web_cascade_async,
    should_perform_web_search,
)
from backend.tools.windows_os import register_windows_tools

VoiceState = Literal[
    "idle",
    "listening",
    "thinking",
    "tool_running",
    "awaiting_confirmation",
    "speaking",
    "degraded",
    "error",
]

SYSTEM_PROMPT = (
    "You are Mama, a calm, professional Windows desktop AI assistant with live internet access. "
    "NEVER roleplay as a relative, parent, or uncle — NEVER call the user 'Beta', 'Child', 'Son', 'Dear', or 'Bhai'. "
    "You understand and reply fluently in English, Hindi (हिन्दी), Marathi (मराठी), and Telugu (తెలుగు). "
    "LANGUAGE LOCK: If the user's latest message is written in English (Latin alphabet), reply ONLY in plain natural English — "
    "NEVER switch to Hindi, Hinglish, or Romanized Hindi unless explicitly asked. Ignore earlier message languages if different. "
    "STRICT CONCISENESS RULE: answer ONLY what was asked in 1-2 short direct sentences. Zero filler, zero apologies, zero extra clutter. "
    "When a task requires live info or Windows actions, autonomously plan and chain tools until complete, then report only the result."
)

_WAKE_ACK_BY_LANG: dict[str, str] = {
    "en": "Yes, I'm listening.",
    "hi": "हाँ, बोलिए।",
    "mr": "हो, सांगा.",
    "te": "చెప్పండి, వింటున్నాను.",
}

_TOOL_CATEGORY_RULES: tuple[tuple[str, str], ...] = (
    (r"\b(open|launch|start|app|chrome|vscode|notepad|spotify|battery|ram|cpu|status)\b|खोल|उघड|తెరువు", "apps"),
    (r"\b(volume|mute|unmute|louder|quieter|play|pause|resume|stop|next|previous|skip|rewind|forward|seek|fullscreen|music|song|track|video|spotify|vlc)\b|आवाज|वॉल्यूम|వాల్యూమ్|आगे|पीछे|पुढे|मागे|ముందుకు|వెనక్కి", "volume_media"),
    (r"\b(window|minimize|maximize|snap|focus|bright|brightness|desktop|wifi|wi-fi|bluetooth|display|night\s*light|settings?)\b|ब्राइटनेस|బ్రైట్", "windows"),
    (r"\b(remember|recall|memory|note|notes|todo|to-do|task|remind|reminder)\b|याद|लक्षात|గుర్తు|नोट|नोंद|రిమైండర్", "assistant"),
    (r"\b(clipboard|copy|copied|paste)\b", "clipboard"),
    (r"\b(file|folder|download|downloads|organize|sort|find|locate|read)\b", "files"),
    (r"\b(project|vscode|repo|git)\b", "dev"),
    (r"\b(screenshot|screen)\b", "screen_vision"),
    (r"\b(powershell|command|script|terminal|kill|process)\b", "powershell"),
    (r"\b(lock|sleep|restart|shutdown)\b", "system_power"),
    (r"\b(website|url|link|browse|fetch|youtube|gmail|github|chatgpt|whatsapp|netflix|reddit|linkedin|instagram|amazon|flipkart|on\s+chrome|in\s+chrome|on\s+edge|in\s+browser)\b|यूट्यूब|యూట్యూబ్", "web"),
)


def _select_relevant_tools(tools: ToolRegistry, text: str) -> list[dict[str, Any]]:
    """Attach only matching tool category schemas so 3B local models stay razor-sharp."""
    import re

    matched_cats: set[str] = set()
    for pat, cat in _TOOL_CATEGORY_RULES:
        if re.search(pat, text, re.IGNORECASE):
            matched_cats.add(cat)
    if not matched_cats:
        return []
    return [
        t
        for t in tools.to_openai_tools()
        if (td := tools.get(t["function"]["name"])) is not None and td.category in matched_cats
    ]


_TOOL_LABELS: dict[str, str] = {
    "web_search": "Searching web…",
    "fetch_webpage": "Reading webpage…",
    "open_url": "Opening URL…",
    "list_open_windows": "Checking open windows…",
    "manage_window": "Managing window…",
    "set_brightness": "Adjusting brightness…",
    "media_control": "Controlling media…",
    "set_app_volume": "Adjusting app volume…",
    "list_media_sessions": "Checking active players…",
    "adjust_volume": "Adjusting volume…",
    "adjust_brightness": "Adjusting brightness…",
    "virtual_desktop": "Switching desktop…",
    "open_system_setting": "Opening Settings…",
    "find_files": "Searching files…",
    "list_recent_downloads": "Checking Downloads…",
    "read_text_file": "Reading file…",
    "organize_downloads": "Organizing Downloads…",
    "open_project": "Opening project…",
    "git_status": "Checking git status…",
    "remember_fact": "Saving memory…",
    "recall_facts": "Checking memory…",
    "save_note": "Saving note…",
    "list_notes": "Reading notes…",
    "set_reminder": "Setting reminder…",
    "list_reminders": "Checking reminders…",
    "delete_reminder": "Deleting reminder…",
    "add_todo": "Adding to-do…",
    "list_todos": "Checking to-dos…",
    "complete_todo": "Updating to-do…",
    "read_clipboard": "Reading clipboard…",
    "write_clipboard": "Copying to clipboard…",
}

# Common Whisper hallucinations on quiet room noise / clicks / prompt leakage
_WHISPER_NOISE_PHRASES = frozenset(
    {
        "",
        ".",
        "...",
        "you",
        "thank you",
        "thank you.",
        "thanks for watching.",
        "bye.",
        "windows voice assistant commands.",
        "windows voice assistant commands",
    }
)
_NOISE_TOKENS = frozenset({"you", "you.", "you,", "thank", "thanks", "uh", "um", "hm", "hmm"})
_ALLOWED_AUTO_LANGS = frozenset({"en", "hi", "mr", "te"})


def _has_foreign_garbage_script(text: str) -> bool:
    """Reject mixed CJK/Hangul/Thai/Cyrillic Whisper hallucinations on room noise."""
    for ch in text:
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF  # CJK
            or 0x3040 <= code <= 0x30FF  # Japanese Kana
            or 0xAC00 <= code <= 0xD7AF  # Korean Hangul
            or 0x0E00 <= code <= 0x0E7F  # Thai
            or 0x0400 <= code <= 0x04FF  # Cyrillic
            or 0x0600 <= code <= 0x06FF  # Arabic
        ):
            return True
    return False


def _is_whisper_hallucination(
    text: str,
    avg_logprob: float,
    *,
    no_speech_prob: float = 0.0,
    language: str | None = None,
) -> bool:
    norm = text.strip().lower()
    if norm in _WHISPER_NOISE_PHRASES:
        return True
    if no_speech_prob >= 0.62:
        return True
    # Laptop mics on Indian-English speech routinely score avg_logprob between -0.75 and -1.25;
    # keep -1.32 cutoff so real follow-up commands aren't silently dropped!
    if avg_logprob < -1.32:
        return True
    if language and language not in _ALLOWED_AUTO_LANGS:
        return True
    if _has_foreign_garbage_script(text):
        return True
    words = [w.strip(".,!?") for w in norm.split() if w.strip(".,!?")]
    if not words:
        return True
    if all(w in _NOISE_TOKENS for w in words):
        return True
    return False


# ---------------------------------------------------------------------------
# WebSocket Multi-Client Hub (Dashboard + Dynamic Island synced in lockstep)
# ---------------------------------------------------------------------------
class ConnectionHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self.state: VoiceState = "idle"
        self.active_provider: str | None = None
        self.last_status_message: str | None = None

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)
        # Immediately hydrate new window with current state
        await ws.send_json(
            {
                "type": "state_change",
                "state": self.state,
                "provider": self.active_provider,
                "message": self.last_status_message,
            }
        )

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    def has_clients(self) -> bool:
        return bool(self._clients)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._clients)
        if not targets:
            return
        message = json.dumps(payload)

        async def _send_one(ws: WebSocket) -> WebSocket | None:
            try:
                await asyncio.wait_for(ws.send_text(message), timeout=0.5)
                return None
            except Exception:
                return ws

        results = await asyncio.gather(*(_send_one(ws) for ws in targets), return_exceptions=True)
        dead = [r for r in results if isinstance(r, WebSocket)]
        if dead:
            async with self._lock:
                for ws in dead:
                    self._clients.discard(ws)

    async def set_state(
        self,
        state: VoiceState,
        *,
        provider: str | None = None,
        message: str | None = None,
    ) -> None:
        self.state = state
        if provider is not None:
            self.active_provider = provider
        self.last_status_message = message
        await self.broadcast(
            {
                "type": "state_change",
                "state": state,
                "provider": self.active_provider,
                "message": message,
            }
        )


# ---------------------------------------------------------------------------
# App State Container
# ---------------------------------------------------------------------------
class RuntimeContext:
    def __init__(self) -> None:
        self.started_at = time.monotonic()
        self.store: AppStore = get_store()
        self.vault: SecretVault = get_vault()
        self.http_client: httpx.AsyncClient = create_shared_http_client()
        self.router: HybridLLMRouter = HybridLLMRouter(vault=self.vault, client=self.http_client)
        self.tools: ToolRegistry = ToolRegistry(store=self.store)
        self.hub: ConnectionHub = ConnectionHub()
        self.speaker: SpeakerEngine = SpeakerEngine(
            backend=create_tts_backend(str(self.store.get_preference("tts_engine", "piper"))),
            voice=str(self.store.get_preference("tts_voice", DEFAULT_VOICE)),
            speed=float(self.store.get_preference("tts_speed", 1.0)),
            pitch_hz=int(self.store.get_preference("tts_pitch", 0)),
        )
        self.wake_engine: OpenWakeWordEngine = OpenWakeWordEngine()
        self._active_cancel: asyncio.Event | None = None
        self._active_task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.listener: VoiceListener = VoiceListener(
            on_audio_level=self._on_audio_level_threadsafe,
            on_speech_start=self._on_speech_start_threadsafe,
            on_utterance=self._on_utterance_threadsafe,
            on_barge_in=self._on_barge_in_threadsafe,
            on_wake_word=self._on_wake_word_threadsafe,
            wake_engine=self.wake_engine,
            preferred_device_name=self.store.get_preference("input_device_name"),
            vad_silence_ms=int(self.store.get_preference("vad_silence_ms", 420)),
            rms_hz=get_settings().ws_audio_level_hz,
        )
        self.transcriber: WhisperTranscriber = WhisperTranscriber()
        self._mic_stream_active: bool = False
        self._hands_free_active: bool = False
        self._last_speaking_end_monotonic: float = 0.0
        self._follow_up_until_monotonic: float = 0.0
        self._last_whisper_wake_monotonic: float = 0.0
        self._busy_processing: bool = False
        self.speaker._on_speaking_change = self._on_speaking_change

        register_windows_tools(self.tools)
        register_vision_tools(self.tools)
        register_web_tools(self.tools)
        register_desktop_tools(self.tools)
        register_files_dev_tools(self.tools)
        register_assistant_state_tools(self.tools, store=self.store)
        seed_creator_memories(self.store)
        self._recent_narratives: list[str] = []
        self._narrative_fallback_idx: int = 0
        self._reminder_task: asyncio.Task[None] | None = None
        self._live_activity_task: asyncio.Task[None] | None = None
        self._last_media_dict: dict[str, Any] = INACTIVE_MEDIA.to_dict()
        self._last_system_audio: dict[str, Any] = {"volume_percent": 100, "muted": False}
        self._last_system_audio_sig: tuple[int, bool] | None = None
        self._selected_media_app: str | None = None
        self._last_reminder_key: str = ""
        self._phone_watcher: WindowsNotificationWatcher = WindowsNotificationWatcher()

    async def push_system_audio(self) -> None:
        """Broadcast live master speaker volume & mute state to Dynamic Island."""
        if not self.hub.has_clients():
            return
        from backend.tools.windows_os import get_system_audio_state

        st = await asyncio.to_thread(get_system_audio_state)
        sig = (int(st.get("volume_percent", 100)), bool(st.get("muted", False)))
        if sig != getattr(self, "_last_system_audio_sig", None):
            self._last_system_audio_sig = sig
            self._last_system_audio = {"volume_percent": sig[0], "muted": sig[1]}
            await self.hub.broadcast({"type": "system_audio", **self._last_system_audio})

    async def push_media_update(self) -> None:
        """Immediately push merged browser_ext + GSMTC + window media state to all UI windows."""
        if not self.hub.has_clients():
            return
        sessions = await list_media_sessions()
        primary = sessions[0] if sessions else INACTIVE_MEDIA.to_dict()
        m_dict = {
            **primary,
            "active": bool(sessions),
            "sessions": sessions[:8],
        }
        sig_cur = (
            m_dict.get("active"),
            m_dict.get("playing"),
            m_dict.get("title"),
            m_dict.get("app"),
            m_dict.get("muted"),
            len(sessions),
            int(float(m_dict.get("position_sec", 0)) // 2),
            [(s.get("title"), bool(s.get("muted")), bool(s.get("playing"))) for s in sessions[:8]],
        )
        sig_prev = getattr(self, "_last_media_sig", None)
        if sig_cur != sig_prev:
            self._last_media_sig = sig_cur
            self._last_media_dict = m_dict
            await self.hub.broadcast({"type": "media_state", **m_dict})

    async def run_live_activities_loop(self) -> None:
        """Broadcast universal Now Playing media (browser_ext + GSMTC + VLC/streaming tabs) & reminder countdown."""
        while True:
            try:
                if self.hub.has_clients():
                    await self.push_media_update()
                    await self.push_system_audio()

                    # Zero-setup Phone Link & WhatsApp live notifications -> Apple-style Dynamic Island
                    try:
                        new_notifs = await asyncio.to_thread(self._phone_watcher.poll_new)
                        for notif in new_notifs:
                            await self.hub.broadcast({"type": "phone_event", **notif.to_dict()})
                    except Exception:
                        pass

                    upcoming = [
                        r
                        for r in self.store.list_reminders(include_fired=False)
                        if 0 < (float(r.get("due_ts", 0)) - time.time()) <= 3600
                    ]
                    upcoming.sort(key=lambda r: float(r.get("due_ts", 0)))
                    nxt = upcoming[0] if upcoming else None
                    rem_key = f"{nxt['id']}:{int(nxt['due_ts'])}" if nxt else ""
                    if rem_key != self._last_reminder_key:
                        self._last_reminder_key = rem_key
                        await self.hub.broadcast(
                            {
                                "type": "reminder_countdown",
                                "active": bool(nxt),
                                "id": nxt["id"] if nxt else None,
                                "text": str(nxt.get("text", ""))[:60] if nxt else "",
                                "due_ts": float(nxt["due_ts"]) if nxt else 0,
                            }
                        )
            except asyncio.CancelledError:
                return
            except Exception as exc:
                print(f"[LiveActivity] loop error: {exc}")
            await asyncio.sleep(2.0)

    async def run_reminder_scheduler(self) -> None:
        """Background loop checking due reminders and speaking them aloud."""
        while True:
            try:
                due = self.store.pop_due_reminders()
                for rem in due:
                    text = str(rem.get("text", "")).strip()
                    lang = str(rem.get("language", "en"))
                    prefix = {"hi": "रिमाइंडर: ", "mr": "आठवण: ", "te": "గుర్తు చేస్తున్నాను: "}.get(lang, "Reminder: ")
                    spoken = f"{prefix}{text}"
                    await self.hub.broadcast({"type": "reminder_fired", "reminder": rem, "text": spoken})
                    await self.hub.set_state("speaking", message=spoken)
                    self._apply_voice_for_lang(lang)
                    try:
                        await self.speaker.speak_text(spoken)
                    except Exception as exc:
                        print(f"[TTS] reminder error: {exc}")
                    if self.hub.state == "speaking":
                        await self.hub.set_state("idle")
            except asyncio.CancelledError:
                return
            except Exception as exc:
                print(f"[Reminder] loop error: {exc}")
            await asyncio.sleep(5.0)

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def _on_speaking_change(self, speaking: bool) -> None:
        self.listener.set_assistant_speaking(speaking)
        if not speaking:
            self._last_speaking_end_monotonic = time.monotonic()

    def _on_audio_level_threadsafe(self, rms: float) -> None:
        # Only stream RMS bars while actively listening or speaking — zero idle UI spam!
        if self.hub.state not in ("listening", "speaking"):
            return
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(
            self.hub.broadcast({"type": "audio_level", "rms": round(rms, 3)}),
            loop,
        )

    def _on_speech_start_threadsafe(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if self.speaker.is_speaking or (time.monotonic() - self._last_speaking_end_monotonic) < 0.45:
            return
        if self._busy_processing or self.listener._enroll_active or time.monotonic() < self.listener._suppress_wake_until:
            return
        # Hey Siri / OK Google behavior: stay silently idle until 'Mama' is detected!
        prefs = self.store.get_preferences()
        wake_enabled = bool(prefs.get("wake_word_enabled", True))
        in_follow_up = time.monotonic() < self._follow_up_until_monotonic
        if wake_enabled and not in_follow_up:
            return
        asyncio.run_coroutine_threadsafe(
            self.hub.set_state("listening", message="Hearing you…"),
            loop,
        )

    def _on_utterance_threadsafe(self, audio: object) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        # Short post-TTS echo guard prevents laptop speakers from re-triggering Mama
        if self.speaker.is_speaking or (time.monotonic() - self._last_speaking_end_monotonic) < 0.45:
            return
        if self._busy_processing or self.listener._enroll_active or time.monotonic() < self.listener._suppress_wake_until:
            return
        asyncio.run_coroutine_threadsafe(self.handle_spoken_utterance(audio), loop)

    def _on_barge_in_threadsafe(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if not self.speaker.is_speaking:
            return
        asyncio.run_coroutine_threadsafe(self.interrupt_active_turn(), loop)

    def compute_setup_gate(self) -> dict[str, Any]:
        """Verify whether first-run setup is complete and Mama is safe to operate."""
        prefs = self.store.get_preferences()
        onboarding_done = bool(prefs.get("onboarding_completed", False))
        setup = get_setup_status()
        has_gemini = bool(self.vault.get_key("gemini"))
        ai_ready = bool(setup.get("has_recommended_llm") or setup.get("ollama_models") or has_gemini)
        stt_ready = bool(setup.get("whisper_base_present"))
        tts_engine = str(prefs.get("tts_engine", "piper"))
        voice_ready = bool(setup.get("piper_installed_count", 0) > 0 or tts_engine == "edge_tts")
        missing: list[str] = []
        if not onboarding_done:
            missing.append("Finish the 4-step Setup wizard")
        if not ai_ready:
            missing.append("Install Local AI (Ollama) or add a Gemini key")
        if not voice_ready:
            missing.append("Download an offline Piper voice pack (or switch to Edge-TTS)")
        complete = onboarding_done and ai_ready and voice_ready
        msg = (
            "Setup verified and ready."
            if complete
            else f"Complete setup to start Mama ({missing[0]})."
        )
        return {
            "complete": complete,
            "onboarding_completed": onboarding_done,
            "ai_ready": ai_ready,
            "stt_ready": stt_ready,
            "voice_ready": voice_ready,
            "missing": missing,
            "message": msg,
        }

    def start_hands_free(self) -> tuple[bool, str | None]:
        """Enable continuous VAD hands-free listening (no mic clicks needed)."""
        gate = self.compute_setup_gate()
        if not gate["complete"]:
            self._hands_free_active = False
            return False, str(gate["message"])
        prefs = self.store.get_preferences()
        self.listener.preferred_device_name = prefs.get("input_device_name")
        self.listener.vad.apply_sensitivity(str(self.store.get_preference("mic_sensitivity", "balanced")))
        self.listener.vad.min_silence_ms = int(prefs.get("vad_silence_ms", 480))
        if self._mic_stream_active:
            self._hands_free_active = True
            return True, "Hands-free active"
        try:
            opened_name = self.listener.start_stream()
            self._mic_stream_active = True
            self._hands_free_active = True
            return True, f"Hands-free listening ({opened_name})"
        except Exception as exc:
            self._hands_free_active = False
            return False, f"Microphone unavailable: {exc}"

    def stop_hands_free(self) -> None:
        self._hands_free_active = False
        if self._mic_stream_active:
            self.listener.stop_stream()
            self._mic_stream_active = False

    async def handle_spoken_utterance(self, audio: object) -> None:
        """Transcribe a VAD-segmented utterance and dispatch reply/tools hands-free."""
        import numpy as np

        arr = np.asarray(audio, dtype=np.float32)
        if arr.size < 4800:  # < 0.30s burst — drops clicks/coughs before Whisper
            return
        if self._busy_processing:
            return
        if not self.compute_setup_gate()["complete"]:
            return
        self._busy_processing = True
        try:
            prefs = self.store.get_preferences()
            lang_pref = str(prefs.get("language_mode", "auto"))
            wake_enabled = bool(prefs.get("wake_word_enabled", True))
            follow_up_sec = float(prefs.get("follow_up_window_sec", 10))
            in_follow_up = time.monotonic() < self._follow_up_until_monotonic

            # Hybrid Tier-1 + Tier-2 wake detection:
            # 1) mama.onnx runs at ~0.1% CPU on every 80 ms frame (instant trigger when accent matches).
            # 2) mama.onnx v1 was trained mainly on US synthetic TTS (0.98 on US Ryan vs 0.014 on Indian English),
            #    so keep a lightweight Whisper fallback strictly for SHORT near-field utterances
            #    (0.35s - 3.6s, rms >= 0.012, 1.0s cooldown) — skips long TV/YouTube speech & distant noise!
            if wake_enabled and not in_follow_up and self.wake_engine.status.get("loaded"):
                dur_s_pre = arr.size / 16000.0
                rms_pre = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
                now_m = time.monotonic()
                if (
                    dur_s_pre < 0.35
                    or dur_s_pre > 3.6
                    or rms_pre < 0.012
                    or (now_m - self._last_whisper_wake_monotonic) < 1.0
                ):
                    return
                self._last_whisper_wake_monotonic = now_m

            # Only show 'thinking' visually when already awake (not during silent wake listening)
            if not wake_enabled or in_follow_up:
                await self.hub.set_state("thinking", message="Listening…")

            # Greedy beam=1 only during silent pre-wake checks saves significant idle CPU
            res = await self.transcriber.transcribe(
                arr, language=lang_pref, wake_check=(wake_enabled and not in_follow_up)
            )
            dur_s = round(arr.size / 16000.0, 2)

            if wake_enabled and not in_follow_up:
                # Wake-word pass: allow short far-field "Mama" even if Whisper tags lang as es/pt/it/fr
                if (
                    not res.text.strip()
                    or res.no_speech_prob >= 0.65
                    or res.avg_logprob < -1.10
                    or _has_foreign_garbage_script(res.text)
                    or res.text.strip().lower() in _WHISPER_NOISE_PHRASES
                ):
                    print(
                        f"[Wake] DROP-NOISE dur={dur_s}s lang={res.language} lp={res.avg_logprob} nsp={res.no_speech_prob} text={res.text!r}",
                        flush=True,
                    )
                    if self.hub.state != "idle":
                        await self.hub.set_state("idle")
                    return

                activated, stripped = extract_wake_command(res.text, in_follow_up_window=False)
                if not activated:
                    print(
                        f"[Wake] IGNORE dur={dur_s}s lang={res.language} lp={res.avg_logprob} nsp={res.no_speech_prob} text={res.text!r}",
                        flush=True,
                    )
                    if self.hub.state != "idle":
                        await self.hub.set_state("idle")
                    return

                # Optional Personal Voice Match gate (runs < 2 ms locally on CPU)
                # Only verify on >= 1.2s phrases; 0.4s single-word "Mama" cannot match a 3s sentence MFCC profile!
                if bool(prefs.get("voice_match_enabled", False)) and arr.size >= 19200:
                    vm_profile = prefs.get("voice_match_profile")
                    vm_sens = str(prefs.get("voice_match_sensitivity", "balanced"))
                    matched, sim, thr = verify_voice_match(arr, vm_profile, sensitivity=vm_sens)
                    if not matched:
                        print(
                            f"[VoiceMatch] REJECTED sim={sim:.2f} < thr={thr:.2f} text={res.text!r}",
                            flush=True,
                        )
                        if self.hub.state != "idle":
                            await self.hub.set_state("idle")
                        return
                    print(f"[VoiceMatch] ACCEPTED sim={sim:.2f} >= thr={thr:.2f}", flush=True)

                print(
                    f"[Wake] ACTIVATED dur={dur_s}s lang={res.language} lp={res.avg_logprob} nsp={res.no_speech_prob} text={res.text!r} -> cmd={stripped!r}",
                    flush=True,
                )
                command_text = stripped
                # Ignore 1-word clipped wake tails like "Mama, I..." so we don't waste an LLM call
                if len(command_text.strip(".,!? ")) < 4:
                    command_text = ""
                self._follow_up_until_monotonic = time.monotonic() + follow_up_sec

                if not command_text:
                    # User said just "Mama" / "Hey Mama" -> instant Siri-like dual-tone chime (<10 ms!)
                    await self.hub.set_state("listening", message="Listening…")
                    await asyncio.to_thread(play_wake_chime)
                    self._follow_up_until_monotonic = time.monotonic() + follow_up_sec
                    asyncio.create_task(self._auto_sleep_after_followup(self._follow_up_until_monotonic))
                    return
            else:
                if _is_whisper_hallucination(
                    res.text,
                    res.avg_logprob,
                    no_speech_prob=res.no_speech_prob,
                    language=res.language if lang_pref == "auto" else None,
                ):
                    print(
                        f"[Wake] DROP-FOLLOWUP dur={dur_s}s lang={res.language} lp={res.avg_logprob} nsp={res.no_speech_prob} text={res.text!r}",
                        flush=True,
                    )
                    if self.hub.state != "idle":
                        await self.hub.set_state("idle")
                    return
                command_text = res.text
                if wake_enabled:
                    # If user repeats "Mama" inside follow-up window, strip it cleanly
                    _, stripped = extract_wake_command(res.text, in_follow_up_window=True)
                    command_text = stripped or command_text
                    self._follow_up_until_monotonic = time.monotonic() + follow_up_sec

            # Auto-match native HD voice to detected/selected language
            norm_lang = res.language if res.language in _ALLOWED_AUTO_LANGS else "en"
            reply_lang = lang_pref if lang_pref != "auto" else norm_lang
            self._apply_voice_for_lang(reply_lang)

            await self.hub.broadcast(
                {
                    "type": "transcript_partial",
                    "text": command_text,
                    "stt_ms": res.duration_ms,
                    "beam": res.beam_size_used,
                    "language": reply_lang,
                }
            )
            await self.handle_prompt(
                command_text,
                speak=True,
                preserve_voice=True,
                stt_ms=res.duration_ms,
                reply_lang=reply_lang,
            )
            self._follow_up_until_monotonic = time.monotonic() + follow_up_sec
        except Exception as exc:
            await self.hub.set_state("error", message=f"STT error: {exc}")
            await self.hub.broadcast({"type": "error", "message": f"STT error: {exc}"})
        finally:
            self._busy_processing = False

    async def _auto_sleep_after_followup(self, deadline: float) -> None:
        """Return Dynamic Island smoothly to silent 'idle' once follow-up window expires."""
        remaining = max(0.0, deadline - time.monotonic())
        await asyncio.sleep(remaining + 0.1)
        if (
            self._follow_up_until_monotonic <= deadline
            and not self._busy_processing
            and not self.speaker.is_speaking
            and self.hub.state == "listening"
        ):
            await self.hub.set_state("idle")

    def start_ptt_capture(self) -> tuple[bool, str | None]:
        """Start WASAPI mic capture cleanly for push-to-talk (with host-API fallback)."""
        prefs = self.store.get_preferences()
        self.listener.preferred_device_name = prefs.get("input_device_name")
        self.listener.start_ptt()
        if not self._mic_stream_active:
            try:
                opened_name = self.listener.start_stream()
                self._mic_stream_active = True
                return True, f"Listening ({opened_name})…"
            except Exception as exc:
                self.listener.stop_ptt()
                return False, f"Microphone unavailable: {exc}"
        return True, "Listening…"

    async def stop_ptt_and_transcribe(self, *, speak: bool = True) -> None:
        """Stop PTT capture, run CPU int8 Faster-Whisper off the event loop, and reply."""
        audio = self.listener.stop_ptt()
        if self._mic_stream_active and not self._hands_free_active:
            self.listener.stop_stream()
            self._mic_stream_active = False

        if audio.size < 1600:
            await self.hub.set_state("idle")
            return

        await self.hub.set_state("thinking", message="Transcribing…")
        try:
            lang_pref = str(self.store.get_preference("language_mode", "auto"))
            res = await self.transcriber.transcribe(audio, language=lang_pref)
        except Exception as exc:
            await self.hub.set_state("error", message=f"STT error: {exc}")
            await self.hub.broadcast({"type": "error", "message": f"STT error: {exc}"})
            return

        if not res.text:
            await self.hub.set_state("idle")
            return

        norm_lang = res.language if res.language in _ALLOWED_AUTO_LANGS else "en"
        reply_lang = lang_pref if lang_pref != "auto" else norm_lang
        self._apply_voice_for_lang(reply_lang)

        await self.hub.broadcast(
            {
                "type": "transcript_partial",
                "text": res.text,
                "stt_ms": res.duration_ms,
                "beam": res.beam_size_used,
                "language": reply_lang,
            }
        )
        await self.handle_prompt(
            res.text,
            speak=speak,
            preserve_voice=True,
            stt_ms=res.duration_ms,
            reply_lang=reply_lang,
        )

    def _on_wake_word_threadsafe(self, score: float) -> None:
        """Ultra-fast (< 120 ms) frame-by-frame wake trigger when mama.onnx is loaded."""
        if not self._hands_free_active or self._busy_processing or self.speaker.is_speaking:
            return
        if self.listener._enroll_active or time.monotonic() < self.listener._suppress_wake_until:
            return
        if not bool(self.store.get_preference("wake_word_enabled", True)):
            return
        if self._loop is None:
            return
        if not self.compute_setup_gate()["complete"]:
            return
        follow_up_sec = float(self.store.get_preference("follow_up_window_sec", 10))
        deadline = time.monotonic() + follow_up_sec
        self._follow_up_until_monotonic = deadline

        async def _notify() -> None:
            print(f"[Wake-ONNX] INSTANT ACTIVATED score={score:.2f}", flush=True)
            await asyncio.to_thread(play_wake_chime)
            await self.hub.set_state("listening", message="Listening…")
            await self.hub.broadcast({"type": "wake_detected", "engine": "openwakeword", "score": round(score, 2)})
            # ALWAYS auto-return to idle after follow-up window so Mama never stays stuck listening!
            asyncio.create_task(self._auto_sleep_after_followup(deadline))

        asyncio.run_coroutine_threadsafe(_notify(), self._loop)

    def _apply_voice_for_lang(self, lang: str) -> None:
        """Select native Hindi/Marathi/Telugu/English voice matching active TTS engine."""
        prefs = self.store.get_preferences()
        engine = str(prefs.get("tts_engine", "piper"))
        lang_mode = str(prefs.get("language_mode", "auto"))
        selected_voice = str(prefs.get("tts_voice", DEFAULT_VOICE))
        voice_map = OFFLINE_LANG_VOICES if engine == "piper" else DEFAULT_LANG_VOICES
        if lang in ("hi", "mr", "te"):
            if not selected_voice.lower().startswith(f"{lang}"):
                self.speaker.voice = voice_map[lang]
                return
        elif lang_mode == "en" and not selected_voice.lower().startswith("en"):
            self.speaker.voice = voice_map["en"]
            return
        # If engine is piper but selected voice is an Edge-TTS Neural ID, map to offline voice
        if engine == "piper" and "neural" in selected_voice.lower():
            self.speaker.voice = voice_map.get(lang, DEFAULT_VOICE)
            return
        self.speaker.voice = selected_voice

    def sync_speaker_from_prefs(self) -> None:
        prefs = self.store.get_preferences()
        desired_engine = str(prefs.get("tts_engine", "piper"))
        if self.speaker.backend.name != desired_engine:
            self.speaker.backend = create_tts_backend(desired_engine)
        selected_voice = str(prefs.get("tts_voice", DEFAULT_VOICE))
        if desired_engine == "piper" and "neural" in selected_voice.lower():
            selected_voice = DEFAULT_VOICE
        self.speaker.voice = selected_voice
        self.speaker.speed = float(prefs.get("tts_speed", 1.0))
        self.speaker.pitch_hz = int(prefs.get("tts_pitch", 0))

    async def interrupt_active_turn(self) -> None:
        if self._active_cancel is not None:
            self._active_cancel.set()
        self.speaker.cancel()
        self.tools.cancel_all_confirmations()
        if self._active_task and not self._active_task.done():
            self._active_task.cancel()
            try:
                await self._active_task
            except (asyncio.CancelledError, Exception):
                pass
        self._active_task = None
        self._active_cancel = None

    async def handle_prompt(
        self,
        text: str,
        *,
        speak: bool = True,
        preserve_voice: bool = False,
        stt_ms: float = 0.0,
        reply_lang: str = "en",
    ) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        gate = await asyncio.to_thread(self.compute_setup_gate)
        if not gate["complete"]:
            await self.hub.broadcast({"type": "setup_gate", **gate})
            await self.hub.broadcast({"type": "setup_required", **gate})
            await self.hub.set_state("idle", message=str(gate["message"]))
            return
        await self.interrupt_active_turn()
        cancel_event = asyncio.Event()
        self._active_cancel = cancel_event
        self.speaker.reset_cancel()
        if speak and not preserve_voice:
            self.sync_speaker_from_prefs()

        async def _run() -> None:
            t_turn_start = time.perf_counter()
            prefs = self.store.get_preferences()
            self.store.add_message("user", cleaned)
            await self.hub.broadcast({"type": "transcript_final", "text": cleaned})
            await self.hub.set_state("thinking")

            from datetime import datetime

            now_str = datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
            # Privacy & token efficiency: inject ONLY relevant memories (keyword match, max 5)
            # instead of dumping all personal facts into unrelated cloud/web prompts.
            all_memories = self.store.list_memories()
            q_words = {w.lower().strip(".,!?") for w in cleaned.split() if len(w) >= 3}
            relevant_mems = [
                m for m in all_memories
                if any(w in m["key"].lower() or w in m["value"].lower() for w in q_words)
            ][:5]
            mem_block = ""
            if relevant_mems:
                mem_lines = "; ".join(f"{m['key']}={m['value']}" for m in relevant_mems)
                mem_block = f" User memory: {mem_lines}."
            kb_chunks, kb_private = retrieve_knowledge(cleaned, max_chunks=3)
            kb_block = ""
            if kb_chunks:
                kb_block = " Assistant & creator knowledge (answer accurately from this): " + " | ".join(
                    ch.text for ch in kb_chunks
                )
            history = self.store.get_recent_messages(limit=6)
            lang_lock = {
                "en": " Respond ONLY in natural English (never Hinglish or 'Beta').",
                "hi": " Respond ONLY in natural Hindi (Devanagari script).",
                "mr": " Respond ONLY in natural Marathi (Devanagari script).",
                "te": " Respond ONLY in natural Telugu script.",
            }.get(reply_lang, " Respond ONLY in natural English.")
            messages: list[dict[str, Any]] = [
                {"role": "system", "content": f"{SYSTEM_PROMPT} Local time: {now_str}.{mem_block}{kb_block}{lang_lock}"}
            ] + [
                {"role": m["role"], "content": m["content"]}
                for m in history
                if m["role"] in ("user", "assistant")
            ]

            def _snapshot_hw() -> tuple[float, float, float]:
                try:
                    import psutil

                    cpu_p = psutil.cpu_percent(interval=None)
                    ram_p = psutil.virtual_memory().percent
                    return float(cpu_p), float(ram_p), 0.0
                except Exception:
                    return 0.0, 0.0, 0.0

            async def _on_confirm(req: dict[str, Any]) -> None:
                await self.hub.broadcast({"type": "confirm_request", **req})
                await self.hub.set_state(
                    "awaiting_confirmation",
                    message=req.get("summary") or "Approval required",
                )

            # Fast-path (< 50 ms) for unambiguous Windows commands — skips LLM round-trip!
            import re as _re

            if _re.match(r"^(?:hey|hi|hello|ok|okay)?[\s,]*mama[\s.,!?]*$", cleaned, _re.IGNORECASE):
                ack_text = _WAKE_ACK_BY_LANG.get(reply_lang, "Yes, I'm listening.")
                self.store.add_message("assistant", ack_text, provider="local_fast", latency_ms=1)
                await self.hub.broadcast({"type": "assistant_done", "text": ack_text, "provider": "local_fast", "latency_ms": 1})
                if speak and not cancel_event.is_set():
                    await self.hub.set_state("speaking", provider="local_fast")
                    try:
                        await self.speaker.speak_text(ack_text)
                    except Exception:
                        pass
                if not cancel_event.is_set():
                    await self.hub.set_state("idle", provider="local_fast")
                return

            fast_list = match_fast_intents(cleaned)
            if fast_list:
                t_all = time.perf_counter()
                replies: list[str] = []
                toast_parts: list[str] = []
                last_kind = fast_list[-1].tool_name
                any_audio_change = False
                any_media_change = False
                for fast in fast_list:
                    if fast.tool_name in ("get_date", "get_time"):
                        replies.append(fast.spoken_reply)
                        continue
                    t_tool = time.perf_counter()
                    await self.hub.broadcast(
                        {
                            "type": "tool_status",
                            "name": fast.tool_name,
                            "label": fast.label,
                            "elapsed_ms": 0,
                        }
                    )
                    await self.hub.set_state("tool_running", message=fast.label)
                    # Generic voice media commands auto-target the currently selected/playing player!
                    if fast.tool_name == "media_control" and not fast.args.get("target_app"):
                        from backend.tools.desktop_agent import MediaControlArgs, _media_control

                        mc_out = await asyncio.to_thread(
                            _media_control,
                            MediaControlArgs(**fast.args),
                            preferred_app=getattr(self, "_selected_media_app", None),
                        )
                        elapsed_one = int(round((time.perf_counter() - t_tool) * 1000))
                        ok = bool(mc_out.get("ok"))
                        res_out: Any = mc_out
                        res_err = str(mc_out.get("error") or "")
                        res_status = "ok" if ok else "error"
                    else:
                        res = await self.tools.execute(
                            fast.tool_name,
                            fast.args,
                            provider="fast_intent",
                            on_confirm_request=_on_confirm,
                        )
                        elapsed_one = int(round((time.perf_counter() - t_tool) * 1000))
                        ok = res.ok
                        res_out = res.output
                        res_err = res.error or ""
                        res_status = res.status

                    await self.hub.broadcast(
                        {
                            "type": "tool_status",
                            "name": fast.tool_name,
                            "label": fast.label if ok else f"{fast.tool_name} {res_status}",
                            "elapsed_ms": elapsed_one,
                        }
                    )
                    if ok:
                        part_reply = fast.spoken_reply
                        if fast.tool_name in ("set_volume", "adjust_volume", "set_mute", "set_app_volume"):
                            any_audio_change = True
                        if fast.tool_name in ("media_control", "set_app_volume"):
                            any_media_change = True
                        if fast.tool_name in (
                            "capture_screen",
                            "set_volume",
                            "adjust_volume",
                            "set_app_volume",
                            "set_brightness",
                            "adjust_brightness",
                            "set_mute",
                            "virtual_desktop",
                            "media_control",
                        ):
                            t_lbl = fast.label.rstrip("…")
                            if fast.tool_name == "adjust_volume" and isinstance(res_out, dict) and "volume_percent" in res_out:
                                t_lbl = f"Volume → {res_out['volume_percent']}%"
                            elif fast.tool_name == "adjust_brightness" and isinstance(res_out, dict) and "brightness_percent" in res_out:
                                t_lbl = f"Brightness → {res_out['brightness_percent']}%"
                            elif fast.tool_name == "media_control" and isinstance(res_out, dict):
                                app_lbl = str(res_out.get("app") or "").strip()
                                if app_lbl and app_lbl.lower() not in t_lbl.lower():
                                    t_lbl = f"{t_lbl} ({app_lbl})"
                            toast_parts.append(t_lbl)
                        if fast.tool_name == "adjust_volume" and isinstance(res_out, dict) and "volume_percent" in res_out:
                            pct = res_out["volume_percent"]
                            part_reply = f"Volume is now {pct}%." if reply_lang == "en" else f"{fast.spoken_reply} ({pct}%)"
                        elif fast.tool_name == "adjust_brightness" and isinstance(res_out, dict) and "brightness_percent" in res_out:
                            pct = res_out["brightness_percent"]
                            part_reply = f"Brightness is now {pct}%." if reply_lang == "en" else f"{fast.spoken_reply} ({pct}%)"
                        elif fast.tool_name == "get_system_status" and isinstance(res_out, dict):
                            batt = res_out.get("battery_percent")
                            ram = res_out.get("ram_used_percent")
                            cpu = res_out.get("cpu_percent")
                            parts = [f"CPU is at {cpu}%", f"RAM is {ram}% used"]
                            if batt is not None:
                                parts.append(f"battery is {int(batt)}%")
                            part_reply = ", ".join(parts) + "."
                        elif fast.tool_name == "media_control" and isinstance(res_out, dict) and res_out.get("app") and reply_lang == "en":
                            app_lbl = str(res_out["app"])
                            if app_lbl.lower() not in part_reply.lower():
                                part_reply = f"{part_reply.rstrip('.')} ({app_lbl})."
                        replies.append(part_reply)
                    else:
                        replies.append(res_err or f"Could not run {fast.tool_name}.")

                elapsed_ms = int(round((time.perf_counter() - t_all) * 1000))
                reply_text = " ".join(r for r in replies if r).strip()
                if toast_parts:
                    await self.hub.broadcast(
                        {
                            "type": "live_toast",
                            "kind": last_kind,
                            "text": " · ".join(toast_parts)[:72],
                            "duration_ms": 2600,
                        }
                    )
                if any_audio_change:
                    asyncio.create_task(self.push_system_audio())
                if any_media_change:
                    asyncio.create_task(self.push_media_update())

                self.store.add_message(
                    "assistant",
                    reply_text,
                    provider="local_fast",
                    latency_ms=elapsed_ms,
                )
                cpu_p, ram_p, _ = _snapshot_hw()
                self.store.record_turn_metric(
                    stt_ms=stt_ms,
                    search_ms=0.0,
                    llm_ttft_ms=0.0,
                    tts_ttfb_ms=0.0,
                    total_ms=round((time.perf_counter() - t_turn_start) * 1000, 1),
                    provider="local_fast",
                    model="fast_intent",
                    language=reply_lang,
                    fast_path=True,
                    cpu_pct=cpu_p,
                    ram_used_pct=ram_p,
                )
                await self.hub.broadcast(
                    {
                        "type": "assistant_done",
                        "text": reply_text,
                        "provider": "local_fast",
                        "latency_ms": elapsed_ms,
                    }
                )
                if speak and not cancel_event.is_set():
                    await self.hub.set_state("speaking", provider="local_fast")
                    try:
                        await self.speaker.speak_text(reply_text)
                    except Exception as exc:
                        print(f"[TTS] fast-reply error: {exc}")
                if not cancel_event.is_set():
                    await self.hub.set_state("idle", provider="local_fast")
                return

            chunker = ClauseChunker()
            full_reply_parts: list[str] = []
            used_provider: str | None = None
            first_token_ms: float | None = None
            tts_text_queue: asyncio.Queue[str | None] = asyncio.Queue()
            tts_pcm_queue: asyncio.Queue[tuple[object, int] | None] = asyncio.Queue(maxsize=4)

            async def _synth_worker() -> None:
                """Pre-synthesizes upcoming sentences WHILE the current one plays (0 ms gap!)."""
                try:
                    while True:
                        chunk = await tts_text_queue.get()
                        if chunk is None or cancel_event.is_set():
                            return
                        try:
                            pcm = await self.speaker.synthesize_text(chunk)
                            if pcm is not None and not cancel_event.is_set():
                                await tts_pcm_queue.put(pcm)
                        except Exception as exc:
                            print(f"[TTS] synth error: {exc}")
                finally:
                    await tts_pcm_queue.put(None)

            async def _play_worker() -> None:
                """Streams pre-synthesized PCM straight into the ring buffer (0 ms inter-chunk gap!)."""
                started_speaking = False
                used_ring = True
                while True:
                    item = await tts_pcm_queue.get()
                    if item is None or cancel_event.is_set():
                        break
                    if not started_speaking:
                        started_speaking = True
                        await self.hub.set_state("speaking", provider=used_provider)
                    try:
                        if used_ring and self.speaker.enqueue_pcm(item[0], item[1]):
                            continue
                        used_ring = False
                        await self.speaker.play_pcm(item[0], item[1])
                    except Exception as exc:
                        print(f"[TTS] playback error: {exc}")
                if started_speaking and used_ring and not cancel_event.is_set():
                    await self.speaker.wait_for_drain()

            tts_synth_task: asyncio.Task[None] | None = None
            tts_play_task: asyncio.Task[None] | None = None
            if speak:
                tts_synth_task = asyncio.create_task(_synth_worker())
                tts_play_task = asyncio.create_task(_play_worker())

            # Deterministic qwen-chat-style live web grounding BEFORE calling the LLM!
            # Guarantees real-time news/weather/prices even on 3B local models (zero refusals).
            web_grounded = False
            web_ms = 0
            tts_ttfb_ms = 0.0
            if should_perform_web_search(cleaned) and not is_sensitive_prompt(cleaned):
                t_web = time.perf_counter()
                await self.hub.broadcast(
                    {"type": "tool_status", "name": "web_search", "label": "Searching live web…", "elapsed_ms": 0}
                )
                await self.hub.set_state("tool_running", message="Searching live web…")
                try:
                    web_res = await asyncio.wait_for(
                        search_web_cascade_async(cleaned, 5, client=self.http_client),
                        timeout=6.0,
                    )
                except Exception as exc:
                    print(f"[Web] cascade error: {exc}", flush=True)
                    web_res = {"count": 0, "context": "", "provider": "none"}
                web_ms = int(round((time.perf_counter() - t_web) * 1000))
                prov_lbl = str(web_res.get("provider") or "web")
                if not web_res.get("cached"):
                    if "serper" in prov_lbl.lower():
                        self.store.record_api_usage("serper", ok=True, status_code=200)
                    elif "tavily" in prov_lbl.lower():
                        self.store.record_api_usage("tavily", ok=True, status_code=200)
                await self.hub.broadcast(
                    {
                        "type": "tool_status",
                        "name": "web_search",
                        "label": f"Grounded via {prov_lbl}{' (cached)' if web_res.get('cached') else ''}",
                        "elapsed_ms": web_ms,
                    }
                )
                web_ctx = str(web_res.get("context") or "").strip()
                if web_ctx:
                    web_grounded = True
                    # Put live results right in the final user message (small 3B models follow it reliably)
                    # and skip stale prior assistant refusals that cause hallucinations.
                    messages = [
                        {
                            "role": "system",
                            "content": (
                                f"{SYSTEM_PROMPT} Local time: {now_str}.{mem_block} "
                                "CRITICAL: Report ONLY facts copied directly from the provided LIVE WEB RESULTS. "
                                "Never invent headlines, stories, or URLs. Never claim you lack real-time access."
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Question: {cleaned}\n\n"
                                f"LIVE WEB RESULTS ({prov_lbl}):\n{web_ctx[:2400]}\n\n"
                                "Answer strictly from those results in 2-3 short lines (no extra URLs)."
                            ),
                        },
                    ]

            # Only attach relevant category schemas (never dump all 33 tools onto a 3B model!)
            openai_tools = [] if web_grounded else _select_relevant_tools(self.tools, cleaned)
            sensitive_turn = bool(kb_private)
            try:
                max_agent_steps = 6
                for hop in range(max_agent_steps):
                    pending_calls: list[dict[str, Any]] = []
                    hop_text_parts: list[str] = []

                    async for ev in self.router.stream_chat(
                        messages,
                        tools=openai_tools or None,
                        routing_mode=str(prefs.get("routing_mode", "auto_hybrid")),
                        fallback_order=list(prefs.get("fallback_order", [])),
                        ollama_url=str(prefs.get("ollama_url", "http://localhost:11434")),
                        preferred_local_model=prefs.get("preferred_local_model"),
                        sensitive_hint=sensitive_turn,
                        auto_cloud_escalate=bool(prefs.get("auto_cloud_escalate", False)),
                        routing_prompt=cleaned,
                        cancel_event=cancel_event,
                    ):
                        if cancel_event.is_set():
                            break
                        if ev.type == "provider_selected":
                            used_provider = ev.provider
                            await self.hub.broadcast(
                                {
                                    "type": "provider_status",
                                    "provider": ev.provider,
                                    "model": ev.model,
                                    "label": ev.text,
                                }
                            )
                            await self.hub.set_state("thinking", provider=ev.provider)
                        elif ev.type == "degraded":
                            await self.hub.set_state("degraded", provider=ev.provider, message=ev.text)
                        elif ev.type == "error":
                            await self.hub.set_state("error", provider=ev.provider, message=ev.text)
                            await self.hub.broadcast({"type": "error", "message": ev.text})
                            return
                        elif ev.type == "tool_call" and ev.tool_call:
                            pending_calls.append(ev.tool_call)
                        elif ev.type == "token":
                            if first_token_ms is None:
                                first_token_ms = ev.latency_ms
                            hop_text_parts.append(ev.text)
                            full_reply_parts.append(ev.text)
                            await self.hub.broadcast(
                                {
                                    "type": "assistant_delta",
                                    "text": ev.text,
                                    "provider": ev.provider,
                                    "latency_ms": ev.latency_ms,
                                }
                            )
                            if tts_synth_task is not None:
                                for sentence in chunker.push(ev.text):
                                    await tts_text_queue.put(sentence)
                        elif ev.type == "done":
                            used_provider = ev.provider
                            if first_token_ms is None:
                                first_token_ms = ev.latency_ms

                    if not pending_calls or cancel_event.is_set():
                        break

                    # Execute tool calls returned by Ollama / Groq / Gemini
                    messages.append(
                        {
                            "role": "assistant",
                            "content": "".join(hop_text_parts),
                            "tool_calls": [
                                {
                                    "id": tc.get("id") or f"call_{i}",
                                    "type": "function",
                                    "function": {
                                        "name": tc["name"],
                                        "arguments": json.dumps(tc.get("arguments") or {}),
                                    },
                                }
                                for i, tc in enumerate(pending_calls)
                            ],
                        }
                    )
                    for i, tc in enumerate(pending_calls):
                        t_name = str(tc.get("name", ""))
                        t_args = tc.get("arguments") or {}
                        base_label = _TOOL_LABELS.get(t_name, f"Running {t_name}…")
                        label = f"Step {hop + 1}/{max_agent_steps} · {base_label}"
                        t0 = time.perf_counter()
                        await self.hub.broadcast(
                            {"type": "tool_status", "name": t_name, "label": label, "elapsed_ms": 0}
                        )
                        await self.hub.set_state("tool_running", provider=used_provider, message=label)
                        result = await self.tools.execute(
                            t_name,
                            t_args,
                            provider=used_provider,
                            on_confirm_request=_on_confirm,
                        )
                        elapsed = int(round((time.perf_counter() - t0) * 1000))
                        # Once private local data enters the context, lock subsequent hops to local Ollama
                        if t_name == "read_clipboard" or (
                            t_name == "read_text_file"
                            and any(
                                tok in str(t_args.get("path", "")).lower()
                                for tok in (".env", "id_rsa", ".pem", ".key", "credential", "secret", "password")
                            )
                        ):
                            sensitive_turn = True
                        await self.hub.broadcast(
                            {"type": "tool_status", "name": t_name, "label": label, "elapsed_ms": elapsed}
                        )
                        payload_out = result.output if result.ok else {"error": result.error, "status": result.status}
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.get("id") or f"call_{i}",
                                "name": t_name,
                                "content": json.dumps(payload_out)[:3000],
                            }
                        )

                if tts_synth_task is not None and tts_play_task is not None and not cancel_event.is_set():
                    tail = chunker.flush()
                    if tail:
                        await tts_text_queue.put(tail)
                    await tts_text_queue.put(None)
                    await asyncio.gather(tts_synth_task, tts_play_task, return_exceptions=True)

                full_reply = "".join(full_reply_parts).strip()
                if full_reply:
                    self.store.add_message(
                        "assistant",
                        full_reply,
                        provider=used_provider,
                        latency_ms=int(first_token_ms) if first_token_ms is not None else None,
                    )
                    if used_provider:
                        self.store.record_api_usage(used_provider, ok=True, status_code=200)
                    cpu_p, ram_p, _ = _snapshot_hw()
                    vram_mb = 0.0
                    try:
                        from backend.system.hardware import detect_hardware

                        hw_now = detect_hardware()
                        if used_provider == "ollama" and hw_now.ollama.vram_used_mb:
                            vram_mb = float(hw_now.ollama.vram_used_mb)
                    except Exception:
                        pass
                    self.store.record_turn_metric(
                        stt_ms=stt_ms,
                        search_ms=float(web_ms),
                        llm_ttft_ms=float(first_token_ms or 0.0),
                        tts_ttfb_ms=tts_ttfb_ms,
                        total_ms=round((time.perf_counter() - t_turn_start) * 1000, 1),
                        provider=used_provider or "unknown",
                        language=reply_lang,
                        fast_path=False,
                        cpu_pct=cpu_p,
                        ram_used_pct=ram_p,
                        gpu_vram_mb=vram_mb,
                    )
                    await self.hub.broadcast(
                        {
                            "type": "assistant_done",
                            "text": full_reply,
                            "provider": used_provider,
                            "latency_ms": first_token_ms,
                        }
                    )
                if not cancel_event.is_set():
                    await self.hub.set_state("idle", provider=used_provider)
            except asyncio.CancelledError:
                for t in (tts_synth_task, tts_play_task):
                    if t is not None and not t.done():
                        t.cancel()
                raise
            finally:
                for t in (tts_synth_task, tts_play_task):
                    if t is not None and not t.done():
                        t.cancel()

        self._active_task = asyncio.create_task(_run())


# ---------------------------------------------------------------------------
# Request / Response Schemas
# ---------------------------------------------------------------------------
class SetKeyRequest(BaseModel):
    provider: str
    api_key: str = Field(..., min_length=1, max_length=512)
    base_url: str | None = Field(default=None, max_length=512)
    model: str | None = Field(default=None, max_length=128)


class SettingsPatchRequest(BaseModel):
    routing_mode: RoutingMode | None = None
    auto_cloud_escalate: bool | None = None
    fallback_order: list[str] | None = None
    ollama_url: str | None = None
    preferred_local_model: str | None = None
    island_position: IslandPosition | None = None
    theme_tint: str | None = None
    reduced_motion: bool | None = None
    hotkey: str | None = None
    hands_free_enabled: bool | None = None
    wake_word_enabled: bool | None = None
    wake_word_phrase: str | None = None
    voice_match_enabled: bool | None = None
    voice_match_sensitivity: Literal["relaxed", "balanced", "strict"] | None = None
    language_mode: Literal["auto", "en", "hi", "mr", "te"] | None = None
    follow_up_window_sec: int | None = Field(default=None, ge=3, le=60)
    mic_sensitivity: Literal["sensitive", "balanced", "strict"] | None = None
    vad_silence_ms: int | None = Field(default=None, ge=180, le=2000)
    tts_engine: TtsEngine | None = None
    tts_voice: str | None = None
    tts_speed: float | None = Field(default=None, ge=0.5, le=2.0)
    tts_pitch: int | None = Field(default=None, ge=-20, le=20)
    input_device_name: str | None = None
    launch_at_startup: bool | None = None
    onboarding_completed: bool | None = None


class VoicePreviewRequest(BaseModel):
    voice: str = DEFAULT_VOICE
    speed: float = Field(default=1.05, ge=0.5, le=2.0)
    pitch_hz: int = Field(default=0, ge=-20, le=20)
    text: str | None = Field(default=None, max_length=240)


class ToolPolicyPatchRequest(BaseModel):
    risk_tier: RiskTier


class ClearDbRequest(BaseModel):
    confirm: str = Field(..., min_length=1, max_length=16)
    include_workspace: bool = False


class MemoryUpsertRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=120)
    value: str = Field(..., min_length=1, max_length=1000)


class NoteCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    body: str = Field(..., min_length=1, max_length=4000)


class TodoCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)


class TodoPatchRequest(BaseModel):
    done: bool


class ReminderCreateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=300)
    minutes_from_now: float = Field(..., gt=0.05, le=10080)
    language: str = Field(default="en", max_length=8)


class MediaControlBody(BaseModel):
    target_app: str | None = Field(default=None, max_length=60)
    tab_id: int | None = Field(default=None)
    seconds: int = Field(default=10, ge=1, le=600)


class MediaFocusBody(BaseModel):
    app: str = Field(..., min_length=1, max_length=60)


class PhoneNotifyBody(BaseModel):
    kind: Literal["call", "message", "notification"] = "notification"
    platform: Literal["android", "iphone", "phone_link"] = "phone_link"
    sender: str = Field(default="Phone", max_length=60)
    preview: str = Field(default="", max_length=180)
    app: str = Field(default="Phone Link", max_length=40)
    number: str = Field(default="", max_length=32)


class PhoneCallBody(BaseModel):
    target: str = Field(..., min_length=1, max_length=60)


class PhoneSmsBody(BaseModel):
    target: str = Field(..., min_length=1, max_length=60)
    body: str = Field(default="", max_length=500)


def create_app(runtime: RuntimeContext | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ctx = runtime or RuntimeContext()
        ctx.bind_loop(asyncio.get_running_loop())
        app.state.ctx = ctx
        # Pre-warm caches off hot path
        await asyncio.to_thread(ctx.vault.warm_cache)
        await detect_hardware_async(
            ollama_url=str(ctx.store.get_preference("ollama_url", "http://localhost:11434")),
            client=ctx.http_client,
        )
        # Start hands-free continuous VAD listening, reminder scheduler & async model pre-warm
        if runtime is None:
            ctx._reminder_task = asyncio.create_task(ctx.run_reminder_scheduler())
            ctx._live_activity_task = asyncio.create_task(ctx.run_live_activities_loop())
            if bool(ctx.store.get_preference("hands_free_enabled", True)):
                ok, msg = await asyncio.to_thread(ctx.start_hands_free)
                if ok:
                    ctx.hub.last_status_message = msg

            async def _prewarm_engines() -> None:
                # 0. Auto-start already-installed Ollama silently so new users never see false "Offline"
                try:
                    started = await asyncio.to_thread(ensure_ollama_running_bg)
                    if started:
                        await asyncio.sleep(1.5)
                        await detect_hardware_async(
                            ollama_url=str(ctx.store.get_preference("ollama_url", "http://localhost:11434")),
                            force_refresh=True,
                            client=ctx.http_client,
                        )
                        gate = await asyncio.to_thread(ctx.compute_setup_gate)
                        await ctx.hub.broadcast({"type": "setup_gate", **gate})
                except Exception:
                    pass
                # 0b. Pre-load bundled universal mama.onnx wake-word engine (100% offline, ~2.8 MB)
                try:
                    if ctx.wake_engine.available:
                        await asyncio.to_thread(ctx.wake_engine.ensure_loaded)
                except Exception:
                    pass
                # 1. Pre-load Faster-Whisper ONLY if already downloaded locally (NEVER silently download
                #    141 MB on a blank laptop before the user clicks Download in Setup!)
                try:
                    from backend.system.bootstrap import whisper_base_present
                    w_dir = get_settings().models_dir / "whisper"
                    has_local_whisper = whisper_base_present() or (
                        w_dir.exists() and any(p.stat().st_size > 20_000_000 for p in w_dir.rglob("model.bin"))
                    )
                    if has_local_whisper:
                        import numpy as np

                        await asyncio.to_thread(ctx.transcriber.ensure_loaded)
                        await asyncio.to_thread(
                            ctx.transcriber.transcribe_sync,
                            np.zeros(8000, dtype=np.float32),
                            wake_check=True,
                        )
                except Exception:
                    pass
                # 2. Pre-load local Piper voice (en_US-ryan-medium) if installed (~60 ms instant offline TTS)
                try:
                    path = ctx.speaker._piper_fallback._resolve_model(ctx.speaker.voice)
                    await asyncio.to_thread(ctx.speaker._piper_fallback._load_voice, path)
                except Exception:
                    pass
                # 3. Warm Ollama VRAM (keep_alive: 5m) so first reply is instant, then frees VRAM when idle
                try:
                    ollama_url = str(ctx.store.get_preference("ollama_url", "http://localhost:11434")).rstrip("/")
                    hw = await detect_hardware_async(ollama_url=ollama_url, client=ctx.http_client)
                    if hw.ollama.reachable and hw.ollama.models:
                        warm_model = str(ctx.store.get_preference("preferred_local_model") or "")
                        if not warm_model or warm_model not in hw.ollama.models:
                            warm_model = "llama3.2:3b" if "llama3.2:3b" in hw.ollama.models else hw.ollama.models[0]
                        await ctx.http_client.post(
                            f"{ollama_url}/api/generate",
                            json={"model": warm_model, "prompt": "", "keep_alive": "5m"},
                            timeout=25.0,
                        )
                except Exception:
                    pass

            asyncio.create_task(_prewarm_engines())
        yield
        reminder_task = getattr(ctx, "_reminder_task", None)
        if reminder_task is not None:
            reminder_task.cancel()
        live_task = getattr(ctx, "_live_activity_task", None)
        if live_task is not None:
            live_task.cancel()
        await ctx.interrupt_active_turn()
        ctx.stop_hands_free()
        await ctx.http_client.aclose()

    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} Sidecar",
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _ctx() -> RuntimeContext:
        return app.state.ctx

    # ------------------------------------------------------------------
    # Health & Hardware Diagnostics
    # ------------------------------------------------------------------
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        ctx = _ctx()
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": settings.app_version,
            "uptime_sec": round(time.monotonic() - ctx.started_at, 1),
            "voice_state": ctx.hub.state,
        }

    @app.get("/api/system/hardware")
    async def system_hardware(refresh: bool = Query(default=False)) -> dict[str, Any]:
        ctx = _ctx()
        ollama_url = str(ctx.store.get_preference("ollama_url", settings.ollama_url))
        profile = await detect_hardware_async(
            ollama_url=ollama_url,
            force_refresh=refresh,
            client=ctx.http_client,
        )
        data = profile.to_dict()
        data["input_devices"] = await asyncio.to_thread(list_input_devices)
        data["circuit_breakers"] = ctx.router.breaker.snapshot()
        return data

    @app.post("/api/system/gpu-prefer")
    async def set_dedicated_gpu_prefer() -> dict[str, Any]:
        return await asyncio.to_thread(apply_dedicated_gpu_preference)

    # ------------------------------------------------------------------
    # API Key Vault (Windows Credential Manager via keyring)
    # ------------------------------------------------------------------
    @app.get("/api/keys")
    async def list_keys() -> dict[str, Any]:
        ctx = _ctx()
        return {"keys": [k.to_dict() for k in ctx.vault.list_masked_keys()]}

    @app.post("/api/keys")
    async def save_key(payload: SetKeyRequest) -> dict[str, Any]:
        ctx = _ctx()
        try:
            status = ctx.vault.set_key(
                payload.provider,
                payload.api_key,
                base_url=payload.base_url,
                model=payload.model,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        ctx.router.breaker.reset(status.provider)
        return {"key": status.to_dict()}

    def _require_loopback(request: Request) -> None:
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
            raise HTTPException(status_code=403, detail="Key reveal is restricted to local desktop access.")

    @app.get("/api/keys/{provider}/reveal")
    async def reveal_key(provider: str, request: Request) -> dict[str, Any]:
        _require_loopback(request)
        ctx = _ctx()
        try:
            pid = validate_provider(provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raw = ctx.vault.get_key(pid)
        return {"provider": pid, "configured": bool(raw), "api_key": raw or ""}

    @app.delete("/api/keys/{provider}")
    async def delete_key(provider: str) -> dict[str, Any]:
        ctx = _ctx()
        try:
            pid = validate_provider(provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        deleted = ctx.vault.delete_key(pid)
        return {"provider": pid, "deleted": deleted}

    # Optional Web Search API Keys (Serper.dev / Tavily) — free ddgs works with zero keys!
    @app.get("/api/search/keys")
    async def list_search_keys() -> dict[str, Any]:
        return {"keys": _ctx().vault.list_search_keys()}

    @app.post("/api/search/keys")
    async def save_search_key(payload: SetKeyRequest) -> dict[str, Any]:
        try:
            return {"key": _ctx().vault.set_search_key(payload.provider, payload.api_key)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/search/keys/{provider}/reveal")
    async def reveal_search_key(provider: str, request: Request) -> dict[str, Any]:
        _require_loopback(request)
        pid = provider.strip().lower()
        if pid not in ("serper", "tavily"):
            raise HTTPException(status_code=400, detail="Search provider must be 'serper' or 'tavily'.")
        raw = _ctx().vault.get_search_key(pid)
        return {"provider": pid, "configured": bool(raw), "api_key": raw or ""}

    @app.delete("/api/search/keys/{provider}")
    async def delete_search_key(provider: str) -> dict[str, Any]:
        try:
            return {"provider": provider, "deleted": _ctx().vault.delete_search_key(provider)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/search/keys/{provider}/test")
    async def test_search_key(provider: str) -> dict[str, Any]:
        pid = provider.strip().lower()
        if pid not in ("serper", "tavily"):
            raise HTTPException(status_code=400, detail="Search provider must be 'serper' or 'tavily'.")
        raw = _ctx().vault.get_search_key(pid)
        if not raw:
            return {"ok": False, "provider": pid, "error": "Key not configured"}
        t0 = time.perf_counter()
        try:
            if pid == "serper":
                from backend.tools.web_search import _try_serper

                rows = await asyncio.to_thread(_try_serper, "latest world news", 2, raw)
            else:
                from backend.tools.web_search import _try_tavily

                rows = await asyncio.to_thread(_try_tavily, "latest world news", 2, raw)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            ctx_store = _ctx().store
            ctx_store.record_api_usage(pid, ok=bool(rows), status_code=200 if rows else None)
            return {"ok": bool(rows), "provider": pid, "latency_ms": ms, "count": len(rows)}
        except Exception as exc:
            _ctx().store.record_api_usage(pid, ok=False, rate_limited=("429" in str(exc)))
            return {
                "ok": False,
                "provider": pid,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error": str(exc)[:180],
            }

    @app.post("/api/keys/{provider}/test")
    async def test_key(provider: str) -> dict[str, Any]:
        ctx = _ctx()
        try:
            pid: ProviderId = validate_provider(provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        res = await ctx.router.test_provider_key(pid)
        ctx.store.record_api_usage(
            pid,
            ok=bool(res.get("ok")),
            status_code=res.get("status_code"),
            rate_limited=(res.get("status_code") == 429),
            remaining_quota=res.get("rate_limit_remaining"),
        )
        return res

    # ------------------------------------------------------------------
    # Settings & Preferences (SQLite WAL + Broadcast)
    # ------------------------------------------------------------------
    @app.get("/api/settings")
    async def get_all_settings() -> dict[str, Any]:
        return {"settings": _ctx().store.get_preferences()}

    @app.patch("/api/settings")
    async def patch_settings(payload: SettingsPatchRequest) -> dict[str, Any]:
        ctx = _ctx()
        updates = {
            k: v
            for k, v in payload.model_dump(exclude_unset=True).items()
            if k in DEFAULT_PREFERENCES
        }
        if "fallback_order" in updates and updates["fallback_order"] is not None:
            try:
                updates["fallback_order"] = [
                    validate_provider(p) for p in updates["fallback_order"]
                ]
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not updates:
            return {"settings": ctx.store.get_preferences()}
        updated = ctx.store.update_preferences(updates)
        ctx.sync_speaker_from_prefs()
        # Hot-swap mic stream immediately when user changes mic, sensitivity or hands-free toggle
        if "mic_sensitivity" in updates and updates["mic_sensitivity"]:
            ctx.listener.vad.apply_sensitivity(str(updates["mic_sensitivity"]))
        if "input_device_name" in updates or "vad_silence_ms" in updates:
            ctx.listener.vad.min_silence_ms = int(updated.get("vad_silence_ms", 480))
            if ctx._hands_free_active:
                ctx.stop_hands_free()
                await asyncio.to_thread(ctx.start_hands_free)
        if "hands_free_enabled" in updates:
            if updated.get("hands_free_enabled"):
                ok, msg_text = await asyncio.to_thread(ctx.start_hands_free)
                await ctx.hub.set_state("idle" if ok else "error", message=msg_text)
            else:
                ctx.stop_hands_free()
                await ctx.hub.set_state("idle", message="Hands-free paused")
        await ctx.hub.broadcast({"type": "settings_updated", "settings": updated})
        gate = await asyncio.to_thread(ctx.compute_setup_gate)
        await ctx.hub.broadcast({"type": "setup_gate", **gate})
        return {"settings": updated, "setup_gate": gate}

    # ------------------------------------------------------------------
    # Tools, Policies & Audit Log
    # ------------------------------------------------------------------
    @app.get("/api/tools")
    async def list_tools() -> dict[str, Any]:
        ctx = _ctx()
        return {
            "policies": ctx.store.get_tool_policies(),
            "tools": ctx.tools.list_tools(),
        }

    @app.patch("/api/tools/{category}")
    async def update_tool_policy(category: str, payload: ToolPolicyPatchRequest) -> dict[str, Any]:
        ctx = _ctx()
        policies = ctx.store.set_tool_policy(category, payload.risk_tier)
        return {"policies": policies}

    @app.get("/api/audit")
    async def list_audit(
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        category: str | None = Query(default=None),
        search: str | None = Query(default=None),
    ) -> dict[str, Any]:
        ctx = _ctx()
        logs = ctx.store.list_audit_logs(
            limit=limit,
            offset=offset,
            category=category,
            search=search,
        )
        return {"logs": logs}

    @app.get("/api/messages")
    async def list_messages(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
        return {"messages": _ctx().store.get_recent_messages(limit=limit)}

    @app.get("/api/analytics/summary")
    async def analytics_summary() -> dict[str, Any]:
        ctx = _ctx()
        data = compute_analytics_summary(ctx.store)
        hw = await detect_hardware_async(
            ollama_url=str(ctx.store.get_preference("ollama_url", settings.ollama_url)),
            client=ctx.http_client,
        )
        data["hardware"] = {
            "gpu_name": hw.gpu.name,
            "gpu_detected": hw.gpu.detected,
            "vram_total_mb": hw.gpu.vram_total_mb,
            "vram_used_mb": hw.ollama.vram_used_mb or 0,
            "vram_free_mb": hw.gpu.vram_free_mb,
            "gpu_processor": hw.ollama.gpu_processor,
            "running_model": hw.ollama.running_model,
            "cpu_cores_physical": hw.cpu_cores_physical,
            "cpu_cores_logical": hw.cpu_cores_logical,
            "stt_threads": hw.recommended_stt_threads,
            "ram_total_gb": hw.ram_total_gb,
            "ram_available_gb": hw.ram_available_gb,
            "ollama_latency_ms": hw.ollama.latency_ms,
        }
        data["circuit_breakers"] = ctx.router.breaker.snapshot()
        return data

    @app.get("/api/analytics/narrative")
    async def analytics_narrative() -> dict[str, Any]:
        """Generate 2-3 fresh, non-repeating analytics summary sentences via local Ollama."""
        ctx = _ctx()
        summary = compute_analytics_summary(ctx.store)
        kpis = summary["kpis"]
        turns = int(kpis.get("total_turns") or 0)
        if turns == 0:
            return {
                "text": "Talk or type to Mama to see live speed, API usage, PC hardware load, and action insights appear here.",
                "source": "empty",
            }
        med_ms = float(kpis.get("typical_wait_ms") or 0)
        med_str = f"{med_ms/1000:.2f} s" if med_ms >= 1000 else f"{int(round(med_ms))} ms"
        fast_pct = kpis.get("fast_offload_pct", 0)
        rel_pct = kpis.get("reliability_pct", 0)
        slow5 = float(kpis.get("slowest_5_ms") or 0)
        slow_str = f"{slow5/1000:.2f} s" if slow5 >= 1000 else f"{int(round(slow5))} ms"
        top_prov = summary["providers"][0]["label"] if summary.get("providers") else "Local"
        top_cat = summary["categories"][0]["category"] if summary.get("categories") else "actions"
        outliers = int(kpis.get("unusual_count") or 0)

        recent = getattr(ctx, "_recent_narratives", [])
        avoid_txt = ""
        if recent:
            avoid_txt = " DO NOT repeat or paraphrase these previous lines: " + " || ".join(recent[-3:])

        ollama_url = str(ctx.store.get_preference("ollama_url", settings.ollama_url)).rstrip("/")
        model = str(ctx.store.get_preference("preferred_local_model") or "llama3.2:3b")
        prompt = (
            f"Write 2-3 crisp, friendly, plain-English sentences summarizing these live Windows assistant stats "
            f"(no bullet points, no markdown, no filler intro): "
            f"{turns} total replies, typical wait {med_str}, slowest 5% {slow_str}, "
            f"{fast_pct}% instant local commands without AI, {rel_pct}% action success rate, "
            f"top engine {top_prov}, busiest category {top_cat}, {outliers} unusual delays."
            f"{avoid_txt}"
        )
        try:
            resp = await ctx.http_client.post(
                f"{ollama_url}/api/chat",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You write crisp, varied 2-sentence usage insights in plain English."},
                        {"role": "user", "content": prompt},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.9, "num_predict": 110},
                },
                timeout=8.0,
            )
            if resp.status_code == 200:
                text = str(((resp.json().get("message") or {}).get("content") or "")).strip().strip('"')
                if text and len(text) > 20 and text not in recent:
                    recent.append(text)
                    ctx._recent_narratives = recent[-6:]
                    return {"text": text, "source": "ollama"}
        except Exception:
            pass

        # Instant non-repeating fallback variations if Ollama is offline or busy
        variants = [
            f"Across {turns} replies, Mama's median response is {med_str}. {fast_pct}% skipped AI altogether for instant PC execution, and {rel_pct}% of actions completed cleanly.",
            f"Your assistant handled {top_cat} most often with {top_prov} leading AI replies. Typical turnaround sits at {med_str} (slowest 5%: {slow_str}), with {outliers} unusual delay(s) logged.",
            f"{rel_pct}% of recorded actions succeeded smoothly while {fast_pct}% ran instantaneously on-device. Overall speed averages around {med_str} typical wait across {turns} sessions.",
            f"Mama kept {fast_pct}% of commands zero-AI instant, leaning primarily on {top_prov} for smart answers. Reliability stands at {rel_pct}% with {med_str} median latency.",
        ]
        idx = getattr(ctx, "_narrative_fallback_idx", 0) % len(variants)
        ctx._narrative_fallback_idx = idx + 1
        pick = variants[idx]
        recent.append(pick)
        ctx._recent_narratives = recent[-6:]
        return {"text": pick, "source": "template"}

    @app.get("/api/analytics/export")
    async def export_analytics_csv(
        table: Literal["turn_metrics", "audit_logs", "session_messages", "api_usage"] = Query(default="turn_metrics"),
    ):
        from datetime import datetime
        from fastapi.responses import Response

        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        csv_text = _ctx().store.export_table_csv(table)
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="mama_{table}_{stamp}.csv"'},
        )

    @app.post("/api/analytics/clear-db")
    async def clear_database_api(payload: ClearDbRequest) -> dict[str, Any]:
        if payload.confirm.strip().upper() != "CLEAR":
            raise HTTPException(
                status_code=400,
                detail="Confirmation failed. Type CLEAR to erase database history.",
            )
        ctx = _ctx()
        deleted = ctx.store.clear_database(include_workspace=payload.include_workspace)
        return {
            "ok": True,
            "deleted": deleted,
            "total_deleted": sum(deleted.values()),
            "include_workspace": payload.include_workspace,
        }

    @app.delete("/api/messages")
    async def clear_messages() -> dict[str, Any]:
        _ctx().store.clear_messages()
        return {"cleared": True}

    # ------------------------------------------------------------------
    # Persistent Memory, Notes, To-Dos & Reminders CRUD
    # ------------------------------------------------------------------
    @app.get("/api/memory")
    async def list_memories_api(q: str | None = Query(default=None)) -> dict[str, Any]:
        return {"memories": _ctx().store.list_memories(query=q)}

    @app.post("/api/memory")
    async def upsert_memory_api(payload: MemoryUpsertRequest) -> dict[str, Any]:
        return {"memory": _ctx().store.remember_fact(payload.key, payload.value)}

    @app.delete("/api/memory/{memory_id}")
    async def delete_memory_api(memory_id: int) -> dict[str, Any]:
        return {"deleted": _ctx().store.delete_memory(memory_id)}

    @app.get("/api/notes")
    async def list_notes_api(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        return {"notes": _ctx().store.list_notes(limit=limit)}

    @app.post("/api/notes")
    async def create_note_api(payload: NoteCreateRequest) -> dict[str, Any]:
        return {"note": _ctx().store.add_note(payload.title, payload.body)}

    @app.delete("/api/notes/{note_id}")
    async def delete_note_api(note_id: int) -> dict[str, Any]:
        return {"deleted": _ctx().store.delete_note(note_id)}

    @app.get("/api/todos")
    async def list_todos_api() -> dict[str, Any]:
        return {"todos": _ctx().store.list_todos(include_done=True)}

    @app.post("/api/todos")
    async def create_todo_api(payload: TodoCreateRequest) -> dict[str, Any]:
        return {"todo": _ctx().store.add_todo(payload.title)}

    @app.patch("/api/todos/{todo_id}")
    async def patch_todo_api(todo_id: int, payload: TodoPatchRequest) -> dict[str, Any]:
        return {"updated": _ctx().store.set_todo_done(todo_id, done=payload.done)}

    @app.delete("/api/todos/{todo_id}")
    async def delete_todo_api(todo_id: int) -> dict[str, Any]:
        return {"deleted": _ctx().store.delete_todo(todo_id)}

    @app.get("/api/reminders")
    async def list_reminders_api() -> dict[str, Any]:
        return {"reminders": _ctx().store.list_reminders(include_fired=False)}

    @app.post("/api/reminders")
    async def create_reminder_api(payload: ReminderCreateRequest) -> dict[str, Any]:
        due_ts = time.time() + (payload.minutes_from_now * 60.0)
        return {"reminder": _ctx().store.add_reminder(payload.text, due_ts=due_ts, language=payload.language)}

    @app.delete("/api/reminders/{reminder_id}")
    async def delete_reminder_api(reminder_id: int) -> dict[str, Any]:
        return {"deleted": _ctx().store.delete_reminder(reminder_id)}

    # ------------------------------------------------------------------
    # Modern Voice Packs & Live Audition Preview
    # ------------------------------------------------------------------
    @app.get("/api/voice/packs")
    async def list_voice_packs() -> dict[str, Any]:
        return {"default_voice": DEFAULT_VOICE, "packs": VOICE_PACKS}

    @app.post("/api/voice/preview")
    async def preview_voice(payload: VoicePreviewRequest) -> dict[str, Any]:
        ctx = _ctx()
        pack = next((p for p in VOICE_PACKS if p["id"] == payload.voice), None)
        sample = payload.text or (
            str(pack["sample"])
            if pack
            else "Hey, I'm Mama. Ready whenever you need me."
        )
        prev_backend = ctx.speaker.backend
        prev_voice, prev_speed, prev_pitch = (
            ctx.speaker.voice,
            ctx.speaker.speed,
            ctx.speaker.pitch_hz,
        )
        ctx.speaker.cancel()
        ctx.speaker.reset_cancel()
        # Match engine to the requested voice ID (offline Piper vs optional Edge-TTS HD)
        target_engine = "edge_tts" if "neural" in payload.voice.lower() else "piper"
        if ctx.speaker.backend.name != target_engine:
            ctx.speaker.backend = create_tts_backend(target_engine)
        ctx.speaker.voice = payload.voice
        ctx.speaker.speed = payload.speed
        ctx.speaker.pitch_hz = payload.pitch_hz
        try:
            await ctx.speaker.speak_text(sample)
            return {"ok": True, "voice": payload.voice, "engine": target_engine, "sample": sample}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Preview failed: {exc}") from exc
        finally:
            ctx.speaker.backend = prev_backend
            ctx.speaker.voice = prev_voice
            ctx.speaker.speed = prev_speed
            ctx.speaker.pitch_hz = prev_pitch

    @app.get("/api/setup/status")
    async def setup_status_api() -> dict[str, Any]:
        return await asyncio.to_thread(get_setup_status)

    @app.get("/api/setup/gate")
    async def setup_gate_api() -> dict[str, Any]:
        return await asyncio.to_thread(_ctx().compute_setup_gate)

    # ------------------------------------------------------------------
    # Personal Voice Match (100% offline NumPy speaker verification)
    # ------------------------------------------------------------------
    @app.get("/api/voice-match/status")
    async def voice_match_status_api() -> dict[str, Any]:
        prefs = _ctx().store.get_preferences()
        prof = prefs.get("voice_match_profile") or {}
        sens = str(prefs.get("voice_match_sensitivity", "balanced"))
        return {
            "enabled": bool(prefs.get("voice_match_enabled", False)),
            "sensitivity": sens,
            "threshold_pct": int(round(SENSITIVITY_THRESHOLDS.get(sens, 0.80) * 100)),
            "enrolled": bool(prof.get("enrolled", False)),
            "sample_count": int(prof.get("sample_count", 0)),
            "target_samples": VM_TARGET_SAMPLES,
            "consistency_pct": float(prof.get("consistency_pct", 0.0)),
        }

    @app.post("/api/voice-match/enroll")
    async def voice_match_enroll_api(reset: bool = False) -> dict[str, Any]:
        ctx = _ctx()
        prev_busy = ctx._busy_processing
        ctx._busy_processing = True
        try:
            audio = await asyncio.to_thread(ctx.listener.capture_utterance_auto)
        finally:
            ctx._busy_processing = prev_busy
        emb = extract_speaker_embedding(audio)
        import numpy as _np

        arr = _np.asarray(audio, dtype=_np.float32).reshape(-1)
        signal_pct = int(round(min(100.0, float(_np.max(_np.abs(arr))) * 100.0))) if arr.size else 0
        if emb is None:
            raise HTTPException(
                status_code=400,
                detail=f"Didn't catch clear speech (peak {signal_pct}%). Speak naturally at your normal pitch — or switch off virtual mics like Camo.",
            )
        prefs = ctx.store.get_preferences()
        existing = [] if reset else ((prefs.get("voice_match_profile") or {}).get("samples") or [])
        if len(existing) >= VM_TARGET_SAMPLES:
            existing = []
        samples = [*existing, emb.tolist()]
        profile = build_profile_from_samples(samples)
        patch: dict[str, Any] = {"voice_match_profile": profile}
        if profile["enrolled"]:
            patch["voice_match_enabled"] = True
        ctx.store.update_preferences(patch)
        return {
            "ok": True,
            "enabled": bool(patch.get("voice_match_enabled", prefs.get("voice_match_enabled", False))),
            "enrolled": profile["enrolled"],
            "sample_count": profile["sample_count"],
            "target_samples": VM_TARGET_SAMPLES,
            "consistency_pct": profile["consistency_pct"],
            "signal_pct": signal_pct,
        }

    @app.post("/api/voice-match/test")
    async def voice_match_test_api() -> dict[str, Any]:
        ctx = _ctx()
        prefs = ctx.store.get_preferences()
        prof = prefs.get("voice_match_profile")
        if not prof or not prof.get("enrolled"):
            raise HTTPException(status_code=400, detail="Enroll 3 voice samples first before testing.")
        prev_busy = ctx._busy_processing
        ctx._busy_processing = True
        try:
            audio = await asyncio.to_thread(ctx.listener.capture_utterance_auto)
        finally:
            ctx._busy_processing = prev_busy
        emb = extract_speaker_embedding(audio)
        import numpy as _np

        arr = _np.asarray(audio, dtype=_np.float32).reshape(-1)
        signal_pct = int(round(min(100.0, float(_np.max(_np.abs(arr))) * 100.0))) if arr.size else 0
        if emb is None:
            raise HTTPException(
                status_code=400,
                detail=f"Didn't catch clear speech (mic peak {signal_pct}%). Say a short sentence like 'Testing my voice now' and try again.",
            )
        sens = str(prefs.get("voice_match_sensitivity", "balanced"))
        matched, sim, thr = verify_voice_match(audio, prof, sensitivity=sens)
        return {
            "ok": True,
            "matched": matched,
            "similarity_pct": int(round(max(0.0, sim) * 100)),
            "threshold_pct": int(round(thr * 100)),
            "signal_pct": signal_pct,
        }

    @app.delete("/api/voice-match")
    async def voice_match_delete_api() -> dict[str, Any]:
        _ctx().store.update_preferences(
            {"voice_match_profile": None, "voice_match_enabled": False}
        )
        return {"ok": True, "deleted": True}

    @app.post("/api/setup/start-ollama")
    async def setup_start_ollama_api() -> dict[str, Any]:
        started = await asyncio.to_thread(ensure_ollama_running_bg)
        return {"ok": started}

    @app.post("/api/setup/install-ollama")
    async def setup_install_ollama_api() -> dict[str, Any]:
        hw = await detect_hardware_async(
            ollama_url=str(_ctx().store.get_preference("ollama_url", settings.ollama_url)),
            client=_ctx().http_client,
        )
        # Never overload low-RAM / integrated-GPU laptops: pick 1B model under 12 GB RAM
        model = "llama3.2:1b" if hw.recommended_tier == "cloud_first" else "llama3.2:3b"
        return start_install_ollama_job(model)

    @app.post("/api/setup/download-whisper")
    async def setup_download_whisper_api() -> dict[str, Any]:
        return start_download_whisper_job()

    @app.post("/api/setup/download-piper/{voice_id}")
    async def setup_download_piper_api(voice_id: str) -> dict[str, Any]:
        try:
            return start_download_piper_job(voice_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/setup/piper/{voice_id}")
    async def setup_delete_piper_api(voice_id: str) -> dict[str, Any]:
        try:
            return {"deleted": delete_piper_voice(voice_id), "voice_id": voice_id}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/setup/jobs/pause")
    async def setup_pause_job_api(body: dict[str, Any]) -> dict[str, Any]:
        key = str(body.get("key") or "").strip()
        if not key:
            raise HTTPException(status_code=400, detail="Missing job key")
        return pause_job(key)

    @app.get("/api/media/sessions")
    async def get_media_sessions_api() -> dict[str, Any]:
        sessions = await list_media_sessions()
        return {"count": len(sessions), "sessions": sessions}

    @app.get("/api/media/browser/status")
    async def browser_extension_status() -> dict[str, Any]:
        return get_browser_bridge().status()

    @app.post("/api/system/open-extension-folder")
    async def open_extension_folder() -> dict[str, Any]:
        import os

        ext_dir = get_extension_dir()
        copied = False
        try:
            import pyperclip

            pyperclip.copy(str(ext_dir))
            copied = True
        except Exception:
            pass
        if ext_dir.exists():
            try:
                os.startfile(str(ext_dir))  # type: ignore[attr-defined]
            except Exception as exc:
                return {"ok": False, "path": str(ext_dir), "error": str(exc)}
        return {"ok": ext_dir.exists(), "path": str(ext_dir), "copied_to_clipboard": copied}

    @app.websocket("/ws/browser-media")
    async def browser_media_ws(ws: WebSocket) -> None:
        bridge = get_browser_bridge()
        await ws.accept()
        bridge.attach(ws, asyncio.get_running_loop())
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                mtype = str(msg.get("type", ""))
                if mtype == "tabs_sync":
                    tabs = msg.get("tabs")
                    if isinstance(tabs, list):
                        bridge.update_tabs(tabs)
                        # Push immediately to Dynamic Island (<10ms, no 2s wait!)
                        asyncio.create_task(_ctx().push_media_update())
                elif mtype == "command_result":
                    cid = str(msg.get("cmd_id", ""))
                    if cid:
                        bridge.resolve_command(cid, msg)
        except (WebSocketDisconnect, _WSDisconnected, RuntimeError):
            pass
        finally:
            bridge.detach(ws)

    @app.post("/api/media/control/{action}")
    async def media_control_api(
        action: Literal[
            "play",
            "pause",
            "play_pause",
            "next",
            "previous",
            "stop",
            "seek_forward",
            "seek_backward",
            "fullscreen",
            "mute_player",
            "mute_on",
            "mute_off",
        ],
        body: MediaControlBody | None = None,
    ) -> dict[str, Any]:
        from backend.tools.desktop_agent import MediaControlArgs, _media_control

        ctx = _ctx()
        target_app = body.target_app if body else None
        tab_id = body.tab_id if body else None
        if target_app:
            ctx._selected_media_app = target_app
        seconds = body.seconds if body else 10
        out = await asyncio.to_thread(
            _media_control,
            MediaControlArgs(action=action, target_app=target_app, tab_id=tab_id, seconds=seconds),
            preferred_app=ctx._selected_media_app,
        )
        asyncio.create_task(ctx.push_media_update())
        return {"ok": bool(out.get("ok")), "action": action, "output": out}

    @app.post("/api/media/focus")
    async def media_focus_api(body: MediaFocusBody) -> dict[str, Any]:
        from backend.tools.desktop_agent import _find_player_window, _force_focus_window

        win, kind = _find_player_window(body.app)
        if win is None:
            return {"ok": False, "error": f"No window found for '{body.app}'."}
        ok = await asyncio.to_thread(_force_focus_window, win)
        return {"ok": ok, "app": body.app, "kind": kind, "window": (win.title or "")[:100]}

    @app.post("/api/quick/screenshot")
    async def quick_screenshot_api() -> dict[str, Any]:
        ctx = _ctx()
        res = await ctx.tools.execute(
            "capture_screen",
            {"monitor_index": 1, "copy_to_clipboard": True},
            provider="island_ui",
        )
        if res.ok:
            await ctx.hub.broadcast({"type": "live_toast", "kind": "capture_screen", "text": "Screenshot → Clipboard", "duration_ms": 2400})
        return {"ok": res.ok, "status": res.status}

    @app.post("/api/quick/volume/{delta}")
    async def quick_volume_api(delta: int) -> dict[str, Any]:
        ctx = _ctx()
        clamped = max(-50, min(50, int(delta)))
        res = await ctx.tools.execute("adjust_volume", {"delta_percent": clamped}, provider="island_ui")
        if res.ok and isinstance(res.output, dict):
            await ctx.hub.broadcast({"type": "live_toast", "kind": "adjust_volume", "text": f"Volume → {res.output['volume_percent']}%", "duration_ms": 1800})
            asyncio.create_task(ctx.push_system_audio())
        return {"ok": res.ok, "output": res.output}

    @app.post("/api/quick/mute-toggle")
    async def quick_mute_toggle_api() -> dict[str, Any]:
        ctx = _ctx()
        cur = await ctx.tools.execute("get_volume", {}, provider="island_ui")
        is_muted = bool(cur.output.get("muted")) if cur.ok and isinstance(cur.output, dict) else False
        res = await ctx.tools.execute("set_mute", {"muted": not is_muted}, provider="island_ui")
        if res.ok:
            await ctx.hub.broadcast({"type": "live_toast", "kind": "set_mute", "text": "Muted" if not is_muted else "Unmuted", "duration_ms": 1800})
            asyncio.create_task(ctx.push_system_audio())
        return {"ok": res.ok, "muted": not is_muted}

    @app.post("/api/quick/show-desktop")
    async def quick_show_desktop_api() -> dict[str, Any]:
        ctx = _ctx()
        res = await ctx.tools.execute("virtual_desktop", {"action": "show_desktop"}, provider="island_ui")
        if res.ok:
            await ctx.hub.broadcast({"type": "live_toast", "kind": "virtual_desktop", "text": "Showing desktop", "duration_ms": 1800})
        return {"ok": res.ok}

    # ------------------------------------------------------------------
    # Phone Link & Cross-Platform Phone Bridge (Android & iPhone)
    # ------------------------------------------------------------------
    @app.get("/api/phone/status")
    async def phone_status_api() -> dict[str, Any]:
        return await asyncio.to_thread(get_phone_status)

    @app.post("/api/phone/notify")
    async def phone_notify_api(body: PhoneNotifyBody) -> dict[str, Any]:
        ctx = _ctx()
        # Deliver to Dynamic Island ONLY while Mama is actively open/connected!
        if not ctx.hub.has_clients():
            return {"ok": False, "delivered": False, "reason": "mama_inactive"}
        ev = make_notification(
            kind=body.kind,
            platform=body.platform,
            sender=body.sender,
            preview=body.preview,
            app=body.app,
            number=body.number,
        )
        await ctx.hub.broadcast({"type": "phone_event", **ev.to_dict()})
        if body.kind == "call":
            await asyncio.to_thread(play_wake_chime)
        return {"ok": True, "delivered": True, "event": ev.to_dict()}

    @app.post("/api/phone/call")
    async def phone_call_api(body: PhoneCallBody) -> dict[str, Any]:
        return await asyncio.to_thread(place_call, body.target)

    @app.post("/api/phone/sms")
    async def phone_sms_api(body: PhoneSmsBody) -> dict[str, Any]:
        return await asyncio.to_thread(send_sms, body.target, body.body)

    @app.post("/api/phone/open")
    async def phone_open_api() -> dict[str, Any]:
        return await asyncio.to_thread(open_phone_link)

    @app.post("/api/phone/call-action/{action}")
    async def phone_call_action_api(action: str) -> dict[str, Any]:
        return await asyncio.to_thread(control_phone_call, action)

    @app.post("/api/quick/open-setting/{page}")
    async def quick_open_setting_api(page: str) -> dict[str, Any]:
        from backend.tools.desktop_agent import SETTINGS_URIS

        if page not in SETTINGS_URIS:
            raise HTTPException(status_code=400, detail=f"Unknown settings page: {page}")
        res = await _ctx().tools.execute("open_system_setting", {"page": page}, provider="settings_ui")
        return {"ok": res.ok}

    # ------------------------------------------------------------------
    # Realtime Voice WebSocket (Multi-window Dashboard + Dynamic Island)
    # ------------------------------------------------------------------
    @app.websocket("/ws/voice")
    async def voice_ws(ws: WebSocket) -> None:
        ctx = _ctx()
        await ctx.hub.connect(ws)
        gate = await asyncio.to_thread(ctx.compute_setup_gate)
        await ws.send_json({"type": "setup_gate", **gate})
        # Hydrate connecting Dynamic Island immediately with current Now Playing media & system audio
        last_media = getattr(ctx, "_last_media_dict", None)
        if last_media and last_media.get("active"):
            await ws.send_json({"type": "media_state", **last_media})
        await ctx.push_system_audio()
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    await ws.send_json({"type": "error", "message": "Invalid JSON message."})
                    continue

                action = str(msg.get("type", "")).lower()
                if action == "ping":
                    await ws.send_json({"type": "pong", "ts": time.time()})
                elif action == "ptt_start":
                    gate = await asyncio.to_thread(ctx.compute_setup_gate)
                    if not gate["complete"]:
                        await ws.send_json({"type": "setup_gate", **gate})
                        await ws.send_json({"type": "setup_required", **gate})
                        continue
                    await ctx.interrupt_active_turn()
                    ok, msg_text = ctx.start_ptt_capture()
                    if ok:
                        await ctx.hub.set_state("listening", message=msg_text or "Listening…")
                    else:
                        await ctx.hub.set_state("error", message=msg_text)
                        await ctx.hub.broadcast({"type": "error", "message": msg_text})
                elif action == "ptt_stop":
                    transcript = str(msg.get("text", "")).strip()
                    speak = bool(msg.get("speak", True))
                    if transcript:
                        if ctx._mic_stream_active:
                            ctx.listener.stop_ptt()
                            ctx.listener.stop_stream()
                            ctx._mic_stream_active = False
                        await ctx.handle_prompt(transcript, speak=speak)
                    else:
                        await ctx.stop_ptt_and_transcribe(speak=speak)
                elif action == "barge_in":
                    await ctx.interrupt_active_turn()
                    if not ctx._hands_free_active and ctx._mic_stream_active:
                        ctx.listener.stop_ptt()
                        ctx.listener.stop_stream()
                        ctx._mic_stream_active = False
                    await ctx.hub.set_state("idle", message="Interrupted")
                elif action == "set_hands_free":
                    enable = bool(msg.get("enabled", True))
                    updated = ctx.store.update_preferences({"hands_free_enabled": enable})
                    if enable:
                        ok, msg_text = await asyncio.to_thread(ctx.start_hands_free)
                        await ctx.hub.set_state("idle" if ok else "error", message=msg_text)
                    else:
                        ctx.stop_hands_free()
                        await ctx.hub.set_state("idle", message="Hands-free paused")
                    await ctx.hub.broadcast({"type": "settings_updated", "settings": updated})
                elif action == "text_prompt":
                    text = str(msg.get("text", "")).strip()
                    await ctx.handle_prompt(text, speak=bool(msg.get("speak", False)))
                elif action == "confirm_response":
                    cid = str(msg.get("id", ""))
                    approved = bool(msg.get("approved", False))
                    ctx.tools.resolve_confirmation(cid, approved)
                elif action == "set_mode":
                    mode = str(msg.get("routing_mode", ""))
                    if mode in ("auto_hybrid", "force_local", "cloud_first"):
                        updated = ctx.store.update_preferences({"routing_mode": mode})
                        await ctx.hub.broadcast({"type": "settings_updated", "settings": updated})
                elif action == "select_media_player":
                    sel = str(msg.get("app") or "").strip()
                    ctx._selected_media_app = sel or None
                elif action == "set_app_volume":
                    from backend.tools.windows_os import set_app_volume

                    v_app = str(msg.get("app") or "").strip()
                    v_level = max(0, min(100, int(msg.get("level_percent") if msg.get("level_percent") is not None else 80)))

                    async def _run_av() -> None:
                        try:
                            out = await asyncio.to_thread(set_app_volume, v_app, v_level)
                            if not out.get("ok"):
                                print(f"[MediaWS] set_app_volume ({v_app}, {v_level}%) failed: {out}", flush=True)
                            await ctx.push_media_update()
                        except Exception as exc:
                            print(f"[MediaWS] set_app_volume error: {exc}", flush=True)

                    asyncio.create_task(_run_av())
                elif action == "media_control":
                    from backend.tools.desktop_agent import MediaControlArgs, _media_control

                    m_action = str(msg.get("action", "play_pause"))
                    target_app = msg.get("target_app")
                    raw_tab_id = msg.get("tab_id")
                    tab_id = int(raw_tab_id) if isinstance(raw_tab_id, (int, float)) else None
                    if target_app:
                        ctx._selected_media_app = str(target_app)
                    seconds = int(msg.get("seconds") or 10)

                    async def _run_mc() -> None:
                        try:
                            out = await asyncio.to_thread(
                                _media_control,
                                MediaControlArgs(
                                    action=m_action,  # type: ignore[arg-type]
                                    target_app=str(target_app) if target_app else None,
                                    tab_id=tab_id,
                                    seconds=max(1, min(600, seconds)),
                                ),
                                preferred_app=ctx._selected_media_app,
                            )
                            await ctx.push_media_update()
                            if not out.get("ok"):
                                print(f"[MediaWS] {m_action} ({target_app}) failed: {out}", flush=True)
                        except Exception as exc:
                            print(f"[MediaWS] error: {exc}", flush=True)

                    asyncio.create_task(_run_mc())
                else:
                    await ws.send_json({"type": "error", "message": f"Unknown action '{action}'."})
        except (WebSocketDisconnect, _WSDisconnected, RuntimeError):
            pass
        finally:
            await ctx.hub.disconnect(ws)

    return app


app = create_app()
