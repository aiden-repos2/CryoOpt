@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
pushd "%~dp0"
set "CRYOOPT_TRIAL_PY=-3.12"
py -3.12 -c "from tools.windows.trial_results import validate_host; validate_host()" >nul 2>nul
if not errorlevel 1 goto run
set "CRYOOPT_TRIAL_PY=-3.13"
py -3.13 -c "from tools.windows.trial_results import validate_host; validate_host()" >nul 2>nul
if not errorlevel 1 goto run
echo Use Windows x64 with 64-bit Python 3.12 or 3.13 and the Python launcher.
set "CRYOOPT_TRIAL_EXIT=2"
goto finish
:run
py %CRYOOPT_TRIAL_PY% -m tools.windows.run_trial %*
set "CRYOOPT_TRIAL_EXIT=%ERRORLEVEL%"
:finish
popd
if not defined CI pause
exit /b %CRYOOPT_TRIAL_EXIT%
