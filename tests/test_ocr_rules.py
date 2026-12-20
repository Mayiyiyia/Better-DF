"""OCR 规则层：页面按文字判定，动作按文字定位。"""

from __future__ import annotations

import unittest

from delta_ops.ocr_rules import (
    TEXTS,
    find_text,
    page_state,
    reward,
    relative_top_stronghold,
    top_stronghold,
)


class _Block:
    def __init__(self, text: str, x: int, y: int, w: int = 60, h: int = 20) -> None:
        self.text = text
        self.box = [(x - w // 2, y - h // 2), (x + w // 2, y - h // 2),
                    (x + w // 2, y + h // 2), (x - w // 2, y + h // 2)]


SHAPE = (1080, 1920)


def _main_blocks():
    return [
        _Block("开始游戏", 190, 54),
        _Block("仓库", 322, 54),
        _Block("特战干员", 450, 54),
        _Block("交易行", 710, 54),
        _Block("特勤处", 840, 52),
        _Block("改枪台", 970, 54),
    ]


class OcrRuleTests(unittest.TestCase):
    def test_main_page_and_top_stronghold(self) -> None:
        blocks = _main_blocks()
        self.assertEqual(page_state(blocks, SHAPE), "main")
        match = top_stronghold(blocks, SHAPE)
        self.assertIsNotNone(match)
        self.assertEqual(match.center, (840, 52))

    def test_sub_page(self) -> None:
        blocks = [_Block("Tab", 900, 980), _Block("开始游戏", 950, 980)]
        self.assertEqual(page_state(blocks, SHAPE), "sub")

    def test_sub_chat_firestorm_is_not_mode(self) -> None:
        # 副页面世界聊天里出现“烽火地带”，不能误判模式页。
        blocks = [
            _Block("K437突击步枪·烽火地带", 120, 960),
            _Block("开始游戏", 950, 980),
        ]
        self.assertEqual(page_state(blocks, SHAPE), "sub")

    def test_mode_play_in_lower_left(self) -> None:
        blocks = [
            _Block("前往游玩", 186, 981),
            _Block("全面战场", 750, 981),
        ]
        self.assertEqual(page_state(blocks, SHAPE), "mode")
        self.assertIsNotNone(find_text(blocks, ("前往游玩",), shape=SHAPE, region=(0.0, 0.55, 1.0, 0.45)))

    def test_reward_has_priority(self) -> None:
        blocks = [_Block("获得奖励", 960, 300)]
        self.assertEqual(page_state(blocks, SHAPE), "reward")

    def test_long_reward_text_is_detected(self) -> None:
        blocks = [_Block("收藏道具精英防弹背心获取成功", 960, 170)]
        self.assertIsNotNone(reward(blocks))

    def test_fuzzy_ocr_text(self) -> None:
        blocks = [_Block("前往游完", 600, 620)]
        match = find_text(blocks, TEXTS["play"], shape=SHAPE)
        self.assertIsNotNone(match)
        self.assertGreaterEqual(match.score, 0.68)

    def test_relative_stronghold_between_neighbors(self) -> None:
        blocks = [
            _Block("交易行", 710, 54),
            _Block("改枪台", 970, 54),
        ]
        point = relative_top_stronghold(blocks, SHAPE)
        self.assertEqual(point, (840, 54))


if __name__ == "__main__":
    unittest.main()
