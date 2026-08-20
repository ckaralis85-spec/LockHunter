@echo off
setlocal enabledelayedexpansion
REM ===========================================================================
REM  DEVELOPER ONLY - Build EXE.bat  -  DEVELOPER build script (you run this, not the end user)
REM ---------------------------------------------------------------------------
REM  Freezes Lock Hunter into a single standalone  dist\LockHunter.exe  using
REM  PyInstaller. That .exe bundles its own private Python runtime, so it runs
REM  on ANY Windows PC with NOTHING installed - no Python, no pip, no setup.
REM
REM  Ship  dist\LockHunter.exe  to users (drop it in the release zip). They
REM  just double-click it. They never run "Install LockHunter.bat" and never
REM  need Python.
REM
REM  Requirements to BUILD (on THIS machine only):
REM    - Windows (PyInstaller produces a Windows .exe only when run on Windows)
REM    - Python 3.9+ from python.org
REM  Run it from the folder that contains lock_hunter.py:
REM    double-click DEVELOPER ONLY - Build EXE.bat   (or run it from a terminal)
REM ===========================================================================

cd /d "%~dp0"
set "LOG=%~dp0build_exe_log.txt"
echo Lock Hunter - DEVELOPER ONLY - Build EXE.bat > "%LOG%"
echo Started: %DATE% %TIME% >> "%LOG%"

echo.
echo ============================================================
echo    Lock Hunter - building a standalone .exe
echo ============================================================
echo.
echo   NOTE: This is the DEVELOPER build script. If you just want
echo   to USE Lock Hunter, close this window and double-click
echo   LockHunter.exe instead - you do NOT need to build anything.
echo.
choice /c YN /n /m "   Are you the developer building the .exe? [Y/N] "
if errorlevel 2 exit /b 0
echo.

if not exist "lock_hunter.py" (
  echo   ERROR: lock_hunter.py is not in this folder.
  echo   Put DEVELOPER ONLY - Build EXE.bat next to lock_hunter.py and run it again.
  echo.
  echo   RESULT: lock_hunter.py missing >> "%LOG%"
  pause
  exit /b 1
)
REM v7.0.3: the package next to it is now part of the program. Missing, it
REM is only a PyInstaller WARNING - rc stays 0 and the build "succeeds" into
REM an exe that cannot start.
if not exist "lockhunter\version.py" (
  echo   ERROR: the lockhunter\ folder is missing next to lock_hunter.py.
  echo   Extract the whole zip / clone, not just the .py file.
  echo   RESULT: lockhunter package missing >> "%LOG%"
  pause
  exit /b 1
)
if not exist "lockhunter\assets.py" (
  echo   ERROR: lockhunter\assets.py is missing - the embedded icon data.
  echo   Extract the whole zip / clone, not just the .py file.
  echo   RESULT: lockhunter package missing >> "%LOG%"
  pause
  exit /b 1
)
REM v8.0.1: the package has SUB-FOLDERS now. A zip extracted with only the
REM top-level .py files used to get all the way through pip install and a
REM two-minute PyInstaller run before failing. Written as gotos, not as an
REM "if ( ... )" block - see the note further down about cmd.exe ending a
REM block at the first unescaped ")".
if not exist "lockhunter\paths.py" goto :pkg_incomplete
if not exist "lockhunter\gui\dialogs.py" goto :pkg_incomplete
if not exist "lockhunter\marketplaces\probes.py" goto :pkg_incomplete
if not exist "lockhunter\net\transport.py" goto :pkg_incomplete
if not exist "lockhunter\phone\server.py" goto :pkg_incomplete
if not exist "lockhunter\search\ai.py" goto :pkg_incomplete
if not exist "lockhunter\services\lpu_profile.py" goto :pkg_incomplete
if not exist "lockhunter\text\normalise.py" goto :pkg_incomplete
if not exist "lockhunter\walled\bridge.py" goto :pkg_incomplete


