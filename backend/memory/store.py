"""SQLite store for preferences, tool risk policies, audit logs & memory.

Tuned for low latency on Windows desktops:
- WAL journal mode + ``synchronous=NORMAL`` + ``temp_store=MEMORY`` + 64 MB mmap
  keeps reads sub-millisecond and writes fast without risking corruption on crash.
- In-memory preferences snapshot cache avoids disk hits on every voice turn;
  invalidated atomically on writes.
- Strict parameterized queries; never stores API keys or unredacted secrets.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal

from backend.config import get_settings

RiskTier = Literal["auto", "ask", "disabled"]
RoutingMode = Literal["auto_hybrid", "force_local", "cloud_first"]
IslandPosition = Literal["top_center", "bottom_center", "tray_only"]
TtsEngine = Literal["edge_tts", "piper", "kokoro"]

SCHEMA_VERSION = 1

DEFAULT_PREFERENCES: dict[str, Any] = {
    "routing_mode": "auto_hybrid",  # Local-First: Ollama first; Gemini strictly fallback/explicit
    "auto_cloud_escalate": False,  # Opt-in: only auto-send complex prompts to Gemini when True
    "fallback_order": ["gemini"],
    "ollama_url": "http://localhost:11434",
    "preferred_local_model": None,
    "island_position": "top_center",
    "theme_tint": "obsidian",
    "reduced_motion": False,
    "hotkey": "Ctrl+Space",
    "hands_free_enabled": True,
    "wake_word_enabled": True,
    "wake_word_phrase": "mama",
    "voice_match_enabled": False,  # Personal owner-only speaker gate (opt-in after 3 samples)
    "voice_match_sensitivity": "balanced",  # "relaxed" | "balanced" | "strict"
    "voice_match_profile": None,  # Local-only ~1 KB embedding JSON (never leaves PC)
    "language_mode": "auto",  # "auto" | "en" | "hi" | "mr" | "te"
    "follow_up_window_sec": 10,
    "mic_sensitivity": "balanced",  # "sensitive" | "balanced" | "strict"
    "vad_silence_ms": 480,
    "tts_engine": "piper",  # Offline-first instant ONNX (~88 ms); Edge-TTS only as fallback/opt-in
    "tts_voice": "en_US-ryan-medium",
    "tts_speed": 1.0,
    "tts_pitch": 0,
    "input_device_name": None,  # None = dynamic OS default mic
    "launch_at_startup": True,
    "onboarding_completed": False,
}

DEFAULT_TOOL_POLICIES: dict[str, RiskTier] = {
    "apps": "auto",
    "volume_media": "auto",
    "web": "auto",
    "windows": "auto",
    "assistant": "auto",
    "clipboard": "auto",
    "dev": "auto",
    "files": "ask",
    "powershell": "ask",
    "screen_vision": "ask",
    "system_power": "ask",
}

SENSITIVE_ARG_KEYS = frozenset(
    {"api_key", "apikey", "key", "token", "secret", "password", "authorization"}
)


def redact_args(args: dict[str, Any] | None) -> dict[str, Any]:
    """Recursively mask sensitive keys before persisting audit log entries."""
    if not args:
        return {}
    clean: dict[str, Any] = {}
    for k, v in args.items():
        if k.lower() in SENSITIVE_ARG_KEYS:
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = redact_args(v)
        else:
            clean[k] = v
    return clean


def _now_stamp() -> tuple[float, str, str]:
    """Return (unix_ts, 'YYYY-MM-DD', 'HH:MM:SS') in local system time."""
    from datetime import datetime

    dt = datetime.now()
    return dt.timestamp(), dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S")


class AppStore:
    """Thread-safe SQLite store with WAL mode and hot-path preference cache."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_settings().db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = self._open_connection()
        self._prefs_cache: dict[str, Any] | None = None
        self._policies_cache: dict[str, RiskTier] | None = None
        self._init_schema()

    def _open_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=5.0,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA busy_timeout=3000;")
        conn.execute("PRAGMA mmap_size=67108864;")  # 64 MB
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tool_policies (
                    category TEXT PRIMARY KEY,
                    risk_tier TEXT NOT NULL CHECK(risk_tier IN ('auto', 'ask', 'disabled')),
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    tool_name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    risk_tier TEXT NOT NULL,
                    args_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    provider TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_audit_logs_ts ON audit_logs(ts DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_logs_category ON audit_logs(category);

                CREATE TABLE IF NOT EXISTS session_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system', 'tool')),
                    content TEXT NOT NULL,
                    provider TEXT,
                    latency_ms INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_session_messages_ts ON session_messages(ts DESC);

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT NOT NULL UNIQUE,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    due_ts REAL NOT NULL,
                    language TEXT NOT NULL DEFAULT 'en',
                    fired INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(fired, due_ts);

                CREATE TABLE IF NOT EXISTS turn_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    stt_ms REAL NOT NULL DEFAULT 0,
                    search_ms REAL NOT NULL DEFAULT 0,
                    llm_ttft_ms REAL NOT NULL DEFAULT 0,
                    tts_ttfb_ms REAL NOT NULL DEFAULT 0,
                    total_ms REAL NOT NULL DEFAULT 0,
                    provider TEXT NOT NULL DEFAULT 'unknown',
                    model TEXT,
                    language TEXT NOT NULL DEFAULT 'en',
                    fast_path INTEGER NOT NULL DEFAULT 0,
                    cpu_pct REAL NOT NULL DEFAULT 0,
                    ram_used_pct REAL NOT NULL DEFAULT 0,
                    gpu_vram_mb REAL NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_turn_metrics_ts ON turn_metrics(ts DESC);

                CREATE TABLE IF NOT EXISTS api_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    day_key TEXT NOT NULL,
                    month_key TEXT NOT NULL,
                    calls INTEGER NOT NULL DEFAULT 0,
                    errors INTEGER NOT NULL DEFAULT 0,
                    rate_limited INTEGER NOT NULL DEFAULT 0,
                    last_status INTEGER,
                    remaining_quota TEXT,
                    updated_at REAL NOT NULL,
                    UNIQUE(provider, day_key)
                );

                CREATE INDEX IF NOT EXISTS idx_api_usage_month ON api_usage(provider, month_key);
                """
            )
            now = time.time()
            self._conn.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            for k, v in DEFAULT_PREFERENCES.items():
                self._conn.execute(
                    "INSERT OR IGNORE INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (k, json.dumps(v), now),
                )
            for cat, tier in DEFAULT_TOOL_POLICIES.items():
                self._conn.execute(
                    "INSERT OR IGNORE INTO tool_policies (category, risk_tier, updated_at) VALUES (?, ?, ?)",
                    (cat, tier, now),
                )
            self._ensure_datetime_columns()

    def _ensure_datetime_columns(self) -> None:
        """Idempotently add local date_local & time_local columns and backfill existing rows."""
        from datetime import datetime

        specs = (
            ("audit_logs", "ts"),
            ("session_messages", "ts"),
            ("turn_metrics", "ts"),
            ("api_usage", "updated_at"),
            ("memories", "updated_at"),
            ("notes", "created_at"),
            ("todos", "created_at"),
            ("reminders", "created_at"),
        )
        for tbl, ts_col in specs:
            cols = {
                str(r["name"])
                for r in self._conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            }
            if "date_local" not in cols:
                self._conn.execute(f"ALTER TABLE {tbl} ADD COLUMN date_local TEXT")
            if "time_local" not in cols:
                self._conn.execute(f"ALTER TABLE {tbl} ADD COLUMN time_local TEXT")
            missing = self._conn.execute(
                f"SELECT id, {ts_col} AS raw_ts FROM {tbl} WHERE date_local IS NULL OR time_local IS NULL"
            ).fetchall()
            if missing:
                updates = []
                for row in missing:
                    raw_ts = row["raw_ts"]
                    if raw_ts is None:
                        continue
                    dt = datetime.fromtimestamp(float(raw_ts))
                    updates.append((dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M:%S"), int(row["id"])))
                if updates:
                    self._conn.executemany(
                        f"UPDATE {tbl} SET date_local = ?, time_local = ? WHERE id = ?",
                        updates,
                    )

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------
    # Preferences (cached in memory for sub-millisecond reads)
    # ------------------------------------------------------------------
    def get_preferences(self) -> dict[str, Any]:
        with self._lock:
            if self._prefs_cache is not None:
                return deepcopy(self._prefs_cache)
            rows = self._conn.execute("SELECT key, value_json FROM preferences").fetchall()
            prefs = deepcopy(DEFAULT_PREFERENCES)
            for row in rows:
                try:
                    prefs[row["key"]] = json.loads(row["value_json"])
                except json.JSONDecodeError:
                    continue
            self._prefs_cache = prefs
            return deepcopy(prefs)

    def get_preference(self, key: str, default: Any = None) -> Any:
        return self.get_preferences().get(key, default)

    def update_preferences(self, updates: dict[str, Any]) -> dict[str, Any]:
        unknown = [k for k in updates if k not in DEFAULT_PREFERENCES]
        if unknown:
            raise ValueError(f"Unknown preference key(s): {', '.join(unknown)}")
        now = time.time()
        with self._lock, self._conn:
            for key, value in updates.items():
                self._conn.execute(
                    """
                    INSERT INTO preferences (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (key, json.dumps(value), now),
                )
            self._prefs_cache = None
        return self.get_preferences()

    # ------------------------------------------------------------------
    # Tool Risk Policies
    # ------------------------------------------------------------------
    def get_tool_policies(self) -> dict[str, RiskTier]:
        with self._lock:
            if self._policies_cache is not None:
                return dict(self._policies_cache)
            rows = self._conn.execute("SELECT category, risk_tier FROM tool_policies").fetchall()
            policies: dict[str, RiskTier] = dict(DEFAULT_TOOL_POLICIES)
            for row in rows:
                policies[row["category"]] = row["risk_tier"]
            self._policies_cache = policies
            return dict(policies)

    def set_tool_policy(self, category: str, risk_tier: RiskTier) -> dict[str, RiskTier]:
        if risk_tier not in ("auto", "ask", "disabled"):
            raise ValueError(f"Invalid risk_tier '{risk_tier}'.")
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO tool_policies (category, risk_tier, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(category) DO UPDATE SET
                    risk_tier = excluded.risk_tier,
                    updated_at = excluded.updated_at
                """,
                (category.strip().lower(), risk_tier, now),
            )
            self._policies_cache = None
        return self.get_tool_policies()

    # ------------------------------------------------------------------
    # Audit Logs (redacted, paginated, searchable)
    # ------------------------------------------------------------------
    def record_audit(
        self,
        tool_name: str,
        risk_tier: str,
        status: str,
        *,
        category: str = "general",
        args: dict[str, Any] | None = None,
        duration_ms: int = 0,
        provider: str | None = None,
        max_keep: int | None = None,
    ) -> int:
        safe_args = json.dumps(redact_args(args))
        ts_now, date_l, time_l = _now_stamp()
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO audit_logs (ts, date_local, time_local, tool_name, category, risk_tier, args_json, status, duration_ms, provider)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts_now, date_l, time_l, tool_name, category, risk_tier, safe_args, status, int(duration_ms), provider),
            )
            if max_keep is not None and max_keep > 0:
                self._conn.execute(
                    "DELETE FROM audit_logs WHERE id NOT IN (SELECT id FROM audit_logs ORDER BY id DESC LIMIT ?)",
                    (max_keep,),
                )
            return int(cur.lastrowid)

    def list_audit_logs(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        category: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(category)
        if search:
            clauses.append("(tool_name LIKE ? OR args_json LIKE ? OR status LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([max(1, min(limit, 500)), max(0, offset)])

        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT id, ts, date_local, time_local, tool_name, category, risk_tier, args_json, status, duration_ms, provider
                FROM audit_logs
                {where_sql}
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()

        return [
            {
                "id": row["id"],
                "ts": row["ts"],
                "date_local": row["date_local"],
                "time_local": row["time_local"],
                "tool_name": row["tool_name"],
                "category": row["category"],
                "risk_tier": row["risk_tier"],
                "args": json.loads(row["args_json"]),
                "status": row["status"],
                "duration_ms": row["duration_ms"],
                "provider": row["provider"],
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Bounded Short-Term Conversation Memory
    # ------------------------------------------------------------------
    def add_message(
        self,
        role: Literal["user", "assistant", "system", "tool"],
        content: str,
        *,
        provider: str | None = None,
        latency_ms: int | None = None,
        max_keep: int | None = None,
    ) -> int:
        ts_now, date_l, time_l = _now_stamp()
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO session_messages (ts, date_local, time_local, role, content, provider, latency_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (ts_now, date_l, time_l, role, content, provider, latency_ms),
            )
            # Permanent archive by default; optional max_keep only when explicitly passed
            if max_keep is not None and max_keep > 0:
                self._conn.execute(
                    """
                    DELETE FROM session_messages
                    WHERE id NOT IN (
                        SELECT id FROM session_messages ORDER BY id DESC LIMIT ?
                    )
                    """,
                    (max_keep,),
                )
            return int(cur.lastrowid)

    def get_recent_messages(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, ts, role, content, provider, latency_ms
                FROM session_messages
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, min(limit, 200)),),
            ).fetchall()
        # Return chronologically (oldest -> newest) for LLM context
        return [
            {
                "id": row["id"],
                "ts": row["ts"],
                "role": row["role"],
                "content": row["content"],
                "provider": row["provider"],
                "latency_ms": row["latency_ms"],
            }
            for row in reversed(rows)
        ]

    def clear_messages(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM session_messages")

    # ------------------------------------------------------------------
    # Persistent Editable Memory (User Facts & Preferences)
    # ------------------------------------------------------------------
    def remember_fact(self, key: str, value: str) -> dict[str, Any]:
        clean_key = key.strip()[:120]
        clean_val = value.strip()[:1000]
        now, date_l, time_l = _now_stamp()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO memories (key, value, updated_at, date_local, time_local)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at,
                    date_local = excluded.date_local,
                    time_local = excluded.time_local
                """,
                (clean_key, clean_val, now, date_l, time_l),
            )
            row = self._conn.execute(
                "SELECT id, key, value, updated_at FROM memories WHERE key = ?", (clean_key,)
            ).fetchone()
        return dict(row)

    def list_memories(self, query: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if query and query.strip():
                like = f"%{query.strip()}%"
                rows = self._conn.execute(
                    "SELECT id, key, value, updated_at FROM memories WHERE key LIKE ? OR value LIKE ? ORDER BY updated_at DESC",
                    (like, like),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id, key, value, updated_at FROM memories ORDER BY updated_at DESC"
                ).fetchall()
        return [dict(r) for r in rows]

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (int(memory_id),))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Quick Notes
    # ------------------------------------------------------------------
    def add_note(self, title: str, body: str) -> dict[str, Any]:
        now, date_l, time_l = _now_stamp()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO notes (title, body, created_at, date_local, time_local) VALUES (?, ?, ?, ?, ?)",
                (title.strip()[:160], body.strip()[:4000], now, date_l, time_l),
            )
            nid = int(cur.lastrowid)
        return {
            "id": nid,
            "title": title.strip()[:160],
            "body": body.strip()[:4000],
            "created_at": now,
            "date_local": date_l,
            "time_local": time_l,
        }

    def list_notes(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, title, body, created_at FROM notes ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 200)),),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_note(self, note_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM notes WHERE id = ?", (int(note_id),))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # To-Dos
    # ------------------------------------------------------------------
    def add_todo(self, title: str) -> dict[str, Any]:
        now, date_l, time_l = _now_stamp()
        clean = title.strip()[:300]
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO todos (title, done, created_at, date_local, time_local) VALUES (?, 0, ?, ?, ?)",
                (clean, now, date_l, time_l),
            )
            tid = int(cur.lastrowid)
        return {"id": tid, "title": clean, "done": False, "created_at": now, "date_local": date_l, "time_local": time_l}

    def list_todos(self, include_done: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            if include_done:
                rows = self._conn.execute(
                    "SELECT id, title, done, created_at FROM todos ORDER BY done ASC, id DESC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id, title, done, created_at FROM todos WHERE done = 0 ORDER BY id DESC"
                ).fetchall()
        return [
            {"id": r["id"], "title": r["title"], "done": bool(r["done"]), "created_at": r["created_at"]}
            for r in rows
        ]

    def set_todo_done(self, todo_id: int, done: bool = True) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE todos SET done = ? WHERE id = ?", (1 if done else 0, int(todo_id))
            )
            return cur.rowcount > 0

    def delete_todo(self, todo_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM todos WHERE id = ?", (int(todo_id),))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Timed Reminders (live scheduler polls due reminders)
    # ------------------------------------------------------------------
    def add_reminder(self, text: str, due_ts: float, language: str = "en") -> dict[str, Any]:
        now, date_l, time_l = _now_stamp()
        clean = text.strip()[:300]
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO reminders (text, due_ts, language, fired, created_at, date_local, time_local) VALUES (?, ?, ?, 0, ?, ?, ?)",
                (clean, float(due_ts), language[:8], now, date_l, time_l),
            )
            rid = int(cur.lastrowid)
        return {
            "id": rid,
            "text": clean,
            "due_ts": float(due_ts),
            "language": language[:8],
            "fired": False,
            "created_at": now,
            "date_local": date_l,
            "time_local": time_l,
        }

    def list_reminders(self, include_fired: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if include_fired:
                rows = self._conn.execute(
                    "SELECT id, text, due_ts, language, fired, created_at FROM reminders ORDER BY fired ASC, due_ts ASC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id, text, due_ts, language, fired, created_at FROM reminders WHERE fired = 0 ORDER BY due_ts ASC"
                ).fetchall()
        return [
            {
                "id": r["id"],
                "text": r["text"],
                "due_ts": r["due_ts"],
                "language": r["language"],
                "fired": bool(r["fired"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def pop_due_reminders(self, now_ts: float | None = None) -> list[dict[str, Any]]:
        ts = time.time() if now_ts is None else now_ts
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT id, text, due_ts, language FROM reminders WHERE fired = 0 AND due_ts <= ? ORDER BY due_ts ASC",
                (ts,),
            ).fetchall()
            if not rows:
                return []
            ids = [(r["id"],) for r in rows]
            self._conn.executemany("UPDATE reminders SET fired = 1 WHERE id = ?", ids)
        return [dict(r) for r in rows]

    def delete_reminder(self, reminder_id: int) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM reminders WHERE id = ?", (int(reminder_id),))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Per-Turn Telemetry (Step Timing + Hardware Snapshot, bounded 500)
    # ------------------------------------------------------------------
    def record_turn_metric(
        self,
        *,
        stt_ms: float = 0.0,
        search_ms: float = 0.0,
        llm_ttft_ms: float = 0.0,
        tts_ttfb_ms: float = 0.0,
        total_ms: float = 0.0,
        provider: str = "unknown",
        model: str | None = None,
        language: str = "en",
        fast_path: bool = False,
        cpu_pct: float = 0.0,
        ram_used_pct: float = 0.0,
        gpu_vram_mb: float = 0.0,
        max_keep: int | None = None,
    ) -> int:
        ts_now, date_l, time_l = _now_stamp()
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO turn_metrics (
                    ts, date_local, time_local, stt_ms, search_ms, llm_ttft_ms, tts_ttfb_ms, total_ms,
                    provider, model, language, fast_path, cpu_pct, ram_used_pct, gpu_vram_mb
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts_now,
                    date_l,
                    time_l,
                    round(float(stt_ms), 1),
                    round(float(search_ms), 1),
                    round(float(llm_ttft_ms), 1),
                    round(float(tts_ttfb_ms), 1),
                    round(float(total_ms), 1),
                    provider,
                    model,
                    language[:8],
                    1 if fast_path else 0,
                    round(float(cpu_pct), 1),
                    round(float(ram_used_pct), 1),
                    round(float(gpu_vram_mb), 1),
                ),
            )
            if max_keep is not None and max_keep > 0:
                self._conn.execute(
                    "DELETE FROM turn_metrics WHERE id NOT IN (SELECT id FROM turn_metrics ORDER BY id DESC LIMIT ?)",
                    (max_keep,),
                )
            return int(cur.lastrowid)

    def list_turn_metrics(self, limit: int = 60) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, ts, stt_ms, search_ms, llm_ttft_ms, tts_ttfb_ms, total_ms,
                       provider, model, language, fast_path, cpu_pct, ram_used_pct, gpu_vram_mb
                FROM turn_metrics
                ORDER BY id DESC
                LIMIT ?
                """,
                (max(1, min(limit, 500)),),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "ts": r["ts"],
                "stt_ms": r["stt_ms"],
                "search_ms": r["search_ms"],
                "llm_ttft_ms": r["llm_ttft_ms"],
                "tts_ttfb_ms": r["tts_ttfb_ms"],
                "total_ms": r["total_ms"],
                "provider": r["provider"],
                "model": r["model"],
                "language": r["language"],
                "fast_path": bool(r["fast_path"]),
                "cpu_pct": r["cpu_pct"],
                "ram_used_pct": r["ram_used_pct"],
                "gpu_vram_mb": r["gpu_vram_mb"],
            }
            for r in reversed(rows)
        ]

    # ------------------------------------------------------------------
    # API Usage & Rate-Limit Tracking (Daily + Monthly)
    # ------------------------------------------------------------------
    def record_api_usage(
        self,
        provider: str,
        *,
        ok: bool = True,
        status_code: int | None = None,
        rate_limited: bool = False,
        remaining_quota: str | None = None,
    ) -> None:
        ts_now, date_l, time_l = _now_stamp()
        day_key = date_l
        month_key = date_l[:7]
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO api_usage (provider, day_key, month_key, calls, errors, rate_limited, last_status, remaining_quota, updated_at, date_local, time_local)
                VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider, day_key) DO UPDATE SET
                    calls = calls + 1,
                    errors = errors + excluded.errors,
                    rate_limited = rate_limited + excluded.rate_limited,
                    last_status = COALESCE(excluded.last_status, api_usage.last_status),
                    remaining_quota = COALESCE(excluded.remaining_quota, api_usage.remaining_quota),
                    updated_at = excluded.updated_at,
                    date_local = excluded.date_local,
                    time_local = excluded.time_local
                """,
                (
                    provider.strip().lower(),
                    day_key,
                    month_key,
                    0 if ok else 1,
                    1 if rate_limited else 0,
                    status_code,
                    remaining_quota,
                    ts_now,
                    date_l,
                    time_l,
                ),
            )

    def get_api_usage_summary(self) -> dict[str, dict[str, Any]]:
        from datetime import datetime

        now_dt = datetime.now()
        today = now_dt.strftime("%Y-%m-%d")
        month = now_dt.strftime("%Y-%m")
        with self._lock:
            month_rows = self._conn.execute(
                """
                SELECT provider,
                       SUM(calls) AS month_calls,
                       SUM(errors) AS month_errors,
                       SUM(rate_limited) AS month_rate_limited
                FROM api_usage
                WHERE month_key = ?
                GROUP BY provider
                """,
                (month,),
            ).fetchall()
            day_rows = self._conn.execute(
                """
                SELECT provider, calls, errors, rate_limited, last_status, remaining_quota, updated_at
                FROM api_usage
                WHERE day_key = ?
                """,
                (today,),
            ).fetchall()

        out: dict[str, dict[str, Any]] = {}
        for r in month_rows:
            out[r["provider"]] = {
                "today_calls": 0,
                "today_errors": 0,
                "month_calls": int(r["month_calls"] or 0),
                "month_errors": int(r["month_errors"] or 0),
                "rate_limited": int(r["month_rate_limited"] or 0),
                "last_status": None,
                "remaining_quota": None,
                "updated_at": None,
            }
        for r in day_rows:
            entry = out.setdefault(
                r["provider"],
                {
                    "today_calls": 0,
                    "today_errors": 0,
                    "month_calls": 0,
                    "month_errors": 0,
                    "rate_limited": 0,
                    "last_status": None,
                    "remaining_quota": None,
                    "updated_at": None,
                },
            )
            entry["today_calls"] = int(r["calls"] or 0)
            entry["today_errors"] = int(r["errors"] or 0)
            entry["last_status"] = r["last_status"]
            entry["remaining_quota"] = r["remaining_quota"]
            entry["updated_at"] = r["updated_at"]
        return out

    # ------------------------------------------------------------------
    # Permanent Archive Stats & CSV Export (for offline data analysis)
    # ------------------------------------------------------------------
    def get_archive_stats(self) -> dict[str, Any]:
        tables = (
            "session_messages",
            "turn_metrics",
            "audit_logs",
            "api_usage",
            "memories",
            "notes",
            "todos",
            "reminders",
        )
        counts: dict[str, int] = {}
        with self._lock:
            for tbl in tables:
                row = self._conn.execute(f"SELECT COUNT(*) AS c FROM {tbl}").fetchone()
                counts[tbl] = int(row["c"]) if row else 0
        size_kb = round(self.db_path.stat().st_size / 1024.0, 1) if self.db_path.exists() else 0.0
        return {
            "db_path": str(self.db_path),
            "db_size_kb": size_kb,
            "total_rows": sum(counts.values()),
            "counts": counts,
        }

    def export_table_csv(self, table: str) -> str:
        import csv
        import io

        allowed = {
            "turn_metrics": "SELECT * FROM turn_metrics ORDER BY id ASC",
            "audit_logs": "SELECT * FROM audit_logs ORDER BY id ASC",
            "session_messages": "SELECT * FROM session_messages ORDER BY id ASC",
            "api_usage": "SELECT * FROM api_usage ORDER BY day_key ASC, provider ASC",
        }
        sql = allowed.get(table)
        if not sql:
            raise ValueError(f"Unsupported export table '{table}'. Allowed: {', '.join(allowed)}")
        with self._lock:
            cur = self._conn.execute(sql)
            headers = [d[0] for d in cur.description or []]
            rows = cur.fetchall()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        for r in rows:
            writer.writerow(list(r))
        return buf.getvalue()

    def clear_database(self, *, include_workspace: bool = False) -> dict[str, int]:
        """Safely wipe analytics & history logs while preserving settings & API keys."""
        tables = ["session_messages", "turn_metrics", "audit_logs", "api_usage"]
        if include_workspace:
            tables.extend(["memories", "notes", "todos", "reminders"])
        deleted: dict[str, int] = {}
        with self._lock, self._conn:
            for tbl in tables:
                cur = self._conn.execute(f"DELETE FROM {tbl}")
                deleted[tbl] = int(cur.rowcount or 0)
            # Reset sqlite_sequence only for cleared tables so IDs stay tidy
            placeholders = ",".join("?" for _ in tables)
            try:
                self._conn.execute(f"DELETE FROM sqlite_sequence WHERE name IN ({placeholders})", tables)
            except sqlite3.OperationalError:
                pass
        return deleted


_default_store_lock = threading.Lock()
_default_store: AppStore | None = None


def get_store() -> AppStore:
    global _default_store
    if _default_store is None:
        with _default_store_lock:
            if _default_store is None:
                _default_store = AppStore()
    return _default_store
