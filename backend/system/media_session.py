"""Universal Windows media detector & controller (GSMTC + VLC/streaming windows).

Combines two live sources so Apple Dynamic Island-style updates work for ALL players:
1. **Windows GSMTC** (Spotify, Chrome/Edge/Brave/Firefox when broadcasting, Apple Music,
   Media Player) — provides exact play/pause state, artist, timeline position & seek.
2. **Window-title media parser** (VLC media player + Chrome/Edge/Brave/Firefox tabs
   for YouTube, Netflix, Prime Video, JioHotstar, JioCinema, Spotify Web, Twitch,
   SoundCloud, Crunchyroll, SonyLIV, ZEE5, MX Player, Disney+) — catches players
   like VLC that do not expose GSMTC natively!
"""

from __future__ import annotations

import asyncio
import re
import sys
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True, frozen=True)
class MediaSnapshot:
    active: bool
    playing: bool
    title: str
    artist: str
    app: str
    position_sec: float = 0.0
    duration_sec: float = 0.0
    source: str = "gsmtc"  # "gsmtc" or "window"

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "playing": self.playing,
            "title": self.title,
            "artist": self.artist,
            "app": self.app,
            "position_sec": round(self.position_sec, 1),
            "duration_sec": round(self.duration_sec, 1),
            "source": self.source,
        }


INACTIVE_MEDIA = MediaSnapshot(active=False, playing=False, title="", artist="", app="", source="none")
_TICKS_PER_SEC = 10_000_000

_BROWSER_SUFFIXES = (
    " - Google Chrome",
    " - Microsoft Edge",
    " - Brave",
    " - Mozilla Firefox",
    " - Opera",
)

# (needle in tab title, clean app name)
_STREAMING_SITE_PATTERNS: tuple[tuple[str, str], ...] = (
    (" - youtube", "YouTube"),
    (" - netflix", "Netflix"),
    (" - prime video", "Prime Video"),
    (" - amazon prime", "Prime Video"),
    (" - jiohotstar", "JioHotstar"),
    (" - hotstar", "Hotstar"),
    (" - jiocinema", "JioCinema"),
    (" - sonyliv", "SonyLIV"),
    (" - zee5", "ZEE5"),
    (" - twitch", "Twitch"),
    (" - soundcloud", "SoundCloud"),
    (" - crunchyroll", "Crunchyroll"),
    (" - mx player", "MX Player"),
    (" - disney+", "Disney+"),
    (" - apple music", "Apple Music"),
    (" - spotify", "Spotify Web"),
)

_GENERIC_SITE_TITLES = frozenset(
    {
        "youtube",
        "home - youtube",
        "netflix",
        "prime video",
        "jiohotstar",
        "hotstar",
        "jiocinema",
        "twitch",
        "soundcloud",
        "spotify",
        "spotify – web player",
        "spotify - web player",
        "home",
        "browse",
    }
)

_RELEASE_NOISE_RE = re.compile(
    r"(?:\b(?:1080p|720p|2160p|4k|bluray|blu-ray|brrip|webrip|web-dl|hdrip|dvdrip|"
    r"x264|x265|hevc|aac|dts|yify|yts|hindi|english|telugu|marathi|tamil|dubbed|subbed|"
    r"dual[\s.]*audio|esub|hc|hdr|remux|extended|unrated|mp4|mkv|avi|mov|webm)\b|\[[^\]]*\]|\([^\)]*rip[^\)]*\))",
    re.IGNORECASE,
)


def clean_media_filename(raw: str) -> str:
    """Turn release filenames like '[CC].The.Lunchbox.2013.Hindi.1080p.BluRay.YIFY.mp4' into 'The Lunchbox (2013)'."""
    text = raw.strip()
    # Strip trailing VLC label
    text = re.sub(r"\s*-\s*VLC media player\s*$", "", text, flags=re.IGNORECASE).strip()
    if not text or text.lower() in ("vlc media player", "vlc"):
        return ""
    # Strip extension & bracket tags
    text = re.sub(r"\.(mp4|mkv|avi|mov|webm|mp3|flac|m4a|wav|ogg)$", "", text, flags=re.IGNORECASE)
    text = _RELEASE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -–—·")
    # Put standalone year nicely in parentheses if at end: "The Lunchbox 2013" -> "The Lunchbox (2013)"
    text = re.sub(r"\s+((?:19|20)\d{2})$", r" (\1)", text)
    return text[:90]


