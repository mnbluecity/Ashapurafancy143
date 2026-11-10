@echo off
setlocal
set "ROOT=%~dp0"
set "PORT=5000"
set "PATH_PART=%~1"
if "%PATH_PART%"=="" set "PATH_PART=/"
set "URL=http://127.0.0.1:%PORT%%PATH_PART%"

cd /d "%ROOT%"

netstat -ano | findstr ":5000" | findstr "LISTENING" >nul 2>&1
if errorlevel 1 (
  echo Starting Ashapura Jewels on 0.0.0.0:5000 ...
  start "Ashapura Jewels" /min cmd /c "cd /d ""%ROOT%"" && python app.py"
  timeout /t 2 /nobreak >nul
)

start "" "%URL%"
endlocal
