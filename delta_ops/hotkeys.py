"""全局热键：独立线程轮询 F11/F12，按一次只触发一次。"""

from __future__ import annotations

import time

from PySide6.QtCore import QThread, Signal

from .controller import Controller


class HotkeyMonitor(QThread):
    pauseRequested = Signal()
    stopRequested = Signal()

    def __init__(self, interval: float = 0.05, parent=None) -> None:
        super().__init__(parent)
        self._interval = max(0.02, float(interval))
        self._stopping = False
        self._previous = {"f11": False, "f12": False}

    def run(self) -> None:
        while not self._stopping:
            try:
                f11 = Controller.is_key_down("f11")
                f12 = Controller.is_key_down("f12")
            except Exception:
                f11 = f12 = False
            if f11 and not self._previous["f11"]:
                self.pauseRequested.emit()
            if f12 and not self._previous["f12"]:
                self.stopRequested.emit()
            self._previous["f11"] = f11
            self._previous["f12"] = f12
            time.sleep(self._interval)

    def stop(self) -> None:
        self._stopping = True
        self.wait(500)
