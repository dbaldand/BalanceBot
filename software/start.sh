#!/usr/bin/env bash
# BalanceBot One-Command Startup Script (Linux / WSL2 / macOS)
# Launches the FastAPI backend (port 8000) and Vite frontend (port 5173).

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"

echo "=== Starting BalanceBot Web Application ==="

# 1. Backend setup & launch
if [ ! -x "$BACKEND_DIR/.venv/bin/python" ]; then
    echo "[1/2] Creating Python virtual environment and installing backend dependencies..."
    python3 -m venv "$BACKEND_DIR/.venv"
    "$BACKEND_DIR/.venv/bin/pip" install -r "$BACKEND_DIR/requirements.txt"
fi

echo "[1/2] Starting FastAPI backend on http://127.0.0.1:8000 ..."
(
    cd "$BACKEND_DIR"
    .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
) &
BACKEND_PID=$!

cleanup() {
    echo ""
    echo "Stopping BalanceBot servers..."
    kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# 2. Frontend setup & launch
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
    echo "[2/2] Installing frontend npm dependencies..."
    (cd "$FRONTEND_DIR" && npm install)
fi

echo "[2/2] Starting Vite frontend on http://127.0.0.1:5173 ..."
echo "Press Ctrl+C to stop both servers."
(cd "$FRONTEND_DIR" && npm run dev)
