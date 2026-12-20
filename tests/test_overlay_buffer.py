"""遮罩缓冲/截图竞态纯逻辑测试（Qt 控件需真机验证）。"""

from __future__ import annotations

import unittest

from delta_ops.overlay_buffer import (
    CaptureGuardState,
    OverlayLogBuffer,
    format_overlay_line,
)


class BufferTests(unittest.TestCase):
    def test_debug_filtered_info_kept(self) -> None:
        buf = OverlayLogBuffer()
        self.assertEqual(buf.append("DEBUG", "模板得分细节"), [])
        added = buf.append("INFO", "点击登录", stamp="21:30:05")
        self.assertEqual(added, ["[21:30:05] 点击登录"])
        self.assertEqual(buf.latest, "[21:30:05] 点击登录")

    def test_warning_prefix_and_ansi_stripped(self) -> None:
        lines = format_overlay_line("WARNING", "\x1b[33m等待回填\x1b[0m", stamp="21:30:05")
        self.assertEqual(lines, ["[21:30:05] [WARNING] 等待回填"])

    def test_trim_keeps_latest(self) -> None:
        buf = OverlayLogBuffer(max_lines=5)
        for i in range(12):
            buf.append("INFO", f"日志 {i}", stamp="21:30:05")
        self.assertEqual(len(buf), 5)
        self.assertIn("日志 11", buf.latest)
        self.assertNotIn("日志 6", " ".join(buf.lines))

    def test_long_line_truncated_for_overlay(self) -> None:
        lines = format_overlay_line("INFO", "长" * 500, stamp="21:30:05")
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].endswith("…"))
        self.assertLessEqual(len(lines[0]), 260)


class CaptureGuardTests(unittest.TestCase):
    def test_hide_blocks_display_until_show(self) -> None:
        guard = CaptureGuardState(stale_seconds=2.0)
        self.assertTrue(guard.should_display(now=100.0))
        guard.hide(now=100.0)
        self.assertFalse(guard.should_display(now=100.5))
        guard.show()
        self.assertTrue(guard.should_display(now=100.6))

    def test_stale_hide_auto_recovers(self) -> None:
        guard = CaptureGuardState(stale_seconds=2.0)
        guard.hide(now=100.0)
        self.assertTrue(guard.should_display(now=102.1))
        self.assertFalse(guard.hidden)


if __name__ == "__main__":
    unittest.main()