REM --- Find Python: py launcher first, then python / python3 on PATH, then a
REM     scan of the usual python.org install folders. ---
set "PYEXE="
py -3 --version >nul 2>&1 && set "PYEXE=py -3"
if not defined PYEXE ( py --version >nul 2>&1 && set "PYEXE=py" )
if not defined PYEXE ( python --version >nul 2>&1 && set "PYEXE=python" )
if not defined PYEXE ( python3 --version >nul 2>&1 && set "PYEXE=python3" )
if not defined PYEXE call :scan_python "%LOCALAPPDATA%\Programs\Python"
if not defined PYEXE call :scan_python "%PROGRAMFILES%"
if not defined PYEXE call :scan_python "%PROGRAMFILES(x86)%"
if not defined PYEXE call :scan_python "%SystemDrive%"
if not defined PYEXE goto :no_python

echo Using Python: %PYEXE%
>>"%LOG%" echo --- python version ---
%PYEXE% --version >>"%LOG%" 2>&1

REM --- Isolated build environment so this never disturbs your system Python. ---
echo Setting up a clean build environment...
>>"%LOG%" echo --- venv ---
if exist ".venv_build" rmdir /s /q ".venv_build"
%PYEXE% -m venv ".venv_build" >>"%LOG%" 2>&1
if errorlevel 1 goto :env_failed
call ".venv_build\Scripts\activate.bat"
REM If activation silently fails, bare `python` below is either missing or
REM the SYSTEM interpreter with none of the dependencies installed - and the
REM import preflight further down would then report a damaged install, which
REM it is not. Say what actually went wrong, here, once.
python --version >>"%LOG%" 2>&1
if errorlevel 1 goto :venv_failed

echo Installing build dependencies (this can take a minute)...
>>"%LOG%" echo --- pip install ---
python -m pip install --upgrade pip >>"%LOG%" 2>&1
REM requests/pillow/openpyxl are RUNTIME deps that must be bundled into the exe;
REM pyinstaller does the freezing.
pip install requests pillow openpyxl pyinstaller pystray >>"%LOG%" 2>&1
if errorlevel 1 goto :dep_failed
REM curl_cffi gives every scraping probe (eBay, marketplaces, Facebook) a
REM real-browser TLS fingerprint so sites serve results instead of bot walls.
REM Best-effort: if it can't install, keep building - the app still works.
set "CURLCFFI_OK="
echo Installing curl_cffi (browser-TLS for reliable searches)...
pip install curl_cffi >>"%LOG%" 2>&1 && set "CURLCFFI_OK=1"
if not defined CURLCFFI_OK echo   NOTE: curl_cffi did not install - searches will hit bot walls more often.

REM --- v8.0.1: the preflight above proves each part of the package EXISTS;
REM     it cannot tell that one of them is DAMAGED. A zero-byte module (an
REM     antivirus emptied it, an extraction was interrupted) imports fine as
REM     far as PyInstaller is concerned: rc stays 0, the warn- file says
REM     nothing, this script prints SUCCESS, and the .exe dies on launch with
REM     "Lock Hunter is missing part of itself". So import the app for real,
REM     once, before spending two minutes freezing it. Importing is
REM     side-effect free - it defines the GUI class but does not start it.
echo Checking the app imports before building...
REM LH_NO_DIALOG keeps a damaged install from stopping this step on a
REM modal message box: everything here goes to the log, so a dialog
REM would look like a frozen build. The exit code is what we read.
set "LH_NO_DIALOG=1"
python -c "import lock_hunter" >>"%LOG%" 2>&1
set "LH_NO_DIALOG="
if errorlevel 1 goto :import_failed

echo Cleaning previous build output...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist LockHunter.spec del /f /q LockHunter.spec

REM --- Icon: prefer a real assets\lpu_icon.ico; otherwise extract the icon
REM     that is EMBEDDED in lock_hunter.py so the .exe still gets the LPU icon
REM     with no assets folder present. Bundle assets\ too if it exists. ---
set "ICON_OPT="
set "DATA_OPT="
if exist "assets" set DATA_OPT=--add-data "assets;assets"
REM Bundle the phone companion page so the built .exe can serve it to phones on
REM the LAN (Phone link feature). Same --add-data mechanism as assets above.
if exist "lockhunter_phone.html" set DATA_OPT=%DATA_OPT% --add-data "lockhunter_phone.html;."
if exist "assets\lpu_icon.ico" (
  set ICON_OPT=--icon "assets\lpu_icon.ico"
) else (
  echo   Extracting the embedded LPU icon...
  python lock_hunter.py --extract-icon "_built_icon.ico" >>"%LOG%" 2>&1
  if exist "_built_icon.ico" (
    set ICON_OPT=--icon "_built_icon.ico"
  ) else (
    echo   NOTE: could not extract the embedded icon; using the default.
    >>"%LOG%" echo icon extract failed - using default
  )
)

