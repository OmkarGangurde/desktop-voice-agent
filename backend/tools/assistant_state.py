"""Persistent editable memory, notes, to-dos, timed reminders, and clipboard tools.

All structured assistant state lives in the local SQLite WAL store
(``%LOCALAPPDATA%\\VoiceAgentDesktop\\config.sqlite``) so users can inspect,
add, edit, complete, and delete everything from the ``/tools`` dashboard.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from backend.memory.store import AppStore, get_store
from backend.tools.registry import ToolDefinition, ToolRegistry


class RememberFactArgs(BaseModel):
    key: str = Field(..., min_length=1, max_length=120, description="Short topic key, e.g. 'preferred_browser'")
    value: str = Field(..., min_length=1, max_length=1000, description="Fact to remember")


class RecallFactsArgs(BaseModel):
    query: str | None = Field(default=None, max_length=120)


class SaveNoteArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    body: str = Field(..., min_length=1, max_length=4000)


class ListLimitArgs(BaseModel):
    limit: int = Field(default=20, ge=1, le=100)


class SetReminderArgs(BaseModel):
    text: str = Field(..., min_length=1, max_length=300, description="What to remind the user about")
    minutes_from_now: float = Field(..., gt=0.05, le=10080, description="Minutes until reminder fires")
    language: str = Field(default="en", max_length=8)


class DeleteIdArgs(BaseModel):
    id: int = Field(..., ge=1)


class AddTodoArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)


class CompleteTodoArgs(BaseModel):
    id: int = Field(..., ge=1)
    done: bool = Field(default=True)


class EmptyClipboardArgs(BaseModel):
    pass


class WriteClipboardArgs(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000)


def _read_clipboard(_args: EmptyClipboardArgs) -> dict[str, Any]:
    try:
        import pyperclip
    except ImportError as exc:
        raise RuntimeError("pyperclip is not installed.") from exc
    content = str(pyperclip.paste() or "")
    return {"chars": len(content), "text": content[:2000]}


def _write_clipboard(args: WriteClipboardArgs) -> dict[str, Any]:
    try:
        import pyperclip
    except ImportError as exc:
        raise RuntimeError("pyperclip is not installed.") from exc
    pyperclip.copy(args.text)
    return {"copied_chars": len(args.text)}


def register_assistant_state_tools(registry: ToolRegistry, store: AppStore | None = None) -> None:
    st = store or get_store()

    def _remember(args: RememberFactArgs) -> dict[str, Any]:
        return st.remember_fact(args.key, args.value)

    def _recall(args: RecallFactsArgs) -> dict[str, Any]:
        rows = st.list_memories(query=args.query)
        return {"count": len(rows), "memories": rows[:25]}

    def _save_note(args: SaveNoteArgs) -> dict[str, Any]:
        return st.add_note(args.title, args.body)

    def _list_notes(args: ListLimitArgs) -> dict[str, Any]:
        rows = st.list_notes(limit=args.limit)
        return {"count": len(rows), "notes": rows}

    def _set_reminder(args: SetReminderArgs) -> dict[str, Any]:
        due_ts = time.time() + (args.minutes_from_now * 60.0)
        row = st.add_reminder(args.text, due_ts=due_ts, language=args.language)
        row["due_local"] = datetime.fromtimestamp(due_ts).strftime("%I:%M %p, %b %d")
        return row

    def _list_reminders(_args: EmptyClipboardArgs) -> dict[str, Any]:
        rows = st.list_reminders(include_fired=False)
        for r in rows:
            r["due_local"] = datetime.fromtimestamp(r["due_ts"]).strftime("%I:%M %p, %b %d")
        return {"count": len(rows), "reminders": rows}

    def _delete_reminder(args: DeleteIdArgs) -> dict[str, Any]:
        return {"deleted": st.delete_reminder(args.id), "id": args.id}

    def _add_todo(args: AddTodoArgs) -> dict[str, Any]:
        return st.add_todo(args.title)

    def _list_todos(_args: EmptyClipboardArgs) -> dict[str, Any]:
        rows = st.list_todos(include_done=True)
        return {"count": len(rows), "todos": rows}

    def _complete_todo(args: CompleteTodoArgs) -> dict[str, Any]:
        return {"updated": st.set_todo_done(args.id, done=args.done), "id": args.id, "done": args.done}

    registry.register(
        ToolDefinition(
            name="remember_fact",
            category="assistant",
            description="Save a persistent fact or preference about the user in local memory.",
            args_schema=RememberFactArgs,
            handler=_remember,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="recall_facts",
            category="assistant",
            description="Search or list facts saved in Mama's persistent memory.",
            args_schema=RecallFactsArgs,
            handler=_recall,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="save_note",
            category="assistant",
            description="Save a quick note locally.",
            args_schema=SaveNoteArgs,
            handler=_save_note,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="list_notes",
            category="assistant",
            description="List saved quick notes.",
            args_schema=ListLimitArgs,
            handler=_list_notes,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="set_reminder",
            category="assistant",
            description="Schedule a spoken reminder after a given number of minutes.",
            args_schema=SetReminderArgs,
            handler=_set_reminder,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="list_reminders",
            category="assistant",
            description="List active upcoming reminders.",
            args_schema=EmptyClipboardArgs,
            handler=_list_reminders,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="delete_reminder",
            category="assistant",
            description="Delete a reminder by numeric ID.",
            args_schema=DeleteIdArgs,
            handler=_delete_reminder,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="add_todo",
            category="assistant",
            description="Add an item to the user's to-do list.",
            args_schema=AddTodoArgs,
            handler=_add_todo,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="list_todos",
            category="assistant",
            description="List all items on the user's to-do list.",
            args_schema=EmptyClipboardArgs,
            handler=_list_todos,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="complete_todo",
            category="assistant",
            description="Mark a to-do item done (or undone) by ID.",
            args_schema=CompleteTodoArgs,
            handler=_complete_todo,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="read_clipboard",
            category="clipboard",
            description="Read the current Windows clipboard text (private/local-only).",
            args_schema=EmptyClipboardArgs,
            handler=_read_clipboard,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="write_clipboard",
            category="clipboard",
            description="Copy text to the Windows clipboard.",
            args_schema=WriteClipboardArgs,
            handler=_write_clipboard,
            default_risk="auto",
        )
    )
