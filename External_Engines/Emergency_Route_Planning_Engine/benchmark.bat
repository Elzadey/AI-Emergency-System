@echo off
title Smart Emergency Evacuation - Benchmark
echo ============================================================
echo  Running benchmark across all maps and algorithms...
echo  This will take about 30 seconds.
echo ============================================================
echo.
py -3.12 benchmarks/compare_algorithms.py
if errorlevel 1 (
    echo.
    echo [ERROR] Benchmark failed. Did you run setup.bat first?
    pause
    exit /b 1
)
echo.
echo Report saved to benchmark_results.txt
echo.
pause
