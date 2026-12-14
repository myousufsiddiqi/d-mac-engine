@echo off
title FYP Dashboard Launcher
if exist "C:\Projects\Hybrid Multi-Agent Website Builder\dashboard\package.json" (
    cd /d "C:\Projects\Hybrid Multi-Agent Website Builder"
) else (
    cd /d "%~dp0"
)

echo.
echo  =====================================================
echo    Multi-Agent Website Builder - Starting Services
echo  =====================================================
echo.

echo  [0/2] Freeing stale port bindings (5001 & 5173)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":5001" ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":5173" ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1

echo  [1/2] Starting AI Engine (Port 5001)...
start "FYP-Flask-Engine" /min cmd /k ".\venv\Scripts\python.exe fyp_server.py"

echo  [2/2] Starting React Dashboard (Port 5173)...
start "FYP-Dashboard" /min cmd /k "cd dashboard && npm run dev"

echo.
echo  Waiting for services to initialize...
ping -n 4 127.0.0.1 >nul

echo  Opening Dashboard in your browser...
start http://localhost:5173

echo.
echo  =====================================================
echo    Dashboard:  http://localhost:5173
echo    Live Cloud: [Production Edge]
echo  =====================================================
echo.
echo  Services started successfully.
ping -n 3 127.0.0.1 >nul
exit
