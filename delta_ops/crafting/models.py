"""P4 四部门制造状态模型。

这些函数只做数据计算，不截图、不点击。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

DEPARTMENTS = ("tech", "work", "medical", "armor")
DEPARTMENT_NAMES = {
    "tech": "技术中心",
    "work": "工作台",
    "medical": "制药台",
    "armor": "防具台",
}
DEFAULT_ITEMS = {
    "tech": "骨架狙击枪托",
    "work": "7.62×39mmAP",
    "medical": "体能强化剂",
    "armor": "重型突击背心",
}

STATUS_UNKNOWN = "unknown"
STATUS_IDLE = "idle"
STATUS_CRAFTING = "crafting"
STATUS_COMPLETED = "completed"
STATUS_ERROR = "error"
STATUS_LABELS = {
    STATUS_UNKNOWN: "未知",
    STATUS_IDLE: "空闲",
    STATUS_CRAFTING: "制造中",
    STATUS_COMPLETED: "待领取",
    STATUS_ERROR: "异常",
}

_TIMER_RE = re.compile(r"^(?:(\d+)\s*天\s*)?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})$")
_TIMER_SEARCH_RE = re.compile(r"(?:(\d+)\s*天\s*)?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})")


@dataclass
class DepartmentSpec:
    key: str
    name: str
    item: str = ""
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "name": self.name, "item": self.item, "enabled": self.enabled}


@dataclass
class DepartmentState:
    key: str
    status: str = STATUS_UNKNOWN
    remaining_seconds: int | None = None
    due_at: datetime | None = None
    last_error: str = ""
    confidence: float = 0.0

    @property
    def label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "status": self.status,
            "label": self.label,
            "remaining_seconds": self.remaining_seconds,
            "due_at": self.due_at.isoformat(timespec="seconds") if self.due_at else "",
            "last_error": self.last_error,
            "confidence": round(self.confidence, 3),
        }


@dataclass
class CraftPlan:
    account_label: str = "账号 01"
    specs: dict[str, DepartmentSpec] = field(default_factory=dict)

    @classmethod
    def default(cls, account_label: str = "账号 01") -> "CraftPlan":
        return cls(
            account_label=account_label,
            specs={
                key: DepartmentSpec(key, DEPARTMENT_NAMES[key], DEFAULT_ITEMS[key])
                for key in DEPARTMENTS
            },
        )

    def enabled_specs(self) -> list[DepartmentSpec]:
        return [self.specs[key] for key in DEPARTMENTS if self.specs.get(key) and self.specs[key].enabled]

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_label": self.account_label,
            "specs": {key: spec.to_dict() for key, spec in self.specs.items()},
        }


@dataclass
class CraftState:
    plan: CraftPlan = field(default_factory=CraftPlan.default)
    departments: dict[str, DepartmentState] = field(default_factory=dict)

    @classmethod
    def initial(cls, plan: CraftPlan | None = None) -> "CraftState":
        plan = plan or CraftPlan.default()
        return cls(
            plan=plan,
            departments={key: DepartmentState(key) for key in DEPARTMENTS},
        )

    def get(self, key: str) -> DepartmentState:
        return self.departments.setdefault(key, DepartmentState(key))

    def set_status(
        self,
        key: str,
        status: str,
        *,
        remaining_seconds: int | None = None,
        confidence: float = 0.0,
        error: str = "",
        now: datetime | None = None,
    ) -> DepartmentState:
        department = self.get(key)
        department.status = status
        department.confidence = confidence
        department.last_error = error
        department.remaining_seconds = remaining_seconds
        department.due_at = (
            (now or datetime.now()) + timedelta(seconds=remaining_seconds)
            if status == STATUS_CRAFTING and remaining_seconds is not None
            else None
        )
        return department

    def snapshot(self) -> dict[str, Any]:
        return {
            "plan": self.plan.to_dict(),
            "departments": {key: state.to_dict() for key, state in self.departments.items()},
        }


def parse_timer(text: str) -> int | None:
    """解析 `HH:MM:SS`、`MM:SS` 或 `1天 02:03:04`；失败返回 None。"""
    value = (text or "").strip().replace("：", ":")
    match = _TIMER_RE.match(value)
    if not match:
        return None
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3))
    seconds = int(match.group(4))
    if minutes >= 60 or seconds >= 60:
        return None
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def extract_timer(text: str) -> int | None:
    """从“剩余时间：04:59:33”这类 OCR 文本中提取倒计时。"""
    value = (text or "").strip().replace("：", ":")
    match = _TIMER_SEARCH_RE.search(value)
    if not match:
        return None
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3))
    seconds = int(match.group(4))
    if minutes >= 60 or seconds >= 60:
        return None
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def format_timer(total_seconds: int | None) -> str:
    if total_seconds is None:
        return "--:--:--"
    total_seconds = max(0, int(total_seconds))
    days, rest = divmod(total_seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)
    if days:
        return f"{days}天 {hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def next_action(status: str) -> str:
    """返回 collect / start / wait / inspect。"""
    if status == STATUS_COMPLETED:
        return "collect"
    if status == STATUS_IDLE:
        return "start"
    if status == STATUS_CRAFTING:
        return "wait"
    return "inspect"


def earliest_due(states: dict[str, DepartmentState]) -> datetime | None:
    values = [state.due_at for state in states.values() if state.due_at is not None]
    return min(values) if values else None
