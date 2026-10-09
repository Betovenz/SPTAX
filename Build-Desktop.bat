@echo off
setlocal
set "PROJECT=%~dp0"
set "DESKTOP=%~dp0desktop"
set "BUILD=%~dp0.desktop-build"
set "DIST=%~dp0dist"
set "RUNTIME_SOURCE=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies"
set "RUNTIME_STAGE=%~dp0.desktop-runtime"
set "PYTHON_SOURCE=%RUNTIME_SOURCE%\python"
set "PYTHON_PACKAGES=%PYTHON_SOURCE%\Lib\site-packages"

cd /d "%DESKTOP%"
tasklist /FI "IMAGENAME eq Shopee-Tax-Tool.exe" 2>nul | find /I "Shopee-Tax-Tool.exe" >nul
if not errorlevel 1 (
  echo Please close Shopee Tax Tool before building.
  goto :error
)
tasklist /FI "IMAGENAME eq Shopee Tax Tool.exe" 2>nul | find /I "Shopee Tax Tool.exe" >nul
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

if not exist "%PYTHON_SOURCE%\python.exe" (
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
robocopy "%PYTHON_SOURCE%" "%RUNTIME_STAGE%\python" /E /NFL /NDL /NJH /NJS /NP /XF *.pyc /XD "%PYTHON_PACKAGES%" "%PYTHON_SOURCE%\include" "%PYTHON_SOURCE%\libs" "%PYTHON_SOURCE%\Scripts" "%PYTHON_SOURCE%\Lib\__pycache__" "%PYTHON_SOURCE%\Lib\idlelib" "%PYTHON_SOURCE%\Lib\turtledemo" "%PYTHON_SOURCE%\Lib\test" "%PYTHON_SOURCE%\Lib\ensurepip" "%PYTHON_SOURCE%\Lib\venv" >nul
if errorlevel 8 goto :error
mkdir "%RUNTIME_STAGE%\python\Lib\site-packages" >nul
for %%P in (pdfplumber pdfminer PIL reportlab pypdfium2 pypdfium2_raw pypdfium2_cfg charset_normalizer cryptography cffi pycparser) do (
  if not exist "%PYTHON_PACKAGES%\%%P" (
    echo Required Python package was not found: %%P
    goto :error
  )
  robocopy "%PYTHON_PACKAGES%\%%P" "%RUNTIME_STAGE%\python\Lib\site-packages\%%P" /E /NFL /NDL /NJH /NJS /NP /XF *.pyc >nul
  if errorlevel 8 goto :error
)
copy /y "%PYTHON_PACKAGES%\typing_extensions.py" "%RUNTIME_STAGE%\python\Lib\site-packages\typing_extensions.py" >nul
if errorlevel 1 goto :error
for %%F in ("%PYTHON_PACKAGES%\_cffi_backend*.pyd") do copy /y "%%~fF" "%RUNTIME_STAGE%\python\Lib\site-packages\%%~nxF" >nul
if not exist "%RUNTIME_STAGE%\python\Lib\site-packages\_cffi_backend*.pyd" goto :error
copy /y "%RUNTIME_SOURCE%\node\bin\node.exe" "%RUNTIME_STAGE%\node\bin\node.exe" >nul
if errorlevel 1 goto :error
robocopy "%RUNTIME_SOURCE%\node\node_modules\@oai\artifact-tool" "%RUNTIME_STAGE%\node\node_modules\@oai\artifact-tool" /E /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :error
echo Checking the packaged runtime...
"%RUNTIME_STAGE%\python\python.exe" -X utf8 -c "import pdfplumber, reportlab, PIL, pypdfium2, cryptography; print('Python runtime OK')"
if errorlevel 1 goto :error
pushd "%RUNTIME_STAGE%\node"
"%RUNTIME_STAGE%\node\bin\node.exe" -e "import('./node_modules/@oai/artifact-tool/dist/artifact_tool.mjs').then(()=>console.log('Document runtime OK')).catch(e=>{console.error(e);process.exit(1)})"
set "RUNTIME_CHECK=%ERRORLEVEL%"
popd
if not "%RUNTIME_CHECK%"=="0" goto :error
if /i "%~1"=="--runtime-check" (
  if exist "%RUNTIME_STAGE%" rmdir /s /q "%RUNTIME_STAGE%"
  echo Runtime staging check completed.
  exit /b 0
)

if exist "%BUILD%" rmdir /s /q "%BUILD%"
echo Building the Windows installer...
call npm run dist
if errorlevel 1 goto :error

if not exist "%DIST%" mkdir "%DIST%"
copy /y "%BUILD%\Shopee-Tax-Tool-Setup.exe" "%DIST%\Shopee-Tax-Tool-Setup.exe" >nul
if errorlevel 1 goto :error
if exist "%DIST%\Shopee-Tax-Tool.exe" del /q "%DIST%\Shopee-Tax-Tool.exe"
if exist "%BUILD%" rmdir /s /q "%BUILD%"
if exist "%RUNTIME_STAGE%" rmdir /s /q "%RUNTIME_STAGE%"

echo.
echo Build completed:
echo %DIST%\Shopee-Tax-Tool-Setup.exe
echo Install it once, then open Shopee Tax Tool from the Desktop shortcut.
pause
exit /b 0

:error
if exist "%RUNTIME_STAGE%" rmdir /s /q "%RUNTIME_STAGE%"
echo.
echo Desktop build failed.
pause
exit /b 1
