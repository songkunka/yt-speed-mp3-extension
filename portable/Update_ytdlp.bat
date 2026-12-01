@echo off
chcp 65001 >nul
setlocal
set "TARGET_BIN=%LOCALAPPDATA%\YTSpeedMP3\app\bin\yt-dlp.exe"
if not exist "%TARGET_BIN%" set "TARGET_BIN=%~dp0app\bin\yt-dlp.exe"
set "TMP_BIN=%TARGET_BIN%.tmp"

echo Updating yt-dlp.exe from GitHub Releases...
echo Target: "%TARGET_BIN%"
curl.exe -fL --retry 3 -o "%TMP_BIN%" "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
if errorlevel 1 (
  if exist "%TMP_BIN%" del /f /q "%TMP_BIN%"
  echo ERROR: Download failed. Please check your internet connection.
  pause
  exit /b 1
)

move /Y "%TMP_BIN%" "%TARGET_BIN%" >nul
echo.
echo Updated successfully! Current version:
"%TARGET_BIN%" --version
echo.
pause
