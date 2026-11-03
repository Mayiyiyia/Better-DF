@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
echo ==== %date% %time% ==== > "logs\admin_craft.log"
"..\.venv\Scripts\python.exe" "scripts\craft_once.py" %* >> "logs\admin_craft.log" 2>&1
echo EXIT=%errorlevel% >> "logs\admin_craft.log"
