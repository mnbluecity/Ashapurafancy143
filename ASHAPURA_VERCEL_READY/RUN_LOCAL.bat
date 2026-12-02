@echo off
setlocal enabledelayedexpansion
title Ashapura Jewels - Local Development Server
cd /d "%~dp0"

echo ====================================================================
echo        ASHAPURA JEWELS - LOCAL DEVELOPMENT LAUNCHER
echo ====================================================================
echo.

:: 1. Check Python
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in your system PATH.
    echo Please install Python 3.9+ from https://www.python.org/
    pause
    exit /b 1
)

:: 2. Activate virtual environment if present
if exist "venv\Scripts\activate.bat" (
    echo [*] Activating local virtual environment (venv)...
    call "venv\Scripts\activate.bat"
) else if exist ".venv\Scripts\activate.bat" (
    echo [*] Activating local virtual environment (.venv)...
    call ".venv\Scripts\activate.bat"
)

:: 3. Configure local development environment
set "FLASK_ENV=development"
set "FLASK_DEBUG=1"
set "PORT=5000"

echo.
echo [*] Local SQLite database: data\ashapura.db
echo [*] Local image storage:   uploads\
echo [*] Server URL:            http://127.0.0.1:5000/
echo [*] Admin Panel URL:       http://127.0.0.1:5000/admin
echo.
echo ====================================================================
echo Starting Flask server... (Press Ctrl+C to stop)
echo ====================================================================
echo.

:: 4. Open default browser after 2 seconds in background
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:5000/"

:: 5. Launch application
python app.py

pause