def parse_window_media_title(title: str) -> MediaSnapshot | None:
    """Extract clean media info from VLC or Chrome/Edge/Brave/Firefox streaming tabs."""
    raw = (title or "").strip()
    if not raw:
        return None
    low = raw.lower()

    # 1. VLC media player
    if low.endswith("vlc media player") or " - vlc media player" in low:
        clean = clean_media_filename(raw)
        if not clean:
            return None
        return MediaSnapshot(
            active=True,
            playing=True,
            title=clean,
            artist="VLC Media Player",
            app="VLC",
            source="window",
        )

    # 2. Browser streaming tabs
    browser_name = ""
    stripped = raw
    for suffix in _BROWSER_SUFFIXES:
        if low.endswith(suffix.lower()):
            browser_name = suffix.replace(" - ", "").replace("Google ", "").replace("Microsoft ", "").replace("Mozilla ", "")
            stripped = raw[: -len(suffix)].strip()
            break
    if not browser_name:
        return None

    # Strip unread notification count prefix e.g. "(33) "
    stripped = re.sub(r"^\(\d+\)\s*", "", stripped).strip()
    s_low = stripped.lower()

    for needle, site_name in _STREAMING_SITE_PATTERNS:
        idx = s_low.rfind(needle)
        if idx == -1:
            continue
        media_title = stripped[:idx].strip(" -–—·|")
        # Ignore bare home pages like "YouTube" or "Netflix"
        if not media_title or media_title.lower() in _GENERIC_SITE_TITLES:
            return MediaSnapshot(
                active=True,
                playing=False,
                title=f"{site_name} Home",
                artist=browser_name,
                app=site_name,
                source="window",
            )
        return MediaSnapshot(
            active=True,
            playing=True,
            title=media_title[:96],
            artist=f"{site_name} · {browser_name}",
            app=site_name,
            source="window",
        )

    # Handle exact site home tab title (e.g. "(33) YouTube - Google Chrome")
    exact_map = {
        "youtube": "YouTube",
        "netflix": "Netflix",
        "prime video": "Prime Video",
        "jiohotstar": "JioHotstar",
        "hotstar": "Hotstar",
        "jiocinema": "JioCinema",
        "twitch": "Twitch",
        "soundcloud": "SoundCloud",
    }
    if s_low in exact_map:
        site = exact_map[s_low]
        return MediaSnapshot(
            active=True,
            playing=False,
            title=f"{site} (browse)",
            artist=browser_name,
            app=site,
            source="window",
        )
    return None


def _friendly_app_name(aumid: str) -> str:
    low = (aumid or "").lower()
    if "spotify" in low:
        return "Spotify"
    if "chrome" in low:
        return "Chrome"
    if "msedge" in low or "edge" in low:
        return "Edge"
    if "firefox" in low:
        return "Firefox"
    if "vlc" in low:
        return "VLC"
    if "applemusic" in low or "itunes" in low:
        return "Apple Music"
    if "brave" in low:
        return "Brave"
    if "opera" in low:
        return "Opera"
    if "zune" in low or "mediaplayer" in low:
        return "Media Player"
    base = (aumid or "").split("!")[0].split(".")[-1]
    return base[:18] or "Media"


def _normalize_playback_status(status: Any) -> bool:
    """Return True when GSMTC PlaybackStatus indicates PLAYING (enum value 4)."""
    try:
        name = getattr(status, "name", "")
        if isinstance(name, str) and name.upper() == "PLAYING":
            return True
        return int(status) == 4
    except Exception:
        return False


