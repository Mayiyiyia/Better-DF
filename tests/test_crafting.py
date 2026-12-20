"""P4 制造域模型的纯逻辑测试。"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from delta_ops.crafting import (
    DEPARTMENTS,
    CraftPlan,
    CraftState,
    extract_timer,
    format_timer,
)
from delta_ops.crafting.models import earliest_due


class TimerTests(unittest.TestCase):
    def test_extract_timer_from_live_label(self) -> None:
        self.assertEqual(extract_timer("剩余时间：04:59:33"), 4 * 3600 + 59 * 60 + 33)
        self.assertIsNone(extract_timer("没有倒计时"))

    def test_format_timer(self) -> None:
        self.assertEqual(format_timer(3 * 3600 + 43 * 60 + 36), "03:43:36")
        self.assertEqual(format_timer(86400 + 2 * 3600 + 3 * 60 + 4), "1天 02:03:04")
        self.assertEqual(format_timer(None), "--:--:--")


class StateTests(unittest.TestCase):
    def test_default_plan_has_four_departments(self) -> None:
        plan = CraftPlan.default()
        self.assertEqual(set(plan.specs), set(DEPARTMENTS))
        self.assertTrue(all(spec.item for spec in plan.specs.values()))

    def test_state_due_at(self) -> None:
        now = datetime(2026, 11, 2, 12, 0, 0)
        state = CraftState.initial()
        department = state.set_status(
            "tech",
            "crafting",
            remaining_seconds=3600,
            confidence=1.0,
            now=now,
        )
        self.assertEqual(department.due_at, now + timedelta(seconds=3600))
        self.assertEqual(earliest_due(state.departments), now + timedelta(seconds=3600))
        state.set_status("tech", "completed")
        self.assertIsNone(state.get("tech").due_at)


if __name__ == "__main__":
    unittest.main()
