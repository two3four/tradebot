@echo off
title Scalper Dashboard
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.11+ from python.org and tick "Add to PATH".
  pause
  exit /b 1
)

python -c "import MetaTrader5, pandas" >nul 2>nul
if errorlevel 1 (
  echo Installing required packages...
  python -m pip install -r requirements.txt
)

echo.
echo  Make sure MetaTrader 5 is open and logged into your account.
echo  The dashboard opens in your browser at http://127.0.0.1:8765
echo  KEEP THIS WINDOW OPEN - closing it stops the dashboard and any bots it started.
echo.

start "" cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8765"
python dashboard.py
pause
