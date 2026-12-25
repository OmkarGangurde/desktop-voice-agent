"""Unit tests for backend.tools.registry (policy, destructive rail, HITL)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from pydantic import BaseModel

from backend.memory.store import AppStore
from backend.tools.registry import ToolDefinition, ToolRegistry


class _EchoArgs(BaseModel):
    text: str


class _ShellArgs(BaseModel):
    command: str


def test_destructive_tool_cannot_bypass_ask_even_if_policy_auto(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "tools.sqlite")
    try:
        store.set_tool_policy("powershell", "auto")
        registry = ToolRegistry(store=store)
        ran = False

        def handler(args: _ShellArgs) -> str:
            nonlocal ran
            ran = True
            return f"ran: {args.command}"

        registry.register(
            ToolDefinition(
                name="run_powershell",
                category="powershell",
                description="Run PowerShell",
                args_schema=_ShellArgs,
                handler=handler,
            )
        )

        async def _run() -> None:
            async def deny(req: dict) -> None:
                assert req["destructive"] is True
                registry.resolve_confirmation(req["id"], False)

            res = await registry.execute(
                "run_powershell",
                {"command": "Get-Process"},
                on_confirm_request=deny,
            )
            assert res.ok is False and res.status == "cancelled"
            assert ran is False

            async def approve(req: dict) -> None:
                registry.resolve_confirmation(req["id"], True)

            res2 = await registry.execute(
                "run_powershell",
                {"command": "Get-Process"},
                on_confirm_request=approve,
            )
            assert res2.ok is True and res2.output == "ran: Get-Process"
            assert ran is True

        asyncio.run(_run())
    finally:
        store.close()


def test_disabled_category_and_validation_error(tmp_path: Path) -> None:
    store = AppStore(db_path=tmp_path / "tools2.sqlite")
    try:
        registry = ToolRegistry(store=store)
        registry.register(
            ToolDefinition(
                name="echo",
                category="apps",
                description="Echo",
                args_schema=_EchoArgs,
                handler=lambda a: a.text,
                default_risk="auto",
            )
        )
        res_bad = asyncio.run(registry.execute("echo", {"wrong": 1}))
        assert res_bad.status == "invalid_args"

        store.set_tool_policy("apps", "disabled")
        res_dis = asyncio.run(registry.execute("echo", {"text": "hi"}))
        assert res_dis.status == "disabled"
    finally:
        store.close()
