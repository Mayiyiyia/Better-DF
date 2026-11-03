#!/usr/bin/env python3
"""P4 四部门总览批量领取：点物品卡 → 获得奖励 → 继续。

默认只预演；--execute 才点击（需管理员）。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.admin import is_admin  # noqa: E402
from delta_ops.constants import DATA_DIR  # noqa: E402
from delta_ops.crafting import (  # noqa: E402
    CraftActionRunner,
    CraftStateStore,
    DEPARTMENT_NAMES,
)

DEFAULT_DEPTS = ["work", "medical", "armor"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P4 批量领取（默认预演）")
    parser.add_argument("--depts", nargs="+", choices=list(DEPARTMENT_NAMES), default=DEFAULT_DEPTS)
    parser.add_argument("--account", default="账号 01")
    parser.add_argument("--execute", action="store_true", help="真实点击（需管理员）")
    parser.add_argument("--timeout", type=float, default=12.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.execute and not is_admin():
        print("--execute 需要管理员权限", file=sys.stderr)
        return 3

    store = CraftStateStore(DATA_DIR / "craft_state.json")
    state = store.load(args.account)
    try:
        runner = CraftActionRunner.from_desktop(state, dry_run=not args.execute)
    except Exception as exc:
        print(f"初始化动作层失败: {exc}", file=sys.stderr)
        return 1

    for key in args.depts:
        if key not in DEPARTMENT_NAMES:
            print(f"未知部门: {key}", file=sys.stderr)
            return 2
        try:
            plan = runner.claim_ready(key, timeout=args.timeout)
        except Exception as exc:
            print(f"{DEPARTMENT_NAMES[key]} 领取失败: {exc}", file=sys.stderr)
            return 1
        print(plan.describe())
        if args.execute:
            state.set_status(key, "idle")
            store.save(args.account, state)
            time.sleep(1.0)

    if not args.execute:
        print("预演完成：没有点击。加 --execute（管理员）才会真实领取。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
