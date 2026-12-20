"""管理员权限检测与提权重启。"""

from __future__ import annotations

import ctypes
import subprocess
import sys
from pathlib import Path


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """以管理员身份重启当前程序；返回是否成功发起 UAC。"""
    if sys.platform != "win32":
        return False
    params = list(extra_args or [])
    if getattr(sys, "frozen", False):
        exe = sys.executable
        cwd = Path(sys.executable).resolve().parent
    else:
        exe = sys.executable
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if pythonw.exists():
            exe = str(pythonw)
        root = Path(__file__).resolve().parents[1]
        params = [str(root / "main.py")] + params
        cwd = root
    try:
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", exe, subprocess.list2cmdline(params), str(cwd), 1
        )
    except Exception:
        return False
    return int(result) > 32
