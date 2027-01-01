@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
if not exist "frontend\dist\index.html" (
  pushd frontend
  call npm ci || goto :fail
  call npm run build || goto :fail
  popd
)
echo Open http://127.0.0.1:8765 in your browser.
".venv\Scripts\python.exe" -m repolens
exit /b %errorlevel%
:fail
echo Setup failed. See README.ru.md for manual installation instructions.
pause
exit /b 1
