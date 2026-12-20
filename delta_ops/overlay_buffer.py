"""日志遮罩的纯逻辑：格式化、限行、截图隐藏状态。

与 Qt 控件分离，便于离线单元测试。遮罩控件只负责把这里产出的
文本行增量追加到 QPlainTextEdit 并在布局后滚到底。
"""

from __future__ import annotations

import re
import time
from collections import deque
from datetime import datetime

from .log_display import humanize

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# 遮罩只看流程级日志；DEBUG 细节进文件/日志页。
OVERLAY_MIN_LEVELS = {"INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"}
# 单条日志在遮罩里的最大字符数（约 3 行），完整内容看日志文件。
OVERLAY_MAX_CHARS = 240
OVERLAY_MAX_LINES = 200


def format_overlay_line(
    level: str,
    message: str,
    *,
    stamp: str | None = None,
    max_chars: int = OVERLAY_MAX_CHARS,
) -> list[str]:
    """把一条日志格式化为遮罩行；DEBUG 返回空列表。"""
    level = (level or "INFO").upper()
    if level not in OVERLAY_MIN_LEVELS:
        return []
    # 与日志页同一套人话化：英文状态词/阶段名、剩余秒数换算。
    text = humanize(_ANSI_RE.sub("", str(message)).replace("\r\n", "\n").replace("\r", "\n"))
    if not text:
        return []
    stamp = stamp or datetime.now().strftime("%H:%M:%S")
    lines: list[str] = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if len(line) > max_chars:
            line = line[: max_chars - 1].rstrip() + "…"
        if level in ("WARNING", "ERROR", "CRITICAL", "SUCCESS"):
            prefix = f"[{stamp}] [{level}] "
        else:
            prefix = f"[{stamp}] "
        lines.append(prefix + line)
    return lines


class OverlayLogBuffer:
    """限行缓冲：丢旧保新，最新一行永远在尾部。"""

    def __init__(self, max_lines: int = OVERLAY_MAX_LINES) -> None:
        self.max_lines = max(1, int(max_lines))
        self._lines: deque[str] = deque(maxlen=self.max_lines)

    def append(self, level: str, message: str, *, stamp: str | None = None) -> list[str]:
        added = format_overlay_line(level, message, stamp=stamp)
        for line in added:
            self._lines.append(line)
        return added

    def clear(self) -> None:
        self._lines.clear()

    @property
    def lines(self) -> list[str]:
        return list(self._lines)

    @property
    def latest(self) -> str:
        return self._lines[-1] if self._lines else ""

    def __len__(self) -> int:
        return len(self._lines)


class CaptureExclusionState:
    """遮罩“排除出屏幕捕获”(WDA_EXCLUDEFROMCAPTURE) 的状态机。

    排除成功后，mss/Pillow 屏幕截图与 PrintWindow 都不会带进遮罩，
    截图前再也不需要把遮罩窗口真正隐藏——隐藏/恢复正是进游戏后
    遮罩画面冻结在旧帧的根源（Qt 可见状态与 Win32 脱节、恢复后
    无 repaint）。排除失败（旧系统/驱动不支持）才回退隐藏/恢复，
    且尝试次数有上限，避免位置定时器每 300ms 无限重试刷日志。
    """

    def __init__(self, max_attempts: int = 10) -> None:
        self.max_attempts = max(1, int(max_attempts))
        self.attempts = 0
        self.excluded = False

    @property
    def should_try(self) -> bool:
        return not self.excluded and self.attempts < self.max_attempts

    @property
    def gave_up(self) -> bool:
        return not self.excluded and self.attempts >= self.max_attempts

    def record_attempt(self, success: bool) -> bool:
        """记录一次设置尝试；返回 True 表示本次刚变为排除成功。"""
        if self.excluded:
            return False
        self.attempts += 1
        if success:
            self.excluded = True
            return True
        return False

    def prepare_for_capture(self, *, window_visible: bool) -> str:
        """截图前决策：excluded=不用藏 / hidden=需要真隐藏 / none=没显示不用管。"""
        if not window_visible:
            return "none"
        if self.excluded:
            return "excluded"
        return "hidden"


class OverlayStats:
    """遮罩自检计数：收到多少行、真正渲染了多少行。

    任务结束/异常时写一条 DEBUG 日志，下次真机若再冻结，
    一眼能分清是日志没投递到遮罩，还是投递了没渲染出来。
    """

    def __init__(self) -> None:
        self.received = 0
        self.rendered = 0

    def record_received(self, count: int) -> None:
        self.received += max(0, int(count))

    def record_rendered(self, count: int) -> None:
        self.rendered += max(0, int(count))

    def reset(self) -> None:
        self.received = 0
        self.rendered = 0

    @property
    def pending(self) -> int:
        return max(0, self.received - self.rendered)

    def summary(self) -> str:
        return f"收到 {self.received} 行，已渲染 {self.rendered} 行，待渲染 {self.pending} 行"


class CaptureGuardState:
    """截图隐藏/恢复状态机，解决隐藏后不恢复、刷新竞态。

    - hide() 记录隐藏时刻；截图期间 should_display() 为 False，
      位置刷新定时器不得把遮罩重新显示出来污染截图；
    - show() 无条件清除隐藏标记，是否真正显示交回定时器按
      游戏窗口前台状态决定（找不到游戏窗口也不卡死在隐藏态）；
    - 隐藏超过 stale_seconds 仍未恢复（截图异常/回调丢失）时
      自动视为恢复，避免遮罩在游戏内长时间消失不刷新。
    """

    def __init__(self, stale_seconds: float = 2.0) -> None:
        self.stale_seconds = float(stale_seconds)
        self._hidden_at: float | None = None

    def hide(self, now: float | None = None) -> None:
        self._hidden_at = time.monotonic() if now is None else now

    def show(self) -> None:
        self._hidden_at = None

    @property
    def hidden(self) -> bool:
        return self._hidden_at is not None

    def should_display(self, now: float | None = None) -> bool:
        if self._hidden_at is None:
            return True
        current = time.monotonic() if now is None else now
        if current - self._hidden_at >= self.stale_seconds:
            self._hidden_at = None
            return True
        return False
