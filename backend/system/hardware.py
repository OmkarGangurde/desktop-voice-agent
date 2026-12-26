"""Hardware, GPU VRAM, CPU thread tuning, and Ollama auto-detection.

Optimizations for low latency & multi-laptop portability:
- In-memory TTL cache prevents repeated ``nvidia-smi`` subprocess spawns and
  network probes on hot paths (<1 ms cached read).
- Async Ollama probe (``probe_ollama_async``) keeps the FastAPI event loop
  non-blocking with a tight 0.8s default timeout.
- Hybrid CPU thread heuristic caps ``ctranslate2`` / ONNX threads to avoid
  E-core straggler slowdown on Intel 12th+ Gen and modern laptops.
- Zero hardcoded user paths or microphone indices.
"""

from __future__ import annotations

import asyncio
import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Literal

from backend.config import get_settings

RoutingTier = Literal["cloud_first", "hybrid", "local_heavy"]
OLLAMA_DEFAULT_URL = "http://localhost:11434"


@dataclass(slots=True)
class GPUInfo:
    detected: bool = False
    name: str | None = None
    vram_total_mb: int = 0
    vram_free_mb: int = 0
    driver_version: str | None = None
    dedicated_gpu_preferred: bool = False


@dataclass(slots=True)
class OllamaInfo:
    url: str = OLLAMA_DEFAULT_URL
    reachable: bool = False
    models: list[str] = field(default_factory=list)
    running_model: str | None = None
    gpu_processor: str | None = None
    vram_used_mb: int | None = None
    latency_ms: float | None = None
    error: str | None = None


@dataclass(slots=True)
class HardwareProfile:
    os_name: str
    os_version: str
    architecture: str
    python_version: str
    cpu_name: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    avx2_supported: bool | None
    ram_total_gb: float
    ram_available_gb: float
    gpu: GPUInfo
    ollama: OllamaInfo
    recommended_tier: RoutingTier
    effective_tier: RoutingTier
    recommended_local_model: str | None
    recommended_stt_model: str
    recommended_stt_threads: int
    recommended_vad_silence_ms: int
    audio_pipeline: str = "cpu_int8_base_en"
    local_app_data_dir: str = ""
    detected_at_epoch: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def _get_ram_gb() -> tuple[float, float]:
    """Return (total_gb, available_gb) using psutil or Windows GlobalMemoryStatusEx."""
    try:
        import psutil

        vm = psutil.virtual_memory()
        return round(vm.total / (1024**3), 2), round(vm.available / (1024**3), 2)
    except ImportError:
        pass

    if sys.platform == "win32":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return (
                round(stat.ullTotalPhys / (1024**3), 2),
                round(stat.ullAvailPhys / (1024**3), 2),
            )
    return 0.0, 0.0


def _get_cpu_counts() -> tuple[int, int]:
    logical = os.cpu_count() or 1
    try:
        import psutil

        physical = psutil.cpu_count(logical=False) or logical
        return physical, logical
    except ImportError:
        return logical, logical


def _get_cpu_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg

            key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                return str(name).strip()
        except OSError:
            pass
    return platform.processor() or "Unknown CPU"


def _detect_avx2() -> bool | None:
    """Best-effort AVX2 check on Windows via IsProcessorFeaturePresent."""
    if sys.platform == "win32":
        try:
            # PF_AVX2_INSTRUCTIONS_AVAILABLE = 40 (Windows 10/11)
            return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
        except Exception:
            return None
    return None


def compute_optimal_stt_threads(physical_cores: int) -> int:
    """Choose a P-core-friendly thread count for CPU int8 Faster-Whisper/ONNX.

    Hybrid CPUs (e.g., i7-12700H: 6P+8E = 14 physical / 20 logical) regress in
    tail latency when every logical thread is used due to E-core stragglers.
    """
    if physical_cores <= 2:
        return max(1, physical_cores)
    if physical_cores <= 6:
        return min(4, physical_cores - 1)
    if physical_cores <= 10:
        return 4
    return 6


