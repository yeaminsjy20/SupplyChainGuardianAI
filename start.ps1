# Windows PowerShell launcher for SupplyChain Guardian AI (FastAPI on :8000 + Vite on :5173)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$PyExe = if (Test-Path "$Root\backend\.venv\Scripts\python.exe") { "$Root\backend\.venv\Scripts\python.exe" } else { "python" }
$env:DEMO_MODE = "true"
$env:VITE_API_BASE_URL = "http://localhost:8000/api/v1"

Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..."
$ApiProc = Start-Process -FilePath $PyExe -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" -WorkingDirectory "$Root\backend" -PassThru

try {
    Write-Host "Starting Vite frontend on http://localhost:5173 ..."
    npm run dev -- --host localhost --port 5173
} finally {
    if ($ApiProc -and -not $ApiProc.HasExited) {
        Stop-Process -Id $ApiProc.Id -Force -ErrorAction SilentlyContinue
    }
}
