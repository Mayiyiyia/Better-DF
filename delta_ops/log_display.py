"""日志页显示层清洗：人话化、级别中文、连续去重。

只影响界面显示；文件日志格式与 AutoMAS 标记保持原样。
纯逻辑无 Qt 依赖，便于单元测试。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LEVEL_CN = {
    "DEBUG": "调试",
    "INFO": "信息",
    "SUCCESS": "成功",
    "WARNING": "警告",
    "ERROR": "错误",
    "CRITICAL": "错误",
}

# 界面只显示 INFO 及以上；DEBUG（遮罩自检、模板得分等）只进文件。
DISPLAY_LEVELS = {"INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"}

# 顺序敏感：长词在前，避免 login 先吃掉 login_switch。
_REPLACEMENTS = [
    ("login_switch", "切换账号登录"),
    ("login_official", "官方启动器登录"),
    ("enter_stronghold", "进入特勤处"),
    ("enter_game", "进入游戏"),
    ("craft_cycle", "四部门制造"),
    ("logout", "退出游戏"),
    ("：wait（仍在制造）", "：制造中"),
    (": wait（仍在制造）", "：制造中"),
    ("wait（仍在制造）", "制造中"),
    ("截图：已启用 PrintWindow 窗口截图（不会包含游戏内悬浮窗）", "截图方式：窗口截图（不含悬浮窗）"),
    ("PrintWindow", "窗口截图"),
    ("阶段完成：", "阶段完成："),
    ("阶段开始：", "阶段开始："),
]

_RUN_DONE_RE = re.compile(
    r"\[BetterDF\]\s*RUN_DONE\s+ok=(\d+)\s+fail=(\d+)\s+total=(\d+)\s+stopped=(yes|no)"
)
_RUN_START_RE = re.compile(r"\[BetterDF\]\s*RUN_START\b.*")
_ACCOUNT_OK_RE = re.compile(r"\[BetterDF\]\s*ACCOUNT_OK\s*(.*)")
_ACCOUNT_FAIL_RE = re.compile(r"\[BetterDF\]\s*ACCOUNT_FAIL\s*(.*)")
_ACCOUNT_RESULT_RE = re.compile(r"\[BetterDF\]\s*ACCOUNT_RESULT\s*(.*)")
_RUN_FAIL_RE = re.compile(r"\[BetterDF\]\s*RUN_FAIL\s*(.*)")
_HEARTBEAT_RE = re.compile(r"\[BetterDF\]\s*HEARTBEAT\b.*")

# 界面不显示的噪音行（文件里仍有）。
_SUPPRESS = ("遮罩自检",)


# 内部英文状态/动作词 -> 人话（只在状态语境替换，避免误伤文件名）。
_STATUS_CN = {
    "completed": "已完成",
    "claim": "待领取",
    "collect": "待领取",
    "crafting": "制造中",
    "already_crafting": "制造中",
    "idle": "空闲",
    "locked": "未解锁",
    "unknown": "未知",
    "wait": "制造中",
    "start": "开始制造",
    "skip": "跳过",
    "skipped": "已跳过",
    "started": "已开始制造",
    "claimed": "已领取",
    "claimed_and_started": "已领取并续造",
    "failed": "失败",
}
_STATUS_RE = re.compile(
    r"(状态为\s*|状态：|状态\s+|：|:\s*)("
    + "|".join(sorted(_STATUS_CN, key=len, reverse=True))
    + r")(?=[（(，,。；;\s]|$)"
)
_REMAINING_RE = re.compile(r"剩余\s*(\d+)\s*秒")
_REMAINING_PAREN_RE = re.compile(r"（(\d+)s）")


def _format_duration(total_seconds: int) -> str:
    """秒数换算时分秒，如 28795 -> 7小时59分55秒。"""
    seconds = max(0, int(total_seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}小时{minutes}分{secs}秒"
    if minutes:
        return f"{minutes}分{secs}秒"
    return f"{secs}秒"


def humanize(message: str) -> str:
    """把一条日志消息改成人话；AutoMAS 标记翻译成中文摘要。"""
    text = str(message).strip()
    m = _RUN_DONE_RE.search(text)
    if m:
        stopped = "，已手动停止" if m.group(4) == "yes" else ""
        return f"运行结束：成功 {m.group(1)} 个，失败 {m.group(2)} 个，共 {m.group(3)} 个{stopped}"
    if _HEARTBEAT_RE.search(text):
        return ""
    if _RUN_START_RE.search(text):
        return "运行开始"
    m = _ACCOUNT_OK_RE.search(text)
    if m:
        rest = m.group(1).strip()
        return f"账号成功{('：' + rest) if rest else ''}"
    m = _ACCOUNT_FAIL_RE.search(text)
    if m:
        rest = m.group(1).strip()
        return f"账号失败{('：' + rest) if rest else ''}"
    m = _ACCOUNT_RESULT_RE.search(text)
    if m:
        return m.group(1).strip()
    m = _RUN_FAIL_RE.search(text)
    if m:
        rest = m.group(1).strip()
        return f"运行失败{('：' + rest) if rest else ''}"
    for old, new in _REPLACEMENTS:
        text = text.replace(old, new)
    # 阶段名后跟中文逗号/耗时等已由上表处理；裸 login 阶段名单独处理，
    # 避免误伤 login_button.png 等文件名。
    text = re.sub(r"(阶段(?:开始|完成)：)login(?=[，,、\s]|$)", r"\1登录", text)
    text = text.replace("耗时 0 秒", "耗时不足 1 秒")
    # 状态词人话化；先处理带括号说明的动作词，避免“待领取（待领取）”重复。
    text = text.replace("：claim（待领取）", "：待领取")
    text = text.replace(": claim（待领取）", "：待领取")
    text = _STATUS_RE.sub(lambda m: m.group(1) + _STATUS_CN[m.group(2)], text)
    # 剩余秒数换算时分秒，正常显示且不再被长数字打码误伤。
    text = _REMAINING_RE.sub(
        lambda m: "剩余 " + _format_duration(int(m.group(1))), text
    )
    text = _REMAINING_PAREN_RE.sub(
        lambda m: "（剩余 " + _format_duration(int(m.group(1))) + "）", text
    )
    return text


def should_display(level: str, message: str) -> bool:
    level = (level or "INFO").upper()
    if level not in DISPLAY_LEVELS:
        return False
    if any(s in message for s in _SUPPRESS):
        return False
    if _HEARTBEAT_RE.search(message):
        return False
    return True


@dataclass
class DisplayEntry:
    stamp: str
    level: str
    text: str
    count: int = 1

    @property
    def level_cn(self) -> str:
        return LEVEL_CN.get(self.level, "信息")

    @property
    def display_text(self) -> str:
        if self.count > 1:
            return f"{self.text}（×{self.count}）"
        return self.text


class LogDisplayBuffer:
    """条目缓冲：连续相同行合并计数，限行丢旧保新。"""

    def __init__(self, max_entries: int = 2000) -> None:
        self.max_entries = max(1, int(max_entries))
        self.entries: list[DisplayEntry] = []

    def append(self, stamp: str, level: str, message: str) -> bool:
        """追加一条；返回 True 表示新增条目，False 表示合并/抑制。"""
        level = (level or "INFO").upper()
        if not should_display(level, message):
            return False
        text = humanize(message)
        if not text:
            return False
        if self.entries:
            last = self.entries[-1]
            if last.level == level and last.text == text:
                last.count += 1
                last.stamp = stamp
                return False
        self.entries.append(DisplayEntry(stamp, level, text))
        if len(self.entries) > self.max_entries:
            del self.entries[: len(self.entries) - self.max_entries]
        return True

    def clear(self) -> None:
        self.entries.clear()

    def visible(self) -> list[DisplayEntry]:
        """全部条目（无筛选，用户滚动查看）。"""
        return list(self.entries)
