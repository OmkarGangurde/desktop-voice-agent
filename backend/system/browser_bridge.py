"""Loopback WebSocket bridge for the Mama Media Bridge browser extension (MV3).

Stores live background/foreground media tab state pushed from Chrome, Edge, or
Brave and dispatches exact play/pause/seek/next/prev/mute/fullscreen commands
straight to the matching tab without stealing window focus.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import WebSocket


def get_extension_dir() -> Path:
    """Resolve portable browser-extension directory in dev and PyInstaller/Tauri builds."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend([
            exe_dir / "browser-extension",
            exe_dir.parent / "browser-extension",
            exe_dir.parent / "resources" / "browser-extension",
        ])
    repo_root = Path(__file__).resolve().parent.parent.parent
    candidates.append(repo_root / "browser-extension")
    for p in candidates:
        if p.exists() and (p / "manifest.json").exists():
            return p
    return repo_root / "browser-extension"


class BrowserMediaBridge:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ws: WebSocket | None = None
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tabs: list[dict[str, Any]] = []
        self._last_sync_ts: float = 0.0
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}

    def attach(self, ws: WebSocket, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._clients.add(ws)
            self._ws = ws
            self._loop = loop

    def detach(self, ws: WebSocket) -> None:
        with self._lock:
            self._clients.discard(ws)
            if self._ws is ws:
                if self._clients:
                    # Keep another live extension connection active instead of dropping tabs!
                    self._ws = next(iter(self._clients))
                else:
                    self._ws = None
                    self._tabs = []
                    self._last_sync_ts = 0.0
                    for fut in self._pending.values():
                        if not fut.done():
                            fut.set_result({"ok": False, "error": "extension_disconnected"})
                    self._pending.clear()

    def is_connected(self) -> bool:
        with self._lock:
            return self._ws is not None

    def update_tabs(self, tabs: list[dict[str, Any]]) -> None:
        cleaned: list[dict[str, Any]] = []
        for t in tabs[:12]:
            if not isinstance(t, dict) or not t.get("active"):
                continue
            cleaned.append(
                {
                    "active": True,
                    "playing": bool(t.get("playing")),
                    "title": str(t.get("title", ""))[:100],
                    "artist": str(t.get("artist", ""))[:80],
                    "app": str(t.get("app", "Browser"))[:32],
                    "position_sec": float(t.get("position_sec") or 0.0),
                    "duration_sec": float(t.get("duration_sec") or 0.0),
                    "muted": bool(t.get("muted", False)),
                    "tab_id": t.get("tab_id"),
                    "frame_id": t.get("frame_id", 0),
                    "audible_only": bool(t.get("audible_only", False)),
                    "url": str(t.get("url", ""))[:300],
                    "source": "browser_ext",
                }
            )
        with self._lock:
            self._tabs = cleaned
            self._last_sync_ts = time.monotonic()

    def get_tabs(self) -> list[dict[str, Any]]:
        with self._lock:
            if self._ws is None:
                return []
            if self._last_sync_ts and (time.monotonic() - self._last_sync_ts) > 20.0:
                return []
            return [dict(t) for t in self._tabs]

    def status(self) -> dict[str, Any]:
        tabs = self.get_tabs()
        ext_dir = get_extension_dir()
        return {
            "connected": self.is_connected(),
            "tabs_count": len(tabs),
            "tabs": tabs,
            "extension_dir": str(ext_dir),
            "extension_exists": ext_dir.exists(),
        }

    def resolve_command(self, cmd_id: str, payload: dict[str, Any]) -> None:
        with self._lock:
            fut = self._pending.pop(cmd_id, None)
        if fut is not None and not fut.done():
            fut.set_result(payload)

    def get_tab_for_app(self, app_or_needle: str) -> dict[str, Any] | None:
        want = (app_or_needle or "").strip().lower()
        if not want:
            return None
        for t in self.get_tabs():
            if (
                want in str(t.get("app", "")).lower()
                or want in str(t.get("url", "")).lower()
                or want in str(t.get("title", "")).lower()
            ):
                return t
        return None

    async def send_command(
        self,
        action: str,
        *,
        target_app: str | None = None,
        tab_id: int | None = None,
        seconds: int = 10,
        playback_rate: float | None = None,
        timeout: float = 1.8,
    ) -> dict[str, Any]:
        with self._lock:
            ws = self._ws
            loop = self._loop
        if ws is None or loop is None:
            return {"ok": False, "reason": "extension_not_connected"}

        cmd_id = uuid.uuid4().hex[:12]
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        with self._lock:
            self._pending[cmd_id] = fut

        try:
            payload: dict[str, Any] = {
                "type": "media_command",
                "cmd_id": cmd_id,
                "action": action,
                "target_app": target_app,
                "seconds": int(seconds),
                "playback_rate": playback_rate,
            }
            if tab_id is not None:
                payload["tab_id"] = int(tab_id)
            await ws.send_json(payload)
            res = await asyncio.wait_for(fut, timeout=timeout)
            if isinstance(res, dict):
                res.setdefault("method", "browser_ext")
                return res
            return {"ok": False, "reason": "invalid_response"}
        except Exception as exc:
            with self._lock:
                self._pending.pop(cmd_id, None)
            return {"ok": False, "reason": str(exc)[:120]}

    def send_command_sync(
        self,
        action: str,
        *,
        target_app: str | None = None,
        tab_id: int | None = None,
        seconds: int = 10,
        playback_rate: float | None = None,
        timeout: float = 1.8,
    ) -> dict[str, Any]:
        with self._lock:
            ws = self._ws
            loop = self._loop
        if ws is None or loop is None or loop.is_closed():
            return {"ok": False, "reason": "extension_not_connected"}
        try:
            future = asyncio.run_coroutine_threadsafe(
                self.send_command(
                    action,
                    target_app=target_app,
                    tab_id=tab_id,
                    seconds=seconds,
                    playback_rate=playback_rate,
                    timeout=timeout,
                ),
                loop,
            )
            return future.result(timeout=timeout + 0.5)
        except Exception as exc:
            return {"ok": False, "reason": str(exc)[:120]}


_bridge_singleton = BrowserMediaBridge()


def get_browser_bridge() -> BrowserMediaBridge:
    return _bridge_singleton
