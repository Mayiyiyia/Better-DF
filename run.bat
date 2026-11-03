@echo off
setlocal
cd /d "%~dp0"

set "PYW=%~dp0..\.venv\Scripts\pythonw.exe"
if exist "%PYW%" goto launch
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if exist "%PYW%" goto launch

echo Python environment not found.
echo Expected: ..\.venv\Scripts\pythonw.exe
pause
exit /b 1

:launch
start "" "%PYW%" "%~dp0qt_app.py"
exit /b 0
