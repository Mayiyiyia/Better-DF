"""登录状态机闭环测试：假 detect/假点击，不启动游戏、不真实登录。

验证：校验通过只点一次；未填好不点；consent 回登录页补填后点；
点击后状态不转移超时停报且不连点；“登录中”不可点击。
"""

from __future__ import annotations

import sys
import time
import types
import unittest
from dataclasses import dataclass
from types import SimpleNamespace


def _install_stubs() -> None:
    """非 Windows 环境下 stub 掉 Win32/视觉依赖，只测状态机逻辑。"""
    if sys.platform == "win32":
        return

    def module(name: str, **attrs) -> types.ModuleType:
        mod = types.ModuleType(name)
        for key, value in attrs.items():
            setattr(mod, key, value)
        sys.modules[name] = mod
        return mod

    @dataclass
    class Region:
        left: int
        top: int
        width: int
        height: int

        @property
        def right(self) -> int:
            return self.left + self.width

        @property
        def bottom(self) -> int:
            return self.top + self.height

    class VisionError(RuntimeError):
        pass

    module("delta_ops.controller", Controller=object)
    crafting = module("delta_ops.crafting")
    crafting.__path__ = []
    module("delta_ops.crafting.window", find_game_window=lambda: None)
    diagnostics = module("delta_ops.diagnostics")
    diagnostics.__path__ = []
    module("delta_ops.diagnostics.ocr", create_ocr_engine=lambda *_a, **_k: None)
    scenario = module("delta_ops.scenario")
    scenario.__path__ = []
    module("delta_ops.scenario.loader", load_yaml_file=lambda *_a, **_k: {})
    module(
        "delta_ops.vision",
        Region=Region,
        ScreenCapture=object,
        TemplateMatcher=object,
        VisionError=VisionError,
        save_frame=lambda *_a, **_k: None,
    )
    module(
        "delta_ops.windows",
        WindowInfo=object,
        client_area=lambda *_a, **_k: None,
        find_window=lambda *_a, **_k: None,
        focus_window=lambda *_a, **_k: None,
        foreground_hwnd=lambda: 0,
        foreground_window=lambda: None,
        is_foreground=lambda *_a, **_k: True,
        list_windows=lambda: [],
    )


_install_stubs()

from delta_ops.run_control import RunControl  # noqa: E402
from delta_ops.state_machine import (  # noqa: E402
    LauncherState,
    LauncherStateMachine,
    LoginCredentialsError,
    LoginRejectedError,
    LoginTransitionTimeout,
    StateSnapshot,
)

WINDOW = SimpleNamespace(hwnd=1, title="三角洲行动")


class _FakeController:
    def __init__(self) -> None:
        self.clicks: list[tuple[int, int]] = []

    def click_at(self, x: int, y: int) -> None:
        self.clicks.append((x, y))


class _Block:
    def __init__(self, text: str) -> None:
        self.text = text
        self.box = [(10, 10), (20, 10), (20, 20), (10, 20)]


def _machine(states, *, verify, transition_timeout=45.0):
    machine = LauncherStateMachine(
        matcher=object(),
        capture=object(),
        controller=_FakeController(),
        ocr=SimpleNamespace(available=True, read=lambda _f: []),
        control=RunControl(),
        verify_credentials=verify,
        login_transition_timeout=transition_timeout,
    )
    queue = list(states)

    def fake_detect():
        state = queue.pop(0) if len(queue) > 1 else queue[0]
        return StateSnapshot(state, state, WINDOW)

    machine.detect = fake_detect
    machine._wait = lambda seconds: time.sleep(min(seconds, 0.01))
    machine._save_failure_screenshot = lambda *_a, **_k: "fake.png"
    machine._captcha_visible = lambda _hwnd: False
    machine._login_button_state = lambda _window: "ready"
    clicks = {"login": 0, "consent": 0}

    def fake_click_login(_window):
        clicks["login"] += 1
        return True

    def fake_click_consent(_window):
        clicks["consent"] += 1
        return True

    machine._click_login = fake_click_login
    machine._click_text = lambda _w, _texts: False
    machine._update_visible = lambda _w: ""
    machine._click_template = lambda _w, _t: fake_click_consent(_w)
    machine._click_consent = fake_click_consent
    return machine, clicks


