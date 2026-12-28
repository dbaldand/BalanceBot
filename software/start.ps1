# BalanceBot One-Command Startup Script (Windows PowerShell)
# Launches the FastAPI backend (port 8000) and Vite frontend (port 5173).

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"

Write-Host "=== Starting BalanceBot Web Application ===" -ForegroundColor Cyan

# 1. Backend setup & launch
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[1/2] Creating Python virtual environment and installing backend dependencies..." -ForegroundColor Yellow
    python -m venv (Join-Path $BackendDir ".venv")
    & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")
}

Write-Host "[1/2] Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
$BackendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $BackendDir `
    -PassThru

# 2. Frontend setup & launch
if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "[2/2] Installing frontend npm dependencies..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    npm install
    Pop-Location
}

Write-Host "[2/2] Starting Vite frontend on http://127.0.0.1:5173 ..." -ForegroundColor Green
Write-Host "Press Ctrl+C to stop both servers." -ForegroundColor Cyan

try {
    Push-Location $FrontendDir
    npm run dev
} finally {
    Pop-Location
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "Stopping backend server..." -ForegroundColor Yellow
        Stop-Process -Id $BackendProc.Id -Force
    }
}
