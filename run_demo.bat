@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo 请先运行 run.bat 完成首次环境安装。
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0demo\demo_target.py"
