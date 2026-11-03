"""启动器/游戏状态机：识别当前页面，再决定点击和重试。

这是三月七式流程的核心：不假设“点完登录一定到首页”，而是持续识别
登录提示、启动器首页、游戏窗口，状态不对就重试。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .constants import CAPTURE_DIR, TEMPLATE_DIR
from .controller import Controller
from .crafting.window import find_game_window
from .diagnostics.ocr import create_ocr_engine
from .vision import Region, ScreenCapture, TemplateMatcher, save_frame
from .windows import WindowInfo, client_area, find_window, focus_window, is_foreground

logger = logging.getLogger("delta_ops")

CONSENT_TEMPLATE = "login_consent_button.png"
START_TEMPLATE = "login_start_game_button.png"


class StateMachineError(RuntimeError):
    pass


class LauncherState:
    GAME = "game"
    CONSENT = "consent"
    HOME = "home"
    LOGIN = "login"
    UNKNOWN = "unknown"


@dataclass
class StateSnapshot:
    state: str
    detail: str = ""
    window: WindowInfo | None = None


class LauncherStateMachine:
    """只负责启动器登录后的确认、开始游戏、等待游戏窗口。"""

    def __init__(
        self,
        *,
        matcher: TemplateMatcher | None = None,
        capture: ScreenCapture | None = None,
        controller: Controller | None = None,
        ocr=None,
    ) -> None:
        self.matcher = matcher or TemplateMatcher(TEMPLATE_DIR)
        self.capture = capture or ScreenCapture()
        self.controller = controller or Controller(dry_run=False)
        self._ocr = ocr
        self.last_snapshot: StateSnapshot | None = None

    def _ocr_engine(self):
        if self._ocr is None:
            self._ocr = create_ocr_engine(True)
        return self._ocr

    def _launcher_window(self) -> WindowInfo | None:
        return find_window("三角洲行动")

    def _frame(self, window: WindowInfo):
        area = client_area(window.hwnd)
        if area is None:
            return None, None
        region = Region(area.x, area.y, area.width, area.height)
        return self.capture.capture(region).frame, region

    def _match(self, frame, template: str, threshold: float = 0.80):
        if frame is None:
            return None
        return self.matcher.match(frame, template, threshold=threshold, scales=(1.0, 1.01, 0.99))

    def _texts(self, frame) -> list[str]:
        if frame is None:
            return []
        try:
            engine = self._ocr_engine()
            if not engine.available:
                return []
            return [block.text for block in engine.read(frame)]
        except Exception:
            return []

    def detect(self) -> StateSnapshot:
        game = find_game_window()
        if game is not None:
            snapshot = StateSnapshot(LauncherState.GAME, game.title, game)
            self.last_snapshot = snapshot
            return snapshot
        window = self._launcher_window()
        if window is None:
            snapshot = StateSnapshot(LauncherState.UNKNOWN, "未找到启动器窗口")
            self.last_snapshot = snapshot
            return snapshot
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.25)
        frame, _region = self._frame(window)
        if self._match(frame, CONSENT_TEMPLATE, 0.78):
            snapshot = StateSnapshot(LauncherState.CONSENT, "登录提示", window)
        elif self._match(frame, START_TEMPLATE, 0.78):
            snapshot = StateSnapshot(LauncherState.HOME, "启动器首页", window)
        else:
            texts = self._texts(frame)
            if any("密码登录" in text or "快速安全登录" in text for text in texts):
                snapshot = StateSnapshot(LauncherState.LOGIN, "启动器登录页", window)
            elif any("开始游戏" in text for text in texts):
                snapshot = StateSnapshot(LauncherState.HOME, "首页（OCR）", window)
            else:
                snapshot = StateSnapshot(LauncherState.UNKNOWN, "未识别页面", window)
        self.last_snapshot = snapshot
        return snapshot

    def _activate(self, window: WindowInfo) -> None:
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.25)

    def _click_template(self, window: WindowInfo, template: str) -> bool:
        frame, region = self._frame(window)
        match = self._match(frame, template, 0.78)
        if match is None or region is None:
            return False
        self._activate(window)
        x = region.x + int(match.center[0])
        y = region.y + int(match.center[1])
        self.controller.click_at(x, y)
        logger.info("状态机：点击模板 %s，坐标 (%d,%d)，相似度 %.3f", template, x, y, match.score)
        return True

    def _click_login(self, window: WindowInfo) -> bool:
        """登录页兜底：OCR 找“登录”按钮并点击。"""
        frame, region = self._frame(window)
        if frame is None or region is None:
            return False
        try:
            engine = self._ocr_engine()
            if not engine.available:
                return False
            for block in engine.read(frame):
                if plain(block.text) in {"登录", "登录中"}:
                    self._activate(window)
                    x = region.x + int(sum(p[0] for p in block.box) / len(block.box))
                    y = region.y + int(sum(p[1] for p in block.box) / len(block.box))
                    self.controller.click_at(x, y)
                    logger.info("状态机：登录页点击登录 (%d,%d)", x, y)
                    return True
        except Exception:
            return False
        return False

    def run_until_game(self, timeout: float = 180.0) -> WindowInfo:
        deadline = time.monotonic() + timeout
        start_clicks = 0
        last_start_click = 0.0
        last_state = ""
        while time.monotonic() < deadline:
            snapshot = self.detect()
            if snapshot.state != last_state:
                logger.info("状态机：%s（%s）", snapshot.state, snapshot.detail)
                last_state = snapshot.state
            if snapshot.state == LauncherState.GAME:
                assert snapshot.window is not None
                return snapshot.window
            if snapshot.state == LauncherState.CONSENT:
                assert snapshot.window is not None
                if self._click_template(snapshot.window, CONSENT_TEMPLATE):
                    time.sleep(1.2)
                    continue
            if snapshot.state == LauncherState.HOME:
                assert snapshot.window is not None
                now = time.monotonic()
                if now - last_start_click > 8.0:
                    if self._click_template(snapshot.window, START_TEMPLATE):
                        start_clicks += 1
                        last_start_click = now
                        logger.info("状态机：已点击开始游戏（第 %d 次）", start_clicks)
                        time.sleep(2.0)
                        continue
            if snapshot.state == LauncherState.LOGIN:
                assert snapshot.window is not None
                if self._click_login(snapshot.window):
                    time.sleep(1.5)
                    continue
            time.sleep(1.0)

        frame = None
        window = self._launcher_window()
        if window is not None:
            frame, _ = self._frame(window)
        if frame is not None:
            path = CAPTURE_DIR / f"state_timeout_{int(time.time())}.png"
            save_frame(frame, path)
            logger.error("状态机超时，已保存 %s", path)
        raise StateMachineError(
            f"等待游戏窗口超时（{timeout:.0f}s），最后状态：{last_state or 'unknown'}"
        )


def plain(text: str) -> str:
    return "".join(str(text).split())
