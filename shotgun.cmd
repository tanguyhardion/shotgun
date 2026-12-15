@echo off
rem Starts Shotgun. Double-click it, or run it from a terminal (arguments such as --debug are passed on).
rem Without a working .venv (made by setup.cmd), runs setup.cmd instead, which installs everything and then starts Shotgun.
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "" >nul 2>&1
if errorlevel 1 (
    call setup.cmd %*
    exit /b
)
start "" ".venv\Scripts\pythonw.exe" -m shotgun %*
