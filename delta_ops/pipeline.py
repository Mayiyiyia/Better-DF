"""P5 单账号流水线：登录 → 制造循环 → 退出。

只做编排；具体登录/制造/退出由注入的适配器完成。
默认 dry-run，不创建真实进程、不点击。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .scheduling import AccountScheduler, AccountSlot

LoginFn = Callable[[AccountSlot], None]
CycleFn = Callable[[AccountSlot], datetime | None]
LogoutFn = Callable[[AccountSlot], None]


@dataclass
class PipelineStep:
    kind: str  # login / cycle / logout / wait / paused
    account: str = ""
    detail: str = ""

    def describe(self) -> str:
        if self.account:
            return f"{self.kind}: {self.account} {self.detail}".rstrip()
        return f"{self.kind}: {self.detail}".rstrip()


class AccountPipeline:
    def __init__(
        self,
        scheduler: AccountScheduler,
        *,
        login: LoginFn,
        cycle: CycleFn,
        logout: LogoutFn,
        now: datetime | None = None,
    ) -> None:
        self.scheduler = scheduler
        self.login = login
        self.cycle = cycle
        self.logout = logout
        self.now = now or datetime.now()

    def plan(self) -> list[PipelineStep]:
        if self.scheduler.paused:
            return [PipelineStep("paused", detail="连续失败熔断，需人工恢复")]
        slot = self.scheduler.next_due(self.now)
        if slot is None:
            wake = self.scheduler.next_wake(self.now)
            return [PipelineStep("wait", detail=f"下次唤醒 {wake.isoformat() if wake else '无'}")]
        return [
            PipelineStep("login", slot.label, "启动器登录"),
            PipelineStep("cycle", slot.label, "四部门领取/续造"),
            PipelineStep("logout", slot.label, "退出游戏/启动器"),
        ]

    def run_once(self, execute: bool = False) -> list[PipelineStep]:
        steps = self.plan()
        if not execute or steps[0].kind in {"paused", "wait"}:
            return steps
        slot = self.scheduler.next_due(self.now)
        if slot is None:
            return steps
        try:
            self.login(slot)
            next_due = self.cycle(slot)
            self.logout(slot)
            self.scheduler.mark_success(slot.label, next_due=next_due)
        except Exception:
            self.scheduler.mark_failure(slot.label)
            raise
        return steps
