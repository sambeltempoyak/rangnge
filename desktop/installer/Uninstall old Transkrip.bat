@echo off
rem Double-click to remove the old Transkrip 1.x (Rangnge keeps its speech models).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Uninstall-old-Transkrip.ps1"
pause
