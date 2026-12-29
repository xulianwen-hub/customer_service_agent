@echo off
setlocal
cd /d "%~dp0"
set "PROJECT_ROOT=%~dp0"
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_ROOT%scripts\start_demo.ps1" -Background %*
if errorlevel 1 (
  echo.
  echo Startup failed. Please read the message above.
  echo Press ENTER or SPACE on the keyboard to close this window.
  pause >nul
)

endlocal
