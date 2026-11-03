@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   BetterDF 环境重装脚本
echo   用 Python 3.12/3.13/3.14 重建 .venv 并装依赖
echo ============================================
echo.
echo 本脚本会：删除旧的 .venv，重新创建，并联网安装依赖（约几百 MB，需几分钟）。
echo 按任意键开始，或直接关闭窗口取消。
pause >nul

REM 1. 找合适的 Python（只用 3.12/3.13/3.14，避开太新的 3.15）
set "PYCMD="
for %%v in (3.12 3.13 3.14) do (
    if not defined PYCMD (
        py -%%v -c "import sys" >nul 2>nul && set "PYCMD=py -%%v"
    )
)
if not defined PYCMD (
    for %%p in (
        "%LocalAppData%\Programs\Python\Python312\python.exe"
        "%LocalAppData%\Programs\Python\Python313\python.exe"
        "%LocalAppData%\Programs\Python\Python314\python.exe"
        "C:\Python312\python.exe"
        "C:\Python313\python.exe"
        "C:\Python314\python.exe"
    ) do (
        if not defined PYCMD if exist "%%~p" set "PYCMD=%%~p"
    )
)

if not defined PYCMD (
    echo.
    echo [错误] 没有找到 Python 3.12 / 3.13 / 3.14。
    echo 请先到 https://www.python.org/downloads/ 下载安装 Python 3.12 或 3.13（64 位），
    echo 安装时勾选 "Add python.exe to PATH"，然后重新双击本脚本。
    pause
    exit /b 1
)

echo 找到 Python: %PYCMD%
%PYCMD% --version

echo.
echo 正在删除旧 .venv ...
if exist ".venv" rmdir /s /q ".venv"

echo 正在创建新虚拟环境 ...
%PYCMD% -m venv .venv
if errorlevel 1 (
    echo [错误] 创建虚拟环境失败。
    pause
    exit /b 1
)

echo.
echo 正在升级 pip ...
".venv\Scripts\python.exe" -m pip install --upgrade pip

echo.
echo 正在安装核心 + Qt + OCR 依赖（联网，请耐心等待）...
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-ui-qt.txt -r requirements-ocr.txt
if errorlevel 1 (
    echo.
    echo [警告] 部分依赖安装失败，见上方报错。
    echo 常见原因：网络问题，或所选 Python 版本太新、部分包还没有对应版本。
    echo 可尝试换 Python 3.12 再跑一次。
)

echo.
echo 正在校验依赖 ...
".venv\Scripts\python.exe" -c "import numpy, cv2, PIL, mss, yaml, PySide6; print('核心依赖 OK')"
".venv\Scripts\python.exe" -c "import onnxruntime; print('OCR 依赖 onnxruntime OK')"

echo.
echo ============================================
echo  完成！现在可以双击 run.bat 启动界面。
echo ============================================
pause