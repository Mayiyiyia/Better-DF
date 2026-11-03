"""P1 场景/计划数据模型。

这里只定义数据与纯函数，不执行任何键鼠输入。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

# 动作白名单：脚本只能使用这些动作。
# 方案 B 下没有密码动作；type_secret 明确不在白名单。
ALLOWED_ACTIONS = frozenset(
    {
        "launch",
        "close_process",
        "focus_window",
        "wait_window",
        "wait",
        "click",
        "click_image",
        "wait_image",
        "type_text",
        "wait_password_filled",
        "press",
        "ocr_read",
        "ocr_assert",
        "ocr_click",
        "wait_text",
        "screenshot",
        "log",
        "wait_for_user",
        "set",
    }
)

# 计划节点类型。
ALLOWED_NODE_TYPES = frozenset(
    {"script", "plan", "group", "for_each", "if", "repeat", "log", "wait_until"}
)

ALLOWED_ON_ERROR = frozenset({"pause", "skip_account", "skip_step", "stop"})
SCRIPT_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
VARIABLE_RE = re.compile(r"\$\{([^{}]+)\}")
SECRET_KEYS = frozenset({"password", "passwd", "pwd", "token", "cookie", "验证码"})


def make_digest(value: Any) -> str:
    """稳定摘要，用于运行快照。"""
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mask_sensitive(value: Any) -> Any:
    """运行快照/日志中隐藏 QQ、密码、token 等。"""
    text = str(value)
    if not text:
        return text
    if len(text) <= 6:
        return "***"
    return f"{text[:3]}****{text[-3:]}"


def _snapshot_account(account: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in account.items():
        if str(key).lower() in {"qq", "password", "passwd", "pwd", "token", "cookie"}:
            result[key] = mask_sensitive(value)
        else:
            result[key] = value
    return result


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return default


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


@dataclass
class ValidationIssue:
    level: str  # error | warning | info
    code: str
    message: str
    path: str = ""
    node_id: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "level": self.level,
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "node_id": self.node_id,
        }

    def __str__(self) -> str:
        location = self.path or "<memory>"
        if self.node_id:
            location = f"{location}#{self.node_id}"
        return f"[{self.level.upper()}] {self.code} {location}: {self.message}"


@dataclass
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.level == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.level == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, level: str, code: str, message: str, path: str = "", node_id: str = "") -> None:
        self.issues.append(ValidationIssue(level, code, message, path, node_id))

    def extend(self, issues: Iterable[ValidationIssue]) -> None:
        self.issues.extend(issues)

    def format_text(self) -> str:
        lines: list[str] = []
        if self.ok and not self.warnings:
            lines.append("OK: 0 errors, 0 warnings")
            return "\n".join(lines)
        lines.append(f"errors={len(self.errors)} warnings={len(self.warnings)}")
        for issue in self.issues:
            lines.append(str(issue))
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class ScriptStep:
    id: str = ""
    action: str = ""
    label: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    when: str = ""
    timeout: Any = None
    retry: dict[str, Any] = field(default_factory=dict)
    on_error: str = ""
    screenshot: str = ""

    @classmethod
    def from_dict(cls, raw: Any) -> "ScriptStep":
        data = _as_dict(raw)
        return cls(
            id=str(data.get("id") or ""),
            action=str(data.get("action") or ""),
            label=str(data.get("label") or ""),
            params=_as_dict(data.get("with")),
            when=str(data.get("when") or ""),
            timeout=data.get("timeout"),
            retry=_as_dict(data.get("retry")),
            on_error=str(data.get("on_error") or ""),
            screenshot=str(data.get("screenshot") or ""),
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "action": self.action,
            "label": self.label,
            "with": self.params,
        }
        if self.when:
            result["when"] = self.when
        if self.timeout is not None:
            result["timeout"] = self.timeout
        if self.retry:
            result["retry"] = self.retry
        if self.on_error:
            result["on_error"] = self.on_error
        if self.screenshot:
            result["screenshot"] = self.screenshot
        return result


@dataclass
class AtomicScript:
    id: str = ""
    name: str = ""
    version: int = 0
    compat: list[str] = field(default_factory=list)
    description: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    steps: list[ScriptStep] = field(default_factory=list)
    source_path: str = ""

    @classmethod
    def from_dict(cls, raw: Any, source_path: str = "") -> "AtomicScript":
        data = _as_dict(raw)
        return cls(
            id=str(data.get("id") or ""),
            name=str(data.get("name") or ""),
            version=_as_int(data.get("version")),
            compat=[str(item) for item in _as_list(data.get("compat"))],
            description=str(data.get("description") or ""),
            params=_as_dict(data.get("params")),
            steps=[ScriptStep.from_dict(item) for item in _as_list(data.get("steps"))],
            source_path=source_path,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "compat": list(self.compat),
            "description": self.description,
            "params": self.params,
            "steps": [step.to_dict() for step in self.steps],
        }


@dataclass
class PlanNode:
    type: str = ""
    id: str = ""
    ref: str = ""
    with_params: dict[str, Any] = field(default_factory=dict)
    nodes: list["PlanNode"] = field(default_factory=list)
    when: str = ""
    on_error: str = ""
    over: str = ""
    as_name: str = "account"
    times: Any = None
    until: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Any) -> "PlanNode":
        data = _as_dict(raw)
        node_type = str(data.get("type") or "")
        with_params = _as_dict(data.get("with"))
        known = {
            "type",
            "id",
            "ref",
            "with",
            "nodes",
            "when",
            "on_error",
            "over",
            "as",
            "times",
            "until",
        }
        return cls(
            type=node_type,
            id=str(data.get("id") or ""),
            ref=str(data.get("ref") or ""),
            with_params=with_params,
            nodes=[PlanNode.from_dict(item) for item in _as_list(data.get("nodes"))],
            when=str(data.get("when") or ""),
            on_error=str(data.get("on_error") or ""),
            over=str(data.get("over") or ""),
            as_name=str(data.get("as") or "account"),
            times=data.get("times"),
            until=str(data.get("until") or ""),
            extra={key: value for key, value in data.items() if key not in known},
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"type": self.type}
        if self.id:
            result["id"] = self.id
        if self.ref:
            result["ref"] = self.ref
        if self.with_params:
            result["with"] = self.with_params
        if self.nodes:
            result["nodes"] = [node.to_dict() for node in self.nodes]
        if self.when:
            result["when"] = self.when
        if self.on_error:
            result["on_error"] = self.on_error
        if self.over:
            result["over"] = self.over
        if self.type == "for_each":
            result["as"] = self.as_name
        if self.times is not None:
            result["times"] = self.times
        if self.until:
            result["until"] = self.until
        result.update(self.extra)
        return result


@dataclass
class Plan:
    id: str = ""
    name: str = ""
    version: int = 0
    description: str = ""
    trigger: dict[str, Any] = field(default_factory=dict)
    concurrency: int = 1
    snapshot: bool = True
    defaults: dict[str, Any] = field(default_factory=dict)
    nodes: list[PlanNode] = field(default_factory=list)
    source_path: str = ""

    @classmethod
    def from_dict(cls, raw: Any, source_path: str = "") -> "Plan":
        data = _as_dict(raw)
        return cls(
            id=str(data.get("id") or ""),
            name=str(data.get("name") or ""),
            version=_as_int(data.get("version")),
            description=str(data.get("description") or ""),
            trigger=_as_dict(data.get("trigger")),
            concurrency=_as_int(data.get("concurrency"), 1),
            snapshot=_as_bool(data.get("snapshot"), True),
            defaults=_as_dict(data.get("defaults")),
            nodes=[PlanNode.from_dict(item) for item in _as_list(data.get("nodes"))],
            source_path=source_path,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "trigger": self.trigger,
            "concurrency": self.concurrency,
            "snapshot": self.snapshot,
            "defaults": self.defaults,
            "nodes": [node.to_dict() for node in self.nodes],
        }


@dataclass
class ScenarioBundle:
    root: Path
    scripts: dict[str, AtomicScript] = field(default_factory=dict)
    plans: dict[str, Plan] = field(default_factory=dict)
    presets: dict[str, dict[str, Any]] = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)

    def report(self) -> ValidationReport:
        return ValidationReport(list(self.issues))


@dataclass
class RunContext:
    """一次 dry-run/运行的上下文；不包含密码。"""

    account: dict[str, Any] = field(default_factory=dict)
    accounts: list[dict[str, Any]] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    variables: dict[str, Any] = field(default_factory=dict)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    dry_run: bool = True

    def child(
        self,
        *,
        account: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        variables: dict[str, Any] | None = None,
    ) -> "RunContext":
        return RunContext(
            account=dict(account if account is not None else self.account),
            accounts=self.accounts,
            config=self.config,
            params={**self.params, **(params or {})},
            variables={**self.variables, **(variables or {})},
            run_id=self.run_id,
            dry_run=self.dry_run,
        )

    def _lookup(self, expression: str) -> tuple[bool, Any]:
        expression = expression.strip()
        if expression == "accounts.enabled":
            return True, [item for item in self.accounts if _as_bool(item.get("enabled"), True)]
        if expression == "accounts":
            return True, list(self.accounts)
        if expression == "run.id":
            return True, self.run_id
        if expression.startswith("account."):
            return True, self.account.get(expression.split(".", 1)[1], "")
        if expression.startswith("config."):
            return True, self.config.get(expression.split(".", 1)[1], "")
        if expression.startswith("params."):
            return True, self.params.get(expression.split(".", 1)[1], "")
        if expression.startswith("vars."):
            return True, self.variables.get(expression.split(".", 1)[1], "")
        if expression.startswith("env."):
            return True, os.environ.get(expression.split(".", 1)[1], "")
        return False, None

    def resolve(self, value: Any) -> Any:
        """解析 ${...}；未知变量保留原样，便于 dry-run 发现。"""
        if isinstance(value, dict):
            return {key: self.resolve(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.resolve(item) for item in value]
        if not isinstance(value, str):
            return value

        full = VARIABLE_RE.fullmatch(value.strip())
        if full:
            found, resolved = self._lookup(full.group(1))
            return resolved if found else value

        def replace(match: re.Match[str]) -> str:
            found, resolved = self._lookup(match.group(1))
            return str(resolved) if found else match.group(0)

        return VARIABLE_RE.sub(replace, value)

    def snapshot(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "account": _snapshot_account(self.account),
            "accounts": [_snapshot_account(item) for item in self.accounts],
            "config": dict(self.config),
            "params": dict(self.params),
            "variables": dict(self.variables),
            "dry_run": self.dry_run,
        }


@dataclass
class RunSnapshot:
    plan_id: str
    plan_version: int
    plan_digest: str
    script_versions: dict[str, int]
    script_digests: dict[str, str]
    preset_id: str
    preset_digest: str
    context: dict[str, Any]
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "plan_version": self.plan_version,
            "plan_digest": self.plan_digest,
            "script_versions": dict(self.script_versions),
            "script_digests": dict(self.script_digests),
            "preset_id": self.preset_id,
            "preset_digest": self.preset_digest,
            "context": self.context,
            "created_at": self.created_at,
        }
