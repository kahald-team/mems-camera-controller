@echo off
setlocal
title MEMS Camera Controller

"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_app.ps1" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo MEMS Camera Controller stopped with error code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
