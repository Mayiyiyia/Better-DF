"""Qt 主窗口与入口。"""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication
from qfluentwidgets import (
    FluentIcon,
    FluentWindow,
    NavigationItemPosition,
    Theme,
    setTheme,
    setThemeColor,
)

from delta_ops.crafting.store import CraftStateStore
from delta_ops.storage import Store

from .pages.flow_editor import FlowEditorPage
from .pages.logs import LogPage
from .pages.overview import OverviewPage
from .pages.settings import SettingsPage
from .theme import ACCENT, THEME_MAP

logger = logging.getLogger(__name__)


class QtApp(FluentWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BetterDF · 特勤处制造助手")
        self.resize(1120, 720)
        self.setMinimumSize(1000, 640)
        self.store = Store()
        self.data = self.store.load()
        self.craft_store = CraftStateStore(self.store.config_file.with_name("craft_state.json"))
        setThemeColor(ACCENT)
        setTheme(THEME_MAP.get(self.data.settings.theme_mode, Theme.AUTO))

        self.overview = OverviewPage(self)
        self.flow_editor = FlowEditorPage(self)
        self.logs = LogPage()
        self.settings_page = SettingsPage(self)
        self.addSubInterface(self.overview, FluentIcon.HOME, "总览")
        self.addSubInterface(self.flow_editor, FluentIcon.EDIT, "流程编辑")
        self.addSubInterface(self.logs, FluentIcon.HISTORY, "运行日志")
        self.addSubInterface(self.settings_page, FluentIcon.SETTING, "设置", NavigationItemPosition.BOTTOM)
        self.navigationInterface.setExpandWidth(160)
        self.navigationInterface.expand(useAni=False)
        self._center()

    def _center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.center() - self.rect().center())

    def save_data(self) -> None:
        try:
            self.store.save(self.data)
        except OSError as exc:
            logger.warning("保存配置失败：%s", exc)


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = QtApp()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
