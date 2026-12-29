@echo off
cd /d "%~dp0"
set "PYEXE=python"
if exist "..\py312env\Scripts\python.exe" set "PYEXE=..\py312env\Scripts\python.exe"
"%PYEXE%" boot.py
echo.
echo Server stopped. Press any key to close.
pause >nul
