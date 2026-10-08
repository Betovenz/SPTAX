@echo off
setlocal
set "PROJECT=%~dp0"
set "DESKTOP=%~dp0desktop"
set "BUILD=%~dp0.desktop-build"
set "DIST=%~dp0dist"
set "RUNTIME_SOURCE=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies"
set "RUNTIME_STAGE=%~dp0.desktop-runtime"

cd /d "%DESKTOP%"
tasklist /FI "IMAGENAME eq Shopee-Tax-Tool.exe" 2>nul | find /I "Shopee-Tax-Tool.exe" >nul
if not errorlevel 1 (
  echo Please close Shopee Tax Tool before building.
  goto :error
)

node -e "process.exit(require('./node_modules/electron/package.json').version==='43.7.1'?0:1)" >nul 2>nul
if errorlevel 1 (
  echo Installing the supported Electron 43.7.1 runtime...
  call npm install --save-dev --save-exact electron@43.7.1 --cache ".npm-cache"
  if errorlevel 1 goto :error
)
if not exist "node_modules\electron\dist\electron.exe" (
  echo Downloading the Electron runtime...
  set "electron_config_cache=%DESKTOP%\.electron-cache"
  node "node_modules\electron\install.js"
  if errorlevel 1 goto :error
)
if not exist "node_modules\electron-builder\out\cli\cli.js" (
  echo Installing desktop builder...
  call npm install --save-dev electron-builder --cache ".npm-cache"
  if errorlevel 1 goto :error
)

if not exist "%RUNTIME_SOURCE%\python\python.exe" (
  echo Python runtime was not found:
  echo %RUNTIME_SOURCE%\python\python.exe
  goto :error
)
if not exist "%RUNTIME_SOURCE%\node\bin\node.exe" (
  echo Node runtime was not found:
  echo %RUNTIME_SOURCE%\node\bin\node.exe
  goto :error
)
if not exist "%RUNTIME_SOURCE%\node\node_modules\@oai\artifact-tool\package.json" (
  echo Artifact Tool runtime was not found.
  goto :error
)

if exist "%RUNTIME_STAGE%" rmdir /s /q "%RUNTIME_STAGE%"
mkdir "%RUNTIME_STAGE%\node\bin" >nul
mkdir "%RUNTIME_STAGE%\node\node_modules\@oai" >nul
echo Preparing the self-contained runtime...
robocopy "%RUNTIME_SOURCE%\python" "%RUNTIME_STAGE%\python" /E /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :error
copy /y "%RUNTIME_SOURCE%\node\bin\node.exe" "%RUNTIME_STAGE%\node\bin\node.exe" >nul
if errorlevel 1 goto :error
robocopy "%RUNTIME_SOURCE%\node\node_modules\@oai\artifact-tool" "%RUNTIME_STAGE%\node\node_modules\@oai\artifact-tool" /E /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :error

if exist "%BUILD%" rmdir /s /q "%BUILD%"
echo Building portable Windows application...
call npm run dist
if errorlevel 1 goto :error

if not exist "%DIST%" mkdir "%DIST%"
copy /y "%BUILD%\Shopee-Tax-Tool.exe" "%DIST%\Shopee-Tax-Tool.exe" >nul
if errorlevel 1 goto :error
if exist "%BUILD%" rmdir /s /q "%BUILD%"
if exist "%RUNTIME_STAGE%" rmdir /s /q "%RUNTIME_STAGE%"

echo.
echo Build completed:
echo %DIST%\Shopee-Tax-Tool.exe
pause
exit /b 0

:error
if exist "%RUNTIME_STAGE%" rmdir /s /q "%RUNTIME_STAGE%"
echo.
echo Desktop build failed.
pause
exit /b 1
