"""P4 领取/续造执行器的安全骨架。

当前只生成计划、检查模板，不发送键鼠。
真正执行需要：
1. P3 登录/进特勤处通过；
2. 采集 collect/start 按钮模板；
3. 由 P4 执行器把计划变成 ScriptExecutor 动作。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .models import (
    DEPARTMENTS,
    DEPARTMENT_NAMES,
    CraftState,
    earliest_due,
    format_timer,
    next_action,
)


class CraftExecutionBlocked(RuntimeError):
    pass


@dataclass
class RoundPlan:
    actions: list["PlannedAction"]
    next_due: datetime | None

    def describe(self) -> str:
        lines = [item.describe() for item in self.actions]
        if self.next_due is not None:
            lines.append(f"下次唤醒: {self.next_due.strftime('%Y-%m-%d %H:%M:%S')}")
        else:
            lines.append("下次唤醒: 无（没有正在制造的部门）")
        return "\n".join(lines)


@dataclass
class PlannedAction:
    department: str
    action: str
    reason: str
    template: str = ""
    blocked_reason: str = ""
    remaining_seconds: int | None = None

    @property
    def department_name(self) -> str:
        return DEPARTMENT_NAMES.get(self.department, self.department)

    @property
    def blocked(self) -> bool:
        return bool(self.blocked_reason)

    def describe(self) -> str:
        if self.action == "wait" and self.remaining_seconds is not None:
            text = f"{self.department_name}: 等待 {format_timer(self.remaining_seconds)}"
        elif self.action == "collect":
            text = f"{self.department_name}: 领取"
        elif self.action == "start":
            text = f"{self.department_name}: 开始制造"
        else:
            text = f"{self.department_name}: 读取状态"
        if self.blocked:
            text += f"（阻塞：{self.blocked_reason}）"
        return text


class CraftExecutor:
    """只规划、不执行；避免误点/空点。"""

    def __init__(self, state: CraftState, templates_dir: Path | str) -> None:
        self.state = state
        self.templates_dir = Path(templates_dir)

    def _template_exists(self, name: str) -> bool:
        return bool(name) and (self.templates_dir / name).exists()

    def plan(self) -> list[PlannedAction]:
        actions: list[PlannedAction] = []
        for key in DEPARTMENTS:
            department = self.state.get(key)
            action = next_action(department.status)
            planned = PlannedAction(
                department=key,
                action=action,
                reason=f"状态={department.label}",
                remaining_seconds=department.remaining_seconds,
            )
            if action == "collect":
                planned.template = "stronghold/collect_button.png"
                if not self._template_exists(planned.template):
                    planned.blocked_reason = "缺少领取按钮模板"
            elif action == "start":
                planned.template = f"stronghold/items/{key}.png"
                if not self._template_exists(planned.template):
                    planned.blocked_reason = "缺少物品/开始按钮模板"
            actions.append(planned)
        return actions

    def execute(self, actions: list[PlannedAction] | None = None) -> None:
        actions = actions if actions is not None else self.plan()
        blocked = [item for item in actions if item.blocked]
        if blocked:
            details = "；".join(item.describe() for item in blocked)
            raise CraftExecutionBlocked(f"P4 执行器尚未启用：{details}")
        raise CraftExecutionBlocked("P4 输入执行器尚未接入；当前只允许只读扫描与计划")

    def plan_round(self) -> RoundPlan:
        return RoundPlan(actions=self.plan(), next_due=earliest_due(self.state.departments))

    def summary(self, actions: list[PlannedAction] | None = None) -> str:
        actions = actions if actions is not None else self.plan()
        return "\n".join(item.describe() for item in actions)
