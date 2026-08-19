@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo    Lock Hunter - coverage test - no window, prints progress
echo ============================================================
echo.
echo  Tests every lock in coverage_list.txt with the real search
echo  engine and reports which return NOTHING under "Locks only".
echo  Overnight-sized job. Ctrl+C is safe - it resumes next run.
echo.
where py >nul 2>&1 && set "PYEXE=py -3"
if not defined PYEXE where python >nul 2>&1 && set "PYEXE=python"
if not defined PYEXE goto :no_python
%PYEXE% coverage_test.py
echo.
pause
exit /b 0

:no_python
echo   ERROR: Python was not found. Install it from python.org
echo   with "Add python.exe to PATH" ticked, then run this again.
pause
exit /b 1
