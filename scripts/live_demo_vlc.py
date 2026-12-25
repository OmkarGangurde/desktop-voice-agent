"""Paced live side-by-side demonstration & verification against running Mama + VLC."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import websockets

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

STEPS: list[tuple[str, float]] = [
    ("pause VLC", 2.0),
    ("play VLC", 2.0),
    ("fast forward 30 seconds on VLC", 2.2),
    ("rewind 30 seconds on VLC", 2.2),
    ("mute VLC", 1.8),
    ("mute VLC", 1.8),
    ("fullscreen on VLC", 2.2),
    ("fullscreen on VLC", 2.0),
    ("decrease volume by 15%", 1.8),
    ("increase volume by 15%", 1.8),
    ("decrease brightness by 20%", 1.8),
    ("increase brightness by 20%", 1.8),
    ("take screenshot", 2.0),
    ("tell me latest India news", 2.2),
    ("Write a complete Python API architecture and debug its concurrency race condition", 0.5),
]


async def run_demo() -> None:
    print("=" * 72)
    print("LIVE SIDE-BY-SIDE TEST — WATCH MAMA, DYNAMIC ISLAND & VLC")
    print("=" * 72, flush=True)

    # Check active foreground window before demo
    import pygetwindow as gw

    wins = [
        w.title
        for w in gw.getAllWindows()
        if (w.title or "").strip() and any(k in w.title.lower() for k in ("vlc", "youtube", "spotify"))
    ]
    print("Detected player windows:", wins, flush=True)

    # Wait until sidecar is ready so user sees everything cleanly
    async with httpx.AsyncClient(timeout=5.0) as client:
        for _ in range(30):
            try:
                if (await client.get("http://127.0.0.1:8000/api/health")).status_code == 200:
                    break
            except Exception:
                await asyncio.sleep(0.4)
    # Give Tauri Dashboard + Dynamic Island a moment to connect to WS
    await asyncio.sleep(3.5)

    async with websockets.connect("ws://127.0.0.1:8000/ws/voice") as ws:
        await ws.recv()  # initial state_change
        for idx, (cmd, pause_s) in enumerate(STEPS, 1):
            print(f"\n[{idx:02d}/{len(STEPS)}] >>> {cmd}", flush=True)
            t0 = time.perf_counter()
            await ws.send(json.dumps({"type": "text_prompt", "text": cmd, "speak": False}))
            tools = []
            toasts = []
            done = {}
            while True:
                ev = json.loads(await asyncio.wait_for(ws.recv(), timeout=28))
                t = ev.get("type")
                if t == "tool_status":
                    tools.append((ev.get("name"), ev.get("label"), ev.get("elapsed_ms")))
                elif t == "live_toast":
                    toasts.append(ev.get("text"))
                elif t in ("assistant_done", "error"):
                    done = ev
                    break
            ms = round((time.perf_counter() - t0) * 1000)
            prov = done.get("provider")
            reply = str(done.get("text") or done.get("message") or "")[:140]
            print(f"    provider={prov} ({ms} ms) toast={toasts or None} tool={tools[-1] if tools else None}", flush=True)
            print(f"    reply={reply}", flush=True)
            await asyncio.sleep(pause_s)

    print("\n--- Recent Audit Logs (last 10) ---", flush=True)
    async with httpx.AsyncClient(timeout=5.0) as client:
        logs = (await client.get("http://127.0.0.1:8000/api/audit?limit=10")).json().get("logs", [])
        for row in logs[:10]:
            print(
                f"  {row.get('tool_name'):<22} {row.get('status'):<10} {row.get('duration_ms'):>4}ms  args={row.get('args')}",
                flush=True,
            )


if __name__ == "__main__":
    asyncio.run(run_demo())
