@echo off
REM Start the AfyaScribe server. Keep this window open while you use the app.
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" (
    echo Please run setup-windows.bat first.
    pause
    exit /b 1
)
start "" http://localhost:5000
".venv\Scripts\python.exe" run.py
pause
