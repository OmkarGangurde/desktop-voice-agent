"""Tests for the Mama Media Bridge MV3 browser extension WS backend & merging."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.main import ConnectionHub, RuntimeContext, create_app
from backend.memory.store import AppStore
from backend.router.llm_router import HybridLLMRouter
from backend.system.browser_bridge import BrowserMediaBridge, get_extension_dir
from backend.system.media_session import _merge_media_sessions
from backend.system.secrets import SecretVault
from backend.tools.registry import ToolRegistry


def test_extension_bundle_files_exist() -> None:
    ext = get_extension_dir()
    assert ext.exists()
    for fname in ("manifest.json", "background.js", "content.js", "popup.html", "popup.js", "README.md"):
        assert (ext / fname).exists(), f"Missing {fname} in {ext}"
    manifest = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    assert manifest["name"] == "Mama Media Bridge"


def test_merge_media_sessions_prefers_browser_ext_and_dedupes() -> None:
    ext = [
        {"active": True, "playing": True, "app": "YouTube", "title": "Arijit Singh Live", "source": "browser_ext", "position_sec": 42, "duration_sec": 240}
    ]
    gsmtc = [
        {"active": True, "playing": True, "app": "Chrome", "title": "Arijit Singh Live", "source": "gsmtc", "position_sec": 42, "duration_sec": 240}
    ]
    windows = [
        {"active": True, "playing": True, "app": "VLC", "title": "The Lunchbox (2013)", "source": "window"},
        {"active": True, "playing": False, "app": "YouTube", "title": "YouTube (browse)", "source": "window"},
    ]
    merged = _merge_media_sessions(ext, gsmtc, windows)
    assert len(merged) == 2
    assert merged[0]["source"] == "browser_ext"
    assert merged[0]["app"] == "YouTube"
    assert merged[1]["app"] == "VLC"


def test_browser_media_ws_sync_and_status(tmp_path: Path) -> None:
    ctx = RuntimeContext.__new__(RuntimeContext)
    ctx.started_at = 0.0
    ctx.store = AppStore(db_path=tmp_path / "ext.sqlite")
    ctx.vault = SecretVault(service_name="ExtTestVault")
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
    ctx._last_media_dict = {"active": False}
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

    app = create_app(runtime=ctx)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/browser-media") as ws:
            ws.send_json(
                {
                    "type": "tabs_sync",
                    "tabs": [
                        {
                            "tab_id": 7,
                            "active": True,
                            "playing": True,
                            "app": "YouTube",
                            "title": "Lofi Beats",
                            "artist": "Lofi Girl",
                            "position_sec": 12.5,
                            "duration_sec": 180.0,
                        }
                    ],
                }
            )
            st = client.get("/api/media/browser/status").json()
            assert st["connected"] is True
            assert st["tabs_count"] == 1
            assert st["tabs"][0]["title"] == "Lofi Beats"
