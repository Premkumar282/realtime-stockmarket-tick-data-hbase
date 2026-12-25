<#
.SYNOPSIS
    Sets up the local Windows development environment for the Stock Market Tick project.
.DESCRIPTION
    1. Ensures .env exists (copied from .env.example if needed).
    2. Verifies Java 8 installation.
    3. Creates a Python virtual environment (.venv) and installs requirements.txt.
#>

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "=== Project Root: $ProjectRoot ===" -ForegroundColor Cyan

# 1. Create .env if missing
$EnvPath = Join-Path $ProjectRoot ".env"
$ExampleEnvPath = Join-Path $ProjectRoot ".env.example"
if (-not (Test-Path $EnvPath)) {
    Copy-Item $ExampleEnvPath $EnvPath
    Write-Host "Created .env from .env.example. Review paths in .env if needed." -ForegroundColor Yellow
} else {
    Write-Host ".env already exists." -ForegroundColor Green
}

# 2. Check Java 8
$Java8Path = "C:\Java\jdk1.8.0_501"
if (Test-Path (Join-Path $Java8Path "bin\java.exe")) {
    Write-Host "Verified Java 8 at: $Java8Path" -ForegroundColor Green
} else {
    Write-Warning "Java 8 was not found at $Java8Path. Please set JAVA_HOME in .env."
}

# 3. Locate Python 3.11 (preferred) or default python
$PythonExe = "C:\Program Files\Python311\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $PythonCmd) {
        throw "Python was not found. Please install Python 3.11+ and re-run."
    }
    $PythonExe = $PythonCmd.Source
}
Write-Host "Using Python: $PythonExe" -ForegroundColor Cyan

# 4. Create .venv if missing, or recreate automatically if the project folder was moved
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$PyVenvCfg = Join-Path $VenvDir "pyvenv.cfg"
$NeedsRecreate = $false
if (Test-Path $PyVenvCfg) {
    $cfgText = Get-Content $PyVenvCfg -Raw
    if ($cfgText -notlike "*$VenvDir*") {
        Write-Host "Detected moved project folder (pyvenv.cfg points to an old path). Recreating .venv..." -ForegroundColor Yellow
        Remove-Item -Recurse -Force $VenvDir
        $NeedsRecreate = $true
    }
}

if (-not (Test-Path $VenvPython) -or $NeedsRecreate) {
    Write-Host "Creating virtual environment at $VenvDir ..." -ForegroundColor Cyan
    & $PythonExe -m venv $VenvDir
} else {
    Write-Host "Virtual environment already exists at $VenvDir." -ForegroundColor Green
}

# 5. Install Python dependencies
Write-Host "Installing dependencies from requirements.txt ..." -ForegroundColor Cyan
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $ProjectRoot "requirements.txt")

Write-Host "=== Setup complete! Next: run .\scripts\start_services.ps1 ===" -ForegroundColor Green
