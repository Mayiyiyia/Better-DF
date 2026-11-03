"""P4 单部门动作层：OCR 定位“领取/开始制造”并点击。

默认 dry-run：只返回计划，不点击。
生产调用必须显式 `dry_run=False`，且先由 P3 完成登录/前台校验。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from ..constants import TEMPLATE_DIR
from ..controller import Controller
from ..diagnostics.ocr import OcrBlock, OcrEngine, create_ocr_engine
from ..vision import Region, ScreenCapture, TemplateMatcher
from ..windows import client_area, focus_window, is_foreground
from .executor import CraftExecutionBlocked
from .window import find_game_window
from .models import (
    DEPARTMENT_NAMES,
    STATUS_COMPLETED,
    STATUS_IDLE,
    CraftState,
    extract_timer,
)

# 四部门总览中“物品卡”中心（不是部门标题）；归一化到游戏客户区。
# 点标题会进入部门升级页，点物品卡才会进入带“领取”的制造详情页。
OPEN_POINTS = {
    "tech": (0.146, 0.380),
    "work": (0.328, 0.380),
    "medical": (0.146, 0.704),
    "armor": (0.328, 0.704),
}


@dataclass
class ActionPlan:
    department: str
    action: str
    text: str
    center: tuple[int, int]
    dry_run: bool = True

    @property
    def department_name(self) -> str:
        return DEPARTMENT_NAMES.get(self.department, self.department)

    def describe(self) -> str:
        mode = "计划" if self.dry_run else "已点击"
        if self.action == "open":
            return f"{self.department_name}: {mode}打开部门 @ {self.center}"
        return f"{self.department_name}: {mode}「{self.text}」@ {self.center}"


class CraftActionRunner:
    def __init__(
        self,
        state: CraftState,
        *,
        frame_provider: Callable[[], np.ndarray],
        ocr: OcrEngine,
        clicker: Callable[[int, int], None],
        dry_run: bool = True,
        matcher: TemplateMatcher | None = None,
        key_presser: Callable[[str], None] | None = None,
    ) -> None:
        self.state = state
        self.frame_provider = frame_provider
        self.ocr = ocr
        self.clicker = clicker
        self.dry_run = dry_run
        self.matcher = matcher
        self.key_presser = key_presser

    @classmethod
    def from_desktop(
        cls,
        state: CraftState,
        *,
        window_query: str = "三角洲行动",
        dry_run: bool = True,
        templates_dir: Path | str = TEMPLATE_DIR,
    ) -> "CraftActionRunner":
        window = find_game_window(window_query)
        if window is None:
            raise CraftExecutionBlocked(f"未找到游戏窗口（UnrealWindow）: {window_query}")
        area = client_area(window.hwnd)
        if area is None:
            raise CraftExecutionBlocked("游戏窗口客户区无效")
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.25)
        capture = ScreenCapture()
        ocr = create_ocr_engine(True)
        if not ocr.available:
            raise CraftExecutionBlocked(ocr.error or "OCR 不可用")
        controller = Controller()

        def frame_provider() -> np.ndarray:
            return capture.capture(Region(area.x, area.y, area.width, area.height)).frame

        def clicker(x: int, y: int) -> None:
            if not is_foreground(window.hwnd):
                focus_window(window.hwnd, settle=0.25)
            if not is_foreground(window.hwnd):
                raise CraftExecutionBlocked("游戏窗口不在前台，拒绝点击")
            controller.click_at(area.x + x, area.y + y)

        return cls(
            state,
            frame_provider=frame_provider,
            ocr=ocr,
            clicker=clicker,
            dry_run=dry_run,
            matcher=TemplateMatcher(Path(templates_dir)),
            key_presser=lambda key: controller.press(key),
        )

    def _locate(self, text: str) -> OcrBlock | None:
        blocks = self.ocr.read(self.frame_provider())
        for block in blocks:
            if text in block.text:
                return block
        return None

    @staticmethod
    def _center(block: OcrBlock) -> tuple[int, int]:
        points = block.box
        return (
            int(sum(p[0] for p in points) / len(points)),
            int(sum(p[1] for p in points) / len(points)),
        )

    def _wait_for_text(self, text: str, timeout: float = 8.0) -> OcrBlock | None:
        deadline = time.monotonic() + max(0.1, timeout)
        while True:
            block = self._locate(text)
            if block is not None:
                return block
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.4)

    def _open_point(self, department: str, frame: np.ndarray) -> tuple[int, int]:
        point = OPEN_POINTS.get(department)
        if point is None:
            raise CraftExecutionBlocked(f"未配置部门入口坐标: {department}")
        height, width = frame.shape[:2]
        return int(point[0] * width), int(point[1] * height)

    def _validate_department_title(self, department: str, frame: np.ndarray) -> None:
        if self.matcher is None:
            return
        template = f"stronghold/departments/{department}.png"
        if self.matcher.match(frame, template, threshold=0.8, scales=(1.0, 1.01, 0.99)) is None:
            raise CraftExecutionBlocked(f"未找到部门入口模板: {template}")

    def detect_status(self) -> tuple[str, int | None]:
        """从当前画面识别：领取=completed、开始制造=idle、计时器=crafting。"""
        blocks = self.ocr.read(self.frame_provider())
        for block in blocks:
            seconds = extract_timer(block.text)
            if seconds is not None:
                return "crafting", seconds
        text = " ".join(block.text for block in blocks)
        if "领取" in text:
            return "completed", None
        if "开始制造" in text:
            return "idle", None
        return "unknown", None

    def wait_for_status(self, expected: str, timeout: float = 10.0) -> tuple[str, int | None]:
        deadline = time.monotonic() + max(0.1, timeout)
        last: tuple[str, int | None] = ("unknown", None)
        while True:
            last = self.detect_status()
            if last[0] == expected:
                return last
            if time.monotonic() >= deadline:
                return last
            time.sleep(0.5)

    def _act(self, department: str, action: str, text: str, expected_status: str) -> ActionPlan:
        current = self.state.get(department)
        if current.status != expected_status:
            raise CraftExecutionBlocked(
                f"{DEPARTMENT_NAMES[department]} 状态为 {current.label}，不执行 {action}"
            )
        block = self._locate(text)
        if block is None:
            raise CraftExecutionBlocked(f"未找到按钮文字: {text}")
        points = block.box
        center = (
            int(sum(p[0] for p in points) / len(points)),
            int(sum(p[1] for p in points) / len(points)),
        )
        plan = ActionPlan(department, action, text, center, self.dry_run)
        if not self.dry_run:
            self.clicker(*center)
        return plan

    def wait_for_any_status(self, timeout: float = 8.0) -> tuple[str, int | None]:
        deadline = time.monotonic() + max(0.1, timeout)
        last: tuple[str, int | None] = ("unknown", None)
        while True:
            last = self.detect_status()
            if last[0] != "unknown":
                return last
            if time.monotonic() >= deadline:
                return last
            time.sleep(0.5)

    def open_department(self, department: str) -> ActionPlan:
        frame = self.frame_provider()
        self._validate_department_title(department, frame)
        target = self._open_point(department, frame)
        plan = ActionPlan(department, "open", "部门物品卡", target, self.dry_run)
        if not self.dry_run:
            self.clicker(*target)
            status, _ = self.wait_for_any_status(timeout=8)
            if status == "unknown":
                raise CraftExecutionBlocked("点击物品卡后未识别到部门详情页")
        return plan

    def claim_ready(self, department: str, timeout: float = 10.0) -> ActionPlan:
        """四部门总览：点已完成物品卡 → 获得奖励 → 继续。

        这个路径不经过“部门细节页”，是当前实际 UI 的快捷领取方式。
        """
        frame = self.frame_provider()
        self._validate_department_title(department, frame)
        target = self._open_point(department, frame)
        plan = ActionPlan(department, "claim", "获得奖励", target, self.dry_run)
        if self.dry_run:
            return plan
        self.clicker(*target)
        reward = self._wait_for_text("获得奖励", timeout=timeout)
        if reward is None:
            raise CraftExecutionBlocked("点击物品卡后未出现“获得奖励”")
        continue_button = self._wait_for_text("继续", timeout=5)
        if continue_button is None:
            raise CraftExecutionBlocked("“获得奖励”弹窗中未找到“继续”")
        self.clicker(*self._center(continue_button))
        time.sleep(1.0)
        return plan

    def _bottom_action(self) -> OcrBlock | None:
        frame = self.frame_provider()
        height = frame.shape[0]
        candidates = []
        for block in self.ocr.read(frame):
            if not any(word in block.text for word in ("制造", "生产")):
                continue
            if "升级" in block.text:
                continue
            _x, cy = self._center(block)
            if cy >= height * 0.62:
                candidates.append((cy, block))
        return max(candidates, key=lambda item: item[0])[1] if candidates else None

    def _select_item(self, item: str) -> bool:
        """在部门详情页用 OCR 选中首页设置的目标物品。

        文字匹配失败时不强行点第一个物品，交给调用方记录/回退。
        """
        item = item.strip()
        if not item:
            return False
        block = self._locate(item)
        if block is None:
            block = self._wait_for_text(item, timeout=2.5)
        if block is None:
            return False
        self.clicker(*self._center(block))
        time.sleep(0.8)
        return True

    def start_department(self, department: str, timeout: float = 8.0, item: str = "") -> ActionPlan:
        """从总览物品卡进入空闲部门，优先选择目标物品，再补齐并生产。"""
        frame = self.frame_provider()
        self._validate_department_title(department, frame)
        target = self._open_point(department, frame)
        plan = ActionPlan(department, "start", "生产", target, self.dry_run)
        if self.dry_run:
            return plan
        self.clicker(*target)
        time.sleep(1.0)

        selected = self._select_item(item)
        if not selected and item:
            # 识别不到时保留现有回退逻辑，但把目标写进计划说明，便于日志定位。
            plan.text = f"未识别到目标物品「{item}」，使用默认图纸"

        if self._locate("请放入生产图纸") is not None:
            height, width = frame.shape[:2]
            self.clicker(int(width * 0.172), int(height * 0.208))
            time.sleep(1.0)

        if self._locate("一键补齐") is not None:
            supply = self._locate("一键补齐")
            if supply is not None:
                self.clicker(*self._center(supply))
                time.sleep(2.0)
                if self._locate("一键补齐清单") is not None:
                    height, width = self.frame_provider().shape[:2]
                    self.clicker(int(width * 0.500), int(height * 0.679))
                    time.sleep(2.0)

        button = self._bottom_action()
        if button is None:
            raise CraftExecutionBlocked("未找到底部“生产/制造”按钮")
        center = self._center(button)
        self.clicker(*center)
        time.sleep(2.0)
        return ActionPlan(department, "start", button.text, center, False)

    def return_to_overview(self) -> None:
        if self.dry_run:
            return
        if self.key_presser is not None:
            self.key_presser("esc")
            time.sleep(1.0)

    def collect(self, department: str) -> ActionPlan:
        return self._act(department, "collect", "领取", STATUS_COMPLETED)

    def start(self, department: str) -> ActionPlan:
        return self._act(department, "start", "开始制造", STATUS_IDLE)
