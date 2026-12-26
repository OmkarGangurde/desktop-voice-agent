"""Hybrid LLM router with privacy gate, persistent HTTP pool & 429 circuit breaker.

Low-latency practices:
- Single persistent ``httpx.AsyncClient`` with keep-alive connection pooling
  eliminates cold TCP/TLS handshakes (~150-300 ms saved per turn).
- Automatically enables HTTP/2 when ``h2`` is available, falling back cleanly
  to HTTP/1.1 keep-alive otherwise.
- Streams token deltas via SSE (OpenAI-compatible format shared across Groq,
  Gemini, OpenRouter, Custom) and NDJSON (Ollama).
- Per-provider circuit breaker honors HTTP ``429`` ``Retry-After`` headers with
  exponential fallback cooldowns and emits concise ``degraded`` events so the
  Dynamic Island stays calm and informative.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Literal

import httpx

from backend.config import get_settings
from backend.system.hardware import HardwareProfile, detect_hardware_async
from backend.system.secrets import ProviderId, SecretVault, get_vault

RouterEventType = Literal[
    "provider_selected",
    "degraded",
    "token",
    "tool_call",
    "done",
    "error",
]

DEFAULT_BASE_URLS: dict[str, str] = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
}

DEFAULT_MODELS: dict[str, str] = {
    "groq": "llama-3.3-70b-versatile",
    "gemini": "gemini-3.1-flash-lite-preview",
    "openrouter": "meta-llama/llama-3.3-70b-instruct:free",
    "ollama": "llama3.2:3b",
}

PROVIDER_DISPLAY_NAMES: dict[str, str] = {
    "ollama": "Local Ollama",
    "groq": "Groq",
    "gemini": "Gemini",
    "openrouter": "OpenRouter",
    "custom_openai": "Custom API",
}

_SENSITIVE_PATTERN = re.compile(
    r"(?:"
    r"\b(?:password|passcode|api[\s_-]?key|secret[\s_-]?key|access[\s_-]?token|"
    r"private[\s_-]?key|ssh[\s_-]?key|clipboard|copied|bank[\s_-]?account|"
    r"credit[\s_-]?card|ssn|credential|id_rsa|seed[\s_-]?phrase)\b"
    r"|(?:^|[\s/\\])\.env\b"
    r")",
    re.IGNORECASE,
)

_HTTP2_AVAILABLE = False
try:
    import h2  # noqa: F401

    _HTTP2_AVAILABLE = True
except ImportError:
    pass


_COMPLEX_TASK_PATTERN = re.compile(
    r"\b("
    r"write\s+(?:a\s+)?(?:complete|full|detailed|python|typescript|javascript|react|sql|rust|c\+\+|java)?\s*(?:script|code|program|function|class|app|api|essay|report|article|email|proposal|resume|plan)|"
    r"debug|refactor|architect(?:ure)?|system\s+design|step[- ]by[- ]step\s+plan|"
    r"compare\s+.+\s+(?:vs|versus|and)\s+|pros?\s+and\s+cons?|"
    r"deep\s+(?:research|analysis|dive)|explain\s+in\s+detail|analyze\s+(?:this|the)|"
    r"optimize|algorithm|complexity|big[- ]o|prove\s+that|derive|"
    r"translate\s+.+\s+paragraph|use\s+gemini|ask\s+gemini|switch\s+to\s+gemini"
    r")\b",
    re.IGNORECASE,
)


_EXPLICIT_GEMINI_PATTERN = re.compile(
    r"\b(?:use\s+gemini|ask\s+gemini|switch\s+to\s+gemini|via\s+gemini)\b",
    re.IGNORECASE,
)


def is_explicit_gemini_request(text: str) -> bool:
    """Return True only when the user explicitly asks to route this turn to Gemini."""
    if not text:
        return False
    return bool(_EXPLICIT_GEMINI_PATTERN.search(text))


def is_complex_task(text: str) -> bool:
    """Return True when a prompt is complex enough to optionally escalate to Gemini."""
    if not text:
        return False
    cleaned = text.strip()
    if len(cleaned) > 450:
        return True
    return bool(_COMPLEX_TASK_PATTERN.search(cleaned))


def is_sensitive_prompt(text: str) -> bool:
    """Fast regex privacy gate detecting local-only sensitive requests."""
    if not text:
        return False
    return bool(_SENSITIVE_PATTERN.search(text))


@dataclass(slots=True)
class RouterEvent:
    type: RouterEventType
    provider: str | None = None
    model: str | None = None
    text: str = ""
    latency_ms: float | None = None
    reason: str | None = None
    tool_call: dict[str, Any] | None = None


@dataclass(slots=True)
class _CircuitState:
    failures: int = 0
    open_until: float = 0.0
    last_error: str | None = None


class CircuitBreaker:
    """Per-provider HTTP 429 / transient-error circuit breaker."""

    def __init__(self, cooldown_steps: tuple[float, ...] = (30.0, 120.0, 300.0)) -> None:
        self._steps = cooldown_steps
        self._states: dict[str, _CircuitState] = {}

    def is_open(self, provider: str) -> bool:
        st = self._states.get(provider)
        if st is None:
            return False
        return time.monotonic() < st.open_until

    def remaining_cooldown_sec(self, provider: str) -> float:
        st = self._states.get(provider)
        if st is None:
            return 0.0
        return max(0.0, st.open_until - time.monotonic())

    def record_success(self, provider: str) -> None:
        st = self._states.get(provider)
        if st is not None:
            st.failures = 0
            st.open_until = 0.0
            st.last_error = None

    def trip(
        self,
        provider: str,
        *,
        retry_after_sec: float | None = None,
        reason: str = "rate_limited",
    ) -> float:
        st = self._states.setdefault(provider, _CircuitState())
        if retry_after_sec is not None and retry_after_sec > 0:
            cooldown = min(retry_after_sec, 600.0)
        else:
            idx = min(st.failures, len(self._steps) - 1)
            cooldown = self._steps[idx]
        st.failures += 1
        st.open_until = time.monotonic() + cooldown
        st.last_error = reason
        return cooldown

    def reset(self, provider: str | None = None) -> None:
        if provider is None:
            self._states.clear()
        else:
            self._states.pop(provider, None)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        return {
            p: {
                "open": now < st.open_until,
                "cooldown_remaining_sec": round(max(0.0, st.open_until - now), 1),
                "failures": st.failures,
                "last_error": st.last_error,
            }
            for p, st in self._states.items()
        }


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        val = float(header_value.strip())
        return val if val >= 0 else None
    except ValueError:
        return None


@dataclass(slots=True)
class ProviderTarget:
    provider: str
    base_url: str
    model: str
    api_key: str | None = None


def create_shared_http_client() -> httpx.AsyncClient:
    """Create a tuned persistent HTTP client shared across router & probes."""
    settings = get_settings()
    timeout = httpx.Timeout(
        connect=settings.http_connect_timeout_sec,
        read=settings.http_read_timeout_sec,
        write=10.0,
        pool=5.0,
    )
    limits = httpx.Limits(
        max_connections=20,
        max_keepalive_connections=10,
        keepalive_expiry=60.0,
    )
    return httpx.AsyncClient(
        timeout=timeout,
        limits=limits,
        http2=_HTTP2_AVAILABLE,
    )


class HybridLLMRouter:
    """Selects optimal local/cloud provider with privacy gate & 429 fallback."""

    def __init__(
        self,
        *,
        vault: SecretVault | None = None,
        client: httpx.AsyncClient | None = None,
        breaker: CircuitBreaker | None = None,
    ) -> None:
        self.vault = vault or get_vault()
        self._owns_client = client is None
        self.client = client or create_shared_http_client()
        self.breaker = breaker or CircuitBreaker()

    async def aclose(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def _build_target(
        self,
        provider: str,
        *,
        hw: HardwareProfile,
        ollama_url: str,
        preferred_local_model: str | None,
    ) -> ProviderTarget | None:
        if provider == "ollama":
            if not hw.ollama.reachable:
                return None
            # Prefer multilingual zero-monologue qwen2.5:3b (HI/MR/TE + JSON tools), then llama3.2:3b
            if preferred_local_model:
                model = preferred_local_model
            elif any(m.startswith("qwen2.5:3b") for m in hw.ollama.models):
                model = next(m for m in hw.ollama.models if m.startswith("qwen2.5:3b"))
            elif any(m.startswith("llama3.2:3b") for m in hw.ollama.models):
                model = next(m for m in hw.ollama.models if m.startswith("llama3.2:3b"))
            elif hw.ollama.models:
                model = hw.ollama.models[0]
            else:
                model = hw.recommended_local_model or DEFAULT_MODELS["ollama"]
            return ProviderTarget(provider="ollama", base_url=ollama_url.rstrip("/"), model=model)

        key = self.vault.get_key(provider)
        if not key:
            return None
        meta_url, meta_model = self.vault.get_provider_meta(provider)
        base_url = (meta_url or DEFAULT_BASE_URLS.get(provider, "")).rstrip("/")
        if not base_url:
            return None
        model = meta_model or DEFAULT_MODELS.get(provider, "gpt-4o-mini")
        return ProviderTarget(provider=provider, base_url=base_url, model=model, api_key=key)

    def resolve_chain(
        self,
        prompt: str,
        *,
        hw: HardwareProfile,
        routing_mode: str = "auto_hybrid",
        fallback_order: list[str] | None = None,
        ollama_url: str = "http://localhost:11434",
        preferred_local_model: str | None = None,
        sensitive_hint: bool = False,
        auto_cloud_escalate: bool = False,
    ) -> tuple[list[ProviderTarget], str | None]:
        """Compute ordered provider chain respecting privacy gate & routing mode.

        Returns ``(targets, block_error)``. When ``block_error`` is set, callers
        must refuse to send the request to cloud providers.
        """
        sensitive = sensitive_hint or is_sensitive_prompt(prompt)
        order = fallback_order or ["groq", "gemini", "openrouter", "custom_openai"]

        # Strict Force Local mode
        if routing_mode == "force_local":
            ollama_target = self._build_target(
                "ollama", hw=hw, ollama_url=ollama_url, preferred_local_model=preferred_local_model
            )
            if ollama_target is None:
                return [], "Force Local mode is active, but Ollama is offline on localhost:11434."
            return [ollama_target], None

        # Privacy gate: keep sensitive commands local when Ollama is reachable
        if sensitive:
            ollama_target = self._build_target(
                "ollama", hw=hw, ollama_url=ollama_url, preferred_local_model=preferred_local_model
            )
            if ollama_target is not None:
                return [ollama_target], None
            return (
                [],
                "This request touches private data and cannot be sent to cloud APIs while Ollama is offline.",
            )

        candidates: list[str] = []
        should_escalate = is_explicit_gemini_request(prompt) or (
            auto_cloud_escalate and is_complex_task(prompt)
        )
        if routing_mode == "cloud_first":
            candidates.extend(order)
            candidates.append("ollama")
        elif hw.ollama.reachable and not should_escalate:
            # Strict Offline-First default: handle everyday chat, multilingual
            # EN/HI/MR/TE, news summaries, AND coding/writing/analysis on local
            # Ollama first. Cloud Gemini runs ONLY as last-resort fallback (Ollama
            # offline/error), explicit "ask Gemini", or opt-in auto_cloud_escalate.
            candidates.append("ollama")
            candidates.extend(order)
        else:
            # Explicit Gemini request, opt-in complex escalation, OR Ollama offline
            candidates.extend(order)
            candidates.append("ollama")

        seen: set[str] = set()
        targets: list[ProviderTarget] = []
        for pid in candidates:
            if pid in seen:
                continue
            seen.add(pid)
            target = self._build_target(
                pid, hw=hw, ollama_url=ollama_url, preferred_local_model=preferred_local_model
            )
            if target is not None:
                targets.append(target)

        if not targets:
            return [], "No LLM provider configured. Add an API key in Settings or start Ollama."
        return targets, None

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        routing_mode: str = "auto_hybrid",
        fallback_order: list[str] | None = None,
        ollama_url: str = "http://localhost:11434",
        preferred_local_model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 384,
        sensitive_hint: bool = False,
        auto_cloud_escalate: bool = False,
        routing_prompt: str | None = None,
        cancel_event: asyncio.Event | None = None,
        hw: HardwareProfile | None = None,
    ) -> AsyncIterator[RouterEvent]:
        """Stream assistant tokens with automatic 429/failure failover."""
        profile = hw or await detect_hardware_async(ollama_url=ollama_url, client=self.client)
        latest_user = next(
            (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        chain, block_error = self.resolve_chain(
            routing_prompt if routing_prompt is not None else latest_user,
            hw=profile,
            routing_mode=routing_mode,
            fallback_order=fallback_order,
            ollama_url=ollama_url,
            preferred_local_model=preferred_local_model,
            sensitive_hint=sensitive_hint,
            auto_cloud_escalate=auto_cloud_escalate,
        )
        if block_error:
            yield RouterEvent(type="error", reason=block_error, text=block_error)
            return

        # Prioritize providers whose circuit breaker is closed
        ready = [t for t in chain if not self.breaker.is_open(t.provider)]
        if not ready:
            soonest = min(chain, key=lambda t: self.breaker.remaining_cooldown_sec(t.provider))
            wait_s = int(round(self.breaker.remaining_cooldown_sec(soonest.provider)))
            msg = f"All providers cooling down (429). Next retry in ~{wait_s}s."
            yield RouterEvent(type="degraded", provider=soonest.provider, reason=msg, text=msg)
            return

        last_err: str | None = None
        for idx, target in enumerate(ready):
            if cancel_event and cancel_event.is_set():
                return
            t0 = time.perf_counter()
            first_token_ms: float | None = None
            emitted_any = False

            yield RouterEvent(
                type="provider_selected",
                provider=target.provider,
                model=target.model,
                text=PROVIDER_DISPLAY_NAMES.get(target.provider, target.provider),
            )
            try:
                async for ev in self._stream_target_events(
                    target,
                    messages,
                    tools=tools,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    cancel_event=cancel_event,
                ):
                    if cancel_event and cancel_event.is_set():
                        return
                    if first_token_ms is None and ev.type in ("token", "tool_call"):
                        first_token_ms = round((time.perf_counter() - t0) * 1000, 1)
                    emitted_any = True
                    ev.provider = target.provider
                    ev.model = target.model
                    ev.latency_ms = first_token_ms
                    yield ev

                self.breaker.record_success(target.provider)
                total_ms = round((time.perf_counter() - t0) * 1000, 1)
                yield RouterEvent(
                    type="done",
                    provider=target.provider,
                    model=target.model,
                    latency_ms=first_token_ms or total_ms,
                )
                return

            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                retry_after = _parse_retry_after(exc.response.headers.get("retry-after"))
                label = PROVIDER_DISPLAY_NAMES.get(target.provider, target.provider)
                if status == 429:
                    self.breaker.trip(target.provider, retry_after_sec=retry_after, reason="HTTP 429")
                    last_err = f"{label} 429"
                elif status in (500, 502, 503, 504):
                    self.breaker.trip(target.provider, retry_after_sec=15.0, reason=f"HTTP {status}")
                    last_err = f"{label} HTTP {status}"
                else:
                    last_err = f"{label} HTTP {status}"

                if emitted_any:
                    yield RouterEvent(type="error", provider=target.provider, reason=last_err, text=last_err)
                    return

                if idx + 1 < len(ready):
                    nxt_label = PROVIDER_DISPLAY_NAMES.get(ready[idx + 1].provider, ready[idx + 1].provider)
                    notice = f"{last_err} — Switched to {nxt_label}"
                    yield RouterEvent(
                        type="degraded",
                        provider=ready[idx + 1].provider,
                        reason=notice,
                        text=notice,
                    )
                    continue

            except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
                label = PROVIDER_DISPLAY_NAMES.get(target.provider, target.provider)
                self.breaker.trip(target.provider, retry_after_sec=20.0, reason=type(exc).__name__)
                last_err = f"{label} unreachable"
                if emitted_any:
                    yield RouterEvent(type="error", provider=target.provider, reason=last_err, text=last_err)
                    return
                if idx + 1 < len(ready):
                    nxt_label = PROVIDER_DISPLAY_NAMES.get(ready[idx + 1].provider, ready[idx + 1].provider)
                    notice = f"{last_err} — Switched to {nxt_label}"
                    yield RouterEvent(
                        type="degraded",
                        provider=ready[idx + 1].provider,
                        reason=notice,
                        text=notice,
                    )
                    continue

        yield RouterEvent(
            type="error",
            reason=last_err or "All providers failed.",
            text=last_err or "All providers failed.",
        )

    async def _stream_target_events(
        self,
        target: ProviderTarget,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
        cancel_event: asyncio.Event | None,
    ) -> AsyncIterator[RouterEvent]:
        if target.provider == "ollama":
            url = f"{target.base_url}/api/chat"
            # Ollama expects tool_calls[].function.arguments as a dict, not a JSON string
            ollama_messages: list[dict[str, Any]] = []
            for m in messages:
                if m.get("tool_calls"):
                    norm_tcs = []
                    for tc in m["tool_calls"]:
                        fn = dict(tc.get("function") or {})
                        args = fn.get("arguments")
                        if isinstance(args, str):
                            try:
                                fn["arguments"] = json.loads(args)
                            except json.JSONDecodeError:
                                fn["arguments"] = {}
                        norm_tcs.append({"function": fn})
                    ollama_messages.append({"role": m.get("role", "assistant"), "content": m.get("content", ""), "tool_calls": norm_tcs})
                elif m.get("role") == "tool":
                    ollama_messages.append({"role": "tool", "content": m.get("content", "")})
                else:
                    ollama_messages.append({"role": m.get("role", "user"), "content": m.get("content", "")})

            payload: dict[str, Any] = {
                "model": target.model,
                "messages": ollama_messages,
                "stream": True,
                "keep_alive": "30m",
                "options": {
                    "temperature": temperature,
                    "num_predict": min(max_tokens, 180),
                    "num_ctx": 2048,
                },
            }
            # Disable verbose hidden thinking tokens on Qwen3 for fast voice TTFT
            if target.model.lower().startswith("qwen3"):
                payload["think"] = False
            if tools:
                payload["tools"] = tools
            in_think = False
            buf = ""
            async with self.client.stream("POST", url, json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if cancel_event and cancel_event.is_set():
                        return
                    if not line:
                        continue
                    data = json.loads(line)
                    msg = data.get("message") or {}
                    tcs = msg.get("tool_calls") or []
                    for tc in tcs:
                        fn = tc.get("function") or {}
                        args = fn.get("arguments") or {}
                        if isinstance(args, str):
                            try:
                                args = json.loads(args)
                            except json.JSONDecodeError:
                                args = {}
                        if fn.get("name"):
                            yield RouterEvent(
                                type="tool_call",
                                tool_call={"name": fn["name"], "arguments": args},
                            )
                    delta = msg.get("content", "")
                    if delta:
                        # Strip <think>...</think> reasoning blocks so TTS never speaks monologue
                        buf += delta
                        while True:
                            if in_think:
                                end_idx = buf.find("</think>")
                                if end_idx == -1:
                                    buf = ""
                                    break
                                buf = buf[end_idx + len("</think>") :].lstrip()
                                in_think = False
                            else:
                                start_idx = buf.find("<think>")
                                if start_idx == -1:
                                    if buf and not buf.endswith("<"):
                                        yield RouterEvent(type="token", text=buf)
                                        buf = ""
                                    break
                                if start_idx > 0:
                                    yield RouterEvent(type="token", text=buf[:start_idx])
                                buf = buf[start_idx + len("<think>") :]
                                in_think = True
                    if data.get("done"):
                        if buf and not in_think:
                            yield RouterEvent(type="token", text=buf)
                        return
            return

        # OpenAI-compatible SSE stream (Groq, Gemini, OpenRouter, Custom)
        url = f"{target.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {target.api_key}"}
        payload = {
            "model": target.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        tc_accum: dict[int, dict[str, str]] = {}
        async with self.client.stream("POST", url, headers=headers, json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if cancel_event and cancel_event.is_set():
                    return
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw:
                    continue
                if raw == "[DONE]":
                    break
                try:
                    chunk = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta_obj = choices[0].get("delta") or {}
                content = delta_obj.get("content")
                if content:
                    yield RouterEvent(type="token", text=content)
                for tc in delta_obj.get("tool_calls") or []:
                    idx = int(tc.get("index", 0))
                    entry = tc_accum.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                    if tc.get("id"):
                        entry["id"] = str(tc["id"])
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        entry["name"] += str(fn["name"])
                    if fn.get("arguments"):
                        entry["arguments"] += str(fn["arguments"])

        for idx in sorted(tc_accum):
            entry = tc_accum[idx]
            if not entry["name"]:
                continue
            try:
                parsed_args = json.loads(entry["arguments"]) if entry["arguments"] else {}
            except json.JSONDecodeError:
                parsed_args = {}
            yield RouterEvent(
                type="tool_call",
                tool_call={"id": entry["id"], "name": entry["name"], "arguments": parsed_args},
            )

    async def test_provider_key(self, provider: ProviderId) -> dict[str, Any]:
        """Minimal ping validating API key, latency, and rate-limit headers."""
        key = self.vault.get_key(provider)
        if not key:
            return {"ok": False, "provider": provider, "error": "Key not configured"}

        meta_url, meta_model = self.vault.get_provider_meta(provider)
        base_url = (meta_url or DEFAULT_BASE_URLS.get(provider, "")).rstrip("/")
        if not base_url:
            return {"ok": False, "provider": provider, "error": "Missing base_url for custom provider"}

        model = meta_model or DEFAULT_MODELS.get(provider, "gpt-4o-mini")
        url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {key}"}
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 16,
            "stream": False,
        }

        t0 = time.perf_counter()
        try:
            resp = await self.client.post(url, headers=headers, json=payload, timeout=8.0)
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            remaining = (
                resp.headers.get("x-ratelimit-remaining-requests")
                or resp.headers.get("x-ratelimit-remaining")
            )
            if resp.status_code == 200:
                self.breaker.reset(provider)
                return {
                    "ok": True,
                    "provider": provider,
                    "model": model,
                    "status_code": 200,
                    "latency_ms": latency_ms,
                    "rate_limit_remaining": remaining,
                }
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "status_code": resp.status_code,
                "latency_ms": latency_ms,
                "rate_limit_remaining": remaining,
                "error": f"HTTP {resp.status_code}",
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "error": str(exc),
            }
