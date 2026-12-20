"""Windows 免 UAC 启动（参考三月七小助手 utils/uac_free.py）。

第一次由用户确认后提权，创建一个“无触发器、最高权限、仅按需运行”的计划任务；
之后双击 BetterDF.exe，非提权进程只负责 schtasks /Run，然后退出，
由计划任务以管理员权限启动真正的 BetterDF，不再弹 UAC。

仅对 PyInstaller 打包版生效；源码版仍由 run.bat 每次提权。
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

from .admin import is_admin, relaunch_as_admin

logger = logging.getLogger("delta_ops")

TASK_NAME = "BetterDFNoUAC"
TASK_NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"
CREATE_NO_WINDOW = 0x08000000
MB_YESNO = 0x00000004
MB_ICONQUESTION = 0x00000020
MB_ICONERROR = 0x00000010
MB_SETFOREGROUND = 0x00010000
IDYES = 6


def _run(args: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            args,
            capture_output=True,
            timeout=20,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception as exc:
        logger.debug("执行 %s 失败：%s", args, exc)
        return None


def _decode(raw: bytes) -> str:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="ignore")
    for encoding in ("utf-8-sig", "mbcs"):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _frozen_exe() -> str | None:
    if not getattr(sys, "frozen", False):
        return None
    return str(Path(sys.executable).resolve())


def _current_sid() -> str:
    """读取当前用户 SID；失败时退回用户名。"""
    result = _run(["whoami", "/user", "/fo", "csv", "/nh"])
    if result is not None and result.returncode == 0:
        match = re.search(r"S-\d+(?:-\d+)+", _decode(result.stdout))
        if match:
            return match.group(0)
    return os.environ.get("USERNAME", "")


def _task_info() -> tuple[str, str] | None:
    """返回计划任务里的 (程序, 参数)；不存在/读取失败返回 None。"""
    result = _run(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"])
    if result is None or result.returncode != 0:
        return None
    try:
        root = ElementTree.fromstring(_decode(result.stdout))
        node = root.find(f".//{{{TASK_NS}}}Exec")
        if node is None:
            return None
        command = node.findtext(f"{{{TASK_NS}}}Command") or ""
        arguments = node.findtext(f"{{{TASK_NS}}}Arguments") or ""
        return command.strip(), arguments.strip()
    except Exception as exc:
        logger.debug("解析计划任务 XML 失败：%s", exc)
        return None


def _same_path(left: str, right: str) -> bool:
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(
        os.path.abspath(right)
    )


def task_matches(exe: str) -> bool:
    info = _task_info()
    if info is None:
        return False
    command, arguments = info
    return _same_path(command.strip('"'), exe) and "--elevated-task" in arguments


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _task_script(exe: str, sid: str) -> str:
    """用 PowerShell COM 注册计划任务；SDDL 让当前用户可读/可运行，但不能修改。"""
    sddl = f"D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FRFX;;;{sid})"
    return f"""$ErrorActionPreference = 'Stop'
