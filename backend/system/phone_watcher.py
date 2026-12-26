"""Zero-setup local Windows Phone Link & WhatsApp notification watcher.

Reads ``%LOCALAPPDATA%\\Microsoft\\Windows\\Notifications\\wpndatabase.db`` in
**strict read-only copy mode** (including its ``-wal`` file) — works on any
unpackaged Windows 10/11 laptop without MSIX identity, phone apps, or cloud!

Emits ONLY new notifications arriving AFTER Mama starts, and ONLY while Mama's
Dynamic Island is actively connected.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from backend.system.phone_link import PhoneNotification, make_notification

_PKG_RE = re.compile(r"packagename=([^&\s]+)", re.IGNORECASE)


def _wpn_db_path() -> Path | None:
    if sys.platform != "win32":
        return None
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    p = Path(base) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"
    return p if p.is_file() else None


def _friendly_app_label(handler_id: str, launch_attr: str = "") -> tuple[str, str, str]:
    """Return ``(kind, platform, friendly_app_name)`` for a Phone Link or WhatsApp handler."""
    h = (handler_id or "").lower()
    m = _PKG_RE.search(launch_attr or "")
    pkg = (m.group(1).lower() if m else "")
    combined = f"{h} {pkg}"

    platform = "phone_link"
    if "com.apple." in combined or ".ios." in combined or "iphone" in combined:
        platform = "iphone"
    elif "android" in combined or "samsung" in combined or "com.google.android." in combined:
        platform = "android"

    if "yourphonecalling" in combined or "mobilephone" in combined or "dialer" in combined or "telecom" in combined:
        return "call", platform, "Phone Call"
    if "whatsapp" in combined:
        return "message", platform, "WhatsApp"
    if "yourphonemessages" in combined or "mobilesms" in combined or "sms" in combined or "messaging" in combined:
        return "message", platform, "Messages"
    if "telegram" in combined or "telegra" in combined:
        return "message", platform, "Telegram"
    if "instagram" in combined:
        return "notification", platform, "Instagram"
    if "gmail" in combined or "outlook" in combined or "mail" in combined:
        return "notification", platform, "Mail"
    if "discord" in combined:
        return "message", platform, "Discord"
    if "slack" in combined:
        return "message", platform, "Slack"
    if "chrome" in combined:
        return "notification", platform, "Chrome"
    if "vscode" in combined or "visualstudiocode" in combined:
        return "notification", platform, "VS Code"
    if "spotify" in combined:
        return "notification", platform, "Spotify"
    if "windows" in combined or "defender" in combined or "security" in combined:
        return "notification", platform, "Windows"

    # Extract readable app name from handler ID (works for Phone Link AND native Windows apps)
    tail = handler_id.split("YourPhoneNotifications_")[-1] if "YourPhoneNotifications_" in handler_id else handler_id
    tail = tail.split("!")[0].split("_")[0]
    tail = tail.split(".")[-1].replace("-", " ").strip()
    return "notification", platform, (tail[:22] or "Windows")


_BRACE_RE = re.compile(r"\{([^{}]+)\}")


def parse_toast_xml(
    raw_xml: str,
    handler_id: str,
    data_map: dict[str, str] | None = None,
) -> PhoneNotification | None:
    """Parse a Windows toast XML payload (resolving ``NotificationData`` ``{key}`` bindings!)."""
    if not raw_xml or not raw_xml.strip():
        return None
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError:
        return None

    lookup = {k.lower(): str(v) for k, v in (data_map or {}).items() if v}

    def _resolve(text: str) -> str:
        if not text:
            return ""
        # Replace {Name}, {CallLabel}, etc. from NotificationData; drop unresolved placeholders cleanly
        def _sub(m: re.Match[str]) -> str:
            key = m.group(1).strip().lower()
            return lookup.get(key, "")

        resolved = _BRACE_RE.sub(_sub, text)
        return re.sub(r"\s+", " ", resolved).strip(" ·-")

    launch_attr = str(root.attrib.get("launch") or "")
    texts = [
        _resolve(el.text or "")
        for el in root.iter()
        if el.tag.endswith("text") and (el.text or "").strip()
    ]
    texts = [t for t in texts if t]

    kind, platform, app_label = _friendly_app_label(handler_id, launch_attr)
    if not texts:
        # Fallback cleanly if toast had only empty template bindings
        if kind == "call":
            sender = lookup.get("name") or lookup.get("callername") or lookup.get("title") or "Incoming Call"
            preview = lookup.get("calllabel") or "Incoming call via Phone Link"
        else:
            return None
    else:
        sender = texts[0]
        preview = " · ".join(texts[1:3]) if len(texts) > 1 else ""
        if kind == "call" and not preview:
            preview = "Incoming call via Phone Link"

    return make_notification(
        kind=kind,
        platform=platform,
        sender=sender,
        preview=preview,
        app=app_label,
    )


class WindowsNotificationWatcher:
    """Stateful read-only poller tracking newly arrived Phone Link & WhatsApp toasts."""

    def __init__(self) -> None:
        self._last_order: int = -1
        self._seen_ids: set[int] = set()
        self._tmp_dir = Path(tempfile.gettempdir()) / "mama_wpn_ro"

    def _copy_snapshot(self, db_path: Path) -> Path | None:
        try:
            self._tmp_dir.mkdir(parents=True, exist_ok=True)
            dst = self._tmp_dir / "wpndatabase.db"
            shutil.copy2(db_path, dst)
            for ext in ("-wal", "-shm"):
                src_extra = Path(str(db_path) + ext)
                dst_extra = Path(str(dst) + ext)
                if src_extra.is_file():
                    shutil.copy2(src_extra, dst_extra)
                elif dst_extra.exists():
                    dst_extra.unlink(missing_ok=True)
            return dst
        except OSError:
            return None

    def poll_new(self) -> list[PhoneNotification]:
        """Return newly arrived Phone Link / WhatsApp toast notifications since last poll."""
        db_path = _wpn_db_path()
        if db_path is None:
            return []
        snap = self._copy_snapshot(db_path)
        if snap is None:
            return []

        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(f"file:{snap.as_posix()}?mode=ro", uri=True, timeout=1.0)
            if self._last_order < 0:
                row = conn.execute("SELECT COALESCE(MAX([Order]), 0) FROM Notification").fetchone()
                self._last_order = int(row[0] if row else 0)
                return []

            rows = conn.execute(
                """
                SELECT n.Id, n.[Order], h.PrimaryId, n.Payload
                FROM Notification n
                JOIN NotificationHandler h ON n.HandlerId = h.RecordId
                WHERE n.[Order] > ?
                  AND n.Type = 'toast'
                  AND LOWER(h.PrimaryId) NOT LIKE '%voiceagentdesktop%'
                  AND LOWER(h.PrimaryId) NOT LIKE '%com.mama.%'
                ORDER BY n.[Order] ASC
                LIMIT 10
                """,
                (self._last_order,),
            ).fetchall()

            # Advance high-water mark past ALL new notifications (including non-phone ones)
            max_row = conn.execute("SELECT COALESCE(MAX([Order]), 0) FROM Notification").fetchone()
            if max_row:
                self._last_order = max(self._last_order, int(max_row[0]))

            out: list[PhoneNotification] = []
            for nid, ord_val, handler_id, payload in rows:
                nid_int = int(nid)
                if nid_int in self._seen_ids:
                    continue
                self._seen_ids.add(nid_int)
                if len(self._seen_ids) > 500:
                    self._seen_ids = set(list(self._seen_ids)[-200:])
                self._last_order = max(self._last_order, int(ord_val))
                raw_xml = payload.decode("utf-8", errors="ignore") if isinstance(payload, bytes) else str(payload or "")
                # Pull live template values ({Name}, {CallLabel}, etc.) from NotificationData
                data_map: dict[str, str] = {}
                try:
                    for dk, dv in conn.execute(
                        "SELECT Key, Value FROM NotificationData WHERE NotificationId = ?",
                        (nid_int,),
                    ).fetchall():
                        if dk and dv is not None:
                            data_map[str(dk)] = str(dv)
                except sqlite3.Error:
                    pass
                notif = parse_toast_xml(raw_xml, str(handler_id or ""), data_map=data_map)
                if notif is not None:
                    out.append(notif)
            return out
        except sqlite3.Error:
            return []
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
