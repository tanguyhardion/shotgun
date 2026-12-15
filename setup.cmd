@echo off
rem Shotgun setup and launcher. Double-click it, or run it from a terminal.
rem 1. Creates .venv with Python 3.10+ if it isn't there yet, or again if its Python is gone.
rem 2. Installs requirements.txt and requirements-optional.txt into it (skipped when nothing changed).
rem 3. Downloads the document skills if the skills folder is missing.
rem 4. Launches Shotgun.
setlocal
cd /d "%~dp0"

set "VPY=.venv\Scripts\python.exe"

rem ---- 1. virtual environment
if not exist "%VPY%" goto :make_venv
"%VPY%" -c "" >nul 2>&1 && goto :venv_ok
echo The Python that .venv was made with is gone, for example after an upgrade.
:make_venv
echo Creating the virtual environment in .venv ...
set "PYCMD="
where py >nul 2>&1 && py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PYCMD=py -3"
if not defined PYCMD (
    where python >nul 2>&1 && python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PYCMD=python"
)
if not defined PYCMD (
    echo.
    echo Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/
    echo ^(tick "Add python.exe to PATH"^), then run setup.cmd again.
    goto :fail
)
%PYCMD% -m venv --clear .venv
if errorlevel 1 (
    echo Could not create the virtual environment.
    goto :fail
)
:venv_ok

rem ---- 2. packages (reinstalled only when a requirements file changed)
copy /b /y requirements.txt + requirements-optional.txt ".venv\requirements.wanted" >nul
if exist ".venv\requirements.installed" (
    fc /b ".venv\requirements.wanted" ".venv\requirements.installed" >nul 2>&1 && goto :packages_ok
)
echo Installing packages ...
"%VPY%" -m pip install --disable-pip-version-check -q --upgrade pip
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
    echo Could not install pywebview ^(requirements.txt^). Check your internet connection and try again.
    goto :fail
)
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements-optional.txt
if errorlevel 1 (
    echo.
    echo WARNING: some Office/PDF libraries ^(requirements-optional.txt^) did not install.
    echo Shotgun still runs; the AI will be told which ones are missing. Run setup.cmd again to retry.
    echo.
) else (
    copy /b /y ".venv\requirements.wanted" ".venv\requirements.installed" >nul
)
:packages_ok

rem ---- 3. skills (optional; Shotgun works without them)
if not exist "skills\docx\SKILL.md" (
    echo Downloading the document skills ...
    powershell -NoProfile -ExecutionPolicy Bypass -File ".\get_skills.ps1"
    if errorlevel 1 echo WARNING: could not download the skills. Shotgun still runs; run get_skills.ps1 later.
)

rem ---- 4. launch (pythonw: no console window stays open)
echo Starting Shotgun ...
start "" ".venv\Scripts\pythonw.exe" -m shotgun %*
exit /b 0

:fail
echo.
pause
exit /b 1
