"""Windows OS automation tools with safe allowlists and destructive guards.

All tools are registered into ``ToolRegistry`` with Pydantic schemas and strict
risk tiers:
- ``apps`` / ``volume_media`` default to ``auto``.
- ``powershell`` / ``kill_process`` / ``system_power`` are permanently marked
  ``destructive=True`` so they ALWAYS require Dynamic Island Approve / Cancel.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Any, Literal

import psutil
from pydantic import BaseModel, Field

from backend.tools.registry import ToolDefinition, ToolRegistry

# Safe, portable app launch table (no hardcoded C:\Users\<name>\... paths)
APP_LAUNCHERS: dict[str, list[str] | str] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "terminal": ["wt.exe"],
    "powershell": ["powershell.exe"],
    "cmd": ["cmd.exe"],
    "vscode": ["code"],
    "vs code": ["code"],
    "code": ["code"],
    "chrome": ["chrome.exe"],
    "edge": ["msedge.exe"],
    "settings": "ms-settings:",
    "task manager": ["taskmgr.exe"],
    "spotify": "spotify:",
}

PROTECTED_PROCESSES = frozenset(
    {
        "system",
        "registry",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "services.exe",
        "lsass.exe",
        "svchost.exe",
        "winlogon.exe",
        "explorer.exe",
        "dwm.exe",
    }
)


class OpenAppArgs(BaseModel):
    app_name: str = Field(..., min_length=1, max_length=64, description="Friendly app name, e.g. 'VS Code', 'Chrome', 'Notepad'")


class SetVolumeArgs(BaseModel):
    level_percent: int = Field(..., ge=0, le=100, description="Master speaker volume 0-100")


class AdjustVolumeArgs(BaseModel):
    delta_percent: int = Field(..., ge=-100, le=100, description="Change volume by delta %, e.g. +10 or -10")


class SetMuteArgs(BaseModel):
    muted: bool


class PowerShellArgs(BaseModel):
    command: str = Field(..., min_length=1, max_length=2000, description="PowerShell command to execute")


class KillProcessArgs(BaseModel):
    name: str = Field(..., min_length=1, max_length=128, description="Process image name (e.g., notepad.exe)")


class SystemPowerArgs(BaseModel):
    action: Literal["lock", "sleep", "restart", "shutdown"]


class EmptyArgs(BaseModel):
    pass


def _open_app(args: OpenAppArgs) -> dict[str, Any]:
    key = args.app_name.strip().lower()
    target = APP_LAUNCHERS.get(key)
    if target is None:
        raise ValueError(
            f"App '{args.app_name}' is not in the safe allowlist. Allowed: {', '.join(sorted(APP_LAUNCHERS))}"
        )

    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    if isinstance(target, str):
        os.startfile(target)  # type: ignore[attr-defined]
        return {"launched": key, "uri": target}

    exe = shutil.which(target[0])
    if exe is None and target[0] == "wt.exe":
        exe = shutil.which("powershell.exe")
    if exe is None and sys.platform == "win32" and key == "chrome":
        for candidate in (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ):
            if os.path.exists(candidate):
                exe = candidate
                break
    if exe is None:
        raise FileNotFoundError(f"Could not find executable for '{args.app_name}' on this laptop.")

    subprocess.Popen([exe, *target[1:]], creationflags=creationflags)
    return {"launched": key, "executable": os.path.basename(exe)}


def _get_volume_interface() -> Any:
    import comtypes
    from ctypes import POINTER, cast
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    comtypes.CoInitialize()
    devices = AudioUtilities.GetSpeakers()
    # Compatible with both older and newer pycaw APIs
    if hasattr(devices, "EndpointVolume"):
        return devices.EndpointVolume
    interface = devices.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def _set_volume(args: SetVolumeArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Volume control is Windows-only.")
    vol = _get_volume_interface()
    vol.SetMasterVolumeLevelScalar(args.level_percent / 100.0, None)
    return {"volume_percent": args.level_percent}


def _get_volume(_args: EmptyArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Volume control is Windows-only.")
    vol = _get_volume_interface()
    pct = int(round(float(vol.GetMasterVolumeLevelScalar()) * 100.0))
    return {"volume_percent": pct, "muted": bool(vol.GetMute())}


def _adjust_volume(args: AdjustVolumeArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Volume control is Windows-only.")
    vol = _get_volume_interface()
    cur = int(round(float(vol.GetMasterVolumeLevelScalar()) * 100.0))
    new_pct = max(0, min(100, cur + int(args.delta_percent)))
    if new_pct > 0 and vol.GetMute():
        vol.SetMute(0, None)
    vol.SetMasterVolumeLevelScalar(new_pct / 100.0, None)
    return {"previous_percent": cur, "volume_percent": new_pct, "delta_percent": args.delta_percent}


def _set_mute(args: SetMuteArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("Mute control is Windows-only.")
    vol = _get_volume_interface()
    vol.SetMute(1 if args.muted else 0, None)
    pct = int(round(float(vol.GetMasterVolumeLevelScalar()) * 100.0))
    return {"muted": args.muted, "volume_percent": pct}


def get_system_audio_state() -> dict[str, Any]:
    """Return live master speaker volume and mute flag."""
    if sys.platform != "win32":
        return {"volume_percent": 100, "muted": False}
    try:
        vol = _get_volume_interface()
        return {
            "volume_percent": int(round(float(vol.GetMasterVolumeLevelScalar()) * 100.0)),
            "muted": bool(vol.GetMute()),
        }
    except Exception:
        return {"volume_percent": 100, "muted": False}


def _match_audio_process(proc_name: str, app_name: str) -> bool:
    p = (proc_name or "").lower()
    want = (app_name or "").strip().lower()
    if not want:
        return False
    aliases: dict[str, tuple[str, ...]] = {
        "vlc": ("vlc",),
        "spotify": ("spotify",),
        "chrome": ("chrome",),
        "youtube": ("chrome", "msedge", "brave", "firefox"),
        "edge": ("msedge", "edge"),
        "firefox": ("firefox",),
        "brave": ("brave",),
        "media player": ("microsoft.media.player", "mediaplayer", "wmplayer"),
    }
    needles = aliases.get(want, (want,))
    return any(n in p for n in needles)


def get_app_audio_states() -> dict[str, dict[str, Any]]:
    """Return per-app Windows mixer volume & mute state via pycaw."""
    if sys.platform != "win32":
        return {}
    out: dict[str, dict[str, Any]] = {}
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        for sess in AudioUtilities.GetAllSessions():
            proc = getattr(sess, "Process", None)
            if not proc:
                continue
            stem = proc.name().lower().removesuffix(".exe")
            sv = sess.SimpleAudioVolume
            out[stem] = {
                "volume_percent": int(round(float(sv.GetMasterVolume()) * 100.0)),
                "muted": bool(sv.GetMute()),
            }
    except Exception:
        pass
    return out


def set_app_mute(app_name: str, muted: bool | None = None) -> dict[str, Any]:
    """Mute, unmute, or toggle a specific Windows app session in background via pycaw."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows only"}
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        matched = []
        for sess in AudioUtilities.GetAllSessions():
            proc = getattr(sess, "Process", None)
            if not proc:
                continue
            if _match_audio_process(proc.name(), app_name):
                matched.append((proc.name(), sess.SimpleAudioVolume))
        if not matched:
            return {"ok": False, "error": f"No active audio mixer session for {app_name}"}
        # Use first matching session's state when toggling
        cur_muted = bool(matched[0][1].GetMute())
        target_muted = (not cur_muted) if muted is None else bool(muted)
        final_vol = 0
        for _name, sv in matched:
            sv.SetMute(1 if target_muted else 0, None)
            vol_pct = int(round(float(sv.GetMasterVolume()) * 100.0))
            if not target_muted and vol_pct < 5:
                sv.SetMasterVolume(0.8, None)
                vol_pct = 80
            final_vol = vol_pct
        return {
            "ok": True,
            "method": "pycaw",
            "app": app_name,
            "muted": target_muted,
            "volume_percent": final_vol,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:140]}


