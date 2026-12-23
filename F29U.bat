@echo off
rem -----------------------------------------------------------------------
rem F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
rem -----------------------------------------------------------------------
rem F29U - builds the Sound Blaster copy of F29 Retaliator and runs it in DOSBox Staging.
rem   F29U.bat            build the copy if there is none yet, then ask whether to start DOSBox
rem   F29U.bat build      build again, then ask whether to start DOSBox
rem   F29U.bat run        start the copy at once (builds it first if there is none yet)
rem   F29U.bat speaker    run the copy without a Sound Blaster (PC speaker, as the original)
rem Folders next to this file: game\     the PC (DOS) game files (X.EXE, RETAL.00, RETAL.01, ...)
rem                            fmtowns\  the FM Towns CD image (.cue / .ccd / .img / .iso / .bin)
rem The copy is written to work\RETAL - the files in game\ are never changed.
rem Environment: DOSBOX = path to dosbox.exe, F29_CYCLES = DOSBox cycles (default 10000).
rem Building needs only Python 3.11+, no extra packages.
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "PY="
for %%P in (python\python.exe .venv\Scripts\python.exe python "py -3" "py -3.13" "py -3.12" "py -3.11") do if not defined PY call :trypy %%P
if not defined PY (
    echo Python 3.11+ not found. Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^).
    pause
    exit /b 1
)

if not defined DOSBOX if exist "%ProgramFiles%\DOSBox Staging\dosbox.exe" set "DOSBOX=%ProgramFiles%\DOSBox Staging\dosbox.exe"
if not defined DOSBOX if exist "%LOCALAPPDATA%\Programs\DOSBox Staging\dosbox.exe" set "DOSBOX=%LOCALAPPDATA%\Programs\DOSBox Staging\dosbox.exe"
if not defined DOSBOX for /f "delims=" %%D in ('where dosbox 2^>nul') do if not defined DOSBOX set "DOSBOX=%%D"
if not defined F29_CYCLES set "F29_CYCLES=10000"

set "MODE=%~1"
if /i "%MODE%"=="build" goto build
if /i "%MODE%"=="speaker" goto run
if exist "work\f29u_dosbox.conf" if exist "work\RETAL\X.EXE" goto run

:build
%PY% -I patch\build.py --copy game fmtowns work --cycles %F29_CYCLES%
if errorlevel 1 (
    echo.
    echo Build failed - see the messages above.
    pause
    exit /b 1
)

:run
if not exist "work\f29u_dosbox.conf" (
    echo No game copy yet - run: F29U.bat build
    pause
    exit /b 1
)
if not defined DOSBOX (
    echo.
    echo The game copy is ready in work\RETAL, but DOSBox Staging was not found.
    echo Install it from https://www.dosbox-staging.org/ or set DOSBOX to the path of dosbox.exe,
    echo then run F29U.bat again. Config file: work\f29u_dosbox.conf
    pause
    exit /b 1
)
if /i "%MODE%"=="run" goto start
if /i "%MODE%"=="speaker" goto start
echo.
echo The patched copy is ready in work\RETAL.
choice /c YN /m "Start the game in DOSBox now"
if errorlevel 2 (
    echo Start it later with: F29U.bat run   ^(or F29U.bat speaker without the Sound Blaster^)
    exit /b 0
)

:start
cd /d "%~dp0work"
if /i "%MODE%"=="speaker" (
    start "" "%DOSBOX%" -noprimaryconf -nolocalconf -conf "f29u_speaker_dosbox.conf"
    exit /b 0
)
start "" "%DOSBOX%" -noprimaryconf -nolocalconf -conf "f29u_dosbox.conf"
exit /b 0

:trypy
if /i "%~1"=="python\python.exe" if not exist "%~1" exit /b 0
if /i "%~1"==".venv\Scripts\python.exe" if not exist "%~1" exit /b 0
%~1 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=%~1"
exit /b 0
