"""DeltaForceSS 式制造流程的离线测试（不截图、不点击）。"""

from __future__ import annotations

import unittest

import numpy as np

from delta_ops.crafting.delta_flow import DeltaCraftRunner, parse_timer
from delta_ops.run_control import RunControl


class _Block:
    def __init__(self, text: str, x: float, y: float) -> None:
        self.text = text
        self.score = 0.99
        self.box = [(x - 5, y - 5), (x + 5, y - 5), (x + 5, y + 5), (x - 5, y + 5)]


class _Ocr:
    available = True

    def __init__(self, *blocks: _Block) -> None:
        self.blocks = list(blocks)

    def read(self, _frame):
        return list(self.blocks)


def _runner(ocr: _Ocr) -> DeltaCraftRunner:
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    return DeltaCraftRunner(
        frame_provider=lambda: frame,
        ocr=ocr,
        clicker=lambda x, y: None,
        mover=lambda x, y: None,
        wheel=lambda n: None,
        key_presser=lambda key: None,
        control=RunControl(),
        dry_run=True,
    )


def _at(rect, frame_w=1920, frame_h=1080):
    left, top, width, height = rect
    return (left + width / 2) * frame_w, (top + height / 2) * frame_h


class DeltaFlowTests(unittest.TestCase):
    def test_parse_timer(self) -> None:
        self.assertEqual(parse_timer("05:59:57"), 5 * 3600 + 59 * 60 + 57)
        self.assertEqual(parse_timer("剩余 12:34"), 12 * 60 + 34)
        self.assertIsNone(parse_timer("空闲中"))

    def test_dashboard_statuses(self) -> None:
        profile = _runner(_Ocr()).profile
        tech_free = _at(profile["dashboard"]["tech"]["free"])
        medical_timer = _at(profile["dashboard"]["medical"]["timer"])
        work_free = _at(profile["dashboard"]["work"]["free"])
        armor_free = _at(profile["dashboard"]["armor"]["free"])
        runner = _runner(
            _Ocr(
                _Block("技术中心", *_at(profile["marker"]["tech_title"])),
                _Block("空闲中", *tech_free),
                _Block("05:59:57", *medical_timer),
                _Block("未解锁", *armor_free),
                # work 故意没有文字 -> completed
            )
        )
        status = runner.read_dashboard()
        self.assertEqual(status["tech"].status, "idle")
        self.assertEqual(status["work"].status, "completed")
        self.assertEqual(status["medical"].status, "crafting")
        self.assertEqual(status["medical"].remaining, 5 * 3600 + 59 * 60 + 57)
        self.assertEqual(status["armor"].status, "locked")
        self.assertTrue(runner.is_dashboard())

    def test_item_category_lookup(self) -> None:
        runner = _runner(_Ocr())
        category = runner.find_category("medical", "战地医疗箱")
        self.assertIsNotNone(category)
        self.assertEqual(category[0], "level_5")
        self.assertIsNone(runner.find_category("medical", "不存在的物品"))

    def test_dry_run_does_not_click(self) -> None:
        clicks = []
        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        profile = _runner(_Ocr()).profile
        free = _at(profile["dashboard"]["tech"]["free"])
        runner = DeltaCraftRunner(
            frame_provider=lambda: frame,
            ocr=_Ocr(
                _Block("技术中心", *_at(profile["marker"]["tech_title"])),
                _Block("空闲中", *free),
            ),
            clicker=lambda x, y: clicks.append((x, y)),
            mover=lambda x, y: None,
            wheel=lambda n: None,
            key_presser=lambda key: None,
            control=RunControl(),
            dry_run=True,
        )
        self.assertTrue(runner.start_department("tech", "骨架狙击枪托"))
        self.assertEqual(clicks, [])


if __name__ == "__main__":
    unittest.main()
