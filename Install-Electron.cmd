@echo off
setlocal
cd /d "%~dp0desktop"
call npm install --save-dev electron
if errorlevel 1 (
  echo Electron installation failed.
  pause
  exit /b 1
)
icacls "%~dp0desktop\node_modules\electron\dist" /grant "*S-1-15-2-1:(OI)(CI)(RX)" /T /C >nul
if errorlevel 1 (
  echo Electron was installed, but Windows sandbox permissions could not be configured.
  pause
  exit /b 1
)
echo Electron installation completed.
pause
