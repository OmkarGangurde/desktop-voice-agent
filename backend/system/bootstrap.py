"""Optional 1-click offline setup manager (Ollama + LLM, Piper ONNX voices, Whisper).

Downloads happen ONLY when the user explicitly clicks Install/Download in Setup
or Settings (never silently in the background). Files download to ``.tmp`` and
rename atomically so interrupted downloads never corrupt offline voice/STT models.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

from backend.config import get_settings

PIPER_VOICES: list[dict[str, Any]] = [
    {
        "id": "en_US-ryan-medium",
        "name": "Ryan (English Male · Default Offline)",
        "lang": "en",
        "size_mb": 60.3,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx.json",
    },
    {
        "id": "hi_IN-rohan-medium",
        "name": "Rohan (हिन्दी Male Offline)",
        "lang": "hi",
        "size_mb": 60.3,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx.json",
    },
    {
        "id": "mr_IN-google-medium",
        "name": "Marathi HD (मराठी Offline)",
        "lang": "mr",
        "size_mb": 73.2,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/mr/mr_IN/google/medium/mr_IN-google-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/mr/mr_IN/google/medium/mr_IN-google-medium.onnx.json",
    },
    {
        "id": "te_IN-padmavathi-medium",
        "name": "Padmavathi (తెలుగు Offline)",
        "lang": "te",
        "size_mb": 60.6,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/padmavathi/medium/te_IN-padmavathi-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/padmavathi/medium/te_IN-padmavathi-medium.onnx.json",
    },
]

_PIPER_MAP = {v["id"]: v for v in PIPER_VOICES}


@dataclass(slots=True)
class JobState:
    key: str
    status: str  # "idle" | "running" | "done" | "error"
    progress_pct: float = 0.0
    message: str = ""
    error: str | None = None
    updated_at: float = 0.0


_jobs_lock = threading.RLock()
_jobs: dict[str, JobState] = {}


def _set_job(key: str, *, status: str, progress_pct: float = 0.0, message: str = "", error: str | None = None) -> None:
    with _jobs_lock:
        _jobs[key] = JobState(
            key=key,
            status=status,
            progress_pct=round(max(0.0, min(100.0, progress_pct)), 1),
            message=message,
            error=error,
            updated_at=time.time(),
        )


def _get_jobs_dict() -> dict[str, dict[str, Any]]:
    with _jobs_lock:
        return {k: asdict(v) for k, v in _jobs.items()}


def _is_job_running(key: str) -> bool:
    with _jobs_lock:
        j = _jobs.get(key)
        return j is not None and j.status == "running"


def piper_dir() -> Path:
    d = get_settings().models_dir / "piper"
    d.mkdir(parents=True, exist_ok=True)
    return d


def whisper_base_present() -> bool:
    wdir = get_settings().models_dir / "whisper"
    if not wdir.exists():
        return False
    for p in wdir.rglob("model.bin"):
        if "base" in str(p).lower():
            return True
    return False


def _find_ollama_exe() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    if sys.platform == "win32":
        candidate = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.exists():
            return str(candidate)
    return None


def _probe_ollama_models_sync(url: str = "http://127.0.0.1:11434") -> tuple[bool, list[str]]:
    try:
        resp = httpx.get(f"{url.rstrip('/')}/api/tags", timeout=1.5)
        if resp.status_code != 200:
            return False, []
        data = resp.json()
        return True, [str(m.get("name", "")) for m in (data.get("models") or []) if m.get("name")]
    except Exception:
        return False, []


def get_setup_status() -> dict[str, Any]:
    ollama_exe = _find_ollama_exe()
    running, models = _probe_ollama_models_sync()
    pdir = piper_dir()
    voices_out: list[dict[str, Any]] = []
    for v in PIPER_VOICES:
        onnx_path = pdir / f"{v['id']}.onnx"
        json_path = pdir / f"{v['id']}.onnx.json"
        installed = onnx_path.exists() and json_path.exists() and onnx_path.stat().st_size > 1_000_000
        voices_out.append({**v, "installed": installed})

    return {
        "ollama_installed": bool(ollama_exe or running),
        "ollama_running": running,
        "ollama_models": models,
        "has_recommended_llm": any(m.startswith(("llama3.2:3b", "qwen2.5:3b")) for m in models),
        "winget_available": bool(shutil.which("winget")),
        "whisper_base_present": whisper_base_present(),
        "piper_voices": voices_out,
        "piper_installed_count": sum(1 for v in voices_out if v["installed"]),
        "jobs": _get_jobs_dict(),
    }


def delete_piper_voice(voice_id: str) -> bool:
    if voice_id not in _PIPER_MAP:
        raise ValueError(f"Unknown Piper voice '{voice_id}'.")
    pdir = piper_dir()
    removed = False
    for suffix in (".onnx", ".onnx.json"):
        p = pdir / f"{voice_id}{suffix}"
        if p.exists():
            p.unlink(missing_ok=True)
            removed = True
    return removed


def _download_file_sync(url: str, dest: Path, on_progress: Any) -> None:
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length") or 0)
        done = 0
        with open(tmp, "wb") as f:
            for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                f.write(chunk)
                done += len(chunk)
                if total > 0:
                    on_progress(done, total)
    tmp.replace(dest)


def start_download_piper_job(voice_id: str) -> dict[str, Any]:
    spec = _PIPER_MAP.get(voice_id)
    if not spec:
        raise ValueError(f"Unknown Piper voice '{voice_id}'.")
    key = f"piper:{voice_id}"
    if _is_job_running(key):
        return {"started": False, "status": "already_running", "key": key}

    def _worker() -> None:
        pdir = piper_dir()
        try:
            _set_job(key, status="running", progress_pct=2.0, message=f"Downloading {spec['name']} config…")
            _download_file_sync(spec["json_url"], pdir / f"{voice_id}.onnx.json", lambda _d, _t: None)
            _set_job(key, status="running", progress_pct=5.0, message=f"Downloading {spec['name']} ({spec['size_mb']} MB)…")
            _download_file_sync(
                spec["onnx_url"],
                pdir / f"{voice_id}.onnx",
                lambda d, t: _set_job(
                    key,
                    status="running",
                    progress_pct=5.0 + (d / t) * 94.0,
                    message=f"Downloading {spec['name']} ({round(d / 1048576, 1)} / {round(t / 1048576, 1)} MB)",
                ),
            )
            _set_job(key, status="done", progress_pct=100.0, message=f"{spec['name']} ready offline.")
        except Exception as exc:
            _set_job(key, status="error", progress_pct=0.0, message="Download failed", error=str(exc)[:180])

    _set_job(key, status="running", progress_pct=1.0, message="Starting download…")
    threading.Thread(target=_worker, daemon=True).start()
    return {"started": True, "key": key}


def start_download_whisper_job() -> dict[str, Any]:
    key = "whisper:base"
    if _is_job_running(key):
        return {"started": False, "status": "already_running", "key": key}

    def _worker() -> None:
        try:
            _set_job(key, status="running", progress_pct=10.0, message="Downloading Faster-Whisper base (~145 MB)…")
            from faster_whisper import WhisperModel

            dl_root = get_settings().models_dir / "whisper"
            dl_root.mkdir(parents=True, exist_ok=True)
            WhisperModel("base", device="cpu", compute_type="int8", download_root=str(dl_root))
            _set_job(key, status="done", progress_pct=100.0, message="Offline speech recognition ready.")
        except Exception as exc:
            _set_job(key, status="error", progress_pct=0.0, message="Whisper download failed", error=str(exc)[:180])

    _set_job(key, status="running", progress_pct=5.0, message="Preparing Whisper download…")
    threading.Thread(target=_worker, daemon=True).start()
    return {"started": True, "key": key}


def start_install_ollama_job(model: str = "llama3.2:3b") -> dict[str, Any]:
    key = "ollama"
    if _is_job_running(key):
        return {"started": False, "status": "already_running", "key": key}

    def _worker() -> None:
        try:
            exe = _find_ollama_exe()
            running, models = _probe_ollama_models_sync()
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

            if not exe and not running:
                winget = shutil.which("winget")
                if not winget:
                    raise RuntimeError("winget not available. Install Ollama manually from ollama.com/download/windows.")
                _set_job(key, status="running", progress_pct=8.0, message="Installing Ollama runtime via winget…")
                proc = subprocess.run(
                    [
                        winget,
                        "install",
                        "-e",
                        "--id",
                        "Ollama.Ollama",
                        "--accept-package-agreements",
                        "--accept-source-agreements",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                    creationflags=flags,
                )
                exe = _find_ollama_exe()
                if proc.returncode != 0 and not exe:
                    raise RuntimeError((proc.stderr or proc.stdout or "winget install failed")[:180])

            running, models = _probe_ollama_models_sync()
            if not running and exe:
                _set_job(key, status="running", progress_pct=28.0, message="Starting local Ollama service…")
                subprocess.Popen([exe, "serve"], creationflags=flags)
                for _ in range(25):
                    time.sleep(0.5)
                    running, models = _probe_ollama_models_sync()
                    if running:
                        break
            if not running:
                raise RuntimeError("Ollama did not start on localhost:11434.")

            if any(m.startswith(model) for m in models):
                _set_job(key, status="done", progress_pct=100.0, message=f"Ollama + {model} already ready offline!")
                return

            _set_job(key, status="running", progress_pct=32.0, message=f"Pulling {model} (~2.0 GB)…")
            with httpx.stream(
                "POST",
                "http://127.0.0.1:11434/api/pull",
                json={"name": model, "stream": True},
                timeout=600.0,
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("error"):
                        raise RuntimeError(str(chunk["error"])[:180])
                    total = float(chunk.get("total") or 0)
                    completed = float(chunk.get("completed") or 0)
                    status_txt = str(chunk.get("status") or "Downloading model…")
                    if total > 0:
                        pct = 32.0 + (completed / total) * 67.0
                        _set_job(
                            key,
                            status="running",
                            progress_pct=pct,
                            message=f"{status_txt} ({round(completed / 1073741824, 2)} / {round(total / 1073741824, 2)} GB)",
                        )
                    else:
                        _set_job(key, status="running", progress_pct=32.0, message=status_txt)

            _set_job(key, status="done", progress_pct=100.0, message=f"Local AI ready offline ({model}).")
        except Exception as exc:
            _set_job(key, status="error", progress_pct=0.0, message="Ollama setup failed", error=str(exc)[:180])

    _set_job(key, status="running", progress_pct=2.0, message="Checking local AI status…")
    threading.Thread(target=_worker, daemon=True).start()
    return {"started": True, "key": key, "model": model}
