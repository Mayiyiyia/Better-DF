"""游戏内日志悬浮窗：置顶、鼠标穿透，显示在游戏窗口左下角。

1.1.0 改造（借鉴 ZZZ 一条龙的固定面板 + 增量追加 + 布局后滚到底，
三月七小助手的推送式刷新；独立实现）：
- 视觉风格不变：无边框半透明圆角面板，标题栏 + 版本徽章 + 暂停徽章；
- 尺寸固定 520x280 逻辑像素，不随游戏窗口/日志内容变化；
- 正文 QPlainTextEdit 只读、WrapAnywhere 换行、隐藏滚动条、限 200 行；
- 日志增量追加（50ms 合批），每次追加后在布局完成时滚到底，
  始终显示最新一行；只显示 INFO 及以上，DEBUG 进文件/日志页；
- 300ms 定时器只管位置/可见性/暂停徽章，不拉日志、不改尺寸；
- 截图防污染首选 WDA_EXCLUDEFROMCAPTURE：把遮罩排除出屏幕捕获，
  截图前不再隐藏窗口。真隐藏/恢复会让 Qt 可见状态与 Win32 脱节、
  恢复后无 repaint，曾导致进游戏后遮罩冻结在旧帧；只有排除不可用
  时才回退隐藏/恢复，且恢复经 Qt 信号回 GUI 线程强制重绘+滚到底。
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QTextCursor, QTextOption
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from delta_ops import VERSION
from delta_ops.crafting.window import find_game_window
from delta_ops.overlay_buffer import (
    OVERLAY_MAX_LINES,
    CaptureExclusionState,
    CaptureGuardState,
    OverlayLogBuffer,
    OverlayStats,
)
from delta_ops.windows import (
    client_area,
    exclude_from_capture,
    find_window,
    foreground_hwnd,
    hide_window,
    is_window_minimized,
    is_window_visible,
    monitor_rect,
    set_click_through,
    show_window_no_activate,
    window_dpr,
)

logger = logging.getLogger("delta_ops")


class LogOverlay(QWidget):
    """游戏窗口左下角的只读日志浮窗（固定尺寸、换行、跟随最新）。"""

    DEFAULT_WIDTH = 520
    DEFAULT_HEIGHT = 280
    MAX_LINES = OVERLAY_MAX_LINES
    MARGIN = 14

    # 工作线程截图恢复后发出，排队回 GUI 线程强制重绘（防旧帧冻结）。
    _repaint_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)

        self._buffer = OverlayLogBuffer(self.MAX_LINES)
        self._pending: list[str] = []
        self._enabled = True
        self._running = False
        self._paused = False
        self._native_ready = False
        self._hwnd = 0
        self._capture_guard = CaptureGuardState()
        self._capture_exclusion = CaptureExclusionState()
        self._exclusion_warned = False
        self._hidden_for_capture = False
        self._stats = OverlayStats()
        self._repaint_requested.connect(self._force_repaint)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.panel = QFrame(self)
        self.panel.setObjectName("gameLogPanel")
        outer.addWidget(self.panel)

        inner = QVBoxLayout(self.panel)
        inner.setContentsMargins(16, 12, 16, 12)
        inner.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.title_label = QLabel("任务日志", self.panel)
        self.title_label.setObjectName("gameLogTitle")
        self.version_badge = QLabel(f"v{VERSION}", self.panel)
        self.version_badge.setObjectName("gameLogBadge")
        self.version_badge.setAlignment(Qt.AlignCenter)
        self.pause_badge = QLabel("已暂停", self.panel)
        self.pause_badge.setObjectName("gameLogPauseBadge")
        self.pause_badge.setAlignment(Qt.AlignCenter)
        self.pause_badge.hide()

        self.hotkey_label = QLabel("按下 F12 停止 · F11 暂停/继续", self.panel)
        self.hotkey_label.setObjectName("gameLogHotkey")
        self.hotkey_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        header.addWidget(self.title_label)
        header.addWidget(self.version_badge)
        header.addWidget(self.pause_badge)
        header.addStretch(1)
        header.addWidget(self.hotkey_label)
        inner.addLayout(header)

        self.body = QPlainTextEdit(self.panel)
        self.body.setObjectName("gameLogBody")
        self.body.setReadOnly(True)
        self.body.setFocusPolicy(Qt.NoFocus)
        self.body.setFrameShape(QFrame.NoFrame)
        self.body.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.body.setWordWrapMode(QTextOption.WrapAnywhere)
        self.body.setMaximumBlockCount(self.MAX_LINES)
        self.body.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.body.setPlainText("等待运行日志…")
        self._apply_font()
        inner.addWidget(self.body, 1)
        # 折行改变内容高度时也滚到底，双保险保证最新一行可见。
        self.body.verticalScrollBar().rangeChanged.connect(
            lambda _min, _max: self._scroll_to_bottom()
        )

        self._apply_style()
        self.setFixedSize(self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT)
        self.hide()

        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_pending)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh_position)
        self._timer.start(300)

    # ---------------------------------------------------------------- style
    def _apply_font(self) -> None:
        if sys.platform == "win32":
            font = QFont("NSimSun", 10)
        else:
            font = QFont("DejaVu Sans Mono", 10)
        self.body.setFont(font)

    def _apply_style(self) -> None:
        self.panel.setStyleSheet(
            """
            QFrame#gameLogPanel {
                background-color: rgba(16, 20, 28, 186);
                border: 1px solid rgba(255, 255, 255, 38);
                border-radius: 16px;
            }
            QLabel#gameLogTitle {
                color: rgba(255, 244, 250, 240);
                font-size: 14px;
                font-weight: 700;
                background: transparent;
            }
            QLabel#gameLogBadge {
                color: rgb(41, 22, 34);
                background-color: rgba(241, 140, 185, 220);
                border-radius: 9px;
                padding: 1px 8px;
                font-size: 11px;
                font-weight: 700;
            }
            QLabel#gameLogPauseBadge {
                color: rgb(52, 36, 8);
                background-color: rgba(255, 196, 84, 235);
                border-radius: 9px;
                padding: 1px 8px;
                font-size: 11px;
                font-weight: 700;
            }
            QPlainTextEdit#gameLogBody {
                color: rgba(244, 247, 252, 235);
                background: transparent;
                border: none;
            }
            QLabel#gameLogHotkey {
                color: rgba(255, 244, 250, 220);
                font-size: 12px;
                background: transparent;
            }
            """
        )

    # ---------------------------------------------------------------- data
    def append_line(self, level: str, message: str) -> None:
        added = self._buffer.append(level, message)
        if not added:
            return
        self._stats.record_received(len(added))
        self._pending.extend(added)
        if not self._flush_timer.isActive():
            self._flush_timer.start(50)

    def _flush_pending(self) -> None:
        if not self._pending:
            return
        lines, self._pending = self._pending, []
        if len(self._buffer) == len(lines) and self.body.toPlainText() == "等待运行日志…":
            self.body.clear()
        for line in lines:
            self.body.appendPlainText(line)
        self._stats.record_rendered(len(lines))
        # 显式失效重绘区：窗口曾被 Win32 隐藏过时 Qt 可能不自动 repaint。
        self.body.viewport().update()
        # 布局完成后滚到底：append 后立即读 maximum 仍是旧值。
        QTimer.singleShot(0, self._scroll_to_bottom)

    def _force_repaint(self) -> None:
        """GUI 线程槽：截图恢复/状态脱节后强制重绘并滚到最新一行。"""
        if self._enabled and self._running and self.isVisible():
            if self._hwnd and not is_window_visible(self._hwnd) and not self._capture_guard.hidden:
                # Qt 以为可见、Win32 却隐藏：补显示，避免画面停在旧帧。
                show_window_no_activate(self._hwnd)
        self._scroll_to_bottom()
        self.body.viewport().update()
        self.panel.update()
        self.update()

    def _scroll_to_bottom(self) -> None:
        bar = self.body.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.body.moveCursor(QTextCursor.End)

    def clear(self) -> None:
        self._buffer.clear()
        self._pending.clear()
        self._stats.reset()
        self.body.setPlainText("等待运行日志…")

    # ---------------------------------------------------------------- state
    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._refresh_position()

    def set_running(self, running: bool) -> None:
        running = bool(running)
        if running and not self._running:
            self._stats.reset()
        if not running and self._running:
            # 自检计数只在任务结束写一条 DEBUG，不刷屏。
            logger.debug(
                "遮罩自检：%s；捕获排除=%s",
                self._stats.summary(),
                "已排除" if self._capture_exclusion.excluded else "未排除（回退隐藏/恢复）",
            )
        self._running = running
        if not self._running:
            self._paused = False
            self.pause_badge.hide()
        self.hotkey_label.setText(
            "按下 F12 停止 · F11 暂停" if self._running else "按下 F12 停止 · F11 暂停/继续"
        )
        self._refresh_position()

    def set_paused(self, paused: bool) -> None:
        """只更新徽章/提示；暂停/继续日志由页面统一写一条，避免重复。"""
        self._paused = bool(paused)
        self.pause_badge.setVisible(self._paused)
        if self._paused:
            self.hotkey_label.setText("按下 F12 停止 · F11 继续")
        elif self._running:
            self.hotkey_label.setText("按下 F12 停止 · F11 暂停")
        else:
            self.hotkey_label.setText("按下 F12 停止 · F11 暂停/继续")
        self._refresh_position()

    # ---------------------------------------------------------------- position
    def _anchor(self) -> tuple[int, int, int, int, int] | None:
        """返回 (游戏窗口句柄, 客户区物理 left/top/width/height)。"""
        if not self._enabled or not self._running:
            return None
        candidates = [
            find_game_window(),
            find_window("三角洲行动"),
            find_window("三角洲自动特勤处"),
        ]
        foreground = foreground_hwnd()
        window = next(
            (item for item in candidates if item is not None and item.hwnd == foreground),
            None,
        ) or next((item for item in candidates if item is not None), None)
        if window is None or is_window_minimized(window.hwnd):
            return None
        area = client_area(window.hwnd)
        if area is None:
            return None
        return window.hwnd, area.x, area.y, area.width, area.height

    def _refresh_position(self) -> None:
        # 截图隐藏期间不重显；隐藏超时未恢复则自动恢复（防竞态卡死）。
        if not self._capture_guard.should_display():
            return
        anchor = self._anchor()
        if anchor is None:
            self.hide()
            return

        game_hwnd, left, top, phys_w, phys_h = anchor
        dpr = window_dpr(game_hwnd) or 1.0
        mon_left, mon_top, _mon_w, _mon_h = monitor_rect(game_hwnd)

        # 固定尺寸：只随 DPI 由 Qt 逻辑像素处理，不随游戏窗口变化。
        width, height = self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT
        if self.width() != width or self.height() != height:
            self.setFixedSize(width, height)
        # 位置锚定游戏客户区左下角；游戏窗口比遮罩小时钳制在客户区内。
        game_w = phys_w / dpr
        game_h = phys_h / dpr
        pos_x = int(round(mon_left + (left - mon_left) / dpr)) + self.MARGIN
        pos_y = (
            int(round(mon_top + (top - mon_top) / dpr + game_h - height))
            - self.MARGIN
        )
        client_left = int(round(mon_left + (left - mon_left) / dpr))
        client_top = int(round(mon_top + (top - mon_top) / dpr))
        if game_w < width + self.MARGIN:
            pos_x = max(client_left, client_left + int(game_w) - width)
        pos_y = max(pos_y, client_top)
        if self.x() != pos_x or self.y() != pos_y:
            self.move(pos_x, pos_y)

        if not self.isVisible():
            self.show()
            QTimer.singleShot(0, self._scroll_to_bottom)
        self._hwnd = int(self.winId())
        if not self._native_ready:
            if set_click_through(self._hwnd, True):
                self._native_ready = True
        if self._capture_exclusion.should_try:
            # 首选：把遮罩排除出屏幕捕获，之后截图前再也不隐藏窗口。
            if self._capture_exclusion.record_attempt(exclude_from_capture(self._hwnd)):
                logger.info("遮罩已排除出屏幕捕获，截图时不再隐藏遮罩")
            elif self._capture_exclusion.gave_up and not self._exclusion_warned:
                self._exclusion_warned = True
                logger.warning(
                    "遮罩捕获排除设置失败（系统可能低于 Win10 2004），"
                    "截图时回退临时隐藏/恢复并强制重绘"
                )
        if self.isVisible() and not is_window_visible(self._hwnd):
            # Qt/Win32 可见状态脱节（曾被截图隐藏）：补显示并重绘。
            show_window_no_activate(self._hwnd)
            self._force_repaint()
        elif self.isVisible():
            # 300ms 周期失效重绘区，杜绝画面长期停在旧帧。
            self.body.viewport().update()

    # ---------------------------------------------------------------- capture guard
    def hide_for_capture(self) -> str:
        """截图前处理（工作线程调用，只做 Win32 操作，不碰 Qt 控件）。

        返回 "excluded"：已排除出捕获，不隐藏窗口（首选，防冻结）；
        "hidden"：排除不可用，本次真隐藏，截图后必须恢复；
        "none"：遮罩当前没显示，无需处理。
        """
        hwnd = self._hwnd
        decision = self._capture_exclusion.prepare_for_capture(
            window_visible=bool(hwnd and is_window_visible(hwnd))
        )
        if decision != "hidden":
            return decision
        if hide_window(hwnd):
            self._capture_guard.hide()
            self._hidden_for_capture = True
            return "hidden"
        return "none"

    def show_after_capture(self) -> None:
        """截图后恢复（仅真隐藏过才会被 vision 调用）。

        Win32 补显示后经信号回 GUI 线程强制重绘+滚到底：
        只 ShowWindow 不 repaint 正是遮罩冻结在旧帧的原因。
        """
        self._capture_guard.show()
        if not self._hidden_for_capture:
            return
        self._hidden_for_capture = False
        if self._hwnd and self._enabled and self._running:
            show_window_no_activate(self._hwnd)
        self._repaint_requested.emit()

    def closeEvent(self, event) -> None:  # noqa: N802
        logger.debug(
            "遮罩自检（关闭）：%s；捕获排除=%s",
            self._stats.summary(),
            "已排除" if self._capture_exclusion.excluded else "未排除",
        )
        self._timer.stop()
        self._flush_timer.stop()
        super().closeEvent(event)
