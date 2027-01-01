@echo off
rem Starts the NPL commentary filter and opens it in your browser.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Setting up for the first time...
  py -3 -m venv .venv || python -m venv .venv || goto failed
  .venv\Scripts\python -m pip install -q -r requirements.txt || goto failed
)
start "" /min cmd /c "timeout /t 4 /nobreak >nul & start http://localhost:8000"
.venv\Scripts\python -m uvicorn app.main:app --port 8000
goto :eof
:failed
echo Setup failed. Python 3.10 or newer is needed: https://www.python.org/downloads/
pause
