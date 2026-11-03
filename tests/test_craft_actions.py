"""P4 单部门动作层测试：默认不点击。"""

from __future__ import annotations

import unittest

import numpy as np

from delta_ops.crafting import CraftState
from delta_ops.crafting.actions import CraftActionRunner
from delta_ops.crafting.executor import CraftExecutionBlocked


class _Block:
    def __init__(self, text: str, center=(100, 200)) -> None:
        self.text = text
        self.score = 0.99
        self.box = [
            (center[0] - 20, center[1] - 10),
            (center[0] + 20, center[1] - 10),
            (center[0] + 20, center[1] + 10),
            (center[0] - 20, center[1] + 10),
        ]


class _Ocr:
    def __init__(self, *texts: str) -> None:
        self._texts = texts

    def read(self, _frame):
        return [_Block(text) for text in self._texts]


class _Match:
    center = (300, 400)
    score = 0.95


class _Matcher:
    def match(self, *_args, **_kwargs):
        return _Match()


class _MatcherNone:
    def match(self, *_args, **_kwargs):
        return None


def _state(status: str) -> CraftState:
    state = CraftState.initial()
    state.set_status("armor", status)
    return state


class CraftActionTests(unittest.TestCase):
    def test_detect_status_from_button_text(self) -> None:
        base = dict(
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            clicker=lambda x, y: None,
            dry_run=True,
        )
        self.assertEqual(CraftActionRunner(_state("completed"), ocr=_Ocr("领取"), **base).detect_status(), ("completed", None))
        self.assertEqual(CraftActionRunner(_state("idle"), ocr=_Ocr("开始制造"), **base).detect_status(), ("idle", None))
        self.assertEqual(
            CraftActionRunner(_state("crafting"), ocr=_Ocr("05:00:00"), **base).detect_status(),
            ("crafting", 18000),
        )
        self.assertEqual(
            CraftActionRunner(_state("crafting"), ocr=_Ocr("剩余时间：04:59:33"), **base).detect_status(),
            ("crafting", 4 * 3600 + 59 * 60 + 33),
        )

    def test_collect_dry_run_does_not_click(self) -> None:
        clicks = []
        runner = CraftActionRunner(
            _state("completed"),
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            ocr=_Ocr("领取"),
            clicker=lambda x, y: clicks.append((x, y)),
            dry_run=True,
        )
        plan = runner.collect("armor")
        self.assertEqual(plan.center, (100, 200))
        self.assertEqual(clicks, [])
        self.assertIn("计划", plan.describe())

    def test_start_real_click_forwards_center(self) -> None:
        clicks = []
        runner = CraftActionRunner(
            _state("idle"),
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            ocr=_Ocr("开始制造"),
            clicker=lambda x, y: clicks.append((x, y)),
            dry_run=False,
        )
        runner.start("armor")
        self.assertEqual(clicks, [(100, 200)])

    def test_wrong_status_blocks(self) -> None:
        runner = CraftActionRunner(
            _state("crafting"),
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            ocr=_Ocr("领取"),
            clicker=lambda x, y: None,
            dry_run=True,
        )
        with self.assertRaises(CraftExecutionBlocked):
            runner.collect("armor")

    def test_open_department_dry_run_uses_matcher_without_click(self) -> None:
        clicks = []
        runner = CraftActionRunner(
            _state("unknown"),
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            ocr=_Ocr(""),
            clicker=lambda x, y: clicks.append((x, y)),
            dry_run=True,
            matcher=_Matcher(),
        )
        plan = runner.open_department("armor")
        self.assertEqual(plan.center, (459, 506))
        self.assertEqual(clicks, [])
        self.assertIn("打开部门", plan.describe())

    def test_open_department_missing_template_blocks(self) -> None:
        runner = CraftActionRunner(
            _state("unknown"),
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            ocr=_Ocr(""),
            clicker=lambda x, y: None,
            dry_run=True,
            matcher=_MatcherNone(),
        )
        with self.assertRaises(CraftExecutionBlocked):
            runner.open_department("armor")

    def test_claim_ready_dry_run_does_not_click(self) -> None:
        clicks = []
        runner = CraftActionRunner(
            _state("completed"),
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            ocr=_Ocr("获得奖励", "继续"),
            clicker=lambda x, y: clicks.append((x, y)),
            dry_run=True,
            matcher=_Matcher(),
        )
        plan = runner.claim_ready("work")
        self.assertEqual(plan.center, (459, 273))
        self.assertEqual(clicks, [])
        self.assertIn("获得奖励", plan.describe())

    def test_missing_button_text_blocks(self) -> None:
        runner = CraftActionRunner(
            _state("completed"),
            frame_provider=lambda: np.zeros((720, 1400, 3), dtype=np.uint8),
            ocr=_Ocr("其他文字"),
            clicker=lambda x, y: None,
            dry_run=True,
        )
        with self.assertRaises(CraftExecutionBlocked):
            runner.collect("armor")


if __name__ == "__main__":
    unittest.main()
