"""Desktop window management, display brightness, and media playback controls.

Portable Windows tools using Win32 virtual keys (media), pygetwindow (window
focus/min/max/restore/close/snap), and screen-brightness-control (display).
"""

from __future__ import annotations

import ctypes
import os
import sys
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.system.media_session import (
    control_media_session_sync,
    list_media_sessions_sync,
)
from backend.tools.registry import ToolDefinition, ToolRegistry

# Windows Virtual-Key Codes for hardware media transport, seeking & virtual desktops
_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_STOP = 0xB2
_VK_MEDIA_PLAY_PAUSE = 0xB3
_VK_LWIN = 0x5B
_VK_CONTROL = 0x11
_VK_SHIFT = 0x10
_VK_MENU = 0x12  # Alt
_VK_LEFT = 0x25
_VK_RIGHT = 0x27
_VK_SPACE = 0x20
_VK_D = 0x44
_VK_F = 0x46
_VK_J = 0x4A
_VK_K = 0x4B
_VK_L = 0x4C
_VK_M = 0x4D
_VK_N = 0x4E
_VK_P = 0x50
_VK_F4 = 0x73
_KEYEVENTF_KEYUP = 0x0002

SETTINGS_URIS: dict[str, str] = {
    "wifi": "ms-settings:network-wifi",
    "network": "ms-settings:network-status",
    "bluetooth": "ms-settings:bluetooth",
    "sound": "ms-settings:sound",
    "audio": "ms-settings:sound",
    "display": "ms-settings:display",
    "nightlight": "ms-settings:nightlight",
    "battery": "ms-settings:batterysaver",
    "power": "ms-settings:powersleep",
    "colors": "ms-settings:colors",
    "darkmode": "ms-settings:colors",
    "notifications": "ms-settings:notifications",
    "dnd": "ms-settings:quiethours",
    "apps": "ms-settings:appsfeatures",
    "privacy": "ms-settings:privacy",
    "update": "ms-settings:windowsupdate",
    "settings": "ms-settings:",
}

_MEDIA_VK_MAP = {
    "play_pause": _VK_MEDIA_PLAY_PAUSE,
    "next": _VK_MEDIA_NEXT_TRACK,
    "previous": _VK_MEDIA_PREV_TRACK,
    "stop": _VK_MEDIA_STOP,
}


class EmptyWindowArgs(BaseModel):
    pass


class ManageWindowArgs(BaseModel):
    title_query: str = Field(..., min_length=1, max_length=120, description="Partial window title (e.g., 'Chrome', 'Code')")
    action: Literal["focus", "minimize", "maximize", "restore", "close", "snap_left", "snap_right"]


class SetBrightnessArgs(BaseModel):
    percent: int = Field(..., ge=0, le=100, description="Screen brightness 0-100")


class AdjustBrightnessArgs(BaseModel):
    delta_percent: int = Field(..., ge=-100, le=100, description="Relative brightness change, e.g. +10 or -10")


class MediaControlArgs(BaseModel):
    action: Literal[
        "play",
        "pause",
        "play_pause",
        "next",
        "previous",
        "stop",
        "seek_forward",
        "seek_backward",
        "fullscreen",
        "mute_player",
        "mute_on",
        "mute_off",
        "set_speed",
    ]
    seconds: int = Field(default=10, ge=1, le=600, description="Seconds to fast-forward or rewind")
    target_app: str | None = Field(
        default=None,
        max_length=60,
        description="Optional player target: spotify, vlc, youtube, chrome, edge, firefox, brave, or site domain",
    )
    tab_id: int | None = Field(
        default=None,
        description="Optional exact browser tab ID from Mama Media Bridge",
    )
    playback_rate: float | None = Field(
        default=None,
        ge=0.25,
        le=3.0,
        description="Playback speed multiplier when action='set_speed' (e.g. 1.25, 1.5, 2.0)",
    )


class SetAppVolumeArgs(BaseModel):
    app_name: str = Field(..., min_length=1, max_length=40, description="App name such as 'vlc', 'spotify', 'chrome'")
    level_percent: int = Field(..., ge=0, le=100, description="Per-app mixer volume 0-100%")


