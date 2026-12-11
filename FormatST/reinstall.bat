@echo off
rem ============================================================
rem  Reinstalls the "Format ST Code" button: cleans ALL targets
rem  (the same files uninstall.bat removes) and then runs
rem  install.bat. One double-click instead of uninstall+install.
rem  Requires administrator rights (auto-elevates via UAC).
rem  NOTE: keep this file ASCII-only (cmd.exe does not understand
rem  UTF-8).
rem ============================================================

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator rights...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

setlocal EnableDelayedExpansion

rem Known FormatST files in the target dirs (incl. legacy names)
set "FILES=config.json format.ico format_active.py format_st.py stfmt.py stfmt_codedys.py stfmt_ui.py settings_dialog.py dump_not_formatted.py STParserNet.dll Antlr4.Runtime.Standard.dll"
rem engine package folder (v1.19.0+); also legacy single-file stfmt.py above
set "DIRS=stfmt"

rem --- 1) every CODESYS installation ---
for /d %%D in ("C:\Program Files (x86)\CODESYS 3.5*") do (
    if exist "%%D\CODESYS\Script Commands\config.json" (
        echo Cleaning: %%D\CODESYS\Script Commands
        call :clean "%%D\CODESYS\Script Commands"
    )
)

rem --- 2) user profile ---
set "DST=%LocalAppData%\CODESYS\Script Commands"
if exist "!DST!\config.json" (
    echo Cleaning: !DST!
    call :clean "!DST!"
)

rem --- 3) ScriptDir ---
set "SD=%LocalAppData%\CODESYS\ScriptDir"
if exist "!SD!\format_active.py" (
    echo Cleaning: !SD!
    call :clean "!SD!"
)

echo.
echo Clean done. Running install...
echo.
call "%~dp0install.bat"
exit /b 0

rem :clean <dir> - removes all known FormatST files from <dir>
:clean
for %%F in (%FILES%) do (
    del /Q "%~1\%%F" >nul 2>&1
)
for %%D in (%DIRS%) do (
    if exist "%~1\%%D" rmdir /S /Q "%~1\%%D" >nul 2>&1
)
goto :eof
