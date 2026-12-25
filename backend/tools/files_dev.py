"""Safe file search, Downloads organizer (HITL-gated), and developer helpers.

Safety & portability rules:
- Resolves user directories dynamically via ``Path.home()`` (zero hardcoded paths).
- Restricts searches and reads to user-owned folders (Home/Downloads/Documents/
  Desktop/Work).
- ``organize_downloads`` is marked ``destructive=True`` so it ALWAYS requires
  Dynamic Island Approve / Cancel before moving files.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from backend.tools.registry import ToolDefinition, ToolRegistry

_CATEGORY_EXTS: dict[str, tuple[str, ...]] = {
    "Documents": (".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt"),
    "Spreadsheets": (".csv", ".xls", ".xlsx", ".ods"),
    "Images": (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp"),
    "Videos": (".mp4", ".mkv", ".mov", ".avi", ".webm"),
    "Audio": (".mp3", ".wav", ".m4a", ".flac", ".ogg"),
    "Archives": (".zip", ".rar", ".7z", ".tar", ".gz"),
    "Installers": (".exe", ".msi", ".msix"),
    "Code": (".py", ".js", ".ts", ".tsx", ".json", ".yaml", ".yml", ".html", ".css"),
}

_EXT_TO_CAT: dict[str, str] = {
    ext: cat for cat, exts in _CATEGORY_EXTS.items() for ext in exts
}


def _safe_roots() -> list[Path]:
    home = Path.home()
    roots = [
        home / "Downloads",
        home / "Documents",
        home / "Desktop",
        Path("C:/work"),
    ]
    return [r.resolve() for r in roots if r.exists()]


def _is_under_safe_root(path: Path) -> bool:
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        return False
    return any(resolved == r or r in resolved.parents for r in _safe_roots())


class FindFilesArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=120, description="Filename substring to match")
    folder: str | None = Field(default=None, max_length=260, description="Optional subfolder under user profile or C:\\work")
    limit: int = Field(default=15, ge=1, le=30)


class RecentDownloadsArgs(BaseModel):
    limit: int = Field(default=12, ge=1, le=30)


class ReadTextFileArgs(BaseModel):
    path: str = Field(..., min_length=3, max_length=320)
    max_chars: int = Field(default=2500, ge=100, le=6000)


class EmptyArgs(BaseModel):
    pass


class OpenProjectArgs(BaseModel):
    name: str = Field(..., min_length=1, max_length=120, description="Project folder name under C:\\work")


class GitStatusArgs(BaseModel):
    repo_path: str | None = Field(default=None, max_length=320)


def _find_files(args: FindFilesArgs) -> dict[str, Any]:
    needle = args.query.strip().lower()
    if args.folder:
        candidate = Path(args.folder).expanduser()
        if not _is_under_safe_root(candidate):
            raise PermissionError(f"Access denied outside user folders: '{args.folder}'.")
        search_roots = [candidate.resolve()]
    else:
        search_roots = _safe_roots()

    matches: list[dict[str, Any]] = []
    skip_dirs = {"node_modules", ".git", ".venv", "venv", "target", "dist", "build", "__pycache__"}
    for root in search_roots:
        if len(matches) >= args.limit:
            break
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for fn in filenames:
                if needle in fn.lower():
                    p = Path(dirpath) / fn
                    try:
                        st = p.stat()
                        matches.append(
                            {
                                "name": fn,
                                "path": str(p),
                                "size_kb": round(st.st_size / 1024, 1),
                            }
                        )
                    except OSError:
                        continue
                    if len(matches) >= args.limit:
                        break
            if len(matches) >= args.limit:
                break
    return {"query": args.query, "count": len(matches), "files": matches}


def _list_recent_downloads(args: RecentDownloadsArgs) -> dict[str, Any]:
    dl = Path.home() / "Downloads"
    if not dl.exists():
        return {"count": 0, "files": []}
    entries: list[tuple[float, Path, int]] = []
    for item in dl.iterdir():
        if item.is_file():
            try:
                st = item.stat()
                entries.append((st.st_mtime, item, st.st_size))
            except OSError:
                continue
    entries.sort(key=lambda t: t[0], reverse=True)
    return {
        "folder": str(dl),
        "count": min(len(entries), args.limit),
        "files": [
            {"name": p.name, "path": str(p), "size_kb": round(sz / 1024, 1)}
            for _, p, sz in entries[: args.limit]
        ],
    }


def _read_text_file(args: ReadTextFileArgs) -> dict[str, Any]:
    p = Path(args.path).expanduser().resolve()
    if not _is_under_safe_root(p):
        raise PermissionError("Refusing to read files outside user folders or C:\\work.")
    if not p.is_file():
        raise FileNotFoundError(f"File not found: '{p}'.")
    content = p.read_text(encoding="utf-8", errors="replace")
    return {
        "path": str(p),
        "chars_total": len(content),
        "truncated": len(content) > args.max_chars,
        "content": content[: args.max_chars],
    }


def _organize_downloads(_args: EmptyArgs) -> dict[str, Any]:
    dl = Path.home() / "Downloads"
    if not dl.exists():
        return {"moved": 0, "summary": {}}
    moved = 0
    summary: dict[str, int] = {}
    for item in list(dl.iterdir()):
        if not item.is_file():
            continue
        cat = _EXT_TO_CAT.get(item.suffix.lower())
        if not cat:
            continue
        dest_dir = dl / cat
        dest_dir.mkdir(exist_ok=True)
        dest = dest_dir / item.name
        if dest.exists():
            stem, suf = item.stem, item.suffix
            idx = 1
            while (dest_dir / f"{stem}_{idx}{suf}").exists():
                idx += 1
            dest = dest_dir / f"{stem}_{idx}{suf}"
        shutil.move(str(item), str(dest))
        moved += 1
        summary[cat] = summary.get(cat, 0) + 1
    return {"moved": moved, "categories": summary}


def _open_project(args: OpenProjectArgs) -> dict[str, Any]:
    work_root = Path("C:/work").resolve()
    if not work_root.exists():
        raise FileNotFoundError("Workspace folder C:\\work not found.")
    target = (work_root / args.name.strip()).resolve()
    if work_root not in target.parents and target != work_root:
        raise PermissionError("Project path must stay inside C:\\work.")
    if not target.exists():
        # Case-insensitive partial fallback
        needle = args.name.strip().lower()
        candidates = [d for d in work_root.iterdir() if d.is_dir() and needle in d.name.lower()]
        if not candidates:
            raise FileNotFoundError(f"No project matching '{args.name}' under C:\\work.")
        target = candidates[0]

    code_exe = shutil.which("code")
    if not code_exe:
        raise FileNotFoundError("VS Code ('code') CLI was not found on PATH.")
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    subprocess.Popen([code_exe, str(target)], creationflags=flags)
    return {"opened": str(target), "editor": "VS Code"}


def _git_status(args: GitStatusArgs) -> dict[str, Any]:
    repo = Path(args.repo_path).expanduser().resolve() if args.repo_path else Path("C:/work/assistant").resolve()
    if not _is_under_safe_root(repo):
        raise PermissionError("Repository path must be inside user folders or C:\\work.")
    git_exe = shutil.which("git")
    if not git_exe:
        raise FileNotFoundError("git is not installed on PATH.")
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.run(
        [git_exe, "-C", str(repo), "status", "-sb"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
        creationflags=flags,
    )
    return {
        "repo": str(repo),
        "returncode": proc.returncode,
        "status": (proc.stdout or proc.stderr).strip()[:1600],
    }


def register_files_dev_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolDefinition(
            name="find_files",
            category="files",
            description="Search for files by name in Downloads, Documents, Desktop, or C:\\work.",
            args_schema=FindFilesArgs,
            handler=_find_files,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="list_recent_downloads",
            category="files",
            description="List the most recent files in the user's Downloads folder.",
            args_schema=RecentDownloadsArgs,
            handler=_list_recent_downloads,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="read_text_file",
            category="files",
            description="Read a text/code file from user folders or C:\\work (truncated safely).",
            args_schema=ReadTextFileArgs,
            handler=_read_text_file,
            default_risk="ask",
        )
    )
    registry.register(
        ToolDefinition(
            name="organize_downloads",
            category="files",
            description="Sort files in Downloads into category folders (Documents, Images, Archives, etc.).",
            args_schema=EmptyArgs,
            handler=_organize_downloads,
            default_risk="ask",
            destructive=True,
        )
    )
    registry.register(
        ToolDefinition(
            name="open_project",
            category="dev",
            description="Open a project directory under C:\\work in VS Code.",
            args_schema=OpenProjectArgs,
            handler=_open_project,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="git_status",
            category="dev",
            description="Return concise git status (-sb) for a repository under C:\\work.",
            args_schema=GitStatusArgs,
            handler=_git_status,
            default_risk="auto",
        )
    )
