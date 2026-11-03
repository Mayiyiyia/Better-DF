"""P3/P4 桌面适配器：登录 → 进特勤处 → 四部门循环 → 退出。

真实执行需要管理员权限；默认只在 --execute 时调用。
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from ..constants import DATA_DIR, TEMPLATE_DIR
from ..controller import Controller
from ..crafting import CraftActionRunner, CraftStateStore, earliest_due
from ..crafting.cycle import CraftCycle
from ..crafting.window import find_game_window
from ..scenario import RunContext, load_bundle, validate_bundle
from ..scenario.executor import ScriptExecutor
from ..state_machine import LauncherStateMachine
from ..vision import Region, ScreenCapture, TemplateMatcher
from ..windows import client_area, focus_window, is_foreground

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "assets" / "regions" / "official_launcher.yaml"


class DesktopFlow:
    def __init__(self, launcher_path: str, *, allow_auto_consent: bool = True) -> None:
        self.launcher_path = launcher_path
        self.allow_auto_consent = allow_auto_consent
        self.store = CraftStateStore(DATA_DIR / "craft_state.json")

    def login(self, qq: str) -> None:
        bundle = load_bundle(ROOT / "scenarios")
        report = validate_bundle(bundle, TEMPLATE_DIR)
        if not report.ok:
            raise RuntimeError("登录脚本校验失败")
        executor = ScriptExecutor(bundle, TEMPLATE_DIR, PROFILE, dry_run=False)
        context = RunContext(
            account={"label": qq, "qq": qq},
            config={
                "launcher_path": self.launcher_path,
                "allow_auto_consent": self.allow_auto_consent,
            },
            dry_run=False,
        )
        result = executor.run_script("login_official", context)
        if not result.ok:
            raise RuntimeError(result.summary())
        machine = LauncherStateMachine()
        try:
            machine.run_until_game(timeout=180.0)
        finally:
            machine.capture.close()

    def enter_stronghold(self, timeout: float = 12.0) -> None:
        window = find_game_window()
        if window is None:
            raise RuntimeError("未找到游戏窗口")
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.3)
        controller = Controller()
        controller.press("tab")
        time.sleep(1.5)
        area = client_area(window.hwnd)
        if area is None:
            raise RuntimeError("游戏客户区无效")
        capture = ScreenCapture()
        matcher = TemplateMatcher(TEMPLATE_DIR)
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                frame = capture.capture(Region(area.x, area.y, area.width, area.height)).frame
                if matcher.match(frame, "stronghold/department_page.png", threshold=0.8) is not None:
                    return
                match = matcher.match(frame, "stronghold/enter_stronghold.png", threshold=0.8)
                if match is not None:
                    if not is_foreground(window.hwnd):
                        focus_window(window.hwnd, settle=0.25)
                    controller.click_at(area.x + match.center[0], area.y + match.center[1])
                time.sleep(0.8)
        finally:
            capture.close()
        raise RuntimeError("未进入特勤处页面")

    def cycle(self, account_label: str) -> object:
        state = self.store.load(account_label)
        runner = CraftActionRunner.from_desktop(state, dry_run=False)
        cycle = CraftCycle(state, runner)
        cycle.run(execute=True)
        self.store.save(account_label, state)
        return earliest_due(state.departments)

    @staticmethod
    def logout() -> None:
        for name in ("DeltaForceClient-Win64-Shipping.exe", "delta_force_launcher.exe"):
            subprocess.run(
                ["taskkill", "/F", "/IM", name],
                capture_output=True,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
