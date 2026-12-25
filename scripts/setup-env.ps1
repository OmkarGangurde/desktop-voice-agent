<#
.SYNOPSIS
    Creates a clean, isolated Python 3.12/3.13 virtual environment for the backend
    without modifying global Python, PATH, or system packages.

.PARAMETER Profile
    'core' (default, lean Slice A/C deps) or 'full' (includes CPU-safe audio & PyInstaller).

.EXAMPLE
    .\scripts\setup-env.ps1
    .\scripts\setup-env.ps1 -Profile full
#>
param(
    [ValidateSet("core", "full")]
    [string]$Profile = "core"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$VenvDir = Join-Path $BackendDir ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

function Find-SupportedPython {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "$env:ProgramFiles\Python313\python.exe"
    )
    foreach ($exe in $candidates) {
        if (Test-Path $exe) {
            return $exe
        }
    }

    # Try Windows Python launcher (`py -3.12` / `py -3.13`) without touching PATH
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        foreach ($ver in @("-3.12", "-3.13")) {
            try {
                $resolved = & py $ver -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $resolved -and (Test-Path $resolved.Trim())) {
                    return $resolved.Trim()
                }
            } catch {}
        }
    }

    return $null
}

$BasePython = Find-SupportedPython
if (-not $BasePython) {
    Write-Error "Python 3.12 or 3.13 not found. Install side-by-side without touching PATH:`n  winget install --id Python.Python.3.12 --exact --scope user --override `"/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0`""
    exit 1
}

$PyVer = & $BasePython -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"
Write-Host "Using isolated base interpreter: $BasePython (Python $PyVer)" -ForegroundColor Cyan

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating clean virtual environment at $VenvDir ..." -ForegroundColor Cyan
    & $BasePython -m venv --clear $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to create venv." }
} else {
    Write-Host "Existing virtual environment found at $VenvDir" -ForegroundColor Yellow
}

Write-Host "Upgrading pip inside venv only..." -ForegroundColor Cyan
& $VenvPython -m pip install --upgrade pip --disable-pip-version-check --quiet
if ($LASTEXITCODE -ne 0) { throw "Failed to upgrade pip." }

$ReqFile = if ($Profile -eq "full") {
    Join-Path $BackendDir "requirements.txt"
} else {
    Join-Path $BackendDir "requirements-core.txt"
}

Write-Host "Installing '$Profile' dependencies from $ReqFile ..." -ForegroundColor Cyan
& $VenvPython -m pip install -r $ReqFile --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

Write-Host "`nDone! Environment is fully isolated:" -ForegroundColor Green
Write-Host "  Venv Python : $VenvPython"
Write-Host "  Activate    : .\backend\.venv\Scripts\Activate.ps1"
Write-Host "  Hardware    : .\backend\.venv\Scripts\python.exe -m backend.system.hardware"
