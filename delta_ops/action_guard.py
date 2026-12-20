"""动作预算与帧龄守卫：给每个点击/按键动作加上次数上限与冷却。

第二阶段推广的状态驱动原则：前置状态确认 → 动作 → 验证画面转移；
同一动作在同一状态下重复尝试必须有上限，超限抛错停报，绝不无限傻点。
纯逻辑模块，不依赖 Windows/Qt，可离线单元测试。
"""

from __future__ import annotations

import time


class ActionBudgetExceeded(RuntimeError):
    """同一动作尝试次数超限：画面状态没有按预期转移，已停止重复动作。"""

    def __init__(self, key: str, label: str, attempts: int, limit: int) -> None:
        super().__init__(
            f"{label}已尝试 {attempts} 次（上限 {limit} 次）仍未看到预期画面转移，"
            "已停止重复动作；请查看失败截图与日志"
        )
        self.key = key
        self.label = label
        self.attempts = attempts
        self.limit = limit


class ActionBudget:
    """按 key 记录动作次数与上次时间；状态转移成功后调用 reset 清零。"""

    def __init__(self, limits: dict[str, int] | None = None, default_limit: int = 3) -> None:
        self._limits = dict(limits or {})
        self._default_limit = max(1, int(default_limit))
        self._counts: dict[str, int] = {}
        self._last_at: dict[str, float] = {}

    def limit(self, key: str) -> int:
        return max(1, int(self._limits.get(key, self._default_limit)))

    def count(self, key: str) -> int:
        return self._counts.get(key, 0)

    def cooldown_ready(self, key: str, cooldown: float, now: float | None = None) -> bool:
        if cooldown <= 0:
            return True
        last = self._last_at.get(key)
        if last is None:
            return True
        return (time.monotonic() if now is None else now) - last >= cooldown

    def try_consume(
        self,
        key: str,
        label: str,
        *,
        cooldown: float = 0.0,
        now: float | None = None,
    ) -> int:
        """登记一次动作。冷却未到返回 0（不计数）；超限抛 ActionBudgetExceeded。"""
        moment = time.monotonic() if now is None else now
        if not self.cooldown_ready(key, cooldown, moment):
            return 0
        attempts = self._counts.get(key, 0) + 1
        if attempts > self.limit(key):
            raise ActionBudgetExceeded(key, label, attempts - 1, self.limit(key))
        self._counts[key] = attempts
        self._last_at[key] = moment
        return attempts

    def reset(self, key: str | None = None) -> None:
        if key is None:
            self._counts.clear()
            self._last_at.clear()
        else:
            self._counts.pop(key, None)
            self._last_at.pop(key, None)


def frame_age_seconds(captured_at: float, now: float | None = None) -> float:
    """帧龄（秒）。captured_at 须为 time.monotonic() 时间戳。"""
    if not captured_at:
        return float("inf")
    return max(0.0, (time.monotonic() if now is None else now) - captured_at)


def frame_is_fresh(captured_at: float, max_age: float = 0.5, now: float | None = None) -> bool:
    """点击前帧龄检查：识别结果太旧时坐标可能已失效，应重新识别再点。"""
    return frame_age_seconds(captured_at, now) <= max(0.0, max_age)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def clamp_point(x: int, y: int, width: int, height: int) -> tuple[int, int]:
    """把点击坐标钳进窗口客户区，避免偏移参数把点击移出窗口。"""
    return (
        int(clamp(x, 0, max(0, width - 1))),
        int(clamp(y, 0, max(0, height - 1))),
    )
