@echo off
rem Тесты форматтера. Python — системный (python в PATH) или через PY=C:\path\python.exe
if "%PY%"=="" set PY=python
set DIR=%~dp0
if "%DIR:~-1%"=="\" set DIR=%DIR:~0,-1%
echo ================= test_stfmt.py ================
%PY% "%DIR%\test_stfmt.py"
echo EXIT=%ERRORLEVEL%
echo ================= test_corpus_fmt.py ================
%PY% "%DIR%\test_corpus_fmt.py"
echo EXIT=%ERRORLEVEL%
echo ================= test_decl_corpus.py ================
%PY% "%DIR%\test_decl_corpus.py"
echo EXIT=%ERRORLEVEL%
echo ================= settings_dialog.py --selftest ================
%PY% "%DIR%\settings_dialog.py" --selftest
echo EXIT=%ERRORLEVEL%
