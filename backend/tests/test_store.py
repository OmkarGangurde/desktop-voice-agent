"""Unit tests for backend.memory.store."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.memory.store import AppStore, redact_args


def test_redact_args_nested() -> None:
    sample = {
        "app": "notepad",
        "api_key": "gsk_secret",
        "nested": {"password": "pw", "safe": 42},
    }
    redacted = redact_args(sample)
    assert redacted == {
        "app": "notepad",
        "api_key": "[REDACTED]",
        "nested": {"password": "[REDACTED]", "safe": 42},
    }


def test_store_preferences_cache_and_validation(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "test.sqlite")
    try:
        prefs = store.get_preferences()
        assert prefs["island_position"] == "top_center"
        assert prefs["routing_mode"] == "auto_hybrid"

        updated = store.update_preferences(
            {"island_position": "bottom_center", "reduced_motion": True}
        )
        assert updated["island_position"] == "bottom_center"
        assert updated["reduced_motion"] is True

        # Returned dicts are copies (mutating caller copy must not corrupt cache)
        updated["island_position"] = "tray_only"
        assert store.get_preference("island_position") == "bottom_center"

        with pytest.raises(ValueError):
            store.update_preferences({"nonexistent_key": 123})
    finally:
        store.close()


def test_store_policies_audit_and_memory(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "test.sqlite")
    try:
        # Tool policies
        policies = store.get_tool_policies()
        assert policies["powershell"] == "ask"
        policies = store.set_tool_policy("powershell", "disabled")
        assert policies["powershell"] == "disabled"
        with pytest.raises(ValueError):
            store.set_tool_policy("apps", "yolo")  # type: ignore[arg-type]

        # Audit logs redact secrets and support search/filter
        store.record_audit(
            "run_powershell",
            "ask",
            "cancelled",
            category="powershell",
            args={"command": "dir", "token": "abc"},
            duration_ms=12,
            provider="groq",
        )
        logs = store.list_audit_logs(category="powershell", search="dir")
        assert len(logs) == 1
        assert logs[0]["args"]["token"] == "[REDACTED]"

        # Bounded short-term memory returns oldest -> newest
        for i in range(5):
            store.add_message("user", f"msg-{i}", max_keep=3)
        recent = store.get_recent_messages(limit=10)
        assert [m["content"] for m in recent] == ["msg-2", "msg-3", "msg-4"]
    finally:
        store.close()


def test_store_uses_wal_mode(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "wal.sqlite")
    try:
        row = store._conn.execute("PRAGMA journal_mode;").fetchone()
        assert row[0].lower() == "wal"
    finally:
        store.close()
