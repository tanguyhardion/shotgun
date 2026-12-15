@echo off
rem Starts Shotgun. Double-click it, or run it from a terminal (arguments such as --debug are passed on).
rem Without the .venv that setup.cmd creates, runs setup.cmd instead, which installs everything and then starts Shotgun.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    call setup.cmd %*
    exit /b
)
start "" ".venv\Scripts\pythonw.exe" shotgun_app.py %*
