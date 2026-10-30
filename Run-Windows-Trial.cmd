@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
pushd "%~dp0"
set "CRYOOPT_TRIAL_PY=-3.12"
py -3.12 -V >nul 2>nul
if not errorlevel 1 goto run
set "CRYOOPT_TRIAL_PY=-3.13"
py -3.13 -V >nul 2>nul
if not errorlevel 1 goto run
echo Install 64-bit Python 3.12 or 3.13 with the Python launcher first.
set "CRYOOPT_TRIAL_EXIT=2"
goto finish
:run
py %CRYOOPT_TRIAL_PY% -m tools.windows.run_trial %*
set "CRYOOPT_TRIAL_EXIT=%ERRORLEVEL%"
:finish
popd
if not defined CI pause
exit /b %CRYOOPT_TRIAL_EXIT%
