@echo off
setlocal
pushd "%~dp0"
wsl.exe -d Ubuntu-22.04 -- bash scripts/sim_wsl.sh start %*
set "result=%ERRORLEVEL%"
popd
if not "%result%"=="0" pause
exit /b %result%
