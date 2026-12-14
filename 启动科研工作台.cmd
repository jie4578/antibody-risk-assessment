@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Missing local Python environment .venv. See docs\V4.5.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -E -s -X utf8 -m desktop.main
if errorlevel 1 (
    echo Workbench could not start. See the error above.
    pause
    exit /b 1
)
