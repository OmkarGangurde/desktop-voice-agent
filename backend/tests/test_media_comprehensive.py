"""Unit tests for multilingual media controls, seeking, app targeting, and relative volume."""

from __future__ import annotations

from backend.system.media_session import (
    _matches_target_app,
    _timedelta_to_sec,
    clean_media_filename,
    parse_window_media_title,
)
from backend.tools.fast_intent import match_fast_intent
from datetime import timedelta


def test_media_transport_and_app_targeting_en() -> None:
    fi = match_fast_intent("pause Spotify")
    assert fi is not None and fi.tool_name == "media_control"
    assert fi.args == {"action": "pause", "target_app": "spotify"}

    fi2 = match_fast_intent("resume VLC media player")
    assert fi2 is not None and fi2.tool_name == "media_control"
    assert fi2.args == {"action": "play", "target_app": "vlc"}

    fi3 = match_fast_intent("next video on YouTube")
    assert fi3 is not None and fi3.tool_name == "media_control"
    assert fi3.args == {"action": "next", "target_app": "youtube"}

    fi4 = match_fast_intent("previous track on Spotify")
    assert fi4 is not None and fi4.tool_name == "media_control"
    assert fi4.args == {"action": "previous", "target_app": "spotify"}

    fi5 = match_fast_intent("stop playback on Chrome")
    assert fi5 is not None and fi5.tool_name == "media_control"
    assert fi5.args == {"action": "stop", "target_app": "chrome"}


def test_media_seek_speed_fullscreen_mute_en() -> None:
    ff = match_fast_intent("fast forward 30 seconds on YouTube")
    assert ff is not None and ff.tool_name == "media_control"
    assert ff.args == {"action": "seek_forward", "seconds": 30, "target_app": "youtube"}

    ff_min = match_fast_intent("skip ahead 2 minutes on VLC")
    assert ff_min is not None and ff_min.args == {"action": "seek_forward", "seconds": 120, "target_app": "vlc"}

    rw = match_fast_intent("rewind 15 seconds")
    assert rw is not None and rw.args == {"action": "seek_backward", "seconds": 15, "target_app": None}

    sp = match_fast_intent("playback speed 1.5x on YouTube")
    assert sp is not None and sp.args == {"action": "set_speed", "playback_rate": 1.5, "target_app": "youtube"}

    fs = match_fast_intent("fullscreen on VLC")
    assert fs is not None and fs.args == {"action": "fullscreen", "target_app": "vlc"}

    mp = match_fast_intent("mute youtube")
    assert mp is not None and mp.args == {"action": "mute_on", "target_app": "youtube"}


def test_media_and_volume_multilingual() -> None:
    # Hindi
    hi_vol_up = match_fast_intent("आवाज बढ़ाओ")
    assert hi_vol_up is not None and hi_vol_up.tool_name == "adjust_volume" and hi_vol_up.args["delta_percent"] > 0
    hi_vol_dn = match_fast_intent("आवाज कम करो")
    assert hi_vol_dn is not None and hi_vol_dn.tool_name == "adjust_volume" and hi_vol_dn.args["delta_percent"] < 0
    hi_ff = match_fast_intent("यूट्यूब 30 सेकंड आगे बढ़ाओ")
    assert hi_ff is not None and hi_ff.tool_name == "media_control"
    assert hi_ff.args == {"action": "seek_forward", "seconds": 30, "target_app": "youtube"}
    hi_rw = match_fast_intent("15 सेकंड पीछे करो")
    assert hi_rw is not None and hi_rw.args == {"action": "seek_backward", "seconds": 15, "target_app": None}
    hi_pause = match_fast_intent("स्पॉटिफ़ाई पॉज करो")
    assert hi_pause is not None and hi_pause.args["action"] == "pause" and hi_pause.args["target_app"] == "spotify"

    # Marathi
    mr_vol_up = match_fast_intent("आवाज वाढवा")
    assert mr_vol_up is not None and mr_vol_up.tool_name == "adjust_volume" and mr_vol_up.args["delta_percent"] > 0
    mr_ff = match_fast_intent("20 सेकंद पुढे करा")
    assert mr_ff is not None and mr_ff.args == {"action": "seek_forward", "seconds": 20, "target_app": None}
    mr_rw = match_fast_intent("10 सेकंद मागे घ्या")
    assert mr_rw is not None and mr_rw.args == {"action": "seek_backward", "seconds": 10, "target_app": None}

    # Telugu
    te_vol_up = match_fast_intent("వాల్యూమ్ పెంచు")
    assert te_vol_up is not None and te_vol_up.tool_name == "adjust_volume" and te_vol_up.args["delta_percent"] > 0
    te_vol_dn = match_fast_intent("వాల్యూమ్ తగ్గించు")
    assert te_vol_dn is not None and te_vol_dn.tool_name == "adjust_volume" and te_vol_dn.args["delta_percent"] < 0
    te_ff = match_fast_intent("30 సెకన్లు ముందుకు జరపండి")
    assert te_ff is not None and te_ff.args == {"action": "seek_forward", "seconds": 30, "target_app": None}
    te_rw = match_fast_intent("15 సెకన్లు వెనక్కి జరపండి")
    assert te_rw is not None and te_rw.args == {"action": "seek_backward", "seconds": 15, "target_app": None}


