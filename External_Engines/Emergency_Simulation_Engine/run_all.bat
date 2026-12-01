@echo off
title Honeywell Safety Command Center - Master Launcher
color 0A

echo ====================================================================
echo   HONEYWELL INDUSTRIAL TWIN & SAFETY COMMAND CENTER LAUNCHER
echo ====================================================================
echo.

REM 1. Start React Command Center Frontend
echo [1/3] Starting React Command Center Frontend (Vite)...
start "Honeywell Command Center Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

REM 2. Start Pygame Digital Twin Simulation & Telemetry API Server
echo [2/3] Starting Pygame Digital Twin & API Telemetry Server...
start "Honeywell Pygame Digital Twin Engine" cmd /k "cd /d "%~dp0" && python run_simulation.py"

REM 3. Wait for servers to initialize and open Browser
echo [3/3] Launching Command Center UI in Browser...
timeout /t 3 /nobreak > nul
start http://localhost:5173/

echo.
echo ====================================================================
echo [SUCCESS] Honeywell Command Center fully operational!
echo - React Frontend UI: http://localhost:5173/
echo - Telemetry API:    http://localhost:8000/api/telemetry
echo ====================================================================
echo.
pause
