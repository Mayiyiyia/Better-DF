@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  BetterDF - 鍙璇婃柇锛堜笉浼氱偣鍑汇€佷笉浼氱櫥褰曪級
echo  璇峰厛鎶婄洰鏍囩獥鍙ｅ垏鍒板墠鍙帮紝鍐嶆寜浠绘剰閿紑濮嬨€?echo ============================================
pause >nul

if exist "..\.venv\Scripts\python.exe" (
    "..\.venv\Scripts\python.exe" main.py --diagnose --window "涓夎娲茶鍔? --zip
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py --diagnose --window "涓夎娲茶鍔? --zip
) else (
    python main.py --diagnose --window "涓夎娲茶鍔? --zip
)

echo.
echo 璇婃柇缁撴潫銆傝鎶?diagnostics 鐩綍涓嬫渶鏂扮殑 zip 鍙戠粰寮€鍙戣€呫€?pause
