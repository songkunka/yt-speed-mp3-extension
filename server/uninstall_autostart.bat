@echo off
set "LINK_PATH=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\YT Speed MP3 Server.lnk"

if exist "%LINK_PATH%" (
  del /f /q "%LINK_PATH%"
  echo Removed Startup shortcut.
) else (
  echo Startup shortcut not found.
)

powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*yt-speed-mp3-extension*server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Stopped background server (if running).
pause
