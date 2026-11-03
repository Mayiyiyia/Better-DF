"""P5 登录→制造→退出流水线测试。"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from delta_ops.pipeline import AccountPipeline
from delta_ops.scheduling import AccountScheduler


class PipelineTests(unittest.TestCase):
    def _scheduler(self, now: datetime) -> AccountScheduler:
        scheduler = AccountScheduler()
        scheduler.add("A", due_at=now - timedelta(minutes=1))
        return scheduler

    def test_dry_run_does_not_call_adapters(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        calls = []
        pipeline = AccountPipeline(
            self._scheduler(now),
            login=lambda slot: calls.append("login"),
            cycle=lambda slot: calls.append("cycle"),
            logout=lambda slot: calls.append("logout"),
            now=now,
        )
        steps = pipeline.run_once(execute=False)
        self.assertEqual([step.kind for step in steps], ["login", "cycle", "logout"])
        self.assertEqual(calls, [])

    def test_execute_calls_adapters_in_order(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        calls = []
        next_due = now + timedelta(hours=6)

        def cycle(_slot):
            calls.append("cycle")
            return next_due

        pipeline = AccountPipeline(
            self._scheduler(now),
            login=lambda slot: calls.append("login"),
            cycle=cycle,
            logout=lambda slot: calls.append("logout"),
            now=now,
        )
        pipeline.run_once(execute=True)
        self.assertEqual(calls, ["login", "cycle", "logout"])
        self.assertEqual(pipeline.scheduler.slots["A"].due_at, next_due)
        self.assertEqual(pipeline.scheduler.consecutive_failures, 0)

    def test_failure_marks_and_pauses_after_two(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        scheduler = self._scheduler(now)
        scheduler.add("B", due_at=now - timedelta(minutes=1))
        pipeline = AccountPipeline(
            scheduler,
            login=lambda slot: (_ for _ in ()).throw(RuntimeError("login failed")),
            cycle=lambda slot: None,
            logout=lambda slot: None,
            now=now,
        )
        with self.assertRaises(RuntimeError):
            pipeline.run_once(execute=True)
        self.assertEqual(scheduler.slots["A"].failures, 1)
        self.assertFalse(scheduler.paused)
        with self.assertRaises(RuntimeError):
            pipeline.run_once(execute=True)
        self.assertTrue(scheduler.paused)

    def test_wait_when_nothing_due(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        scheduler = AccountScheduler()
        scheduler.add("A", due_at=now + timedelta(hours=2))
        pipeline = AccountPipeline(
            scheduler,
            login=lambda slot: None,
            cycle=lambda slot: None,
            logout=lambda slot: None,
            now=now,
        )
        self.assertEqual(pipeline.plan()[0].kind, "wait")


if __name__ == "__main__":
    unittest.main()
