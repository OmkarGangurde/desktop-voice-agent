<#
.SYNOPSIS
    Builds the CPU-only PyInstaller --onedir sidecar bundle for distribution.
    Verifies zero PyTorch or CUDA DLLs leaked into the output folder.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPy = Join-Path $BackendDir ".venv\Scripts\python.exe"
$DistDir = Join-Path $BackendDir "dist\voice-agent-backend"
$BuildDir = Join-Path $BackendDir "build"
$ModelsDir = Join-Path $BackendDir "models"

if (-not (Test-Path $VenvPy)) {
    Write-Error "backend\.venv not found. Run .\scripts\setup-env.ps1 -Profile full first."
    exit 1
}

Write-Host "Building PyInstaller --onedir sidecar ..." -ForegroundColor Cyan
Push-Location $RepoRoot
try {
    & $VenvPy -m PyInstaller `
        --noconfirm `
        --clean `
        --onedir `
        --noconsole `
        --name voice-agent-backend `
        --distpath (Join-Path $BackendDir "dist") `
        --workpath $BuildDir `
        --specpath $BuildDir `
        --exclude-module torch `
        --exclude-module torchaudio `
        --exclude-module torchvision `
        --exclude-module tensorflow `
        --exclude-module matplotlib `
        --exclude-module tkinter `
        --exclude-module pytest `
        --collect-data pysilero_vad `
        --collect-data openwakeword `
        --collect-data piper_tts `
        --add-data "$ModelsDir;backend/models" `
        --hidden-import keyring.backends.Windows `
        --hidden-import uvicorn.logging `
        --hidden-import uvicorn.protocols.http.httptools_impl `
        --hidden-import uvicorn.protocols.websockets.websockets_impl `
        --hidden-import ddgs `
        --hidden-import primp `
        --hidden-import lxml `
        --hidden-import bs4 `
        --hidden-import soupsieve `
        --hidden-import screen_brightness_control `
        --hidden-import pyperclip `
        --hidden-import win32clipboard `
        --hidden-import win32con `
        --hidden-import wmi `
        --hidden-import pycaw `
        --hidden-import pycaw.pycaw `
        --hidden-import comtypes `
        --hidden-import piper `
        --hidden-import piper_tts `
        --hidden-import winrt.windows.media.control `
        --hidden-import backend.system.media_session `
        --hidden-import backend.system.browser_bridge `
        --hidden-import backend.system.bootstrap `
        --hidden-import backend.system.phone_link `
        --hidden-import backend.system.phone_watcher `
        --hidden-import backend.system.whatsapp `
        --hidden-import backend.audio.chime `
        --hidden-import backend.audio.wakeword `
        --hidden-import backend.audio.voice_match `
        --hidden-import backend.memory.analytics `
        --hidden-import backend.memory.knowledge `
        --hidden-import backend.tools.desktop_agent `
        --hidden-import backend.tools.windows_os `
        --hidden-import backend.tools.fast_intent `
        (Join-Path $BackendDir "sidecar_entry.py")

    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
} finally {
    Pop-Location
}

Write-Host "Auditing bundle for forbidden CUDA / PyTorch DLLs ..." -ForegroundColor Cyan
$forbidden = Get-ChildItem -Recurse $DistDir -File | Where-Object {
    $_.Name -match "^(cublas|cudnn|cudart|cufft|curand|cusolver|cusparse|torch_cuda|nvcuda)"
}
if ($forbidden) {
    Write-Error "Forbidden GPU DLLs found in bundle:`n$($forbidden.FullName -join "`n")"
    exit 1
}

$espeakPhontab = Join-Path $DistDir "_internal\piper_tts\espeak-ng-data\phontab"
if (-not (Test-Path $espeakPhontab)) {
    Write-Error "Missing Piper espeak-ng-data\phontab at $espeakPhontab — offline TTS would crash!"
    exit 1
}

$sizeMb = [math]::Round((Get-ChildItem -Recurse $DistDir -File | Measure-Object Length -Sum).Sum / 1MB, 1)
Write-Host "SUCCESS: CPU-only sidecar built cleanly at $DistDir ($sizeMb MB)" -ForegroundColor Green
