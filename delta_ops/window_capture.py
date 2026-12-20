"""PrintWindow 窗口截图：只抓目标窗口，不包含覆盖其上的悬浮窗。

参考三月七小助手的 capture_window_background：
- PrintWindow flag 3 = 只抓客户区 + 强制完整渲染；
- 失败时再试 flag 2 / 0；
- 成功返回 BGR ndarray，失败/不支持返回 None，由调用方回退 mss。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

from .vision import Region
from .windows import client_area

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

DIB_RGB_COLORS = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.GetDIBits.argtypes = [
    wintypes.HDC,
    wintypes.HBITMAP,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int


def _grab(hwnd: int, width: int, height: int, flag: int) -> "np.ndarray | None":
    if np is None or width <= 0 or height <= 0:
        return None
    window_dc = user32.GetDC(hwnd)
    if not window_dc:
        return None
    mem_dc = gdi32.CreateCompatibleDC(window_dc)
    if not mem_dc:
        user32.ReleaseDC(hwnd, window_dc)
        return None
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    if not bitmap:
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(hwnd, window_dc)
        return None
    old = gdi32.SelectObject(mem_dc, bitmap)
    try:
        if not user32.PrintWindow(hwnd, mem_dc, flag):
            return None
        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height  # 负数 = 从上到下
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0  # BI_RGB
        buffer = ctypes.create_string_buffer(width * height * 4)
        if not gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(info), DIB_RGB_COLORS):
            return None
        image = np.frombuffer(buffer, dtype=np.uint8).reshape(height, width, 4)
        return image[:, :, :3].copy()
    finally:
        if old:
            gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(hwnd, window_dc)


def capture_client(hwnd: int, region: Region | None = None) -> "np.ndarray | None":
    """抓取窗口客户区（或其中一块）；失败返回 None。"""
    if not hwnd:
        return None
    area = client_area(hwnd)
    if area is None:
        return None
    target = region or Region(area.x, area.y, area.width, area.height)
    # 目标区域必须完整落在客户区内，否则交给 mss。
    if (
        target.left < area.x
        or target.top < area.y
        or target.left + target.width > area.x + area.width
        or target.top + target.height > area.y + area.height
    ):
        return None

    # flag 3：只抓客户区 + 强制渲染。
    frame = _grab(hwnd, area.width, area.height, 3)
    if frame is not None:
        offset_x = target.left - area.x
        offset_y = target.top - area.y
        return frame[offset_y : offset_y + target.height, offset_x : offset_x + target.width]

    # 有些游戏只支持整窗抓取：flag 2 / 0 用窗口尺寸，再裁到客户区。
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    offset_x = area.x - rect.left
    offset_y = area.y - rect.top
    for flag in (2, 0):
        frame = _grab(hwnd, width, height, flag)
        if frame is None:
            continue
        client = frame[
            offset_y : offset_y + area.height,
            offset_x : offset_x + area.width,
        ]
        if client.size == 0:
            continue
        target_x = target.left - area.x
        target_y = target.top - area.y
        cropped = client[
            target_y : target_y + target.height,
            target_x : target_x + target.width,
        ]
        if cropped.size:
            return cropped
    return None
