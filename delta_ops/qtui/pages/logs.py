"""运行日志页：实时日志（人话化/去重/标色，全部显示）+ 游戏内日志开关。

文件日志保持详细原样；这里只做显示层清洗（见 delta_ops.log_display）。
"""

from __future__ import annotations

import html
from datetime import datetime

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QTextCursor, QTextOption
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    PushButton,
    SwitchButton,
    TextEdit,
    isDarkTheme,
    setCustomStyleSheet,
)

from delta_ops.log_display import LogDisplayBuffer

MONO_QSS = (
    "TextEdit{font-family:'Cascadia Mono','Consolas','Microsoft YaHei UI';"
    "font-size:12px;padding:10px;}"
)

# 级别标色：浅/深主题各一套，保证可读。
_COLORS = {
    True: {  # 深色
        "WARNING": "#FFC857",
        "ERROR": "#FF7A7A",
        "CRITICAL": "#FF7A7A",
        "SUCCESS": "#7BD88F",
        "stamp": "#9AA4B2",
    },
    False: {  # 浅色
        "WARNING": "#9A6B00",
        "ERROR": "#C62828",
        "CRITICAL": "#C62828",
        "SUCCESS": "#1E7D32",
        "stamp": "#6B7280",
    },
}


class LogPage(QWidget):
    """Fluent Design 任务日志页（qfluentwidgets）。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setObjectName("logPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("运行日志")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        self.status_label = CaptionLabel("等待任务…")
        self.status_label.setObjectName("pageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(self.status_label)
        header.addLayout(title_box, 1)
        layout.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(12)
        toolbar.addWidget(QLabel("在游戏内显示日志"))
        self.show_in_game = SwitchButton()
        self.show_in_game.setChecked(bool(app.data.settings.overlay_enabled))
        self.show_in_game.checkedChanged.connect(self._on_toggle)
        toolbar.addWidget(self.show_in_game)
        toolbar.addStretch(1)
        clear = PushButton("清空日志")
        clear.clicked.connect(self.clear)
        toolbar.addWidget(clear)
        layout.addLayout(toolbar)

        self.text = TextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("暂无运行日志")
        # 长行任意位置换行、无横向滚动。
        self.text.setLineWrapMode(TextEdit.WidgetWidth)
        self.text.setWordWrapMode(QTextOption.WrapAnywhere)
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._buffer = LogDisplayBuffer()
        self._dirty = False
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_pending)
        # 追加字体/内边距，不覆盖 Fluent 的主题背景与边框。
        setCustomStyleSheet(self.text, MONO_QSS, MONO_QSS)
        layout.addWidget(self.text, 1)

    # ------------------------------------------------------------------ 状态
    def _on_toggle(self, checked: bool) -> None:
        self.app.set_overlay_enabled(bool(checked))

    def sync_toggle(self, enabled: bool) -> None:
        self.show_in_game.blockSignals(True)
        self.show_in_game.setChecked(bool(enabled))
        self.show_in_game.blockSignals(False)

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def clear(self) -> None:
        self._buffer.clear()
        self._dirty = False
        self.text.clear()
        self.status_label.setText("等待任务…")
        overlay = getattr(self.app, "overlay", None)
        if overlay is not None:
            overlay.clear()

    # ------------------------------------------------------------------ 日志
    def append_log(self, message: str, level: str = "INFO") -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        # DEBUG 与噪音行在 buffer 内抑制；连续重复合并计数。
        self._buffer.append(stamp, level, message)
        self._dirty = True
        if not self._flush_timer.isActive():
            self._flush_timer.start(120)
        self.status_label.setText("运行中…")

    def _flush_pending(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        self._render()

    def _render(self) -> None:
        colors = _COLORS[bool(isDarkTheme())]
        lines = []
        for entry in self._buffer.visible():
            level_color = colors.get(entry.level)
            level_html = (
                f'<span style="color:{level_color}">{entry.level_cn}</span>'
                if level_color
                else entry.level_cn
            )
            body = html.escape(entry.display_text)
            if level_color:
                body = f'<span style="color:{level_color}">{body}</span>'
            # 时间 / 级别 / 内容三列对齐（等宽字体 + 全角空格补齐级别）。
            lines.append(
                f'<span style="color:{colors["stamp"]}">{entry.stamp}</span>'
                f"&nbsp;&nbsp;{level_html}&nbsp;&nbsp;{body}"
            )
        self.text.setHtml("<br>".join(lines))
        self.text.moveCursor(QTextCursor.End)
        QTimer.singleShot(0, self.scroll_to_bottom)

    def scroll_to_bottom(self) -> None:
        bar = self.text.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.text.moveCursor(QTextCursor.End)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 打开日志页时按当前主题重渲染标色，并滚到最新。
        self._render()
