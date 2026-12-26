"""Application configuration & portable Windows data directory management.

Uses ``pydantic-settings`` with a cached singleton so hot-path lookups cost zero
disk or env parsing overhead. Never stores API keys here (keys live strictly in
Windows Credential Manager via ``backend.system.secrets``).
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "VoiceAgentDesktop"
APP_VERSION = "0.3.8"
KEYRING_SERVICE = "VoiceAgentDesktop"


def default_data_dir() -> Path:
    """Resolve portable per-user data directory without hardcoded usernames."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home())
    return Path(base) / APP_NAME


class Settings(BaseSettings):
    """Runtime settings for the FastAPI sidecar."""

    model_config = SettingsConfigDict(
        env_prefix="VOICE_AGENT_",
        env_file=None,  # Never auto-load bundled .env files
        extra="ignore",
    )

    app_name: str = APP_NAME
    app_version: str = APP_VERSION
    keyring_service: str = KEYRING_SERVICE

    # Networking (loopback-only for security)
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1024, le=65535)
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ]
    )

    # Local optional Ollama endpoint
    ollama_url: str = "http://localhost:11434"
    ollama_timeout_sec: float = Field(default=1.5, gt=0.1, le=10.0)

    # Caching & latency tuning
    hardware_cache_ttl_sec: float = Field(default=30.0, ge=0.0)
    http_connect_timeout_sec: float = Field(default=2.0, gt=0.2)
    http_read_timeout_sec: float = Field(default=35.0, gt=1.0)
    ws_audio_level_hz: int = Field(default=20, ge=5, le=60)

    # Portable storage root (%LOCALAPPDATA%\VoiceAgentDesktop)
    data_dir: Path = Field(default_factory=default_data_dir)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "config.sqlite"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def tmp_audio_dir(self) -> Path:
        return self.data_dir / "tmp_audio"

    def ensure_dirs(self) -> None:
        """Create portable app data subdirectories if missing."""
        for path in (self.data_dir, self.logs_dir, self.models_dir, self.tmp_audio_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings singleton."""
    settings = Settings()
    settings.ensure_dirs()
    return settings
