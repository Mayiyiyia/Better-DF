"""游戏内导航文字辅助逻辑。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from delta_ops.flows.desktop import LOADING_TEXTS, LOBBY_HINTS, MODE_SCREEN_TEXTS, DesktopFlow
from delta_ops.ocr_rules import find_text


class _Block:
    def __init__(self, text: str, center=(10, 20)) -> None:
        self.text = text
        self.box = [
            (center[0] - 5, center[1] - 5),
            (center[0] + 5, center[1] - 5),
            (center[0] + 5, center[1] + 5),
            (center[0] - 5, center[1] + 5),
        ]


class NavigationTests(unittest.TestCase):
    def test_find_play_button_with_whitespace(self) -> None:
        block = find_text([_Block("前往游玩 ➤")], ("前往游玩",))
        self.assertIsNotNone(block)

    def test_find_play_button_rejects_long_sentence(self) -> None:
        block = find_text(
            [_Block("点击前往游玩后可以开始行动和完成任务")],
            ("前往游玩",),
        )
        self.assertIsNone(block)

    def test_department_detection(self) -> None:
        self.assertEqual(DesktopFlow._department_in([_Block("工作台")]), "工作台")
        self.assertEqual(DesktopFlow._department_in([_Block("防具台")]), "防具台")
        self.assertEqual(DesktopFlow._department_in([_Block("开始游戏")]), "")

    def test_popup_detection(self) -> None:
        self.assertEqual(DesktopFlow._popup_in([_Block("前往获取")]), "前往获取")
        self.assertEqual(DesktopFlow._popup_in([_Block("综合频道")]), "")

    def test_lobby_loading_is_not_ready(self) -> None:
        self.assertEqual(DesktopFlow._words_in_texts(["正在加载资源 75%"], LOBBY_HINTS, 4), "")
        self.assertEqual(
            DesktopFlow._words_in_texts(["前往游玩"], LOBBY_HINTS, 4),
            "前往游玩",
        )

    def test_loading_markers(self) -> None:
        self.assertEqual(
            DesktopFlow._words_in_texts(["正在预加载资源……"], LOADING_TEXTS, 4),
            "正在预加载",
        )
        self.assertEqual(DesktopFlow._words_in_texts(["正在初始化……"], LOADING_TEXTS, 4), "正在初始化")

    def test_mode_screen_detection(self) -> None:
        self.assertEqual(
            DesktopFlow._words_in_texts(["全面战场", "黑潮爆破", "红鼠窝竞技场"], MODE_SCREEN_TEXTS, 4),
            "全面战场",
        )

    def test_launcher_page_scans_all_windows_before_priority(self) -> None:
        # 首页窗口排在登录窗口前面时，不能先命中首页就返回。
        flow = DesktopFlow.__new__(DesktopFlow)
        windows = [
            SimpleNamespace(title="三角洲行动", class_name="TWINCONTROL", hwnd=1),
            SimpleNamespace(title="三角洲行动", class_name="TWINCONTROL", hwnd=2),
        ]
        area = SimpleNamespace(x=0, y=0, width=100, height=100)
        capture = mock.MagicMock()
        capture.capture.return_value.frame = object()

        def fake_match(frame, template, threshold=0.8):
            # 第一个窗口只有开始游戏模板，第二个只有登录模板：
            # 用调用顺序区分窗口（每窗依次查 consent/login/start）。
            fake_match.calls.append(template)
            return object() if template in fake_match.hits.pop(0) else None

        fake_match.calls = []
        fake_match.hits = [set(), set(), {"login_start_game_button.png"},
                           set(), {"login_button.png"}]
        flow._match = fake_match
        with mock.patch("delta_ops.flows.desktop.list_windows", return_value=windows), \
            mock.patch("delta_ops.flows.desktop.client_area", return_value=area), \
            mock.patch("delta_ops.flows.desktop.ScreenCapture", return_value=capture):
            self.assertEqual(flow._launcher_page(), "login")

    def test_verify_all_crafting_writes_state_and_consumes_queue(self) -> None:
        from delta_ops.crafting.models import CraftState

        flow = DesktopFlow.__new__(DesktopFlow)
        flow.control = mock.MagicMock()
        state = CraftState()
        consumed = []
        runner = mock.MagicMock()
        runner.is_dashboard.return_value = True
        runner.scan_overview.side_effect = [
            {"tech": ("idle", None)},
            {"tech": ("crafting", 3600)},
        ]
        runner.start_department.return_value = SimpleNamespace(
            ok=True, remaining_seconds=3600, crafted=True,
            action="started", item="物品", error="",
        )
        flow._verify_all_crafting(
            runner, lambda key: "物品", [], state=state,
            item_consumer=consumed.append,
        )
        self.assertEqual(state.get("tech").status, "crafting")
        self.assertEqual(state.get("tech").remaining_seconds, 3600)
        self.assertEqual(consumed, ["tech"])


if __name__ == "__main__":
    unittest.main()
