@echo off
setlocal enabledelayedexpansion
title Ashapura Jewels - Mobile Phone Access
echo ====================================================================
echo       ASHAPURA JEWELS - MOBILE PHONE ACCESS SETUP
echo ====================================================================
echo.

cd /d "%~dp0"

netstat -ano | findstr ":5000" | findstr "LISTENING" >nul 2>&1
if errorlevel 1 (
  echo Starting Ashapura server on 0.0.0.0:5000 ...
  start "Ashapura Jewels" /min cmd /c "cd /d ""%~dp0"" && python app.py"
  timeout /t 3 /nobreak >nul
) else (
  echo Server is already running on port 5000!
)

echo.
echo Detecting your computer's Local IP address:
echo --------------------------------------------------------------------
for /f "tokens=4" %%a in ('route print 0.0.0.0 ^| findstr "0.0.0.0" ^| findstr /v "Persistent"') do (
  if not "%%a"=="" set "LOCAL_IP=%%a"
)

if "%LOCAL_IP%"=="" (
  for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4" ^| findstr /v "127.0.0.1"') do (
    set "LOCAL_IP=%%a"
    set "LOCAL_IP=!LOCAL_IP: =!"
    goto :found_ip
  )
)

:found_ip
echo.
echo [1] On your mobile phone, connect to the SAME Wi-Fi network as this PC.
echo.
echo [2] Open Chrome / Safari / Edge on your phone and open:
echo.
echo     Customer Store: http://%LOCAL_IP%:5000
echo.
echo     Admin Panel:    http://%LOCAL_IP%:5000/admin
echo.
echo --------------------------------------------------------------------
echo Default Admin Credentials:
echo   Username: admin
echo   Password: ashapura123
echo ====================================================================
echo.
pause
