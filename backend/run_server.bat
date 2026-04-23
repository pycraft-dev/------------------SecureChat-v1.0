@echo off
REM ================================================================
REM  SecureChat Backend - local run script
REM  Usage: run_server.bat (from backend\)
REM ================================================================

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating virtual environment .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        echo [HINT] Install Python 3.11+ and ensure "python" is in PATH.
        exit /b 1
    )
)

call .venv\Scripts\activate.bat

echo [INFO] Installing backend dependencies...
python -m pip install -U pip >nul
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    exit /b 1
)

echo [INFO] Starting FastAPI server...
echo [INFO] API docs: http://127.0.0.1:8000/docs
python main.py
