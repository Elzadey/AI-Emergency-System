@echo off
title Smart Emergency Evacuation - Setup
echo ============================================================
echo  Smart Emergency Evacuation System - Setup
echo ============================================================
echo.

py -3.12 --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.12 is not installed.
    echo.
    echo Install it with one of these options:
    echo.
    echo   Option 1 ^(recommended^):
    echo     winget install Python.Python.3.12
    echo.
    echo   Option 2:
    echo     Download from https://www.python.org/downloads/release/python-3120/
    echo.
    echo After installing, run this setup.bat again.
    echo.
    pause
    exit /b 1
)

echo [INFO] Python 3.12 detected.
py -3.12 --version
echo.

echo [1/2] Upgrading pip...
py -3.12 -m pip install --upgrade pip
echo.

echo [2/2] Installing dependencies ^(pygame-ce, numpy, matplotlib^)...
py -3.12 -m pip install -r requirements.txt

if errorlevel 1 (
    echo.
    echo [ERROR] Failed to install dependencies.
    echo Check your internet connection and try again.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Setup complete!
echo ============================================================
echo.
echo To launch the simulator:
echo   - Double-click run.bat
echo   - OR from PowerShell:   py -3.12 game.py
echo.
echo To generate the comparison report:
echo   - Double-click benchmark.bat
echo.
pause
