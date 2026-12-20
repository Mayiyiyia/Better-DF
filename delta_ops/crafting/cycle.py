"""单账号四部门循环：到期领取并重新开始生产。

只编排；实际点击由 DeltaCraftRunner 完成。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import logging

from ..notifications import DepartmentReport
from ..run_control import RunControl, RunStopped
from .delta_flow import DeltaCraftRunner
from .errors import DepartmentLocked
from .models import (
    DEPARTMENT_NAMES,
    DEPARTMENTS,
    STATUS_COMPLETED,
    STATUS_CRAFTING,
    STATUS_IDLE,
    STATUS_LOCKED,
    STATUS_UNKNOWN,
    CraftState,
)

logger = logging.getLogger("delta_ops")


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

    def __init__(
        self,
        state: CraftState,
        runner: DeltaCraftRunner,
        *,
        now: datetime | None = None,
        control: RunControl | None = None,
        item_provider: Callable[[str], str] | None = None,
        item_consumer: Callable[[str], None] | None = None,
    ) -> None:
        self.state = state
        self.runner = runner
        self.now = now or datetime.now()
        self.control = control or RunControl()
        self.item_provider = item_provider
        self.item_consumer = item_consumer
        # 本轮四部门明细（阶段 2 通知报告用），run(execute=True) 后填充。
        self.department_reports: list[DepartmentReport] = []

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
            elif department.status == STATUS_LOCKED:
                actions.append(CycleAction(key, "skip", "未解锁"))
            else:
                # 首次运行/状态未知：仍然点进部门尝试开始制造，而不是直接跳过。
                actions.append(CycleAction(key, "start", "状态未知，尝试开始"))
        return actions

    def _item(self, department: str) -> str:
        """每次动作前读取首页最新物品；留空时由动作层使用顶置物品。"""
        spec = self.state.plan.specs.get(department)
        if self.item_provider is not None:
            value = (self.item_provider(department) or "").strip()
            if spec is not None:
                spec.item = value
            return value
        return spec.item if spec is not None else ""

    def _record_actual_status(self, department: str, error: str = "") -> None:
        try:
            status, remaining = self.runner.detect_status()
        except Exception:
            status, remaining = STATUS_UNKNOWN, None
        if status == STATUS_CRAFTING:
            self.state.set_status(department, STATUS_CRAFTING, remaining_seconds=remaining, confidence=0.6)
        elif status == STATUS_COMPLETED:
            self.state.set_status(department, STATUS_COMPLETED, confidence=0.6)
        elif status == STATUS_IDLE:
            self.state.set_status(department, STATUS_IDLE, confidence=0.6)
        else:
            self.state.set_status(department, STATUS_UNKNOWN, error=error)

    def _refresh_from_overview(self) -> None:
        """先读四部门总览：锁/计时/无计时，再决定领取、等待或开始。"""
        try:
            detected = self.runner.scan_overview()
        except Exception as exc:
            logger.warning("四部门：读取总览状态失败：%s", exc)
            return
        for key, (status, remaining) in detected.items():
            if status == STATUS_CRAFTING:
                self.state.set_status(key, STATUS_CRAFTING, remaining_seconds=remaining, confidence=0.8)
            elif status == STATUS_COMPLETED:
                self.state.set_status(key, STATUS_COMPLETED, confidence=0.8)
            elif status == STATUS_LOCKED:
                self.state.set_status(key, STATUS_LOCKED, confidence=0.8)
            # unknown 不覆盖已有状态，避免 OCR 漏读导致状态被清空。

    def run(self, execute: bool = False) -> list[CycleAction]:
        if execute:
            # 先确保回到总览，避免上一次停在部门列表/图纸页。
            try:
                self.runner.return_to_overview()
            except Exception:
                pass
            self._refresh_from_overview()
        actions = self.plan()
        if not execute:
            return actions
        self.department_reports = []
        for action in actions:
            self.control.checkpoint()
            logger.info("四部门：%s", action.describe())
            report = DepartmentReport(
                department=action.department, name=action.name
            )
            self.department_reports.append(report)
            try:
                if action.action in {"claim", "start"}:
                    # start_department 内部会先处理“获得奖励”（有就领取），
                    # 没有奖励时直接选物品制造。
                    item = self._item(action.department)
                    report.item = item
                    result = self.runner.start_department(
                        action.department, item=item
                    )
                    started = getattr(result, "ok", None)
                    if isinstance(result, bool):
                        started = result
                    report.action = getattr(result, "action", "") or (
                        "started" if started else "failed"
                    )
                    report.item = getattr(result, "item", "") or item
                    report.error = getattr(result, "error", "") or ""
                    if started is False:
                        logger.warning("四部门：%s 未确认开始制造，不写入制造中", action.name)
                        if not report.error:
                            report.error = "未确认开始制造"
                        self.state.set_status(
                            action.department,
                            STATUS_UNKNOWN,
                            error="未确认开始制造",
                        )
                        continue
                    remaining = getattr(result, "remaining_seconds", None)
                    self.state.set_status(
                        action.department,
                        STATUS_CRAFTING,
                        remaining_seconds=remaining or self.DURATIONS.get(action.department, 8 * 3600),
                        confidence=0.9,
                    )
                    crafted = getattr(result, "crafted", True)
                    if crafted and self.item_consumer is not None:
                        try:
                            self.item_consumer(action.department)
                        except Exception as exc:
                            logger.warning("物品队列扣减失败：%s", exc)
                elif action.action == "wait":
                    report.action = "wait"
                elif action.action == "skip":
                    report.action = "skipped"
                    report.error = action.reason
                else:
                    report.action = action.action
            except RunStopped:
                report.action = report.action or "failed"
                report.error = report.error or "任务已停止"
                raise
            except DepartmentLocked as exc:
                logger.info("四部门：%s 未解锁，跳过（继续下一个）", action.name)
                report.action = "skipped"
                report.error = str(exc)
                self.state.set_status(action.department, STATUS_UNKNOWN, error=str(exc))
                continue
            except Exception as exc:
                logger.warning("四部门：%s 处理失败：%s（继续下一个）", action.name, exc)
                report.action = "failed"
                report.error = str(exc)
                self._record_actual_status(action.department, str(exc))
                continue
            finally:
                department_state = self.state.get(action.department)
                report.status = department_state.status
                report.remaining_seconds = department_state.remaining_seconds
                report.due_at = department_state.due_at
                if action.action in {"claim", "start"} and not self.control.stopped:
                    try:
                        self.runner.return_to_overview()
                    except Exception:
                        pass
        return actions
