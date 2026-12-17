@echo off
rem Builds a single-file Shotgun.exe (dist\Shotgun.exe) with PyInstaller.
rem Bundles the Python code, the page (ui\), the AI's resources and, when present, the skills folder.
rem Uses .venv (made by setup.cmd); the built page in ui\ is committed, so Node.js isn't needed.
setlocal
cd /d "%~dp0"

set "VPY=.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo No .venv found: running setup.cmd first ^(it launches Shotgun; close it, then run build_exe.cmd again^).
    call setup.cmd
    goto :fail
)
"%VPY%" -c "" >nul 2>&1 || (
    echo The .venv is broken. Run setup.cmd to repair it.
    goto :fail
)

echo Installing PyInstaller and the app's packages ...
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-optional.txt pyinstaller
if errorlevel 1 (
    echo Could not install the packages.
    goto :fail
)

set "SKILLS="
if exist "skills\docx\SKILL.md" set "SKILLS=--add-data skills;skills"

echo Building dist\Shotgun.exe ...
"%VPY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name Shotgun ^
    --icon ui\shotgun.ico ^
    --paths . ^
    --add-data "ui;ui" ^
    --add-data "shotgun\resources;shotgun\resources" ^
    %SKILLS% ^
    --collect-all webview ^
    --hidden-import clr ^
    --distpath dist --workpath build --specpath build ^
    tools\entry.py
if errorlevel 1 (
    echo Build failed.
    goto :fail
)

echo.
echo Done: %~dp0dist\Shotgun.exe
exit /b 0

:fail
echo.
pause
exit /b 1