def test_relative_volume_and_brightness_en() -> None:
    vu = match_fast_intent("increase volume by 15%")
    assert vu is not None and vu.tool_name == "adjust_volume" and vu.args == {"delta_percent": 15}
    vd = match_fast_intent("decrease volume")
    assert vd is not None and vd.tool_name == "adjust_volume" and vd.args == {"delta_percent": -10}
    bu = match_fast_intent("increase brightness")
    assert bu is not None and bu.tool_name == "adjust_brightness" and bu.args["delta_percent"] > 0
    bd = match_fast_intent("dimmer")
    assert bd is not None and bd.tool_name == "adjust_brightness" and bd.args["delta_percent"] < 0


def test_gsmtc_target_app_matching_and_timedelta() -> None:
    assert _matches_target_app("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "spotify") is True
    assert _matches_target_app("Chrome", "youtube") is True
    assert _matches_target_app("MSEdge", "youtube") is True
    assert _matches_target_app("vlc.exe", "vlc") is True
    assert _matches_target_app("Spotify", "vlc") is False
    assert _timedelta_to_sec(timedelta(seconds=42.5)) == 42.5
    assert _timedelta_to_sec(None) == 0.0


def test_window_media_title_parser_vlc_and_streaming() -> None:
    vlc = parse_window_media_title("[CC].The.Lunchbox.2013.Hindi.1080p.BluRay.YIFY.mp4 - VLC media player")
    assert vlc is not None
    assert vlc.app == "VLC"
    assert vlc.title == "The Lunchbox (2013)"
    assert vlc.playing is True
    assert vlc.source == "window"

    yt = parse_window_media_title("(33) Arijit Singh Live - YouTube - Google Chrome")
    assert yt is not None and yt.app == "YouTube" and yt.title == "Arijit Singh Live" and yt.playing is True

    nf = parse_window_media_title("Stranger Things - Netflix - Google Chrome")
    assert nf is not None and nf.app == "Netflix" and nf.title == "Stranger Things"

    pv = parse_window_media_title("Mirzapur - Prime Video - Microsoft Edge")
    assert pv is not None and pv.app == "Prime Video" and pv.title == "Mirzapur"

    sp = parse_window_media_title("Kesariya · Arijit Singh - Spotify - Google Chrome")
    assert sp is not None and sp.app == "Spotify Web" and "Kesariya" in sp.title

    assert clean_media_filename("VLC media player") == ""
    assert parse_window_media_title("New Tab - Google Chrome") is None


def test_targeted_vlc_never_calls_gsmtc_or_global_vk(monkeypatch) -> None:
    import sys

    from backend.tools import desktop_agent

    if sys.platform != "win32":
        return

    gsmtc_called = {"n": 0}
    vk_called = {"n": 0}

    def _fail_gsmtc(*_a, **_kw):
        gsmtc_called["n"] += 1
        return {"ok": False}

    def _fail_vk(*_a, **_kw):
        vk_called["n"] += 1

    monkeypatch.setattr(desktop_agent, "control_media_session_sync", _fail_gsmtc)
    monkeypatch.setattr(desktop_agent, "_send_hotkey", _fail_vk)
    monkeypatch.setattr(
        desktop_agent,
        "_media_control_hotkey_fallback",
        lambda _args: {"ok": False, "error": "vlc not focused"},
    )

    res = desktop_agent._media_control(desktop_agent.MediaControlArgs(action="play_pause", target_app="VLC"))
    assert res["ok"] is False
    assert gsmtc_called["n"] == 0
    assert vk_called["n"] == 0


def test_targeted_browser_never_leaks_to_global_vk(monkeypatch) -> None:
    import sys

    from backend.system import browser_bridge
    from backend.tools import desktop_agent

    if sys.platform != "win32":
        return

    class _FakeBridge:
        def is_connected(self):
            return False

        def get_tabs(self):
            return []

    vk_called = {"n": 0}
    monkeypatch.setattr(browser_bridge, "get_browser_bridge", lambda: _FakeBridge())
    monkeypatch.setattr(desktop_agent, "control_media_session_sync", lambda *_a, **_kw: {"ok": False})
    monkeypatch.setattr(desktop_agent, "_media_control_hotkey_fallback", lambda _args: {"ok": False})
    monkeypatch.setattr(desktop_agent, "_send_hotkey", lambda *_a: vk_called.__setitem__("n", vk_called["n"] + 1))

    res = desktop_agent._media_control(desktop_agent.MediaControlArgs(action="play_pause", target_app="YouTube"))
    assert res["ok"] is False
    assert vk_called["n"] == 0


def test_compound_volume_brightness_and_player_mute_intents() -> None:
    from backend.tools.fast_intent import match_fast_intent, match_fast_intents

    b = match_fast_intent("decrease brightness to 10%.")
    assert b is not None and b.tool_name == "set_brightness" and b.args == {"percent": 10}

    u = match_fast_intent("unmute VLC")
    assert u is not None and u.tool_name == "media_control" and u.args == {"action": "mute_off", "target_app": "vlc"}

    ms = match_fast_intent("mute Spotify")
    assert ms is not None and ms.tool_name == "media_control" and ms.args == {"action": "mute_on", "target_app": "spotify"}

    av = match_fast_intent("increase VLC volume to 80%")
    assert av is not None and av.tool_name == "set_app_volume" and av.args == {"app_name": "vlc", "level_percent": 80}

    comp = match_fast_intents("Increase Unmute VLC and increase volume to 80%.")
    assert len(comp) == 2
    assert comp[0].tool_name == "media_control" and comp[0].args == {"action": "mute_off", "target_app": "vlc"}
    assert comp[1].tool_name == "set_volume" and comp[1].args == {"level_percent": 80}


def test_generic_media_control_targets_active_playing_player(monkeypatch) -> None:
    import sys

    from backend.tools import desktop_agent

    if sys.platform != "win32":
        return

    called_apps: list[str] = []
    monkeypatch.setattr(
        desktop_agent,
        "list_media_sessions_sync",
        lambda: [
            {"app": "VLC", "playing": False, "title": "Movie"},
            {"app": "YouTube", "playing": False, "title": "Song"},
            {"app": "fprime.at", "playing": True, "title": "Watch Obsession"},
        ],
    )
    monkeypatch.setattr(
        desktop_agent,
        "_media_control_targeted",
        lambda args: (called_apps.append(args.target_app or ""), {"ok": True, "app": args.target_app})[1],
    )

    res = desktop_agent._media_control(desktop_agent.MediaControlArgs(action="pause"))
    assert res["ok"] is True
    assert called_apps == ["fprime.at"]

    # When preferred_app is playing, it wins
    called_apps.clear()
    monkeypatch.setattr(
        desktop_agent,
        "list_media_sessions_sync",
        lambda: [
            {"app": "fprime.at", "playing": True, "title": "Watch Obsession"},
            {"app": "VLC", "playing": True, "title": "Movie"},
        ],
    )
    res2 = desktop_agent._media_control(
        desktop_agent.MediaControlArgs(action="seek_forward", seconds=15),
        preferred_app="VLC",
    )
    assert res2["ok"] is True
    assert called_apps == ["VLC"]


def test_third_party_domain_never_hijacks_vlc_or_gsmtc(monkeypatch) -> None:
    import sys

    from backend.system import browser_bridge
    from backend.tools import desktop_agent

    if sys.platform != "win32":
        return

    class _FakeBridge:
        def is_connected(self):
            return True

        def get_tab_for_app(self, _app):
            return {"tab_id": 99, "title": "Watch Obsession", "app": "fprime.at"}

        def send_command_sync(self, *_a, **_kw):
            return {"ok": False, "reason": "no_video"}

    gsmtc_hits = {"n": 0}
    monkeypatch.setattr(browser_bridge, "get_browser_bridge", lambda: _FakeBridge())
    monkeypatch.setattr(desktop_agent, "control_media_session_sync", lambda *_a, **_kw: (gsmtc_hits.__setitem__("n", gsmtc_hits["n"] + 1), {"ok": True})[1])
    monkeypatch.setattr(desktop_agent, "_media_control_hotkey_fallback", lambda _a: {"ok": True, "method": "hotkey:vlc"})

    res = desktop_agent._media_control(desktop_agent.MediaControlArgs(action="play_pause", target_app="fprime.at", tab_id=99))
    assert gsmtc_hits["n"] == 0
    assert res.get("method") != "hotkey:vlc"

