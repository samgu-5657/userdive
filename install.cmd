@echo off
rem Double-click: check environment, create .venv, install dependencies, and report missing models.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" %*
pause
