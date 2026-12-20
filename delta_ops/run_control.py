"""运行控制：协作式暂停与停止。

后台线程在每个动作边界调用 checkpoint()/wait()，因此登录等待、状态轮询、
部门动作之间都能在 0.1 秒内响应界面按钮。
"""

from __future__ import annotations

import threading
import time


class RunStopped(RuntimeError):
    """用户点了“结束运行脚本”。"""


class RunControl:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._resume = threading.Event()
        self._resume.set()

    def stop(self) -> None:
        self._stop.set()
        self._pause.clear()
        self._resume.set()

    def pause(self) -> None:
        self._pause.set()
        self._resume.clear()

    def resume(self) -> None:
        self._pause.clear()
        self._resume.set()

    def reset(self) -> None:
        self._stop.clear()
        self._pause.clear()
        self._resume.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    def checkpoint(self) -> float:
        """暂停等待；返回本次暂停时长，供 wait/wait_until 顺延截止时间。"""
        if self._stop.is_set():
            raise RunStopped()
        if not self._pause.is_set():
            return 0.0
        started = time.monotonic()
        while not self._resume.wait(0.1):
            if self._stop.is_set():
                break
        if self._stop.is_set():
            raise RunStopped()
        return time.monotonic() - started

    def wait(self, seconds: float) -> None:
        """可中断的 sleep；暂停时停在这里，停止时抛 RunStopped。"""
        deadline = time.monotonic() + max(0.0, seconds)
        while True:
            deadline += self.checkpoint()  # 暂停期间不消耗等待时长
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.1, remaining))

    def wait_until(self, predicate, timeout: float, interval: float = 0.1) -> bool:
        """轮询条件；满足立即返回 True，超时返回 False。"""
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            deadline += self.checkpoint()  # 暂停期间不消耗超时预算
            if predicate():
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            self.wait(min(max(0.0, interval), remaining))

    def wait_round_time(self, started: float, target_interval: float) -> None:
        """只补足本轮剩余时间，让识别+点击耗时不重复 sleep。"""
        remaining = target_interval - (time.monotonic() - started)
        if remaining > 0:
            self.wait(remaining)
