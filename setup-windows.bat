@echo off
REM ==================================================================
REM  AfyaScribe - one-time setup for Windows
REM  Double-click this file, or run it in the VS Code terminal:
REM      .\setup-windows.bat
REM ==================================================================
cd /d "%~dp0backend"

echo.
echo [1/4] Creating Python virtual environment (backend\.venv) ...
where py >nul 2>nul
if %errorlevel%==0 (
    py -3.12 -m venv .venv 2>nul || py -3.11 -m venv .venv 2>nul || py -m venv .venv
) else (
    python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: Could not create the virtual environment. Install Python 3.12 from python.org
    echo        and tick "Add python.exe to PATH" during installation.
    pause
    exit /b 1
)

echo.
echo [2/4] Installing Python packages (this can take a few minutes) ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo First attempt failed - retrying with the Windows certificate store ^(fixes SSL errors^) ...
    ".venv\Scripts\python.exe" -m pip install --use-feature=truststore -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Package install failed. Check your internet connection and see README - Troubleshooting.
        pause
        exit /b 1
    )
)

echo.
echo [3/4] Creating backend\.env settings file ...
if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo Created backend\.env  -  open it and paste your ANTHROPIC_API_KEY.
) else (
    echo backend\.env already exists - left unchanged.
)

echo.
echo [4/4] Creating demo data (50 fake Kenyan patients) ...
".venv\Scripts\python.exe" seed.py

echo.
echo ==================================================================
echo  Setup complete!
echo  1. Open backend\.env and paste your ANTHROPIC_API_KEY (optional)
echo  2. Double-click start-afyascribe.bat
echo  3. Open http://localhost:5000 and log in as dr.wanjiku / demo1234
echo ==================================================================
pause
