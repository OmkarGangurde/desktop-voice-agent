"""Unit tests for backend.router.llm_router (privacy gate + 429 breaker + SSE)."""

from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator

import httpx

from backend.router.llm_router import (
    CircuitBreaker,
    HybridLLMRouter,
    is_complex_task,
    is_sensitive_prompt,
)
from backend.system.hardware import GPUInfo, HardwareProfile, OllamaInfo


class FakeVault:
    def __init__(self, keys: dict[str, str], meta: dict[str, tuple[str | None, str | None]] | None = None) -> None:
        self.keys = keys
        self.meta = meta or {}

    def get_key(self, provider: str) -> str | None:
        return self.keys.get(provider)

    def get_provider_meta(self, provider: str) -> tuple[str | None, str | None]:
        return self.meta.get(provider, (None, None))


def _fake_hw(*, ollama_reachable: bool) -> HardwareProfile:
    return HardwareProfile(
        os_name="Windows",
        os_version="10.0.26300",
        architecture="AMD64",
        python_version="3.12.10",
        cpu_name="i7-12700H",
        cpu_cores_physical=14,
        cpu_cores_logical=20,
        avx2_supported=True,
        ram_total_gb=16.0,
        ram_available_gb=8.0,
        gpu=GPUInfo(detected=True, name="RTX 3050 Ti", vram_total_mb=4096, vram_free_mb=3800),
        ollama=OllamaInfo(reachable=ollama_reachable, models=["qwen3:4b"] if ollama_reachable else []),
        recommended_tier="hybrid",
        effective_tier="hybrid" if ollama_reachable else "cloud_first",
        recommended_local_model="qwen3:4b",
        recommended_stt_model="base.en",
        recommended_stt_threads=6,
        recommended_vad_silence_ms=420,
    )


def test_privacy_gate_catches_dotenv_and_secrets() -> None:
    assert is_sensitive_prompt("Read my .env file") is True
    assert is_sensitive_prompt("Check C:\\app\\.env now") is True
    assert is_sensitive_prompt("What is in my clipboard?") is True
    assert is_sensitive_prompt("Show my saved password") is True
    assert is_sensitive_prompt("Open VS Code and play music") is False


def test_privacy_gate_blocks_cloud_when_ollama_offline() -> None:
    router = HybridLLMRouter(vault=FakeVault({"groq": "gsk_123"}))  # type: ignore[arg-type]
    targets, err = router.resolve_chain(
        "read my .env file",
        hw=_fake_hw(ollama_reachable=False),
        routing_mode="auto_hybrid",
    )
    assert targets == []
    assert err is not None and "Ollama is offline" in err


def test_privacy_gate_routes_to_ollama_when_online() -> None:
    router = HybridLLMRouter(vault=FakeVault({"groq": "gsk_123"}))  # type: ignore[arg-type]
    targets, err = router.resolve_chain(
        "summarize my clipboard",
        hw=_fake_hw(ollama_reachable=True),
        routing_mode="auto_hybrid",
    )
    assert err is None
    assert [t.provider for t in targets] == ["ollama"]


