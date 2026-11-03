"""P4 四部门循环的纯逻辑测试。"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from delta_ops.crafting import CraftState
from delta_ops.crafting.cycle import CraftCycle


class _Runner:
    def __init__(self) -> None:
        self.claims = []
        self.starts = []
        self.returns = 0

    def claim_ready(self, department):
        self.claims.append(department)

    def start_department(self, department, item=""):
        self.starts.append((department, item))

    def return_to_overview(self):
        self.returns += 1


class CraftCycleTests(unittest.TestCase):
    def test_plan_classifies_due_idle_wait_unknown(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        state = CraftState.initial()
        state.set_status("tech", "crafting", remaining_seconds=3600, now=now - timedelta(hours=2))
        state.set_status("work", "idle")
        state.set_status("medical", "crafting", remaining_seconds=7200, now=now)
        state.set_status("armor", "unknown")
        cycle = CraftCycle(state, _Runner(), now=now)
        actions = {item.department: item.action for item in cycle.plan()}
        self.assertEqual(actions["tech"], "claim")
        self.assertEqual(actions["work"], "start")
        self.assertEqual(actions["medical"], "wait")
        self.assertEqual(actions["armor"], "inspect")

    def test_dry_run_does_not_call_runner(self) -> None:
        runner = _Runner()
        state = CraftState.initial()
        state.set_status("work", "idle")
        cycle = CraftCycle(state, runner)
        actions = cycle.run(execute=False)
        self.assertTrue(any(item.action == "start" for item in actions))
        self.assertEqual(runner.starts, [])
        self.assertEqual(runner.claims, [])

    def test_execute_claims_then_starts(self) -> None:
        runner = _Runner()
        now = datetime(2026, 11, 2, 22, 0, 0)
        state = CraftState.initial()
        state.set_status("tech", "crafting", remaining_seconds=60, now=now - timedelta(hours=2))
        state.set_status("work", "idle")
        cycle = CraftCycle(state, runner, now=now)
        cycle.run(execute=True)
        self.assertEqual(runner.claims, ["tech"])
        self.assertEqual([department for department, _item in runner.starts], ["tech", "work"])
        self.assertEqual(state.get("tech").status, "crafting")
        self.assertEqual(state.get("work").status, "crafting")
        self.assertEqual(runner.returns, 2)


if __name__ == "__main__":
    unittest.main()
