@echo off
cd /d "%~dp0"
if not exist ".env" copy ".env.example" ".env" >nul
start notepad ".env"
echo.
echo ============================================================
echo  Notepad is open with .env
echo  1) find the line:  AGENT_API_KEY=...
echo  2) replace the placeholder with your own key
echo  3) save (Ctrl+S) and close Notepad
echo  4) then double-click run.bat
echo ============================================================
echo.
pause >nul
