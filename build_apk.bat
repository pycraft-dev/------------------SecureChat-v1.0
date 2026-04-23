@echo off
REM ================================================================
REM  SecureChat Mobile - build APK wrapper from project root
REM ================================================================

cd /d "%~dp0\mobile"
call "%~dp0\mobile\build_apk.bat"
