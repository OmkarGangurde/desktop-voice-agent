"""Optional 1-click resumable offline setup manager (Ollama + LLM, Piper ONNX, Whisper).

Downloads happen ONLY when the user explicitly clicks Install/Download/Resume in
Setup or Settings. Every HTTP download uses ``.part`` files + ``Range: bytes=N-``
so users can Pause, Resume, or survive dropped Wi-Fi / app restarts with zero
wasted bandwidth. Progress exposes exact ``bytes_done``, ``bytes_total``,
``progress_pct``, and rolling ``speed_mbps``.
"""

from __future__ import annotations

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
        "name": "Ryan (English Male · Fast Default)",
        "lang": "en",
        "gender": "Male",
        "tier": "Fast",
        "size_mb": 60.3,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx.json",
    },
    {
        "id": "en_US-ryan-high",
        "name": "Ryan HD (English Male · Natural)",
        "lang": "en",
        "gender": "Male",
        "tier": "HD",
        "size_mb": 120.8,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx.json",
    },
    {
        "id": "en_US-lessac-high",
        "name": "Lessac HD (English Female · Natural)",
        "lang": "en",
        "gender": "Female",
        "tier": "HD",
        "size_mb": 113.9,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high/en_US-lessac-high.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/high/en_US-lessac-high.onnx.json",
    },
    {
        "id": "hi_IN-rohan-medium",
        "name": "Rohan (हिन्दी Male · Offline)",
        "lang": "hi",
        "gender": "Male",
        "tier": "Fast",
        "size_mb": 63.2,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx.json",
    },
    {
        "id": "hi_IN-priyamvada-medium",
        "name": "Priyamvada (हिन्दी Female · Offline)",
        "lang": "hi",
        "gender": "Female",
        "tier": "Fast",
        "size_mb": 63.5,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx.json",
    },
    {
        "id": "mr_IN-google-medium",
        "name": "Marathi HD (मराठी Multi-Speaker)",
        "lang": "mr",
        "gender": "Multi",
        "tier": "HD",
        "size_mb": 76.8,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/mr/mr_IN/google/medium/mr_IN-google-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/mr/mr_IN/google/medium/mr_IN-google-medium.onnx.json",
    },
    {
        "id": "te_IN-venkatesh-medium",
        "name": "Venkatesh (తెలుగు Male · Offline)",
        "lang": "te",
        "gender": "Male",
        "tier": "Fast",
        "size_mb": 63.5,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/venkatesh/medium/te_IN-venkatesh-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/venkatesh/medium/te_IN-venkatesh-medium.onnx.json",
    },
    {
        "id": "te_IN-padmavathi-medium",
        "name": "Padmavathi (తెలుగు Female · Offline)",
        "lang": "te",
        "gender": "Female",
        "tier": "Fast",
        "size_mb": 60.6,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/padmavathi/medium/te_IN-padmavathi-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/padmavathi/medium/te_IN-padmavathi-medium.onnx.json",
    },
    {
        "id": "te_IN-google-medium",
        "name": "Telugu HD (తెలుగు Multi-Speaker)",
        "lang": "te",
        "gender": "Multi",
        "tier": "HD",
        "size_mb": 76.8,
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/google/medium/te_IN-google-medium.onnx",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/google/medium/te_IN-google-medium.onnx.json",
    },
]

_WHISPER_BASE_FILES: tuple[tuple[str, str], ...] = (
    ("config.json", "https://huggingface.co/Systran/faster-whisper-base/resolve/main/config.json"),
    ("tokenizer.json", "https://huggingface.co/Systran/faster-whisper-base/resolve/main/tokenizer.json"),
    ("vocabulary.txt", "https://huggingface.co/Systran/faster-whisper-base/resolve/main/vocabulary.txt"),
    ("model.bin", "https://huggingface.co/Systran/faster-whisper-base/resolve/main/model.bin"),
)
_WHISPER_BASE_EST_BYTES = 148_000_000

_PIPER_MAP = {v["id"]: v for v in PIPER_VOICES}


class _DownloadPaused(Exception):
    """Raised cleanly when the user pauses an active download."""


@dataclass(slots=True)
class JobState:
    key: str
    status: str  # "idle" | "running" | "paused" | "done" | "error"
    progress_pct: float = 0.0
    message: str = ""
    error: str | None = None
    bytes_done: int = 0
    bytes_total: int = 0
    speed_mbps: float = 0.0
    updated_at: float = 0.0


