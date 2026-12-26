"""Integration tests for FastAPI REST /api/* & multi-client /ws/voice hub."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.main import RuntimeContext, create_app
from backend.memory.store import AppStore
from backend.router.llm_router import HybridLLMRouter, RouterEvent
from backend.system.hardware import GPUInfo, HardwareProfile, OllamaInfo
from backend.system.secrets import SecretVault


class _MemKeyring:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, name: str) -> str | None:
        return self.data.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.data[(service, name)] = value

    def delete_password(self, service: str, name: str) -> None:
        self.data.pop((service, name), None)


def _fake_hw() -> HardwareProfile:
    return HardwareProfile(
        os_name="Windows",
        os_version="10.0.26300",
        architecture="AMD64",
        python_version="3.12.10",
        cpu_name="i7-12700H",
        cpu_cores_physical=14,
        cpu_cores_logical=20,
        avx2_supported=True,
        ram_total_gb=16.0,
        ram_available_gb=8.0,
        gpu=GPUInfo(detected=True, name="RTX 3050 Ti", vram_total_mb=4096, vram_free_mb=3900),
        ollama=OllamaInfo(reachable=False),
        recommended_tier="hybrid",
        effective_tier="cloud_first",
        recommended_local_model="qwen3:4b",
        recommended_stt_model="base.en",
        recommended_stt_threads=6,
        recommended_vad_silence_ms=420,
    )


def _make_runtime(tmp_path: Path) -> RuntimeContext:
    ctx = RuntimeContext.__new__(RuntimeContext)
    ctx.started_at = 0.0
    ctx.store = AppStore(db_path=tmp_path / "api.sqlite")
    ctx.vault = SecretVault(service_name="ApiTestVault")
    ctx.http_client = httpx.AsyncClient()
    ctx.router = HybridLLMRouter(vault=ctx.vault, client=ctx.http_client)
    from backend.audio.speaker import NullTTSBackend, SpeakerEngine
    from backend.main import ConnectionHub
    from backend.tools.registry import ToolRegistry
    from backend.tools.screen_vision import register_vision_tools
    from backend.tools.windows_os import register_windows_tools

    ctx.tools = ToolRegistry(store=ctx.store)
    ctx.hub = ConnectionHub()
    ctx.speaker = SpeakerEngine(backend=NullTTSBackend())
    ctx._active_cancel = None
    ctx._active_task = None
    ctx._loop = None
    ctx._mic_stream_active = False
    ctx._hands_free_active = False
    ctx._last_speaking_end_monotonic = 0.0
    ctx._busy_processing = False
    from backend.audio.listener import VoiceListener, WhisperTranscriber

    ctx.listener = VoiceListener()
    ctx.transcriber = WhisperTranscriber()
    register_windows_tools(ctx.tools)
    register_vision_tools(ctx.tools)
    return ctx


def test_rest_keys_settings_tools_and_hardware(tmp_path: Path) -> None:
    mem = _MemKeyring()
    ctx = _make_runtime(tmp_path)
    app = create_app(runtime=ctx)

    with (
        patch("backend.system.secrets.keyring.get_password", mem.get_password),
        patch("backend.system.secrets.keyring.set_password", mem.set_password),
        patch("backend.system.secrets.keyring.delete_password", mem.delete_password),
        patch("backend.main.detect_hardware_async", return_value=_fake_hw()),
    ):
        with TestClient(app) as client:
            assert client.get("/api/health").json()["status"] == "ok"

            hw = client.get("/api/system/hardware").json()
            assert hw["recommended_tier"] == "hybrid"
            assert "input_devices" in hw

            # Save key -> response returns ONLY masked preview
            res = client.post(
                "/api/keys",
                json={"provider": "groq", "api_key": "gsk_supersecretkey9876"},
            )
            assert res.status_code == 200
            assert "gsk_supersecretkey9876" not in res.text
            assert res.json()["key"]["preview"] == "gsk_...9876"

            keys = client.get("/api/keys").json()["keys"]
            assert "gsk_supersecretkey9876" not in str(keys)

            # Settings validation rejects invalid provider in fallback_order
            bad = client.patch("/api/settings", json={"fallback_order": ["groq", "bogus"]})
            assert bad.status_code == 400

            good = client.patch("/api/settings", json={"island_position": "bottom_center"})
            assert good.status_code == 200
            assert good.json()["settings"]["island_position"] == "bottom_center"

            # Tools listing includes destructive guard
            tools = client.get("/api/tools").json()["tools"]
            ps_tool = next(t for t in tools if t["name"] == "run_powershell")
            assert ps_tool["destructive"] is True
            assert ps_tool["effective_risk"] == "ask"

            # Delete key
            assert client.delete("/api/keys/groq").json()["deleted"] is True
    ctx.store.close()


def test_ws_voice_syncs_multiple_windows(tmp_path: Path) -> None:
    mem = _MemKeyring()
    ctx = _make_runtime(tmp_path)
    app = create_app(runtime=ctx)

    async def fake_stream(*_args, **_kwargs):
        yield RouterEvent(type="provider_selected", provider="groq", model="llama-3.3-70b-versatile", text="Groq")
        yield RouterEvent(type="token", provider="groq", text="Hello ", latency_ms=42.0)
        yield RouterEvent(type="token", provider="groq", text="world!", latency_ms=42.0)
        yield RouterEvent(type="done", provider="groq", latency_ms=42.0)

    with (
        patch("backend.system.secrets.keyring.get_password", mem.get_password),
        patch("backend.system.secrets.keyring.set_password", mem.set_password),
        patch("backend.system.secrets.keyring.delete_password", mem.delete_password),
        patch("backend.main.detect_hardware_async", return_value=_fake_hw()),
        patch.object(
            ctx,
            "compute_setup_gate",
            return_value={
                "complete": True,
                "onboarding_completed": True,
                "ai_ready": True,
                "stt_ready": True,
                "voice_ready": True,
                "missing": [],
                "message": "ok",
            },
        ),
        patch.object(ctx.router, "stream_chat", side_effect=fake_stream),
    ):
        with TestClient(app) as client:
            with client.websocket_connect("/ws/voice") as ws_dash, client.websocket_connect("/ws/voice") as ws_island:
                assert ws_dash.receive_json()["state"] == "idle"
                assert ws_island.receive_json()["state"] == "idle"
                assert ws_dash.receive_json()["type"] == "setup_gate"
                assert ws_island.receive_json()["type"] == "setup_gate"

                ws_dash.send_json({"type": "text_prompt", "text": "Hi", "speak": False})

                dash_events = []
                island_events = []
                for _ in range(12):
                    ev1 = ws_dash.receive_json()
                    ev2 = ws_island.receive_json()
                    dash_events.append(ev1)
                    island_events.append(ev2)
                    if ev1.get("type") == "state_change" and ev1.get("state") == "idle":
                        break

                assert any(e.get("type") == "assistant_done" and e.get("text") == "Hello world!" for e in dash_events)
                assert any(e.get("type") == "assistant_done" and e.get("text") == "Hello world!" for e in island_events)
    ctx.store.close()
