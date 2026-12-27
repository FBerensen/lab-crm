@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if /I "%~1"=="--check" goto check
call Demo.bat --wifi
exit /b %errorlevel%

:check
call Demo.bat --check-wifi
exit /b %errorlevel%
