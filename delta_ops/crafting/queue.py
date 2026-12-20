"""部门物品队列（DeltaForceSS 式）：[物品名, 数量]，-1 表示无限。"""

from __future__ import annotations

from typing import Any


def normalize_queues(raw: Any) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    source = raw if isinstance(raw, dict) else {}
    for key in ("tech", "work", "medical", "armor"):
        items = source.get(key)
        queue: list[dict] = []
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    name = str(item.get("name") or "").strip()
                    try:
                        count = int(item.get("count", -1))
                    except (TypeError, ValueError):
                        count = -1
                elif isinstance(item, (list, tuple)) and item:
                    name = str(item[0]).strip()
                    try:
                        count = int(item[1]) if len(item) > 1 else -1
                    except (TypeError, ValueError):
                        count = -1
                else:
                    name = str(item or "").strip()
                    count = -1
                if name:
                    queue.append({"name": name, "count": count})
        result[key] = queue
    return result


def queues_from_items(items: dict[str, list[str]]) -> dict[str, list[dict]]:
    """旧版只有物品名：迁移成无限次队列。"""
    result: dict[str, list[dict]] = {}
    for key in ("tech", "work", "medical", "armor"):
        result[key] = [
            {"name": str(name).strip(), "count": -1}
            for name in (items.get(key) or [])
            if str(name).strip()
        ]
    return result


def next_item(queue: list[dict]) -> str:
    for entry in queue or []:
        try:
            count = int(entry.get("count", -1))
        except (TypeError, ValueError):
            count = -1
        if count != 0 and str(entry.get("name") or "").strip():
            return str(entry["name"]).strip()
    return ""


def consume(queue: list[dict]) -> bool:
    """成功制造后数量 -1；-1 无限不减。返回是否发生了修改。"""
    for entry in queue or []:
        try:
            count = int(entry.get("count", -1))
        except (TypeError, ValueError):
            count = -1
        if count == 0 or not str(entry.get("name") or "").strip():
            continue
        if count > 0:
            entry["count"] = count - 1
            return True
        return False
    return False
