"""页面身份证：只识别小区域，按当前页面优先检查，命中即停。

参考 ZZZ 一条龙（OneDragon）的 screen_info / id_mark：
- 每个页面只定义几个小区域和关键文字；
- 先用上一次/当前页面检查，再查相邻/其他页面；
- 同一帧的同一区域 OCR 只做一次。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ocr_rules import TEXTS, find_text

Region = tuple[float, float, float, float]


@dataclass(frozen=True)
class PageRule:
    name: str
    region: Region
    texts: tuple[str, ...]
    exclude_region: Region | None = None
    exclude_texts: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageMatch:
    page: str
    text: str
    center: tuple[int, int]
    score: float


class OffsetBlock:
    """裁剪区域 OCR 后，把坐标还原到整帧。"""

    __slots__ = ("text", "box")

    def __init__(self, text: str, box, offset: tuple[int, int]) -> None:
        self.text = text
        ox, oy = offset
        self.box = [(float(x) + ox, float(y) + oy) for x, y in box]


DEPARTMENTS = TEXTS["departments"]
MAIN_NAV = TEXTS["main_nav"]

PAGE_RULES: dict[str, PageRule] = {
    "reward": PageRule(
        "reward",
        (0.20, 0.10, 0.60, 0.22),
        ("获得奖励", "获取成功", "收藏道具", "领取成功"),
    ),
    "stronghold": PageRule(
        "stronghold",
        (0.03, 0.20, 0.36, 0.12),
        DEPARTMENTS,
    ),
    "mode": PageRule(
        "mode",
        (0.0, 0.62, 0.55, 0.38),
        ("前往游玩", "全面战场", "黑潮爆破", "红鼠窝竞技场"),
    ),
    "sub": PageRule(
        "sub",
        (0.22, 0.84, 0.56, 0.16),
        ("开始游戏", "表情"),
    ),
    "main": PageRule(
        "main",
        (0.0, 0.0, 1.0, 0.10),
        MAIN_NAV,
        # 制造总览也保留顶部导航，必须用“四部门名称”排除主页面。
        exclude_region=(0.03, 0.20, 0.36, 0.12),
        exclude_texts=DEPARTMENTS,
    ),
    "loading": PageRule(
        "loading",
        (0.20, 0.30, 0.60, 0.40),
        TEXTS["loading"],
    ),
}


class PageDetector:
    def __init__(self) -> None:
        self.current: str | None = None
        self.last: str | None = None
        self._cache: dict[tuple[int, int, Region], tuple[np.ndarray, list[OffsetBlock]]] = {}

    def _crop(self, frame: np.ndarray, region: Region) -> tuple[np.ndarray, int, int]:
        h, w = frame.shape[:2]
        left, top, rw, rh = region
        x1, y1 = int(left * w), int(top * h)
        x2, y2 = int((left + rw) * w), int((top + rh) * h)
        return frame[y1:y2, x1:x2], x1, y1

    def blocks(self, frame: np.ndarray, region: Region, engine) -> list[OffsetBlock]:
        key = (id(frame), id(engine), region)  # 换 OCR 引擎不复用旧结果
        cached = self._cache.get(key)
        if cached is not None and cached[0] is frame:
            return cached[1]
        crop, ox, oy = self._crop(frame, region)
        try:
            raw = list(engine.read(crop)) if crop.size else []
        except Exception:
            return []  # OCR 异常不缓存，下一帧可重试
        blocks = [OffsetBlock(block.text, block.box, (ox, oy)) for block in raw]
        # 只缓存最近几帧，避免持有过多大图。
        if len(self._cache) > 12:
            self._cache.clear()
        self._cache[key] = (frame, blocks)
        return blocks

    def _match_rule(self, rule: PageRule, frame: np.ndarray, engine) -> PageMatch | None:
        if rule.exclude_region is not None and rule.exclude_texts:
            excluded = self.blocks(frame, rule.exclude_region, engine)
            if find_text(excluded, rule.exclude_texts, min_score=0.70) is not None:
                return None
        blocks = self.blocks(frame, rule.region, engine)
        match = find_text(blocks, rule.texts, min_score=0.68)
        if match is None:
            return None
        return PageMatch(rule.name, match.text, match.center, match.score)

    def remember(self, page: str | None) -> None:
        if not page or page == "unknown" or page not in PAGE_RULES:
            return
        if self.current != page:
            self.last = self.current
        self.current = page

    def check_current(self, frame: np.ndarray, engine) -> PageMatch | None:
        """只检查当前页面身份证；失败返回 None，由调用方整屏兜底。"""
        if not self.current or self.current not in PAGE_RULES:
            return None
        return self._match_rule(PAGE_RULES[self.current], frame, engine)

