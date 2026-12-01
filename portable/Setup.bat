@echo off
chcp 65001 >nul
setlocal
set "SRC_DIR=%~dp0"
set "INSTALL_DIR=%LOCALAPPDATA%\YTSpeedMP3"
set "APP_DIR=%INSTALL_DIR%\app"
set "EXT_DIR=%INSTALL_DIR%\extension"
set "EXE_PATH=%APP_DIR%\yt-speed-mp3-server.exe"
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LINK_PATH=%STARTUP_DIR%\YT Speed MP3 Server.lnk"

echo ==================================================
echo   YT Speed MP3 - One-Click Installer
echo ==================================================
echo.

echo [1/4] Stopping old server (if running)...
taskkill /F /IM yt-speed-mp3-server.exe >nul 2>&1
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*yt-speed-mp3-extension*server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

echo [2/4] Installing files to "%INSTALL_DIR%"...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
xcopy "%SRC_DIR%extension" "%EXT_DIR%" /E /I /Y /Q >nul
if errorlevel 1 (
  echo ERROR: Failed to copy extension files.
  pause
  exit /b 1
)
xcopy "%SRC_DIR%app" "%APP_DIR%" /E /I /Y /Q >nul
if errorlevel 1 (
  echo ERROR: Failed to copy app files.
  pause
  exit /b 1
)

echo [3/4] Setting up auto-start on Windows boot...
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut($env:LINK_PATH); $s.TargetPath = $env:EXE_PATH; $s.WorkingDirectory = $env:APP_DIR; $s.Description = 'YT Speed MP3 Background Server'; $s.Save()"
if errorlevel 1 (
  echo WARNING: Could not create Startup shortcut.
)

echo Starting background server...
start "" "%EXE_PATH%"
timeout /t 2 /nobreak >nul

powershell -NoProfile -Command "try { $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/health' -TimeoutSec 4; if ($r.ok) { Write-Host 'Server is running silently in background! (OK)' -ForegroundColor Green } else { Write-Host 'Server started, but missing yt-dlp/ffmpeg.' -ForegroundColor Yellow } } catch { Write-Host 'Server is starting up...' -ForegroundColor Yellow }"

echo [4/4] Copying extension folder path & opening Chrome...
powershell -NoProfile -Command "Set-Clipboard -Value $env:EXT_DIR"
start "" chrome "chrome://extensions/" >nul 2>&1

echo.
echo ==================================================
echo   ขั้นตอนสุดท้ายใน Chrome (ทำครั้งเดียว):
echo   1. เปิด "Developer mode" (มุมขวาบนในหน้า Chrome)
echo   2. กดปุ่ม "Load unpacked"
echo   3. กด Ctrl + V ในช่องเลือกโฟลเดอร์ แล้วกด Select Folder
echo      (Path ถูก Copy ไว้ใน Clipboard ให้แล้ว!)
echo ==================================================
echo.
echo Folder Path: %EXT_DIR%
echo.
pause
