@echo off
REM ============================================================
REM  Lock Hunter - package a release for GitHub
REM
REM  Makes a clean, versioned zip of the finished program, ready
REM  to attach to a GitHub Release: LockHunter.exe + every guide
REM  (README.txt, README.md, HOW-TO-INSTALL.md, PHONE-LIVE-SEARCH.md,
REM  PHOTO-SCRUB.md, DISCLAIMER.md, LICENSE) + the chrome-extension
REM  folder the walled-sites feature needs (v7.0.2 - the zip used to
REM  hold ONLY the exe and README.txt, so every "in this zip" pointer
REM  in README.txt was wrong and exe users had no extension folder).
REM  It also prints the exe's SHA-256 for the release notes.
REM  GitHub also serves the raw .exe fine, so attaching either the
REM  .exe or this .zip works.
REM
REM  Run "DEVELOPER ONLY - Build EXE.bat" FIRST so that
REM  dist\LockHunter.exe exists.
REM
REM  To publish:
REM    1. Run this script (creates LockHunter-v#.#.#.zip here).
REM    2. On GitHub: Releases -> Draft a new release -> pick a tag
REM       that matches the version (e.g. v#.#.#) -> attach
REM       dist\LockHunter.exe (and/or this zip) -> Publish.
REM  The in-app update check reads the latest release tag from
REM  GitHub, so no separate version file is needed.
REM ============================================================
setlocal
cd /d "%~dp0"

REM --- read the version (VERSION = "x.y.z") ---
REM  v7.0.3: the number moved into lockhunter\version.py so there is
REM  exactly one of it. lock_hunter.py imports it from there.
set "VER="
for /f "tokens=2 delims== " %%A in ('findstr /b /c:"VERSION = " lockhunter\version.py 2^>nul') do set "VER=%%~A"
REM  Check BEFORE stripping quotes. "set VER=%VER:"=%" on an UNDEFINED
REM  variable is not an empty expansion - cmd leaves the text as-is, so
REM  the next line became  if "%VER:"=%"==""  and died with
REM  '="=="" ( was unexpected at this time' instead of printing the
REM  message below. Latent since before the refactor: findstr had never
REM  failed until the version moved to its own file.
if not defined VER (
  echo.
  echo   Could not read VERSION from lockhunter\version.py
  echo   Run this from the folder that holds lock_hunter.py and the
  echo   lockhunter folder. You are in:
  echo      %CD%
  echo.
  pause & exit /b 1
)
set "VER=%VER:"=%"

if not exist "dist\LockHunter.exe" (
  echo.
  echo   ERROR: dist\LockHunter.exe was not found.
  echo   Run "DEVELOPER ONLY - Build EXE.bat" first, then run this again.
  echo.
  pause & exit /b 1
)

set "NAME=LockHunter-v%VER%"
echo Packaging %NAME%.zip  (LockHunter.exe + guides + LICENSE + chrome-extension)...

set "PS1=%TEMP%\lockhunter_pack.ps1"
set "OUTZIP=%~dp0%NAME%.zip"

> "%PS1%" echo $ErrorActionPreference = 'Stop'
>>"%PS1%" echo $src = '%~dp0'
>>"%PS1%" echo $out = '%OUTZIP%'
>>"%PS1%" echo if (Test-Path $out) { Remove-Item $out -Force }
>>"%PS1%" echo $stage = Join-Path $env:TEMP 'lockhunter_stage'
>>"%PS1%" echo if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
>>"%PS1%" echo New-Item -ItemType Directory -Path $stage ^| Out-Null
>>"%PS1%" echo Copy-Item (Join-Path $src 'dist\LockHunter.exe') $stage -Force
>>"%PS1%" echo foreach ($f in @('README.txt','README.md','HOW-TO-INSTALL.md','PHONE-LIVE-SEARCH.md','PHOTO-SCRUB.md','DISCLAIMER.md','LICENSE','WAKE-FOR-SCRUB.bat')) { if (Test-Path (Join-Path $src $f)) { Copy-Item (Join-Path $src $f) $stage -Force } else { Write-Host ('  (missing, skipped: ' + $f + ')') } }
>>"%PS1%" echo if (Test-Path (Join-Path $src 'chrome-extension')) { Copy-Item (Join-Path $src 'chrome-extension') (Join-Path $stage 'chrome-extension') -Recurse -Force } else { Write-Host '  (missing, skipped: chrome-extension folder)' }
>>"%PS1%" echo Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $out -Force
>>"%PS1%" echo Remove-Item $stage -Recurse -Force
>>"%PS1%" echo $sha = (Get-FileHash (Join-Path $src 'dist\LockHunter.exe') -Algorithm SHA256).Hash.ToLower()
>>"%PS1%" echo Write-Host ('LockHunter.exe SHA-256: ' + $sha)
>>"%PS1%" echo Set-Content -Path (Join-Path $src 'dist\LockHunter.exe.sha256.txt') -Value ($sha + '  LockHunter.exe')
>>"%PS1%" echo Write-Host ('Created: ' + $out)

powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%"
set "RC=%ERRORLEVEL%"
del /f /q "%PS1%" >nul 2>&1

if not "%RC%"=="0" (
  echo.
  echo FAILED to package the release ^(error %RC%^).
) else (
  echo.
  echo Done. Attach this file to a GitHub Release:
  echo   %OUTZIP%
  echo ^(or just attach dist\LockHunter.exe directly^).
  echo The exe's SHA-256 was printed above and saved next to it as
  echo dist\LockHunter.exe.sha256.txt - paste it into the release notes.
)
pause
endlocal
