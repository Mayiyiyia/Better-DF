"""DeltaForceSS 式特勤处制造流程。

流程取自 yi-zelin/DeltaForceSS（GPL-3.0）并做了三点改造：
- 坐标归一化到游戏客户区，不再依赖 1920x1080 绝对屏幕坐标；
- 用项目现有 RapidOCR 替代 Tesseract，用 difflib 做模糊匹配；
- 每个动作后补验证/超时/失败日志，不再“点完就假设成功”。

它只负责“已经在特勤处制造总览”之后的流程：
读四部门状态 → 收已完成 → 打开部门 → 滚动列表找物品 → 买材料 → 点生产 → 回总览验证。
登录、进游戏、进特勤处仍由 DesktopFlow 负责。
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover - 依赖检查会统一提示
    cv2 = None

from ..constants import CAPTURE_DIR, ROOT, SCAN_INTERVAL, TEMPLATE_DIR
from ..diagnostics.ocr import OcrBlock, OcrEngine, create_ocr_engine
from ..ocr_rules import blocks_in_region, find_text
from ..page_detector import OffsetBlock
from ..run_control import RunControl
from ..scenario.loader import load_yaml_file
from ..vision import Region, ScreenCapture, TemplateMatcher, save_frame
from ..windows import client_area, focus_window, is_foreground
from .errors import CraftExecutionBlocked
from .models import DEPARTMENT_NAMES, STATUS_COMPLETED, STATUS_CRAFTING, STATUS_IDLE, STATUS_LOCKED, STATUS_UNKNOWN
from .window import find_game_window

logger = logging.getLogger("delta_ops")

REGION_PROFILE = ROOT / "assets" / "regions" / "delta_ss.yaml"
ITEM_DB = ROOT / "assets" / "data" / "delta_items.yaml"

LOCKED_TEXTS = ("未解锁", "未开放", "等级不足", "需要解锁")
TIMER_RE = re.compile(r"(\d{1,2})\s*[:：]\s*(\d{2})(?:\s*[:：]\s*(\d{2}))?")


_ITEM_CACHE: dict | None = None


def load_item_names(department: str) -> list[str]:
    """给界面下拉补全用：该部门所有可制造物品名（去重保序）。"""
    global _ITEM_CACHE
    if _ITEM_CACHE is None:
        try:
            raw = load_yaml_file(ITEM_DB) or {}
            _ITEM_CACHE = raw.get("departments") or {}
        except Exception:
            _ITEM_CACHE = {}
    categories = _ITEM_CACHE.get(department) or {}
    names: list[str] = []
    for values in categories.values():
        for name in values or []:
            value = str(name).strip()
            if value and value not in names:
                names.append(value)
    return names


def _plain(text: str) -> str:
    return "".join(str(text).split())


def _similarity(a: str, b: str) -> float:
    """0-100 模糊相似度；不引入 rapidfuzz 额外依赖。"""
    from difflib import SequenceMatcher

    left = _plain(a)
    right = _plain(b)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio() * 100.0


def parse_timer(text: str) -> int | None:
    match = TIMER_RE.search(str(text or "").replace("：", ":"))
    if not match:
        return None
    first, second, third = match.group(1), match.group(2), match.group(3)
    try:
        if third is None:
            # 列表里的 "05:59" 常见于剩余时间；按 分:秒 处理。
            minutes, seconds = int(first), int(second)
            if seconds >= 60:
                return None
            return minutes * 60 + seconds
        hours, minutes, seconds = int(first), int(second), int(third)
        if minutes >= 60 or seconds >= 60:
            return None
        return hours * 3600 + minutes * 60 + seconds
    except ValueError:
        return None


@dataclass
class DepartmentRead:
    key: str
    status: str
    remaining: int | None = None
    free_text: str = ""
    timer_text: str = ""

    @property
    def name(self) -> str:
        return DEPARTMENT_NAMES.get(self.key, self.key)


@dataclass
class CraftResult:
    ok: bool
    remaining_seconds: int | None = None
    crafted: bool = True  # False = 本来就在制造/预演，没有新开工，不应扣队列
    # 报告埋点（阶段 2 通知）：做了什么、制造了什么、失败原因。
    action: str = ""  # started/claimed_and_started/already_crafting/skipped/failed
    item: str = ""
    error: str = ""


class DeltaCraftRunner:
    """CraftCycle 可用的 DeltaForceSS 流程运行器。"""

    DEFAULT_THRESHOLDS = {"tech": 70.0, "work": 82.0, "medical": 75.0, "armor": 75.0}

    def __init__(
        self,
        *,
        frame_provider: Callable[[], np.ndarray],
        ocr: OcrEngine,
        clicker: Callable[[int, int], None],
        mover: Callable[[int, int], None],
        wheel: Callable[[int], None],
        key_presser: Callable[[str], None],
        state=None,
        control: RunControl | None = None,
        dry_run: bool = True,
        region_profile: dict | None = None,
        item_db: dict | None = None,
        double_clicker: Callable[[int, int], None] | None = None,
    ) -> None:
        self.frame_provider = frame_provider
        self.ocr = ocr
        self.clicker = clicker
        self.double_clicker = double_clicker
        self.mover = mover
        self.wheel = wheel
        self.key_presser = key_presser
        self.state = state
        self.control = control or RunControl()
        self.dry_run = dry_run
        self.profile = region_profile if region_profile is not None else self._load_profile()
        self.items = item_db if item_db is not None else self._load_items()
        self.dashboard = self.profile.get("dashboard") or {}
        self.list_cfg = self.profile.get("list") or {}
        self._ocr_frame = None
        self._ocr_blocks = []
        self.matcher = TemplateMatcher(TEMPLATE_DIR)
        self._region_cache: dict[tuple[int, tuple], tuple[np.ndarray, list[OffsetBlock]]] = {}
        self._warned_missing_templates: set[str] = set()

    # ---------------------------------------------------------------- setup
    @classmethod
    def from_desktop(
        cls,
        state=None,
        *,
        window_query: str = "三角洲行动",
        control: RunControl | None = None,
        ocr: OcrEngine | None = None,
        dry_run: bool = False,
    ) -> "DeltaCraftRunner":
        from ..controller import Controller

        window = find_game_window(window_query)
        if window is None:
            raise CraftExecutionBlocked(f"未找到游戏窗口（UnrealWindow）: {window_query}")
        area = client_area(window.hwnd)
        if area is None:
            raise CraftExecutionBlocked("游戏窗口客户区无效")
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.25)
        capture = ScreenCapture(window.hwnd)
        engine = ocr or create_ocr_engine(True)
        if not engine.available:
            raise CraftExecutionBlocked(engine.error or "OCR 不可用")
        controller = Controller()

        def frame_provider() -> np.ndarray:
            return capture.capture(Region(area.x, area.y, area.width, area.height)).frame

        def clicker(x: int, y: int) -> None:
            if not is_foreground(window.hwnd):
                focus_window(window.hwnd, settle=0.25)
            if not is_foreground(window.hwnd):
                raise CraftExecutionBlocked("游戏窗口不在前台，拒绝点击")
            controller.click_at(area.x + x, area.y + y)

        def mover(x: int, y: int) -> None:
            controller.move_to(area.x + x, area.y + y, 0.15)

        runner = cls(
            frame_provider=frame_provider,
            ocr=engine,
            clicker=clicker,
            mover=mover,
            wheel=lambda notches: controller.scroll(-120 * max(1, int(notches))),
            key_presser=lambda key: controller.press(key),
            state=state,
            control=control,
            dry_run=dry_run,
            double_clicker=lambda x, y: controller.click_at(
                area.x + x, area.y + y, clicks=2, interval=0.12
            ),
        )
        runner.capture = capture  # type: ignore[attr-defined]
        return runner

    def close(self) -> None:
        capture = getattr(self, "capture", None)
        if capture is not None:
            capture.close()

    @staticmethod
    def _load_profile() -> dict:
        try:
            return load_yaml_file(REGION_PROFILE) or {}
        except Exception as exc:
            raise CraftExecutionBlocked(f"读取 DeltaForceSS 区域配置失败：{exc}") from exc

    @staticmethod
    def _load_items() -> dict:
        try:
            raw = load_yaml_file(ITEM_DB) or {}
            return raw.get("departments") or {}
        except Exception as exc:
            raise CraftExecutionBlocked(f"读取 DeltaForceSS 物品库失败：{exc}") from exc

    # ---------------------------------------------------------------- helpers
    def _wait(self, seconds: float) -> None:
        self.control.wait(seconds)

    def _wait_for(self, predicate, *, timeout: float = 6.0, tag: str = ""):
        """点完先快速检查，没出现再逐渐放慢；不是每次都白等 1 秒。"""
        started = time.monotonic()
        deadline = started + max(0.5, timeout)
        frame = self.frame_provider()
        while True:
            if predicate(frame):
                return True, frame
            now = time.monotonic()
            if now >= deadline:
                if tag:
                    logger.warning("%s 等待超时（%.1f 秒）", tag, timeout)
                return False, frame
            elapsed = now - started
            delay = 0.15 if elapsed < 1.5 else 0.35 if elapsed < 3.0 else SCAN_INTERVAL
            self._wait(delay)
            frame = self.frame_provider()

    @staticmethod
    def _norm(frame: np.ndarray, rect) -> tuple[int, int, int, int]:
        height, width = frame.shape[:2]
        left, top, w, h = (float(value) for value in rect)
        return (
            max(0, int(left * width)),
            max(0, int(top * height)),
            max(1, int(w * width)),
            max(1, int(h * height)),
        )

    def _crop(self, frame: np.ndarray, rect) -> np.ndarray:
        x, y, w, h = self._norm(frame, rect)
        return frame[y : y + h, x : x + w]

    def _double_click(self, location: tuple[int, int]) -> None:
        if self.dry_run:
            return
        if self.double_clicker is not None:
            self.double_clicker(*location)
        else:
            self.clicker(*location)
            self._wait(0.12)
            self.clicker(*location)

    def _failure(self, tag: str, frame: np.ndarray | None = None) -> None:
        """失败时保存截图并记录最后 OCR，方便直接定位画面。"""
        frame = self.frame_provider() if frame is None else frame
        path = ""
        try:
            CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
            path = str(CAPTURE_DIR / f"{tag}_{int(time.time())}.png")
            save_frame(frame, Path(path))
        except Exception:
            path = ""
        texts = " | ".join(self._texts(frame)[:15])
        logger.warning("失败截图：%s；最后 OCR：%s", path or "(保存失败)", texts or "(无文字)")

    def _has_text(self, needle: str) -> bool:
        return any(needle in block.text for block in self._blocks(self.frame_provider()))

    def _region_blocks(self, frame: np.ndarray, rect) -> list[OffsetBlock]:
        """只 OCR 指定区域，并把坐标还原到整帧。"""
        key = (id(frame), tuple(float(v) for v in rect))
        cached = self._region_cache.get(key)
        if cached is not None and cached[0] is frame:
            return cached[1]
        x, y, w, h = self._norm(frame, rect)
        crop = frame[y : y + h, x : x + w]
        try:
            raw = list(self.ocr.read(crop)) if crop.size else []
        except Exception:
            raw = []
        blocks = [OffsetBlock(block.text, block.box, (x, y)) for block in raw]
        if len(self._region_cache) > 10:
            self._region_cache.clear()
        self._region_cache[key] = (frame, blocks)
        return blocks

    def _bottom_blocks(self, frame: np.ndarray) -> list[OffsetBlock]:
        return self._region_blocks(frame, (0.50, 0.66, 0.50, 0.34))

    def _modal_blocks(self, frame: np.ndarray) -> list[OffsetBlock]:
        return self._region_blocks(frame, (0.15, 0.08, 0.70, 0.72))

    def _reward_blocks(self, frame: np.ndarray) -> list[OffsetBlock]:
        return self._region_blocks(frame, (0.15, 0.08, 0.70, 0.30))

    def _dashboard_blocks(self, frame: np.ndarray) -> list[OffsetBlock]:
        # 预演/测试的 OCR 返回整帧坐标，不裁剪；真实运行只识别左侧。
        if self.dry_run:
            return self._blocks(frame)
        # 四部门名称/空闲/计时都在左侧；右侧仓库/图标不需要 OCR。
        return self._region_blocks(frame, (0.0, 0.15, 0.45, 0.72))

    def _blocks(self, image: np.ndarray) -> list[OcrBlock]:
        # 同一帧在按钮查找、状态判断里可能被调用多次；复用一次 OCR 结果。
        if image is self._ocr_frame:
            return self._ocr_blocks
        try:
            blocks = list(self.ocr.read(image))
        except Exception:
            blocks = []
        self._ocr_frame = image
        self._ocr_blocks = blocks
        return blocks

    def _texts(self, image: np.ndarray) -> list[str]:
        return [block.text for block in self._blocks(image)]

    @staticmethod
    def _center(block: OcrBlock) -> tuple[int, int]:
        points = block.box
        return (
            int(sum(p[0] for p in points) / len(points)),
            int(sum(p[1] for p in points) / len(points)),
        )

    def _texts_in(self, blocks: list[OcrBlock], image_shape, rect) -> list[str]:
        height, width = image_shape[:2]
        left, top, w, h = (float(value) for value in rect)
        x1, y1 = int(left * width), int(top * height)
        x2, y2 = x1 + int(w * width), y1 + int(h * height)
        values = []
        for block in blocks:
            cx, cy = self._center(block)
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                values.append(block.text)
        return values

    # ---------------------------------------------------------------- dashboard
    def read_department(
        self, frame: np.ndarray, key: str, blocks: list[OcrBlock] | None = None
    ) -> DepartmentRead:
        coords = self.dashboard.get(key) or {}
        free_rect = coords.get("free")
        timer_rect = coords.get("timer")
        if not free_rect or not timer_rect:
            return DepartmentRead(key, STATUS_UNKNOWN)
        blocks = self._dashboard_blocks(frame) if blocks is None else blocks
        free_text = " ".join(self._texts_in(blocks, frame.shape, free_rect))
        timer_text = " ".join(self._texts_in(blocks, frame.shape, timer_rect))
        combined = _plain(free_text + timer_text)
        if any(word in combined for word in LOCKED_TEXTS):
            return DepartmentRead(key, STATUS_LOCKED, free_text=free_text, timer_text=timer_text)
        if "空闲" in combined or _similarity(free_text, "空闲中") >= 55:
            return DepartmentRead(key, STATUS_IDLE, free_text=free_text, timer_text=timer_text)
        remaining = parse_timer(timer_text)
        if remaining is not None:
            if remaining == 0:
                # 00:00:00 可能是刚跳秒：等 1 秒再读一次，仍是 0/空白才判待领取。
                self._wait(1.0)
                fresh = self.frame_provider()
                fresh_blocks = self._blocks(fresh)
                fresh_timer = " ".join(self._texts_in(fresh_blocks, fresh.shape, timer_rect))
                fresh_remaining = parse_timer(fresh_timer)
                if fresh_remaining is None or fresh_remaining == 0:
                    return DepartmentRead(
                        key, STATUS_COMPLETED, 0, free_text, fresh_timer
                    )
                return DepartmentRead(
                    key, STATUS_CRAFTING, fresh_remaining, free_text, fresh_timer
                )
            # 非 0000：按正常全局操作间隔继续，不额外等待。
            return DepartmentRead(key, STATUS_CRAFTING, remaining, free_text, timer_text)
        # 计时区空白/不可解析 = 已完成（与 DeltaForceSS 的判定一致）。
        return DepartmentRead(key, STATUS_COMPLETED, None, free_text, timer_text)

    def read_dashboard(
        self, frame: np.ndarray | None = None, blocks: list[OcrBlock] | None = None
    ) -> dict[str, DepartmentRead]:
        frame = self.frame_provider() if frame is None else frame
        blocks = self._dashboard_blocks(frame) if blocks is None else blocks
        return {key: self.read_department(frame, key, blocks) for key in DEPARTMENT_NAMES}

    def is_dashboard(
        self, frame: np.ndarray | None = None, blocks: list[OcrBlock] | None = None
    ) -> bool:
        frame = self.frame_provider() if frame is None else frame
        rect = (self.profile.get("marker") or {}).get("tech_title")
        if not rect:
            return False
        blocks = self._dashboard_blocks(frame) if blocks is None else blocks
        texts = self._texts_in(blocks, frame.shape, rect)
        text = " ".join(texts)
        return "技术中心" in text or _similarity(text, "技术中心") >= 55

    def scan_overview(self) -> dict[str, tuple[str, int | None]]:
        frame = self.frame_provider()
        blocks = self._dashboard_blocks(frame)
        if not self.is_dashboard(frame, blocks):
            return {key: (STATUS_UNKNOWN, None) for key in DEPARTMENT_NAMES}
        return {
            key: (read.status, read.remaining)
            for key, read in self.read_dashboard(frame, blocks).items()
        }

    def detect_status(self) -> tuple[str, int | None]:
        frame = self.frame_provider()
        texts = " ".join(self._texts(frame))
        remaining = parse_timer(texts)
        if remaining is not None:
            if remaining == 0:
                self._wait(1.0)
                fresh = " ".join(self._texts(self.frame_provider()))
                fresh_remaining = parse_timer(fresh)
                if fresh_remaining is None or fresh_remaining == 0:
                    return STATUS_COMPLETED, 0
                return STATUS_CRAFTING, fresh_remaining
            return STATUS_CRAFTING, remaining
        if "领取" in texts or "获得奖励" in texts:
            return STATUS_COMPLETED, None
        if "空闲" in texts:
            return STATUS_IDLE, None
        return STATUS_UNKNOWN, None


    # ---------------------------------------------------------------- list

    def _list_cells(self) -> list[tuple[np.ndarray, int]]:
        if cv2 is None:
            raise CraftExecutionBlocked("缺少 opencv-python")
        frame = self.frame_provider()
        rect = [self.list_cfg.get("point", [0, 0])[0], self.list_cfg.get("point", [0, 0])[1],
                self.list_cfg.get("size", [0, 0])[0], self.list_cfg.get("size", [0, 0])[1]]
        crop = self._crop(frame, rect)
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 10, 40)
        height, width = gray.shape[:2]
        min_length = max(10, int(width * 0.8))
        lines = cv2.HoughLinesP(
            edges, 1, np.pi / 180, threshold=100, minLineLength=min_length, maxLineGap=50
        )
        if lines is None:
            raise CraftExecutionBlocked("列表没有找到横向分隔线")
        horizontal = []
        for line in lines:
            x1, y1, x2, y2 = line.reshape(-1)[:4]
            if abs(int(y2) - int(y1)) < 5:
                horizontal.append(int(y1))
        if not horizontal:
            raise CraftExecutionBlocked("列表没有找到横向分隔线")
        item_size = self.list_cfg.get("item_size") or [0.19, 0.08]
        min_area = int(item_size[0] * width * item_size[1] * height * 0.8)
        horizontal = sorted(set(horizontal) | {height})
        cells = []
        prev = 0
        for y in horizontal:
            if y > prev:
                cell = gray[prev:y, 0:width]
                if cell.size > min_area:
                    cells.append((cell, prev + (y - prev) // 2))
                prev = y
        if not cells:
            raise CraftExecutionBlocked("列表没有切出物品行")
        return cells

    def _item_categories(self, department: str) -> dict[str, list[str]]:
        value = self.items.get(department) or {}
        return {str(key): [str(item) for item in (items or [])] for key, items in value.items()}

    def find_category(self, department: str, item: str) -> tuple[str, list[str]] | None:
        target = _plain(item)
        if not target:
            return None
        categories = self._item_categories(department)
        for category, names in categories.items():
            for name in names:
                if _plain(name) == target:
                    return category, names
        # 用户输入可能少空格/用全角符号；找最接近的物品名。
        best: tuple[str, list[str]] | None = None
        best_score = 0.0
        for category, names in categories.items():
            for name in names:
                score = _similarity(name, target)
                if score > best_score:
                    best, best_score = (category, names), score
        if best is not None and best_score >= 85.0:
            logger.info("%s 物品「%s」按模糊匹配归到 %s（%.1f）", department, item, best[0], best_score)
            return best
        return None

    def _match_name(self, text: str, reference: list[str]) -> tuple[str | None, float]:
        best, score = None, 0.0
        for name in reference:
            value = _similarity(text, name)
            if value > score:
                best, score = name, value
        return best, score

    def find_item_in_list(self, department: str, category: str, target: str) -> tuple[int, int] | None:
        reference = self._item_categories(department).get(category) or []
        target_plain = _plain(target)
        threshold = self.DEFAULT_THRESHOLDS.get(department, 75.0)
        list_point = self.list_cfg.get("point") or [0, 0]
        list_size = self.list_cfg.get("size") or [0, 0]
        black_spot = self.list_cfg.get("black_spot") or [0.05, 0.5]
        frame = self.frame_provider()
        h, w = frame.shape[:2]
        click_x = int((list_point[0] + list_size[0] / 2) * w)
        y_offset = int(list_point[1] * h)
        last_top = ""
        for _page in range(int(self.list_cfg.get("max_pages") or 100)):
            self.control.checkpoint()
            cells = self._list_cells()
            rows: list[tuple[str, int]] = []
            for cell, center_y in cells:
                text = " ".join(self._texts(cell)).strip()
                if text:
                    rows.append((text, center_y))
            if not rows:
                self._scroll_list(black_spot)
                continue
            top_item = rows[0][0]
            if last_top and _similarity(last_top, top_item) >= threshold:
                logger.info("%s 列表已到底，未找到「%s」", DEPARTMENT_NAMES.get(department), target)
                return None
            last_top = top_item
            for text, center_y in rows:
                match, score = self._match_name(text, reference)
                if not match:
                    continue
                logger.debug("%s 列表 OCR=%r 匹配=%r %.1f", department, text, match, score)
                if _similarity(match, target) >= 90.0 and score >= threshold:
                    return click_x, y_offset + center_y
            self._scroll_list(black_spot)
        return None

    def first_list_item(self) -> tuple[int, int] | None:
        """顶置物品：列表第一个有文字的物品行。"""
        list_point = self.list_cfg.get("point") or [0, 0]
        list_size = self.list_cfg.get("size") or [0, 0]
        frame = self.frame_provider()
        h, w = frame.shape[:2]
        click_x = int((list_point[0] + list_size[0] / 2) * w)
        y_offset = int(list_point[1] * h)
        for cell, center_y in self._list_cells():
            if " ".join(self._texts(cell)).strip():
                return click_x, y_offset + center_y
        return None

    def _scroll_list(self, black_spot) -> None:
        if self.dry_run:
            return
        frame = self.frame_provider()
        h, w = frame.shape[:2]
        self.mover(int(black_spot[0] * w), int(black_spot[1] * h))
        for _ in range(int(self.list_cfg.get("scroll_notches") or 4)):
            self.wheel(1)
            self._wait(0.1)
        self._wait(1.0)

    # ---------------------------------------------------------------- supply/craft
    def _find_bottom_button(
        self, frame: np.ndarray, words: tuple[str, ...], exclude: tuple[str, ...] = ()
    ) -> OcrBlock | None:
        """在右下角找“一键补齐/生产”按钮，避免误点左上/列表里的说明文字。"""
        height, width = frame.shape[:2]
        # 有按钮模板时模板优先（约 20ms）；缺模板/未命中自动回退区域 OCR。
        if any("补齐" in word for word in words):
            template_name = "craft/supply.png"
            template_text = "一键补齐"
        elif any(("生产" in word or "制造" in word) for word in words):
            template_name = "craft/produce.png"
            template_text = "生产"
        else:
            template_name = ""
            template_text = ""
        if template_name and not (TEMPLATE_DIR / template_name).exists():
            if template_name not in self._warned_missing_templates:
                self._warned_missing_templates.add(template_name)
                logger.warning(
                    "按钮模板缺失：%s，改用右下区域 OCR 找「%s」（较慢）；"
                    "请提供含该按钮的 1920x1080 截图以补模板",
                    template_name, template_text,
                )
        if template_name and (TEMPLATE_DIR / template_name).exists():
            try:
                match = self.matcher.match(
                    frame,
                    template_name,
                    threshold=0.78,
                    scales=(0.9, 1.0, 1.1),
                    region=Region(
                        int(width * 0.50), int(height * 0.66),
                        int(width * 0.50), int(height * 0.34),
                    ),
                )
            except Exception:
                match = None
            if match is not None:
                logger.debug(
                    "按钮模板命中：%s 得分=%.3f 阈值=0.78", template_name, match.score
                )
                x, y = int(match.center[0]), int(match.center[1])
                box = [(x - 2, y - 2), (x + 2, y - 2), (x + 2, y + 2), (x - 2, y + 2)]
                return OffsetBlock(template_text, box, (0, 0))  # type: ignore[return-value]
        candidates: list[tuple[int, int, OcrBlock]] = []
        for block in self._bottom_blocks(frame):
            value = _plain(block.text)
            if any(word in value for word in exclude):
                continue
            if not any(word in value for word in words):
                continue
            cx, cy = self._center(block)
            if cx < width * 0.55 or cy < height * 0.70:
                continue
            candidates.append((cy, cx, block))
        if not candidates:
            return None
        return max(candidates, key=lambda item: (item[0], item[1]))[2]

    def _click_block(self, block: OcrBlock) -> None:
        if self.dry_run:
            return
        cx, cy = self._center(block)
        self.clicker(cx, cy)

    def _modal_total_block(self, frame: np.ndarray):
        """弹窗底部纯数字总价按钮（排除材料行）。"""
        height, width = frame.shape[:2]
        candidates = []
        for block in self._modal_blocks(frame):
            value = _plain(block.text)
            if not re.fullmatch(r"[0-9,，]+", value):
                continue
            cx, cy = self._center(block)
            if cy < height * 0.58 or cy > height * 0.84:
                continue
            if not (width * 0.30 <= cx <= width * 0.70):
                continue
            distance = abs(cx - width * 0.5) + abs(cy - height * 0.70)
            candidates.append((distance, block))
        return min(candidates, key=lambda item: item[0])[1] if candidates else None

    @staticmethod
    def _security_popup_in(text: str) -> bool:
        """安全验证弹窗（扫码/限制交易）：必须停报等人工，绝不继续点购买/生产。"""
        return any(
            word in text
            for word in ("安全提示", "安全验证", "扫码", "暂时限制", "账号观察")
        )

    def _confirm_supply(self) -> bool:
        """点“一键补齐”后确认清单；处理“价格变动提醒”二次确认。"""
        if self.dry_run:
            return True
        found = False
        for attempt in range(10):
            frame = self.frame_provider()
            blocks = self._modal_blocks(frame)
            text = " ".join(_plain(block.text) for block in blocks)
            if "一键补齐清单" in text or "价格变动提醒" in text:
                found = True
                break
            self._wait(0.15 if attempt < 4 else 0.4)
        if not found:
            logger.warning("点击一键补齐后没有出现“一键补齐清单”")
            self._failure("supply_modal_missing")
            return False

        price_confirms = 0
        total_clicked = False
        for attempt in range(12):
            frame = self.frame_provider()
            blocks = self._modal_blocks(frame)
            text = " ".join(_plain(block.text) for block in blocks)
            if self._security_popup_in(text):
                logger.error("检测到安全验证弹窗，已停止购买确认，请手动完成验证后重跑")
                self._failure("security_popup", frame)
                return False
            if "价格变动提醒" in text:
                price_confirms += 1
                if price_confirms > 2:
                    logger.warning("价格变动提醒已确认 2 次仍未关闭，停止重复点击购买")
                    self._failure("price_change_stuck", frame)
                    return False
                target = self._modal_total_block(frame)
                if target is None:
                    logger.warning("价格变动提醒：未识别到底部确认按钮")
                    self._failure("price_change_confirm_missing", frame)
                    return False
                logger.info("价格变动提醒：价格有变动，再次确认「%s」", target.text.strip())
                self._click_block(target)
                self._wait(0.8)
                continue
            if "一键补齐清单" in text:
                if not total_clicked:
                    total_clicked = True
                    target = self._modal_total_block(frame)
                    if target is None:
                        logger.warning("一键补齐清单：OCR 未识别到底部总价按钮，跳过该部门")
                        self._failure("supply_total_missing", frame)
                        return False
                    logger.info("一键补齐清单：总价「%s」，已点击购买", target.text.strip())
                    self._click_block(target)
                self._wait(0.5)
                continue
            logger.info("材料已补齐")
            return True
        logger.warning("一键补齐/价格确认仍未关闭，可能材料缺货或余额不足")
        self._failure("supply_still_open")
        return False

    def _ensure_materials(self, name: str, frame: np.ndarray) -> bool:
        """材料不足时只走游戏内“一键补齐”；没有该按钮说明材料已齐。"""
        supply = self._find_bottom_button(
            frame, ("一键补齐", "键补齐", "补齐")
        )
        if supply is None:
            return True
        logger.info("%s 材料不足，点击“一键补齐”", name)
        self._click_block(supply)
        self._wait(SCAN_INTERVAL)
        if not self._confirm_supply():
            return False
        self._wait(1.0)
        return True

    def craft_selected(
        self, department: str, location: tuple[int, int] | None = None
    ) -> bool:
        """点击列表物品后的材料/生产流程；返回是否成功启动。"""
        self._wait(1.0)
        # 视频里单击物品后“请放入生产图纸”可能还在：补一次双击再继续。
        if location is not None and self._has_text("请放入生产图纸"):
            logger.info("%s 单击未放入图纸，改为双击物品行", DEPARTMENT_NAMES.get(department))
            self._double_click(location)
            self._wait(1.2)
            if self._has_text("请放入生产图纸"):
                logger.warning("%s 双击后仍未放入图纸", DEPARTMENT_NAMES.get(department))
                return False
        if self.dry_run:
            return True
        name = DEPARTMENT_NAMES.get(department, department)
        frame = self.frame_provider()
        if not self._ensure_materials(name, frame):
            self.key_presser("esc")
            self._wait(1.0)
            return False
        produce = None
        still_supply = False
        for _ in range(6):
            frame = self.frame_provider()
            if self._security_popup_in(" ".join(self._texts(frame))):
                logger.error("%s 检测到安全验证弹窗，已停止生产流程，请手动验证后重跑", name)
                self._failure("security_popup", frame)
                self.key_presser("esc")
                self._wait(1.0)
                return False
            produce = self._find_bottom_button(
                frame,
                ("生产", "制造"),
                ("一键补齐", "中止", "制造中", "升级", "图纸", "剩余"),
            )
            if produce is not None:
                break
            still_supply = self._find_bottom_button(frame, ("一键补齐", "键补齐", "补齐")) is not None
            if not still_supply:
                break
            self._wait(1.0)
        if produce is not None:
            logger.info("%s 点击「%s」", name, produce.text.strip())
            self._click_block(produce)
        elif still_supply:
            logger.warning("%s 一键补齐后仍未出现生产按钮，跳过", name)
            self._failure("produce_missing_after_supply")
            self.key_presser("esc")
            self._wait(1.0)
            return False
        else:
            logger.warning("%s OCR 未识别到“生产”按钮，跳过该部门", name)
            self._failure("produce_missing")
            self.key_presser("esc")
            self._wait(1.0)
            return False
        ok, frame = self._wait_for(
            lambda frame: any(
                marker in " ".join(self._texts(frame))
                for marker in ("中止", "剩余时间")
            )
            or self.is_dashboard(frame),
            timeout=10.0,
            tag=f"{name} 生产开始",
        )
        if not ok:
            logger.warning("%s 点击生产后未验证到制造中/总览，停报不盲 Esc", name)
            self._failure("produce_unverified", frame)
            return False
        if not self.is_dashboard(frame):
            logger.info("%s 生产已验证，按 Esc 回总览", name)
            self.key_presser("esc")
            self._wait(SCAN_INTERVAL)
        return True

    # ---------------------------------------------------------------- department
    def _is_department_page(self, frame: np.ndarray | None = None) -> bool:
        frame = self.frame_provider() if frame is None else frame
        texts = " ".join(self._texts(frame))
        return any(
            marker in texts
            for marker in ("已解锁", "一键补齐", "放入生产图纸", "剩余时间")
        )

    def _department_item_block(self, blocks, shape, name_match):
        """部门标题下方、说明上方的物品名文字；点击它进入/领取该部门卡片。"""
        height, width = shape[:2]
        nx, ny = name_match.center
        candidates = []
        for block in blocks:
            cx, cy = self._center(block)
            if abs(cx - nx) > width * 0.13:
                continue
            if not (ny + height * 0.03 <= cy <= ny + height * 0.17):
                continue
            value = _plain(block.text)
            if not value or value.startswith("Lv") or "空闲" in value:
                continue
            if re.search(r"\d{1,2}[:：]\d{2}", value):
                continue
            candidates.append((cy, -len(value), block))
        if not candidates:
            return None
        return min(candidates, key=lambda item: (item[0], item[1]))[2]

    def _click_marked_card(self, key: str, blocks, frame, name: str) -> bool:
        """点部门卡片里的 OCR 文字（不用固定坐标）。"""
        coords = self.dashboard.get(key) or {}
        candidates = []
        for rect in (coords.get("free"), coords.get("timer")):
            if not rect:
                continue
            for block, (cx, cy) in blocks_in_region(blocks, frame.shape, rect):
                value = _plain(block.text)
                if "空闲" not in value and value != "+":
                    continue  # 只点“空闲中/+”，不点卡片里任意文字
                candidates.append((cy, cx, block))
        if not candidates:
            return False
        _cy, _cx, block = max(candidates, key=lambda item: (item[0], item[1]))
        logger.info("点击卡片文字「%s」进入 %s", block.text, name)
        self.clicker(*self._center(block))
        return True

    def _open_department(
        self, key: str, *, expect_page: bool = True, idle: bool = False
    ) -> None:
        """空闲部门点“空闲中/+”，待领取点物品名；部门标题只用于识别，不点击。"""
        if self.dry_run:
            return
        frame = self.frame_provider()
        blocks = self._dashboard_blocks(frame)
        name = DEPARTMENT_NAMES.get(key, key)
        if idle:
            if not self._click_marked_card(key, blocks, frame, name):
                self._failure("idle_entry_missing", frame)
                raise CraftExecutionBlocked(f"OCR 未定位空闲入口：{name}")
            if expect_page:
                ok, _frame = self._wait_for(
                    self._is_department_page, timeout=5.0, tag=f"{name} 部门详情"
                )
                if not ok:
                    raise CraftExecutionBlocked(f"进入部门失败：{name}")
            else:
                self._wait(SCAN_INTERVAL)
            return
        match = find_text(blocks, (name,), shape=frame.shape, min_score=0.68)
        item = self._department_item_block(blocks, frame.shape, match) if match else None
        if item is None:
            self._failure("department_item_missing", frame)
            raise CraftExecutionBlocked(f"OCR 未定位部门物品：{name}")
        cx, cy = self._center(item)
        logger.info("点击部门「%s」的物品文字「%s」(%d,%d)", name, item.text, cx, cy)
        self.clicker(cx, cy)
        if not expect_page:
            self._wait(SCAN_INTERVAL)
            return
        ok, _frame = self._wait_for(
            self._is_department_page, timeout=5.0, tag=f"{name} 部门详情"
        )
        if not ok:
            raise CraftExecutionBlocked(f"进入部门失败：{name}")

    def collect(self, key: str) -> None:
        if self.dry_run:
            return
        name = DEPARTMENT_NAMES.get(key, key)
        self._open_department(key, expect_page=False, idle=False)
        reward_text = ""
        for attempt in range(10):
            frame = self.frame_provider()
            blocks = self._reward_blocks(frame)
            for block in blocks:
                value = _plain(block.text)
                if any(word in value for word in ("获得奖励", "获取成功", "收藏道具", "领取成功")):
                    reward_text = block.text
                    break
            if reward_text:
                break
            self._wait(0.15 if attempt < 4 else 0.4)
        if reward_text:
            logger.info("%s 出现领取提示「%s」，按空格继续（只按一次）", name, reward_text)
            self.key_presser("space")
        elif self.is_dashboard():
            logger.info("%s 未出现领取提示且已在总览，跳过空格（不盲按）", name)
            return
        else:
            logger.warning("%s 未识别到领取提示且不在总览，按一次空格尝试继续并验证", name)
            self.key_presser("space")
        self._wait(1.0)

    def start_department(self, department: str, item: str = "") -> CraftResult:
        """在总览上处理一个部门：已完成先收，再按物品制造。"""
        frame = self.frame_provider()
        blocks = self._dashboard_blocks(frame)
        if not self.is_dashboard(frame, blocks):
            raise CraftExecutionBlocked("当前不在特勤处制造总览")
        read = self.read_department(frame, department, blocks)
        logger.info(
            "%s 状态：%s%s",
            read.name,
            read.status,
            f"（{read.remaining}s）" if read.remaining else "",
        )
        if read.status == STATUS_LOCKED:
            return CraftResult(False, action="skipped", item=item, error="部门未解锁")
        if read.status == STATUS_CRAFTING:
            return CraftResult(
                True, read.remaining, crafted=False, action="already_crafting", item=item
            )
        if self.dry_run:
            matched = self.find_category(department, item) if item else None
            logger.info(
                "预演：%s 状态 %s，物品「%s」分类=%s",
                read.name,
                read.status,
                item or "(空)",
                matched[0] if matched else "未匹配",
            )
            return CraftResult(True, crafted=False, action="skipped", item=item, error="预演模式")
        claimed = False
        if read.status == STATUS_COMPLETED:
            self.collect(department)
            claimed = True
            self._wait(1.0)
            # 收奖后确保回到总览，再决定是否重新制造。
            frame = self.frame_provider()
            if not self.is_dashboard(frame):
                self.key_presser("esc")
                self._wait(1.0)
        # 收完/空闲：重新确认是空闲，再打开部门列表。
        frame = self.frame_provider()
        blocks = self._dashboard_blocks(frame)
        read = self.read_department(frame, department, blocks)
        if read.status == STATUS_CRAFTING:
            return CraftResult(
                True,
                read.remaining,
                crafted=False,
                action="claimed" if claimed else "already_crafting",
                item=item,
            )
        if read.status == STATUS_COMPLETED:
            logger.warning("%s 领取后仍显示待领取，跳过本次制造", read.name)
            return CraftResult(
                False, crafted=False, action="failed", item=item, error="领取后仍显示待领取"
            )
        if read.status in (STATUS_LOCKED, STATUS_UNKNOWN):
            logger.warning("%s 领取后状态为 %s，跳过", read.name, read.status)
            return CraftResult(
                False,
                crafted=False,
                action="skipped",
                item=item,
                error=f"领取后状态为 {read.status}",
            )
        try:
            self._open_department(department, idle=True)
        except CraftExecutionBlocked as exc:
            logger.warning("%s 进入部门失败：%s", read.name, exc)
            return CraftResult(
                False, crafted=False, action="failed", item=item, error=f"进入部门失败：{exc}"
            )
        if not self._is_department_page():
            logger.warning("%s 点击后未识别到部门详情页，跳过", read.name)
            self.key_presser("esc")
            self._wait(1.0)
            return CraftResult(
                False, crafted=False, action="failed", item=item, error="未识别到部门详情页"
            )
        if not item.strip():
            location = self.first_list_item()
            if location is None:
                self.key_presser("esc")
                self._wait(1.0)
                return CraftResult(False, action="failed", item=item, error="未找到可制造物品")
            if not self.dry_run:
                self.clicker(*location)
            if not self.craft_selected(department, location):
                return CraftResult(False, action="failed", item=item, error="生产未确认")
        else:
            category = self.find_category(department, item)
            if category is None:
                # 没有物品库匹配项：不盲点列表，返回失败让上层记录。
                logger.warning("%s 物品「%s」不在 DeltaForceSS 物品库，跳过", read.name, item)
                self.key_presser("esc")
                self._wait(1.0)
                return CraftResult(
                    False, action="failed", item=item, error="物品不在物品库"
                )
            location = self.find_item_in_list(department, category[0], item)
            if location is None:
                self.key_presser("esc")
                self._wait(1.0)
                return CraftResult(
                    False, action="failed", item=item, error="列表中未找到目标物品"
                )
            if not self.dry_run:
                self.clicker(*location)
            if not self.craft_selected(department, location):
                return CraftResult(False, action="failed", item=item, error="生产未确认")
        # 回总览并验证倒计时。
        frame = self.frame_provider()
        if not self.is_dashboard(frame):
            self.key_presser("esc")
            self._wait(1.0)
            frame = self.frame_provider()
        for attempt in range(10):
            read = self.read_department(frame, department, self._dashboard_blocks(frame))
            if read.status == STATUS_CRAFTING and read.remaining:
                logger.info("%s 已开始制造，剩余 %s 秒", read.name, read.remaining)
                return CraftResult(
                    True,
                    read.remaining,
                    action="claimed_and_started" if claimed else "started",
                    item=item,
                )
            self._wait(0.2 if attempt < 4 else 0.5)
            frame = self.frame_provider()
        logger.warning("%s 点击生产后未读到倒计时", read.name)
        self._failure("production_timer_missing")
        return CraftResult(
            False, action="failed", item=item, error="点击生产后未读到倒计时"
        )

    def return_to_overview(self) -> None:
        if self.dry_run or self.is_dashboard():
            return
        self.key_presser("esc")
        self._wait(1.0)
