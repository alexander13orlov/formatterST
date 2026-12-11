@echo off
rem ============================================================
rem  Uninstalls the "Format ST Code" button from ALL CODESYS
rem  installations and user profile. Requires administrator
rem  rights (auto-elevates via UAC).
rem  NOTE: keep this file ASCII-only.
rem ============================================================

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator rights...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

setlocal EnableDelayedExpansion

rem --- 1) every CODESYS installation ---
for /d %%D in ("C:\Program Files (x86)\CODESYS 3.5*") do (
    if exist "%%D\CODESYS\Script Commands\config.json" (
        echo Removing from: %%D\CODESYS\Script Commands
        del /Q "%%D\CODESYS\Script Commands\config.json"
        del /Q "%%D\CODESYS\Script Commands\format.ico"
        del /Q "%%D\CODESYS\Script Commands\format_active.py"
        del /Q "%%D\CODESYS\Script Commands\stfmt_codedys.py"
        del /Q "%%D\CODESYS\Script Commands\stfmt_ui.py"
        del /Q "%%D\CODESYS\Script Commands\format_st.py"
        del /Q "%%D\CODESYS\Script Commands\stfmt.py"
        if exist "%%D\CODESYS\Script Commands\stfmt" rmdir /S /Q "%%D\CODESYS\Script Commands\stfmt"
        del /Q "%%D\CODESYS\Script Commands\settings_dialog.py"
        del /Q "%%D\CODESYS\Script Commands\STParserNet.dll"
        del /Q "%%D\CODESYS\Script Commands\Antlr4.Runtime.Standard.dll"
    )
)

rem --- 2) user profile ---
set "DST=%LocalAppData%\CODESYS\Script Commands"
if exist "!DST!\config.json" (
    echo Removing from: !DST!
    del /Q "!DST!\config.json"      >nul 2>&1
    del /Q "!DST!\format.ico"       >nul 2>&1
    del /Q "!DST!\format_active.py" >nul 2>&1
    del /Q "!DST!\stfmt_codedys.py" >nul 2>&1
    del /Q "!DST!\stfmt_ui.py"      >nul 2>&1
    del /Q "!DST!\format_st.py"     >nul 2>&1
    del /Q "!DST!\stfmt.py"         >nul 2>&1
    if exist "!DST!\stfmt" rmdir /S /Q "!DST!\stfmt" >nul 2>&1
    del /Q "!DST!\settings_dialog.py" >nul 2>&1
    del /Q "!DST!\STParserNet.dll"  >nul 2>&1
    del /Q "!DST!\Antlr4.Runtime.Standard.dll" >nul 2>&1
)

rem --- 3) ScriptDir ---
set "SD=%LocalAppData%\CODESYS\ScriptDir"
if exist "!SD!\format_active.py" (
    echo Removing from: !SD!
    del /Q "!SD!\format_active.py" >nul 2>&1
    del /Q "!SD!\stfmt_codedys.py" >nul 2>&1
    del /Q "!SD!\stfmt_ui.py"      >nul 2>&1
    del /Q "!SD!\format_st.py"     >nul 2>&1
    del /Q "!SD!\stfmt.py"         >nul 2>&1
    if exist "!SD!\stfmt" rmdir /S /Q "!SD!\stfmt" >nul 2>&1
    del /Q "!SD!\settings_dialog.py" >nul 2>&1
    del /Q "!SD!\STParserNet.dll"  >nul 2>&1
    del /Q "!SD!\Antlr4.Runtime.Standard.dll" >nul 2>&1
)

echo.
echo Uninstalled. Restart CODESYS and remove the button from
echo Tools - Customize - Toolbars if it was added there.
pause
