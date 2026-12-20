"""Windows 剪贴板最小封装（只用于粘贴 QQ 号，不用于密码）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def set_text(text: str) -> bool:
    """把文本放入剪贴板；失败返回 False。"""
    if not text:
        return False
    import time

    for attempt in range(5):
        try:
            if not user32.OpenClipboard(0):
                time.sleep(0.12)
                continue
            try:
                user32.EmptyClipboard()
                size = (len(text) + 1) * ctypes.sizeof(wintypes.WCHAR)
                handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
                if not handle:
                    return False
                pointer = kernel32.GlobalLock(handle)
                if not pointer:
                    kernel32.GlobalFree(handle)
                    return False
                try:
                    ctypes.memmove(pointer, ctypes.create_unicode_buffer(text), size)
                finally:
                    kernel32.GlobalUnlock(handle)
                if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                    kernel32.GlobalFree(handle)
                    return False
                return True
            finally:
                user32.CloseClipboard()
        except Exception:
            time.sleep(0.12)
    return False


def clear() -> None:
    try:
        if user32.OpenClipboard(0):
            try:
                user32.EmptyClipboard()
            finally:
                user32.CloseClipboard()
    except Exception:
        pass
