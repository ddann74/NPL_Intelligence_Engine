@echo off
rem Starts the NPL commentary filter and opens it in your browser.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Setting up for the first time...
  py -3 -m venv .venv || python -m venv .venv || goto failed
)
echo Checking everything is installed. The first time takes a few minutes...
.venv\Scripts\python -m pip install -q -r requirements.txt -r requirements-speech.txt || echo Could not check for updates, carrying on.
.venv\Scripts\python -c "import fastapi, uvicorn" || goto failed
start "" /min cmd /c "timeout /t 4 /nobreak >nul & start http://localhost:8000"
.venv\Scripts\python -m uvicorn app.main:app --port 8000
goto :eof
:failed
echo Setup failed. It needs the internet the first time, and Python 3.10 or newer: https://www.python.org/downloads/
pause
