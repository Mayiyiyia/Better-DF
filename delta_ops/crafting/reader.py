"""P4 只读状态读取：截图 + OCR 四部门计时器，不点击游戏。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ..diagnostics.ocr import OcrEngine, create_ocr_engine
from ..scenario.loader import load_yaml_file
from ..vision import Region, ScreenCapture, VisionError
from ..windows import client_area
from .models import (
    DEPARTMENTS,
    CraftPlan,
    CraftState,
    extract_timer,
)
from .window import find_game_window

REGION_FILE = Path(__file__).resolve().parents[2] / "assets" / "regions" / "stronghold.yaml"


@dataclass
class ReadResult:
    state: CraftState
    frame: np.ndarray | None = None
    window_title: str = ""
    window_hwnd: int = 0
    notes: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_title": self.window_title,
            "window_hwnd": self.window_hwnd,
            "state": self.state.snapshot(),
            "notes": self.notes or [],
        }


def _pixel_rect(rect: list[float], width: int, height: int) -> tuple[int, int, int, int]:
    x = max(0, int(round(float(rect[0]) * width)))
    y = max(0, int(round(float(rect[1]) * height)))
    w = max(1, int(round(float(rect[2]) * width)))
    h = max(1, int(round(float(rect[3]) * height)))
    return x, y, min(width, x + w), min(height, y + h)


def _block_center(block: Any) -> tuple[float, float]:
    points = getattr(block, "box", [])
    if not points:
        return -1.0, -1.0
    return (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )


def read_status_from_frame(
    frame: np.ndarray,
    *,
    account_label: str = "账号 01",
    engine: OcrEngine | None = None,
    regions_path: Path | str = REGION_FILE,
) -> ReadResult:
    """只读四部门 timer 区域；没有计时器时保持 unknown。"""
    engine = engine or create_ocr_engine(True)
    if not engine.available:
        raise RuntimeError(engine.error or "OCR 不可用")
    regions = load_yaml_file(Path(regions_path)) or {}
    departments = regions.get("departments", {})
    state = CraftState.initial(CraftPlan.default(account_label))
    notes: list[str] = []
    # 小区域单独 OCR 会漏检；对整帧 OCR 一次，再按 timer 框位置归属到部门。
    frame_blocks = engine.read(frame)
    height, width = frame.shape[:2]
    for key in DEPARTMENTS:
        rect = departments.get(key, {}).get("timer")
        if not rect or len(rect) != 4:
            state.set_status(key, "unknown", error="缺少 timer 区域")
            notes.append(f"{key}: 缺少 timer 区域")
            continue
        left, top, right, bottom = _pixel_rect(rect, width, height)
        matched = []
        for block in frame_blocks:
            cx, cy = _block_center(block)
            if left - 12 <= cx <= right + 12 and top - 12 <= cy <= bottom + 12:
                matched.append(block)
        text = " ".join(block.text for block in matched).strip()
        seconds = extract_timer(text) if text else None
        if seconds is None:
            state.set_status(key, "unknown", error=f"OCR 文本: {text or '空'}")
            notes.append(f"{key}: 未识别到计时器")
            continue
        confidence = max((block.score for block in matched), default=0.0)
        state.set_status(key, "crafting", remaining_seconds=seconds, confidence=confidence)
        notes.append(f"{key}: {text}")
    return ReadResult(state=state, frame=frame, notes=notes)


def read_stronghold_status(
    window_query: str = "三角洲行动",
    *,
    account_label: str = "账号 01",
    engine: OcrEngine | None = None,
) -> ReadResult:
    """从游戏窗口只读截图并识别四部门计时器；找不到窗口时抛错。"""
    window = find_game_window(window_query)
    if window is None:
        raise RuntimeError(f"未找到游戏窗口（UnrealWindow）: {window_query}")
    area = client_area(window.hwnd)
    if area is None:
        raise RuntimeError("游戏窗口客户区无效（可能已最小化）")
    capture = ScreenCapture()
    try:
        result = capture.capture(Region(area.x, area.y, area.width, area.height))
    except VisionError as exc:
        raise RuntimeError(f"截图失败: {exc}") from exc
    finally:
        capture.close()
    read = read_status_from_frame(result.frame, account_label=account_label, engine=engine)
    read.window_title = window.title
    read.window_hwnd = window.hwnd
    return read
