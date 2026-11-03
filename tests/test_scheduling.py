"""P5 五账号调度骨架测试。"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from delta_ops.scheduling import AccountScheduler


class SchedulerTests(unittest.TestCase):
    def test_next_due_prefers_earliest_then_priority(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        scheduler = AccountScheduler()
        scheduler.add("A", due_at=now - timedelta(minutes=5), priority=0)
        scheduler.add("B", due_at=now - timedelta(minutes=5), priority=2)
        scheduler.add("C", due_at=now + timedelta(minutes=5))
        self.assertEqual(scheduler.next_due(now).label, "B")

    def test_disabled_account_is_skipped(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        scheduler = AccountScheduler()
        scheduler.add("A", due_at=now - timedelta(minutes=1))
        scheduler.slots["A"].enabled = False
        self.assertIsNone(scheduler.next_due(now))

    def test_two_failures_pause(self) -> None:
        scheduler = AccountScheduler()
        scheduler.add("A")
        scheduler.add("B")
        scheduler.mark_failure("A")
        self.assertFalse(scheduler.paused)
        scheduler.mark_failure("B")
        self.assertTrue(scheduler.paused)
        scheduler.resume()
        self.assertFalse(scheduler.paused)

    def test_roundtrip(self) -> None:
        now = datetime(2026, 11, 2, 22, 0, 0)
        scheduler = AccountScheduler()
        scheduler.add("A", due_at=now, priority=3)
        scheduler.mark_failure("A")
        loaded = AccountScheduler.from_dict(scheduler.to_dict())
        self.assertEqual(loaded.slots["A"].priority, 3)
        self.assertEqual(loaded.slots["A"].failures, 1)
        self.assertEqual(loaded.next_due(now).label, "A")


if __name__ == "__main__":
    unittest.main()
