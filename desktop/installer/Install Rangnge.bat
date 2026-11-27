@echo off
rem Double-click to install Rangnge for your user account (no administrator rights needed).
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
pause
