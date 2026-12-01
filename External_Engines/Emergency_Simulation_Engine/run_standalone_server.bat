@echo off
title Honeywell Safety Command Center - Headless Server Launcher
color 0B

echo ====================================================================
echo   HONEYWELL SAFETY COMMAND CENTER - STANDALONE SERVER LAUNCHER
echo ====================================================================
echo.

echo [1/2] Starting React Command Center Frontend...
start "Honeywell Command Center Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo [2/2] Starting Standalone Python Telemetry Server...
start "Honeywell Backend Server" cmd /k "cd /d "%~dp0" && python server.py"

timeout /t 3 /nobreak > nul
start http://localhost:5173/

echo.
echo ====================================================================
echo [SUCCESS] Standalone Server & React UI launched!
echo - React Frontend UI: http://localhost:5173/
echo - Telemetry API:    http://localhost:8000/api/telemetry
echo ====================================================================
pause
