@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
echo ==== %date% %time% ==== > "logs\admin_start_craft.log"
"..\.venv\Scripts\python.exe" "scripts\start_craft_now.py" %* >> "logs\admin_start_craft.log" 2>&1
echo EXIT=%errorlevel% >> "logs\admin_start_craft.log"
