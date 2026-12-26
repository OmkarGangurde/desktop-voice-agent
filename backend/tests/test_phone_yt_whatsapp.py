"""Unit tests for wpndatabase Phone Link watcher, direct YouTube play, and WhatsApp intents."""

from __future__ import annotations

from backend.system.phone_watcher import parse_toast_xml
from backend.tools.fast_intent import match_fast_intent


def test_parse_toast_xml_iphone_call_and_whatsapp() -> None:
    call_xml = (
        '<toast launch="ms-phone:phonenotifications?packagename=com.apple.mobilephone">'
        "<visual><binding><text></text><text>Aarav</text><text>Incoming call</text></binding></visual>"
        "</toast>"
    )
    n1 = parse_toast_xml(call_xml, "Microsoft.YourPhone_8wekyb3d8bbwe!YourPhoneNotifications_com.apple.mobilephone")
    assert n1 is not None
    assert n1.kind == "call"
    assert n1.platform == "iphone"
    assert n1.sender == "Aarav"

    wa_xml = (
        "<toast><visual><binding><text>Priya</text><text>See you at 5!</text></binding></visual></toast>"
    )
    n2 = parse_toast_xml(wa_xml, "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App")
    assert n2 is not None
    assert n2.kind == "message"
    assert n2.app == "WhatsApp"
    assert n2.sender == "Priya"
    assert "See you at 5!" in n2.preview

    # Data-bound Phone Link template ({Name} / {CallLabel}) resolves cleanly from NotificationData!
    bound_xml = (
        "<toast><visual><binding><text>{Name}</text><text>{CallLabel}</text></binding></visual></toast>"
    )
    n3 = parse_toast_xml(
        bound_xml,
        "Microsoft.YourPhone_8wekyb3d8bbwe!YourPhoneCalling",
        data_map={"Name": "+91 98765 00000", "CallLabel": "Incoming Call"},
    )
    assert n3 is not None
    assert n3.kind == "call"
    assert n3.sender == "+91 98765 00000"
    assert "Incoming Call" in n3.preview
    assert "{" not in n3.sender and "}" not in n3.preview


def test_play_youtube_direct_intent() -> None:
    res = match_fast_intent("play Kesariya on youtube on chrome")
    assert res is not None
    assert res.tool_name == "play_youtube"
    assert res.args["query"].lower() == "kesariya"
    assert res.args["browser"] == "chrome"

    # Explicit search still opens results page
    srch = match_fast_intent("search youtube for python tutorial")
    assert srch is not None
    assert srch.tool_name == "open_url"
    assert "results?search_query=" in srch.args["url"]


def test_whatsapp_message_and_call_intents() -> None:
    msg = match_fast_intent("send whatsapp message to Rahul saying hello there")
    assert msg is not None
    assert msg.tool_name == "whatsapp_message"
    assert msg.args["target"] == "Rahul"
    assert msg.args["body"] == "hello there"

    call = match_fast_intent("call Rahul on whatsapp")
    assert call is not None
    assert call.tool_name == "whatsapp_call"
    assert call.args["target"] == "Rahul"
    assert call.args["video"] is False

    vcall = match_fast_intent("video call Rahul on whatsapp")
    assert vcall is not None
    assert vcall.tool_name == "whatsapp_call"
    assert vcall.args["video"] is True

    # Real-world Whisper transcripts captured in screenshot
    upon = match_fast_intent("call Tarang Jyakta upon whatsapp.")
    assert upon is not None
    assert upon.tool_name == "whatsapp_call"
    assert upon.args["target"] == "Tarang Jyakta"

    filler = match_fast_intent("Okay, let's do it. Amma, send high to Tarangjakta on WhatsApp.")
    assert filler is not None
    assert filler.tool_name == "whatsapp_message"
    assert filler.args["target"] == "Tarangjakta"
    assert filler.args["body"] == "high"
