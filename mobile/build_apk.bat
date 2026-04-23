@echo off
REM ================================================================
REM  SecureChat Mobile - APK build via WSL + Buildozer
REM ================================================================
setlocal
chcp 65001 >nul
cd /d "%~dp0"

REM #region agent log
set "DEBUG_LOG_WIN=%~dp0..\debug-75c945.log"
set "DEBUG_LOG_WSL="
for /f "delims=" %%i in ('wsl wslpath -a "%DEBUG_LOG_WIN%" 2^>nul') do set "DEBUG_LOG_WSL=%%i"
REM #endregion

if not exist "%~dp0buildozer.spec" goto :err_no_spec
if not exist "%~dp0build_apk_wsl.sh" goto :err_no_script

wsl -l -q >nul 2>&1
if errorlevel 1 goto :err_no_wsl

set "SAFE_LINK=%TEMP%\securechat_mobile_wsl_link"
set "PROJECT_WIN_PATH="
set "PROJECT_WSL="
set "WSL_SCRIPT="

if exist "%SAFE_LINK%" rmdir "%SAFE_LINK%" >nul 2>&1
mklink /J "%SAFE_LINK%" "%CD%" >nul 2>&1
if exist "%SAFE_LINK%\buildozer.spec" (
    set "PROJECT_WIN_PATH=%SAFE_LINK%"
) else (
    set "PROJECT_WIN_PATH=%CD%"
)

for /f "delims=" %%i in ('wsl wslpath -a "%PROJECT_WIN_PATH%"') do set "PROJECT_WSL=%%i"
if "%PROJECT_WSL%"=="" goto :err_path

echo [INFO] Building APK inside WSL...
echo [INFO] Project path: %PROJECT_WSL%

for /f "delims=" %%i in ('wsl wslpath -a "%PROJECT_WIN_PATH%\build_apk_wsl.sh"') do set "WSL_SCRIPT=%%i"
if "%WSL_SCRIPT%"=="" goto :err_script

REM Normalize line endings in case file was saved with CRLF on Windows.
wsl sed -i "s/\r$//" "%WSL_SCRIPT%"

wsl bash "%WSL_SCRIPT%" "%PROJECT_WSL%" "%DEBUG_LOG_WSL%"
set "BUILD_EXIT=%ERRORLEVEL%"

if exist "%SAFE_LINK%" rmdir "%SAFE_LINK%" >nul 2>&1

if not "%BUILD_EXIT%"=="0" goto :err_build

echo.
echo [OK] Build finished.
echo [INFO] Expected artifact: mobile\bin\*.apk
exit /b 0

:err_no_spec
echo [ERROR] buildozer.spec not found in current folder.
echo [HINT] Run this script from the mobile\ directory.
exit /b 1

:err_no_script
echo [ERROR] build_apk_wsl.sh not found next to build_apk.bat.
exit /b 1

:err_no_wsl
echo [ERROR] WSL is not available on this machine.
echo [HINT] Install WSL: wsl --install -d Ubuntu
exit /b 1

:err_path
if exist "%SAFE_LINK%" rmdir "%SAFE_LINK%" >nul 2>&1
echo [ERROR] Failed to convert project path for WSL.
exit /b 1

:err_script
if exist "%SAFE_LINK%" rmdir "%SAFE_LINK%" >nul 2>&1
echo [ERROR] Failed to prepare WSL script path.
exit /b 1

:err_build
echo [ERROR] APK build failed.
echo [HINT] In WSL install system deps once:
echo        sudo apt update ^&^& sudo apt install -y git zip unzip openjdk-17-jdk python3-pip python3-venv libffi-dev libssl-dev
exit /b %BUILD_EXIT%
