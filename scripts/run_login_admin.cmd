@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
echo ==== %date% %time% ==== > "logs\admin_login.log"
".venv\Scripts\python.exe" "scripts\login_once.py" %* >> "logs\admin_login.log" 2>&1
echo EXIT=%errorlevel% >> "logs\admin_login.log"
