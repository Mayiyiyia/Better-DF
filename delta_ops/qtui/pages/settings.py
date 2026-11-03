"""设置页。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CardWidget,
    ComboBox,
    FluentIcon,
    IconWidget,
    InfoBar,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    Theme,
    setTheme,
)

from ..theme import THEME_MAP


class SettingsPage(QWidget):
    """BetterGI 风格：标题 + 全宽设置卡片，左侧图标、右侧控件。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setObjectName("settingsPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("软件设置")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Settings")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        save = PrimaryPushButton("保存并应用")
        save.clicked.connect(self.save)
        header.addWidget(save)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        self.cards = QVBoxLayout(content)
        self.cards.setContentsMargins(2, 4, 10, 4)
        self.cards.setSpacing(10)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        self.theme_box = ComboBox()
        self.theme_box.addItems(["system", "light", "dark"])
        self.theme_box.setCurrentText(app.data.settings.theme_mode)
        self._card(
            FluentIcon.SETTING,
            "软件UI主题",
            "Theme",
            "跟随 Windows 或强制浅色/深色；Qt 界面立即生效",
            self.theme_box,
        )

        self.wegame_edit = QLineEdit(app.data.settings.wegame_path)
        self.wegame_edit.setMinimumWidth(320)
        self._card(
            FluentIcon.GAME,
            "WeGame 启动路径",
            "WeGame Launcher",
            "目前只记录路径；WeGame 登录流程后续接入",
            self._path_control(self.wegame_edit),
        )

        self.launcher_edit = QLineEdit(app.data.settings.launcher_path)
        self.launcher_edit.setMinimumWidth(320)
        self._card(
            FluentIcon.FOLDER,
            "三角洲启动路径",
            "Delta Force Launcher",
            "五账号一键运行使用此路径启动官方启动器",
            self._path_control(self.launcher_edit),
        )

        self.auto_switch = SwitchButton()
        self.auto_switch.setChecked(app.data.settings.auto_mode)
        auto_box = QWidget()
        auto_layout = QVBoxLayout(auto_box)
        auto_layout.setContentsMargins(0, 0, 0, 0)
        auto_layout.setSpacing(5)
        auto_top = QHBoxLayout()
        auto_top.addWidget(QLabel("到点自动上号"))
        auto_top.addStretch(1)
        auto_top.addWidget(self.auto_switch)
        auto_layout.addLayout(auto_top)
        auto_grid = QGridLayout()
        auto_grid.setHorizontalSpacing(8)
        auto_grid.setVerticalSpacing(4)
        self.wake_spin = self._minute_spin(app.data.settings.wake_buffer_minutes)
        self.merge_spin = self._minute_spin(app.data.settings.merge_window_minutes)
        self.retry_spin = self._minute_spin(app.data.settings.retry_minutes)
        self.check_spin = self._minute_spin(app.data.settings.check_period_minutes)
        for index, (label, spin) in enumerate(
            (("唤醒缓冲", self.wake_spin), ("合并窗口", self.merge_spin), ("异常重试", self.retry_spin), ("检查周期", self.check_spin))
        ):
            auto_grid.addWidget(QLabel(label), index // 2, (index % 2) * 2)
            auto_grid.addWidget(spin, index // 2, (index % 2) * 2 + 1)
        auto_layout.addLayout(auto_grid)
        self._card(
            FluentIcon.SYNC,
            "自动模式",
            "Auto Mode",
            "到点自动上号与队列检查参数",
            auto_box,
        )

        self._card(
            FluentIcon.INFO,
            "关于 BetterDF",
            "About",
            "版本 1.1.0 · PySide6 + Fluent Widgets · 只做屏幕识别与常规键鼠输入",
            None,
        )
        self.cards.addStretch(1)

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
        text.setSpacing(1)
        heading = QLabel(title)
        heading.setStyleSheet("font-size:14px;font-weight:600;")
        subtitle = QLabel(english)
        subtitle.setStyleSheet("font-size:10px;color:#8B9BB0;")
        description_label = QLabel(description)
        description_label.setStyleSheet("font-size:10px;color:#8B9BB0;")
        description_label.setWordWrap(True)
        text.addWidget(heading)
        text.addWidget(subtitle)
        text.addWidget(description_label)
        row.addLayout(text, 1)
        if control is not None:
            row.addWidget(control)
        self.cards.addWidget(card)

    def _minute_spin(self, value: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 120.0)
        spin.setDecimals(1)
        spin.setSingleStep(0.5)
        spin.setSuffix(" 分")
        spin.setValue(float(value))
        spin.setMinimumWidth(88)
        return spin

    def _path_control(self, edit: QLineEdit) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit, 1)
        browse = PushButton("选择")
        browse.clicked.connect(lambda _checked=False, target=edit: self._browse(target))
        row.addWidget(browse)
        return box

    def _browse(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 exe", target.text(), "可执行文件 (*.exe)")
        if path:
            target.setText(path)

    def save(self) -> None:
        mode = self.theme_box.currentText()
        self.app.data.settings.theme_mode = mode
        self.app.data.settings.wegame_path = self.wegame_edit.text().strip()
        self.app.data.settings.launcher_path = self.launcher_edit.text().strip()
        self.app.data.settings.auto_mode = self.auto_switch.isChecked()
        self.app.data.settings.wake_buffer_minutes = self.wake_spin.value()
        self.app.data.settings.merge_window_minutes = self.merge_spin.value()
        self.app.data.settings.retry_minutes = self.retry_spin.value()
        self.app.data.settings.check_period_minutes = self.check_spin.value()
        self.app.save_data()
        setTheme(THEME_MAP.get(mode, Theme.AUTO))
        InfoBar.success("已保存", "设置已保存", parent=self, duration=2200)
