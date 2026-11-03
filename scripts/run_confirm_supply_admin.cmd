@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
echo ==== %date% %time% ==== > "logs\admin_confirm_supply.log"
"..\.venv\Scripts\python.exe" "scripts\confirm_supply.py" %* >> "logs\admin_confirm_supply.log" 2>&1
echo EXIT=%errorlevel% >> "logs\admin_confirm_supply.log"
