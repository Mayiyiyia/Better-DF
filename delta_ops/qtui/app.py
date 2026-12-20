"""Qt 主窗口与入口。"""

from __future__ import annotations

import logging
import re
import sys

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QVBoxLayout, QWidget
from qfluentwidgets import (
    FluentIcon,
    FluentWindow,
    setThemeColor,
    isDarkTheme,
    SegmentedWidget,
)

from delta_ops.constants import APP_ICON, LOG_DIR, VERSION
from delta_ops.crafting.store import CraftStateStore
from delta_ops.logging_setup import setup_logging
from delta_ops.storage import Store
from delta_ops.vision import register_capture_guard

from .overlay import LogOverlay
from .pages.flow_editor import FlowEditorPage
from .pages.logs import LogPage
from .pages.notifications import NotificationsPage
from .pages.overview import OverviewPage
from .pages.settings import SettingsPage
from .theme import ACCENT, apply_theme

logger = logging.getLogger(__name__)


def _patch_nav_icon_alignment() -> None:
    """侧栏按钮加高后，图标仍固定在 y=10；改成和文字一起垂直居中。"""
    try:
        from qfluentwidgets.common.color import autoFallbackThemeColor
        from qfluentwidgets.common.config import isDarkTheme
        from qfluentwidgets.common.icon import drawIcon
        from qfluentwidgets.components.navigation.navigation_widget import NavigationPushButton

        if getattr(NavigationPushButton, "_betterdf_icon_patched", False):
            return

        def paintEvent(self, event):  # noqa: N802
            painter = QPainter(self)
            painter.setRenderHints(
                QPainter.Antialiasing
                | QPainter.TextAntialiasing
                | QPainter.SmoothPixmapTransform
            )
            painter.setPen(Qt.NoPen)
            if self.isPressed:
                painter.setOpacity(0.7)
            if not self.isEnabled():
                painter.setOpacity(0.4)

            color = 255 if isDarkTheme() else 0
            margins = self._margins()
            padding_left, padding_right = margins.left(), margins.right()
            global_rect = QRect(self.mapToGlobal(QPoint()), self.size())

            if self._canDrawIndicator():
                painter.setBrush(QColor(color, color, color, 6 if self.isEnter else 10))
                painter.drawRoundedRect(self.rect(), 5, 5)
                painter.setBrush(
                    autoFallbackThemeColor(
                        self.lightIndicatorColor, self.darkIndicatorColor
                    )
                )
                painter.drawRoundedRect(self.indicatorRect(), 1.5, 1.5)
            elif (
                (self.isEnter and global_rect.contains(QCursor.pos()))
                or self.isAboutSelected
            ) and self.isEnabled():
                painter.setBrush(
                    QColor(color, color, color, 6 if self.isAboutSelected else 10)
                )
                painter.drawRoundedRect(self.rect(), 5, 5)

            # 图标垂直居中，和文字对齐。
            icon_y = (self.height() - 16) / 2
            drawIcon(self._icon, painter, QRectF(11.5 + padding_left, icon_y, 16, 16))

            if self.isCompacted:
                return
            painter.setFont(self.font())
            painter.setPen(self.textColor())
            left = 44 + padding_left if not self.icon().isNull() else padding_left + 16
            painter.drawText(
                QRectF(
                    left,
                    0,
                    self.width() - 13 - left - padding_right,
                    self.height(),
                ),
                Qt.AlignVCenter,
                self.text(),
            )

        NavigationPushButton.paintEvent = paintEvent
        NavigationPushButton._betterdf_icon_patched = True
    except Exception as exc:
        logger.debug("侧栏图标对齐补丁未生效：%s", exc)


_patch_nav_icon_alignment()


class LogRelay(QObject):
    message = Signal(str, str)  # level, message


