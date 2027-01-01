@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" || goto :python
  py -3 -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" || goto :python
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-index -r requirements.txt >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto :fail
)
if not exist "frontend\dist\index.html" (
  pushd frontend
  call npm ci || goto :fail
  call npm run build || goto :fail
  popd
)
echo Open http://127.0.0.1:8765 in your browser.
".venv\Scripts\python.exe" -m repolens
exit /b %errorlevel%
:python
echo Python 3.11 or newer is required. Install it from python.org or recreate an old virtual environment.
pause
exit /b 1
:fail
echo Setup failed. See README.ru.md for manual installation instructions.
pause
exit /b 1
