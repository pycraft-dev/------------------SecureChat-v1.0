@echo off
REM ================================================================
REM  SecureChat Desktop - build EXE wrapper from project root
REM ================================================================

cd /d "%~dp0\desktop"
call build_exe.bat