class QtApp(FluentWindow):
    # Windows 通知必须在 GUI 线程弹出；后台线程经信号转交。
    windowsNotification = Signal(str, str)

    def __init__(self, *, autostart: bool = False):
        super().__init__()
        self.setWindowTitle(f"Better · 三角洲自动特勤处 · v{VERSION}")
        if APP_ICON.exists():
            self.setWindowIcon(QIcon(str(APP_ICON)))
        self.resize(1120, 720)
        self.setMinimumSize(1000, 640)
        self._autostart = autostart
        self.store = Store()
        self.data = self.store.load()
        self.craft_store = CraftStateStore(self.store.config_file.with_name("craft_state.json"))
        # 标题栏从窗口最左边开始，图标与侧栏左边距对齐（见 resizeEvent）。
        self.titleBar.hBoxLayout.setContentsMargins(14, 0, 0, 0)
        setThemeColor(ACCENT)
        apply_theme(self.data.settings.theme_mode, window=self)

        self.log_relay = LogRelay()
        self.log_relay.message.connect(self._on_log)
        setup_logging(sink=self.log_relay.message.emit)

        self.logs = LogPage(self)
        self.overview = OverviewPage(self)
        self.flow_editor = FlowEditorPage(self)
        self.notifications_page = NotificationsPage(self)
        self.settings_page = SettingsPage(self)
        self.addSubInterface(self.overview, FluentIcon.HOME, "总览")
        self.addSubInterface(self.flow_editor, FluentIcon.EDIT, "流程编辑")
        self.addSubInterface(self.logs, FluentIcon.HISTORY, "运行日志")
        self.addSubInterface(self.notifications_page, FluentIcon.RINGER, "通知")
        self.addSubInterface(self.settings_page, FluentIcon.SETTING, "设置")
        self._install_tray()
        # 侧栏比例：更宽、每项更高，图标+文字更醒目。
        self.navigationInterface.setExpandWidth(200)
        self.navigationInterface.setMinimumExpandWidth(200)
        self.navigationInterface.setCollapsible(False)
        self.navigationInterface.expand(useAni=False)
        # 固定侧栏宽度，避免首次点击/窗口布局时被压成一半再弹回。
        self.navigationInterface.setFixedWidth(200)
        # 隐藏内置的返回箭头和汉堡按钮：前者没有历史时不可用，后者会把侧栏压成半折叠。
        # 只隐藏不删除，qfluentwidgets 内部仍会引用这两个控件。
        self.navigationInterface.setReturnButtonVisible(False)
        self.navigationInterface.setMenuButtonVisible(False)
        try:
            self.navigationInterface.panel.setFixedWidth(200)
        except Exception:
            pass
        try:
            from qfluentwidgets.components.navigation.navigation_widget import (
                NavigationPushButton,
                NavigationTreeWidget,
            )

            panel = self.navigationInterface.panel
            # 顶部留 48px：标题栏高 48 且已铺满整宽，会盖住侧栏顶部。
            # 左右各 5px，让 190px 的导航项恰好铺满 200px 侧栏。
            panel.topLayout.setContentsMargins(5, 48, 5, 0)
            panel.topLayout.setSpacing(8)

            # 外层树节点也必须是 48，否则内部 48 的按钮会被 36 的外层裁掉一半。
            for item in self.navigationInterface.findChildren(NavigationTreeWidget):
                item.setFixedHeight(48)
            for item in self.navigationInterface.findChildren(NavigationPushButton):
                item.setFixedHeight(48)
        except Exception:
            pass

        self._install_theme_switch()
        self.overlay = LogOverlay()
        register_capture_guard(self.overlay.hide_for_capture, self.overlay.show_after_capture)
        self.overlay.set_enabled(bool(self.data.settings.overlay_enabled))
        self._restore_recent_logs()
        self._center()
        # 首次显示时主动完成一次导航布局，避免侧栏第一下点击才恢复正常。
        QTimer.singleShot(0, self._stabilize_navigation)
        if self._autostart:
            QTimer.singleShot(600, self.overview.start_run)

    def _restore_recent_logs(self) -> None:
        """启动时把最近 100 行文件日志读回日志页/悬浮窗，避免重启后空白。"""
        path = LOG_DIR / "betterdf.log"
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[-100:]
        except OSError:
            return
        # 新格式：2026-12-19 21:30:05,123 | INFO | [模块] 消息
        # 兼容旧格式：2026-12-19 21:30:05  INFO  消息
        pattern = re.compile(
            r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:,\d{3})?"
            r"(?:\s*\|\s*|\s+)(\w+)\s*(?:\|\s*(?:\[[^\]]+\]\s*)?)?(.*)$"
        )
        entries = []
        for line in lines:
            match = pattern.match(line)
            if match:
                entries.append((match.group(1), match.group(2)))
        if not entries:
            return
        self.logs.append_log("===== 重启恢复最近日志 =====", "INFO")
        self.overlay.append_line("INFO", "===== 重启恢复最近日志 =====")
        for level, message in entries:
            self.logs.append_log(message, level)
            self.overlay.append_line(level, message)
        self.logs.status_label.setText("已恢复最近日志（继续运行会追加新日志）")
        QTimer.singleShot(0, self.logs.scroll_to_bottom)

    def _install_theme_switch(self) -> None:
        """侧栏底部的浅色/深色切换，替代设置页里的主题下拉框。"""
        try:
            panel = self.navigationInterface.panel
            container = QWidget(panel)
            layout = QVBoxLayout(container)
            layout.setContentsMargins(8, 4, 8, 4)
            layout.setSpacing(0)
            self.theme_segment = SegmentedWidget(container)
            self.theme_segment.setFixedHeight(32)
            self.theme_segment.setItemFontSize(12)
            self.theme_segment.addItem(
                "light", "☀ 浅色", lambda: self._set_theme_mode("light")
            )
            self.theme_segment.addItem(
                "dark", "🌙 深色", lambda: self._set_theme_mode("dark")
            )
            mode = self.data.settings.theme_mode
            if mode not in ("light", "dark"):
                mode = "dark" if isDarkTheme() else "light"
            self.theme_segment.setCurrentItem(mode)
            layout.addWidget(self.theme_segment)
            container.setFixedHeight(42)
            panel.bottomLayout.addWidget(container)
        except Exception as exc:
            logger.debug("侧栏主题切换创建失败：%s", exc)

    def _set_theme_mode(self, mode: str) -> None:
        self.data.settings.theme_mode = mode
        self.save_data()
        apply_theme(mode, window=self)
        self.titleBar.raise_()

    def _stabilize_navigation(self) -> None:
        try:
            self.navigationInterface.setCurrentItem(self.overview.objectName())
            self.navigationInterface.expand(useAni=False)
            self.navigationInterface.setFixedWidth(200)
        except Exception:
            pass

    def _center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.center() - self.rect().center())

    def _on_log(self, level: str, message: str) -> None:
        logs = getattr(self, "logs", None)
        if logs is not None:
            logs.append_log(message, level)
        overlay = getattr(self, "overlay", None)
        if overlay is not None:
            overlay.append_line(level, message)

    def append_log(self, message: str, level: str = "INFO") -> None:
        logger.log(getattr(logging, level.upper(), logging.INFO), message)

    def set_overlay_enabled(self, enabled: bool) -> None:
        self.data.settings.overlay_enabled = bool(enabled)
        self.save_data()
        self.overlay.set_enabled(bool(enabled))
        self.logs.sync_toggle(bool(enabled))

    def _install_tray(self) -> None:
        """系统托盘图标：Windows 通知（QSystemTrayIcon.showMessage）的载体。"""
        self.tray = QSystemTrayIcon(self)
        if APP_ICON.exists():
            self.tray.setIcon(QIcon(str(APP_ICON)))
        self.tray.setToolTip("BetterDF · 特勤处制造助手")
        self.windowsNotification.connect(self._show_windows_notification)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def show_windows_notification(self, title: str, message: str) -> None:
        """任意线程可调用：经信号转到 GUI 线程弹 Windows 通知。"""
        self.windowsNotification.emit(title, message)

    def _show_windows_notification(self, title: str, message: str) -> None:
        tray = getattr(self, "tray", None)
        if tray is None or not QSystemTrayIcon.isSystemTrayAvailable():
            logger.warning("Windows 通知：系统托盘不可用，跳过")
            return
        if not tray.isVisible():
            tray.show()
        tray.showMessage(title, message, QSystemTrayIcon.Information, 8000)

    def save_data(self) -> None:
        try:
            self.store.save(self.data)
        except OSError as exc:
            logger.warning("保存配置失败：%s", exc)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        bar = getattr(self, "titleBar", None)
        if bar is not None:
            # qfluentwidgets 默认把标题栏放在 (46, 0)；菜单按钮已隐藏，
            # 改为从窗口最左边铺满，图标才能和侧栏对齐。
            bar.move(0, 0)
            bar.resize(self.width(), bar.height())
            bar.raise_()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        bar = getattr(self, "titleBar", None)
        if bar is not None:
            bar.raise_()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.overview.shutdown_worker()
        tray = getattr(self, "tray", None)
        if tray is not None:
            tray.hide()
        self.overlay.close()
        super().closeEvent(event)


def main(*, autostart: bool = False) -> int:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BetterDF.Automation")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    if APP_ICON.exists():
        app.setWindowIcon(QIcon(str(APP_ICON)))
    window = QtApp(autostart=autostart)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