def _timedelta_to_sec(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return max(0.0, float(val.total_seconds()))
    except Exception:
        return 0.0


def _matches_target_app(aumid: str, target_app: str | None) -> bool:
    if not target_app:
        return True
    want = target_app.strip().lower()
    low = (aumid or "").lower()
    if want in (
        "youtube",
        "yt",
        "browser",
        "netflix",
        "prime video",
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
    ):
        return any(k in low for k in ("chrome", "msedge", "edge", "firefox", "brave", "opera"))
    if want in ("media player", "mediaplayer", "wmp"):
        return any(k in low for k in ("zune", "mediaplayer"))
    return want in low or want in _friendly_app_name(aumid).lower()


async def _session_to_snapshot(session: Any) -> MediaSnapshot | None:
    playback = session.get_playback_info()
    status_int = int(playback.playback_status) if playback else 0
    if status_int in (0, 1):
        return None
    playing = _normalize_playback_status(playback.playback_status) if playback else False
    props = await session.try_get_media_properties_async()
    title = str(getattr(props, "title", "") or "").strip()[:100]
    artist = str(getattr(props, "artist", "") or "").strip()[:80]
    if not title:
        return None
    tl = session.get_timeline_properties()
    pos_sec = _timedelta_to_sec(getattr(tl, "position", None))
    end_sec = _timedelta_to_sec(getattr(tl, "end_time", None))
    app = _friendly_app_name(str(getattr(session, "source_app_user_model_id", "") or ""))
    return MediaSnapshot(
        active=True,
        playing=playing,
        title=title,
        artist=artist,
        app=app,
        position_sec=pos_sec,
        duration_sec=end_sec,
        source="gsmtc",
    )


def _scan_window_media_sessions() -> list[dict[str, Any]]:
    if sys.platform != "win32":
        return []
    try:
        import pygetwindow as gw
    except ImportError:
        return []
    out: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    try:
        for w in gw.getAllWindows():
            raw = (w.title or "").strip()
            if not raw or raw in seen_titles:
                continue
            snap = parse_window_media_title(raw)
            if snap is None:
                continue
            seen_titles.add(raw)
            d = snap.to_dict()
            d["window_title"] = raw[:140]
            out.append(d)
    except Exception:
        return []
    return out


async def _list_gsmtc_sessions_async() -> list[dict[str, Any]]:
    if sys.platform != "win32":
        return []
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as SessionManager,
        )
    except ImportError:
        return []
    try:
        manager = await SessionManager.request_async()
        out: list[dict[str, Any]] = []
        for s in manager.get_sessions():
            snap = await _session_to_snapshot(s)
            if snap is not None:
                d = snap.to_dict()
                d["aumid"] = str(getattr(s, "source_app_user_model_id", "") or "")
                out.append(d)
        return out
    except Exception:
        return []


