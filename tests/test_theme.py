"""主题切换：Fluent 主题与统一入口。"""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402
from qfluentwidgets import isDarkTheme  # noqa: E402

from delta_ops.qtui.theme import apply_theme  # noqa: E402


class ThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_light_and_dark(self) -> None:
        apply_theme("light")
        self.assertFalse(isDarkTheme())
        apply_theme("dark")
        self.assertTrue(isDarkTheme())
        apply_theme("light")


if __name__ == "__main__":
    unittest.main()
