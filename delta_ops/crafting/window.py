"""P4 只找游戏窗口，避免误把启动器当成游戏。"""

from __future__ import annotations

from ..windows import WindowInfo, list_windows


def find_game_window(title: str = "三角洲行动", class_name: str = "UnrealWindow") -> WindowInfo | None:
    for window in list_windows():
        if window.class_name != class_name:
            continue
        if title and title not in window.title:
            continue
        return window
    return None
