"""On-demand screenshot capture via ``mss`` (never runs in the background).

Captures directly in memory (zero temp files left on disk), optionally copies
the image straight to the Windows clipboard (``CF_DIB`` so ``Ctrl+V`` works
everywhere), and is gated behind the ``screen_vision`` risk policy (``ask`` by default).
"""

from __future__ import annotations

import base64
import struct
import sys
from typing import Any

from pydantic import BaseModel, Field

from backend.tools.registry import ToolDefinition, ToolRegistry


class CaptureScreenArgs(BaseModel):
    monitor_index: int = Field(default=1, ge=0, le=8, description="1 = primary monitor, 0 = all monitors")
    copy_to_clipboard: bool = Field(default=True, description="Copy screenshot image to Windows clipboard")


def _copy_bgra_to_clipboard(bgra: bytes, width: int, height: int) -> bool:
    """Place lossless 32-bit bottom-up BGRA DIB into the Windows clipboard (zero deps)."""
    if sys.platform != "win32":
        return False
    import win32clipboard
    import win32con

    stride = width * 4
    # Bottom-up row order is universally supported by Paint, Chrome, Word, Discord, WhatsApp, etc.
    bottom_up = b"".join(bgra[y * stride : (y + 1) * stride] for y in range(height - 1, -1, -1))
    header = struct.pack(
        "<IIIHHIIIIII",
        40,              # biSize (BITMAPINFOHEADER)
        width,           # biWidth
        height,          # biHeight (positive = bottom-up)
        1,               # biPlanes
        32,              # biBitCount (BGRA)
        0,               # biCompression (BI_RGB)
        len(bottom_up),  # biSizeImage
        0,               # biXPelsPerMeter
        0,               # biYPelsPerMeter
        0,               # biClrUsed
        0,               # biClrImportant
    )
    dib_bytes = header + bottom_up

    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_DIB, dib_bytes)
    finally:
        win32clipboard.CloseClipboard()
    return True


def capture_screen_png(monitor_index: int = 1, *, copy_to_clipboard: bool = True) -> dict[str, Any]:
    """Capture the requested monitor on demand, copy to clipboard, and return metadata + PNG."""
    import mss
    import mss.tools

    with mss.mss() as sct:
        if monitor_index >= len(sct.monitors):
            monitor_index = 1 if len(sct.monitors) > 1 else 0
        monitor = sct.monitors[monitor_index]
        shot = sct.grab(monitor)
        png_bytes = mss.tools.to_png(shot.rgb, shot.size)
        copied = False
        clipboard_error: str | None = None
        if copy_to_clipboard:
            try:
                copied = _copy_bgra_to_clipboard(shot.bgra, shot.width, shot.height)
            except Exception as exc:
                clipboard_error = str(exc)
        out: dict[str, Any] = {
            "width": shot.width,
            "height": shot.height,
            "monitor_index": monitor_index,
            "size_bytes": len(png_bytes),
            "copied_to_clipboard": copied,
            "png_base64": base64.b64encode(png_bytes).decode("ascii"),
        }
        if clipboard_error:
            out["clipboard_error"] = clipboard_error
        return out


def register_vision_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolDefinition(
            name="capture_screen",
            category="screen_vision",
            description="Capture a single on-demand screenshot and copy it to the Windows clipboard.",
            args_schema=CaptureScreenArgs,
            handler=lambda args: capture_screen_png(
                args.monitor_index, copy_to_clipboard=args.copy_to_clipboard
            ),
            default_risk="ask",
        )
    )
