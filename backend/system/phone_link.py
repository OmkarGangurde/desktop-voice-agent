"""Portable Windows Phone Link & cross-platform phone bridge (Android & iPhone).

Supports three seamless layers:
1. Native Windows Phone Link deep-links (`tel:`, `sms:?body=`, `ms-phone:`) —
   works on BOTH Android and iPhone paired via Microsoft Phone Link.
2. Universal local notification webhook (`POST /api/phone/notify`) — lets Android
   (Tasker/MacroDroid/Automate) and iPhone (iOS Shortcuts) forward live calls,
   SMS, WhatsApp & app alerts straight into Mama's Dynamic Island (<20 ms)
   ONLY while Mama is active.
3. Opportunistic WinRT `UserNotificationListener` watcher — activates cleanly
   when running with packaged MSIX identity and degrades gracefully otherwise.
"""

from __future__ import annotations

import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote

_PHONE_CLEAN_RE = re.compile(r"[^\d+]")


@dataclass(slots=True)
class PhoneNotification:
    id: str
    kind: str  # "call" | "message" | "notification"
    platform: str  # "android" | "iphone" | "phone_link"
    sender: str
    preview: str
    app: str
    number: str = ""
    ts: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def clean_phone_number(raw: str) -> str:
    return _PHONE_CLEAN_RE.sub("", (raw or "").strip())


def is_phone_link_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import psutil

        for proc in psutil.process_iter(["name"]):
            nm = (proc.info.get("name") or "").lower()
            if "phoneexperiencehost" in nm or "yourphone" in nm:
                return True
    except Exception:
        pass
    return False


def check_winrt_notification_access() -> str:
    """Return 'allowed' | 'denied' | 'requires_msix' | 'unsupported'."""
    if sys.platform != "win32":
        return "unsupported"
    try:
        import winrt.windows.ui.notifications.management as mgmt  # type: ignore[import-not-found]
    except ImportError:
        return "requires_msix"
    try:
        listener = mgmt.UserNotificationListener.current
        # Access status without crashing unpackaged Win32 apps
        status = getattr(listener, "get_access_status", lambda: 2)()
        if int(status) == 1:
            return "allowed"
        if int(status) == 2:
            return "denied"
        return "requires_msix"
    except Exception:
        return "requires_msix"


def get_phone_status() -> dict[str, Any]:
    return {
        "phone_link_running": is_phone_link_running(),
        "winrt_listener_status": check_winrt_notification_access(),
        "webhook_url": "http://127.0.0.1:8000/api/phone/notify",
        "supports": ["android", "iphone"],
        "protocols": ["tel:", "sms:", "ms-phone:"],
    }


def open_phone_link() -> dict[str, Any]:
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows-only"}
    try:
        os.startfile("ms-phone:")  # type: ignore[attr-defined]
        return {"ok": True, "uri": "ms-phone:"}
    except Exception as exc:
        return {"ok": False, "error": f"Phone Link not installed or unavailable: {exc}"}


def control_phone_call(action: str) -> dict[str, Any]:
    """Directly click Answer / Accept on PC or Decline / End call on Phone Link toast or app."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows-only"}
    norm = (action or "").strip().lower()
    if norm not in ("answer", "accept", "decline", "end", "hangup", "reject"):
        return {"ok": False, "error": f"Unknown call action: {action}"}

    is_answer = norm in ("answer", "accept")
    # Button names used by Windows 10/11 Phone Link toast & in-app call window
    targets = (
        ["Accept on PC", "Answer", "Accept", "Pick up"]
        if is_answer
        else ["Decline", "End call", "Hang up", "Reject", "Dismiss"]
    )
    import subprocess

    names_ps = ",".join(f"'{t}'" for t in targets)
    script = f"""
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::RootElement
$targets = @({names_ps})
$cond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button
)
$btns = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
foreach ($b in $btns) {{
    $n = $b.Current.Name
    if ($targets -contains $n) {{
        $ip = $null
        if ($b.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$ip)) {{
            $ip.Invoke()
            Write-Output "CLICKED:$n"
            exit 0
        }}
    }}
}}
Write-Output "NOT_FOUND"
"""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            capture_output=True,
            text=True,
            timeout=3.5,
            creationflags=0x08000000,
        )
        out = (proc.stdout or "").strip()
        if out.startswith("CLICKED:"):
            return {"ok": True, "action": "answer" if is_answer else "decline", "button": out[8:]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    # Fallback: open Phone Link only for Answer (never open Phone Link on Decline!)
    if is_answer:
        open_phone_link()
    return {"ok": False, "action": "answer" if is_answer else "decline", "error": "Active call button not found."}


def place_call(target: str) -> dict[str, Any]:
    """Initiate a call via Windows Phone Link (`tel:` protocol, Android & iPhone)."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows-only"}
    num = clean_phone_number(target)
    if num and len(num) >= 3:
        uri = f"tel:{num}"
        try:
            os.startfile(uri)  # type: ignore[attr-defined]
            return {"ok": True, "uri": uri, "target": num}
        except Exception as exc:
            return {"ok": False, "error": f"Could not trigger tel: handler ({exc}). Set Phone Link as default for tel: in Windows Settings."}
    # Contact name without number -> open Phone Link directly so user picks contact
    return open_phone_link()


def send_sms(target: str, body: str = "") -> dict[str, Any]:
    """Open an SMS composer via Windows Phone Link (`sms:` protocol, Android & iPhone)."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows-only"}
    num = clean_phone_number(target)
    if num and len(num) >= 3:
        uri = f"sms:{num}?body={quote(body)}" if body else f"sms:{num}"
        try:
            os.startfile(uri)  # type: ignore[attr-defined]
            return {"ok": True, "uri": uri, "target": num, "body": body}
        except Exception as exc:
            return {"ok": False, "error": f"Could not trigger sms: handler ({exc}). Set Phone Link as default for sms: in Windows Settings."}
    return open_phone_link()


def make_notification(
    *,
    kind: str = "notification",
    platform: str = "phone_link",
    sender: str = "Phone",
    preview: str = "",
    app: str = "Phone Link",
    number: str = "",
) -> PhoneNotification:
    norm_kind = kind if kind in ("call", "message", "notification") else "notification"
    norm_plat = platform if platform in ("android", "iphone", "phone_link") else "phone_link"
    return PhoneNotification(
        id=uuid.uuid4().hex[:10],
        kind=norm_kind,
        platform=norm_plat,
        sender=(sender or "Phone").strip()[:60],
        preview=(preview or "").strip()[:160],
        app=(app or "Phone Link").strip()[:40],
        number=clean_phone_number(number),
        ts=time.time(),
    )
