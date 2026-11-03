"""P4 单账号四部门循环：到期领取并重新开始生产。

只编排；实际点击由 CraftActionRunner 完成，默认 dry-run。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime

from ..queue_control import clear as clear_control
from ..queue_control import read as read_control
from .actions import CraftActionRunner
from .models import DEPARTMENT_NAMES, DEPARTMENTS, STATUS_CRAFTING, STATUS_IDLE, CraftState


@dataclass
class CycleAction:
    department: str
    action: str  # claim / start / wait / inspect
    reason: str

    @property
    def name(self) -> str:
        return DEPARTMENT_NAMES.get(self.department, self.department)

    def describe(self) -> str:
        return f"{self.name}: {self.action}（{self.reason}）"


class CraftCycle:
    DURATIONS = {"tech": 6 * 3600, "work": 8 * 3600, "medical": 8 * 3600, "armor": 8 * 3600}

    def __init__(self, state: CraftState, runner: CraftActionRunner, *, now: datetime | None = None) -> None:
        self.state = state
        self.runner = runner
        self.now = now or datetime.now()

    def plan(self) -> list[CycleAction]:
        actions: list[CycleAction] = []
        for key in DEPARTMENTS:
            department = self.state.get(key)
            if department.status == STATUS_CRAFTING:
                if department.due_at is not None and department.due_at <= self.now:
                    actions.append(CycleAction(key, "claim", "倒计时到期"))
                else:
                    actions.append(CycleAction(key, "wait", "仍在制造"))
            elif department.status == STATUS_IDLE:
                actions.append(CycleAction(key, "start", "空闲"))
            elif department.status == "completed":
                actions.append(CycleAction(key, "claim", "待领取"))
            else:
                actions.append(CycleAction(key, "inspect", "状态未知"))
        return actions

    def run(self, execute: bool = False) -> list[CycleAction]:
        actions = self.plan()
        if not execute:
            return actions
        for action in actions:
            while True:
                control = read_control()
                if control == "stop":
                    clear_control()
                    return actions
                if control != "pause":
                    break
                time.sleep(0.5)
            if action.action == "claim":
                self.runner.claim_ready(action.department)
                self.state.set_status(action.department, STATUS_IDLE)
                spec = self.state.plan.specs.get(action.department)
                self.runner.start_department(action.department, item=spec.item if spec else "")
                self.state.set_status(
                    action.department,
                    STATUS_CRAFTING,
                    remaining_seconds=self.DURATIONS.get(action.department, 8 * 3600),
                    confidence=0.9,
                )
                self.runner.return_to_overview()
            elif action.action == "start":
                spec = self.state.plan.specs.get(action.department)
                self.runner.start_department(action.department, item=spec.item if spec else "")
                self.state.set_status(
                    action.department,
                    STATUS_CRAFTING,
                    remaining_seconds=self.DURATIONS.get(action.department, 8 * 3600),
                    confidence=0.9,
                )
                self.runner.return_to_overview()
        return actions
