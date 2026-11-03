@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
echo ==== %date% %time% ==== > "logs\admin_supply.log"
"..\.venv\Scripts\python.exe" "scripts\supply_once.py" %* >> "logs\admin_supply.log" 2>&1
echo EXIT=%errorlevel% >> "logs\admin_supply.log"
