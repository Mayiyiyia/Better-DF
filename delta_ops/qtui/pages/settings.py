"""设置页：游戏路径（可自动查找）、版本号。改动实时保存，没有保存按钮。界面深浅色在侧栏底部切换。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    CardWidget,
    FluentIcon,
    IconWidget,
    LineEdit,
    PushButton,
    ScrollArea,
    StrongBodyLabel,
)

import logging

from qfluentwidgets import InfoBar

from delta_ops.constants import VERSION
from delta_ops.launcher_finder import find_launcher, is_valid_launcher

logger = logging.getLogger(__name__)



class SettingsPage(QWidget):
    """Fluent Design 设置页：标题 + 全宽设置卡片，左侧图标、右侧控件。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setObjectName("settingsPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("软件设置")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        subtitle = CaptionLabel("Settings")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        root.addLayout(header)

        scroll = ScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self.cards = QVBoxLayout(content)
        self.cards.setContentsMargins(2, 4, 10, 4)
        self.cards.setSpacing(12)
        scroll.setWidget(content)
        # 必须在 setWidget 之后：让滚动区和内容透明，背景交给 Fluent/Mica。
        scroll.enableTransparentBackground()
        root.addWidget(scroll, 1)

        self.launcher_edit = LineEdit(self)
        self.launcher_edit.setText(app.data.settings.launcher_path)
        self.launcher_edit.setFixedWidth(280)
        self._card(
            FluentIcon.FOLDER,
            "游戏路径",
            "Delta Force Launcher",
            "官方启动器 exe，脚本用它启动游戏；为空或失效时自动查找",
            self._path_control(self.launcher_edit),
        )

        self._card(
            FluentIcon.INFO,
            "版本号",
            "About",
            f"版本 {VERSION} · PySide6 + Fluent Widgets · 只做屏幕识别与常规键鼠输入",
            None,
        )
        self.cards.addStretch(1)

        # 改了就实时保存：输入防抖 600ms 写盘，选择文件后同样触发。
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._save_now)
        self.launcher_edit.textChanged.connect(lambda _text="": self._save_timer.start())
        # 路径为空或失效时打开设置自动查找，找到自动填入并实时保存。
        if not is_valid_launcher(self.launcher_edit.text()):
            QTimer.singleShot(0, lambda: self.auto_find_launcher(manual=False))

    def auto_find_launcher(self, manual: bool = True) -> None:
        found = find_launcher(self.launcher_edit.text())
        if found:
            if str(found) != self.launcher_edit.text().strip():
                self.launcher_edit.setText(str(found))  # 触发防抖实时保存
            logger.info("启动器路径自动查找成功：%s", found)
            if manual:
                InfoBar.success("已找到启动器", str(found), parent=self, duration=3000)
        else:
            logger.info("启动器路径自动查找未找到，请手动选择")
            if manual:
                InfoBar.warning("没找到启动器", "请点“选择”手动指定官方启动器 exe", parent=self, duration=4000)

    def _card(self, icon, title: str, english: str, description: str, control: QWidget | None) -> None:
        card = CardWidget()
        card.setMinimumHeight(86)
        row = QHBoxLayout(card)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(14)
        icon_widget = IconWidget(icon)
        icon_widget.setFixedSize(26, 26)
        row.addWidget(icon_widget)
        text = QVBoxLayout()
        text.setSpacing(2)
        heading = StrongBodyLabel(title)
        subtitle = CaptionLabel(english)
        description_label = CaptionLabel(description)
        description_label.setWordWrap(True)
        text.addWidget(heading)
        text.addWidget(subtitle)
        text.addWidget(description_label)
        row.addLayout(text, 1)
        if control is not None:
            row.addWidget(control)
        self.cards.addWidget(card)

    def _path_control(self, edit: LineEdit) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(edit, 1)
        auto = PushButton("自动查找")
        auto.clicked.connect(lambda _checked=False: self.auto_find_launcher(manual=True))
        row.addWidget(auto)
        browse = PushButton("选择")
        browse.clicked.connect(lambda _checked=False, target=edit: self._browse(target))
        row.addWidget(browse)
        return box

    def _browse(self, target: LineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 exe", target.text(), "可执行文件 (*.exe)")
        if path:
            target.setText(path)

    def _save_now(self) -> None:
        self.app.data.settings.launcher_path = self.launcher_edit.text().strip()
        self.app.save_data()  # 写盘失败由 save_data 记日志
