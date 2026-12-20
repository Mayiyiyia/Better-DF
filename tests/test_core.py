"""核心逻辑单元测试：python -m unittest discover -s tests -v"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from delta_ops.controller import Controller
from delta_ops.models import Account, AppSettings, default_data
from delta_ops.storage import Store


class ModelTests(unittest.TestCase):
    def test_default_data_is_empty(self) -> None:
        data = default_data()
        self.assertEqual(data.accounts, [])
        self.assertEqual(data.settings.theme_mode, "system")
        self.assertEqual(data.settings.launcher_path, "")
        self.assertEqual(len(data.settings.department_items), 4)

    def test_roundtrip(self) -> None:
        data = default_data()
        account = Account(name="测试", identity="10001")
        account.stats.runs = 3
        account.stats.successes = 2
        data.accounts.append(account)
        payload = data.to_dict()
        restored = type(data).from_dict(payload)
        self.assertEqual(restored.accounts[0].name, "测试")
        self.assertEqual(restored.accounts[0].stats.successes, 2)
        self.assertEqual(restored.settings.theme_mode, "system")

    def test_settings_ignore_bad_values(self) -> None:
        settings = AppSettings.from_dict({"theme_mode": "rainbow", "overlay_enabled": "no"})
        self.assertEqual(settings.theme_mode, "system")
        self.assertFalse(settings.overlay_enabled)

    def test_department_items_defaults(self) -> None:
        settings = AppSettings.from_dict({"department_items": {"tech": ["自定义物品"]}})
        self.assertEqual(settings.department_items["tech"], ["自定义物品"])
        self.assertEqual(settings.department_items["work"], [])


class StorageTests(unittest.TestCase):
    def test_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / "data" / "config.json", root / "templates")
            data = store.load()
            data.accounts.append(Account(name="持久化", identity="10001"))
            store.save(data)
            self.assertTrue((root / "data" / "config.json").exists())
            self.assertEqual(store.load().accounts[0].name, "持久化")

    def test_backup_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / "config.json", root / "templates")
            data = store.load()
            data.accounts.append(Account(name="第一版", identity="10001"))
            store.save(data)
            data.accounts[0].name = "第二版"
            store.save(data)
            self.assertTrue(store.backup_file.exists())
            store.config_file.write_text("{broken", encoding="utf-8")
            loaded = store.load()
            self.assertIn(loaded.accounts[0].name, {"第一版", "第二版"})


class VisionTests(unittest.TestCase):
    def test_template_match(self) -> None:
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("视觉依赖未安装")
        from delta_ops.vision import TemplateMatcher, save_frame

        with tempfile.TemporaryDirectory() as temp:
            template_dir = Path(temp)
            template = np.zeros((40, 100, 3), dtype=np.uint8)
            cv2.rectangle(template, (1, 1), (98, 38), (30, 190, 230), -1)
            save_frame(template, template_dir / "t.png")
            frame = np.zeros((240, 480, 3), dtype=np.uint8)
            frame[80:120, 150:250] = template
            matcher = TemplateMatcher(template_dir)
            match = matcher.match(frame, "t.png", threshold=0.95)
            self.assertIsNotNone(match)
            assert match is not None
            self.assertGreater(match.score, 0.98)
            self.assertEqual(match.center, (200, 100))


class ControllerTests(unittest.TestCase):
    def test_dry_run_never_sends_input(self) -> None:
        controller = Controller(dry_run=True, jitter_px=0)
        controller.press("f")
        controller.hotkey("ctrl,1")
        controller.click_at(100, 100)
        controller.drag(10, 10, 20, 20)
        controller.type_text("test")
        self.assertGreaterEqual(controller.action_count, 5)


class AccountTests(unittest.TestCase):
    def test_account_defaults(self) -> None:
        account = Account(name="x")
        self.assertTrue(account.enabled)
        self.assertEqual(account.stats.success_rate, 0.0)


if __name__ == "__main__":
    unittest.main()
