@echo off
REM ================================================================
REM  SecureChat Backend - fast start without dependency install
REM  Usage: run_server.bat (from project root)
REM ================================================================

cd /d "%~dp0\backend"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found in backend\
    echo [HINT] Run backend\run_server.bat once to create environment.
    exit /b 1
)

call .venv\Scripts\activate.bat

echo [INFO] Starting backend without pip install...
echo [INFO] API docs: http://127.0.0.1:8000/docs
python main.py
