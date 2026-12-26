"""Unit tests for the first-run setup verification gate."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

import backend.main as main_mod
from backend.memory.store import AppStore


class _EmptyVault:
    def get_key(self, _provider: str) -> str | None:
        return None


def test_setup_gate_blocks_until_onboarding_ai_and_voice_ready(tmp_path: Path, monkeypatch: Any) -> None:
    store = AppStore(db_path=tmp_path / "gate.sqlite")
    ctx = main_mod.RuntimeContext()
    ctx.store = store
    ctx.vault = _EmptyVault()  # type: ignore[assignment]

    # Case 1: Fresh install (onboarding_completed=False, no Ollama/Gemini, no Piper)
    monkeypatch.setattr(
        main_mod,
        "get_setup_status",
        lambda: {"has_recommended_llm": False, "ollama_models": [], "whisper_base_present": False, "piper_installed_count": 0},
    )
    g1 = ctx.compute_setup_gate()
    assert g1["complete"] is False
    assert len(g1["missing"]) == 3

    # Case 2: Onboarding done + Ollama + Piper ready -> complete!
    store.update_preferences({"onboarding_completed": True, "tts_engine": "piper"})
    monkeypatch.setattr(
        main_mod,
        "get_setup_status",
        lambda: {"has_recommended_llm": True, "ollama_models": ["llama3.2:3b"], "whisper_base_present": True, "piper_installed_count": 1},
    )
    g2 = ctx.compute_setup_gate()
    assert g2["complete"] is True
    assert g2["missing"] == []

    # Case 3: Hands-free & handle_prompt refuse to run when setup is incomplete
    store.update_preferences({"onboarding_completed": False})
    monkeypatch.setattr(
        main_mod,
        "get_setup_status",
        lambda: {"has_recommended_llm": False, "ollama_models": [], "whisper_base_present": False, "piper_installed_count": 0},
    )
    ok, msg = ctx.start_hands_free()
    assert ok is False
    assert "Complete setup" in (msg or "")

    sent: list[dict[str, Any]] = []

    async def _fake_broadcast(payload: dict[str, Any]) -> None:
        sent.append(payload)

    monkeypatch.setattr(ctx.hub, "broadcast", _fake_broadcast)
    asyncio.run(ctx.handle_prompt("open youtube", speak=False))
    assert any(m.get("type") == "setup_required" for m in sent)


def test_setup_gate_endpoint_available() -> None:
    app = main_mod.create_app()
    with TestClient(app) as client:
        r = client.get("/api/setup/gate")
        assert r.status_code == 200
        body = r.json()
        assert "complete" in body
        assert "missing" in body
        assert "ai_ready" in body
        assert "voice_ready" in body
