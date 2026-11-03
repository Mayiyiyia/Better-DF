@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
echo ==== %date% %time% ==== > "logs\admin_accounts.log"
"..\.venv\Scripts\python.exe" "scripts\run_accounts.py" %* >> "logs\admin_accounts.log" 2>&1
echo EXIT=%errorlevel% >> "logs\admin_accounts.log"
