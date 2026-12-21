@echo off
setlocal
powershell.exe -NoProfile -STA -File "%~dp0Resume.ps1" -PrepareOnly
set result=%errorlevel%
if not "%result%"=="0" pause
exit /b %result%
