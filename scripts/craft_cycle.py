#!/usr/bin/env python3
"""P4 单账号四部门循环：到期领取 → 重新生产。默认只预演。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.admin import is_admin  # noqa: E402
from delta_ops.constants import DATA_DIR  # noqa: E402
from delta_ops.crafting import CraftActionRunner, CraftStateStore  # noqa: E402
from delta_ops.crafting.cycle import CraftCycle  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P4 单账号四部门循环（默认预演）")
    parser.add_argument("--account", default="账号 01")
    parser.add_argument("--execute", action="store_true", help="真实点击（需管理员）")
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
    cycle = CraftCycle(state, runner)
    actions = cycle.plan()
    for action in actions:
        print(action.describe())
    if not args.execute:
        print("预演完成：没有点击。")
        return 0
    try:
        cycle.run(execute=True)
    except Exception as exc:
        print(f"循环执行失败: {exc}", file=sys.stderr)
        return 1
    store.save(args.account, state)
    print("循环执行完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