_jobs_lock = threading.RLock()
_jobs: dict[str, JobState] = {}
_cancel_events: dict[str, threading.Event] = {}


def _set_job(
    key: str,
    *,
    status: str,
    progress_pct: float = 0.0,
    message: str = "",
    error: str | None = None,
    bytes_done: int = 0,
    bytes_total: int = 0,
    speed_mbps: float = 0.0,
) -> None:
    with _jobs_lock:
        _jobs[key] = JobState(
            key=key,
            status=status,
            progress_pct=round(max(0.0, min(100.0, progress_pct)), 1),
            message=message,
            error=error,
            bytes_done=max(0, int(bytes_done)),
            bytes_total=max(0, int(bytes_total)),
            speed_mbps=round(max(0.0, float(speed_mbps)), 2),
            updated_at=time.time(),
        )


def _get_jobs_dict() -> dict[str, dict[str, Any]]:
    with _jobs_lock:
        return {k: asdict(v) for k, v in _jobs.items()}


def _is_job_running(key: str) -> bool:
    with _jobs_lock:
        j = _jobs.get(key)
        return j is not None and j.status == "running"


def _new_cancel_event(key: str) -> threading.Event:
    ev = threading.Event()
    with _jobs_lock:
        _cancel_events[key] = ev
    return ev


def pause_job(key: str) -> dict[str, Any]:
    """Request an active download job to pause immediately, keeping its .part file."""
    with _jobs_lock:
        ev = _cancel_events.get(key)
        j = _jobs.get(key)
        if ev is not None:
            ev.set()
        if j is not None and j.status == "running":
            j.status = "paused"
            j.speed_mbps = 0.0
            j.message = f"Paused at {round(j.progress_pct)}% — click Resume to continue."
            j.updated_at = time.time()
            return {"ok": True, "key": key, "status": "paused"}
    return {"ok": False, "key": key, "status": j.status if j else "idle"}


def piper_dir() -> Path:
    d = get_settings().models_dir / "piper"
    d.mkdir(parents=True, exist_ok=True)
    return d


def whisper_base_dir() -> Path:
    d = get_settings().models_dir / "whisper" / "base"
    d.mkdir(parents=True, exist_ok=True)
    return d


def whisper_base_present() -> bool:
    wdir = get_settings().models_dir / "whisper"
    if not wdir.exists():
        return False
    for p in wdir.rglob("model.bin"):
        if "base" in str(p).lower() and p.stat().st_size > 50_000_000:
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


def _parse_total_from_content_range(header: str | None) -> int:
    if not header or "/" not in header:
        return 0
    tail = header.rsplit("/", 1)[-1].strip()
    return int(tail) if tail.isdigit() else 0


