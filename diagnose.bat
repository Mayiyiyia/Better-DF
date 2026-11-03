@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo  BetterDF - 只读诊断（不会点击、不会登录）
echo  请先把目标窗口切到前台，再按任意键开始。
echo ============================================
pause >nul

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py --diagnose --zip
) else (
    python main.py --diagnose --zip
)

echo.
echo 诊断结束。请把 diagnostics 目录下最新的 zip 发给开发者。
pause
