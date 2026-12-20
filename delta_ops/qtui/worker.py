"""Qt 后台运行线程：账号队列与界面解耦。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal

from delta_ops.notifications import NotificationService
from delta_ops.run_control import RunControl
from delta_ops.runner import AccountRunner


class RunnerWorker(QThread):
    statusChanged = Signal(str, str)  # level, message
    progress = Signal(str, str, str)  # account_id, phase, message
    runFinished = Signal(bool, str)  # ok, summary

    def __init__(
        self,
        data,
        craft_store,
        launcher: str,
        item_provider: Callable[[str], str],
        parent=None,
        *,
        loop: bool = False,
        item_consumer: Callable[[str], None] | None = None,
        windows_notifier: Callable[[str, str], None] | None = None,
    ):
        super().__init__(parent)
        self.data = data
        self.craft_store = craft_store
        self.launcher = launcher
        self.item_provider = item_provider
        self.item_consumer = item_consumer
        self.loop = loop
        self.windows_notifier = windows_notifier
        self.control = RunControl()

    def run(self) -> None:
        # 每次运行按当前保存的通知配置构造（通知页改完保存即生效）。
        notifier = NotificationService(
            self.data.settings.notifications,
            windows_notifier=self.windows_notifier,
        )
        runner = AccountRunner(
            self.data,
            self.craft_store,
            launcher=self.launcher,
            control=self.control,
            on_event=self.statusChanged.emit,
            item_provider=self.item_provider,
            item_consumer=self.item_consumer,
            on_progress=self.progress.emit,
            notifier=notifier,
        )
        try:
            summary = runner.run(loop=self.loop)
            self.runFinished.emit(summary.failed == 0 and not summary.stopped, summary.describe())
        except Exception as exc:  # 线程内未预期异常也要落到界面
            import logging

            logging.getLogger("delta_ops").exception("运行线程异常")
            self.runFinished.emit(False, f"运行失败：{exc}")

    def pause(self) -> None:
        self.control.pause()

    def resume(self) -> None:
        self.control.resume()

    def stop(self) -> None:
        self.control.stop()

    @property
    def paused(self) -> bool:
        return self.control.paused