echo Building LockHunter.exe (this can take a minute or two)...
>>"%LOG%" echo --- pyinstaller ---
set "CURL_OPT="
if defined CURLCFFI_OK set CURL_OPT=--collect-all curl_cffi
REM Windows version metadata (CompanyName/ProductName/FileVersion) baked into
REM the exe - bare PyInstaller exes WITHOUT a version resource are a classic
REM antivirus / Safe-Browsing false-positive trigger.
python lock_hunter.py --write-version-file "version_info.txt" >>"%LOG%" 2>&1
if not exist "version_info.txt" (
  echo   WARNING: could not write the version resource - the .exe will
  echo   carry no version information, which trips antivirus heuristics.
  echo   See "%LOG%".
)
set "VER_OPT="
if exist "version_info.txt" set VER_OPT=--version-file "version_info.txt"
REM  ONEFILE (default) vs ONEDIR.
REM  --onefile ships a single .exe, but it has to unpack itself into
REM  %TEMP%\_MEIxxxxxx on every launch and delete that folder on exit. If
REM  anything still holds the folder open - antivirus mid-scan, a browser the
REM  app launched, a slow network drive - Windows shows
REM      Failed to remove temporary directory: C:\...\Temp\_MEIxxxxxx
REM  That warning is the bootloader's, not Lock Hunter's, and no code change
REM  can suppress it. --onedir removes the cause entirely: nothing is unpacked
REM  at run time, so there is nothing to clean up (and it starts faster).
REM  The trade-off is that you ship a FOLDER, not one file.
REM  Run this script with the word onedir to build that way:
REM      "DEVELOPER ONLY - Build EXE.bat" onedir
set "PKG_OPT=--onefile"
if /I "%~1"=="onedir" set "PKG_OPT=--onedir"
if /I "%~1"=="onedir" echo Building a ONEDIR (folder) build - no temp unpacking.
REM v7.0.3: the lockhunter package is named EXPLICITLY below rather
REM than left to PyInstaller to discover beside the script. A real
REM build reported "missing module named lockhunter" and still exited
REM 0, producing an .exe that could not start.
pyinstaller %PKG_OPT% --windowed --name LockHunter ^
  --clean --noupx ^
  %VER_OPT% ^
  %ICON_OPT% ^
  %DATA_OPT% ^
  --paths "%~dp0." ^
  --hidden-import lockhunter ^
  --hidden-import lockhunter.version ^
  --hidden-import lockhunter.assets ^
  --hidden-import openpyxl ^
  --hidden-import openpyxl.cell._writer ^
  --hidden-import pystray._win32 ^
  %CURL_OPT% ^
  lock_hunter.py >>"%LOG%" 2>&1
set "PYI_RC=%ERRORLEVEL%"

REM --- v7.0.3: PyInstaller exits 0 when a module is MISSING. It only
REM     writes a warning into build\LockHunter\warn-LockHunter.txt, which
REM     nothing reads - so a build with no lockhunter package "succeeded"
REM     and produced an .exe that died on launch with no icon and no
REM     version data. Read that file and refuse to ship.
REM     Written with gotos, not "if ( ... )" blocks - see the note below
REM     about cmd.exe ending a block at the first unescaped ")".
if not "%PYI_RC%"=="0" goto :skip_bundle_check
if not exist "build\LockHunter\warn-LockHunter.txt" goto :skip_bundle_check
findstr /i /c:"missing module named lockhunter" "build\LockHunter\warn-LockHunter.txt" >nul 2>&1
if errorlevel 1 goto :skip_bundle_check
echo.
echo   ERROR: the build did not include the lockhunter package, so the .exe
echo   would not start. This usually means the lockhunter folder was not
echo   next to lock_hunter.py when the build ran.
echo   Details: build\LockHunter\warn-LockHunter.txt
>>"%LOG%" echo RESULT: lockhunter package was not bundled
set "PYI_RC=97"
:skip_bundle_check

