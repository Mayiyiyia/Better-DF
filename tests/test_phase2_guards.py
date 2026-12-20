"""第二阶段：动作预算、帧龄、模板注册表、退出验证纯逻辑测试。"""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from delta_ops.action_guard import (
    ActionBudget,
    ActionBudgetExceeded,
    clamp_point,
    frame_is_fresh,
)
from delta_ops.run_control import RunControl
from delta_ops.template_registry import check_templates


class ActionBudgetTests(unittest.TestCase):
    def test_limit_exceeded_raises(self) -> None:
        budget = ActionBudget({"play": 3})
        for expected in (1, 2, 3):
            self.assertEqual(budget.try_consume("play", "前往游玩"), expected)
        with self.assertRaises(ActionBudgetExceeded):
            budget.try_consume("play", "前往游玩")

    def test_cooldown_does_not_count(self) -> None:
        budget = ActionBudget({"tab": 2})
        self.assertEqual(budget.try_consume("tab", "Tab", cooldown=2.0, now=100.0), 1)
        self.assertEqual(budget.try_consume("tab", "Tab", cooldown=2.0, now=101.0), 0)
        self.assertEqual(budget.try_consume("tab", "Tab", cooldown=2.0, now=102.5), 2)

    def test_reset_after_transition(self) -> None:
        budget = ActionBudget({"space": 1})
        budget.try_consume("space", "空格")
        budget.reset("space")
        self.assertEqual(budget.try_consume("space", "空格"), 1)


class FrameAgeTests(unittest.TestCase):
    def test_fresh_and_stale(self) -> None:
        now = time.monotonic()
        self.assertTrue(frame_is_fresh(now - 0.1, 0.5, now=now))
        self.assertFalse(frame_is_fresh(now - 2.0, 0.5, now=now))
        self.assertFalse(frame_is_fresh(0.0, 0.5, now=now))

    def test_clamp_point_inside_window(self) -> None:
        self.assertEqual(clamp_point(-5, 9999, 1920, 1080), (0, 1079))
        self.assertEqual(clamp_point(100, 100, 1920, 1080), (100, 100))


class TemplateRegistryTests(unittest.TestCase):
    def test_missing_listed_with_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            report = check_templates(Path(temp))
            self.assertFalse(report.ok)  # 必需模板全缺失
            self.assertEqual(len(report.missing), len(report.items))
            lines = "\n".join(report.summary_lines())
            self.assertIn("craft/supply.png", lines)
            self.assertIn("craft/produce.png", lines)
            self.assertIn("回退", lines)

    def test_present_template_ok(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for item in check_templates(root).items:
                path = root / item.spec.path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"\x89PNG")
            report = check_templates(root)
            self.assertTrue(report.ok)
            self.assertEqual(report.missing, [])


class RunControlPauseTests(unittest.TestCase):
    def test_wait_until_pause_extends_deadline(self) -> None:
        control = RunControl()
        control.pause()
        import threading

        threading.Timer(0.3, control.resume).start()
        started = time.monotonic()
        # 暂停 0.3s 不应吃掉 0.2s 超时预算：恢复后条件立即满足应返回 True。
        self.assertTrue(control.wait_until(lambda: True, timeout=0.2, interval=0.05))
        self.assertGreaterEqual(time.monotonic() - started, 0.3)


if __name__ == "__main__":
    unittest.main()