def _download_file_resumable(
    url: str,
    dest: Path,
    on_progress: Any,
    *,
    cancel_event: threading.Event | None = None,
    fallback_total: int = 0,
) -> int:
    """Download ``url`` into ``dest`` via ``.part`` with HTTP Range resume & live speed."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    # Also migrate legacy .tmp partial if present
    legacy_tmp = dest.with_suffix(dest.suffix + ".tmp")
    if legacy_tmp.exists() and not part.exists():
        try:
            legacy_tmp.rename(part)
        except Exception:
            pass

    existing = part.stat().st_size if part.exists() else 0
    headers: dict[str, str] = {}
    if existing > 0:
        headers["Range"] = f"bytes={existing}-"

    t_start = time.monotonic()
    bytes_this_run = 0
    last_emit = 0.0

    with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=httpx.Timeout(20.0, read=60.0)) as resp:
        if resp.status_code == 416 and existing > 0:
            # Already fully downloaded!
            part.replace(dest)
            on_progress(existing, existing, 0.0)
            return existing

        resp.raise_for_status()
        resuming = resp.status_code == 206 and existing > 0
        mode = "ab" if resuming else "wb"
        done = existing if resuming else 0
        if resuming:
            total = _parse_total_from_content_range(resp.headers.get("content-range")) or (
                existing + int(resp.headers.get("content-length") or 0)
            )
        else:
            total = int(resp.headers.get("content-length") or 0) or fallback_total

        with open(part, mode) as f:
            for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                if cancel_event is not None and cancel_event.is_set():
                    f.flush()
                    raise _DownloadPaused()
                f.write(chunk)
                done += len(chunk)
                bytes_this_run += len(chunk)
                now = time.monotonic()
                if now - last_emit >= 0.12:
                    elapsed = max(0.05, now - t_start)
                    speed = (bytes_this_run / 1048576.0) / elapsed
                    on_progress(done, total or done, speed)
                    last_emit = now

    elapsed = max(0.05, time.monotonic() - t_start)
    speed = (bytes_this_run / 1048576.0) / elapsed
    on_progress(done, total or done, speed)
    part.replace(dest)
    return done


def get_setup_status() -> dict[str, Any]:
    ollama_exe = _find_ollama_exe()
    running, models = _probe_ollama_models_sync()
    pdir = piper_dir()
    jobs = _get_jobs_dict()
    voices_out: list[dict[str, Any]] = []
    for v in PIPER_VOICES:
        onnx_path = pdir / f"{v['id']}.onnx"
        json_path = pdir / f"{v['id']}.onnx.json"
        part_path = pdir / f"{v['id']}.onnx.part"
        installed = onnx_path.exists() and json_path.exists() and onnx_path.stat().st_size > 1_000_000
        partial_bytes = part_path.stat().st_size if (not installed and part_path.exists()) else 0
        voices_out.append({**v, "installed": installed, "partial_bytes": partial_bytes})
        key = f"piper:{v['id']}"
        if partial_bytes > 0 and key not in jobs:
            est_total = int(float(v["size_mb"]) * 1048576)
            pct = min(99.0, round((partial_bytes / max(1, est_total)) * 100.0, 1))
            jobs[key] = asdict(
                JobState(
                    key=key,
                    status="paused",
                    progress_pct=pct,
                    bytes_done=partial_bytes,
                    bytes_total=est_total,
                    message=f"Paused at {round(partial_bytes / 1048576, 1)} / {v['size_mb']} MB — click Resume.",
                    updated_at=time.time(),
                )
            )

    w_installed = whisper_base_present()
    w_part = whisper_base_dir() / "model.bin.part"
    w_partial_bytes = w_part.stat().st_size if (not w_installed and w_part.exists()) else 0
    if w_partial_bytes > 0 and "whisper:base" not in jobs:
        pct = min(99.0, round((w_partial_bytes / _WHISPER_BASE_EST_BYTES) * 100.0, 1))
        jobs["whisper:base"] = asdict(
            JobState(
                key="whisper:base",
                status="paused",
                progress_pct=pct,
                bytes_done=w_partial_bytes,
                bytes_total=_WHISPER_BASE_EST_BYTES,
                message=f"Paused at {round(w_partial_bytes / 1048576, 1)} / 141 MB — click Resume.",
                updated_at=time.time(),
            )
        )

    o_part = _ollama_installer_path().with_suffix(".exe.part")
    if not ollama_exe and not running and o_part.exists() and o_part.stat().st_size > 0 and "ollama" not in jobs:
        o_bytes = o_part.stat().st_size
        pct = 2.0 + min(36.0, (o_bytes / _OLLAMA_SETUP_EST_BYTES) * 36.0)
        jobs["ollama"] = asdict(
            JobState(
                key="ollama",
                status="paused",
                progress_pct=pct,
                bytes_done=o_bytes,
                bytes_total=_OLLAMA_SETUP_EST_BYTES,
                message=f"Paused at {round(o_bytes / 1073741824, 2)} / 1.96 GB — click Resume.",
                updated_at=time.time(),
            )
        )

    from backend.audio.wakeword import find_mama_wakeword_model

    ww_model = find_mama_wakeword_model()
    return {
        "ollama_installed": bool(ollama_exe or running),
        "ollama_running": running,
        "ollama_models": models,
        "has_recommended_llm": any(m.startswith(("llama3.2:3b", "llama3.2:1b", "qwen2.5:3b")) for m in models),
        "winget_available": bool(shutil.which("winget")),
        "whisper_base_present": w_installed,
        "whisper_partial_bytes": w_partial_bytes,
        "wakeword_model_present": ww_model is not None,
        "wakeword_model_path": str(ww_model) if ww_model else None,
        "piper_voices": voices_out,
        "piper_installed_count": sum(1 for v in voices_out if v["installed"]),
        "jobs": jobs,
    }


def delete_piper_voice(voice_id: str) -> bool:
    if voice_id not in _PIPER_MAP:
        raise ValueError(f"Unknown Piper voice '{voice_id}'.")
    pdir = piper_dir()
    removed = False
    for suffix in (".onnx", ".onnx.json", ".onnx.part", ".onnx.json.part"):
        p = pdir / f"{voice_id}{suffix}"
        if p.exists():
            p.unlink(missing_ok=True)
            removed = True
    with _jobs_lock:
        _jobs.pop(f"piper:{voice_id}", None)
    return removed


def start_download_piper_job(voice_id: str) -> dict[str, Any]:
    spec = _PIPER_MAP.get(voice_id)
    if not spec:
        raise ValueError(f"Unknown Piper voice '{voice_id}'.")
    key = f"piper:{voice_id}"
    if _is_job_running(key):
        return {"started": False, "status": "already_running", "key": key}

    cancel_ev = _new_cancel_event(key)
    est_total = int(float(spec["size_mb"]) * 1048576)

    def _worker() -> None:
        pdir = piper_dir()
        json_dest = pdir / f"{voice_id}.onnx.json"
        onnx_dest = pdir / f"{voice_id}.onnx"
        part = onnx_dest.with_suffix(".onnx.part")
        try:
            if not json_dest.exists():
                _set_job(key, status="running", progress_pct=1.0, bytes_total=est_total, message=f"Fetching {spec['name']} config…")
                _download_file_resumable(spec["json_url"], json_dest, lambda _d, _t, _s: None, cancel_event=cancel_ev)

            existing = part.stat().st_size if part.exists() else 0
            start_pct = min(98.0, (existing / max(1, est_total)) * 100.0)
            _set_job(
                key,
                status="running",
                progress_pct=max(2.0, start_pct),
                bytes_done=existing,
                bytes_total=est_total,
                message=(
                    f"Resuming {spec['name']} from {round(existing / 1048576, 1)} MB…"
                    if existing > 0
                    else f"Downloading {spec['name']} ({spec['size_mb']} MB)…"
                ),
            )

            def _prog(d: int, t: int, spd: float) -> None:
                tot = max(t, est_total, d, 1)
                pct = min(99.0, (d / tot) * 100.0)
                spd_txt = f" · {spd:.1f} MB/s" if spd >= 0.05 else ""
                _set_job(
                    key,
                    status="running",
                    progress_pct=pct,
                    bytes_done=d,
                    bytes_total=tot,
                    speed_mbps=spd,
                    message=f"{round(d / 1048576, 1)} / {round(tot / 1048576, 1)} MB{spd_txt}",
                )

            _download_file_resumable(
                spec["onnx_url"],
                onnx_dest,
                _prog,
                cancel_event=cancel_ev,
                fallback_total=est_total,
            )
            _set_job(
                key,
                status="done",
                progress_pct=100.0,
                bytes_done=onnx_dest.stat().st_size,
                bytes_total=onnx_dest.stat().st_size,
                message=f"{spec['name']} ready offline.",
            )
        except _DownloadPaused:
            cur = part.stat().st_size if part.exists() else 0
            pct = min(99.0, (cur / max(1, est_total)) * 100.0)
            _set_job(
                key,
                status="paused",
                progress_pct=pct,
                bytes_done=cur,
                bytes_total=est_total,
                message=f"Paused at {round(cur / 1048576, 1)} / {spec['size_mb']} MB — click Resume.",
            )
        except Exception as exc:
            cur = part.stat().st_size if part.exists() else 0
            pct = min(99.0, (cur / max(1, est_total)) * 100.0)
            _set_job(
                key,
                status="error",
                progress_pct=pct,
                bytes_done=cur,
                bytes_total=est_total,
                message="Download interrupted — click Resume to continue.",
                error=str(exc)[:180],
            )

    _set_job(key, status="running", progress_pct=1.0, bytes_total=est_total, message="Starting download…")
    threading.Thread(target=_worker, daemon=True).start()
    return {"started": True, "key": key}


def start_download_whisper_job() -> dict[str, Any]:
    key = "whisper:base"
    if _is_job_running(key):
        return {"started": False, "status": "already_running", "key": key}

    cancel_ev = _new_cancel_event(key)

    def _worker() -> None:
        wdir = whisper_base_dir()
        model_part = wdir / "model.bin.part"
        try:
            for fname, url in _WHISPER_BASE_FILES:
                dest = wdir / fname
                if dest.exists() and dest.stat().st_size > 0:
                    continue
                if fname != "model.bin":
                    _set_job(key, status="running", progress_pct=1.0, bytes_total=_WHISPER_BASE_EST_BYTES, message=f"Downloading {fname}…")
                    _download_file_resumable(url, dest, lambda _d, _t, _s: None, cancel_event=cancel_ev)
                    continue

                existing = model_part.stat().st_size if model_part.exists() else 0
                start_pct = min(98.0, (existing / _WHISPER_BASE_EST_BYTES) * 100.0)
                _set_job(
                    key,
                    status="running",
                    progress_pct=max(2.0, start_pct),
                    bytes_done=existing,
                    bytes_total=_WHISPER_BASE_EST_BYTES,
                    message=(
                        f"Resuming Whisper base from {round(existing / 1048576, 1)} MB…"
                        if existing > 0
                        else "Downloading Whisper base (~141 MB)…"
                    ),
                )

                def _prog(d: int, t: int, spd: float) -> None:
                    tot = max(t, _WHISPER_BASE_EST_BYTES, d, 1)
                    pct = min(99.0, (d / tot) * 100.0)
                    spd_txt = f" · {spd:.1f} MB/s" if spd >= 0.05 else ""
                    _set_job(
                        key,
                        status="running",
                        progress_pct=pct,
                        bytes_done=d,
                        bytes_total=tot,
                        speed_mbps=spd,
                        message=f"{round(d / 1048576, 1)} / {round(tot / 1048576, 1)} MB{spd_txt}",
                    )

                _download_file_resumable(
                    url,
                    dest,
                    _prog,
                    cancel_event=cancel_ev,
                    fallback_total=_WHISPER_BASE_EST_BYTES,
                )

            final_sz = (wdir / "model.bin").stat().st_size if (wdir / "model.bin").exists() else _WHISPER_BASE_EST_BYTES
            _set_job(
                key,
                status="done",
                progress_pct=100.0,
                bytes_done=final_sz,
                bytes_total=final_sz,
                message="Offline speech recognition ready.",
            )
        except _DownloadPaused:
            cur = model_part.stat().st_size if model_part.exists() else 0
            pct = min(99.0, (cur / _WHISPER_BASE_EST_BYTES) * 100.0)
            _set_job(
                key,
                status="paused",
                progress_pct=pct,
                bytes_done=cur,
                bytes_total=_WHISPER_BASE_EST_BYTES,
                message=f"Paused at {round(cur / 1048576, 1)} / 141 MB — click Resume.",
            )
        except Exception as exc:
            cur = model_part.stat().st_size if model_part.exists() else 0
            pct = min(99.0, (cur / _WHISPER_BASE_EST_BYTES) * 100.0)
            _set_job(
                key,
                status="error",
                progress_pct=pct,
                bytes_done=cur,
                bytes_total=_WHISPER_BASE_EST_BYTES,
                message="Download interrupted — click Resume to continue.",
                error=str(exc)[:180],
            )

    _set_job(key, status="running", progress_pct=1.0, bytes_total=_WHISPER_BASE_EST_BYTES, message="Preparing Whisper download…")
    threading.Thread(target=_worker, daemon=True).start()
    return {"started": True, "key": key}


def ensure_ollama_running_bg() -> bool:
    """Silently start ``ollama serve`` in the background if installed but not yet listening."""
    running, _ = _probe_ollama_models_sync()
    if running:
        return True
    exe = _find_ollama_exe()
    if not exe:
        return False
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        subprocess.Popen(
            [exe, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=flags,
        )
        return True
    except Exception:
        return False


_OLLAMA_SETUP_URL = "https://ollama.com/download/OllamaSetup.exe"
_OLLAMA_SETUP_EST_BYTES = 2_110_000_000  # ~2.0 GB Windows installer (verified HTTP 200, Range-resumable)


def _ollama_installer_path() -> Path:
    return get_settings().tmp_audio_dir / "OllamaSetup.exe"


def start_install_ollama_job(model: str = "llama3.2:3b") -> dict[str, Any]:
    key = "ollama"
    if _is_job_running(key):
        return {"started": False, "status": "already_running", "key": key}

    cancel_ev = _new_cancel_event(key)

    def _worker() -> None:
        last_bytes = 0
        last_total = 0
        stage = "runtime"
        setup_exe = _ollama_installer_path()
        setup_part = setup_exe.with_suffix(setup_exe.suffix + ".part")
        try:
            exe = _find_ollama_exe()
            running, models = _probe_ollama_models_sync()
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

            if not exe and not running:
                # Primary path: direct resumable HTTP download of OllamaSetup.exe
                # (~2.0 GB — far too large for silent winget with a 5-min timeout!).
                # Shows live GB/MB progress, real MB/s speed, and supports Pause/Resume.
                if not (setup_exe.exists() and setup_exe.stat().st_size > 100_000_000):
                    existing = setup_part.stat().st_size if setup_part.exists() else 0
                    last_bytes, last_total = existing, _OLLAMA_SETUP_EST_BYTES
                    start_pct = min(38.0, 2.0 + (existing / _OLLAMA_SETUP_EST_BYTES) * 36.0)
                    _set_job(
                        key,
                        status="running",
                        progress_pct=start_pct,
                        bytes_done=existing,
                        bytes_total=_OLLAMA_SETUP_EST_BYTES,
                        message=(
                            f"Resuming Ollama installer from {round(existing / 1073741824, 2)} GB…"
                            if existing > 0
                            else "Downloading Ollama installer (~2.0 GB, resumable)…"
                        ),
                    )

                    def _dl_prog(d: int, t: int, spd: float) -> None:
                        nonlocal last_bytes, last_total
                        tot = max(t, _OLLAMA_SETUP_EST_BYTES, d, 1)
                        last_bytes, last_total = d, tot
                        pct = 2.0 + min(36.0, (d / tot) * 36.0)
                        spd_txt = f" · {spd:.1f} MB/s" if spd >= 0.05 else ""
                        _set_job(
                            key,
                            status="running",
                            progress_pct=pct,
                            bytes_done=d,
                            bytes_total=tot,
                            speed_mbps=spd,
                            message=(
                                f"Downloading Ollama ({round(d / 1073741824, 2)} / "
                                f"{round(tot / 1073741824, 2)} GB{spd_txt})"
                            ),
                        )

                    try:
                        _download_file_resumable(
                            _OLLAMA_SETUP_URL,
                            setup_exe,
                            _dl_prog,
                            cancel_event=cancel_ev,
                            fallback_total=_OLLAMA_SETUP_EST_BYTES,
                        )
                    except _DownloadPaused:
                        raise
                    except Exception as dl_exc:
                        # Fallback to winget ONLY if direct download fails (e.g., proxy blocks GitHub CDN)
                        winget = shutil.which("winget")
                        if not winget:
                            raise RuntimeError(f"Direct download failed ({str(dl_exc)[:120]}) and winget unavailable.") from dl_exc
                        _set_job(key, status="running", progress_pct=10.0, message="Direct download failed — trying winget fallback…")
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
                            timeout=1800,
                            check=False,
                            creationflags=flags,
                        )
                        exe = _find_ollama_exe()
                        if proc.returncode != 0 and not exe:
                            raise RuntimeError((proc.stderr or proc.stdout or "winget install failed")[:180]) from dl_exc

                if cancel_ev.is_set():
                    raise _DownloadPaused()

                # Run downloaded Inno Setup installer silently (per-user, no admin UAC required)
                if not _find_ollama_exe() and setup_exe.exists():
                    _set_job(key, status="running", progress_pct=39.0, message="Installing Ollama runtime (takes ~20–40s)…")
                    proc = subprocess.run(
                        [str(setup_exe), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"],
                        capture_output=True,
                        text=True,
                        timeout=300,
                        check=False,
                        creationflags=flags,
                    )
                    exe = _find_ollama_exe()
                    if proc.returncode != 0 and not exe:
                        raise RuntimeError((proc.stderr or proc.stdout or f"Ollama installer exited with code {proc.returncode}")[:180])
                    # Clean up the 2 GB installer once installed
                    setup_exe.unlink(missing_ok=True)
                else:
                    exe = _find_ollama_exe()

            if cancel_ev.is_set():
                raise _DownloadPaused()

            running, models = _probe_ollama_models_sync()
            if not running and exe:
                _set_job(key, status="running", progress_pct=42.0, message="Starting local Ollama service…")
                subprocess.Popen(
                    [exe, "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    creationflags=flags,
                )
                for _ in range(30):
                    if cancel_ev.is_set():
                        raise _DownloadPaused()
                    time.sleep(0.5)
                    running, models = _probe_ollama_models_sync()
                    if running:
                        break
            if not running:
                raise RuntimeError("Ollama did not start on localhost:11434.")

            if any(m.startswith(model) for m in models):
                _set_job(key, status="done", progress_pct=100.0, message=f"Ollama + {model} already ready offline!")
                return

            stage = "model"
            last_bytes, last_total = 0, 0
            _set_job(key, status="running", progress_pct=44.0, message=f"Pulling {model} (resumes automatically if interrupted)…")
            t_start = time.monotonic()
            base_bytes: int | None = None
            with httpx.stream(
                "POST",
                "http://127.0.0.1:11434/api/pull",
                json={"name": model, "stream": True},
                timeout=httpx.Timeout(30.0, read=600.0),
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if cancel_ev.is_set():
                        raise _DownloadPaused()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("error"):
                        raise RuntimeError(str(chunk["error"])[:180])
                    total = int(chunk.get("total") or 0)
                    completed = int(chunk.get("completed") or 0)
                    status_txt = str(chunk.get("status") or "Downloading model…")
                    if total > 0:
                        if base_bytes is None:
                            base_bytes = completed
                        last_bytes, last_total = completed, total
                        elapsed = max(0.2, time.monotonic() - t_start)
                        speed = max(0.0, ((completed - base_bytes) / 1048576.0) / elapsed)
                        pct = 44.0 + (completed / total) * 55.0
                        spd_txt = f" · {speed:.1f} MB/s" if speed >= 0.05 else ""
                        _set_job(
                            key,
                            status="running",
                            progress_pct=pct,
                            bytes_done=completed,
                            bytes_total=total,
                            speed_mbps=speed,
                            message=f"{status_txt} ({round(completed / 1073741824, 2)} / {round(total / 1073741824, 2)} GB{spd_txt})",
                        )
                    else:
                        _set_job(key, status="running", progress_pct=max(44.0, _jobs[key].progress_pct if key in _jobs else 44.0), message=status_txt)

            _set_job(key, status="done", progress_pct=100.0, bytes_done=last_total, bytes_total=last_total, message=f"Local AI ready offline ({model}).")
        except _DownloadPaused:
            if stage == "runtime":
                cur = setup_part.stat().st_size if setup_part.exists() else last_bytes
                pct = 2.0 + min(36.0, (cur / _OLLAMA_SETUP_EST_BYTES) * 36.0)
                _set_job(
                    key,
                    status="paused",
                    progress_pct=pct,
                    bytes_done=cur,
                    bytes_total=_OLLAMA_SETUP_EST_BYTES,
                    message=f"Paused at {round(cur / 1073741824, 2)} / 1.96 GB — click Resume to continue.",
                )
            else:
                pct = (44.0 + (last_bytes / last_total) * 55.0) if last_total > 0 else 44.0
                _set_job(
                    key,
                    status="paused",
                    progress_pct=pct,
                    bytes_done=last_bytes,
                    bytes_total=last_total,
                    message="Paused — Ollama resumes model download automatically on Resume.",
                )
        except Exception as exc:
            cur = setup_part.stat().st_size if (stage == "runtime" and setup_part.exists()) else last_bytes
            tot = _OLLAMA_SETUP_EST_BYTES if stage == "runtime" else last_total
            pct = (2.0 + min(36.0, (cur / tot) * 36.0)) if (stage == "runtime" and tot > 0 and cur > 0) else 0.0
            _set_job(
                key,
                status="error",
                progress_pct=pct,
                bytes_done=cur,
                bytes_total=tot,
                message="Ollama setup interrupted — click Resume/Retry to continue.",
                error=str(exc)[:180],
            )

    _set_job(key, status="running", progress_pct=2.0, message="Checking local AI status…")
    threading.Thread(target=_worker, daemon=True).start()
    return {"started": True, "key": key, "model": model}
