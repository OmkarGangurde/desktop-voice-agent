"""Comprehensive Offline + Online Live PC Audit for Mama Voice Assistant.

Safely exercises EVERY registered capability on this Windows laptop, restoring
original speaker volume, mute state, brightness, and clipboard text after checks.
Never runs destructive commands without confirming HITL blocking guards work.

Usage:
    backend\\.venv\\Scripts\\python.exe scripts/comprehensive_test.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import httpx
import websockets

from backend.audio.speaker import DEFAULT_LANG_VOICES, create_tts_backend
from backend.memory.store import AppStore, get_store
from backend.router.llm_router import is_complex_task, is_sensitive_prompt
from backend.system.hardware import detect_hardware_async
from backend.system.media_session import list_media_sessions_sync
from backend.system.secrets import get_vault
from backend.tools.assistant_state import register_assistant_state_tools
from backend.tools.desktop_agent import register_desktop_tools
from backend.tools.fast_intent import match_fast_intent
from backend.tools.files_dev import register_files_dev_tools
from backend.tools.registry import ToolRegistry
from backend.tools.screen_vision import register_vision_tools
from backend.tools.wake_word import extract_wake_command
from backend.tools.web_search import (
    _validate_http_url,
    search_web_cascade_async,
    should_perform_web_search,
)
from backend.tools.windows_os import register_windows_tools

RESULTS: list[dict[str, Any]] = []


def record(section: str, name: str, status: str, ms: float = 0.0, detail: str = "") -> None:
    RESULTS.append({"section": section, "name": name, "status": status, "ms": round(ms, 1), "detail": detail})
    icon = {"PASS": "[PASS]", "WARN": "[WARN]", "FAIL": "[FAIL]"}[status]
    print(f"  {icon} {section} :: {name} ({ms:.0f} ms) {detail}".rstrip())


async def run_check(section: str, name: str, fn: Any) -> Any:
    t0 = time.perf_counter()
    try:
        res = fn()
        if asyncio.iscoroutine(res):
            res = await res
        ms = (time.perf_counter() - t0) * 1000
        status = "PASS"
        detail = ""
        if isinstance(res, tuple) and len(res) == 2 and res[0] in ("PASS", "WARN", "FAIL"):
            status, detail = res
        elif res is not None:
            detail = str(res)[:120]
        record(section, name, status, ms, detail)
        return res
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        record(section, name, "FAIL", ms, f"{type(exc).__name__}: {str(exc)[:140]}")
        return None


def _build_local_registry(tmp_store: AppStore) -> ToolRegistry:
    reg = ToolRegistry(store=tmp_store)
    register_windows_tools(reg)
    register_vision_tools(reg)
    register_desktop_tools(reg)
    register_files_dev_tools(reg)
    register_assistant_state_tools(reg, store=tmp_store)
    return reg


async def main() -> int:
    print("=" * 72)
    print("MAMA COMPREHENSIVE OFFLINE + ONLINE LIVE PC TEST SUITE")
    print("=" * 72)

    tmp_db = REPO_ROOT / "backend" / "tests" / "_audit_tmp.sqlite"
    if tmp_db.exists():
        tmp_db.unlink()
    tmp_store = AppStore(db_path=tmp_db)
    reg = _build_local_registry(tmp_store)
    # Allow auto execution ONLY for safe non-destructive test tools in isolated store
    tmp_store.set_tool_policy("screen_vision", "auto")
    tmp_store.set_tool_policy("files", "auto")
    tmp_store.set_tool_policy("dev", "auto")

    # Save original PC state to restore cleanly afterwards
    orig_vol = None
    orig_mute = None
    orig_bright = None
    orig_clip = None

    # ------------------------------------------------------------------
    # 1. OFFLINE SYSTEM: HARDWARE, VOLUME, BRIGHTNESS, SCREENSHOT, WINDOWS
    # ------------------------------------------------------------------
    print("\n[1] OFFLINE HARDWARE & WINDOWS CONTROLS")
    hw = await detect_hardware_async(force_refresh=True)
    record(
        "Hardware",
        "RTX/Ollama/dGPU",
        "PASS" if (hw.gpu.detected and hw.gpu.dedicated_gpu_preferred) else "WARN",
        hw.ollama.latency_ms or 0.0,
        f"GPU={hw.gpu.name} ({hw.gpu.vram_total_mb}MB) dGPU_pref={hw.gpu.dedicated_gpu_preferred} Ollama={hw.ollama.reachable} {hw.ollama.models}",
    )

    async def test_volume_cycle():
        nonlocal orig_vol, orig_mute
        r0 = await reg.execute("get_volume", {})
        assert r0.ok and isinstance(r0.output, dict), r0.error
        orig_vol = int(r0.output["volume_percent"])
        orig_mute = bool(r0.output["muted"])

        r_up = await reg.execute("adjust_volume", {"delta_percent": 5})
        assert r_up.ok and r_up.output["volume_percent"] == min(100, orig_vol + 5), r_up.output
        r_dn = await reg.execute("adjust_volume", {"delta_percent": -5})
        assert r_dn.ok and r_dn.output["volume_percent"] == orig_vol, r_dn.output

        r_mute = await reg.execute("set_mute", {"muted": True})
        assert r_mute.ok
        r_chk = await reg.execute("get_volume", {})
        assert r_chk.output["muted"] is True
        r_unmute = await reg.execute("set_mute", {"muted": orig_mute})
        assert r_unmute.ok
        await reg.execute("set_volume", {"level_percent": orig_vol})
        return ("PASS", f"orig={orig_vol}% -> +5% -> -5% -> mute/unmute -> restored={orig_vol}%")

    await run_check("Audio", "Volume +5% / -5% / mute / unmute (restored)", test_volume_cycle)

    async def test_brightness_cycle():
        nonlocal orig_bright
        import screen_brightness_control as sbc

        cur = sbc.get_brightness()
        orig_bright = int(cur[0]) if isinstance(cur, list) else int(cur)
        delta = -5 if orig_bright >= 15 else 5
        r1 = await reg.execute("adjust_brightness", {"delta_percent": delta})
        assert r1.ok, r1.error
        r2 = await reg.execute("set_brightness", {"percent": orig_bright})
        assert r2.ok, r2.error
        return ("PASS", f"orig={orig_bright}% -> {r1.output['brightness_percent']}% -> restored={orig_bright}%")

    await run_check("Display", "Brightness adjust + restore", test_brightness_cycle)

    async def test_screenshot():
        import win32clipboard
        import win32con

        r = await reg.execute("capture_screen", {"monitor_index": 1, "copy_to_clipboard": True})
        assert r.ok and isinstance(r.output, dict), r.error
        assert r.output["copied_to_clipboard"] is True, r.output.get("clipboard_error")
        win32clipboard.OpenClipboard()
        try:
            has_dib = win32clipboard.IsClipboardFormatAvailable(win32con.CF_DIB)
            dib_len = len(win32clipboard.GetClipboardData(win32con.CF_DIB)) if has_dib else 0
        finally:
            win32clipboard.CloseClipboard()
        assert has_dib and dib_len > 100_000, f"CF_DIB missing or tiny ({dib_len})"
        return ("PASS", f"{r.output['width']}x{r.output['height']} CF_DIB={dib_len:,} bytes")

    await run_check("Vision", "Screenshot -> Windows clipboard (CF_DIB)", test_screenshot)

    async def test_sys_status():
        r = await reg.execute("get_system_status", {})
        assert r.ok and "cpu_percent" in r.output and "ram_used_percent" in r.output
        return ("PASS", f"CPU={r.output['cpu_percent']}% RAM={r.output['ram_used_percent']}% Batt={r.output['battery_percent']}%")

    await run_check("System", "CPU / RAM / Battery status", test_sys_status)

    async def test_open_windows():
        r = await reg.execute("list_open_windows", {})
        assert r.ok and isinstance(r.output["windows"], list)
        return ("PASS", f"{r.output['count']} visible windows")

    await run_check("Windows", "List open desktop windows", test_open_windows)

    async def test_media_sessions():
        sessions = await asyncio.to_thread(list_media_sessions_sync)
        if sessions:
            desc = ", ".join(f"{s['app']}:{s['title'][:25]}({ 'PLAY' if s['playing'] else 'PAUSE' })" for s in sessions)
            return ("PASS", f"{len(sessions)} active GSMTC session(s): {desc}")
        return ("WARN", "No media currently playing (start Spotify/YouTube/VLC to live-control track)")

    await run_check("Media", "Enumerate Windows GSMTC sessions", test_media_sessions)

    # ------------------------------------------------------------------
    # 2. OFFLINE INTENTS, MEDIA PARSING (EN/HI/MR/TE), WAKE WORD, SAFETY
    # ------------------------------------------------------------------
    print("\n[2] OFFLINE MULTILINGUAL INTENTS, WAKE WORD & SAFETY GUARDS")

    intent_cases = [
        ("open Chrome", "open_app"),
        ("open YouTube on Chrome", "open_url"),
        ("play Arijit Singh on YouTube", "open_url"),
        ("search Google for weather Pune", "open_url"),
        ("यूट्यूब खोलो", "open_url"),
        ("pause Spotify", "media_control"),
        ("resume VLC media player", "media_control"),
        ("next video on YouTube", "media_control"),
        ("previous track on Spotify", "media_control"),
        ("fast forward 30 seconds on YouTube", "media_control"),
        ("rewind 15 seconds on VLC", "media_control"),
        ("playback speed 1.5x on YouTube", "media_control"),
        ("fullscreen on VLC", "media_control"),
        ("mute youtube", "media_control"),
        ("increase volume by 10%", "adjust_volume"),
        ("decrease volume", "adjust_volume"),
        ("आवाज बढ़ाओ", "adjust_volume"),
        ("आवाज कम करो", "adjust_volume"),
        ("यूट्यूब 30 सेकंड आगे बढ़ाओ", "media_control"),
        ("आवाज वाढवा", "adjust_volume"),
        ("20 सेकंद पुढे करा", "media_control"),
        ("వాల్యూమ్ పెంచు", "adjust_volume"),
        ("30 సెకన్లు ముందుకు జరపండి", "media_control"),
        ("new virtual desktop", "virtual_desktop"),
        ("open wifi settings", "open_system_setting"),
        ("take screenshot", "capture_screen"),
        ("what's the time", "get_time"),
        ("आज की तारीख क्या है", "get_date"),
    ]
    failed_intents = []
    for phrase, expected_tool in intent_cases:
        fi = match_fast_intent(phrase)
        if fi is None or fi.tool_name != expected_tool:
            failed_intents.append((phrase, expected_tool, fi.tool_name if fi else None))
    record(
        "Intents",
        f"Multilingual fast intents ({len(intent_cases)} EN/HI/MR/TE cases)",
        "PASS" if not failed_intents else "FAIL",
        0.0,
        "all matched" if not failed_intents else f"mismatches={failed_intents[:3]}",
    )

    wake_ok = (
        extract_wake_command("Hey Mama open Chrome", in_follow_up_window=False) == (True, "open Chrome")
        and extract_wake_command("మామామామా.", in_follow_up_window=False)[0] is False
        and extract_wake_command("random room chatter", in_follow_up_window=False)[0] is False
    )
    record("WakeWord", "Strict 'Mama' gate + loop rejection", "PASS" if wake_ok else "FAIL")

    async def test_destructive_guard():
        # Must NOT run destructive tool without explicit approval
        r = await reg.execute("run_powershell", {"command": "Write-Output hi"}, on_confirm_request=None)
        assert not r.ok and r.status in ("blocked", "cancelled", "denied"), r
        return ("PASS", f"run_powershell refused safely (status={r.status})")

    await run_check("Safety", "HITL guard blocks run_powershell without approval", test_destructive_guard)

    def test_privacy_and_url_guards():
        assert is_sensitive_prompt("summarize my clipboard") is True
        assert is_sensitive_prompt("read my .env file") is True
        assert is_complex_task("tell me latest India news") is False
        assert is_complex_task("Write a complete Python API architecture and debug it") is True
        for bad in ("javascript:alert(1)", "file:///C:/Windows/win.ini"):
            try:
                _validate_http_url(bad)
                raise AssertionError(f"Allowed unsafe URL {bad}")
            except ValueError:
                pass
        return ("PASS", "privacy gate + complex routing + URL scheme blocker OK")

    await run_check("Safety", "Privacy gate, routing & URL blocker", test_privacy_and_url_guards)

    # ------------------------------------------------------------------
    # 3. OFFLINE FILES, DEV, MEMORY, NOTES, TODOS, REMINDERS, CLIPBOARD
    # ------------------------------------------------------------------
    print("\n[3] OFFLINE FILES, DEV & ASSISTANT STATE")

    async def test_files_dev():
        dl = await reg.execute("list_recent_downloads", {"limit": 5})
        assert dl.ok
        ff = await reg.execute("find_files", {"query": "master_plan", "folder": str(REPO_ROOT / "docs"), "limit": 5})
        assert ff.ok and ff.output["count"] >= 1
        gs = await reg.execute("git_status", {"repo_path": str(REPO_ROOT)})
        assert gs.ok
        # Path traversal outside user/work folders MUST fail
        bad = await reg.execute("read_text_file", {"path": r"C:\Windows\System32\drivers\etc\hosts"})
        assert not bad.ok
        return ("PASS", f"downloads={dl.output['count']} find_ok={ff.output['count']} git_rc={gs.output['returncode']} traversal_blocked=True")

    await run_check("Files/Dev", "Downloads, find_files, git_status, traversal block", test_files_dev)

    async def test_state_crud():
        import pyperclip

        orig_clip = pyperclip.paste()
        r_m = await reg.execute("remember_fact", {"key": "audit_key", "value": "audit_val"})
        assert r_m.ok
        r_rec = await reg.execute("recall_facts", {"query": "audit_key"})
        assert r_rec.ok and r_rec.output["count"] == 1
        r_n = await reg.execute("save_note", {"title": "Audit", "body": "Test note"})
        assert r_n.ok
        r_td = await reg.execute("add_todo", {"title": "Audit todo"})
        assert r_td.ok
        r_td2 = await reg.execute("complete_todo", {"id": r_td.output["id"], "done": True})
        assert r_td2.ok
        r_rem = await reg.execute("set_reminder", {"text": "Audit rem", "minutes_from_now": 30})
        assert r_rem.ok
        r_del = await reg.execute("delete_reminder", {"id": r_rem.output["id"]})
        assert r_del.ok
        r_wc = await reg.execute("write_clipboard", {"text": "mama_audit_clip"})
        assert r_wc.ok
        r_rc = await reg.execute("read_clipboard", {})
        assert r_rc.ok and "mama_audit_clip" in r_rc.output["text"]
        if isinstance(orig_clip, str):
            pyperclip.copy(orig_clip)
        return ("PASS", "memory, notes, todos, reminders, clipboard R/W verified")

    await run_check("State", "Memory / Notes / To-Dos / Reminders / Clipboard", test_state_crud)

    def test_sqlite_archive_cols():
        st = get_store()
        stats = st.get_archive_stats()
        return ("PASS", f"tables={len(stats['counts'])} total_rows={stats['total_rows']} size={stats['db_size_kb']}KB")

    await run_check("Database", "Permanent SQLite archive stats", test_sqlite_archive_cols)

    # ------------------------------------------------------------------
    # 4. ONLINE: VAULT, WEB SEARCH, EDGE-TTS MULTILINGUAL, REST & WS
    # ------------------------------------------------------------------
    print("\n[4] ONLINE SERVICES, MULTILINGUAL TTS, REST & WEBSOCKET")

    def test_vault():
        v = get_vault()
        g = bool(v.get_key("gemini"))
        s = bool(v.get_search_key("serper"))
        t = bool(v.get_search_key("tavily"))
        return ("PASS" if g else "WARN", f"gemini={g} serper={s} tavily={t}")

    await run_check("Vault", "Windows Credential Manager keys", test_vault)

    async def test_web_search():
        assert should_perform_web_search("latest India news") is True
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await search_web_cascade_async("latest India news", 3, client=client)
        assert res["count"] > 0, res
        return ("PASS", f"provider={res['provider']} count={res['count']}")

    await run_check("Web", "Live web search cascade", test_web_search)

    async def test_edge_tts_multilang():
        tts = create_tts_backend("edge_tts")
        samples = {
            "en": "Test OK.",
            "hi": "परीक्षण ठीक है।",
            "mr": "चाचणी ठीक आहे.",
            "te": "పరీక్ష బాగుంది.",
        }
        sizes = {}
        for lang, txt in samples.items():
            pcm, sr = await tts.synthesize_pcm(txt, voice=DEFAULT_LANG_VOICES[lang], speed=1.05, pitch_hz=0)
            sizes[lang] = (len(pcm), sr)
            assert len(pcm) > 1000, f"Empty TTS for {lang}"
        return ("PASS", ", ".join(f"{k}:{v[0]}s@{v[1]}Hz" for k, v in sizes.items()))

    await run_check("TTS", "Edge-TTS multilingual synthesis (EN/HI/MR/TE)", test_edge_tts_multilang)

    async def test_rest_endpoints():
        async with httpx.AsyncClient(timeout=8.0) as c:
            paths = [
                "/api/health",
                "/api/system/hardware",
                "/api/settings",
                "/api/tools",
                "/api/analytics/summary",
                "/api/keys",
                "/api/search/keys",
                "/api/voice/packs",
                "/api/audit?limit=5",
            ]
            for p in paths:
                r = await c.get(f"http://127.0.0.1:8000{p}")
                assert r.status_code == 200, f"{p} -> {r.status_code}"
        return ("PASS", f"{len(paths)}/9 REST endpoints HTTP 200")

    await run_check("API", "Live FastAPI sidecar REST endpoints", test_rest_endpoints)

    async def test_ws_live_routing():
        async def ask(prompt: str) -> dict[str, Any]:
            async with websockets.connect("ws://127.0.0.1:8000/ws/voice") as ws:
                await ws.recv()
                await ws.send(json.dumps({"type": "text_prompt", "text": prompt, "speak": False}))
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    ev = json.loads(await asyncio.wait_for(ws.recv(), timeout=25))
                    if ev.get("type") in ("assistant_done", "error"):
                        return ev
            return {"type": "timeout"}

        r_fast = await ask("what's the time")
        assert r_fast.get("provider") == "local_fast", r_fast
        r_news = await ask("tell me latest India news")
        assert r_news.get("provider") == "ollama", r_news
        r_cplx = await ask("Write a complete Python API architecture and debug its concurrency race condition")
        assert r_cplx.get("provider") == "gemini", r_cplx
        return ("PASS", f"fast={r_fast['provider']} news={r_news['provider']} complex={r_cplx['provider']}")

    await run_check("WS/Router", "Live WS fast-path + local-first + Gemini escalation", test_ws_live_routing)

    # Clean up temp DB
    try:
        tmp_db.unlink(missing_ok=True)
        for suf in ("-wal", "-shm"):
            Path(str(tmp_db) + suf).unlink(missing_ok=True)
    except Exception:
        pass

    # Summary
    passed = sum(1 for r in RESULTS if r["status"] == "PASS")
    warned = sum(1 for r in RESULTS if r["status"] == "WARN")
    failed = sum(1 for r in RESULTS if r["status"] == "FAIL")
    print("\n" + "=" * 72)
    print(f"SUMMARY: {passed} PASS | {warned} WARN | {failed} FAIL (total {len(RESULTS)})")
    print("=" * 72)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
