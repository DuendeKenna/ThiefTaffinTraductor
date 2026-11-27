@echo off
chcp 65001 >nul
title Keeper's Desk — Traductor Thief 1 ^& 2 (ES-AR)
cd /d "%~dp0"

if exist "%~dp0backend\.venv\Scripts\python.exe" (
    "%~dp0backend\.venv\Scripts\python.exe" "%~dp0launch.py"
) else (
    python "%~dp0launch.py"
)
if errorlevel 1 pause
