"""键鼠模拟：Windows SendInput（扫描码 + 绝对坐标）。

说明：这里只做常规的用户态输入模拟，不读取/修改游戏内存，不注入进程，
也不包含任何反作弊规避逻辑。
"""

from __future__ import annotations

import ctypes
import random
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong
LONG = ctypes.c_long
DWORD = ctypes.c_ulong
WORD = ctypes.c_ushort


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", WORD),
        ("wScan", WORD),
        ("dwFlags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", LONG),
        ("dy", LONG),
        ("mouseData", DWORD),
        ("dwFlags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
user32.VkKeyScanW.restype = ctypes.c_short

INPUT_KEYBOARD = 1
INPUT_MOUSE = 0
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

VK = {
    "backspace": 0x08,
    "tab": 0x09,
    "clear": 0x0C,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "menu": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "prtsc": 0x2C,
    "insert": 0x2D,
    "ins": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "win": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    "apps": 0x5D,
    "numlock": 0x90,
    "scrolllock": 0x91,
    "semicolon": 0xBA,
    "equal": 0xBB,
    "comma": 0xBC,
    "minus": 0xBD,
    "period": 0xBE,
    "slash": 0xBF,
    "grave": 0xC0,
    "bracketleft": 0xDB,
    "backslash": 0xDC,
    "bracketright": 0xDD,
    "apostrophe": 0xDE,
}
for _i in range(1, 13):
    VK[f"f{_i}"] = 0x6F + _i
for _i in range(10):
    VK[f"num{_i}"] = 0x60 + _i
for _c in "abcdefghijklmnopqrstuvwxyz":
    VK[_c] = ord(_c.upper())
for _c in "0123456789":
    VK[_c] = ord(_c)
for _name, _code in {
    "numpad0": 0x60,
    "numpad1": 0x61,
    "numpad2": 0x62,
    "numpad3": 0x63,
    "numpad4": 0x64,
    "numpad5": 0x65,
    "numpad6": 0x66,
    "numpad7": 0x67,
    "numpad8": 0x68,
    "numpad9": 0x69,
    "multiply": 0x6A,
    "add": 0x6B,
    "subtract": 0x6D,
    "decimal": 0x6E,
    "divide": 0x6F,
}.items():
    VK[_name] = _code

EXTENDED_VKS = {
    0x21,
    0x22,
    0x23,
    0x24,
    0x25,
    0x26,
    0x27,
    0x28,
    0x2C,
    0x2D,
    0x2E,
    0x5B,
    0x5C,
    0x5D,
    0x6F,
    0x90,
    0xA3,
    0xA5,
}
BUTTON_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


class InputError(RuntimeError):
    pass


def _send(packet: INPUT) -> None:
    sent = user32.SendInput(1, ctypes.byref(packet), ctypes.sizeof(INPUT))
    if sent != 1:
        raise InputError(f"SendInput 失败，Windows 错误码 {ctypes.get_last_error()}")


def _key_input(vk: int, scan: int, flags: int) -> INPUT:
    packet = INPUT()
    packet.type = INPUT_KEYBOARD
    packet.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    return packet


def _mouse_input(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    packet = INPUT()
    packet.type = INPUT_MOUSE
    packet.mi = MOUSEINPUT(dx=dx, dy=dy, mouseData=data, dwFlags=flags, time=0, dwExtraInfo=0)
    return packet


def _resolve_key(name: str) -> tuple[int, int, bool, bool]:
    raw = (name or "").strip()
    lowered = raw.lower()
    if not raw:
        raise InputError("按键不能为空")

    if lowered in VK:
        vk = VK[lowered]
    elif len(raw) == 1:
        scan_result = user32.VkKeyScanW(raw)
        if scan_result == -1:
            raise InputError(f"当前键盘布局无法输入字符：{raw}")
        vk = scan_result & 0xFF
        shift = bool(scan_result & 0x100)
        ctrl = bool(scan_result & 0x200)
        alt = bool(scan_result & 0x400)
        scan = user32.MapVirtualKeyW(vk, 0) & 0xFF
        return vk, scan, shift, ctrl or alt
    else:
        raise InputError(f"未知按键：{name}")

    scan = user32.MapVirtualKeyW(vk, 0) & 0xFF
    return vk, scan, False, False


def _key_down(vk: int, scan: int, extended: bool = False, unicode_char: str | None = None) -> None:
    if unicode_char is not None:
        _send(_key_input(0, ord(unicode_char), KEYEVENTF_UNICODE))
        return
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if extended else 0)
    _send(_key_input(0, scan, flags))


def _key_up(vk: int, scan: int, extended: bool = False, unicode_char: str | None = None) -> None:
    if unicode_char is not None:
        _send(_key_input(0, ord(unicode_char), KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
        return
    flags = KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if extended else 0)
    _send(_key_input(0, scan, flags))


def _split_hotkey(keys: str | list[str]) -> list[str]:
    if isinstance(keys, (list, tuple)):
        return [str(k).strip() for k in keys if str(k).strip()]
    return [part.strip() for part in str(keys).replace("+", ",").split(",") if part.strip()]


class Controller:
    """发送键盘/鼠标输入。所有坐标均为屏幕绝对物理像素。"""

    def __init__(
        self,
        dry_run: bool = False,
        jitter_px: int = 2,
        min_interval: float = 0.35,
    ) -> None:
        self.dry_run = dry_run
        self.jitter_px = max(0, int(jitter_px))
        # 保留最低间隔防止连点，但页面切换主要靠“等目标出现”，
        # 不再强制每个动作 1.5 秒。
        self.min_interval = max(0.0, float(min_interval))
        self._last_action = 0.0
        self.action_count = 0

    def _pace(self) -> None:
        """所有离散输入动作之间至少间隔 min_interval 秒。"""
        if self.dry_run or self.min_interval <= 0:
            return
        now = time.monotonic()
        wait = self.min_interval - (now - self._last_action)
        if wait > 0:
            time.sleep(wait)
        self._last_action = time.monotonic()

    # ---------- 查询 ----------
    @staticmethod
    def cursor_position() -> tuple[int, int]:
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        return int(pt.x), int(pt.y)

    @staticmethod
    def is_key_down(key: str) -> bool:
        try:
            vk, _scan, _shift, _alt = _resolve_key(key)
        except InputError:
            return False
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)

    def failsafe_pressed(self, stop_key: str = "F12", pause_key: str = "F10") -> tuple[bool, bool]:
        return self.is_key_down(stop_key), self.is_key_down(pause_key)

    # ---------- 键盘 ----------
    def key_down(self, key: str) -> None:
        vk, scan, shift, altgr = _resolve_key(key)
        if shift:
            _key_down(0, user32.MapVirtualKeyW(0x10, 0) & 0xFF)
        if altgr:
            _key_down(0, user32.MapVirtualKeyW(0x11, 0) & 0xFF)
            _key_down(0, user32.MapVirtualKeyW(0x12, 0) & 0xFF)
        _key_down(vk, scan, vk in EXTENDED_VKS)
        self.action_count += 1

    def key_up(self, key: str) -> None:
        vk, scan, shift, altgr = _resolve_key(key)
        _key_up(vk, scan, vk in EXTENDED_VKS)
        if shift:
            _key_up(0, user32.MapVirtualKeyW(0x10, 0) & 0xFF)
        if altgr:
            _key_up(0, user32.MapVirtualKeyW(0x12, 0) & 0xFF)
            _key_up(0, user32.MapVirtualKeyW(0x11, 0) & 0xFF)
        self.action_count += 1

    def press(self, key: str, presses: int = 1, interval: float = 0.06) -> None:
        if self.dry_run:
            self.action_count += 1
            return
        if any(sep in key for sep in ("+", ",")) and len(key) > 1:
            self.hotkey(key)
            return
        for index in range(max(1, int(presses))):
            self._pace()
            vk, scan, shift, altgr = _resolve_key(key)
            if shift:
                _key_down(0, user32.MapVirtualKeyW(0x10, 0) & 0xFF)
            if altgr:
                _key_down(0, user32.MapVirtualKeyW(0x11, 0) & 0xFF)
                _key_down(0, user32.MapVirtualKeyW(0x12, 0) & 0xFF)
            _key_down(vk, scan, vk in EXTENDED_VKS)
            time.sleep(0.035)
            _key_up(vk, scan, vk in EXTENDED_VKS)
            if shift:
                _key_up(0, user32.MapVirtualKeyW(0x10, 0) & 0xFF)
            if altgr:
                _key_up(0, user32.MapVirtualKeyW(0x12, 0) & 0xFF)
                _key_up(0, user32.MapVirtualKeyW(0x11, 0) & 0xFF)
            self.action_count += 1
            if index < presses - 1:
                time.sleep(max(0.0, interval))

    def hotkey(self, keys: str | list[str], hold: float = 0.05) -> None:
        if self.dry_run:
            self.action_count += 1
            return
        parts = _split_hotkey(keys)
        if not parts:
            return
        self._pace()
        resolved = [_resolve_key(p) for p in parts]
        for vk, scan, _shift, _alt in resolved[:-1]:
            _key_down(vk, scan, vk in EXTENDED_VKS)
        time.sleep(hold)
        vk, scan, _shift, _alt = resolved[-1]
        _key_down(vk, scan, vk in EXTENDED_VKS)
        time.sleep(0.035)
        _key_up(vk, scan, vk in EXTENDED_VKS)
        for vk, scan, _shift, _alt in reversed(resolved[:-1]):
            _key_up(vk, scan, vk in EXTENDED_VKS)
        self.action_count += 1

    def type_text_vk(self, text: str, interval: float = 0.04) -> None:
        """用虚拟键码逐字输入（部分启动器/自定义控件不认 Unicode 扫描码）。"""
        if self.dry_run:
            self.action_count += len(text)
            return
        self._pace()
        for char in text:
            if char.isdigit():
                vk, scan, shift = ord(char), 0, False
            elif char.isalpha() and char.isascii():
                vk, scan, shift = ord(char.upper()), 0, char.isupper()
            else:
                _key_down(0, 0, unicode_char=char)
                _key_up(0, 0, unicode_char=char)
                self.action_count += 1
                time.sleep(max(0.0, interval))
                continue
            if shift:
                _key_down(0, user32.MapVirtualKeyW(0x10, 0) & 0xFF)
            _key_down(vk, scan)
            time.sleep(0.035)
            _key_up(vk, scan)
            if shift:
                _key_up(0, user32.MapVirtualKeyW(0x10, 0) & 0xFF)
            self.action_count += 1
            time.sleep(max(0.0, interval))

    def type_text(self, text: str, interval: float = 0.02) -> None:
        if self.dry_run:
            self.action_count += len(text)
            return
        self._pace()
        for char in text:
            if char == "\n":
                self.press("enter")
            elif char == "\t":
                self.press("tab")
            else:
                _key_down(0, 0, unicode_char=char)
                _key_up(0, 0, unicode_char=char)
            self.action_count += 1
            time.sleep(max(0.0, interval))

    # ---------- 鼠标 ----------
    def move_to(self, x: int, y: int, duration: float = 0.15) -> None:
        if self.dry_run:
            self.action_count += 1
            return
        start_x, start_y = self.cursor_position()
        duration = max(0.0, float(duration))
        if duration <= 0.01:
            user32.SetCursorPos(int(x), int(y))
            self.action_count += 1
            return
        steps = max(3, min(40, int(duration * 60)))
        for i in range(1, steps + 1):
            t = i / steps
            # ease-out cubic
            eased = 1 - (1 - t) ** 3
            cx = int(start_x + (x - start_x) * eased)
            cy = int(start_y + (y - start_y) * eased)
            user32.SetCursorPos(cx, cy)
            time.sleep(duration / steps)
        self.action_count += 1

    def move_relative(self, dx: int, dy: int) -> None:
        if self.dry_run:
            self.action_count += 1
            return
        _send(_mouse_input(MOUSEEVENTF_MOVE, int(dx), int(dy)))
        self.action_count += 1

    def _jitter(self, x: int, y: int) -> tuple[int, int]:
        if self.jitter_px <= 0:
            return int(x), int(y)
        return (
            int(x + random.randint(-self.jitter_px, self.jitter_px)),
            int(y + random.randint(-self.jitter_px, self.jitter_px)),
        )

    def click_at(
        self,
        x: int,
        y: int,
        button: str = "left",
        clicks: int = 1,
        interval: float = 0.1,
        move_duration: float = 0.08,
        jitter: bool = True,
    ) -> None:
        if self.dry_run:
            self.action_count += max(1, int(clicks))
            return
        self._pace()
        x, y = self._jitter(x, y) if jitter else (int(x), int(y))
        self.move_to(x, y, move_duration)
        down, up = BUTTON_FLAGS.get(button, BUTTON_FLAGS["left"])
        for index in range(max(1, int(clicks))):
            _send(_mouse_input(down))
            time.sleep(random.uniform(0.035, 0.075))
            _send(_mouse_input(up))
            self.action_count += 1
            if index < clicks - 1:
                time.sleep(max(0.02, interval))

    def mouse_down(self, button: str = "left") -> None:
        if self.dry_run:
            self.action_count += 1
            return
        down, _up = BUTTON_FLAGS.get(button, BUTTON_FLAGS["left"])
        _send(_mouse_input(down))
        self.action_count += 1

    def mouse_up(self, button: str = "left") -> None:
        if self.dry_run:
            self.action_count += 1
            return
        _down, up = BUTTON_FLAGS.get(button, BUTTON_FLAGS["left"])
        _send(_mouse_input(up))
        self.action_count += 1

    def drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration: float = 0.35,
        button: str = "left",
    ) -> None:
        if self.dry_run:
            self.action_count += 2
            return
        self._pace()
        self.move_to(x1, y1, 0.08)
        self.mouse_down(button)
        try:
            steps = max(5, min(45, int(max(0.1, duration) * 55)))
            for i in range(1, steps + 1):
                t = i / steps
                cx = int(x1 + (x2 - x1) * t)
                cy = int(y1 + (y2 - y1) * t)
                user32.SetCursorPos(cx, cy)
                time.sleep(max(0.005, duration / steps))
        finally:
            self.mouse_up(button)
        self.action_count += 1

    def scroll(self, amount: int) -> None:
        if self.dry_run:
            self.action_count += 1
            return
        self._pace()
        _send(_mouse_input(MOUSEEVENTF_WHEEL, 0, 0, int(amount)))
        self.action_count += 1

    def test_key(self, key: str = "f") -> None:
        """设置页的输入测试。调用方负责先聚焦安全目标窗口。"""
        self.press(key)
