"""Secure API Key Vault backed by Windows Credential Manager (``keyring``).

Security & latency design:
- Raw API keys are stored strictly in the OS credential vault (never SQLite,
  never ``.env``, never frontend ``localStorage``).
- UI-facing APIs return only masked previews (e.g., ``gsk_...9a1f``).
- A thread-safe in-memory read cache eliminates synchronous Credential Manager
  IPC overhead on the voice hot path; every write/delete invalidates the entry
  immediately.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Literal

import keyring
from keyring.errors import PasswordDeleteError

from backend.config import KEYRING_SERVICE

ProviderId = Literal["groq", "gemini", "openrouter", "custom_openai"]

SUPPORTED_PROVIDERS: tuple[ProviderId, ...] = (
    "groq",
    "gemini",
    "openrouter",
    "custom_openai",
)

PROVIDER_LABELS: dict[ProviderId, str] = {
    "groq": "Groq",
    "gemini": "Google Gemini",
    "openrouter": "OpenRouter",
    "custom_openai": "Custom OpenAI-Compatible",
}

_SENTINEL_MISS = object()


@dataclass(slots=True, frozen=True)
class MaskedKeyStatus:
    provider: ProviderId
    label: str
    configured: bool
    preview: str | None = None
    base_url: str | None = None
    model: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "label": self.label,
            "configured": self.configured,
            "preview": self.preview,
            "base_url": self.base_url,
            "model": self.model,
        }


def validate_provider(provider: str) -> ProviderId:
    normalized = provider.strip().lower()
    if normalized not in SUPPORTED_PROVIDERS:
        allowed = ", ".join(SUPPORTED_PROVIDERS)
        raise ValueError(f"Unsupported provider '{provider}'. Allowed: {allowed}")
    return normalized  # type: ignore[return-value]


def mask_key(raw_key: str | None) -> str | None:
    """Return a non-recoverable masked preview (never leaks full short keys)."""
    if not raw_key:
        return None
    key = raw_key.strip()
    if not key:
        return None
    if len(key) <= 8:
        return "•" * len(key)
    # Preserve short prefix (e.g., "gsk_" or "AIza") + last 4 chars
    prefix_len = 4
    return f"{key[:prefix_len]}...{key[-4:]}"


class SecretVault:
    """Thread-safe wrapper around ``keyring`` with instant write-through cache."""

    def __init__(self, service_name: str = KEYRING_SERVICE) -> None:
        self.service_name = service_name
        self._lock = threading.RLock()
        self._cache: dict[str, Any] = {}

    def _key_name(self, provider: ProviderId) -> str:
        return f"api_key:{provider}"

    def _meta_name(self, provider: ProviderId, field: str) -> str:
        return f"meta:{provider}:{field}"

    def _raw_get(self, entry: str) -> str | None:
        with self._lock:
            cached = self._cache.get(entry, _SENTINEL_MISS)
            if cached is not _SENTINEL_MISS:
                return cached
        val = keyring.get_password(self.service_name, entry)
        with self._lock:
            self._cache[entry] = val
        return val

    def _raw_set(self, entry: str, value: str) -> None:
        keyring.set_password(self.service_name, entry, value)
        with self._lock:
            self._cache[entry] = value

    def _raw_delete(self, entry: str) -> bool:
        deleted = False
        try:
            keyring.delete_password(self.service_name, entry)
            deleted = True
        except PasswordDeleteError:
            deleted = False
        finally:
            with self._lock:
                self._cache[entry] = None
        return deleted

    def clear_cache(self) -> None:
        """Clear in-memory cache (useful in tests or manual reload)."""
        with self._lock:
            self._cache.clear()

    def set_key(
        self,
        provider: str,
        api_key: str,
        *,
        base_url: str | None = None,
        model: str | None = None,
    ) -> MaskedKeyStatus:
        """Persist API key (and optional endpoint/model metadata) in OS vault."""
        pid = validate_provider(provider)
        cleaned = api_key.strip()
        if not cleaned:
            raise ValueError("API key cannot be empty.")

        self._raw_set(self._key_name(pid), cleaned)

        if base_url is not None:
            cleaned_url = base_url.strip().rstrip("/")
            if cleaned_url:
                self._raw_set(self._meta_name(pid, "base_url"), cleaned_url)
            else:
                self._raw_delete(self._meta_name(pid, "base_url"))

        if model is not None:
            cleaned_model = model.strip()
            if cleaned_model:
                self._raw_set(self._meta_name(pid, "model"), cleaned_model)
            else:
                self._raw_delete(self._meta_name(pid, "model"))

        return self.get_masked_status(pid)

    def get_key(self, provider: str) -> str | None:
        """Return raw API key for backend-internal LLM calls only."""
        pid = validate_provider(provider)
        return self._raw_get(self._key_name(pid))

    def get_provider_meta(self, provider: str) -> tuple[str | None, str | None]:
        """Return (base_url, model) metadata stored alongside a provider key."""
        pid = validate_provider(provider)
        return (
            self._raw_get(self._meta_name(pid, "base_url")),
            self._raw_get(self._meta_name(pid, "model")),
        )

    def delete_key(self, provider: str) -> bool:
        """Delete API key and associated metadata for a provider."""
        pid = validate_provider(provider)
        existed = self._raw_delete(self._key_name(pid))
        self._raw_delete(self._meta_name(pid, "base_url"))
        self._raw_delete(self._meta_name(pid, "model"))
        return existed

    def get_masked_status(self, provider: str) -> MaskedKeyStatus:
        pid = validate_provider(provider)
        raw = self._raw_get(self._key_name(pid))
        base_url, model = self.get_provider_meta(pid)
        return MaskedKeyStatus(
            provider=pid,
            label=PROVIDER_LABELS[pid],
            configured=bool(raw),
            preview=mask_key(raw),
            base_url=base_url,
            model=model,
        )

    def list_masked_keys(self) -> list[MaskedKeyStatus]:
        return [self.get_masked_status(pid) for pid in SUPPORTED_PROVIDERS]

    def warm_cache(self) -> None:
        """Preload configured keys once at startup to eliminate first-turn IPC."""
        for pid in SUPPORTED_PROVIDERS:
            self._raw_get(self._key_name(pid))
            self._raw_get(self._meta_name(pid, "base_url"))
            self._raw_get(self._meta_name(pid, "model"))
        for sp in ("serper", "tavily"):
            self._raw_get(f"search_api_key:{sp}")

    # ------------------------------------------------------------------
    # Optional Search API Keys (Serper.dev / Tavily) — separate from LLM chain
    # ------------------------------------------------------------------
    def get_search_key(self, provider: str) -> str | None:
        pid = provider.strip().lower()
        if pid not in ("serper", "tavily"):
            return None
        return self._raw_get(f"search_api_key:{pid}")

    def set_search_key(self, provider: str, raw_key: str) -> dict[str, Any]:
        pid = provider.strip().lower()
        if pid not in ("serper", "tavily"):
            raise ValueError("Search provider must be 'serper' or 'tavily'.")
        cleaned = raw_key.strip()
        if not cleaned:
            raise ValueError("API key cannot be empty.")
        self._raw_set(f"search_api_key:{pid}", cleaned)
        return {"provider": pid, "configured": True, "preview": mask_key(cleaned)}

    def delete_search_key(self, provider: str) -> bool:
        pid = provider.strip().lower()
        if pid not in ("serper", "tavily"):
            raise ValueError("Search provider must be 'serper' or 'tavily'.")
        return self._raw_delete(f"search_api_key:{pid}")

    def list_search_keys(self) -> list[dict[str, Any]]:
        labels = {"serper": "Serper (Google Search)", "tavily": "Tavily AI Search"}
        return [
            {
                "provider": pid,
                "label": label,
                "configured": bool(raw := self.get_search_key(pid)),
                "preview": mask_key(raw),
            }
            for pid, label in labels.items()
        ]


_default_vault_lock = threading.Lock()
_default_vault: SecretVault | None = None


def get_vault() -> SecretVault:
    global _default_vault
    if _default_vault is None:
        with _default_vault_lock:
            if _default_vault is None:
                _default_vault = SecretVault()
    return _default_vault
