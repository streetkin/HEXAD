@echo off
setlocal EnableExtensions

set "AUTO_MODE=0"
if /I "%~1"=="--auto" set "AUTO_MODE=1"

set "HEXAD_ROOT=%~dp0"
if "%HEXAD_ROOT:~-1%"=="\" set "HEXAD_ROOT=%HEXAD_ROOT:~0,-1%"

if not exist "%HEXAD_ROOT%\launch_hexad.pyw" (
    echo [ERRORE] File non trovato: "%HEXAD_ROOT%\launch_hexad.pyw"
    if "%AUTO_MODE%"=="0" pause
    exit /b 1
)

if not exist "%HEXAD_ROOT%\hexad_desktop.ico" (
    echo [ERRORE] Icona non trovata: "%HEXAD_ROOT%\hexad_desktop.ico"
    if "%AUTO_MODE%"=="0" pause
    exit /b 1
)

set "HEXAD_PYTHONW="
for /f "delims=" %%I in ('where pythonw.exe 2^>nul') do (
    if not defined HEXAD_PYTHONW set "HEXAD_PYTHONW=%%I"
)

if not defined HEXAD_PYTHONW (
    for /f "delims=" %%P in ('where python.exe 2^>nul') do (
        if not defined HEXAD_PYTHONW if exist "%%~dpPpythonw.exe" set "HEXAD_PYTHONW=%%~dpPpythonw.exe"
    )
)

if not defined HEXAD_PYTHONW (
    echo [ERRORE] pythonw.exe non trovato nel PATH. Installa Python 3.10+ e riprova.
    if "%AUTO_MODE%"=="0" pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$root = $env:HEXAD_ROOT;" ^
  "$pythonw = $env:HEXAD_PYTHONW;" ^
  "$launcher = Join-Path $root 'launch_hexad.pyw';" ^
  "$icon = Join-Path $root 'hexad_desktop.ico';" ^
  "$shell = New-Object -ComObject WScript.Shell;" ^
  "$targets = @(" ^
  "  (Join-Path ([Environment]::GetFolderPath('Desktop')) 'HEXAD.lnk')," ^
  "  (Join-Path ([Environment]::GetFolderPath('Programs')) 'HEXAD.lnk')" ^
  ");" ^
  "foreach ($lnkPath in $targets) {" ^
  "  $parent = Split-Path -Parent $lnkPath;" ^
  "  if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null };" ^
  "  $sc = $shell.CreateShortcut($lnkPath);" ^
  "  $sc.TargetPath = $pythonw;" ^
  "  $sc.Arguments = '\"' + $launcher + '\"';" ^
  "  $sc.WorkingDirectory = $root;" ^
  "  $sc.IconLocation = $icon + ',0';" ^
  "  $sc.Description = 'HEXAD 2.0 - Deterministic Governance & AI Workspace';" ^
  "  $sc.Save();" ^
  "  Write-Output ('CREATED: ' + $lnkPath);" ^
  "}"

if errorlevel 1 (
    echo [ERRORE] Impossibile creare i collegamenti HEXAD.lnk.
    if "%AUTO_MODE%"=="0" pause
    exit /b 1
)

echo.
echo [OK] App Desktop HEXAD 2.0 installata su Desktop e Menu Start.
if "%AUTO_MODE%"=="0" pause
exit /b 0
