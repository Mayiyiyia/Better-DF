"""制造状态本地持久化（JSON，按账号分桶）。"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from ..utils import atomic_write_text
from .models import (
    DEPARTMENTS,
    CraftPlan,
    CraftState,
    DepartmentSpec,
    DepartmentState,
)


class CraftStateStore:
    # 界面读、后台线程写，多个实例共享同一把锁。
    _lock = threading.RLock()

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def _read_all(self) -> dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                return {}
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                return raw if isinstance(raw, dict) else {}
            except (OSError, json.JSONDecodeError, TypeError):
                return {}

    def load(self, account_label: str, fallback: CraftState | None = None) -> CraftState:
        raw = self._read_all()
        snapshot = raw.get("accounts", {}).get(account_label)
        if not isinstance(snapshot, dict):
            return fallback or CraftState.initial(CraftPlan.default(account_label))
        plan_raw = snapshot.get("plan", {})
        specs: dict[str, DepartmentSpec] = {}
        for key in DEPARTMENTS:
            item = (plan_raw.get("specs") or {}).get(key, {})
            specs[key] = DepartmentSpec(
                key=key,
                name=str(item.get("name", "")),
                item=str(item.get("item", "")),
                enabled=bool(item.get("enabled", True)),
            )
        plan = CraftPlan(account_label=account_label, specs=specs)
        state = CraftState.initial(plan)
        for key in DEPARTMENTS:
            item = (snapshot.get("departments") or {}).get(key, {})
            due = item.get("due_at") or None
            try:
                due_at = datetime.fromisoformat(due) if due else None
            except ValueError:
                due_at = None
            state.departments[key] = DepartmentState(
                key=key,
                status=str(item.get("status", "unknown")),
                remaining_seconds=item.get("remaining_seconds"),
                due_at=due_at,
                last_error=str(item.get("last_error", "")),
                confidence=float(item.get("confidence", 0) or 0),
            )
        return state

    def save(self, account_label: str, state: CraftState) -> None:
        with self._lock:
            raw = self._read_all()
            accounts = raw.setdefault("accounts", {})
            accounts[account_label] = state.snapshot()
            raw["version"] = 1
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps(raw, ensure_ascii=False, indent=2))