if not "%PYI_RC%"=="0" goto :build_failed
REM  NOTE: this MUST be a goto, not an "if ( ... )" block. Inside a
REM  parenthesised block cmd.exe treats the first unescaped ")" - even one
REM  inside an echo - as the end of the block, so the rest of the block runs
REM  unconditionally. That is exactly what broke the onefile build: it printed
REM  the folder-build message and exited before making the Desktop shortcut.
if /I "%~1"=="onedir" goto :onedir_success
if not exist "dist\LockHunter.exe" goto :build_failed

echo.
echo ============================================================
echo    SUCCESS - built  dist\LockHunter.exe
echo ============================================================
echo.
echo   That single file is the whole program. It runs on any
echo   Windows PC with no Python and no install - just double-click.
echo.
echo   To release it: put  dist\LockHunter.exe  in your zip and
echo   hand that out. Users do NOT need Install LockHunter.bat.
echo.
>>"%LOG%" echo RESULT: success - dist\LockHunter.exe

REM --- Refresh the DEVELOPER Desktop shortcut so it targets THIS fresh build
REM     with the current icon. Sweeps every old Lock Hunter shortcut variant
REM     (that's how duplicates and stale icons happen), then creates ONE
REM     canonical "Lock Hunter.lnk". Same logic as Install LockHunter.bat.
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do set "DESKTOP_DIR=%%D"
if not defined DESKTOP_DIR set "DESKTOP_DIR=%USERPROFILE%\Desktop"
set "EXE_PATH=%~dp0dist\LockHunter.exe"
set "LNK_PATH=%DESKTOP_DIR%\Lock Hunter.lnk"
for %%B in ("%DESKTOP_DIR%" "%USERPROFILE%\Desktop" "%USERPROFILE%\OneDrive\Desktop" "%PUBLIC%\Desktop") do (
  del /f /q "%%~B\Lock Hunter*.lnk" >nul 2>&1
  del /f /q "%%~B\LockHunter*.lnk" >nul 2>&1
)
set "ICON_DIR=%USERPROFILE%\.lockhunter\assets"
if not exist "%ICON_DIR%" mkdir "%ICON_DIR%" >nul 2>&1
REM Content-hash the icon and store it under a NAME THAT CHANGES with the
REM icon (icon_<hash>.ico). Windows caches shortcut icons by PATH, so
REM rewriting the same lpu_icon.ico path keeps showing the OLD cached image;
REM a brand-new path has no cache entry and renders correctly at once.
set "ICOHASH="
for /f %%H in ('powershell -NoProfile -Command "(Get-FileHash -Algorithm MD5 'assets\lpu_icon.ico').Hash.Substring(0,8).ToLower()" 2^>nul') do set "ICOHASH=%%H"
if defined ICOHASH (
  set "ICON_FILE=%ICON_DIR%\icon_%ICOHASH%.ico"
) else (
  set "ICON_FILE=%ICON_DIR%\lpu_icon.ico"
)
del /f /q "%ICON_DIR%\icon_*.ico" >nul 2>&1
copy /y "assets\lpu_icon.ico" "%ICON_FILE%" >nul 2>&1
REM keep the legacy path fresh too, for any old shortcut still aimed at it
copy /y "assets\lpu_icon.ico" "%ICON_DIR%\lpu_icon.ico" >nul 2>&1
set "ICON_ARG="
if exist "%ICON_FILE%" set "ICON_ARG=$s.IconLocation='%ICON_FILE%,0';"
powershell -NoProfile -Command "$w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut('%LNK_PATH%'); $s.TargetPath='%EXE_PATH%'; $s.WorkingDirectory='%~dp0dist'; %ICON_ARG% $s.Save()"
powershell -NoProfile -Command "ie4uinit.exe -show" >nul 2>&1
if exist "%LNK_PATH%" echo   Desktop shortcut refreshed - new icon, points at this build.

REM open the dist folder so the exe is right there
start "" "%~dp0dist"
pause
exit /b 0


REM --------------------------------------------------- onedir build finished
:onedir_success
if not exist "dist\LockHunter\LockHunter.exe" goto :build_failed
echo.
echo ============================================================
echo    SUCCESS - built the FOLDER build in  dist\LockHunter
echo ============================================================
echo.
echo   This build unpacks nothing at run time, so it never shows
echo   the "Failed to remove temporary directory" warning and it
echo   starts faster.
echo.
echo   Ship the WHOLE  dist\LockHunter  folder, zipped.
echo   LockHunter.exe on its own will NOT run.
echo.
>>"%LOG%" echo RESULT: success - onedir build in dist\LockHunter
start "" "%~dp0dist"
pause
exit /b 0


REM ------------------------------------------------------------------ helpers
:scan_python
REM %1 = folder to search for python.exe (one level deep, newest wins).
REM v7.0.2: the found folder is PREPENDED TO PATH and PYEXE=python (like
REM Install LockHunter.bat does) instead of storing the full path - an
REM unquoted "C:\Program Files\Python312\python.exe" or a user name with a
REM space broke every later %PYEXE% call ("C:\Program" is not recognized).
if defined PYEXE goto :eof
if not exist "%~1" goto :eof
for /f "delims=" %%D in ('dir /b /ad /o-n "%~1\Python*" 2^>nul') do (
  if exist "%~1\%%D\python.exe" (
    set "PATH=%~1\%%D;%~1\%%D\Scripts;%PATH%"
    set "PYEXE=python"
    goto :eof
  )
)
if exist "%~1\python.exe" (
  set "PATH=%~1;%~1\Scripts;%PATH%"
  set "PYEXE=python"
)
goto :eof


REM ------------------------------------------------------------------ failures
:no_python
echo.
echo ============================================================
echo    PYTHON IS NOT INSTALLED ON THIS (BUILD) COMPUTER
echo ============================================================
echo.
echo   DEVELOPER ONLY - Build EXE.bat needs Python 3 to FREEZE the .exe. This is a
echo   one-time requirement on YOUR build machine only - the .exe
echo   it produces needs no Python at all.
echo.
echo   Install Python 3 from  https://www.python.org/downloads/
echo   (tick "Add python.exe to PATH" on the first screen), open a
echo   NEW window, and run DEVELOPER ONLY - Build EXE.bat again.
echo.
>>"%LOG%" echo RESULT: Python not found
choice /c YN /n /m "    Open the Python download page now? [Y/N] "
if not errorlevel 2 start "" "https://www.python.org/downloads/"
echo.
pause
exit /b 1

:pkg_incomplete
echo.
echo   ERROR: the lockhunter folder is incomplete - one of its sub-folders
echo   is missing. It must contain net, text, marketplaces, phone, walled,
echo   search, services and gui as well as the .py files at the top level.
echo   Extract the whole zip / clone, not just part of it.
>>"%LOG%" echo RESULT: lockhunter package incomplete
pause
exit /b 1

:venv_failed
echo.
echo   ERROR: the virtual environment was created but could not be
echo   activated - "python" is not on PATH inside it. Nothing is wrong
echo   with Lock Hunter; this Python installation cannot build from here.
echo   Reinstalling Python from python.org with "Add python.exe to PATH"
echo   ticked is the usual fix.
>>"%LOG%" echo RESULT: venv activation failed - python not on PATH
start "" "%LOG%"
pause
exit /b 1

:import_failed
echo.
echo   ERROR: the app does not import, so freezing it would produce an .exe
echo   that cannot start. Every part of the lockhunter folder is present but
echo   at least one of them is damaged, or a dependency did not install.
echo   The log has been opened - its last lines say which.
>>"%LOG%" echo RESULT: import lock_hunter failed - not building
start "" "%LOG%"
pause
exit /b 1

:env_failed
echo.
echo   ERROR: could not create the build virtual environment.
echo   The log has been opened - it usually shows why.
>>"%LOG%" echo RESULT: venv creation failed
start "" "%LOG%"
pause
exit /b 1

:dep_failed
echo.
echo   ERROR: could not install the build dependencies (pip).
echo   The log has been opened - check your internet connection.
>>"%LOG%" echo RESULT: dependency install failed
start "" "%LOG%"
pause
exit /b 1

:build_failed
echo.
echo   ERROR: PyInstaller did not produce dist\LockHunter.exe.
echo   The log has been opened - please review or send it over.
>>"%LOG%" echo RESULT: pyinstaller build failed (rc=%PYI_RC%)
start "" "%LOG%"
pause
exit /b 1
