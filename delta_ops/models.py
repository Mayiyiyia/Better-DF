"""数据模型：账号与运行设置。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from .crafting.models import DEFAULT_ITEMS
from .crafting.queue import normalize_queues, queues_from_items
from .flow_steps import DEFAULT_FLOW_STEPS, normalize_flow_steps
from .notifications import NotificationSettings
from .utils import as_bool, as_float, as_int, now_iso, today_str


def new_id(prefix: str = "") -> str:
    value = uuid.uuid4().hex[:10]
    return f"{prefix}{value}" if prefix else value


@dataclass
class AccountStats:
    runs: int = 0
    successes: int = 0
    failures: int = 0
    total_seconds: float = 0.0
    today_seconds: float = 0.0
    today_date: str = field(default_factory=today_str)
    last_run: str = ""

    def roll_day(self) -> None:
        today = today_str()
        if self.today_date != today:
            self.today_date = today
            self.today_seconds = 0.0

    @property
    def success_rate(self) -> float:
        return (self.successes / self.runs * 100.0) if self.runs else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "runs": self.runs,
            "successes": self.successes,
            "failures": self.failures,
            "total_seconds": round(self.total_seconds, 1),
            "today_seconds": round(self.today_seconds, 1),
            "today_date": self.today_date,
            "last_run": self.last_run,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AccountStats":
        raw = raw or {}
        stats = cls(
            runs=as_int(raw.get("runs")),
            successes=as_int(raw.get("successes")),
            failures=as_int(raw.get("failures")),
            total_seconds=as_float(raw.get("total_seconds")),
            today_seconds=as_float(raw.get("today_seconds")),
            today_date=str(raw.get("today_date") or today_str()),
            last_run=str(raw.get("last_run") or ""),
        )
        stats.roll_day()
        return stats


@dataclass
class Account:
    id: str = field(default_factory=lambda: new_id("acc_"))
    name: str = "新账号"
    identity: str = ""
    priority: int = 50
    enabled: bool = True
    stats: AccountStats = field(default_factory=AccountStats)
    created_at: str = field(default_factory=now_iso)

    @property
    def display_name(self) -> str:
        return self.name or self.identity or "未命名账号"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "identity": self.identity,
            "priority": self.priority,
            "enabled": self.enabled,
            "stats": self.stats.to_dict(),
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "Account":
        raw = raw or {}
        return cls(
            id=str(raw.get("id") or new_id("acc_")),
            name=str(raw.get("name") or "新账号"),
            identity=str(raw.get("identity") or ""),
            priority=as_int(raw.get("priority"), 50),
            enabled=as_bool(raw.get("enabled"), True),
            stats=AccountStats.from_dict(raw.get("stats")),
            created_at=str(raw.get("created_at") or now_iso()),
        )


def _department_items(raw: Any) -> dict[str, list[str]]:
    source = raw if isinstance(raw, dict) else {}
    result: dict[str, list[str]] = {}
    for key in DEFAULT_ITEMS:
        value = source.get(key)
        if isinstance(value, str):
            candidates = [line.strip() for line in value.splitlines()]
        elif isinstance(value, list):
            candidates = [str(item).strip() for item in value]
        else:
            candidates = []
        names: list[str] = []
        for name in candidates:
            if name and name not in names:
                names.append(name)
        result[key] = names
    return result


@dataclass
class AppSettings:
    theme_mode: str = "system"
    launcher_path: str = ""
    overlay_enabled: bool = True
    department_items: dict[str, list[str]] = field(
        default_factory=lambda: {key: [] for key in DEFAULT_ITEMS}
    )
    department_queues: dict[str, list[dict]] = field(
        default_factory=lambda: {key: [] for key in DEFAULT_ITEMS}
    )
    flow_steps: list[str] = field(
        default_factory=lambda: list(DEFAULT_FLOW_STEPS)
    )
    # 任务通知（阶段 2）：旧 config 无此键时取默认（总开关关）。
    notifications: NotificationSettings = field(default_factory=NotificationSettings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "theme_mode": self.theme_mode,
            "launcher_path": self.launcher_path,
            "overlay_enabled": self.overlay_enabled,
            "department_items": self.department_items,
            "department_queues": self.department_queues,
            "flow_steps": list(self.flow_steps),
            "notifications": self.notifications.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AppSettings":
        raw = raw or {}
        mode = str(raw.get("theme_mode") or "system").lower()
        if mode not in {"system", "light", "dark"}:
            mode = "system"
        items = _department_items(raw.get("department_items"))
        if isinstance(raw.get("department_queues"), dict):
            queues = normalize_queues(raw.get("department_queues"))
        else:
            queues = queues_from_items(items)
        return cls(
            theme_mode=mode,
            launcher_path=str(raw.get("launcher_path") or ""),
            overlay_enabled=as_bool(raw.get("overlay_enabled"), True),
            department_items=items,
            department_queues=queues,
            flow_steps=normalize_flow_steps(raw.get("flow_steps")),
            notifications=NotificationSettings.from_dict(raw.get("notifications")),
        )


@dataclass
class AppData:
    version: int = 2
    accounts: list[Account] = field(default_factory=list)
    settings: AppSettings = field(default_factory=AppSettings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "accounts": [a.to_dict() for a in self.accounts],
            "settings": self.settings.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AppData":
        raw = raw or {}
        accounts = raw.get("accounts") if isinstance(raw.get("accounts"), list) else []
        return cls(
            version=as_int(raw.get("version"), 2),
            accounts=[Account.from_dict(a) for a in accounts],
            settings=AppSettings.from_dict(raw.get("settings")),
        )

    def account_by_id(self, account_id: str) -> Account | None:
        return next((a for a in self.accounts if a.id == account_id), None)

    def enabled_accounts(self) -> list[Account]:
        return [a for a in self.accounts if a.enabled]


def default_data() -> AppData:
    return AppData()