def set_app_volume(app_name: str, level_percent: int) -> dict[str, Any]:
    """Set a specific Windows app session volume (0-100%) in background via pycaw."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Windows only"}
    clamped = max(0, min(100, int(level_percent)))
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        matched = 0
        for sess in AudioUtilities.GetAllSessions():
            proc = getattr(sess, "Process", None)
            if not proc:
                continue
            if _match_audio_process(proc.name(), app_name):
                sv = sess.SimpleAudioVolume
                sv.SetMasterVolume(clamped / 100.0, None)
                if clamped > 0 and sv.GetMute():
                    sv.SetMute(0, None)
                matched += 1
        if not matched:
            return {"ok": False, "error": f"No active audio mixer session for {app_name}"}
        return {"ok": True, "method": "pycaw", "app": app_name, "volume_percent": clamped, "muted": clamped == 0}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:140]}


def _get_system_status(_args: EmptyArgs) -> dict[str, Any]:
    vm = psutil.virtual_memory()
    battery = psutil.sensors_battery()
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "ram_used_percent": vm.percent,
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "battery_percent": round(battery.percent, 0) if battery else None,
        "battery_plugged": bool(battery.power_plugged) if battery else None,
    }


def _run_powershell(args: PowerShellArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("PowerShell tool is Windows-only.")
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", args.command],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout[:4000],
        "stderr": proc.stderr[:2000],
    }


def _kill_process(args: KillProcessArgs) -> dict[str, Any]:
    needle = args.name.strip().lower()
    if needle in PROTECTED_PROCESSES:
        raise PermissionError(f"Refusing to terminate protected Windows process '{args.name}'.")
    my_pid = os.getpid()
    killed: list[int] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            pid = int(proc.info["pid"])
            if pid == my_pid:
                continue
            if pname == needle or pname == f"{needle}.exe":
                proc.terminate()
                killed.append(pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return {"process": args.name, "terminated_pids": killed}


def _system_power(args: SystemPowerArgs) -> dict[str, Any]:
    if sys.platform != "win32":
        raise RuntimeError("System power actions are Windows-only.")
    if args.action == "lock":
        import ctypes

        ctypes.windll.user32.LockWorkStation()
    elif args.action == "sleep":
        subprocess.run(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    elif args.action == "restart":
        subprocess.run(["shutdown", "/r", "/t", "5"], check=False, creationflags=subprocess.CREATE_NO_WINDOW)
    elif args.action == "shutdown":
        subprocess.run(["shutdown", "/s", "/t", "5"], check=False, creationflags=subprocess.CREATE_NO_WINDOW)
    return {"action": args.action, "status": "scheduled"}


def register_windows_tools(registry: ToolRegistry) -> None:
    """Register all standard Windows OS tools into the provided registry."""
    registry.register(
        ToolDefinition(
            name="open_app",
            category="apps",
            description="Open a common Windows app from the safe allowlist.",
            args_schema=OpenAppArgs,
            handler=_open_app,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="set_volume",
            category="volume_media",
            description="Set Windows master speaker volume (0-100%).",
            args_schema=SetVolumeArgs,
            handler=_set_volume,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="adjust_volume",
            category="volume_media",
            description="Increase or decrease Windows master volume by a relative percentage (e.g. +10 or -10).",
            args_schema=AdjustVolumeArgs,
            handler=_adjust_volume,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="get_volume",
            category="volume_media",
            description="Read current Windows master volume percentage and mute state.",
            args_schema=EmptyArgs,
            handler=_get_volume,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="set_mute",
            category="volume_media",
            description="Mute or unmute Windows master audio.",
            args_schema=SetMuteArgs,
            handler=_set_mute,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="get_system_status",
            category="apps",
            description="Return CPU, RAM, and battery status.",
            args_schema=EmptyArgs,
            handler=_get_system_status,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="run_powershell",
            category="powershell",
            description="Execute a PowerShell command (always asks user approval).",
            args_schema=PowerShellArgs,
            handler=_run_powershell,
            default_risk="ask",
            destructive=True,
        )
    )
    registry.register(
        ToolDefinition(
            name="kill_process",
            category="powershell",
            description="Terminate a running non-critical process by name (always asks approval).",
            args_schema=KillProcessArgs,
            handler=_kill_process,
            default_risk="ask",
            destructive=True,
        )
    )
    registry.register(
        ToolDefinition(
            name="system_power",
            category="system_power",
            description="Lock, sleep, restart, or shut down Windows (always asks approval).",
            args_schema=SystemPowerArgs,
            handler=_system_power,
            default_risk="ask",
            destructive=True,
        )
    )
