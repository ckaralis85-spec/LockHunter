@echo off
REM ===========================================================================
REM  Lock Hunter - UPDATE PHONE THUMBNAILS (and push to GitHub)
REM
REM  Run this whenever you want the phone thumbnails refreshed. It:
REM    1. pulls the latest from your phone repo,
REM    2. downloads any NEW or CHANGED lock thumbnails into thumbs\,
REM    3. commits and pushes just the thumbnail changes to GitHub Pages.
REM
REM  Put this file AND mirror_thumbs.py inside your cloned phone-repo folder -
REM  the one that has the hidden .git folder, index.html and the thumbs folder.
REM
REM  Usage:   double-click to run once
REM           UPDATE-THUMBS.bat /auto     no pause, for Windows Task Scheduler
REM
REM  The first push needs a one-time GitHub sign-in in your browser. After that
REM  Windows remembers it, so scheduled runs push on their own.
REM ===========================================================================
setlocal
cd /d "%~dp0"
set "RC=0"

set "NOPAUSE="
if /i "%~1"=="/auto" set "NOPAUSE=1"

if not exist ".git" goto :not_repo
if not exist "mirror_thumbs.py" goto :no_script

where git >nul 2>&1
if errorlevel 1 goto :no_git

set "PYEXE="
if exist ".venv\Scripts\python.exe" set "PYEXE=.venv\Scripts\python.exe"
if not defined PYEXE ( py -3 --version >nul 2>&1 && set "PYEXE=py -3" )
if not defined PYEXE ( py --version >nul 2>&1 && set "PYEXE=py" )
if not defined PYEXE ( python --version >nul 2>&1 && set "PYEXE=python" )
if not defined PYEXE ( python3 --version >nul 2>&1 && set "PYEXE=python3" )
if not defined PYEXE goto :no_python

echo.
echo  [1/3] Syncing with GitHub...
git pull --ff-only

echo.
echo  [2/3] Downloading new and changed thumbnails...
set "MIRROR_NO_PAUSE=1"
%PYEXE% "mirror_thumbs.py" --out "thumbs"
if errorlevel 1 goto :dl_failed

echo.
echo  [3/3] Publishing changes...
git add thumbs
git diff --cached --quiet && goto :nothing
git commit -m "Update mirrored thumbnails"
git push
if errorlevel 1 goto :push_failed

echo.
echo ===========================================================================
echo  Done. New and changed thumbnails were pushed to GitHub Pages.
echo ===========================================================================
goto :end

:nothing
echo.
echo  Nothing to publish - your thumbnails are already up to date.
goto :end

:not_repo
echo.
echo This must run from inside your cloned phone-repo folder - the one that has
echo a hidden .git folder plus index.html and thumbs. Copy this file and
echo mirror_thumbs.py into that folder, then run it there.
echo You are in:
echo    %CD%
set "RC=1"
goto :end

:no_script
echo.
echo Could not find mirror_thumbs.py next to this file. Keep UPDATE-THUMBS.bat
echo and mirror_thumbs.py together in the cloned repo folder.
set "RC=1"
goto :end

:no_git
echo.
echo Git was not found. Install it from git-scm.com or run:  winget install Git.Git
echo then open a new window and run this again.
set "RC=1"
goto :end

:no_python
echo.
echo No Python was found. Install Lock Hunter with "Install LockHunter.bat",
echo or install Python from python.org, and run this again.
set "RC=1"
goto :end

:dl_failed
echo.
echo The download step failed - see the messages above. Nothing was pushed.
set "RC=1"
goto :end

:push_failed
echo.
echo The push failed. If it mentions sign-in, complete the GitHub window and run
echo again. If it mentions "rejected" or "behind", open GitHub Desktop or run
echo "git pull" here first, then run this again.
set "RC=1"
goto :end

:end
if not defined NOPAUSE pause
exit /b %RC%
