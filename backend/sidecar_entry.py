"""PyInstaller --onedir entrypoint for the FastAPI voice assistant sidecar.

Handles Windows ``--noconsole`` frozen mode safely:
- Under PyInstaller ``--noconsole``, ``sys.stdout`` and ``sys.stderr`` are ``None``,
  which crashes Uvicorn's default ``isatty()`` formatter. We redirect both to a
  rotating-friendly log file inside ``%LOCALAPPDATA%\\VoiceAgentDesktop\\logs\\``
  and disable Uvicorn's TTY formatter.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from pathlib import Path

import uvicorn


def _ensure_stdio_for_noconsole() -> Path | None:
    if sys.stdout is not None and sys.stderr is not None:
        return None
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "VoiceAgentDesktop" / "logs"
    base.mkdir(parents=True, exist_ok=True)
    log_path = base / "sidecar.log"
    # Keep packaged .exe logs bounded (rotate at 2 MB -> sidecar.log.1)
    try:
        if log_path.exists() and log_path.stat().st_size > 2_000_000:
            backup = base / "sidecar.log.1"
            if backup.exists():
                backup.unlink(missing_ok=True)
            log_path.rename(backup)
    except OSError:
        pass
    handle = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    if sys.stdout is None:
        sys.stdout = handle
    if sys.stderr is None:
        sys.stderr = handle
    return log_path


def main() -> int:
    log_path = _ensure_stdio_for_noconsole()
    parser = argparse.ArgumentParser(description="Voice Agent Desktop FastAPI sidecar")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (loopback default)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port")
    args = parser.parse_args()

    try:
        from backend.main import app

        uvicorn.run(
            app,
            host=args.host,
            port=args.port,
            log_level="info",
            log_config=None if log_path is not None else uvicorn.config.LOGGING_CONFIG,
            access_log=False,
        )
    except Exception:
        traceback.print_exc()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