def _merge_media_sessions(
    ext_tabs: list[dict[str, Any]],
    gsmtc: list[dict[str, Any]],
    windows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Combine browser_ext (background tabs + timeline) + GSMTC + window fallbacks (VLC)."""
    merged: list[dict[str, Any]] = list(ext_tabs)
    seen_keys = {str(s.get("title", "")).lower()[:28] for s in ext_tabs if s.get("title")}
    seen_apps_ext = {str(s.get("app", "")).lower() for s in ext_tabs if s.get("app")}

    for g in gsmtc:
        key = str(g.get("title", "")).lower()[:28]
        if key and key in seen_keys:
            continue
        merged.append(g)
        if key:
            seen_keys.add(key)

    for w in windows:
        key = str(w.get("title", "")).lower()[:28]
        app_low = str(w.get("app", "")).lower()
        if key and key in seen_keys:
            continue
        if app_low in seen_apps_ext and w.get("source") == "window":
            continue
        merged.append(w)

    source_rank = {"browser_ext": 2, "gsmtc": 1, "window": 0}
    merged.sort(
        key=lambda s: (
            1 if s.get("playing") else 0,
            source_rank.get(str(s.get("source", "")), 0),
            1 if "(browse)" not in str(s.get("title", "")).lower() and "home" not in str(s.get("title", "")).lower() else 0,
        ),
        reverse=True,
    )
    return merged


async def _pick_target_session(manager: Any, target_app: str | None) -> Any | None:
    if target_app:
        fallback = None
        for s in manager.get_sessions():
            aumid = str(getattr(s, "source_app_user_model_id", "") or "")
            if not _matches_target_app(aumid, target_app):
                continue
            pb = s.get_playback_info()
            if pb and _normalize_playback_status(pb.playback_status):
                return s
            fallback = fallback or s
        return fallback
    return manager.get_current_session()


async def _control_gsmtc_async(
    action: str,
    *,
    seconds: int = 10,
    target_app: str | None = None,
    playback_rate: float | None = None,
) -> dict[str, Any]:
    if sys.platform != "win32":
        return {"ok": False, "error": "GSMTC is Windows-only."}
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as SessionManager,
        )
    except ImportError:
        return {"ok": False, "error": "winrt-Windows.Media.Control not installed."}

    try:
        manager = await SessionManager.request_async()
        session = await _pick_target_session(manager, target_app)
        if session is None:
            return {"ok": False, "reason": "no_session"}

        app = _friendly_app_name(str(getattr(session, "source_app_user_model_id", "") or ""))
        ok = False
        detail: dict[str, Any] = {}

        if action == "play":
            ok = bool(await session.try_play_async())
        elif action == "pause":
            ok = bool(await session.try_pause_async())
        elif action == "play_pause":
            ok = bool(await session.try_toggle_play_pause_async())
        elif action == "next":
            ok = bool(await session.try_skip_next_async())
        elif action == "previous":
            ok = bool(await session.try_skip_previous_async())
        elif action == "stop":
            ok = bool(await session.try_stop_async())
        elif action in ("seek_forward", "seek_backward"):
            delta = abs(int(seconds))
            tl = session.get_timeline_properties()
            cur_sec = _timedelta_to_sec(getattr(tl, "position", None))
            end_sec = _timedelta_to_sec(getattr(tl, "end_time", None))
            start_sec = _timedelta_to_sec(getattr(tl, "start_time", None))
            if action == "seek_forward":
                new_sec = cur_sec + delta
                if end_sec > start_sec:
                    new_sec = min(new_sec, max(start_sec, end_sec - 0.5))
            else:
                new_sec = max(start_sec, cur_sec - delta)
            target_ticks = int(round(new_sec * _TICKS_PER_SEC))
            if end_sec > start_sec:
                ok = bool(await session.try_change_playback_position_async(target_ticks))
                detail = {"from_sec": round(cur_sec, 1), "to_sec": round(new_sec, 1), "seconds": delta}
            if not ok:
                ok = bool(
                    await (session.try_fast_forward_async() if action == "seek_forward" else session.try_rewind_async())
                )
                detail = {"seconds": delta, "relative_command": True}
        elif action == "set_speed" and playback_rate is not None:
            rate = max(0.25, min(3.0, float(playback_rate)))
            ok = bool(await session.try_change_playback_rate_async(rate))
            detail = {"playback_rate": rate}
        else:
            return {"ok": False, "reason": "unsupported_action", "app": app}

        return {"ok": ok, "method": "gsmtc", "app": app, "action": action, **detail}
    except Exception as exc:
        return {"ok": False, "reason": str(exc)[:160]}


def _run_coro_sync(coro: Any, fallback: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        try:
            return asyncio.run(coro)
        except Exception:
            return fallback
    coro.close()
    return fallback


_gsmtc_fail_until: float = 0.0


def _run_gsmtc_with_timeout(coro_factory: Any, fallback: Any, timeout_sec: float = 1.0) -> Any:
    """Run WinRT GSMTC inside a daemon thread with hard timeout + 25s circuit breaker.

    Prevents a hung WinRT COM apartment (e.g. Chrome/Spotify session lock) from
    ever blocking Dynamic Island updates or FastAPI worker threads.
    """
    import threading
    import time

    global _gsmtc_fail_until
    if time.monotonic() < _gsmtc_fail_until:
        return fallback

    result_box: list[Any] = []
    done = threading.Event()

    def _worker() -> None:
        try:
            async def _wrapped() -> Any:
                return await asyncio.wait_for(coro_factory(), timeout=timeout_sec)

            result_box.append(asyncio.run(_wrapped()))
        except Exception:
            pass
        finally:
            done.set()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    if not done.wait(timeout=timeout_sec + 0.25):
        _gsmtc_fail_until = time.monotonic() + 25.0
        return fallback
    return result_box[0] if result_box else fallback


def list_media_sessions_sync() -> list[dict[str, Any]]:
    """Return merged active media sessions across browser extension + GSMTC + VLC/streaming windows."""
    if sys.platform != "win32":
        return []
    from backend.system.browser_bridge import get_browser_bridge
    from backend.tools.windows_os import get_app_audio_states

    ext_tabs = get_browser_bridge().get_tabs()
    gsmtc = _run_gsmtc_with_timeout(_list_gsmtc_sessions_async, [], timeout_sec=1.0)
    windows = _scan_window_media_sessions()
    merged = _merge_media_sessions(ext_tabs, gsmtc, windows)

    # Enrich every session with live per-app Windows mixer mute/volume state (pycaw)
    audio_map = get_app_audio_states()
    for s in merged:
        app_low = str(s.get("app", "")).lower()
        proc_key = None
        if "vlc" in app_low:
            proc_key = "vlc"
        elif "spotify" in app_low and s.get("source") != "browser_ext":
            proc_key = "spotify"
        elif s.get("source") == "browser_ext" or app_low in ("youtube", "netflix", "prime video", "chrome"):
            proc_key = "chrome" if "chrome" in audio_map else ("msedge" if "msedge" in audio_map else None)
        elif "edge" in app_low:
            proc_key = "msedge"
        elif "firefox" in app_low:
            proc_key = "firefox"
        elif "brave" in app_low:
            proc_key = "brave"
        if proc_key and proc_key in audio_map:
            info = audio_map[proc_key]
            # Preserve per-tab mute True if Chrome tab/video itself is muted, else reflect mixer mute
            s["muted"] = bool(s.get("muted") or info.get("muted"))
            s["volume_percent"] = int(info.get("volume_percent", 100))
        else:
            s.setdefault("muted", False)
    return merged


def get_current_media_sync() -> MediaSnapshot:
    """Return primary active media snapshot (GSMTC first, then VLC/streaming window fallback)."""
    sessions = list_media_sessions_sync()
    if not sessions:
        return INACTIVE_MEDIA
    s = sessions[0]
    return MediaSnapshot(
        active=True,
        playing=bool(s.get("playing")),
        title=str(s.get("title", "")),
        artist=str(s.get("artist", "")),
        app=str(s.get("app", "Media")),
        position_sec=float(s.get("position_sec", 0.0)),
        duration_sec=float(s.get("duration_sec", 0.0)),
        source=str(s.get("source", "window")),
    )


async def get_current_media() -> MediaSnapshot:
    """Non-blocking fetch safe to call from FastAPI's event loop."""
    return await asyncio.to_thread(get_current_media_sync)


async def list_media_sessions() -> list[dict[str, Any]]:
    return await asyncio.to_thread(list_media_sessions_sync)


def control_media_session_sync(
    action: str,
    *,
    seconds: int = 10,
    target_app: str | None = None,
    playback_rate: float | None = None,
) -> dict[str, Any]:
    return _run_gsmtc_with_timeout(
        lambda: _control_gsmtc_async(
            action,
            seconds=seconds,
            target_app=target_app,
            playback_rate=playback_rate,
        ),
        {"ok": False, "reason": "gsmtc_timeout"},
        timeout_sec=1.2,
    )
