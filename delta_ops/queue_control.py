"""账号队列的 CLI 控制信号：run / pause / stop。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .constants import DATA_DIR


def control_path() -> Path:
    return DATA_DIR / "queue_control.json"


def request(action: str, path: Path | None = None) -> None:
    target = path or control_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"action": action}, ensure_ascii=False), encoding="utf-8")


def read(path: Path | None = None) -> str:
    target = path or control_path()
    try:
        raw: Any = json.loads(target.read_text(encoding="utf-8"))
        return str(raw.get("action", ""))
    except (OSError, ValueError, TypeError):
        return ""


def clear(path: Path | None = None) -> None:
    target = path or control_path()
    try:
        target.unlink()
    except FileNotFoundError:
        pass
