@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8000 in your browser. Close this window to stop.
.venv\Scripts\python.exe app.py
goto end
:failed
echo Setup failed. Verify Python is installed and internet access is available.
:end
pause
