@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo 请先运行 run.bat 完成首次环境安装。
    pause
    exit /b 1
)
echo 启动控制台（带终端输出，便于排查）...
".venv\Scripts\python.exe" main.py
pause
