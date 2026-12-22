@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" ".venv\Scripts\python.exe" -m prism stop
if errorlevel 1 pause
popd
endlocal
