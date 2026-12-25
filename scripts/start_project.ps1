<#
.SYNOPSIS
    Starts backend Big Data services, verifies HBase connectivity, and launches the Streamlit dashboard.
#>

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

# 1. Start HDFS + HBase services
& (Join-Path $PSScriptRoot "start_services.ps1")

# 2. Verify Python venv (and check if project folder was moved)
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$PyVenvCfg = Join-Path $VenvDir "pyvenv.cfg"
if (-not (Test-Path $VenvPython)) {
    throw "Python virtual environment not found. Run: powershell -ExecutionPolicy Bypass -File .\scripts\setup_environment.ps1"
}
if ((Test-Path $PyVenvCfg) -and ((Get-Content $PyVenvCfg -Raw) -notlike "*$VenvDir*")) {
    Write-Warning "This project folder appears to have been moved since .venv was created."
    Write-Host "Rebuilding .venv cleanly at $VenvDir ..." -ForegroundColor Yellow
    & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "setup_environment.ps1")
}

# 3. Verify live HBase connection before opening Streamlit (retry briefly on cold HMaster init)
Write-Host "Verifying Python -> HBase Thrift connectivity..." -ForegroundColor Cyan
& $VenvPython -c "import time; from src.database.hbase_client import HBaseClient; c = HBaseClient(); s = {}; [((s := c.check_connection()), s['connected'] or time.sleep(5)) for _ in range(4) if not s.get('connected')]; print(s); assert s.get('connected'), s.get('error')"

# 4. Launch Streamlit
$Port = if ($env:STREAMLIT_PORT) { $env:STREAMLIT_PORT } else { "8501" }
Write-Host "Launching Streamlit dashboard at http://localhost:$Port ..." -ForegroundColor Green
& $VenvPython -m streamlit run (Join-Path $ProjectRoot "app.py") --server.port $Port
