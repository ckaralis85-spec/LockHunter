@echo off
REM ===================================================================
REM  Lock Hunter - weekly site check
REM
REM  Asks each of the ~50 marketplaces one real question and reports
REM  whether its parser still understands the page. A site that
REM  redesigns makes its parser return nothing, silently, and a search
REM  that finds nothing looks exactly like a site with no stock.
REM
REM  Put this file and check_sites.py NEXT TO lock_hunter.py.
REM  Run it weekly. Paste site_check_report.txt wherever you like -
REM  it has no paths, tokens or personal data in it.
REM
REM  One request per site, two seconds apart, ~50 requests total -
REM  fewer than a single lock search makes.
REM ===================================================================
setlocal
cd /d "%~dp0."

if not exist "%~dp0lock_hunter.py" goto :wrong_folder
if not exist "%~dp0lockhunter\marketplaces\probes.py" goto :wrong_folder

REM Prefer the virtual environment the installer built - that is where
REM requests and curl_cffi live. Without curl_cffi many sites answer with
REM a bot wall that the real app would get past, so the report would be
REM pessimistic.
set "PYEXE="
if exist "%~dp0.venv\Scripts\python.exe"       set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not defined PYEXE if exist "%~dp0.venv_build\Scripts\python.exe" set "PYEXE=%~dp0.venv_build\Scripts\python.exe"
if not defined PYEXE ( py -3 --version >nul 2>&1 && set "PYEXE=py -3" )
if not defined PYEXE ( py --version >nul 2>&1 && set "PYEXE=py" )
if not defined PYEXE ( python --version >nul 2>&1 && set "PYEXE=python" )
if not defined PYEXE goto :no_python

echo Checking every marketplace Lock Hunter searches.
echo This takes a few minutes on purpose - one request per site.
echo.
%PYEXE% "%~dp0check_sites.py" %*
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" goto :failed
if exist "%~dp0site_check_report.txt" start "" notepad "%~dp0site_check_report.txt"
echo Done. The report is site_check_report.txt next to this file.
pause
exit /b 0

:wrong_folder
echo.
echo   ERROR: this must sit in the SAME folder as lock_hunter.py.
echo   That folder also contains the "lockhunter" folder.
echo.
pause
exit /b 1

:no_python
echo.
echo   ERROR: no Python found.
echo   Install it from python.org with "Add python.exe to PATH" ticked,
echo   or run "Install LockHunter.bat" first - that builds the .venv this
echo   script prefers.
echo.
pause
exit /b 1

:failed
echo.
echo   The check did not finish cleanly (exit %RC%).
echo   The text above says why.
echo.
pause
exit /b 1