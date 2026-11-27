@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Building Rangnge
echo.
echo  =====================================================
echo    Building Rangnge  -  takes about 5 to 15 minutes
echo    Keep this window open until it says DONE.
echo  =====================================================
echo.

rem ---- 1. Find Python 3.12 or 3.11 (best supported by all the parts) ----
set "PY="
py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if not defined PY ( py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11" )
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""

if not defined PY (
  echo Python 3.12 not found. Installing it now with winget ...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
)
if not defined PY (
  echo.
  echo  Could not install Python automatically.
  echo  Please install Python 3.12 from https://www.python.org/downloads/
  echo  then double-click BUILD.bat again.
  goto :fail
)
echo Using Python: %PY%

rem ---- 2. Private environment so nothing else on the laptop is touched ----
if not exist ".venv\Scripts\python.exe" (
  echo Creating build environment ...
  %PY% -m venv .venv || goto :fail
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip >nul
echo Installing components (Whisper, interface, packager) ...
"%VPY%" -m pip install -r requirements.txt || goto :fail

echo Installing Intel OpenVINO (for Arc graphics / NPU) ...
"%VPY%" -m pip install openvino-genai || echo   (OpenVINO skipped - the app will use the CPU only)

rem ---- 3. Build the .exe ----
"%VPY%" build.py || goto :fail

echo.
echo  =====================================================
echo    DONE.  Open "Rangnge" from your desktop shortcut,
echo    or from the dist\Rangnge folder here.
echo  =====================================================
echo.
pause
exit /b 0

:fail
echo.
echo  *** The build stopped with an error. ***
echo  Copy the last 30 lines of this window and send them to Claude.
echo.
pause
exit /b 1
