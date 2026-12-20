"""免 UAC 启动：任务脚本与启动决策。"""

from __future__ import annotations

import unittest
from unittest import mock

from delta_ops import elevation


class ElevationTests(unittest.TestCase):
    def test_task_script_contains_required_fields(self) -> None:
        script = elevation._task_script(
            r"C:\Path With Space\BetterDF.exe", "S-1-5-21-1-2-3-1001"
        )
        self.assertIn("RunLevel = 1", script)
        self.assertIn("--elevated-task", script)
        self.assertIn("RegisterTaskDefinition", script)
        self.assertIn("FRFX", script)
        self.assertIn(r"C:\Path With Space\BetterDF.exe", script)

    def test_source_run_never_handoffs(self) -> None:
        self.assertEqual(elevation.ensure_elevated_ui(), "continue")

    def test_existing_task_handoff(self) -> None:
        with mock.patch.object(elevation, "_frozen_exe", return_value=r"C:\B\BetterDF.exe"), \
             mock.patch.object(elevation, "is_admin", return_value=False), \
             mock.patch.object(elevation, "task_matches", return_value=True), \
             mock.patch.object(elevation, "run_task", return_value=True):
            self.assertEqual(elevation.ensure_elevated_ui(), "handoff")

    def test_first_run_requests_uac_once(self) -> None:
        with mock.patch.object(elevation, "_frozen_exe", return_value=r"C:\B\BetterDF.exe"), \
             mock.patch.object(elevation, "is_admin", return_value=False), \
             mock.patch.object(elevation, "task_matches", return_value=False), \
             mock.patch.object(elevation, "_task_info", return_value=None), \
             mock.patch.object(elevation, "_ask", return_value=True), \
             mock.patch.object(elevation, "relaunch_as_admin", return_value=True) as relaunch:
            self.assertEqual(elevation.ensure_elevated_ui(), "handoff")
            relaunch.assert_called_once_with(["--install-elevation"])


if __name__ == "__main__":
    unittest.main()
