@echo off
REM ===========================================================================
REM  Lock Hunter - CHECK SITES
REM
REM  Asks every marketplace Lock Hunter searches for one real query, then says
REM  for each one WHY it returned what it returned:
REM
REM     OK            the adapter read listings and some matched.
REM     NO MATCH      it read listings, none matched. Normal for one
REM                   narrow query; a bug only if it never matches.
REM     EMPTY         the site itself said "no results". Healthy.
REM     BLOCKED       non-200. The site refused us.
REM     WALLED        a captcha / consent / sign-in page instead of results.
REM     JS SHELL      200, but the page has nothing on it to read.
REM     STALE PARSER  200, the page HAS listings, and our parser read none.
REM                   That one is OUR bug, and the report prints the link
REM                   shapes needed to fix it.
REM
REM  Run this when a hunt feels light. It writes site-check-report.txt next to
REM  this file - send that file.
REM
REM  Usage:   double-click it and type a lock name when it asks
REM           CHECK-SITES.bat "Abloy PL 350"        (or pass one in)
REM ===========================================================================
setlocal
cd /d "%~dp0"

REM --- A query can be passed in ("CHECK-SITES.bat Maglok"), but this gets
REM --- double-clicked, and a double-click cannot pass one. So ask.
set "QUERY=%~1"
if not defined QUERY (
  echo.
  echo  Which lock should I check the sites with?
  echo  Type a lock name, or press Enter for the default ^(padlock^).
  echo.
  set /p "QUERY=Lock name: "
)
if not defined QUERY set "QUERY=padlock"

REM --- This reads the app's own adapters, so it needs the SOURCE folder -
REM --- the one with lock_hunter.py in it, not an exe-only install.
if not exist "lock_hunter.py" goto :not_source
if not exist "tools\site_check.py" goto :not_source

REM --- Prefer the venv the installer built: it has curl_cffi, and WITHOUT
REM --- browser-TLS a dozen sites answer 403 that answer 200 in the app. A
REM --- checker on the wrong transport reports the wrong thing.
set "PYEXE="
if exist ".venv\Scripts\python.exe" set "PYEXE=.venv\Scripts\python.exe"
if not defined PYEXE ( py -3 --version >nul 2>&1 && set "PYEXE=py -3" )
if not defined PYEXE ( py --version >nul 2>&1 && set "PYEXE=py" )
if not defined PYEXE ( python --version >nul 2>&1 && set "PYEXE=python" )
if not defined PYEXE ( python3 --version >nul 2>&1 && set "PYEXE=python3" )
if not defined PYEXE goto :no_python

echo.
echo Lock Hunter - checking every marketplace with query "%QUERY%".
echo One real request per site. This takes about a minute.
echo.

%PYEXE% "tools\site_check.py" "%QUERY%" --out "site-check-report.txt"
if errorlevel 1 goto :failed

echo.
echo ===========================================================================
echo  Done. The report was saved as:
echo.
echo     %CD%\site-check-report.txt
echo.
echo  Send that file. If anything came back STALE PARSER, re-run with
echo  --save-html to keep the pages too:
echo.
echo     %PYEXE% tools\site_check.py "%QUERY%" --save-html pages
echo ===========================================================================
echo.
pause
exit /b 0

:not_source
echo.
echo This has to run from the Lock Hunter SOURCE folder - the one that
echo holds lock_hunter.py, the lockhunter folder and tools\site_check.py.
echo It checks the app's real adapters, so it needs them present.
echo You are in:
echo    %CD%
echo.
pause
exit /b 1

:no_python
echo.
echo Python was not found. Run "Install LockHunter.bat" first.
echo.
pause
exit /b 1

:failed
echo.
echo The check did not finish. The error is printed above.
echo.
pause
exit /b 1
