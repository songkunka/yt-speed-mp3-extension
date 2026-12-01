@echo off
cd /d "%~dp0"
python native_host.py --install %*
echo.
echo Setup complete! You do NOT need to keep start_server.bat running anymore.
pause
