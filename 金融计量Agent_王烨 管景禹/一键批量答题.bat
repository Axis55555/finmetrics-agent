@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

rem ---------- locate python ----------
set "PYEXE="
where python >nul 2>nul && set "PYEXE=python"
if not defined PYEXE (
  where py >nul 2>nul && set "PYEXE=py -3"
)
if not defined PYEXE (
  echo [ERROR] Python not found in PATH.
  echo Install Python 3.10+ and tick "Add python.exe to PATH", then run this again.
  echo.
  pause >nul
  exit /b 1
)
echo [INFO] python: %PYEXE%

rem ---------- deps ----------
%PYEXE% -c "import pandas, statsmodels" >nul 2>nul
if errorlevel 1 (
  echo [WARN] pandas / statsmodels missing, installing from requirements.txt ...
  %PYEXE% -m pip install -r requirements.txt
)

rem ---------- server check (start it if needed) ----------
%PYEXE% -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8765/api/config', timeout=3)" >nul 2>nul
if errorlevel 1 (
  echo [INFO] server not running, starting boot.py in a new window ...
  start "agent-server" %PYEXE% boot.py
  echo [INFO] waiting for http://127.0.0.1:8765 ...
  for /l %%i in (1,1,20) do (
    timeout /t 2 >nul
    %PYEXE% -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8765/api/config', timeout=3)" >nul 2>nul
    if not errorlevel 1 goto serverready
  )
  echo [ERROR] server did not come up in 40s. Check the "agent-server" window for the real error.
  echo.
  pause >nul
  exit /b 1
)
:serverready

rem ---------- range ----------
set "S=1"
set "E=100"
if not "%~1"=="" set "S=%~1"
if not "%~2"=="" set "E=%~2"

echo ============================================================
echo   Batch answering Q%S% - Q%E%  (one by one)
echo   Results: outputs\答题结果_TTTT  (new folder each run, history kept)
echo ============================================================
echo.

%PYEXE% batch_answer.py --start %S% --end %E%
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" echo [ERROR] exit code %RC% - see the messages above.
echo ============ Finished. See the outputs folder. ============
pause >nul
