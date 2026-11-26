@echo off
cd /d "%~dp0"
"%~dp0runtime\python.exe" -m forgebridge.gui
pause
