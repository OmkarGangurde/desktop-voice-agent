"""Live side-by-side demo: opens YouTube & streaming sites in Chrome via Mama,
verifies Dynamic Island universal media updates (VLC + Chrome/YouTube + streaming),
and tests live media controls across players.
"""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import websockets

STEPS: list[tuple[str, float]] = [
    ("open YouTube on Chrome", 2.2),
    ("play lofi hip hop radio on YouTube", 3.0),
    ("open Netflix on Chrome", 2.0),
    ("open Prime Video on Chrome", 2.0),
    ("open Spotify Web on Chrome", 2.0),
    ("open Twitch on Chrome", 2.0),
    ("fast forward 20 seconds on YouTube", 2.0),
    ("rewind 20 seconds on YouTube", 2.0),
    ("mute YouTube", 1.8),
    ("mute YouTube", 1.8),
    ("pause VLC", 2.0),
    ("play VLC", 2.0),
    ("fast forward 30 seconds on VLC", 2.0),
    ("rewind 30 seconds on VLC", 2.0),
]


async def main() -> None:
    print("=" * 72)
    print("LIVE STREAMING + VLC + APPLE-STYLE DYNAMIC ISLAND DEMO")
    print("=" * 72, flush=True)

    async with httpx.AsyncClient(timeout=8.0) as client:
        for _ in range(30):
            try:
                if (await client.get("http://127.0.0.1:8000/api/health")).status_code == 200:
                    break
            except Exception:
                await asyncio.sleep(0.4)

        ms = (await client.get("http://127.0.0.1:8000/api/media/sessions")).json()
        print(f"INITIAL DETECTED PLAYERS ({ms.get('count')}):")
        for s in ms.get("sessions", []):
            print(f"  - [{s.get('source')}] {s.get('app')}: {s.get('title')} (playing={s.get('playing')})", flush=True)

    await asyncio.sleep(2.0)

    async with websockets.connect("ws://127.0.0.1:8000/ws/voice") as ws:
        init_ev = json.loads(await ws.recv())
        print(f"\nWS initial state: {init_ev.get('state')}", flush=True)

        for idx, (cmd, pause_s) in enumerate(STEPS, 1):
            print(f"\n[{idx:02d}/{len(STEPS)}] >>> {cmd}", flush=True)
            t0 = time.perf_counter()
            await ws.send(json.dumps({"type": "text_prompt", "text": cmd, "speak": False}))
            toasts = []
            tools = []
            done = {}
            while True:
                ev = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
                t = ev.get("type")
                if t == "live_toast":
                    toasts.append(ev.get("text"))
                elif t == "tool_status":
                    tools.append((ev.get("name"), ev.get("label")))
                elif t == "media_state":
                    print(
                        f"    [ISLAND media_state] app={ev.get('app')} title={ev.get('title')!r} count={len(ev.get('sessions') or [])}",
                        flush=True,
                    )
                elif t in ("assistant_done", "error"):
                    done = ev
                    break
            ms_elapsed = round((time.perf_counter() - t0) * 1000)
            print(
                f"    provider={done.get('provider')} ({ms_elapsed} ms) toast={toasts or None} tool={tools[-1] if tools else None} reply={done.get('text')}",
                flush=True,
            )
            await asyncio.sleep(pause_s)

    print("\nFINAL DETECTED PLAYERS (live on Dynamic Island):")
    async with httpx.AsyncClient(timeout=8.0) as client:
        ms2 = (await client.get("http://127.0.0.1:8000/api/media/sessions")).json()
        print(f"Total active players: {ms2.get('count')}")
        for s in ms2.get("sessions", []):
            print(f"  - [{s.get('source')}] {s.get('app')}: {s.get('title')} (playing={s.get('playing')})", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
