# Windows PowerShell launcher for SupplyChain Guardian AI (FastAPI on :8000 + Vite on :5173)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# Auto-discover Tesseract executable on Windows
foreach ($TessDir in @("C:\Program Files\Tesseract-OCR", "C:\Program Files (x86)\Tesseract-OCR")) {
    if ((Test-Path "$TessDir\tesseract.exe") -and ($env:PATH -notlike "*$TessDir*")) {
        $env:PATH = "$TessDir;$env:PATH"
    }
}

# Use bundled local tessdata (ben + eng + osd) when present
$LocalTessdata = Join-Path $Root "backend\tessdata"
if (Test-Path "$LocalTessdata\ben.traineddata") {
    $env:TESSDATA_PREFIX = $LocalTessdata
}

$PyExe = if (Test-Path "$Root\backend\.venv\Scripts\python.exe") { "$Root\backend\.venv\Scripts\python.exe" } else { "python" }
$env:DEMO_MODE = "true"
$env:VITE_API_BASE_URL = "http://localhost:8000/api/v1"

Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$ApiProc = Start-Process -FilePath $PyExe -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" -WorkingDirectory "$Root\backend" -PassThru

# Poll /health/ready until backend is ready (up to 25 seconds)
$Ready = $null
for ($i = 0; $i -lt 25; $i++) {
    if ($ApiProc.HasExited) {
        Write-Host "ERROR: FastAPI exited prematurely with code $($ApiProc.ExitCode)." -ForegroundColor Red
        exit 1
    }
    try {
        $Ready = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health/ready" -TimeoutSec 2 -ErrorAction Stop
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}

if ($Ready) {
    $Langs = ($Ready.tesseract_languages -join ", ")
    Write-Host "=====================================================" -ForegroundColor Green
    Write-Host " Backend READY: http://127.0.0.1:8000/api/v1/health" -ForegroundColor Green
    Write-Host " Database:      $($Ready.database) ($($Ready.seeded_pos) POs)"
    Write-Host " XGBoost Model: $($Ready.model_loaded) | RAG Chunks: $($Ready.rag_chunks_indexed)"
    Write-Host " Tesseract:     [$Langs]"
    Write-Host " Demo Challans: $env:USERPROFILE\Desktop\SupplyChainGuardian_Demo_Challans"
    Write-Host "=====================================================" -ForegroundColor Green
} else {
    Write-Host "WARNING: Backend did not respond to /health/ready within 25s. Continuing to start UI..." -ForegroundColor Yellow
}

try {
    Write-Host "Starting Vite frontend on http://localhost:5173 ..." -ForegroundColor Cyan
    npm run dev -- --host localhost --port 5173
} finally {
    if ($ApiProc -and -not $ApiProc.HasExited) {
        Stop-Process -Id $ApiProc.Id -Force -ErrorAction SilentlyContinue
    }
}
