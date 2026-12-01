@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "VBS_PATH=%SCRIPT_DIR%start_server_hidden.vbs"
set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LINK_PATH=%STARTUP_DIR%\YT Speed MP3 Server.lnk"

echo Creating Windows Startup shortcut: "%LINK_PATH%"
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut($env:LINK_PATH); $s.TargetPath = 'wscript.exe'; $s.Arguments = ([char]34 + $env:VBS_PATH + [char]34); $s.WorkingDirectory = $env:SCRIPT_DIR; $s.Description = 'YT Speed MP3 Background Server'; $s.Save()"
if errorlevel 1 (
  echo Failed to create Startup shortcut.
  pause
  exit /b 1
)

echo Restarting hidden background server...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*yt-speed-mp3-extension*server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
wscript.exe "%VBS_PATH%"

timeout /t 2 /nobreak >nul
powershell -NoProfile -Command "try { $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/health' -TimeoutSec 3; if ($r.ok) { Write-Host 'Server is running silently in the background! (OK)' -ForegroundColor Green } else { Write-Host 'Server responded but tools missing.' -ForegroundColor Yellow } } catch { Write-Host 'Could not verify /health yet; check server.log if needed.' -ForegroundColor Yellow }"

echo.
echo Done! It will now auto-start hidden whenever Windows boots.
pause
