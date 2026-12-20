"""P3 登录执行器的纯逻辑测试：不点击、不登录。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

from delta_ops.scenario import RunContext, load_bundle
from delta_ops.scenario.executor import ProfileRect, ScriptExecutor, password_ink_ratio
from delta_ops.scenario.models import ScriptStep
from delta_ops.vision import Region

ROOT = Path(__file__).resolve().parents[1]


class ProfileTests(unittest.TestCase):
    def test_profile_rect_to_absolute_region(self) -> None:
        area = Region(260, 156, 1400, 720)
        region = ProfileRect(0.7536, 0.4056, 0.2157, 0.0542).to_region(area)
        self.assertEqual((region.left, region.top), (1315, 448))
        self.assertEqual((region.width, region.height), (302, 39))

    def test_executor_region_lookup(self) -> None:
        bundle = load_bundle(ROOT / "scenarios")
        executor = ScriptExecutor(
            bundle,
            ROOT / "assets" / "templates",
            ROOT / "assets" / "regions" / "official_launcher.yaml",
            dry_run=True,
        )
        executor.window_area = Region(260, 156, 1400, 720)
        # 生产配置不再保存固定点击区域；这里用临时 profile 验证查找逻辑本身。
        executor.profiles["official_launcher"] = {
            "login_button": [0.7486, 0.6222, 0.2257, 0.0486]
        }
        region = executor._region("official_launcher.login_button")
        self.assertEqual((region.left, region.top), (1308, 604))
        self.assertEqual((region.width, region.height), (316, 35))

    def test_condition_resolves_auto_consent(self) -> None:
        bundle = load_bundle(ROOT / "scenarios")
        executor = ScriptExecutor(
            bundle,
            ROOT / "assets" / "templates",
            ROOT / "assets" / "regions" / "official_launcher.yaml",
            dry_run=True,
        )
        self.assertTrue(executor._condition("${config.allow_auto_consent}", RunContext(config={"allow_auto_consent": True})))
        self.assertFalse(executor._condition("${config.allow_auto_consent}", RunContext(config={"allow_auto_consent": False})))

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows")
    def test_close_missing_process_is_ok(self) -> None:
        bundle = load_bundle(ROOT / "scenarios")
        executor = ScriptExecutor(
            bundle,
            ROOT / "assets" / "templates",
            ROOT / "assets" / "regions" / "official_launcher.yaml",
            dry_run=False,
        )
        step = ScriptStep(
            id="close_missing",
            action="close_process",
            params={"name": "definitely_not_running_bdf.exe", "timeout": 2},
        )
        outcome = executor._run_step(step, RunContext())
        self.assertEqual(outcome.status, "ok")


class PasswordFieldTests(unittest.TestCase):
    def test_blank_field_has_no_ink(self) -> None:
        frame = np.full((39, 302, 3), 200, dtype=np.uint8)
        self.assertLess(password_ink_ratio(frame), 0.004)

    def test_dots_are_detected(self) -> None:
        frame = np.full((39, 302, 3), 200, dtype=np.uint8)
        for x in range(12, 120, 16):
            cv2.circle(frame, (x, 19), 3, (20, 20, 20), -1)
        self.assertGreater(password_ink_ratio(frame), 0.004)


if __name__ == "__main__":
    unittest.main()