class VirtualDesktopArgs(BaseModel):
    action: Literal["new", "next", "previous", "close", "show_desktop"]


class OpenSettingArgs(BaseModel):
    page: Literal[
        "wifi",
        "network",
        "bluetooth",
        "sound",
        "audio",
        "display",
        "nightlight",
        "battery",
        "power",
        "colors",
        "darkmode",
        "notifications",
        "dnd",
        "apps",
        "privacy",
        "update",
        "settings",
    ]


class PhoneCallArgs(BaseModel):
    target: str = Field(..., min_length=1, max_length=60)


class PhoneSmsArgs(BaseModel):
    target: str = Field(..., min_length=1, max_length=60)
    body: str = Field(default="", max_length=500)


class PlayYouTubeArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=200, description="Song or video name to play on YouTube")
    browser: Literal["default", "chrome", "edge"] = Field(default="default")


class WhatsAppMessageArgs(BaseModel):
    target: str = Field(..., min_length=1, max_length=80, description="Contact name or phone number")
    body: str = Field(..., min_length=1, max_length=1000, description="Message text to send")
    auto_send: bool = Field(default=True, description="Automatically press Enter to send")


class WhatsAppCallArgs(BaseModel):
    target: str = Field(..., min_length=1, max_length=80, description="Contact name or phone number")
    video: bool = Field(default=False, description="True for video call, False for voice call")


def _play_youtube(args: PlayYouTubeArgs) -> dict[str, Any]:
    """Resolve the top YouTube search result videoId and open it directly to autoplay."""
    import re as _re
    from urllib.parse import quote_plus as _qp
    import httpx as _httpx

    search_url = f"https://www.youtube.com/results?search_query={_qp(args.query)}"
    target_url = search_url
    video_id: str | None = None
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        }
        with _httpx.Client(timeout=3.0, follow_redirects=True) as client:
            resp = client.get(search_url, headers=headers)
            if resp.status_code == 200:
                m = _re.search(r'"videoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})"', resp.text)
                if not m:
                    m = _re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', resp.text)
                if m:
                    video_id = m.group(1)
                    target_url = f"https://www.youtube.com/watch?v={video_id}&autoplay=1"
    except Exception:
        pass

    out = _open_url(OpenUrlArgs(url=target_url, browser=args.browser))
    return {**out, "video_id": video_id, "autoplay": bool(video_id), "query": args.query}


def _get_screen_workarea() -> tuple[int, int, int, int]:
    """Return usable desktop work area (left, top, width, height) excluding taskbar."""
    if sys.platform != "win32":
        return 0, 0, 1920, 1040

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    rect = RECT()
    # SPI_GETWORKAREA = 0x0030
    ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def _list_open_windows(_args: EmptyWindowArgs) -> dict[str, Any]:
    try:
        import pygetwindow as gw
    except ImportError as exc:
        raise RuntimeError("pygetwindow is not installed.") from exc

    titles: list[str] = []
    seen: set[str] = set()
    for w in gw.getAllWindows():
        title = (w.title or "").strip()
        if not title or not w.visible or title in seen:
            continue
        seen.add(title)
        titles.append(title[:120])
        if len(titles) >= 25:
            break
    return {"count": len(titles), "windows": titles}


def _manage_window(args: ManageWindowArgs) -> dict[str, Any]:
    try:
        import pygetwindow as gw
    except ImportError as exc:
        raise RuntimeError("pygetwindow is not installed.") from exc

    needle = args.title_query.strip().lower()
    matches = [w for w in gw.getAllWindows() if needle in (w.title or "").lower() and w.title.strip()]
    if not matches:
        return {"ok": False, "error": f"No open window matches '{args.title_query}'."}

    win = matches[0]
    title = win.title[:120]
    if args.action == "focus":
        if win.isMinimized:
            win.restore()
        win.activate()
    elif args.action == "minimize":
        win.minimize()
    elif args.action == "maximize":
        win.maximize()
    elif args.action == "restore":
        win.restore()
    elif args.action == "close":
        win.close()
    elif args.action in ("snap_left", "snap_right"):
        if win.isMaximized or win.isMinimized:
            win.restore()
        left, top, width, height = _get_screen_workarea()
        half_w = width // 2
        x = left if args.action == "snap_left" else left + half_w
        win.moveTo(x, top)
        win.resizeTo(half_w, height)
    return {"ok": True, "window": title, "action": args.action}


