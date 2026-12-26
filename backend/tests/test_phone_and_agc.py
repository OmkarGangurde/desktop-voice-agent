"""Unit tests for Phone Link helpers, voice intents, and AGC audio normalization."""

from __future__ import annotations

import numpy as np

from backend.audio.listener import normalize_audio_agc
from backend.system.phone_link import clean_phone_number, get_phone_status, make_notification
from backend.tools.fast_intent import match_fast_intent


def test_normalize_audio_agc_boosts_quiet_speech_without_clipping() -> None:
    quiet = np.sin(np.linspace(0, 100, 4800, dtype=np.float32)) * 0.02
    boosted = normalize_audio_agc(quiet)
    rms_before = float(np.sqrt(np.mean(quiet * quiet)))
    rms_after = float(np.sqrt(np.mean(boosted * boosted)))
    assert rms_after > rms_before * 4.0
    assert float(np.max(np.abs(boosted))) <= 0.97

    # Pure silence stays near zero
    silent = np.zeros(1600, dtype=np.float32)
    assert float(np.max(np.abs(normalize_audio_agc(silent)))) == 0.0


def test_phone_link_helpers_and_notification() -> None:
    assert clean_phone_number("+91 (987) 654-3210") == "+919876543210"
    ev = make_notification(
        kind="call",
        platform="iphone",
        sender="  Aarav  ",
        preview="Incoming call",
        number="+91 98765 43210",
    )
    assert ev.kind == "call"
    assert ev.platform == "iphone"
    assert ev.sender == "Aarav"
    assert ev.number == "+919876543210"
    st = get_phone_status()
    assert st["supports"] == ["android", "iphone"]
    assert st["webhook_url"].endswith("/api/phone/notify")


def test_phone_voice_fast_intents() -> None:
    c0 = match_fast_intent("call.")
    assert c0 is not None and c0.tool_name == "open_phone_link"

    c1 = match_fast_intent("call +919876543210")
    assert c1 is not None and c1.tool_name == "phone_call" and c1.args["target"] == "+919876543210"

    s1 = match_fast_intent("text Rahul saying I will be late")
    assert s1 is not None and s1.tool_name == "phone_sms"
    assert s1.args["target"] == "Rahul" and "late" in s1.args["body"]

    op = match_fast_intent("open phone link")
    assert op is not None and op.tool_name == "open_phone_link"
