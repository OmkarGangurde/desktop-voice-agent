"""Windows WhatsApp Desktop messaging & calling helper.

Uses the official ``whatsapp://`` URI scheme + safe foreground keyboard
automation (ONLY sends keystrokes after verifying the active window is actually
WhatsApp Desktop). Works with both phone numbers and contact names!
"""

from __future__ import annotations

import os
import re
import sys
import time
from typing import Any
from urllib.parse import quote

_DIGITS_RE = re.compile(r"[^\d]")


def _is_phone_number(target: str) -> bool:
    digits = _DIGITS_RE.sub("", target or "")
    return len(digits) >= 7 and not any(ch.isalpha() for ch in (target or "").strip())


def _focus_whatsapp_window(timeout_sec: float = 4.0) -> bool:
    """Wait briefly for WhatsApp Desktop window and bring it to foreground."""
    if sys.platform != "win32":
        return False
    try:
        import win32con
        import win32gui
    except ImportError:
        return False

    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        found: list[int] = []

        def _enum(hwnd: int, _extra: Any) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = (win32gui.GetWindowText(hwnd) or "").lower()
            if "whatsapp" in title and "chrome" not in title and "edge" not in title:
                found.append(hwnd)

        win32gui.EnumWindows(_enum, None)
        if found:
            hwnd = found[0]
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
                time.sleep(0.25)
                return "whatsapp" in (win32gui.GetWindowText(win32gui.GetForegroundWindow()) or "").lower()
            except Exception:
                return False
        time.sleep(0.2)
    return False


def _send_vk(vk: int) -> None:
    import ctypes

    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def _send_combo(mod_vk: int, key_vk: int, shift_vk: int | None = None) -> None:
    import ctypes

    user32 = ctypes.windll.user32
    user32.keybd_event(mod_vk, 0, 0, 0)
    if shift_vk is not None:
        user32.keybd_event(shift_vk, 0, 0, 0)
    user32.keybd_event(key_vk, 0, 0, 0)
    user32.keybd_event(key_vk, 0, 2, 0)
    if shift_vk is not None:
        user32.keybd_event(shift_vk, 0, 2, 0)
    user32.keybd_event(mod_vk, 0, 2, 0)


def _paste_text(text: str) -> None:
    import pyperclip

    pyperclip.copy(text)
    time.sleep(0.08)
    _send_combo(0x11, 0x56)  # Ctrl+V
    time.sleep(0.12)


def _search_and_open_contact(name: str) -> bool:
    """Inside focused WhatsApp Desktop, search a contact via Ctrl+F and open the top chat."""
    if not _focus_whatsapp_window(4.0):
        return False
    _send_combo(0x11, 0x46)  # Ctrl+F (search chats)
    time.sleep(0.25)
    _paste_text(name)
    time.sleep(0.65)
    _send_vk(0x28)  # Down arrow -> top search result
    time.sleep(0.15)
    _send_vk(0x0D)  # Enter -> open chat
    time.sleep(0.45)
    return True


def send_whatsapp_message(target: str, body: str, *, auto_send: bool = True) -> dict[str, Any]:
    """Send (or pre-fill) a WhatsApp message via Windows WhatsApp Desktop."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows-only"}
    cleaned_target = (target or "").strip()
    cleaned_body = (body or "").strip()
    if not cleaned_target:
        return {"ok": False, "error": "Missing WhatsApp recipient."}

    if _is_phone_number(cleaned_target):
        digits = _DIGITS_RE.sub("", cleaned_target)
        uri = f"whatsapp://send?phone={digits}&text={quote(cleaned_body)}"
        try:
            os.startfile(uri)  # type: ignore[attr-defined]
        except Exception as exc:
            return {"ok": False, "error": f"WhatsApp Desktop not installed or unavailable: {exc}"}
        sent = False
        if auto_send and cleaned_body:
            time.sleep(1.6)
            if _focus_whatsapp_window(3.0):
                _send_vk(0x0D)  # Enter sends the pre-filled message
                sent = True
        return {"ok": True, "target": cleaned_target, "sent": sent, "mode": "phone_uri"}

    # Contact name workflow via WhatsApp Desktop search
    try:
        os.startfile("whatsapp:")  # type: ignore[attr-defined]
    except Exception as exc:
        return {"ok": False, "error": f"WhatsApp Desktop not installed or unavailable: {exc}"}
    opened = _search_and_open_contact(cleaned_target)
    sent = False
    if opened and cleaned_body:
        _paste_text(cleaned_body)
        if auto_send:
            _send_vk(0x0D)  # Enter sends message
            sent = True
    return {"ok": opened, "target": cleaned_target, "sent": sent, "mode": "desktop_search"}


def call_whatsapp(target: str, *, video: bool = False) -> dict[str, Any]:
    """Open a contact's chat in WhatsApp Desktop and trigger voice/video call shortcut."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows-only"}
    cleaned_target = (target or "").strip()
    if not cleaned_target:
        return {"ok": False, "error": "Missing WhatsApp contact."}

    try:
        if _is_phone_number(cleaned_target):
            digits = _DIGITS_RE.sub("", cleaned_target)
            os.startfile(f"whatsapp://send?phone={digits}")  # type: ignore[attr-defined]
            time.sleep(1.4)
            opened = _focus_whatsapp_window(3.0)
        else:
            os.startfile("whatsapp:")  # type: ignore[attr-defined]
            opened = _search_and_open_contact(cleaned_target)
    except Exception as exc:
        return {"ok": False, "error": f"WhatsApp Desktop not installed or unavailable: {exc}"}

    if opened:
        # Official WhatsApp Desktop Windows shortcut: Ctrl+Shift+C (voice) / Ctrl+Shift+V (video)
        # Note: some versions ignore global shortcut — chat stays open so user sees 1-click call icon
        time.sleep(0.25)
        if video:
            _send_combo(0x11, 0x56, shift_vk=0x10)  # Ctrl+Shift+V
        else:
            _send_combo(0x11, 0x43, shift_vk=0x10)  # Ctrl+Shift+C
    return {
        "ok": opened,
        "target": cleaned_target,
        "video": video,
        "note": "Opened WhatsApp chat & triggered call shortcut.",
    }
