"""线程安全的事件总线：引擎 -> GUI。"""

from __future__ import annotations

import queue
from typing import Any


class EventBus:
    def __init__(self, maxsize: int = 2000) -> None:
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=maxsize)

    def emit(self, kind: str, payload: Any = None) -> None:
        try:
            self._queue.put_nowait((kind, payload))
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait((kind, payload))
            except queue.Full:
                pass

    def drain(self, limit: int = 300) -> list[tuple[str, Any]]:
        items: list[tuple[str, Any]] = []
        for _ in range(limit):
            try:
                items.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return items

    def get(self, timeout: float = 0.1) -> tuple[str, Any] | None:
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None
