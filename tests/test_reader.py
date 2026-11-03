"""P4 只读状态读取的纯逻辑测试（不截屏）。"""

from __future__ import annotations

import unittest

import numpy as np

from delta_ops.crafting.reader import read_status_from_frame


class _Block:
    def __init__(self, text: str, center: tuple[int, int], score: float = 0.99) -> None:
        self.text = text
        self.score = score
        cx, cy = center
        self.box = [(cx - 30, cy - 8), (cx + 30, cy - 8), (cx + 30, cy + 8), (cx - 30, cy + 8)]


class _FakeEngine:
    available = True
    error = ""

    def __init__(self, blocks: list[_Block]) -> None:
        self._blocks = blocks

    def read(self, _frame):
        return self._blocks


class ReaderTests(unittest.TestCase):
    # 1400x720 下的 timer 区域中心
    TECH = (154, 323)
    WORK = (412, 323)
    MEDICAL = (154, 558)
    ARMOR = (412, 558)

    def test_reads_two_timers_and_marks_others_unknown(self) -> None:
        frame = np.zeros((720, 1400, 3), dtype=np.uint8)
        result = read_status_from_frame(
            frame,
            engine=_FakeEngine(
                [
                    _Block("03:43:36", self.TECH),
                    _Block("05:43:34", self.WORK),
                ]
            ),
        )
        self.assertEqual(result.state.get("tech").status, "crafting")
        self.assertEqual(result.state.get("tech").remaining_seconds, 3 * 3600 + 43 * 60 + 36)
        self.assertEqual(result.state.get("work").status, "crafting")
        self.assertEqual(result.state.get("medical").status, "unknown")
        self.assertEqual(result.state.get("armor").status, "unknown")

    def test_bad_timer_keeps_unknown(self) -> None:
        frame = np.zeros((720, 1400, 3), dtype=np.uint8)
        result = read_status_from_frame(
            frame,
            engine=_FakeEngine([_Block("not a timer", self.TECH)]),
        )
        self.assertEqual(result.state.get("tech").status, "unknown")
        self.assertTrue(result.notes)

    def test_full_frame_label_is_mapped_to_region(self) -> None:
        frame = np.zeros((720, 1400, 3), dtype=np.uint8)
        result = read_status_from_frame(
            frame,
            engine=_FakeEngine([_Block("剩余时间：04:57:24", self.WORK)]),
        )
        self.assertEqual(result.state.get("work").status, "crafting")
        self.assertEqual(result.state.get("work").remaining_seconds, 4 * 3600 + 57 * 60 + 24)


if __name__ == "__main__":
    unittest.main()
