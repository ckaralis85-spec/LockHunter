@echo off
REM ===========================================================================
REM  Lock Hunter - MIRROR PHONE THUMBNAILS
REM
REM  Downloads the catalogue lock thumbnails into a "thumbs" folder so your
REM  phone page can serve them from GitHub instead of hammering Flickr - which
REM  rate-limits a phone that loads a whole list at once and blanks the photos.
REM
REM  Run this ON YOUR PC. It is resumable: anything already downloaded is
REM  skipped, so you can stop and run it again any time.
REM
REM  Usage:   double-click this file
REM           MIRROR-THUMBS.bat --delay 0.6      (options pass straight through)
REM
REM  When it finishes, commit the "thumbs" folder to your phone repo and push.
REM ===========================================================================
setlocal
cd /d "%~dp0"

if not exist "mirror_thumbs.py" goto :no_script

set "PYEXE="
if exist ".venv\Scripts\python.exe" set "PYEXE=.venv\Scripts\python.exe"
if not defined PYEXE ( py -3 --version >nul 2>&1 && set "PYEXE=py -3" )
if not defined PYEXE ( py --version >nul 2>&1 && set "PYEXE=py" )
if not defined PYEXE ( python --version >nul 2>&1 && set "PYEXE=python" )
if not defined PYEXE ( python3 --version >nul 2>&1 && set "PYEXE=python3" )
if not defined PYEXE goto :no_python

set "MIRROR_NO_PAUSE=1"
echo.
echo  Downloading thumbnails - this can take a few minutes the first time.
echo.
%PYEXE% "mirror_thumbs.py" %*
if errorlevel 1 goto :failed

echo.
echo ===========================================================================
echo  Done. The thumbnails are in:  %CD%\thumbs
echo  Next: commit the "thumbs" folder to your phone repo and push.
echo ===========================================================================
echo.
pause
exit /b 0

:no_script
echo.
echo Could not find mirror_thumbs.py next to this file. Keep MIRROR-THUMBS.bat
echo and mirror_thumbs.py together in the same folder.
echo You are in:
echo    %CD%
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
echo The download did not finish cleanly. Scroll up to see why, then just run
echo this again - it picks up where it left off.
echo.
pause
exit /b 1
