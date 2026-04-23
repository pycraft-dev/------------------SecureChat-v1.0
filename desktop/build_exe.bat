@echo off
REM ================================================================
REM  SecureChat Desktop — сборка EXE через PyInstaller
REM  Использование: build_exe.bat (из папки desktop\)
REM ================================================================

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Создание виртуального окружения .venv...
    python -m venv .venv
)

call .venv\Scripts\activate.bat

echo [INFO] Установка зависимостей...
pip install -U pip >nul
pip install -r requirements.txt

echo [INFO] Очистка предыдущей сборки...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [INFO] Сборка EXE...
pyinstaller app.spec --noconfirm

if exist dist\SecureChat.exe (
    echo.
    echo [OK] Готово: dist\SecureChat.exe
) else (
    echo.
    echo [ERROR] Сборка не удалась. Смотрите лог выше.
    exit /b 1
)
