"""Pydantic-validated tool registry with risk-tier enforcement & HITL confirmation.

Every tool call passes through:
1. Policy check from ``AppStore.get_tool_policies()`` (``auto`` / ``ask`` / ``disabled``).
2. Pydantic input validation (rejects malformed LLM tool calls early).
3. Human-in-the-loop ``confirm_request`` handshake when risk tier is ``ask`` or
   the tool is marked destructive (``delete_file``, ``run_powershell``, etc.).
4. Redacted execution audit logging with elapsed ms.
"""

from __future__ import annotations

import asyncio
import inspect
import time
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, ValidationError

from backend.memory.store import AppStore, RiskTier, get_store

DESTRUCTIVE_TOOLS = frozenset(
    {"delete_file", "run_powershell", "kill_process", "system_power", "organize_downloads"}
)

ConfirmCallback = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass(slots=True)
class ToolDefinition:
    name: str
    category: str
    description: str
    args_schema: type[BaseModel]
    handler: Callable[..., Any]
    default_risk: RiskTier = "ask"
    destructive: bool = False

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args_schema.model_json_schema(),
            },
        }


@dataclass(slots=True)
class ToolResult:
    ok: bool
    tool_name: str
    status: str  # "ok" | "cancelled" | "disabled" | "invalid_args" | "timeout" | "error"
    output: Any = None
    error: str | None = None
    duration_ms: int = 0


class ToolRegistry:
    """Central dispatcher with policy enforcement and async approval futures."""

    def __init__(self, store: AppStore | None = None) -> None:
        self.store = store or get_store()
        self._tools: dict[str, ToolDefinition] = {}
        self._pending_confirmations: dict[str, asyncio.Future[bool]] = {}

    def register(self, tool: ToolDefinition) -> None:
        if tool.name in DESTRUCTIVE_TOOLS:
            tool.destructive = True
            tool.default_risk = "ask"
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def list_tools(self) -> list[dict[str, Any]]:
        policies = self.store.get_tool_policies()
        return [
            {
                "name": t.name,
                "category": t.category,
                "description": t.description,
                "destructive": t.destructive,
                "effective_risk": "ask" if t.destructive and policies.get(t.category) == "auto" else policies.get(t.category, t.default_risk),
            }
            for t in self._tools.values()
        ]

    def to_openai_tools(self) -> list[dict[str, Any]]:
        policies = self.store.get_tool_policies()
        return [
            t.to_openai_schema()
            for t in self._tools.values()
            if policies.get(t.category, t.default_risk) != "disabled"
        ]

    def resolve_confirmation(self, confirm_id: str, approved: bool) -> bool:
        """Resolve a pending HITL approval card from the Dynamic Island."""
        fut = self._pending_confirmations.pop(confirm_id, None)
        if fut is None or fut.done():
            return False
        fut.set_result(bool(approved))
        return True

    def cancel_all_confirmations(self) -> None:
        for cid in list(self._pending_confirmations.keys()):
            self.resolve_confirmation(cid, False)

    async def execute(
        self,
        name: str,
        raw_args: dict[str, Any] | None = None,
        *,
        provider: str | None = None,
        on_confirm_request: ConfirmCallback | None = None,
        confirm_timeout_sec: float = 30.0,
    ) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(ok=False, tool_name=name, status="error", error=f"Unknown tool '{name}'.")

        t0 = time.perf_counter()
        policies = self.store.get_tool_policies()
        risk: RiskTier = policies.get(tool.category, tool.default_risk)
        # Hard safety rail: destructive tools can never run silently under 'auto'
        if tool.destructive and risk == "auto":
            risk = "ask"

        if risk == "disabled":
            self.store.record_audit(
                tool.name, risk, "disabled", category=tool.category, args=raw_args, provider=provider
            )
            return ToolResult(
                ok=False,
                tool_name=tool.name,
                status="disabled",
                error=f"Tool category '{tool.category}' is disabled in Settings.",
            )

        try:
            validated = tool.args_schema.model_validate(raw_args or {})
        except ValidationError as exc:
            self.store.record_audit(
                tool.name, risk, "invalid_args", category=tool.category, args=raw_args, provider=provider
            )
            return ToolResult(
                ok=False,
                tool_name=tool.name,
                status="invalid_args",
                error=str(exc),
            )

        if risk == "ask":
            if on_confirm_request is None:
                self.store.record_audit(
                    tool.name, risk, "cancelled", category=tool.category, args=validated.model_dump(), provider=provider
                )
                return ToolResult(
                    ok=False,
                    tool_name=tool.name,
                    status="cancelled",
                    error="User approval required but no confirmation channel is attached.",
                )

            confirm_id = uuid.uuid4().hex[:12]
            loop = asyncio.get_running_loop()
            fut: asyncio.Future[bool] = loop.create_future()
            self._pending_confirmations[confirm_id] = fut

            await on_confirm_request(
                {
                    "id": confirm_id,
                    "tool": tool.name,
                    "category": tool.category,
                    "summary": f"Run {tool.name}",
                    "args": validated.model_dump(),
                    "destructive": tool.destructive,
                }
            )
            try:
                approved = await asyncio.wait_for(fut, timeout=confirm_timeout_sec)
            except asyncio.TimeoutError:
                self._pending_confirmations.pop(confirm_id, None)
                self.store.record_audit(
                    tool.name, risk, "timeout", category=tool.category, args=validated.model_dump(), provider=provider
                )
                return ToolResult(
                    ok=False,
                    tool_name=tool.name,
                    status="timeout",
                    error="Confirmation timed out.",
                )
            if not approved:
                self.store.record_audit(
                    tool.name, risk, "cancelled", category=tool.category, args=validated.model_dump(), provider=provider
                )
                return ToolResult(
                    ok=False,
                    tool_name=tool.name,
                    status="cancelled",
                    error="Action cancelled by user.",
                )

        try:
            result = tool.handler(validated)
            if inspect.isawaitable(result):
                result = await result
            elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
            self.store.record_audit(
                tool.name,
                risk,
                "ok",
                category=tool.category,
                args=validated.model_dump(),
                duration_ms=elapsed_ms,
                provider=provider,
            )
            return ToolResult(
                ok=True,
                tool_name=tool.name,
                status="ok",
                output=result,
                duration_ms=elapsed_ms,
            )
        except Exception as exc:
            elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
            self.store.record_audit(
                tool.name,
                risk,
                "error",
                category=tool.category,
                args=validated.model_dump(),
                duration_ms=elapsed_ms,
                provider=provider,
            )
            return ToolResult(
                ok=False,
                tool_name=tool.name,
                status="error",
                error=str(exc),
                duration_ms=elapsed_ms,
            )
