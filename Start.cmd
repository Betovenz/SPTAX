@echo off
setlocal
set "TAX_PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
set "TAX_ELECTRON=%~dp0desktop\node_modules\electron\dist\electron.exe"
if not exist "%TAX_PY%" (
  echo Codex Python runtime was not found. See README.txt.
  if not "%~1"=="--check" pause
  exit /b 1
)
if not exist "%TAX_ELECTRON%" (
  echo Electron runtime was not found.
  echo Run Install-Electron.cmd once, then open Start.bat again.
  if not "%~1"=="--check" pause
  exit /b 1
)
cd /d "%~dp0"
if "%~1"=="--check" (
  "%TAX_PY%" -X utf8 "%~dp0web_app.py" --check
  if errorlevel 1 exit /b 1
  "%TAX_ELECTRON%" "%~dp0desktop" --check
  exit /b %ERRORLEVEL%
)
start "" "%TAX_ELECTRON%" "%~dp0desktop"
exit /b 0
