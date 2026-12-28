@echo off
rem Double-click: menu to talk to the assistant, type to it, or watch it play.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
pause
