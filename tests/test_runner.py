"""账号运行器：顺序、失败续跑、停止与全局物品。"""

from __future__ import annotations

import unittest
from unittest import mock

from delta_ops.crafting.store import CraftStateStore
from delta_ops.models import Account, AppData
from delta_ops.run_control import RunControl
from delta_ops.runner import AccountRunner


class _FakeFlow:
    instances = []

    def __init__(self, launcher, *, control=None):
        self.launcher = launcher
        self.control = control
        self.calls = []
        _FakeFlow.instances.append(self)

    def login(self, qq, **kwargs):
        self.calls.append(("login", qq))
        if qq == "bad":
            raise RuntimeError("login failed")

    def enter_game(self):
        self.calls.append(("enter_game",))

    def enter_stronghold(self):
        self.calls.append(("stronghold",))

    def cycle(self, label, *, item_provider=None, item_consumer=None, control=None):
        item = item_provider("tech") if item_provider else ""
        self.calls.append(("cycle", label, item))
        return None

    @staticmethod
    def logout():
        _FakeFlow.instances[-1].calls.append(("logout",))


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        _FakeFlow.instances.clear()

    def _data(self) -> AppData:
        data = AppData()
        data.accounts = [
            Account(name="low", identity="10001", priority=1),
            Account(name="high", identity="10002", priority=9),
            Account(name="off", identity="10003", priority=99, enabled=False),
        ]
        data.settings.department_items["tech"] = ["目标物品"]
        return data

    def test_order_and_global_item(self) -> None:
        data = self._data()
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(
                data,
                CraftStateStore("unused.json"),
                launcher="launcher.exe",
                item_provider=lambda department: data.settings.department_items[department][0],
            )
            summary = runner.run()
        self.assertEqual((summary.ok, summary.failed), (2, 0))
        flow = _FakeFlow.instances[0]
        self.assertEqual(flow.calls[0], ("login", "10001"))
        self.assertIn(("login", "10002"), flow.calls)
        low_cycle = flow.calls.index(("cycle", "low", "目标物品"))
        high_cycle = flow.calls.index(("cycle", "high", "目标物品"))
        self.assertLess(low_cycle, high_cycle)

    def test_failure_continues_next_account(self) -> None:
        data = AppData()
        data.accounts = [
            Account(name="bad", identity="bad", priority=9),
            Account(name="good", identity="10002", priority=1),
        ]
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(data, CraftStateStore("unused.json"), launcher="launcher.exe")
            summary = runner.run()
        self.assertEqual((summary.ok, summary.failed), (1, 1))
        self.assertIn(("login", "10002"), _FakeFlow.instances[0].calls)

    def test_stop_before_run(self) -> None:
        data = self._data()
        control = RunControl()
        control.stop()
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(
                data,
                CraftStateStore("unused.json"),
                launcher="launcher.exe",
                control=control,
            )
            summary = runner.run()
        self.assertTrue(summary.stopped)
        self.assertEqual(summary.ok, 0)

    def test_missing_launcher(self) -> None:
        data = self._data()
        runner = AccountRunner(data, CraftStateStore("unused.json"), launcher="")
        summary = runner.run()
        self.assertEqual(summary.failed, 2)

    def test_next_disabled_during_run_ends_task(self) -> None:
        data = AppData()
        data.accounts = [
            Account(name="first", identity="10001"),
            Account(name="second", identity="10002"),
        ]

        class _ToggleFlow(_FakeFlow):
            def login(self, qq, **kwargs):
                super().login(qq)
                if qq == "10001":
                    data.accounts[1].enabled = False

        with mock.patch("delta_ops.runner.DesktopFlow", _ToggleFlow):
            runner = AccountRunner(data, CraftStateStore("unused.json"), launcher="launcher.exe")
            summary = runner.run()
        self.assertEqual((summary.ok, summary.failed, summary.skipped), (1, 0, 0))
        self.assertEqual(summary.total, 1)
        self.assertNotIn(("login", "10002"), _FakeFlow.instances[0].calls)

    def test_leading_disabled_accounts_are_skipped(self) -> None:
        data = AppData()
        data.accounts = [
            Account(name="off1", identity="10001", enabled=False),
            Account(name="off2", identity="10002", enabled=False),
            Account(name="first", identity="10003"),
            Account(name="second", identity="10004"),
            Account(name="last", identity="10005", enabled=False),
        ]
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(data, CraftStateStore("unused.json"), launcher="launcher.exe")
            summary = runner.run()
        self.assertEqual((summary.ok, summary.failed, summary.total), (2, 0, 2))
        calls = _FakeFlow.instances[0].calls
        self.assertIn(("login", "10003"), calls)
        self.assertIn(("login", "10004"), calls)
        self.assertNotIn(("login", "10001"), calls)
        self.assertNotIn(("login", "10002"), calls)
        self.assertNotIn(("login", "10005"), calls)

    def test_static_disabled_next_stops_before_later_enabled(self) -> None:
        data = AppData()
        data.accounts = [
            Account(name="first", identity="10001"),
            Account(name="second", identity="10002", enabled=False),
            Account(name="third", identity="10003"),
        ]
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(data, CraftStateStore("unused.json"), launcher="launcher.exe")
            summary = runner.run()
        self.assertEqual((summary.ok, summary.failed, summary.total), (1, 0, 1))
        calls = _FakeFlow.instances[0].calls
        self.assertIn(("login", "10001"), calls)
        self.assertNotIn(("login", "10002"), calls)
        self.assertNotIn(("login", "10003"), calls)

    def test_account_and_run_end_are_logged(self) -> None:
        data = AppData()
        data.accounts = [Account(name="one", identity="10001")]
        events = []
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(
                data,
                CraftStateStore("unused.json"),
                launcher="launcher.exe",
                on_event=lambda level, message: events.append(message),
            )
            runner.run()
        text = "\n".join(events)
        self.assertIn("账号完成", text)
        self.assertIn("没有下一个账号，任务结束", text)
        self.assertIn("整个脚本结束", text)

    def test_progress_reports_each_phase(self) -> None:
        data = AppData()
        data.accounts = [Account(name="one", identity="10001")]
        events = []
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(
                data,
                CraftStateStore("unused.json"),
                launcher="launcher.exe",
                on_progress=lambda account_id, phase, message: events.append(phase),
            )
            runner.run()
        self.assertEqual(events, ["login", "game", "stronghold", "cycle", "logout", "done"])

    def test_custom_flow_skips_steps(self) -> None:
        data = AppData()
        data.accounts = [Account(name="one", identity="10001")]
        data.settings.flow_steps = ["enter_game", "craft_cycle"]
        with mock.patch("delta_ops.runner.DesktopFlow", _FakeFlow):
            runner = AccountRunner(data, CraftStateStore("unused.json"), launcher="launcher.exe")
            summary = runner.run()
        calls = _FakeFlow.instances[0].calls
        self.assertEqual(calls[0], ("enter_game",))
        self.assertNotIn(("login", "10001"), calls)
        self.assertEqual((summary.ok, summary.failed), (1, 0))


if __name__ == "__main__":
    unittest.main()
