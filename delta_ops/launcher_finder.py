"""自动查找三角洲行动官方启动器 exe。

方法借鉴 BetterGI / 三月七小助手自动定位游戏路径的思路（独立实现）：
依次尝试 正在运行的启动器进程 → 注册表卸载信息 → 桌面/开始菜单快捷方式
→ 常见安装目录。只找 delta_force_launcher.exe，不读其他隐私信息。
纯标准库；Windows 专有部分（winreg/ctypes）延迟导入，非 Windows 返回 None，
便于离线单元测试注入假数据。
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Callable, Iterable, Optional

logger = logging.getLogger(__name__)

LAUNCHER_EXE = "delta_force_launcher.exe"
# 注册表 DisplayName / 快捷方式名匹配关键词（小写比较）。
_NAME_HINTS = ("三角洲", "delta force", "deltaforce")


def is_valid_launcher(path: str | os.PathLike | None) -> bool:
    """路径存在且文件名就是启动器 exe。"""
    if not path:
        return False
    p = Path(str(path).strip().strip('"'))
    return p.name.lower() == LAUNCHER_EXE and p.is_file()


def _candidate_from_dir(directory: str | os.PathLike | None, depth: int = 3) -> Optional[Path]:
    """在目录（含子目录，限深度）里找启动器 exe。"""
    if not directory:
        return None
    root = Path(str(directory).strip().strip('"'))
    if is_valid_launcher(root):
        return root
    if not root.is_dir():
        return None
    direct = root / LAUNCHER_EXE
    if direct.is_file():
        return direct
    # 限深度广度搜索，避免扫整个盘。
    frontier = [root]
    for _ in range(depth):
        nxt: list[Path] = []
        for folder in frontier:
            try:
                for child in folder.iterdir():
                    if child.is_dir():
                        nxt.append(child)
            except OSError:
                continue
        for folder in nxt:
            hit = folder / LAUNCHER_EXE
            if hit.is_file():
                return hit
        frontier = nxt
        if not frontier:
            break
    return None


def _exe_from_registry_value(value: str) -> Optional[Path]:
    """从 InstallLocation / DisplayIcon / UninstallString 提取启动器。"""
    if not value:
        return None
    text = str(value).strip()
    # DisplayIcon 形如 "C:\\...\\delta_force_launcher.exe,0"
    text = re.sub(r",-?\d+$", "", text)
    quoted = re.match(r'"([^"]+)"', text)
    raw = quoted.group(1) if quoted else text.split(" /")[0].strip()
    hit = _candidate_from_dir(raw)
    if hit:
        return hit
    parent = Path(raw).parent
    return _candidate_from_dir(parent)


def find_from_registry(entries: Iterable[dict] | None = None) -> Optional[Path]:
    """注册表卸载信息：DisplayName 含三角洲/Delta Force 的条目。"""
    if entries is None:
        entries = _read_uninstall_entries()
    for entry in entries:
        name = str(entry.get("DisplayName") or "").lower()
        if not any(hint in name for hint in _NAME_HINTS):
            continue
        for key in ("InstallLocation", "DisplayIcon", "UninstallString"):
            hit = _exe_from_registry_value(str(entry.get(key) or ""))
            if hit:
                logger.info("启动器自动查找：注册表卸载信息命中 %s", hit)
                return hit
    return None


def _read_uninstall_entries() -> list[dict]:
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:
        return []
    entries: list[dict] = []
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in roots:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                            entry = {}
                            for field in ("DisplayName", "InstallLocation", "DisplayIcon", "UninstallString"):
                                try:
                                    entry[field] = winreg.QueryValueEx(sub, field)[0]
                                except OSError:
                                    pass
                            if entry.get("DisplayName"):
                                entries.append(entry)
                    except OSError:
                        continue
        except OSError:
            continue
    return entries


def find_from_running_process(paths: Iterable[str] | None = None) -> Optional[Path]:
    """正在运行的启动器进程 exe 路径（窗口进程或进程枚举）。"""
    if paths is None:
        paths = _running_launcher_paths()
    for path in paths:
        if is_valid_launcher(path):
            logger.info("启动器自动查找：运行中的启动器进程命中 %s", path)
            return Path(str(path))
    return None


def _full_image_path(pid: int) -> str:
    if not pid or os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buf))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return buf.value
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        pass
    return ""


def _running_launcher_paths() -> list[str]:
    if os.name != "nt":
        return []
    found: list[str] = []
    # 1) 启动器窗口（TWINCONTROL）所属进程，复用 windows.py 窗口枚举。
    try:
        from .windows import list_windows

        for window in list_windows():
            if "TWINCONTROL" in (window.class_name or "") or (window.exe or "").lower() == LAUNCHER_EXE:
                image = _full_image_path(window.pid)
                if image:
                    found.append(image)
    except Exception:
        pass
    if found:
        return found
    # 2) Toolhelp 进程快照按 exe 名匹配，再查完整路径。
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
            ]

        snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)
        if snapshot == -1:
            return found
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(entry)
            ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while ok:
                if entry.szExeFile.lower() == LAUNCHER_EXE:
                    handle = kernel32.OpenProcess(0x1000, False, entry.th32ProcessID)
                    if handle:
                        try:
                            buf = ctypes.create_unicode_buffer(32768)
                            size = wintypes.DWORD(len(buf))
                            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                                found.append(buf.value)
                        finally:
                            kernel32.CloseHandle(handle)
                ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snapshot)
    except Exception:
        pass
    return found


def parse_shortcut_target(data: bytes) -> Optional[str]:
    """解析 .lnk 里指向启动器 exe 的目标路径（只提取 exe 路径字符串）。

    .lnk 是二进制格式；这里扫描 UTF-16LE/ASCII 字符串，找以
    delta_force_launcher.exe 结尾的完整路径，不解析其他内容。
    """
    candidates: list[str] = []
    for encoding in ("utf-16-le", "latin-1"):
        try:
            text = data.decode(encoding, errors="ignore")
        except Exception:
            continue
        for match in re.finditer(r"(?:[A-Za-z]:\\|/)[^\x00\"<>|]*?" + re.escape(LAUNCHER_EXE), text, re.I):
            candidates.append(match.group(0))
    for candidate in candidates:
        if is_valid_launcher(candidate):
            return candidate
    return candidates[0] if candidates else None


def find_from_shortcuts(shortcut_dirs: Iterable[Path] | None = None) -> Optional[Path]:
    """桌面 / 开始菜单里名字含三角洲的快捷方式。"""
    if shortcut_dirs is None:
        shortcut_dirs = _default_shortcut_dirs()
    for folder in shortcut_dirs:
        try:
            links = list(Path(folder).rglob("*.lnk"))
        except OSError:
            continue
        for link in links:
            if not any(hint in link.stem.lower() for hint in _NAME_HINTS):
                continue
            try:
                target = parse_shortcut_target(link.read_bytes())
            except OSError:
                continue
            if target and is_valid_launcher(target):
                logger.info("启动器自动查找：快捷方式 %s 命中 %s", link.name, target)
                return Path(target)
    return None


def _default_shortcut_dirs() -> list[Path]:
    dirs: list[Path] = []
    home = Path.home()
    dirs += [home / "Desktop", home / "OneDrive" / "Desktop"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        dirs.append(Path(appdata) / "Microsoft/Windows/Start Menu/Programs")
    program_data = os.environ.get("ProgramData")
    if program_data:
        dirs.append(Path(program_data) / "Microsoft/Windows/Start Menu/Programs")
    public = os.environ.get("PUBLIC")
    if public:
        dirs.append(Path(public) / "Desktop")
    return [d for d in dirs if d.is_dir()]


def common_install_dirs(drives: Iterable[str] | None = None) -> list[Path]:
    """常见安装目录候选（腾讯游戏默认路径等）。"""
    if drives is None:
        drives = [f"{chr(c)}:" for c in range(ord("C"), ord("Z") + 1)
                  if Path(f"{chr(c)}:/").exists()] if os.name == "nt" else []
    relative = [
        "Program Files/Delta Force",
        "Program Files (x86)/Delta Force",
        "Delta Force",
        "Games/Delta Force",
        "WeGameApps/Delta Force",
        "腾讯游戏/三角洲行动",
        "三角洲行动",
    ]
    return [Path(f"{drive}/{rel}") for drive in drives for rel in relative]


def find_from_common_dirs(dirs: Iterable[Path] | None = None) -> Optional[Path]:
    for folder in (dirs if dirs is not None else common_install_dirs()):
        hit = _candidate_from_dir(folder, depth=2)
        if hit:
            logger.info("启动器自动查找：常见安装目录命中 %s", hit)
            return hit
    return None


def find_launcher(
    current: str | None = None,
    *,
    strategies: Iterable[Callable[[], Optional[Path]]] | None = None,
) -> Optional[Path]:
    """自动查找启动器。当前路径有效则直接返回；否则依次尝试各策略。"""
    if is_valid_launcher(current):
        return Path(str(current).strip().strip('"'))
    if strategies is None:
        strategies = (
            find_from_running_process,
            find_from_registry,
            find_from_shortcuts,
            find_from_common_dirs,
        )
    for strategy in strategies:
        try:
            hit = strategy()
        except Exception as exc:  # 单个策略失败不影响其他策略
            logger.debug("启动器自动查找策略 %s 失败：%s", getattr(strategy, "__name__", strategy), exc)
            continue
        if hit and is_valid_launcher(hit):
            return Path(hit)
    logger.info("启动器自动查找：未找到 %s，请在设置页手动选择", LAUNCHER_EXE)
    return None
