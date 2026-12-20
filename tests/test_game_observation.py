"""游戏内账号观察期弹窗：OCR 识别“观察期”+“确定”。"""

from __future__ import annotations

import unittest

from delta_ops.flows.desktop import DesktopFlow


class _Block:
    def __init__(self, text: str) -> None:
        self.text = text
        self.box = [(10, 10), (20, 10), (20, 20), (10, 20)]


class ObservationPopupTests(unittest.TestCase):
    def test_requires_marker_and_ok(self) -> None:
        self.assertIsNotNone(
            DesktopFlow._observation_confirm_block([_Block("观察期"), _Block("确定")])
        )
        self.assertIsNone(DesktopFlow._observation_confirm_block([_Block("观察期")]))
        self.assertIsNone(DesktopFlow._observation_confirm_block([_Block("确定")]))

    def test_real_popup_text_with_mode_names_is_detected(self) -> None:
        # 弹窗正文也包含“烽火地带/黑潮爆破”等模式名，不能被当成模式页。
        body = (
            "检测到当前设备存在安全风险，已进入观察期。观察期内烽火地带只能体验"
            "零号大坝、长弓溪谷，黑潮爆破只能体验匹配模式。"
        )
        self.assertIsNotNone(
            DesktopFlow._observation_confirm_block([_Block(body), _Block("确定")])
        )


if __name__ == "__main__":
    unittest.main()
