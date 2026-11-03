"""P5 五账号串行调度骨架（只排程，不登录）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any


@dataclass
class AccountSlot:
    label: str
    due_at: datetime | None = None
    enabled: bool = True
    priority: int = 0
    failures: int = 0
    last_result: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "due_at": self.due_at.isoformat(timespec="seconds") if self.due_at else "",
            "enabled": self.enabled,
            "priority": self.priority,
            "failures": self.failures,
            "last_result": self.last_result,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AccountSlot":
        due = raw.get("due_at") or ""
        try:
            due_at = datetime.fromisoformat(due) if due else None
        except ValueError:
            due_at = None
        return cls(
            label=str(raw.get("label", "")),
            due_at=due_at,
            enabled=bool(raw.get("enabled", True)),
            priority=int(raw.get("priority", 0) or 0),
            failures=int(raw.get("failures", 0) or 0),
            last_result=str(raw.get("last_result", "")),
        )


@dataclass
class AccountScheduler:
    slots: dict[str, AccountSlot] = field(default_factory=dict)
    consecutive_failures: int = 0
    paused: bool = False

    def add(self, label: str, *, due_at: datetime | None = None, priority: int = 0) -> AccountSlot:
        slot = AccountSlot(label=label, due_at=due_at, priority=priority)
        self.slots[label] = slot
        return slot

    def next_due(self, now: datetime | None = None) -> AccountSlot | None:
        now = now or datetime.now()
        candidates = [
            slot
            for slot in self.slots.values()
            if slot.enabled and slot.due_at is not None and slot.due_at <= now
        ]
        if not candidates:
            return None
        return min(candidates, key=lambda slot: (slot.due_at or now, -slot.priority, slot.label))

    def next_wake(self, now: datetime | None = None) -> datetime | None:
        now = now or datetime.now()
        values = [slot.due_at for slot in self.slots.values() if slot.enabled and slot.due_at is not None]
        return min(values) if values else None

    def mark_success(self, label: str, next_due: datetime | None = None) -> None:
        slot = self.slots.get(label)
        if slot is None:
            return
        slot.failures = 0
        slot.last_result = "ok"
        slot.due_at = next_due
        self.consecutive_failures = 0

    def mark_failure(self, label: str) -> None:
        slot = self.slots.get(label)
        if slot is not None:
            slot.failures += 1
            slot.last_result = "failed"
        self.consecutive_failures += 1
        if self.consecutive_failures >= 2:
            self.paused = True

    def resume(self) -> None:
        self.consecutive_failures = 0
        self.paused = False

    def ordered(self, now: datetime | None = None) -> list[AccountSlot]:
        now = now or datetime.now()
        return sorted(
            [slot for slot in self.slots.values() if slot.enabled and slot.due_at is not None],
            key=lambda slot: (slot.due_at or now, -slot.priority, slot.label),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "paused": self.paused,
            "consecutive_failures": self.consecutive_failures,
            "slots": {label: slot.to_dict() for label, slot in self.slots.items()},
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AccountScheduler":
        scheduler = cls(
            paused=bool(raw.get("paused", False)),
            consecutive_failures=int(raw.get("consecutive_failures", 0) or 0),
        )
        for label, value in (raw.get("slots") or {}).items():
            if isinstance(value, dict):
                scheduler.slots[label] = AccountSlot.from_dict({"label": label, **value})
        return scheduler

    @staticmethod
    def after(now: datetime, seconds: int) -> datetime:
        return now + timedelta(seconds=seconds)
