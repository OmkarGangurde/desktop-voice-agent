"""Unit & API tests for Mama v6: key reveal, media session parsing, tool selection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import ConnectionHub, RuntimeContext, _select_relevant_tools, create_app
from backend.memory.store import AppStore
from backend.router.llm_router import HybridLLMRouter
from backend.system.media_session import _friendly_app_name, _normalize_playback_status
from backend.system.secrets import SecretVault
from backend.tools.registry import ToolRegistry
from backend.tools.web_search import _validate_http_url, register_web_tools
from backend.tools.desktop_agent import register_desktop_tools


class _MemKeyring:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, name: str) -> str | None:
        return self.data.get((service, name))

    def set_password(self, service: str, name: str, value: str) -> None:
        self.data[(service, name)] = value

    def delete_password(self, service: str, name: str) -> None:
        self.data.pop((service, name), None)


def _make_runtime(tmp_path: Path) -> RuntimeContext:
    ctx = RuntimeContext.__new__(RuntimeContext)
    ctx.started_at = 0.0
    ctx.store = AppStore(db_path=tmp_path / "v6.sqlite")
    ctx.vault = SecretVault(service_name="V6TestVault")
    ctx.http_client = httpx.AsyncClient()
    ctx.router = HybridLLMRouter(vault=ctx.vault, client=ctx.http_client)
    ctx.tools = ToolRegistry(store=ctx.store)
    ctx.hub = ConnectionHub()
    ctx._active_cancel = None
    ctx._active_task = None
    ctx._loop = None
    ctx._mic_stream_active = False
    ctx._hands_free_active = False
    ctx._last_speaking_end_monotonic = 0.0
    ctx._follow_up_until_monotonic = 0.0
    ctx._busy_processing = False
    ctx._reminder_task = None
    ctx._live_activity_task = None
    ctx._last_media_dict = {"active": False, "playing": False, "title": "", "artist": "", "app": ""}
    ctx._last_reminder_key = ""

    class _DummySpeaker:
        is_speaking = False
        voice = "en-US-AvaMultilingualNeural"
        speed = 1.0
        pitch_hz = 0
        def cancel(self) -> None: pass
        def reset_cancel(self) -> None: pass

    ctx.speaker = _DummySpeaker()  # type: ignore[assignment]
    ctx.sync_speaker_from_prefs = lambda: None  # type: ignore[method-assign]
    ctx.stop_hands_free = lambda: None  # type: ignore[method-assign]
    register_web_tools(ctx.tools)
    register_desktop_tools(ctx.tools)
    return ctx


def test_key_reveal_loopback_endpoints(tmp_path: Path) -> None:
    mem = _MemKeyring()
    with patch("backend.system.secrets.keyring", mem):
        ctx = _make_runtime(tmp_path)
        app = create_app(runtime=ctx)
        with TestClient(app) as client:
            r_save = client.post("/api/keys", json={"provider": "gemini", "api_key": "AIzaSecret12345"})
            assert r_save.status_code == 200
            r_rev = client.get("/api/keys/gemini/reveal")
            assert r_rev.status_code == 200
            assert r_rev.json() == {"provider": "gemini", "configured": True, "api_key": "AIzaSecret12345"}

            r_ss = client.post("/api/search/keys", json={"provider": "serper", "api_key": "serperKey999"})
            assert r_ss.status_code == 200
            r_sr = client.get("/api/search/keys/serper/reveal")
            assert r_sr.status_code == 200
            assert r_sr.json() == {"provider": "serper", "configured": True, "api_key": "serperKey999"}


def test_media_session_helpers() -> None:
    assert _friendly_app_name("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify") == "Spotify"
    assert _friendly_app_name("Chrome") == "Chrome"
    assert _friendly_app_name("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic") == "Media Player"
    assert _normalize_playback_status(4) is True
    assert _normalize_playback_status(5) is False


def test_tool_selection_includes_web_and_windows_categories(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "tools.sqlite")
    reg = ToolRegistry(store=store)
    register_web_tools(reg)
    register_desktop_tools(reg)

    web_tools = {t["function"]["name"] for t in _select_relevant_tools(reg, "open youtube on chrome")}
    assert "open_url" in web_tools

    win_tools = {t["function"]["name"] for t in _select_relevant_tools(reg, "switch to next virtual desktop")}
    assert "virtual_desktop" in win_tools

    set_tools = {t["function"]["name"] for t in _select_relevant_tools(reg, "open bluetooth settings")}
    assert "open_system_setting" in set_tools

    with pytest.raises(ValueError):
        _validate_http_url("javascript:alert(1)")
    with pytest.raises(ValueError):
        _validate_http_url("file:///C:/Windows/System32/cmd.exe")