def _set_brightness(args: SetBrightnessArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Brightness control is Windows-only.")
    try:
        import screen_brightness_control as sbc
    except ImportError as exc:
        raise RuntimeError("screen-brightness-control is not installed.") from exc

    sbc.set_brightness(args.percent)
    return {"brightness_percent": args.percent}


def _adjust_brightness(args: AdjustBrightnessArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Brightness control is Windows-only.")
    try:
        import screen_brightness_control as sbc
    except ImportError as exc:
        raise RuntimeError("screen-brightness-control is not installed.") from exc

    cur_raw = sbc.get_brightness()
    cur = int(cur_raw[0]) if isinstance(cur_raw, list) and cur_raw else int(cur_raw or 50)
    new_pct = max(0, min(100, cur + int(args.delta_percent)))
    sbc.set_brightness(new_pct)
    return {"previous_percent": cur, "brightness_percent": new_pct, "delta_percent": args.delta_percent}


def _send_hotkey(*vks: int) -> None:
    user32 = ctypes.windll.user32
    _KEYEVENTF_EXTENDEDKEY = 0x0001
    extended = {_VK_LEFT, _VK_RIGHT, 0x26, 0x28, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22}
    for vk in vks:
        scan = int(user32.MapVirtualKeyW(vk, 0)) & 0xFF
        flags = _KEYEVENTF_EXTENDEDKEY if vk in extended else 0
        user32.keybd_event(vk, scan, flags, 0)
    for vk in reversed(vks):
        scan = int(user32.MapVirtualKeyW(vk, 0)) & 0xFF
        flags = _KEYEVENTF_KEYUP | (_KEYEVENTF_EXTENDEDKEY if vk in extended else 0)
        user32.keybd_event(vk, scan, flags, 0)


def _find_player_window(target_app: str | None) -> tuple[Any | None, str]:
    """Locate an open Spotify, VLC, YouTube, Netflix, Prime, Hotstar, Twitch, Chrome, or Edge window."""
    try:
        import pygetwindow as gw
    except ImportError:
        return None, ""

    patterns: list[tuple[str, tuple[str, ...]]]
    want = (target_app or "").strip().lower()
    if want == "vlc":
        patterns = [("vlc", ("vlc",))]
    elif want in ("spotify", "spotify web"):
        patterns = [("spotify", ("spotify",))]
    elif want in ("youtube", "yt"):
        patterns = [("youtube", ("youtube",))]
    elif want in ("netflix",):
        patterns = [("stream", ("netflix",))]
    elif want in ("prime video", "amazon prime", "prime"):
        patterns = [("stream", ("prime video", "amazon prime"))]
    elif want in ("hotstar", "jiohotstar", "disney+"):
        patterns = [("stream", ("jiohotstar", "hotstar", "disney+"))]
    elif want in ("jiocinema",):
        patterns = [("stream", ("jiocinema",))]
    elif want in ("twitch",):
        patterns = [("stream", ("twitch",))]
    elif want in ("soundcloud",):
        patterns = [("stream", ("soundcloud",))]
    elif want in ("crunchyroll", "sonyliv", "zee5", "mx player"):
        patterns = [("stream", (want,))]
    elif want == "chrome":
        patterns = [("youtube", ("youtube",)), ("stream", ("netflix", "prime video", "hotstar", "twitch")), ("chrome", ("chrome",))]
    elif want == "edge":
        patterns = [("youtube", ("youtube",)), ("stream", ("netflix", "prime video", "hotstar", "twitch")), ("edge", ("edge",))]
    else:
        patterns = [
            ("youtube", ("youtube",)),
            ("stream", ("netflix", "prime video", "jiohotstar", "hotstar", "jiocinema", "twitch", "soundcloud", "crunchyroll")),
            ("vlc", ("vlc",)),
            ("spotify", ("spotify",)),
        ]

    wins = [w for w in gw.getAllWindows() if (w.title or "").strip()]
    for label, needles in patterns:
        for w in wins:
            t = w.title.lower()
            if any(n in t for n in needles):
                return w, label
    return None, ""


def _force_focus_window(win: Any) -> bool:
    """Reliably bring target player window to foreground on Windows (fast path when focused)."""
    import time

    hwnd = getattr(win, "_hWnd", None)
    try:
        if getattr(win, "isMinimized", False):
            win.restore()
            time.sleep(0.06)
    except Exception:
        pass
    if sys.platform == "win32" and hwnd:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        if int(user32.GetForegroundWindow()) == int(hwnd):
            return True
        for attempt in range(2):
            try:
                fg = user32.GetForegroundWindow()
                cur_tid = kernel32.GetCurrentThreadId()
                fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
                if attempt == 1:
                    # Synthetic ALT tap unlocks Windows foreground lock from background processes
                    user32.keybd_event(_VK_MENU, 0x38, 0, 0)
                    user32.keybd_event(_VK_MENU, 0x38, _KEYEVENTF_KEYUP, 0)
                if fg_tid and fg_tid != cur_tid:
                    user32.AttachThreadInput(cur_tid, fg_tid, True)
                try:
                    if getattr(win, "isMinimized", False):
                        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                    user32.BringWindowToTop(hwnd)
                    user32.SetForegroundWindow(hwnd)
                finally:
                    if fg_tid and fg_tid != cur_tid:
                        user32.AttachThreadInput(cur_tid, fg_tid, False)
                time.sleep(0.045)
                if int(user32.GetForegroundWindow()) == int(hwnd):
                    return True
            except Exception:
                pass
    try:
        win.activate()
        time.sleep(0.05)
        if sys.platform == "win32" and hwnd:
            return int(ctypes.windll.user32.GetForegroundWindow()) == int(hwnd)
        return True
    except Exception:
        return False


_BROWSER_TARGET_APPS = frozenset(
    {
        "youtube",
        "yt",
        "netflix",
        "prime video",
        "amazon prime",
        "hotstar",
        "jiohotstar",
        "jiocinema",
        "twitch",
        "soundcloud",
        "crunchyroll",
        "sonyliv",
        "zee5",
        "mx player",
        "disney+",
        "spotify web",
        "chrome",
        "edge",
        "firefox",
        "brave",
        "opera",
        "browser",
    }
)


def _media_control_hotkey_fallback(args: MediaControlArgs) -> dict[str, Any]:
    """Send exact native player shortcuts (YouTube, VLC, Spotify) when GSMTC lacks support."""
    import time

    win, player_kind = _find_player_window(args.target_app)
    if win is None:
        return {"ok": False, "error": f"No active media player found{f' for {args.target_app}' if args.target_app else ''}."}
    focused = _force_focus_window(win)
    if not focused and args.target_app:
        return {"ok": False, "error": f"Could not focus {args.target_app} window."}

    action = args.action
    if player_kind == "youtube" or player_kind in ("chrome", "edge"):
        # YouTube shortcuts: K=play/pause, L=+10s, J=-10s, Shift+N=next, Shift+P=prev, F=fullscreen, M=mute
        key_map = {
            "play": (_VK_K,),
            "pause": (_VK_K,),
            "play_pause": (_VK_K,),
            "next": (_VK_SHIFT, _VK_N),
            "previous": (_VK_SHIFT, _VK_P),
            "fullscreen": (_VK_F,),
            "mute_player": (_VK_M,),
            "stop": (_VK_K,),
        }
        if action in ("seek_forward", "seek_backward"):
            steps = max(1, min(12, round(args.seconds / 10.0)))
            vk = _VK_L if action == "seek_forward" else _VK_J
            for _ in range(steps):
                _send_hotkey(vk)
                time.sleep(0.05)
            return {"ok": True, "method": f"hotkey:{player_kind}", "action": action, "seconds": steps * 10}
        combo = key_map.get(action)
        if combo:
            _send_hotkey(*combo)
            return {"ok": True, "method": f"hotkey:{player_kind}", "action": action, "window": win.title[:80]}

    elif player_kind == "vlc":
        # VLC shortcuts: Space=play/pause, Alt+Right=+10s, Alt+Left=-10s, N=next, P=prev, F=fullscreen, M=mute
        key_map = {
            "play": (_VK_SPACE,),
            "pause": (_VK_SPACE,),
            "play_pause": (_VK_SPACE,),
            "next": (_VK_N,),
            "previous": (_VK_P,),
            "fullscreen": (_VK_F,),
            "mute_player": (_VK_M,),
            "stop": (_VK_SPACE,),
        }
        if action in ("seek_forward", "seek_backward"):
            steps = max(1, min(20, round(args.seconds / 10.0)))
            mod_key = _VK_RIGHT if action == "seek_forward" else _VK_LEFT
            for _ in range(steps):
                _send_hotkey(_VK_MENU, mod_key)
                time.sleep(0.06)
            return {"ok": True, "method": "hotkey:vlc", "action": action, "seconds": steps * 10}
        combo = key_map.get(action)
        if combo:
            _send_hotkey(*combo)
            return {"ok": True, "method": "hotkey:vlc", "action": action, "window": win.title[:80]}

    elif player_kind == "stream":
        # Universal HTML5 streaming shortcuts (Netflix, Prime Video, Hotstar, Twitch, Crunchyroll, etc.)
        key_map = {
            "play": (_VK_SPACE,),
            "pause": (_VK_SPACE,),
            "play_pause": (_VK_SPACE,),
            "fullscreen": (_VK_F,),
            "mute_player": (_VK_M,),
            "stop": (_VK_SPACE,),
        }
        if action in ("seek_forward", "seek_backward"):
            steps = max(1, min(12, round(args.seconds / 10.0)))
            arrow = _VK_RIGHT if action == "seek_forward" else _VK_LEFT
            for _ in range(steps):
                _send_hotkey(arrow)
                time.sleep(0.05)
            return {"ok": True, "method": "hotkey:stream", "action": action, "seconds": steps * 10}
        combo = key_map.get(action)
        if combo:
            _send_hotkey(*combo)
            return {"ok": True, "method": "hotkey:stream", "action": action, "window": win.title[:80]}

    elif player_kind == "spotify":
        key_map = {
            "play": (_VK_SPACE,),
            "pause": (_VK_SPACE,),
            "play_pause": (_VK_SPACE,),
            "next": (_VK_CONTROL, _VK_RIGHT),
            "previous": (_VK_CONTROL, _VK_LEFT),
            "stop": (_VK_SPACE,),
        }
        if action in ("seek_forward", "seek_backward"):
            steps = max(1, min(12, round(args.seconds / 15.0)))
            arrow = _VK_RIGHT if action == "seek_forward" else _VK_LEFT
            for _ in range(steps):
                _send_hotkey(_VK_SHIFT, arrow)
            return {"ok": True, "method": "hotkey:spotify", "action": action, "seconds": steps * 15}
        combo = key_map.get(action)
        if combo:
            _send_hotkey(*combo)
            return {"ok": True, "method": "hotkey:spotify", "action": action, "window": win.title[:80]}

    return {"ok": False, "error": f"Action '{action}' is not supported by {player_kind or 'player'}."}


def _set_app_volume_tool(args: SetAppVolumeArgs) -> dict[str, Any]:
    from backend.tools.windows_os import set_app_volume

    return set_app_volume(args.app_name, args.level_percent)


def _media_control_targeted(args: MediaControlArgs) -> dict[str, Any]:
    want = (args.target_app or "").strip().lower()
    is_mute_action = args.action in ("mute_player", "mute_on", "mute_off")
    mute_val: bool | None = True if args.action == "mute_on" else (False if args.action == "mute_off" else None)

    # 1. Explicit VLC target:
    #    - mute/unmute via pycaw mixer FIRST (instant, 0 focus theft, fixes muted/0% VLC!)
    #    - transport/seek/fullscreen via VLC native hotkeys (skip GSMTC ~1.4s hang, NO VK bleed!)
    if want == "vlc":
        if is_mute_action:
            from backend.tools.windows_os import set_app_mute

            py_res = set_app_mute("vlc", muted=mute_val)
            if py_res.get("ok"):
                return py_res
        return _media_control_hotkey_fallback(args)

    # 2. Check Mama Media Bridge FIRST for ANY matching browser/streaming site (including fprime.at, YouTube, etc.)
    from backend.system.browser_bridge import get_browser_bridge

    bridge = get_browser_bridge()
    matched_tab = bridge.get_tab_for_app(want) if (want and want != "spotify" and bridge.is_connected()) else None
    is_web_domain = "." in want and want not in ("vlc", "spotify")
    if want and want != "spotify" and (args.tab_id is not None or matched_tab is not None or want in _BROWSER_TARGET_APPS or is_web_domain):
        if bridge.is_connected():
            ext_res = bridge.send_command_sync(
                args.action,
                target_app=args.target_app,
                tab_id=args.tab_id or (matched_tab.get("tab_id") if matched_tab else None),
                seconds=args.seconds,
                playback_rate=args.playback_rate,
                timeout=1.8,
            )
            if ext_res.get("ok"):
                return ext_res
        # For arbitrary third-party web domains (e.g. fprime.at), NEVER fall through to GSMTC/VLC!
        if is_web_domain and want not in _BROWSER_TARGET_APPS:
            tab_title = str(matched_tab.get("title", "")) if matched_tab else ""
            if tab_title:
                try:
                    import pygetwindow as gw

                    needle = tab_title[:24].lower()
                    for w in gw.getAllWindows():
                        if needle in (w.title or "").lower() and any(b in (w.title or "").lower() for b in ("chrome", "edge", "brave", "firefox")):
                            if _force_focus_window(w):
                                key_map = {
                                    "play": (_VK_SPACE,),
                                    "pause": (_VK_SPACE,),
                                    "play_pause": (_VK_SPACE,),
                                    "fullscreen": (_VK_F,),
                                    "mute_player": (_VK_M,),
                                }
                                combo = key_map.get(args.action)
                                if combo:
                                    _send_hotkey(*combo)
                                    return {"ok": True, "method": "hotkey:web_tab", "app": args.target_app, "window": w.title[:80]}
                            break
                except Exception:
                    pass
            return {"ok": False, "error": f"Could not control browser tab '{args.target_app}'. Reload Mama Media Bridge extension."}

    if want in _BROWSER_TARGET_APPS:
        hk = _media_control_hotkey_fallback(args)
        if hk.get("ok"):
            return hk
        if not is_mute_action:
            gsmtc = control_media_session_sync(
                args.action,
                seconds=args.seconds,
                target_app=args.target_app,
                playback_rate=args.playback_rate,
            )
            if gsmtc.get("ok"):
                return gsmtc
        if is_mute_action:
            from backend.tools.windows_os import set_app_mute

            py_res = set_app_mute(want, muted=mute_val)
            if py_res.get("ok"):
                return py_res
        return {"ok": False, "error": f"Could not control {args.target_app}."}

    # 3. Explicit Spotify desktop target: pycaw for mute, GSMTC -> hotkey:spotify for transport.
    if want == "spotify":
        if is_mute_action:
            from backend.tools.windows_os import set_app_mute

            py_res = set_app_mute("spotify", muted=mute_val)
            if py_res.get("ok"):
                return py_res
        if not is_mute_action:
            gsmtc = control_media_session_sync(
                args.action,
                seconds=args.seconds,
                target_app=args.target_app,
                playback_rate=args.playback_rate,
            )
            if gsmtc.get("ok"):
                return gsmtc
        return _media_control_hotkey_fallback(args)

    # 4. Any other explicit target_app (e.g. "fprime.at", custom desktop media player)
    if is_mute_action:
        from backend.tools.windows_os import set_app_mute

        py_res = set_app_mute(want, muted=mute_val)
        if py_res.get("ok"):
            return py_res
    if not is_mute_action:
        gsmtc = control_media_session_sync(
            args.action,
            seconds=args.seconds,
            target_app=args.target_app,
            playback_rate=args.playback_rate,
        )
        if gsmtc.get("ok"):
            return gsmtc
    return _media_control_hotkey_fallback(args)


def _media_control(args: MediaControlArgs, *, preferred_app: str | None = None) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Media controls are Windows-only.")

    want = (args.target_app or "").strip().lower()
    if want:
        return _media_control_targeted(args)

    # 5. No target_app specified (generic voice command like "pause", "skip", "fast forward", "mute"):
    #    Automatically target the currently selected or actively playing player (ANY Chrome site, VLC, Spotify, etc.)!
    sessions = list_media_sessions_sync()
    chosen_app: str | None = None
    if preferred_app:
        p_low = preferred_app.strip().lower()
        pref_match = next((s for s in sessions if str(s.get("app", "")).lower() == p_low), None)
        if pref_match and (pref_match.get("playing") or not any(s.get("playing") for s in sessions)):
            chosen_app = str(pref_match.get("app"))
    if not chosen_app:
        playing = next((s for s in sessions if s.get("playing")), None)
        if playing:
            chosen_app = str(playing.get("app"))
        elif sessions:
            chosen_app = str(sessions[0].get("app"))

    if chosen_app:
        routed = _media_control_targeted(
            MediaControlArgs(
                action=args.action,
                seconds=args.seconds,
                target_app=chosen_app,
                playback_rate=args.playback_rate,
            )
        )
        if routed.get("ok"):
            routed.setdefault("app", chosen_app)
            return routed

    # Fallback cascade if no session matched
    from backend.system.browser_bridge import get_browser_bridge

    bridge = get_browser_bridge()
    if bridge.is_connected() and bridge.get_tabs():
        ext_res = bridge.send_command_sync(
            args.action,
            target_app=None,
            seconds=args.seconds,
            playback_rate=args.playback_rate,
            timeout=1.2,
        )
        if ext_res.get("ok"):
            return ext_res

    if args.action not in ("fullscreen", "mute_player", "mute_on", "mute_off"):
        gsmtc = control_media_session_sync(
            args.action,
            seconds=args.seconds,
            target_app=None,
            playback_rate=args.playback_rate,
        )
        if gsmtc.get("ok"):
            return gsmtc

    if args.action in ("seek_forward", "seek_backward", "fullscreen", "mute_player"):
        hk = _media_control_hotkey_fallback(args)
        if hk.get("ok"):
            return hk

    vk_key = "play_pause" if args.action in ("play", "pause", "play_pause") else args.action
    if vk_key in _MEDIA_VK_MAP:
        _send_hotkey(_MEDIA_VK_MAP[vk_key])
        return {"ok": True, "method": "media_vk", "action": args.action}

    return {"ok": False, "error": f"Could not perform '{args.action}' on any active media player."}


def _list_media_sessions(_args: EmptyWindowArgs) -> dict[str, Any]:
    sessions = list_media_sessions_sync()
    return {"count": len(sessions), "sessions": sessions}


def _virtual_desktop(args: VirtualDesktopArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Virtual desktop controls are Windows-only.")
    combo_map = {
        "new": (_VK_LWIN, _VK_CONTROL, _VK_D),
        "next": (_VK_LWIN, _VK_CONTROL, _VK_RIGHT),
        "previous": (_VK_LWIN, _VK_CONTROL, _VK_LEFT),
        "close": (_VK_LWIN, _VK_CONTROL, _VK_F4),
        "show_desktop": (_VK_LWIN, _VK_D),
    }
    _send_hotkey(*combo_map[args.action])
    return {"action": args.action, "ok": True}


def _open_system_setting(args: OpenSettingArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("System settings URIs are Windows-only.")
    uri = SETTINGS_URIS[args.page]
    os.startfile(uri)  # type: ignore[attr-defined]
    return {"page": args.page, "uri": uri}


def register_desktop_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolDefinition(
            name="list_open_windows",
            category="windows",
            description="List visible open desktop windows.",
            args_schema=EmptyWindowArgs,
            handler=_list_open_windows,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="manage_window",
            category="windows",
            description="Focus, minimize, maximize, restore, close, or snap left/right an open window.",
            args_schema=ManageWindowArgs,
            handler=_manage_window,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="set_brightness",
            category="windows",
            description="Set laptop screen brightness (0-100%).",
            args_schema=SetBrightnessArgs,
            handler=_set_brightness,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="adjust_brightness",
            category="windows",
            description="Increase or decrease screen brightness by a relative percentage (e.g. +10 or -10).",
            args_schema=AdjustBrightnessArgs,
            handler=_adjust_brightness,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="set_app_volume",
            category="volume_media",
            description="Set a specific app's Windows mixer volume (0-100%), e.g. VLC, Spotify, Chrome.",
            args_schema=SetAppVolumeArgs,
            handler=_set_app_volume_tool,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="media_control",
            category="volume_media",
            description=(
                "Control media playback across Spotify, VLC, YouTube (Chrome/Edge), ANY streaming tab, and Windows players: "
                "play, pause, play_pause, next, previous, stop, seek_forward, seek_backward, fullscreen, mute_player, mute_on, mute_off, set_speed."
            ),
            args_schema=MediaControlArgs,
            handler=_media_control,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="list_media_sessions",
            category="volume_media",
            description="List all active Windows media players (Spotify, Chrome/Edge YouTube, VLC) and current track info.",
            args_schema=EmptyWindowArgs,
            handler=_list_media_sessions,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="virtual_desktop",
            category="windows",
            description="Manage Windows virtual desktops: new, next, previous, close, or show_desktop.",
            args_schema=VirtualDesktopArgs,
            handler=_virtual_desktop,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="open_system_setting",
            category="windows",
            description="Open a Windows Settings page (wifi, bluetooth, sound, display, nightlight, battery, colors, dnd, etc.).",
            args_schema=OpenSettingArgs,
            handler=_open_system_setting,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="phone_call",
            category="apps",
            description="Place a phone call via Windows Phone Link (Android & iPhone).",
            args_schema=PhoneCallArgs,
            handler=lambda a: __import__("backend.system.phone_link", fromlist=["place_call"]).place_call(a.target),
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="phone_sms",
            category="apps",
            description="Open an SMS/text message via Windows Phone Link (Android & iPhone).",
            args_schema=PhoneSmsArgs,
            handler=lambda a: __import__("backend.system.phone_link", fromlist=["send_sms"]).send_sms(a.target, a.body),
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="open_phone_link",
            category="apps",
            description="Open Microsoft Phone Link app (Android & iPhone).",
            args_schema=EmptyWindowArgs,
            handler=lambda _a: __import__("backend.system.phone_link", fromlist=["open_phone_link"]).open_phone_link(),
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="play_youtube",
            category="web",
            description="Find the top matching song/video on YouTube and play it directly in Chrome/Edge/default browser.",
            args_schema=PlayYouTubeArgs,
            handler=_play_youtube,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="whatsapp_message",
            category="apps",
            description="Send a message via Windows WhatsApp Desktop app (phone number or contact name).",
            args_schema=WhatsAppMessageArgs,
            handler=lambda a: __import__("backend.system.whatsapp", fromlist=["send_whatsapp_message"]).send_whatsapp_message(
                a.target, a.body, auto_send=a.auto_send
            ),
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="whatsapp_call",
            category="apps",
            description="Open a contact chat in Windows WhatsApp Desktop and place a voice or video call.",
            args_schema=WhatsAppCallArgs,
            handler=lambda a: __import__("backend.system.whatsapp", fromlist=["call_whatsapp"]).call_whatsapp(
                a.target, video=a.video
            ),
            default_risk="auto",
        )
    )
