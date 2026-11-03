@echo off
setlocal
cd /d "%~dp0"

set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
    echo Python environment not found.
    echo Please run: .venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ui-qt.txt
    pause
    exit /b 1
)

start "" "%PYW%" "%~dp0main.py"
exit /b 0
