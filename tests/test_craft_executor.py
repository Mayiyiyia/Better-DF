"""P4 执行器骨架的纯逻辑测试：只规划，不点击。"""

from __future__ import annotations

import unittest
from pathlib import Path

from delta_ops.crafting import CraftState
from delta_ops.crafting.executor import CraftExecutionBlocked, CraftExecutor

ROOT = Path(__file__).resolve().parents[1]


class CraftExecutorTests(unittest.TestCase):
    def _state(self) -> CraftState:
        state = CraftState.initial()
        state.set_status("tech", "crafting", remaining_seconds=3600)
        state.set_status("work", "idle")
        state.set_status("medical", "completed")
        state.set_status("armor", "unknown")
        return state

    def test_plan_maps_status_to_actions(self) -> None:
        executor = CraftExecutor(self._state(), ROOT / "assets" / "templates")
        actions = {item.department: item.action for item in executor.plan()}
        self.assertEqual(actions["tech"], "wait")
        self.assertEqual(actions["work"], "start")
        self.assertEqual(actions["medical"], "collect")
        self.assertEqual(actions["armor"], "inspect")

    def test_missing_templates_are_blocked_not_clicked(self) -> None:
        executor = CraftExecutor(self._state(), ROOT / "assets" / "templates")
        planned = {item.department: item for item in executor.plan()}
        self.assertTrue(planned["work"].blocked)
        self.assertTrue(planned["medical"].blocked)
        self.assertFalse(planned["tech"].blocked)
        with self.assertRaises(CraftExecutionBlocked):
            executor.execute()

    def test_round_plan_has_next_due(self) -> None:
        executor = CraftExecutor(self._state(), ROOT / "assets" / "templates")
        round_plan = executor.plan_round()
        self.assertEqual(len(round_plan.actions), 4)
        self.assertIsNotNone(round_plan.next_due)
        self.assertIn("下次唤醒", round_plan.describe())

    def test_summary_is_human_readable(self) -> None:
        executor = CraftExecutor(self._state(), ROOT / "assets" / "templates")
        text = executor.summary()
        self.assertIn("技术中心", text)
        self.assertIn("等待", text)
        self.assertIn("阻塞", text)


if __name__ == "__main__":
    unittest.main()
