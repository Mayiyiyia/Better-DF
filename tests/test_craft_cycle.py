"""P4 四部门循环的纯逻辑测试。"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from delta_ops.crafting import CraftState
from delta_ops.crafting.cycle import CraftCycle
from delta_ops.crafting.errors import DepartmentLocked
from delta_ops.crafting.models import DEPARTMENTS


class _Runner:
    def __init__(self) -> None:
        self.claims = []
        self.starts = []
        self.returns = 0
        self.locked = set()
        self.scan = {}

    def claim_ready(self, department):
        self.claims.append(department)

    def start_department(self, department, item=""):
        if department in self.locked:
            raise DepartmentLocked(f"{department} 未解锁")
        self.starts.append((department, item))

    def return_to_overview(self):
        self.returns += 1

    def detect_status(self):
        return "unknown", None

    def scan_overview(self):
        return self.scan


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
        self.assertEqual(actions["armor"], "start")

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
        state.set_status("medical", "crafting", remaining_seconds=7200, now=now)
        state.set_status("armor", "crafting", remaining_seconds=7200, now=now)
        cycle = CraftCycle(state, runner, now=now)
        cycle.run(execute=True)
        self.assertEqual(runner.claims, [])
        self.assertEqual([department for department, _item in runner.starts], ["tech", "work"])
        self.assertEqual(state.get("tech").status, "crafting")
        self.assertEqual(state.get("work").status, "crafting")
        # 进入循环前先回一次总览，然后每个处理过的部门各回一次。
        self.assertEqual(runner.returns, 3)

    def test_locked_department_is_skipped_and_others_continue(self) -> None:
        runner = _Runner()
        runner.locked = {"tech"}
        state = CraftState.initial()
        for key in DEPARTMENTS:
            state.set_status(key, "idle")
        CraftCycle(state, runner).run(execute=True)
        self.assertEqual([department for department, _item in runner.starts], ["work", "medical", "armor"])
        self.assertEqual(state.get("tech").status, "unknown")
        self.assertIn("未解锁", state.get("tech").last_error)

    def test_blank_home_item_passes_empty_to_runner(self) -> None:
        runner = _Runner()
        state = CraftState.initial()
        state.set_status("tech", "idle")
        for key in DEPARTMENTS:
            if key != "tech":
                state.set_status(key, "crafting", remaining_seconds=3600)
        CraftCycle(state, runner, item_provider=lambda _department: "").run(execute=True)
        self.assertEqual(runner.starts, [("tech", "")])

    def test_delta_result_writes_real_remaining(self) -> None:
        from types import SimpleNamespace

        class _DeltaRunner(_Runner):
            def start_department(self, department, item=""):
                return SimpleNamespace(ok=True, remaining_seconds=1234)

        state = CraftState.initial()
        for key in DEPARTMENTS:
            state.set_status(key, "idle")
        CraftCycle(state, _DeltaRunner()).run(execute=True)
        for key in DEPARTMENTS:
            self.assertEqual(state.get(key).remaining_seconds, 1234)

    def test_overview_statuses_drive_claim_skip_and_wait(self) -> None:
        runner = _Runner()
        runner.scan = {
            "tech": ("completed", None),
            "work": ("locked", None),
            "medical": ("crafting", 3600),
            "armor": ("completed", None),
        }
        state = CraftState.initial()
        CraftCycle(state, runner).run(execute=True)
        self.assertEqual(runner.claims, [])
        self.assertEqual([department for department, _item in runner.starts], ["tech", "armor"])
        self.assertEqual(state.get("work").status, "locked")
        self.assertEqual(state.get("medical").status, "crafting")
        self.assertEqual(state.get("medical").remaining_seconds, 3600)


if __name__ == "__main__":
    unittest.main()
