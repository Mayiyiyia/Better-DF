"""运行控制：暂停与停止时序。"""

from __future__ import annotations

import threading
import time
import unittest

from delta_ops.run_control import RunControl, RunStopped


class RunControlTests(unittest.TestCase):
    def test_wait_returns_after_duration(self) -> None:
        control = RunControl()
        started = time.monotonic()
        control.wait(0.15)
        self.assertGreaterEqual(time.monotonic() - started, 0.1)

    def test_pause_blocks_until_resume(self) -> None:
        control = RunControl()
        control.pause()
        thread = threading.Thread(target=control.wait, args=(0.05,), daemon=True)
        thread.start()
        time.sleep(0.25)
        self.assertTrue(thread.is_alive())
        control.resume()
        thread.join(timeout=1.0)
        self.assertFalse(thread.is_alive())

    def test_stop_raises_even_when_paused(self) -> None:
        control = RunControl()
        control.pause()
        errors = []

        def target() -> None:
            try:
                control.wait(5.0)
            except RunStopped:
                errors.append(RunStopped)

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        time.sleep(0.1)
        control.stop()
        thread.join(timeout=1.0)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [RunStopped])

    def test_checkpoint_raises_after_stop(self) -> None:
        control = RunControl()
        control.stop()
        with self.assertRaises(RunStopped):
            control.checkpoint()

    def test_wait_until_returns_when_condition_is_true(self) -> None:
        control = RunControl()
        started = time.monotonic()
        self.assertTrue(control.wait_until(lambda: True, 1.0, 0.05))
        self.assertLess(time.monotonic() - started, 0.5)

    def test_wait_until_times_out(self) -> None:
        control = RunControl()
        started = time.monotonic()
        self.assertFalse(control.wait_until(lambda: False, 0.15, 0.05))
        self.assertGreaterEqual(time.monotonic() - started, 0.1)

    def test_wait_round_time_only_sleeps_remaining(self) -> None:
        control = RunControl()
        started = time.monotonic()
        control.wait_round_time(started, 0.2)
        elapsed = time.monotonic() - started
        self.assertGreaterEqual(elapsed, 0.15)
        self.assertLess(elapsed, 0.6)


if __name__ == "__main__":
    unittest.main()
