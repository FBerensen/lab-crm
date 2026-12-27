@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
title LabCRM Demo
if not exist "demo\launch.py" goto unpack
if exist "runtime\python.exe" goto ready

echo Это исходный код. Для запуска без установки скачайте LabCRM-Windows-x64 из GitHub Actions.
echo https://github.com/FBerensen/lab-crm/actions/workflows/ci.yml
echo Для сборки из исходников нужны Python 3.12 или 3.13, Node.js 24 и интернет.
where node >nul 2>nul || goto failed
where npm.cmd >nul 2>nul || goto failed
if exist "demo\.venv\Scripts\python.exe" goto packages
where py >nul 2>nul
if errorlevel 1 (
  python -m venv "demo\.venv" || goto failed
) else (
  py -3 -m venv "demo\.venv" || goto failed
)
:packages
"demo\.venv\Scripts\python.exe" -m pip install --only-binary=:all: --require-hashes -r demo\requirements.txt || goto failed
"demo\.venv\Scripts\python.exe" -B -X utf8 -c "import start; start.setup_frontend()" || goto failed
call npm.cmd --prefix frontend run build || goto failed
set "DEMO_PY=demo\.venv\Scripts\python.exe"
goto launch

:ready
set "DEMO_PY=runtime\python.exe"
:launch
if not exist "frontend\dist\index.html" goto unpack
if not exist "backend\manage.py" goto unpack
if /I "%~1"=="--check" goto check
if /I "%~1"=="--check-wifi" goto checkwifi
set "DEMO_MODE="
if /I "%~1"=="--wifi" set "DEMO_MODE=--wifi"
"%DEMO_PY%" -I -B -X utf8 demo\launch.py %DEMO_MODE%
if errorlevel 1 goto failed
exit /b 0

:check
"%DEMO_PY%" -I -B -X utf8 demo\launch.py --check
exit /b %errorlevel%

:checkwifi
"%DEMO_PY%" -I -B -X utf8 demo\launch.py --check-wifi
exit /b %errorlevel%

:unpack
echo Нажмите правой кнопкой на ZIP, выберите «Извлечь все» и запустите Demo.bat в извлечённой папке.
:failed
echo Запуск не удался. Проверьте сообщение выше и откройте README.
if /I not "%~1"=="--check" if /I not "%~1"=="--check-wifi" pause
exit /b 1
