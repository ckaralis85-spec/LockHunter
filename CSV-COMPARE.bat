@echo off
REM ===========================================================================
REM  Lock Hunter - COMPARE AN LPU EXPORT
REM
REM  Names the locks behind a count mismatch. When lpubelts.com says you own
REM  708 and Lock Hunter says 706, the useful question is WHICH TWO - and
REM  that needs both lists side by side.
REM
REM  On lpubelts.com: open your collection, export it to CSV, then drag that
REM  CSV onto this file. Or double-click and type the path when asked.
REM
REM  It reports, by id and name:
REM    * rows in the export the database does not have
REM    * rows the database has that the export does not
REM    * rows filed under a DIFFERENT status - a lock LPU has flagged both
REM      owned and wishlisted is stored here as one or the other, never both
REM
REM  Read-only. It opens the database, reads, and closes it.
REM
REM  Usage:  drag a CSV onto this file
REM          CSV-COMPARE.bat lpubeltsData.csv
REM          CSV-COMPARE.bat wishlist.csv wishlist
REM ===========================================================================
setlocal
cd /d "%~dp0"

set "CSV=%~1"
set "WHICH=%~2"
if not defined WHICH set "WHICH=own"

if not exist "lock_hunter.py" goto :not_source
if not exist "tools\csv_compare.py" goto :not_source

if defined CSV goto :have_csv
echo.
echo  Drag your lpubelts.com CSV export onto this window and press Enter.
echo.
set /p "CSV=CSV file: "
:have_csv
if not defined CSV goto :no_csv
set "CSV=%CSV:"=%"
if not exist "%CSV%" goto :no_file

set "PYEXE="
if exist ".venv\Scripts\python.exe" set "PYEXE=.venv\Scripts\python.exe"
if not defined PYEXE ( py -3 --version >nul 2>&1 && set "PYEXE=py -3" )
if not defined PYEXE ( py --version >nul 2>&1 && set "PYEXE=py" )
if not defined PYEXE ( python --version >nul 2>&1 && set "PYEXE=python" )
if not defined PYEXE ( python3 --version >nul 2>&1 && set "PYEXE=python3" )
if not defined PYEXE goto :no_python

echo.
%PYEXE% "tools\csv_compare.py" "%CSV%" --status "%WHICH%" --out "csv-compare-report.txt"
if errorlevel 1 goto :failed

echo.
echo ===========================================================================
echo  Saved as %CD%\csv-compare-report.txt
echo ===========================================================================
echo.
pause
exit /b 0

:not_source
echo.
echo This has to run from the Lock Hunter SOURCE folder - the one that holds
echo lock_hunter.py and tools\csv_compare.py.
echo You are in:
echo    %CD%
echo.
pause
exit /b 1

:no_csv
echo.
echo No CSV given. Export your collection from lpubelts.com first, then drag
echo the file onto this one.
echo.
pause
exit /b 1

:no_file
echo.
echo That file does not exist:
echo    %CSV%
echo.
pause
exit /b 1

:no_python
echo.
echo No Python was found. Install Lock Hunter with "Install LockHunter.bat",
echo or install Python from python.org, and run this again.
echo.
pause
exit /b 1

:failed
echo.
echo The comparison did not finish. The error is above.
echo.
pause
exit /b 1
