"""Unit tests for backend.system.secrets."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from keyring.errors import PasswordDeleteError

from backend.system.secrets import SecretVault, mask_key, validate_provider


class InMemoryKeyring:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}
        self.get_calls = 0

    def get_password(self, service: str, username: str) -> str | None:
        self.get_calls += 1
        return self.data.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.data[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.data:
            raise PasswordDeleteError("missing")
        del self.data[(service, username)]


def test_mask_key_never_leaks_secret() -> None:
    assert mask_key(None) is None
    assert mask_key("   ") is None
    assert mask_key("short") == "•••••"
    assert mask_key("12345678") == "••••••••"
    assert mask_key("gsk_abcdefghijklmnop9a1f") == "gsk_...9a1f"


def test_validate_provider() -> None:
    assert validate_provider("GROQ") == "groq"
    assert validate_provider(" gemini ") == "gemini"
    with pytest.raises(ValueError):
        validate_provider("unknown_llm")


def test_vault_crud_and_hot_path_cache() -> None:
    mem = InMemoryKeyring()
    vault = SecretVault(service_name="TestVault")

    with (
        patch("backend.system.secrets.keyring.get_password", mem.get_password),
        patch("backend.system.secrets.keyring.set_password", mem.set_password),
        patch("backend.system.secrets.keyring.delete_password", mem.delete_password),
    ):
        status = vault.set_key(
            "custom_openai",
            "sk-1234567890abcdef",
            base_url="https://example.com/v1/",
            model="gpt-4o-mini",
        )
        assert status.configured is True
        assert status.preview == "sk-1...cdef"
        assert status.base_url == "https://example.com/v1"
        assert status.model == "gpt-4o-mini"

        # Hot-path cache: repeated reads should hit memory, not keyring IPC
        before = mem.get_calls
        assert vault.get_key("custom_openai") == "sk-1234567890abcdef"
        assert vault.get_key("custom_openai") == "sk-1234567890abcdef"
        assert mem.get_calls == before

        # Listing never exposes raw keys
        listing = vault.list_masked_keys()
        assert len(listing) == 4
        serialized = str([item.to_dict() for item in listing])
        assert "sk-1234567890abcdef" not in serialized

        # Delete removes key & metadata and updates cache immediately
        assert vault.delete_key("custom_openai") is True
        assert vault.get_key("custom_openai") is None
        assert vault.get_provider_meta("custom_openai") == (None, None)
        assert vault.delete_key("custom_openai") is False
