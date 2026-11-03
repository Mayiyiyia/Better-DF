"""核心逻辑单元测试：python -m unittest discover -s tests -v"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from delta_ops.controller import Controller
from delta_ops.models import Account, AppSettings, TaskProfile, TaskStep, default_data
from delta_ops.storage import Store


class ModelTests(unittest.TestCase):
    def test_default_data_has_demo(self) -> None:
        data = default_data()
        self.assertEqual(len(data.accounts), 2)
        self.assertEqual(len(data.tasks), 2)
        self.assertEqual(data.accounts[1].window_title, "DELTA OPS 演示靶场")
        self.assertFalse(data.accounts[1].enabled)

    def test_roundtrip(self) -> None:
        data = default_data()
        account = data.accounts[0]
        account.name = "测试"
        account.stats.runs = 3
        account.stats.successes = 2
        payload = data.to_dict()
        restored = type(data).from_dict(payload)
        self.assertEqual(restored.accounts[0].name, "测试")
        self.assertEqual(restored.accounts[0].stats.successes, 2)
        self.assertEqual(restored.settings.stop_hotkey, "F12")

    def test_task_clone_ids(self) -> None:
        task = TaskProfile(name="A", steps=[TaskStep(action="wait", params={"seconds": 1})])
        clone = task.clone()
        self.assertNotEqual(task.id, clone.id)
        self.assertNotEqual(task.steps[0].id, clone.steps[0].id)

    def test_settings_ignore_bad_values(self) -> None:
        settings = AppSettings.from_dict({"action_interval": "bad", "max_runtime_minutes": -5})
        self.assertEqual(settings.action_interval, 0.25)
        self.assertEqual(settings.max_runtime_minutes, 0)

    def test_overlay_settings_roundtrip(self) -> None:
        settings = AppSettings.from_dict(
            {
                "overlay_enabled": False,
                "overlay_clickthrough": False,
                "overlay_opacity": 81,
                "overlay_x": 120,
                "overlay_y": 88,
            }
        )
        self.assertFalse(settings.overlay_enabled)
        self.assertFalse(settings.overlay_clickthrough)
        self.assertEqual(settings.overlay_opacity, 81)
        restored = AppSettings.from_dict(settings.to_dict())
        self.assertEqual((restored.overlay_x, restored.overlay_y), (120, 88))


class StorageTests(unittest.TestCase):
    def test_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / "data" / "config.json", root / "templates")
            data = store.load()
            data.accounts[0].name = "持久化"
            store.save(data)
            self.assertTrue((root / "data" / "config.json").exists())
            self.assertEqual(store.load().accounts[0].name, "持久化")

    def test_backup_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / "config.json", root / "templates")
            data = store.load()
            data.accounts[0].name = "第一版"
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
