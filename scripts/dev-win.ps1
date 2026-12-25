<#
.SYNOPSIS
    Starts FastAPI backend (--reload) and Next.js dev server (HMR) side by side
    for rapid live debugging and UI/UX review.

.EXAMPLE
    .\scripts\dev-win.ps1
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendPy = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
$FrontendDir = Join-Path $RepoRoot "frontend"

if (-not (Test-Path $BackendPy)) {
    Write-Error "Isolated venv not found. Run .\scripts\setup-env.ps1 -Profile full first."
    exit 1
}

Write-Host "Starting FastAPI sidecar (http://127.0.0.1:8000) with --reload ..." -ForegroundColor Cyan
$backendProc = Start-Process -FilePath $BackendPy `
    -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" `
    -WorkingDirectory $RepoRoot `
    -PassThru `
    -NoNewWindow

Write-Host "Starting Next.js dev server (http://localhost:3000) with HMR ..." -ForegroundColor Cyan
$frontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev" `
    -WorkingDirectory $FrontendDir `
    -PassThru `
    -NoNewWindow

Write-Host "`nDev servers running:" -ForegroundColor Green
Write-Host "  Dashboard : http://localhost:3000"
Write-Host "  Island    : http://localhost:3000/island"
Write-Host "  Settings  : http://localhost:3000/settings"
Write-Host "  API Docs  : http://127.0.0.1:8000/docs"
Write-Host "`nPress Ctrl+C to stop both servers cleanly." -ForegroundColor Yellow

try {
    while (-not $backendProc.HasExited -and -not $frontendProc.HasExited) {
        Start-Sleep -Milliseconds 500
    }
} finally {
    foreach ($proc in @($backendProc, $frontendProc)) {
        if ($proc -and -not $proc.HasExited) {
            taskkill /PID $proc.Id /T /F | Out-Null
        }
    }
    Write-Host "Both dev servers stopped cleanly." -ForegroundColor Green
}
