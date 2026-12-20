"""登录提示弹窗的 OCR 识别与兜底坐标测试。"""

from __future__ import annotations

import unittest

from delta_ops.state_machine import LauncherStateMachine
from delta_ops.vision import Region


class _Block:
    def __init__(self, text: str) -> None:
        self.text = text
        self.box = [(10, 10), (20, 10), (20, 20), (10, 20)]


class _FakeOcr:
    available = True

    def __init__(self, blocks) -> None:
        self.blocks = blocks

    def read(self, _frame):
        return self.blocks


class _FakeController:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, int]] = []

    def click_at(self, x: int, y: int) -> None:
        self.clicks.append((x, y))


class ConsentTests(unittest.TestCase):
    def test_button_is_clickable(self) -> None:
        blocks = [_Block("阅读并同意")]
        self.assertIsNotNone(LauncherStateMachine._consent_block(blocks))

    def test_checkbox_is_not_clickable(self) -> None:
        blocks = [_Block("我已详细阅读并同意")]
        self.assertIsNone(LauncherStateMachine._consent_block(blocks))

    def test_long_paragraph_is_not_clickable(self) -> None:
        blocks = [_Block("尊敬的用户，您需要详细阅读并勾选同意《腾讯游戏许可及服务协议》")]
        self.assertIsNone(LauncherStateMachine._consent_block(blocks))

    def test_merged_buttons_skip_to_fallback(self) -> None:
        blocks = [_Block("拒绝 阅读并同意")]
        self.assertIsNone(LauncherStateMachine._consent_block(blocks))

    def test_marker_detects_dialog_title(self) -> None:
        self.assertTrue(LauncherStateMachine._consent_marker([_Block("登录提示")]))


class ConsentClickTests(unittest.TestCase):
    def _machine(self, blocks):
        machine = LauncherStateMachine(
            ocr=_FakeOcr(blocks),
            controller=_FakeController(),
            capture=object(),
        )
        machine._frame = lambda _window: (object(), Region(100, 200, 1400, 720))
        machine._activate = lambda _window: None
        return machine

    def test_button_click_uses_region_left_top(self) -> None:
        machine = self._machine([_Block("阅读并同意")])
        self.assertTrue(machine._click_consent(object()))
        self.assertEqual(machine.controller.clicks, [(115, 215)])

    def test_marker_without_button_does_not_blind_click(self) -> None:
        # 只看到“登录提示”但没识别到“阅读并同意”时，不再点固定坐标，等下一次 OCR。
        machine = self._machine([_Block("登录提示")])
        self.assertFalse(machine._click_consent(object()))
        self.assertEqual(machine.controller.clicks, [])

    def test_update_detected_without_click(self) -> None:
        # 用户决定：检测到更新只报告结束任务，不点更新按钮。
        machine = self._machine([_Block("更新游戏")])
        self.assertEqual(machine._update_visible(object()), "更新游戏")
        self.assertEqual(machine.controller.clicks, [])


class ObservationTests(unittest.TestCase):
    def _machine(self, blocks):
        machine = LauncherStateMachine(
            ocr=_FakeOcr(blocks),
            controller=_FakeController(),
            capture=object(),
        )
        machine._frame = lambda _window: (object(), Region(100, 200, 1400, 720))
        machine._activate = lambda _window: None
        return machine

    def test_requires_marker_and_ok(self) -> None:
        self.assertIsNotNone(
            LauncherStateMachine._observation_ok_block(
                [_Block("账号处于观察期"), _Block("确定")]
            )
        )
        self.assertIsNone(
            LauncherStateMachine._observation_ok_block([_Block("账号处于观察期")])
        )
        self.assertIsNone(
            LauncherStateMachine._observation_ok_block([_Block("确定")])
        )

    def test_click_observation_ok(self) -> None:
        machine = self._machine([_Block("账号处于观察期"), _Block("确定")])
        self.assertTrue(machine._click_observation_ok(object()))
        self.assertEqual(machine.controller.clicks, [(115, 215)])


if __name__ == "__main__":
    unittest.main()
