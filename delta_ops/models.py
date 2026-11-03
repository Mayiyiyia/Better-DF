"""数据模型：账号、任务方案、运行设置。"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field
from typing import Any

from .constants import ACTION_FIELDS, ACTION_LABELS
from .crafting.models import DEFAULT_ITEMS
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
    window_title: str = ""
    launch_command: str = ""
    task_id: str = ""
    daily_limit_minutes: int = 0
    priority: int = 50
    enabled: bool = True
    note: str = ""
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
            "window_title": self.window_title,
            "launch_command": self.launch_command,
            "task_id": self.task_id,
            "daily_limit_minutes": self.daily_limit_minutes,
            "priority": self.priority,
            "enabled": self.enabled,
            "note": self.note,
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
            window_title=str(raw.get("window_title") or ""),
            launch_command=str(raw.get("launch_command") or ""),
            task_id=str(raw.get("task_id") or ""),
            daily_limit_minutes=max(0, as_int(raw.get("daily_limit_minutes"))),
            priority=as_int(raw.get("priority"), 50),
            enabled=as_bool(raw.get("enabled"), True),
            note=str(raw.get("note") or ""),
            stats=AccountStats.from_dict(raw.get("stats")),
            created_at=str(raw.get("created_at") or now_iso()),
        )


@dataclass
class TaskStep:
    id: str = field(default_factory=lambda: new_id("step_"))
    action: str = "wait"
    label: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    condition: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    def display_label(self) -> str:
        if self.label:
            return self.label
        extra = ""
        if "template" in self.params and self.params.get("template"):
            extra = str(self.params["template"])
        elif "key" in self.params and self.params.get("key"):
            extra = str(self.params["key"])
        elif "seconds" in self.params:
            extra = f"{self.params.get('seconds')}s"
        base = ACTION_LABELS.get(self.action, self.action)
        return f"{base} · {extra}" if extra else base

    def params_summary(self) -> str:
        fields = ACTION_FIELDS.get(self.action, [])
        parts: list[str] = []
        for spec in fields:
            key = spec["key"]
            if key not in self.params:
                continue
            value = self.params[key]
            if isinstance(value, bool):
                value = "是" if value else "否"
            if value == "":
                continue
            parts.append(f"{key}={value}")
        return "  ".join(parts) if parts else "—"

    def normalized_params(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for spec in ACTION_FIELDS.get(self.action, []):
            key = spec["key"]
            value = self.params.get(key, spec.get("default"))
            kind = spec.get("type")
            if kind == "int":
                value = as_int(value, int(spec.get("default", 0)))
            elif kind == "float":
                value = as_float(value, float(spec.get("default", 0.0)))
            elif kind == "bool":
                value = as_bool(value, bool(spec.get("default", False)))
            elif kind == "choice":
                choices = spec.get("choices") or []
                if value not in choices:
                    value = spec.get("default")
            else:
                value = str(value if value is not None else "")
            result[key] = value
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "label": self.label,
            "params": self.params,
            "condition": self.condition,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "TaskStep":
        raw = raw or {}
        action = str(raw.get("action") or "wait")
        params = raw.get("params") if isinstance(raw.get("params"), dict) else {}
        return cls(
            id=str(raw.get("id") or new_id("step_")),
            action=action,
            label=str(raw.get("label") or ""),
            params=dict(params),
            condition=dict(raw.get("condition") or {}) if isinstance(raw.get("condition"), dict) else {},
            enabled=as_bool(raw.get("enabled"), True),
        )


@dataclass
class TaskProfile:
    id: str = field(default_factory=lambda: new_id("task_"))
    name: str = "新任务方案"
    description: str = ""
    steps: list[TaskStep] = field(default_factory=list)
    loop_count: int = 1
    step_interval: float = 0.4
    stop_on_error: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "steps": [s.to_dict() for s in self.steps],
            "loop_count": self.loop_count,
            "step_interval": self.step_interval,
            "stop_on_error": self.stop_on_error,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "TaskProfile":
        raw = raw or {}
        steps = raw.get("steps") if isinstance(raw.get("steps"), list) else []
        return cls(
            id=str(raw.get("id") or new_id("task_")),
            name=str(raw.get("name") or "新任务方案"),
            description=str(raw.get("description") or ""),
            steps=[TaskStep.from_dict(s) for s in steps],
            loop_count=max(1, as_int(raw.get("loop_count"), 1)),
            step_interval=max(0.0, as_float(raw.get("step_interval"), 0.4)),
            stop_on_error=as_bool(raw.get("stop_on_error"), True),
        )

    def clone(self) -> "TaskProfile":
        data = copy.deepcopy(self.to_dict())
        data["id"] = new_id("task_")
        data["name"] = f"{self.name} 副本"
        clone = TaskProfile.from_dict(data)
        for step in clone.steps:
            step.id = new_id("step_")
        return clone


def _department_items(raw: Any) -> dict[str, list[str]]:
    source = raw if isinstance(raw, dict) else {}
    result: dict[str, list[str]] = {}
    for key, default in DEFAULT_ITEMS.items():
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
        result[key] = names or [default]
    return result


@dataclass
class AppSettings:
    window_only: bool = True
    dry_run: bool = False
    action_interval: float = 0.25
    account_interval: float = 3.0
    max_runtime_minutes: int = 0
    random_jitter_px: int = 2
    preview_enabled: bool = True
    auto_launch: bool = False
    stop_hotkey: str = "F12"
    pause_hotkey: str = "F10"
    log_level: str = "INFO"
    minimize_on_run: bool = True
    startup_check: bool = True
    overlay_enabled: bool = True
    overlay_clickthrough: bool = True
    overlay_autohide: bool = True
    overlay_opacity: int = 95
    overlay_x: int = -1
    overlay_y: int = -1
    theme_mode: str = "system"
    wegame_path: str = ""
    launcher_path: str = ""
    auto_mode: bool = True
    wake_buffer_minutes: float = 5.0
    merge_window_minutes: float = 8.0
    retry_minutes: float = 5.0
    check_period_minutes: float = 0.5
    department_items: dict[str, list[str]] = field(
        default_factory=lambda: {key: [value] for key, value in DEFAULT_ITEMS.items()}
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_only": self.window_only,
            "dry_run": self.dry_run,
            "action_interval": self.action_interval,
            "account_interval": self.account_interval,
            "max_runtime_minutes": self.max_runtime_minutes,
            "random_jitter_px": self.random_jitter_px,
            "preview_enabled": self.preview_enabled,
            "auto_launch": self.auto_launch,
            "stop_hotkey": self.stop_hotkey,
            "pause_hotkey": self.pause_hotkey,
            "log_level": self.log_level,
            "minimize_on_run": self.minimize_on_run,
            "startup_check": self.startup_check,
            "overlay_enabled": self.overlay_enabled,
            "overlay_clickthrough": self.overlay_clickthrough,
            "overlay_autohide": self.overlay_autohide,
            "overlay_opacity": self.overlay_opacity,
            "overlay_x": self.overlay_x,
            "overlay_y": self.overlay_y,
            "theme_mode": self.theme_mode,
            "wegame_path": self.wegame_path,
            "launcher_path": self.launcher_path,
            "auto_mode": self.auto_mode,
            "wake_buffer_minutes": self.wake_buffer_minutes,
            "merge_window_minutes": self.merge_window_minutes,
            "retry_minutes": self.retry_minutes,
            "check_period_minutes": self.check_period_minutes,
            "department_items": self.department_items,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AppSettings":
        raw = raw or {}
        return cls(
            window_only=as_bool(raw.get("window_only"), True),
            dry_run=as_bool(raw.get("dry_run"), False),
            action_interval=max(0.0, as_float(raw.get("action_interval"), 0.25)),
            account_interval=max(0.0, as_float(raw.get("account_interval"), 3.0)),
            max_runtime_minutes=max(0, as_int(raw.get("max_runtime_minutes"), 0)),
            random_jitter_px=max(0, as_int(raw.get("random_jitter_px"), 2)),
            preview_enabled=as_bool(raw.get("preview_enabled"), True),
            auto_launch=as_bool(raw.get("auto_launch"), False),
            stop_hotkey=str(raw.get("stop_hotkey") or "F12").upper(),
            pause_hotkey=str(raw.get("pause_hotkey") or "F10").upper(),
            log_level=str(raw.get("log_level") or "INFO").upper(),
            minimize_on_run=as_bool(raw.get("minimize_on_run"), True),
            startup_check=as_bool(raw.get("startup_check"), True),
            overlay_enabled=as_bool(raw.get("overlay_enabled"), True),
            overlay_clickthrough=as_bool(raw.get("overlay_clickthrough"), True),
            overlay_autohide=as_bool(raw.get("overlay_autohide"), True),
            overlay_opacity=max(55, min(100, as_int(raw.get("overlay_opacity"), 95))),
            overlay_x=as_int(raw.get("overlay_x"), -1),
            overlay_y=as_int(raw.get("overlay_y"), -1),
            theme_mode=str(raw.get("theme_mode") or "system").lower(),
            wegame_path=str(raw.get("wegame_path") or ""),
            launcher_path=str(raw.get("launcher_path") or ""),
            auto_mode=as_bool(raw.get("auto_mode"), True),
            wake_buffer_minutes=max(0.0, as_float(raw.get("wake_buffer_minutes"), 5.0)),
            merge_window_minutes=max(0.0, as_float(raw.get("merge_window_minutes"), 8.0)),
            retry_minutes=max(0.0, as_float(raw.get("retry_minutes"), 5.0)),
            check_period_minutes=max(0.1, as_float(raw.get("check_period_minutes"), 0.5)),
            department_items=_department_items(raw.get("department_items")),
        )


@dataclass
class AppData:
    version: int = 1
    accounts: list[Account] = field(default_factory=list)
    tasks: list[TaskProfile] = field(default_factory=list)
    settings: AppSettings = field(default_factory=AppSettings)
    selected_task_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "accounts": [a.to_dict() for a in self.accounts],
            "tasks": [t.to_dict() for t in self.tasks],
            "settings": self.settings.to_dict(),
            "selected_task_id": self.selected_task_id,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AppData":
        raw = raw or {}
        accounts = raw.get("accounts") if isinstance(raw.get("accounts"), list) else []
        tasks = raw.get("tasks") if isinstance(raw.get("tasks"), list) else []
        return cls(
            version=as_int(raw.get("version"), 1),
            accounts=[Account.from_dict(a) for a in accounts],
            tasks=[TaskProfile.from_dict(t) for t in tasks],
            settings=AppSettings.from_dict(raw.get("settings")),
            selected_task_id=str(raw.get("selected_task_id") or ""),
        )

    def task_by_id(self, task_id: str) -> TaskProfile | None:
        return next((t for t in self.tasks if t.id == task_id), None)

    def account_by_id(self, account_id: str) -> Account | None:
        return next((a for a in self.accounts if a.id == account_id), None)

    def enabled_accounts(self) -> list[Account]:
        accounts = [a for a in self.accounts if a.enabled]
        return sorted(accounts, key=lambda a: (-a.priority, a.created_at))


def default_data() -> AppData:
    task = TaskProfile(
        id="task_demo",
        name="日常巡检（示例）",
        description="先激活游戏窗口并截图。请把示例步骤替换成你自己的模板识别流程。",
        loop_count=1,
        step_interval=0.4,
        steps=[
            TaskStep(action="focus_game", label="确认游戏窗口", enabled=True),
            TaskStep(action="wait", label="等待界面稳定", params={"seconds": 1.5}, enabled=True),
            TaskStep(
                action="screenshot",
                label="保存运行截图",
                params={"prefix": "inspect"},
                enabled=True,
            ),
            TaskStep(
                action="template_click",
                label="示例：识别并点击「进入特勤处」",
                params={
                    "template": "进入特勤处.png",
                    "threshold": 0.86,
                    "timeout": 10.0,
                    "button": "left",
                    "offset_x": 0,
                    "offset_y": 0,
                    "required": True,
                },
                enabled=False,
            ),
        ],
    )
    demo_task = TaskProfile(
        id="task_demo_target",
        name="演示：识别并点击靶场",
        description="配合 demo/demo_target.py 使用，验证截图、模板匹配与真实点击链路。",
        loop_count=1,
        step_interval=0.5,
        steps=[
            TaskStep(action="focus_game", label="激活演示靶场", enabled=True),
            TaskStep(action="wait", label="等待界面稳定", params={"seconds": 0.8}, enabled=True),
            TaskStep(
                action="template_click",
                label="识别「进入特勤处」按钮",
                params={
                    "template": "演示按钮.png",
                    "threshold": 0.90,
                    "timeout": 8.0,
                    "button": "left",
                    "offset_x": 0,
                    "offset_y": 0,
                    "required": True,
                },
                enabled=True,
            ),
            TaskStep(action="wait", label="等待界面反馈", params={"seconds": 0.8}, enabled=True),
            TaskStep(action="screenshot", label="保存点击结果", params={"prefix": "demo_result"}, enabled=True),
        ],
    )
    account = Account(
        id="acc_demo",
        name="账号 01",
        identity="player_01",
        window_title="",
        task_id=task.id,
        daily_limit_minutes=0,
        priority=50,
        enabled=True,
        note="示例账号。窗口标题留空表示直接使用当前屏幕。",
    )
    demo_account = Account(
        id="acc_demo_target",
        name="演示账号（靶场）",
        identity="demo_player",
        window_title="DELTA OPS 演示靶场",
        task_id=demo_task.id,
        daily_limit_minutes=0,
        priority=10,
        enabled=False,
        note="运行 demo/demo_target.py 后，启用此账号即可验证完整视觉点击链路。",
    )
    return AppData(
        accounts=[account, demo_account],
        tasks=[task, demo_task],
        selected_task_id=task.id,
    )


def new_account(existing: list[Account]) -> Account:
    used = {a.name for a in existing}
    index = 1
    while f"账号 {index:02d}" in used:
        index += 1
    return Account(name=f"账号 {index:02d}", identity=f"player_{index:02d}")


def new_task(existing: list[TaskProfile]) -> TaskProfile:
    used = {t.name for t in existing}
    base = "新任务方案"
    name = base
    index = 2
    while name in used:
        name = f"{base} {index}"
        index += 1
    return TaskProfile(
        name=name,
        steps=[
            TaskStep(action="focus_game", label="激活游戏窗口"),
            TaskStep(action="wait", label="等待界面稳定", params={"seconds": 1.0}),
        ],
    )
