@echo off
chcp 65001 >nul
setlocal
set "INSTALL_DIR=%LOCALAPPDATA%\YTSpeedMP3"
set "LINK_PATH=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\YT Speed MP3 Server.lnk"

echo Stopping background server...
taskkill /F /IM yt-speed-mp3-server.exe >nul 2>&1

if exist "%LINK_PATH%" (
  del /f /q "%LINK_PATH%"
  echo Removed Startup shortcut.
)

if exist "%INSTALL_DIR%" (
  rmdir /S /Q "%INSTALL_DIR%"
  echo Removed "%INSTALL_DIR%".
)

echo.
echo Uninstalled completely. (You can also remove the extension in chrome://extensions/)
pause
