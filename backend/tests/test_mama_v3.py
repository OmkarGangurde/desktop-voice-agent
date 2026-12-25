"""Tests for Mama v3 tools, multilingual fast intents, GPU prefs, and CRUD API."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.main import RuntimeContext, create_app
from backend.memory.store import AppStore
from backend.system.hardware import _parse_ollama_ps
from backend.tools.assistant_state import register_assistant_state_tools
from backend.tools.desktop_agent import register_desktop_tools
from backend.tools.fast_intent import match_fast_intent
from backend.tools.files_dev import register_files_dev_tools
from backend.tools.registry import ToolRegistry
from backend.tools.web_search import _validate_http_url, register_web_tools


def test_multilingual_fast_intents() -> None:
    assert match_fast_intent("volume 40").tool_name == "set_volume"
    assert match_fast_intent("set brightness to 70").tool_name == "set_brightness"
    assert match_fast_intent("pause music").tool_name == "media_control"
    assert match_fast_intent("next song").args == {"action": "next", "target_app": None}

    hi = match_fast_intent("क्रोम खोलो")
    assert hi is not None and hi.tool_name == "open_app" and hi.args["app_name"] == "chrome"

    hi_date = match_fast_intent("आज की तारीख क्या है")
    assert hi_date is not None and hi_date.tool_name == "get_date" and "है।" in hi_date.spoken_reply

    mr_date = match_fast_intent("आजची तारीख काय आहे")
    assert mr_date is not None and mr_date.tool_name == "get_date" and "आहे." in mr_date.spoken_reply

    mr = match_fast_intent("आवाज 50")
    assert mr is not None and mr.tool_name == "set_volume" and mr.args["level_percent"] == 50

    te = match_fast_intent("మ్యూట్ చేయి")
    assert te is not None and te.tool_name == "set_mute" and te.args["muted"] is True

    te_time = match_fast_intent("సమయం ఎంత")
    assert te_time is not None and te_time.tool_name == "get_time"


def test_web_url_validation() -> None:
    assert _validate_http_url("example.com") == "https://example.com"
    assert _validate_http_url("http://localhost:8000/api") == "http://localhost:8000/api"
    with pytest.raises(ValueError):
        _validate_http_url("javascript:alert(1)")
    with pytest.raises(ValueError):
        _validate_http_url("file:///C:/Windows/System32/cmd.exe")


def test_qwen_chat_style_web_intent_and_tool_filter(tmp_path: Path) -> None:
    from backend.main import _select_relevant_tools
    from backend.tools.web_search import clean_search_query, should_perform_web_search

    assert should_perform_web_search("Baba, give me latest news updates.") is True
    assert should_perform_web_search("today weather in Pune") is True
    assert should_perform_web_search("ताज़ा खबर बताओ") is True
    assert should_perform_web_search("hi") is False
    assert should_perform_web_search("how are you") is False
    assert clean_search_query("Baba, give me latest news updates.") == "latest news updates"

    store = AppStore(db_path=tmp_path / "filter.sqlite")
    reg = ToolRegistry(store=store)
    register_files_dev_tools(reg)
    register_desktop_tools(reg)
    # Brightness prompt must NOT attach unrelated file-reading tools (prevents 3B refusals!)
    vol_tools = _select_relevant_tools(reg, "set brightness to 70")
    names = {t["function"]["name"] for t in vol_tools}
    assert "set_brightness" in names
    assert "read_text_file" not in names
    store.close()


def test_parse_ollama_ps() -> None:
    name, proc, vram_mb = _parse_ollama_ps(
        {"models": [{"name": "qwen2.5:3b", "size": 2_000_000_000, "size_vram": 2_000_000_000}]}
    )
    assert name == "qwen2.5:3b"
    assert proc == "100% GPU"
    assert vram_mb == round(2_000_000_000 / (1024 * 1024))


def test_tool_registrations_and_destructive_guards(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "tools.sqlite")
    reg = ToolRegistry(store=store)
    register_web_tools(reg)
    register_desktop_tools(reg)
    register_files_dev_tools(reg)
    register_assistant_state_tools(reg, store=store)

    names = {t["name"] for t in reg.list_tools()}
    for expected in (
        "web_search",
        "fetch_webpage",
        "open_url",
        "list_open_windows",
        "manage_window",
        "set_brightness",
        "media_control",
        "find_files",
        "list_recent_downloads",
        "read_text_file",
        "organize_downloads",
        "open_project",
        "git_status",
        "remember_fact",
        "recall_facts",
        "save_note",
        "list_notes",
        "set_reminder",
        "list_reminders",
        "delete_reminder",
        "add_todo",
        "list_todos",
        "complete_todo",
        "read_clipboard",
        "write_clipboard",
    ):
        assert expected in names

    org = reg.get("organize_downloads")
    assert org is not None and org.destructive is True
    store.close()


def test_store_memory_notes_todos_reminders_crud(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "state.sqlite")
    mem = store.remember_fact("name", "Omkar")
    assert mem["value"] == "Omkar"
    assert len(store.list_memories("omkar")) == 1
    assert store.delete_memory(mem["id"]) is True

    note = store.add_note("Meeting", "Discuss Mama v3")
    assert len(store.list_notes()) == 1
    assert store.delete_note(note["id"]) is True

    todo = store.add_todo("Ship v3")
    assert store.set_todo_done(todo["id"], True) is True
    assert store.list_todos()[0]["done"] is True
    assert store.delete_todo(todo["id"]) is True

    past = store.add_reminder("Drink water", due_ts=time.time() - 5, language="hi")
    due = store.pop_due_reminders()
    assert len(due) == 1 and due[0]["id"] == past["id"]
    assert store.pop_due_reminders() == []
    store.close()


def test_api_v3_endpoints(tmp_path: Path) -> None:
    ctx = RuntimeContext()
    ctx.store = AppStore(db_path=tmp_path / "api.sqlite")
    app = create_app(runtime=ctx)
    with TestClient(app) as client:
        r = client.post("/api/memory", json={"key": "city", "value": "Pune"})
        assert r.status_code == 200
        mid = r.json()["memory"]["id"]
        assert len(client.get("/api/memory").json()["memories"]) == 1
        assert client.delete(f"/api/memory/{mid}").json()["deleted"] is True

        t = client.post("/api/todos", json={"title": "Test GPU"})
        tid = t.json()["todo"]["id"]
        assert client.patch(f"/api/todos/{tid}", json={"done": True}).json()["updated"] is True
        assert client.delete(f"/api/todos/{tid}").json()["deleted"] is True

        rem = client.post("/api/reminders", json={"text": "Break", "minutes_from_now": 5})
        rid = rem.json()["reminder"]["id"]
        assert len(client.get("/api/reminders").json()["reminders"]) == 1
        assert client.delete(f"/api/reminders/{rid}").json()["deleted"] is True

        n = client.post("/api/notes", json={"title": "Idea", "body": "Voice pack"})
        nid = n.json()["note"]["id"]
        assert len(client.get("/api/notes").json()["notes"]) == 1
        assert client.delete(f"/api/notes/{nid}").json()["deleted"] is True

        with patch("backend.main.apply_dedicated_gpu_preference", return_value={"ok": True, "updated": []}):
            gp = client.post("/api/system/gpu-prefer")
            assert gp.status_code == 200 and gp.json()["ok"] is True

        # Analytics summary endpoint computes real quantiles & reliability metrics
        ctx.store.add_message("user", "hello")
        ctx.store.add_message("assistant", "hi", provider="local_fast", latency_ms=5)
        ctx.store.add_message("user", "आज की खबर")
        ctx.store.add_message("assistant", "ये रहीं खबरें", provider="ollama", latency_ms=420)
        ctx.store.record_audit("web_search", "auto", "ok", category="web", duration_ms=310)
        ctx.store.record_audit("run_powershell", "ask", "cancelled", category="powershell", duration_ms=0)
        ctx.store.record_turn_metric(stt_ms=120, search_ms=300, llm_ttft_ms=420, total_ms=840, provider="gemini", cpu_pct=18.5, ram_used_pct=62.0)
        ctx.store.record_api_usage("gemini", ok=True, status_code=200)
        an = client.get("/api/analytics/summary")
        assert an.status_code == 200
        body = an.json()
        assert body["kpis"]["total_turns"] == 2
        assert body["kpis"]["fast_offload_pct"] == 50.0
        # Cancelled actions do NOT unfairly lower reliability %!
        assert body["kpis"]["reliability_pct"] == 100.0
        assert body["kpis"]["cancelled_count"] == 1
        assert body["kpis"]["typical_wait_ms"] == 212.5
        assert len(body["latency_histogram"]) == 6
        assert len(body["api_usage"]) == 4
        assert len(body["step_breakdown"]) == 1
        assert len(body["hardware_history"]) == 1
        assert body["archive"]["counts"]["turn_metrics"] == 1
        csv_resp = client.get("/api/analytics/export?table=turn_metrics")
        assert csv_resp.status_code == 200
        assert "stt_ms" in csv_resp.text and "gemini" in csv_resp.text

        # Safe Clear DB guard: rejects wrong confirmation, clears logs on exact CLEAR
        bad = client.post("/api/analytics/clear-db", json={"confirm": "nope"})
        assert bad.status_code == 400
        ctx.store.remember_fact("keep_me", "yes")
        ok = client.post("/api/analytics/clear-db", json={"confirm": "CLEAR", "include_workspace": False})
        assert ok.status_code == 200 and ok.json()["ok"] is True
        assert ctx.store.list_turn_metrics() == []
        assert ctx.store.list_audit_logs() == []
        assert len(ctx.store.list_memories()) == 1  # workspace preserved when unchecked
        ok2 = client.post("/api/analytics/clear-db", json={"confirm": "CLEAR", "include_workspace": True})
        assert ok2.status_code == 200 and ctx.store.list_memories() == []
    ctx.store.close()