def _check_dedicated_gpu_pref() -> bool:
    """Return True if Mama executables have High-Performance GPU set in Windows."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        key_path = r"Software\Microsoft\DirectX\UserGpuPreferences"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            idx = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, idx)
                except OSError:
                    break
                idx += 1
                low = name.lower()
                if (
                    "voice-agent-desktop" in low
                    or "voice-agent-backend" in low
                    or ("assistant\\backend\\.venv" in low and low.endswith("python.exe"))
                ) and "gpupreference=2" in str(val).lower():
                    return True
    except OSError:
        return False
    return False


def apply_dedicated_gpu_preference() -> dict[str, object]:
    """Write ``GpuPreference=2;`` (High Performance dGPU) for Mama on Windows.

    Safe per-user HKCU write (no admin needed). Ensures WebView2/Tauri UI and
    local binaries prefer the dedicated NVIDIA GPU over Intel Iris Xe.
    """
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows-only setting.", "updated": []}

    import winreg
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    candidates = [
        root / "backend" / ".venv" / "Scripts" / "python.exe",
        root / "backend" / "dist" / "voice-agent-backend" / "voice-agent-backend.exe",
        root / "frontend" / "src-tauri" / "target" / "debug" / "voice-agent-desktop.exe",
        root / "frontend" / "src-tauri" / "target" / "release" / "voice-agent-desktop.exe",
        Path(sys.executable),
    ]
    key_path = r"Software\Microsoft\DirectX\UserGpuPreferences"
    updated: list[str] = []
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        seen: set[str] = set()
        for path in candidates:
            resolved = str(path.resolve()) if path.exists() else str(path)
            if not path.exists() or resolved.lower() in seen:
                continue
            seen.add(resolved.lower())
            winreg.SetValueEx(key, resolved, 0, winreg.REG_SZ, "GpuPreference=2;")
            updated.append(resolved)
    invalidate_hardware_cache()
    return {"ok": True, "updated": updated, "preference": "High Performance (dGPU)"}


def _detect_nvidia_gpu() -> GPUInfo:
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return GPUInfo()

    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        result = subprocess.run(
            [
                nvidia_smi,
                "--query-gpu=name,memory.total,memory.free,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            creationflags=creationflags,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return GPUInfo()

        first_line = result.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in first_line.split(",")]
        if len(parts) < 4:
            return GPUInfo()

        return GPUInfo(
            detected=True,
            name=parts[0],
            vram_total_mb=int(float(parts[1])),
            vram_free_mb=int(float(parts[2])),
            driver_version=parts[3],
            dedicated_gpu_preferred=_check_dedicated_gpu_pref(),
        )
    except Exception:
        return GPUInfo()


def _parse_ollama_ps(ps_payload: dict) -> tuple[str | None, str | None, int | None]:
    models = ps_payload.get("models") or []
    if not models:
        return None, None, None
    m = models[0]
    name = m.get("name") or m.get("model")
    size = int(m.get("size") or 0)
    size_vram = int(m.get("size_vram") or 0)
    if size > 0:
        gpu_pct = min(100, round((size_vram / size) * 100))
        cpu_pct = 100 - gpu_pct
        proc = f"{gpu_pct}% GPU" if cpu_pct == 0 else f"{gpu_pct}% GPU / {cpu_pct}% CPU"
    else:
        proc = "Unknown"
    vram_mb = round(size_vram / (1024 * 1024)) if size_vram > 0 else None
    return name, proc, vram_mb


def probe_ollama(url: str = OLLAMA_DEFAULT_URL, timeout_sec: float = 0.8) -> OllamaInfo:
    """Fast synchronous Ollama reachability probe with latency & GPU% timing."""
    base = url.rstrip("/")
    req = urllib.request.Request(f"{base}/api/tags", method="GET")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]
        running_model = gpu_proc = None
        vram_mb = None
        try:
            ps_req = urllib.request.Request(f"{base}/api/ps", method="GET")
            with urllib.request.urlopen(ps_req, timeout=0.5) as ps_resp:
                ps_payload = json.loads(ps_resp.read().decode("utf-8"))
                running_model, gpu_proc, vram_mb = _parse_ollama_ps(ps_payload)
        except Exception:
            pass
        return OllamaInfo(
            url=url,
            reachable=True,
            models=models,
            running_model=running_model,
            gpu_processor=gpu_proc,
            vram_used_mb=vram_mb,
            latency_ms=latency_ms,
        )
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return OllamaInfo(url=url, reachable=False, error=str(exc))


async def probe_ollama_async(
    url: str = OLLAMA_DEFAULT_URL,
    timeout_sec: float = 0.8,
    client: object | None = None,
) -> OllamaInfo:
    """Non-blocking Ollama probe reusing a shared httpx.AsyncClient when provided."""
    import httpx

    base = url.rstrip("/")
    t0 = time.perf_counter()
    try:
        if client is not None and isinstance(client, httpx.AsyncClient):
            resp = await client.get(f"{base}/api/tags", timeout=timeout_sec)
        else:
            async with httpx.AsyncClient(timeout=timeout_sec) as temp_client:
                resp = await temp_client.get(f"{base}/api/tags")
        resp.raise_for_status()
        payload = resp.json()
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]

        running_model = gpu_proc = None
        vram_mb = None
        try:
            if client is not None and isinstance(client, httpx.AsyncClient):
                ps_resp = await client.get(f"{base}/api/ps", timeout=0.5)
            else:
                async with httpx.AsyncClient(timeout=0.5) as temp_client:
                    ps_resp = await temp_client.get(f"{base}/api/ps")
            if ps_resp.status_code == 200:
                running_model, gpu_proc, vram_mb = _parse_ollama_ps(ps_resp.json())
        except Exception:
            pass

        return OllamaInfo(
            url=url,
            reachable=True,
            models=models,
            running_model=running_model,
            gpu_processor=gpu_proc,
            vram_used_mb=vram_mb,
            latency_ms=latency_ms,
        )
    except Exception as exc:
        return OllamaInfo(url=url, reachable=False, error=str(exc))


def classify_tier(ram_total_gb: float, gpu: GPUInfo) -> tuple[RoutingTier, str | None, str]:
    """Map laptop specs to (routing_tier, local_llm_model, stt_model)."""
    if gpu.detected and gpu.vram_total_mb >= 6000 and ram_total_gb >= 24.0:
        return "local_heavy", "phi4-mini", "small.en"
    if gpu.detected and gpu.vram_total_mb >= 4000 and ram_total_gb >= 14.0:
        return "hybrid", "qwen2.5:3b", "base.en"
    if ram_total_gb >= 12.0:
        return "hybrid", "qwen2.5:3b", "base.en"
    # Budget 8 GB office laptops: keep CPU STT crisp & ultra-light
    return "cloud_first", "llama3.2:1b", "tiny.en"


def _build_profile(ollama: OllamaInfo, ollama_url: str) -> HardwareProfile:
    settings = get_settings()
    ram_total_gb, ram_available_gb = _get_ram_gb()
    physical_cores, logical_cores = _get_cpu_counts()
    gpu = _detect_nvidia_gpu()
    recommended_tier, recommended_model, stt_model = classify_tier(ram_total_gb, gpu)
    effective_tier: RoutingTier = recommended_tier if ollama.reachable else "cloud_first"
    stt_threads = compute_optimal_stt_threads(physical_cores)
    audio_pipeline = f"cpu_int8_{stt_model.replace('.', '_')}"

    return HardwareProfile(
        os_name=platform.system(),
        os_version=platform.version(),
        architecture=platform.machine(),
        python_version=platform.python_version(),
        cpu_name=_get_cpu_name(),
        cpu_cores_physical=physical_cores,
        cpu_cores_logical=logical_cores,
        avx2_supported=_detect_avx2(),
        ram_total_gb=ram_total_gb,
        ram_available_gb=ram_available_gb,
        gpu=gpu,
        ollama=ollama,
        recommended_tier=recommended_tier,
        effective_tier=effective_tier,
        recommended_local_model=recommended_model,
        recommended_stt_model=stt_model,
        recommended_stt_threads=stt_threads,
        recommended_vad_silence_ms=420,
        audio_pipeline=audio_pipeline,
        local_app_data_dir=str(settings.data_dir),
        detected_at_epoch=time.time(),
    )


_cache_lock = threading.Lock()
_cached_profile: HardwareProfile | None = None
_cached_url: str | None = None
_cached_monotonic: float = 0.0


def invalidate_hardware_cache() -> None:
    """Force the next ``detect_hardware`` call to re-probe."""
    global _cached_profile, _cached_url, _cached_monotonic
    with _cache_lock:
        _cached_profile = None
        _cached_url = None
        _cached_monotonic = 0.0


def detect_hardware(
    ollama_url: str | None = None,
    *,
    force_refresh: bool = False,
) -> HardwareProfile:
    """Detect hardware with in-memory TTL caching for low-latency REST/routing."""
    global _cached_profile, _cached_url, _cached_monotonic
    settings = get_settings()
    target_url = (ollama_url or settings.ollama_url).rstrip("/")
    ttl = settings.hardware_cache_ttl_sec
    now = time.monotonic()

    if not force_refresh and ttl > 0:
        with _cache_lock:
            if _cached_profile is not None and _cached_url == target_url:
                # Never cache "Ollama offline" for 30s — re-probe every 3s so cold-starting
                # Ollama flips Online almost immediately in the dashboard!
                eff_ttl = ttl if _cached_profile.ollama.reachable else min(3.0, ttl)
                if (now - _cached_monotonic) < eff_ttl:
                    return _cached_profile

    ollama = probe_ollama(url=target_url, timeout_sec=settings.ollama_timeout_sec)
    profile = _build_profile(ollama, target_url)

    with _cache_lock:
        _cached_profile = profile
        _cached_url = target_url
        _cached_monotonic = time.monotonic()
    return profile


async def detect_hardware_async(
    ollama_url: str | None = None,
    *,
    force_refresh: bool = False,
    client: object | None = None,
) -> HardwareProfile:
    """Async wrapper keeping CPU/subprocess work off the asyncio event loop."""
    global _cached_profile, _cached_url, _cached_monotonic
    settings = get_settings()
    target_url = (ollama_url or settings.ollama_url).rstrip("/")
    ttl = settings.hardware_cache_ttl_sec
    now = time.monotonic()

    if not force_refresh and ttl > 0:
        with _cache_lock:
            if _cached_profile is not None and _cached_url == target_url:
                # Never cache "Ollama offline" for 30s — re-probe every 3s so cold-starting
                # Ollama flips Online almost immediately in the dashboard!
                eff_ttl = ttl if _cached_profile.ollama.reachable else min(3.0, ttl)
                if (now - _cached_monotonic) < eff_ttl:
                    return _cached_profile

    ollama_task = probe_ollama_async(
        url=target_url,
        timeout_sec=settings.ollama_timeout_sec,
        client=client,
    )
    # Run OS/GPU probe in worker thread concurrently with network probe
    cpu_ram_gpu_future = asyncio.to_thread(
        lambda: (
            _get_ram_gb(),
            _get_cpu_counts(),
            _detect_nvidia_gpu(),
        )
    )
    ollama, ((ram_total_gb, ram_available_gb), (physical_cores, logical_cores), gpu) = (
        await asyncio.gather(ollama_task, cpu_ram_gpu_future)
    )

    recommended_tier, recommended_model, stt_model = classify_tier(ram_total_gb, gpu)
    effective_tier: RoutingTier = recommended_tier if ollama.reachable else "cloud_first"
    stt_threads = compute_optimal_stt_threads(physical_cores)
    profile = HardwareProfile(
        os_name=platform.system(),
        os_version=platform.version(),
        architecture=platform.machine(),
        python_version=platform.python_version(),
        cpu_name=_get_cpu_name(),
        cpu_cores_physical=physical_cores,
        cpu_cores_logical=logical_cores,
        avx2_supported=_detect_avx2(),
        ram_total_gb=ram_total_gb,
        ram_available_gb=ram_available_gb,
        gpu=gpu,
        ollama=ollama,
        recommended_tier=recommended_tier,
        effective_tier=effective_tier,
        recommended_local_model=recommended_model,
        recommended_stt_model=stt_model,
        recommended_stt_threads=stt_threads,
        recommended_vad_silence_ms=420,
        audio_pipeline=f"cpu_int8_{stt_model.replace('.', '_')}",
        local_app_data_dir=str(settings.data_dir),
        detected_at_epoch=time.time(),
    )

    with _cache_lock:
        _cached_profile = profile
        _cached_url = target_url
        _cached_monotonic = time.monotonic()
    return profile


if __name__ == "__main__":
    print(json.dumps(detect_hardware(force_refresh=True).to_dict(), indent=2))