def test_auto_hybrid_local_first_and_complex_escalation() -> None:
    router = HybridLLMRouter(vault=FakeVault({"gemini": "AIza_test"}))  # type: ignore[arg-type]
    hw_online = _fake_hw(ollama_reachable=True)

    # Everyday chat & news summaries stay on local Ollama FIRST
    t_news, err = router.resolve_chain(
        "tell me latest India news",
        hw=hw_online,
        routing_mode="auto_hybrid",
        fallback_order=["gemini"],
    )
    assert err is None
    assert [t.provider for t in t_news] == ["ollama", "gemini"]
    assert is_complex_task("tell me latest India news") is False

    # Offline-first default: even complex tasks stay on local Ollama unless opted in
    complex_prompt = "Write a complete Python API architecture and debug its concurrency race condition"
    assert is_complex_task(complex_prompt) is True
    t_local_complex, err_local = router.resolve_chain(
        complex_prompt,
        hw=hw_online,
        routing_mode="auto_hybrid",
        fallback_order=["gemini"],
    )
    assert err_local is None
    assert [t.provider for t in t_local_complex] == ["ollama", "gemini"]

    # Opt-in auto_cloud_escalate routes complex tasks to Gemini FIRST with Ollama fallback
    t_complex, err2 = router.resolve_chain(
        complex_prompt,
        hw=hw_online,
        routing_mode="auto_hybrid",
        fallback_order=["gemini"],
        auto_cloud_escalate=True,
    )
    assert err2 is None
    assert [t.provider for t in t_complex] == ["gemini", "ollama"]

    # Explicit "ask gemini" always honors the user's request
    t_explicit, err_exp = router.resolve_chain(
        "ask gemini to compare React vs Vue",
        hw=hw_online,
        routing_mode="auto_hybrid",
        fallback_order=["gemini"],
    )
    assert err_exp is None
    assert [t.provider for t in t_explicit] == ["gemini", "ollama"]

    # Explicit cloud_first always puts Gemini first
    t_cloud, err3 = router.resolve_chain(
        "hi there",
        hw=hw_online,
        routing_mode="cloud_first",
        fallback_order=["gemini"],
    )
    assert err3 is None
    assert [t.provider for t in t_cloud] == ["gemini", "ollama"]


def test_stream_chat_uses_routing_prompt_not_web_context() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(
            200,
            headers={"content-type": "application/x-ndjson"},
            content=b'{"message":{"role":"assistant","content":"Local news summary."},"done":true}\n',
        )

    async def _run() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            vault = FakeVault({"gemini": "AIza_test"})
            router = HybridLLMRouter(vault=vault, client=client)  # type: ignore[arg-type]
            huge_web_msg = "Question: latest news\n\n" + ("Headline detail. " * 60)
            events = [
                ev
                async for ev in router.stream_chat(
                    [{"role": "user", "content": huge_web_msg}],
                    routing_prompt="latest news",
                    hw=_fake_hw(ollama_reachable=True),
                    routing_mode="auto_hybrid",
                    fallback_order=["gemini"],
                )
            ]
            assert any("11434/api/chat" in u for u in seen_urls)
            assert events[-1].provider == "ollama"

    asyncio.run(_run())


def test_circuit_breaker_retry_after_and_recovery() -> None:
    cb = CircuitBreaker(cooldown_steps=(10.0, 30.0))
    assert cb.is_open("groq") is False
    cooldown = cb.trip("groq", retry_after_sec=45.0, reason="HTTP 429")
    assert cooldown == 45.0
    assert cb.is_open("groq") is True
    cb.record_success("groq")
    assert cb.is_open("groq") is False


class _SSEStream(httpx.AsyncByteStream):
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = lines

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for line in self._lines:
            yield line


def test_stream_chat_429_switches_from_groq_to_gemini() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "api.groq.com" in str(request.url):
            return httpx.Response(429, headers={"retry-after": "60"}, json={"error": "rate limit"})
        chunk = json.dumps({"choices": [{"delta": {"content": "Hello!"}}]})
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_SSEStream([f"data: {chunk}\n\n".encode(), b"data: [DONE]\n\n"]),
        )

    async def _run() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            vault = FakeVault({"groq": "gsk_test", "gemini": "AIza_test"})
            router = HybridLLMRouter(vault=vault, client=client)  # type: ignore[arg-type]
            events = [
                ev
                async for ev in router.stream_chat(
                    [{"role": "user", "content": "Say hi"}],
                    hw=_fake_hw(ollama_reachable=False),
                    fallback_order=["groq", "gemini"],
                )
            ]
            assert any(e.type == "degraded" and "Groq 429" in e.text and "Gemini" in e.text for e in events)
            assert "".join(e.text for e in events if e.type == "token") == "Hello!"
            assert events[-1].type == "done" and events[-1].provider == "gemini"
            assert router.breaker.is_open("groq") is True
            assert len(calls) == 2

    asyncio.run(_run())
