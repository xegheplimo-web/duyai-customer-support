@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\00-kiem-tra-chatwoot.ps1" %*
pause
