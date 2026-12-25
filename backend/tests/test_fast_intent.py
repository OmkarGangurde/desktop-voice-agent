"""Unit tests for backend.tools.fast_intent (<1 ms deterministic OS intents)."""

from __future__ import annotations

from backend.tools.fast_intent import match_fast_intent


def test_fast_intent_open_allowlisted_app() -> None:
    fi = match_fast_intent("Open VS Code please.")
    assert fi is not None
    assert fi.tool_name == "open_app"
    assert fi.args == {"app_name": "vs code"}

    fi2 = match_fast_intent("launch chrome")
    assert fi2 is not None and fi2.args == {"app_name": "chrome"}

    # Non-allowlisted app falls through to LLM
    assert match_fast_intent("open some random obscure program") is None


def test_fast_intent_volume_mute_and_power() -> None:
    v = match_fast_intent("Set volume to 45%")
    assert v is not None and v.tool_name == "set_volume" and v.args == {"level_percent": 45}

    m = match_fast_intent("mute")
    assert m is not None and m.tool_name == "set_mute" and m.args == {"muted": True}

    u = match_fast_intent("unmute audio")
    assert u is not None and u.tool_name == "set_mute" and u.args == {"muted": False}

    st = match_fast_intent("what's my battery")
    assert st is not None and st.tool_name == "get_system_status"

    lk = match_fast_intent("lock my laptop")
    assert lk is not None and lk.tool_name == "system_power" and lk.args == {"action": "lock"}

    assert match_fast_intent("Explain quantum entanglement simply") is None


def test_fast_intent_sites_search_desktop_and_settings() -> None:
    yt = match_fast_intent("open YouTube on Chrome.")
    assert yt is not None
    assert yt.tool_name == "open_url"
    assert yt.args == {"url": "https://www.youtube.com", "browser": "chrome"}

    yt2 = match_fast_intent("open chrome and open youtube")
    assert yt2 is not None and yt2.tool_name == "open_url"
    assert yt2.args["browser"] == "chrome" and "youtube.com" in yt2.args["url"]

    yts = match_fast_intent("play Arijit Singh on YouTube")
    assert yts is not None and yts.tool_name == "open_url"
    assert "youtube.com/results?search_query=" in yts.args["url"]

    gs = match_fast_intent("search google for weather pune")
    assert gs is not None and gs.tool_name == "open_url"
    assert "google.com/search?q=" in gs.args["url"]

    hi_yt = match_fast_intent("यूट्यूब खोलो")
    assert hi_yt is not None and hi_yt.tool_name == "open_url"
    assert "youtube.com" in hi_yt.args["url"]

    vd = match_fast_intent("new virtual desktop")
    assert vd is not None and vd.tool_name == "virtual_desktop" and vd.args == {"action": "new"}

    ws = match_fast_intent("open wifi settings")
    assert ws is not None and ws.tool_name == "open_system_setting" and ws.args == {"page": "wifi"}

    ss = match_fast_intent("take screenshot")
    assert ss is not None and ss.tool_name == "capture_screen" and ss.args["copy_to_clipboard"] is True

    dt = match_fast_intent("what's today's date and view.")
    assert dt is not None and dt.tool_name == "get_date"