$sid = {_ps_quote(sid)}
$exe = {_ps_quote(exe)}
$work = {_ps_quote(str(Path(exe).parent))}
$sddl = {_ps_quote(sddl)}
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$root = $service.GetFolder([string][char]92)
$task = $service.NewTask(0)
$task.RegistrationInfo.Description = 'BetterDF 免 UAC 管理员启动'
$task.Principal.UserId = $sid
$task.Principal.LogonType = 3
$task.Principal.RunLevel = 1
$task.Settings.ExecutionTimeLimit = 'PT0S'
$task.Settings.DisallowStartIfOnBatteries = $false
$task.Settings.StopIfGoingOnBatteries = $false
$task.Settings.Priority = 4
$task.Settings.AllowHardTerminate = $true
$task.Settings.AllowDemandStart = $true
$task.Settings.MultipleInstances = 0
$action = $task.Actions.Create(0)
$action.Path = $exe
$action.Arguments = '--elevated-task'
$action.WorkingDirectory = $work
$root.RegisterTaskDefinition('{TASK_NAME}', $task, 6, $null, $null, 3, $sddl)
"""


def create_task() -> tuple[bool, str]:
    """创建/覆盖免 UAC 计划任务；必须在管理员进程里调用。"""
    if not is_admin():
        return False, "需要管理员权限"
    exe = _frozen_exe()
    if not exe:
        return False, "仅打包版支持免 UAC 任务"
    if not Path(exe).exists():
        return False, f"找不到程序：{exe}"
    sid = _current_sid()
    if not sid.startswith("S-"):
        return False, "无法读取当前用户 SID"
    script_path = Path(exe).with_name("betterdf_elevation.ps1")
    try:
        script_path.write_text(_task_script(exe, sid), encoding="utf-8-sig")
    except OSError as exc:
        return False, f"写入 PowerShell 脚本失败：{exc}"
    try:
        powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        command = str(powershell) if powershell.exists() else "powershell.exe"
        result = _run(
            [
                command,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                str(script_path),
            ]
        )
    finally:
        try:
            script_path.unlink()
        except OSError:
            pass
    if result is None or result.returncode != 0:
        detail = _decode((result.stderr or result.stdout) if result else b"")
        return False, detail.strip() or "PowerShell 创建计划任务失败"
    if not task_matches(exe):
        return False, "任务已创建但校验失败"
    return True, ""


def run_task() -> bool:
    result = _run(["schtasks", "/Run", "/TN", TASK_NAME])
    return result is not None and result.returncode == 0


def _ask(text: str) -> bool:
    try:
        result = ctypes.windll.user32.MessageBoxW(
            None,
            text,
            "BetterDF",
            MB_YESNO | MB_ICONQUESTION | MB_SETFOREGROUND,
        )
        return int(result) == IDYES
    except Exception:
        return False


def ensure_elevated_ui(*, install: bool = False, from_task: bool = False) -> str:
    """启动前处理免 UAC。

    返回 "continue" 继续当前进程；返回 "handoff" 表示已交给计划任务，
    当前非管理员进程应立即退出。
    """
    if sys.platform != "win32":
        return "continue"
    exe = _frozen_exe()
    if not exe:
        return "continue"
    if from_task:
        return "continue"

    if is_admin():
        # 首次用户同意后提权进来的实例，或用户手动以管理员运行。
        if not task_matches(exe):
            ok, message = create_task()
            if ok:
                logger.info("免 UAC 启动任务已创建：%s", TASK_NAME)
            else:
                logger.warning("创建免 UAC 启动任务失败：%s", message)
                if install:
                    try:
                        ctypes.windll.user32.MessageBoxW(
                            None,
                            f"免 UAC 启动任务创建失败：\n{message}\n\n"
                            "本次仍以管理员权限运行；下次启动会再次询问。",
                            "BetterDF",
                            MB_ICONERROR | MB_SETFOREGROUND,
                        )
                    except Exception:
                        pass
        return "continue"

    if task_matches(exe):
        if run_task():
            # 计划任务会以管理员权限启动 exe --elevated-task；当前进程退出。
            return "handoff"
        logger.warning("免 UAC 计划任务启动失败，回退到 UAC")

    exists = _task_info() is not None
    if exists:
        text = (
            "BetterDF 的安装位置变了，之前的“免 UAC 启动”任务已失效。\n\n"
            "现在重新创建吗？（会弹一次 UAC，之后双击直接打开）"
        )
    else:
        text = (
            "BetterDF 首次运行需要管理员权限来创建“免 UAC 启动”任务。\n\n"
            "现在创建吗？\n"
            "· 只弹这一次 UAC；\n"
            "· 之后双击 BetterDF.exe 会直接以管理员权限打开。"
        )
    if _ask(text):
        if relaunch_as_admin(["--install-elevation"]):
            return "handoff"
        logger.warning("用户取消或 UAC 提权失败")
    return "continue"
