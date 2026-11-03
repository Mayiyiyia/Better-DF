@echo off
setlocal
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
echo ==== %date% %time% ==== > "logs\admin_claim.log"
"..\.venv\Scripts\python.exe" "scripts\claim_ready.py" %* >> "logs\admin_claim.log" 2>&1
echo EXIT=%errorlevel% >> "logs\admin_claim.log"
