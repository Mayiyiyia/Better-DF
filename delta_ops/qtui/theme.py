"""Qt 界面主题常量与统一切换入口。"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme

THEME_MAP = {"light": Theme.LIGHT, "dark": Theme.DARK, "system": Theme.AUTO}
ACCENT = "#F38CB4"


def _scheme_for(theme: Theme):
    """把 Fluent 主题映射到 Qt 原生配色；旧 Qt 没有 ColorScheme 时返回 None。"""
    scheme = getattr(Qt, "ColorScheme", None)
    if scheme is None:
        return None
    return {
        Theme.LIGHT: scheme.Light,
        Theme.DARK: scheme.Dark,
        Theme.AUTO: scheme.Unknown,
    }.get(theme)


def _reapply_mica(window) -> None:
    try:
        window.setMicaEffectEnabled(True)
    except RuntimeError:
        pass


def apply_theme(mode: str, *, window=None) -> Theme:
    """唯一主题入口：Fluent QSS + Qt 原生调色板 + Mica 重刷。

    只调用 qfluentwidgets 的 setTheme 不会修改 QApplication.palette()，
    原生 QLabel/QScrollArea/QTextEdit 在浅色下仍会沿用系统深色底。
    styleHints().setColorScheme 把 Qt 原生配色一起切过去。
    """
    theme = THEME_MAP.get(mode, Theme.AUTO)
    app = QApplication.instance()
    if app is not None:
        hints = app.styleHints()
        scheme = _scheme_for(theme)
        if scheme is not None and hasattr(hints, "setColorScheme"):
            try:
                hints.setColorScheme(scheme)
            except Exception:
                pass

    setTheme(theme)  # 刷新所有已注册 Fluent 控件的主题 QSS

    if window is not None:
        window.update()
        try:
            mica = window.isMicaEffectEnabled()
        except AttributeError:
            mica = False
        if mica:
            # 等窗口重绘后再刷 Mica 明暗。
            QTimer.singleShot(500, lambda: _reapply_mica(window))
    return theme
