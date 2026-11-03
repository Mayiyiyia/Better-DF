"""运行日志页。"""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import InfoBar, InfoBarPosition, PushButton, SwitchButton, TextEdit


class LogPage(QWidget):
    """March7th / BetterGI 风格任务日志页。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("logPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("运行日志")
        title.setObjectName("pageTitle")
        self.status_label = QLabel("等待任务…")
        self.status_label.setObjectName("pageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(self.status_label)
        header.addLayout(title_box, 1)
        layout.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        stop = PushButton("停止任务 (F12)")
        stop.clicked.connect(lambda: self._info("请按 F12 或在队列窗口停止"))
        pause = PushButton("暂停任务 (F10)")
        pause.clicked.connect(lambda: self._info("队列实时暂停将在下一阶段接入"))
        toolbar.addWidget(stop)
        toolbar.addWidget(pause)
        toolbar.addWidget(QLabel("在游戏内显示日志"))
        self.show_in_game = SwitchButton()
        self.show_in_game.setChecked(False)
        self.show_in_game.checkedChanged.connect(
            lambda checked: self._info("游戏内日志开关：开" if checked else "游戏内日志开关：关")
        )
        toolbar.addWidget(self.show_in_game)
        schedule = PushButton("配置定时任务")
        schedule.clicked.connect(lambda: self._info("定时任务尚未配置"))
        toolbar.addWidget(schedule)
        pending = QLabel("尚未配置定时任务")
        pending.setStyleSheet("color:#8B9BB0;font-size:11px;")
        toolbar.addWidget(pending)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        self.text = TextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("暂无运行日志")
        self.text.setStyleSheet(
            "QTextEdit{background:#30353D;color:#E6EDF6;border:1px solid #414852;"
            "border-radius:6px;font-family:'Cascadia Mono';font-size:12px;padding:10px;}"
        )
        layout.addWidget(self.text, 1)

    def _info(self, message: str) -> None:
        InfoBar.info("提示", message, parent=self, position=InfoBarPosition.TOP, duration=2200)

    def append_log(self, message: str) -> None:
        from datetime import datetime

        self.text.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        self.status_label.setText("任务日志")