class LoginClickOnceTests(unittest.TestCase):
    def test_verified_clicks_once_then_game(self) -> None:
        machine, clicks = _machine(
            [LauncherState.LOGIN, LauncherState.LOGIN,
             LauncherState.HOME, LauncherState.GAME],
            verify=lambda _w, _qq: (True, "已填好"),
        )
        # HOME 后会尝试点开始游戏（走 _click_template 假点击），随后 GAME 返回。
        window = machine.run_until_game(timeout=5, qq="123456789", credentials_verified=True)
        self.assertIs(window, WINDOW)
        self.assertEqual(clicks["login"], 1)

    def test_unfilled_never_clicks(self) -> None:
        machine, clicks = _machine(
            [LauncherState.LOGIN],
            verify=lambda _w, _qq: (False, "密码框为空"),
        )
        with self.assertRaises(LoginCredentialsError):
            machine.run_until_game(timeout=5, qq="123456789")
        self.assertEqual(clicks["login"], 0)

    def test_no_qq_never_clicks(self) -> None:
        machine, clicks = _machine(
            [LauncherState.LOGIN],
            verify=lambda _w, _qq: (True, "已填好"),
        )
        with self.assertRaises(LoginCredentialsError):
            machine.run_until_game(timeout=5, qq="")
        self.assertEqual(clicks["login"], 0)

    def test_consent_then_login_refills_and_clicks_once(self) -> None:
        filled = {"done": False}

        def verify(_w, _qq):
            return (filled["done"], "已填好" if filled["done"] else "QQ 未填入")

        def fill():
            filled["done"] = True
            return True

        machine, clicks = _machine(
            [LauncherState.CONSENT, LauncherState.LOGIN,
             LauncherState.HOME, LauncherState.GAME],
            verify=verify,
        )
        machine.run_until_game(
            timeout=5, qq="123456789",
            credentials_verified=False, fill_credentials=fill,
        )
        self.assertTrue(filled["done"])
        self.assertEqual(clicks["login"], 1)

    def test_transition_timeout_stops_without_reclick(self) -> None:
        machine, clicks = _machine(
            [LauncherState.LOGIN],
            verify=lambda _w, _qq: (True, "已填好"),
            transition_timeout=0.2,
        )
        with self.assertRaises(LoginTransitionTimeout):
            machine.run_until_game(timeout=5, qq="123456789", credentials_verified=True)
        self.assertEqual(clicks["login"], 1)

    def test_busy_button_not_clicked(self) -> None:
        machine, clicks = _machine(
            [LauncherState.LOGIN, LauncherState.GAME],
            verify=lambda _w, _qq: (True, "已填好"),
        )
        machine._login_button_state = lambda _window: "busy"
        machine.run_until_game(timeout=5, qq="123456789", credentials_verified=True)
        self.assertEqual(clicks["login"], 0)


class LoginErrorBannerTests(unittest.TestCase):
    def test_error_state_fails_immediately_without_click(self) -> None:
        machine, clicks = _machine(
            [LauncherState.LOGIN_ERROR],
            verify=lambda _w, _qq: (True, "已填好"),
        )
        with self.assertRaises(LoginRejectedError):
            machine.run_until_game(timeout=5, qq="123456789")
        self.assertEqual(clicks["login"], 0)

    def test_error_banner_on_login_page_fails_without_click_or_wait(self) -> None:
        machine, clicks = _machine(
            [LauncherState.LOGIN],
            verify=lambda _w, _qq: (True, "已填好"),
        )
        machine._login_error_reason = (
            lambda _w: "启动器登录异常（错误码 7620279）"
        )
        started = time.monotonic()
        with self.assertRaises(LoginRejectedError) as ctx:
            machine.run_until_game(timeout=5, qq="123456789")
        self.assertIn("7620279", str(ctx.exception))
        self.assertEqual(clicks["login"], 0)
        self.assertLess(time.monotonic() - started, 2.0)  # 不等 45 秒


class ClickLoginTextTests(unittest.TestCase):
    def _real_click_machine(self, blocks):
        machine = LauncherStateMachine(
            matcher=object(),
            capture=object(),
            controller=_FakeController(),
            ocr=SimpleNamespace(available=True, read=lambda _f: blocks),
            control=RunControl(),
        )
        from delta_ops.vision import Region

        machine._frame = lambda _window: (object(), Region(100, 200, 1400, 720))
        machine._blocks = lambda _frame: blocks
        machine._activate = lambda _window: None
        machine._click_template = lambda _w, _t: False
        return machine

    def test_login_in_progress_not_clickable(self) -> None:
        machine = self._real_click_machine([_Block("登录中")])
        self.assertFalse(machine._click_login(WINDOW))
        self.assertEqual(machine.controller.clicks, [])

    def test_login_button_clickable(self) -> None:
        machine = self._real_click_machine([_Block("登录")])
        self.assertTrue(machine._click_login(WINDOW))
        self.assertEqual(machine.controller.clicks, [(115, 215)])


if __name__ == "__main__":
    unittest.main()
