@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || goto :badpath
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"

if exist "%PY%" goto :ready
if exist ".venv" goto :broken
echo [Prism] Creating a local Python 3.12 environment...
py -3.12 -I -X utf8 -m venv .venv
if errorlevel 1 goto :broken

:ready
set "MODE="
if /i "%~1"=="--no-auto" set "MODE=--no-auto"
"%PY%" -I -X utf8 scripts\check_env.py %MODE%
if "%ERRORLEVEL%"=="10" goto :done
if errorlevel 1 goto :error
"%PY%" -m prism --open %MODE%
if errorlevel 1 goto :error
:done
popd
exit /b 0

:broken
echo [Prism] Check Python 3.12 x64 and the local .venv folder.
:error
echo [Prism] For help, see docs\setup.md
popd
pause
exit /b 1

:badpath
echo [Prism] Cannot open the project folder.
pause
exit /b 1
