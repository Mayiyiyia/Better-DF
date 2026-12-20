"""启动自检（登录前快速失败）：必需资源文件齐全性。

背景（2026-12-20 AutoMAS 实测）：打包 robocopy 按目录名排除
data，把 assets/data/delta_items.yaml 一并删掉，账号登录进特勤处
后才因缺物品库失败、反复重试。现在启动时先查，缺失立即报错，
不登录、不浪费整轮重试。
"""

from __future__ import annotations

from pathlib import Path

from .constants import ITEM_DB_PATH


def item_db_error(path: Path | None = None) -> str | None:
    """物品库文件可用返回 None，否则返回明确的错误说明。"""
    target = Path(path) if path is not None else ITEM_DB_PATH
    if not target.is_file():
        return (
            f"物品库文件缺失：{target}（assets\\data\\delta_items.yaml）。"
            "打包/复制时漏掉了 assets\\data，请重新打包或把该文件补回后重跑；"
            "已在登录前停止，未登录任何账号"
        )
    try:
        if target.stat().st_size == 0:
            return f"物品库文件为空：{target}，请重新打包后重跑；已在登录前停止"
    except OSError as exc:
        return f"物品库文件不可读：{target}（{exc}）；已在登录前停止"
    # 能解析就顺带校验结构；PyYAML 缺失时只查存在性，不误杀。
    try:
        import yaml  # type: ignore
    except Exception:
        return None
    try:
        raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return f"物品库文件解析失败：{target}（{exc}）；已在登录前停止"
    departments = raw.get("departments") if isinstance(raw, dict) else None
    if not isinstance(departments, dict) or not departments:
        return f"物品库文件内容异常（无 departments）：{target}；已在登录前停止"
    return None
