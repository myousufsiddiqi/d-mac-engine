@echo off
title FYP Full Stack Launcher
if exist "C:\Projects\Hybrid Multi-Agent Website Builder\dashboard\package.json" (
    cd /d "C:\Projects\Hybrid Multi-Agent Website Builder"
) else (
    cd /d "%~dp0"
)

echo.
echo ========================================================
echo   Launching All 4 Multi-Agent Website Builder Services
echo ========================================================
echo.

echo [1/4] Starting AI Engine (Port 5001)...
start "FYP-AI-Engine" /min cmd /k ".\venv\Scripts\python.exe fyp_server.py"

echo [2/4] Starting FYP Control Dashboard (Port 5173)...
start "FYP-Dashboard" /min cmd /k "cd dashboard && npm run dev"

echo [3/4] Starting Generated Backend API (Port 5000)...
start "FYP-Backend" /min cmd /k "cd generated\backend && node app.js"

echo [4/4] Starting Generated Website Frontend (Port 3000)...
start "FYP-Frontend" /min cmd /k "cd generated\frontend && npm run dev"

echo.
echo Services launched in persistent background windows.
