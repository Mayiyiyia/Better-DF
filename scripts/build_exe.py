#!/usr/bin/env python3
"""打包 Windows EXE（需要先安装 PyInstaller）。"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("缺少 PyInstaller，请先运行：")
        print(r".venv\Scripts\python.exe -m pip install pyinstaller")
        return 2
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "BetterDF",
        "--add-data",
        f"{ROOT / 'assets'};assets",
        "--add-data",
        f"{ROOT / 'scenarios'};scenarios",
        "--collect-all",
        "rapidocr",
        "--collect-all",
        "onnxruntime",
        "--collect-all",
        "qfluentwidgets",
        "--collect-all",
        "qframelesswindow",
    ]
    icon = ROOT / "assets" / "app.ico"
    if icon.exists():
        command.extend(["--icon", str(icon)])
    command.append(str(ROOT / "main.py"))
    print(" ".join(command))
    # 打包前先查物品库源文件，缺失直接报错，不产出残缺包。
    item_db = ROOT / "assets" / "data" / "delta_items.yaml"
    if not item_db.is_file():
        print(f"[ERROR] 物品库源文件缺失：{item_db}，停止打包")
        return 1
    result = subprocess.call(command, cwd=ROOT)
    if result == 0:
        # PyInstaller 6 把 --add-data 放进 _internal；程序按 exe 旁的
        # assets/scenarios 找资源，所以补一份到顶层。
        dist = ROOT / "dist" / "BetterDF"
        internal = dist / "_internal"
        for name in ("assets", "scenarios"):
            source = internal / name
            target = dist / name
            if not source.exists():
                continue
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source, target)
        # 打包后校验：assets/data/delta_items.yaml 必须在 dist 顶层
        # （2026-12-20 曾被 robocopy 按目录名排除 data 误删）。
        copied_db = dist / "assets" / "data" / "delta_items.yaml"
        if not copied_db.is_file():
            print(f"[ERROR] 打包产物缺失物品库：{copied_db}")
            return 1
        print(f"[OK] 物品库已打包：{copied_db}")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
