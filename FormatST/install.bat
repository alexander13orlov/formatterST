@echo off
rem ============================================================
rem  Installs the "Format ST Code" button (v1.3.0) into EVERY
rem  installed CODESYS 3.5 version found on this machine.
rem  Requires administrator rights (auto-elevates via UAC).
rem  NOTE: keep this file ASCII-only (cmd.exe does not understand UTF-8).
rem ============================================================

rem --- self-elevate if not admin ---
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator rights...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

setlocal EnableDelayedExpansion
set "SRC=%~dp0"

rem --- sanity check: source files present ---
if not exist "%SRC%config.json"             goto :err
if not exist "%SRC%format.ico"              goto :err
if not exist "%SRC%format_active.py"        goto :err
if not exist "%SRC%stfmt.py"                goto :err
if not exist "%SRC%settings_dialog.py"      goto :err
if not exist "%SRC%dump_not_formatted.py"   goto :err
if not exist "%SRC%STParserNet.dll"         goto :err
if not exist "%SRC%Antlr4.Runtime.Standard.dll" goto :err

set FOUND=0

rem --- 1) every CODESYS installation: C:\Program Files (x86)\CODESYS <ver>\CODESYS ---
for /d %%D in ("C:\Program Files (x86)\CODESYS 3.5*") do (
    if exist "%%D\CODESYS\Common\CODESYS.exe" (
        call :install "%%D\CODESYS\Script Commands"
        set /a FOUND+=1
    )
)

rem --- 2) user profile (no admin needed, some builds read it too) ---
set "DST=%LocalAppData%\CODESYS\Script Commands"
call :install "!DST!"

rem --- 3) ScriptDir: Tools - Scripting - Scripts menu (SP9 and later) ---
set "SD=%LocalAppData%\CODESYS\ScriptDir"
if not exist "!SD!" mkdir "!SD!"
copy /Y "%SRC%format_active.py"   "!SD!\" >nul || goto :err
copy /Y "%SRC%stfmt.py"           "!SD!\" >nul || goto :err
copy /Y "%SRC%settings_dialog.py" "!SD!\" >nul || goto :err
copy /Y "%SRC%dump_not_formatted.py" "!SD!\" >nul || goto :err
call :dll "!SD!"
copy /Y "%SRC%Antlr4.Runtime.Standard.dll" "!SD!\" >nul || goto :err

echo.
echo Installed into %FOUND% CODESYS installation(s), plus user profile and ScriptDir.
echo Restart CODESYS, then: Tools - Customize - ScriptEngine Commands -
echo "Format ST Code" - drag it to a toolbar.
echo Alternative: Tools - Scripting - Scripts - format_active.py
echo.
echo NOTE: v1.3 engine (stfmt.py) loads the ANTLR parser DLLs from its own
echo folder; keep stfmt.py, settings_dialog.py and the two DLLs together.
pause
goto :eof

:install
echo Installing into: %~1
if not exist "%~1" mkdir "%~1"
copy /Y "%SRC%config.json"      "%~1\" >nul || goto :err
copy /Y "%SRC%format.ico"       "%~1\" >nul || goto :err
copy /Y "%SRC%format_active.py" "%~1\" >nul || goto :err
copy /Y "%SRC%stfmt.py"         "%~1\" >nul || goto :err
copy /Y "%SRC%settings_dialog.py" "%~1\" >nul || goto :err
copy /Y "%SRC%dump_not_formatted.py" "%~1\" >nul || goto :err
call :dll "%~1"
copy /Y "%SRC%Antlr4.Runtime.Standard.dll" "%~1\" >nul || goto :err
goto :eof

rem :dll <dest dir>
:dll
copy /Y "%SRC%STParserNet.dll" "%~1\" >nul || goto :err
goto :eof

:err
echo.
echo COPY ERROR. Make sure config.json, format.ico, format_active.py,
echo stfmt.py, settings_dialog.py, STParserNet.dll and
echo Antlr4.Runtime.Standard.dll are next to install.bat.
pause
exit /b 1
