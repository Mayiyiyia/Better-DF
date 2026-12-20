"""OCR 规则层：按页面文字识别元素，不依赖固定坐标。

设计原则：
- 页面先由“关键文字组合”判定，动作只点当前页面上识别到的文字；
- 同一含义允许多个别名（OCR 漏字/换文案）；
- 文字找不到时等待/重试并保存截图，不做盲点；
- 只有“读取状态”的区域可以保留固定比例，点击位置来自 OCR 文字框。
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable, Sequence

# 同一动作的别名；顺序不影响匹配分数，只用于生成候选。
TEXTS = {
    "mode_card": ("烽火地带", "烽火地带模式"),
    "play": ("前往游玩", "前往", "开始游玩"),
    "top_stronghold": ("特勤处", "特勤"),
    "departments": ("技术中心", "工作台", "制药台", "防具台"),
    "reward": ("获得奖励", "获得奖励！", "获取成功", "收藏道具", "领取成功"),
    "continue": ("继续", "确认", "确定"),
    "start_game": ("开始游戏", "进入游戏"),
    "login": ("登录", "登录中"),
    "exit_game": ("退出游戏", "退出当前账号", "退出"),
    "confirm": ("确认", "确定", "是"),
    "loading": ("正在初始化", "正在预加载", "正在加载", "初始化中", "加载中", "正在启动"),
    "main_nav": ("仓库", "特战干员", "交易行", "改枪台"),
}


@dataclass(frozen=True)
class TextMatch:
    block: object
    text: str
    score: float
    center: tuple[int, int]


def plain(text: str) -> str:
    return "".join(str(text or "").split()).replace("：", ":")


def similarity(left: str, right: str) -> float:
    left, right = plain(left), plain(right)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def center(block) -> tuple[int, int]:
    points = block.box
    return (
        int(sum(p[0] for p in points) / len(points)),
        int(sum(p[1] for p in points) / len(points)),
    )


def _inside(cx: int, cy: int, shape, region) -> bool:
    if region is None:
        return True
    height, width = shape[:2]
    left, top, w, h = (float(value) for value in region)
    return (
        left * width <= cx <= (left + w) * width
        and top * height <= cy <= (top + h) * height
    )


def find_text(
    blocks: Sequence[object],
    targets: Iterable[str],
    *,
    shape=None,
    region=None,
    exclude: Iterable[str] = (),
    min_score: float = 0.68,
) -> TextMatch | None:
    """在 OCR 块里找最像 targets 的一个；只按文字和可选区域筛选。"""
    targets = tuple(plain(item) for item in targets if plain(item))
    excluded = tuple(plain(item) for item in exclude if plain(item))
    best: TextMatch | None = None
    for block in blocks:
        value = plain(getattr(block, "text", ""))
        if not value or any(item in value for item in excluded):
            continue
        cx, cy = center(block)
        if shape is not None and region is not None and not _inside(cx, cy, shape, region):
            continue
        score = 0.0
        for target in targets:
            if value == target:
                candidate = 1.0
            elif target in value:
                candidate = 0.94 if len(value) <= len(target) + 6 else 0.55
            elif value in target and len(value) >= max(2, len(target) - 2):
                candidate = 0.80
            else:
                candidate = similarity(value, target)
            if candidate > score:
                score = candidate
        if score < min_score:
            continue
        match = TextMatch(block, str(getattr(block, "text", "")), score, (cx, cy))
        if best is None or match.score > best.score:
            best = match
    return best


def blocks_in_region(blocks, shape, region) -> list[tuple[object, tuple[int, int]]]:
    """返回中心落在归一化区域内的 OCR 块；用于按文字找卡片。"""
    result = []
    for block in blocks:
        cx, cy = center(block)
        if _inside(cx, cy, shape, region):
            result.append((block, (cx, cy)))
    return result


def find_all(
    blocks: Sequence[object],
    targets: Iterable[str],
    *,
    shape=None,
    region=None,
    exclude: Iterable[str] = (),
    min_score: float = 0.68,
) -> list[TextMatch]:
    targets = tuple(plain(item) for item in targets if plain(item))
    excluded = tuple(plain(item) for item in exclude if plain(item))
    result: list[TextMatch] = []
    for block in blocks:
        value = plain(getattr(block, "text", ""))
        if not value or any(item in value for item in excluded):
            continue
        cx, cy = center(block)
        if shape is not None and region is not None and not _inside(cx, cy, shape, region):
            continue
        score = max(
            (
                1.0
                if value == target
                else 0.94
                if target in value and len(value) <= len(target) + 6
                else 0.55
                if target in value
                else 0.80
                if value in target and len(value) >= max(2, len(target) - 2)
                else similarity(value, target)
            )
            for target in targets
        )
        if score >= min_score:
            result.append(TextMatch(block, str(getattr(block, "text", "")), score, (cx, cy)))
    result.sort(key=lambda item: (-item.score, item.center[1], item.center[0]))
    return result


def top_stronghold(blocks, shape):
    """主页面顶部导航的“特勤处”；只认屏幕上方 10%。"""
    return find_text(
        blocks,
        TEXTS["top_stronghold"],
        shape=shape,
        region=(0.0, 0.0, 1.0, 0.10),
    )


def bottom_tab(blocks, shape):
    """副页面底部的“Tab 开始游戏 / 表情”。

    不能用单独的“Tab”：主页面底部也有“Tab 进入特勤处”。
    """
    return find_text(
        blocks,
        ("开始游戏", "表情"),
        shape=shape,
        region=(0.0, 0.85, 1.0, 0.15),
        min_score=0.75,
    )


def department(blocks, shape=None):
    return find_text(blocks, TEXTS["departments"], shape=shape, min_score=0.72)


def reward(blocks):
    """领取提示可能是“获得奖励”“收藏道具…获取成功”等长文本，按包含关系识别。"""
    for block in blocks:
        value = plain(getattr(block, "text", ""))
        if any(word in value for word in TEXTS["reward"]):
            return TextMatch(block, str(getattr(block, "text", "")), 0.95, center(block))
    return None


def page_state(blocks, shape) -> str:
    """按文字判断当前页面；返回 main/sub/mode/stronghold/reward/loading/unknown。

    顺序很重要：
    - 主页面先于副页面：主页面底部也有“Tab 进入特勤处”；
    - 副页面先于模式页：3D 副页面的世界聊天里可能出现“烽火地带”。
    """
    if department(blocks, shape) is not None:
        return "stronghold"
    if reward(blocks) is not None:
        return "reward"
    if top_stronghold(blocks, shape) is not None:
        return "main"
    nav = find_all(
        blocks,
        TEXTS["main_nav"],
        shape=shape,
        region=(0.0, 0.0, 1.0, 0.12),
        min_score=0.72,
    )
    if len({plain(item.text) for item in nav}) >= 2:
        return "main"
    if bottom_tab(blocks, shape) is not None:
        return "sub"
    # “前往游玩”固定在左下角，不能像“烽火地带”那样排除左侧；它不与聊天关键词冲突。
    play = find_text(
        blocks,
        ("前往游玩",),
        shape=shape,
        region=(0.0, 0.55, 1.0, 0.45),
        min_score=0.72,
    )
    mode_names = find_all(
        blocks,
        ("全面战场", "黑潮爆破", "红鼠窝竞技场"),
        shape=shape,
        region=(0.15, 0.65, 0.85, 0.35),
        min_score=0.72,
    )
    if play is not None or len({plain(item.text) for item in mode_names}) >= 2:
        return "mode"
    if find_text(blocks, TEXTS["loading"], min_score=0.72) is not None:
        return "loading"
    return "unknown"


def relative_top_stronghold(blocks, shape):
    """顶部“特勤处”OCR 失败时，用相邻导航文字推它的位置（交易行/部门 → 改枪台）。"""
    height, width = shape[:2]
    right = find_text(
        blocks, ("改枪台", "改枪"), shape=shape, region=(0.0, 0.0, 1.0, 0.12)
    )
    left = find_text(
        blocks,
        ("交易行", "交易", "部门"),
        shape=shape,
        region=(0.0, 0.0, 1.0, 0.12),
    )
    if left is None or right is None:
        return None
    if right.center[0] <= left.center[0]:
        return None
    x = (left.center[0] + right.center[0]) // 2
    y = (left.center[1] + right.center[1]) // 2
    if y > height * 0.12:
        return None
    return x, y
