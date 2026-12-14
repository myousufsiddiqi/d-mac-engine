@echo off
title FYP Service Stopper
cls
echo.
echo  =====================================================
echo    Stopping all local FYP services...
echo  =====================================================
echo.

taskkill /F /IM node.exe /T >nul 2>&1
taskkill /F /IM python.exe /T >nul 2>&1
docker stop fyp-sandbox-backend >nul 2>&1

echo   [OK] All local dashboard and engine processes closed.
echo   [OK] Your live cloud site on Vercel remains online 24/7!
echo.
echo  Window closing in 2 seconds...
timeout /t 2 /nobreak >nul
exit
