"""遮罩捕获排除/截图协议纯逻辑测试（防进游戏后冻结在旧帧）。

真机背景：截图前真隐藏遮罩、截后只 ShowWindow 不 repaint，
Qt 可见状态与 Win32 脱节，遮罩可见但文字冻结。修复后首选
WDA_EXCLUDEFROMCAPTURE 排除出捕获，截图前不再隐藏窗口；
只有排除不可用才回退真隐藏，且恢复必须触发重绘。
"""

from __future__ import annotations

import unittest

from delta_ops import vision
from delta_ops.overlay_buffer import CaptureExclusionState, OverlayStats


class CaptureExclusionStateTests(unittest.TestCase):
    def test_excluded_never_hides_for_capture(self) -> None:
        state = CaptureExclusionState()
        self.assertEqual(state.prepare_for_capture(window_visible=True), "hidden")
        self.assertTrue(state.record_attempt(True))
        self.assertTrue(state.excluded)
        self.assertFalse(state.should_try)
        # 排除成功后截图前决策恒为 excluded，永不真隐藏。
        self.assertEqual(state.prepare_for_capture(window_visible=True), "excluded")
        self.assertEqual(state.prepare_for_capture(window_visible=False), "none")

    def test_failure_retries_then_gives_up_to_fallback(self) -> None:
        state = CaptureExclusionState(max_attempts=3)
        for _ in range(3):
            self.assertTrue(state.should_try)
            self.assertFalse(state.record_attempt(False))
        self.assertTrue(state.gave_up)
        self.assertFalse(state.should_try)
        # 回退：截图前真隐藏。
        self.assertEqual(state.prepare_for_capture(window_visible=True), "hidden")

    def test_record_after_success_is_noop(self) -> None:
        state = CaptureExclusionState()
        state.record_attempt(True)
        self.assertFalse(state.record_attempt(False))
        self.assertTrue(state.excluded)


class CaptureGuardProtocolTests(unittest.TestCase):
    def test_excluded_guard_not_restored_and_no_hide(self) -> None:
        restored = []
        guards = [(lambda: "excluded", lambda: restored.append(1))]
        restore, absent, hidden = vision._run_capture_guards(guards)
        self.assertEqual(restore, [])
        self.assertTrue(absent)
        self.assertFalse(hidden)
        vision._restore_capture_guards(restore)
        self.assertEqual(restored, [])

    def test_hidden_guard_is_restored(self) -> None:
        restored = []
        guards = [(lambda: "hidden", lambda: restored.append(1))]
        restore, absent, hidden = vision._run_capture_guards(guards)
        self.assertTrue(absent)
        self.assertTrue(hidden)
        vision._restore_capture_guards(restore)
        self.assertEqual(restored, [1])

    def test_none_and_exception_guards_are_ignored(self) -> None:
        def boom():
            raise RuntimeError("x")

        guards = [(lambda: "none", lambda: None), (boom, lambda: None)]
        restore, absent, hidden = vision._run_capture_guards(guards)
        self.assertEqual(restore, [])
        self.assertFalse(absent)
        self.assertFalse(hidden)


class OverlayStatsTests(unittest.TestCase):
    def test_received_rendered_pending(self) -> None:
        stats = OverlayStats()
        stats.record_received(5)
        stats.record_rendered(3)
        self.assertEqual(stats.pending, 2)
        self.assertIn("收到 5 行", stats.summary())
        stats.reset()
        self.assertEqual((stats.received, stats.rendered, stats.pending), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
