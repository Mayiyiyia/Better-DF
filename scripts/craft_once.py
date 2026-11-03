#!/usr/bin/env python3
"""P4 单部门动作入口：默认预演；--execute 才点击。

示例：
    python scripts/craft_once.py --dept armor --collect
    python scripts/craft_once.py --dept armor --collect --execute
    python scripts/craft_once.py --check
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.admin import is_admin  # noqa: E402
from delta_ops.constants import DATA_DIR  # noqa: E402
from delta_ops.crafting import (  # noqa: E402
    DEPARTMENTS,
    DEPARTMENT_NAMES,
    CraftActionRunner,
    CraftState,
    CraftStateStore,
    format_timer,
)
from delta_ops.crafting.reader import read_stronghold_status  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P4 单部门领取/续造（默认只预演）")
    parser.add_argument("--account", default="账号 01", help="状态文件中的账号标识")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="只读四部门计时器")
    group.add_argument("--collect", action="store_true", help="领取当前部门")
    group.add_argument("--start", action="store_true", help="开始制造当前部门")
    parser.add_argument("--dept", choices=DEPARTMENTS, default="armor")
    parser.add_argument("--detail", action="store_true", help="按当前部门详情页读取（配合 --check）")
    parser.add_argument("--open", action="store_true", help="先从特勤处主界面打开部门")
    parser.add_argument("--execute", action="store_true", help="真实点击（需管理员）")
    parser.add_argument("--timeout", type=float, default=12.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.check and args.detail:
        try:
            runner = CraftActionRunner.from_desktop(
                CraftStateStore(DATA_DIR / "craft_state.json").load(args.account),
                dry_run=True,
            )
            status, timer = runner.detect_status()
        except Exception as exc:
            print(f"详情页读取失败: {exc}", file=sys.stderr)
            return 1
        print(
            f"{DEPARTMENT_NAMES[args.dept]}: {status}"
            + (f" 剩余 {format_timer(timer)}" if timer is not None else "")
        )
        return 0

    if args.check:
        try:
            result = read_stronghold_status("三角洲行动", account_label=args.account)
        except Exception as exc:
            print(f"只读检查失败: {exc}", file=sys.stderr)
            return 1
        for key in DEPARTMENTS:
            department = result.state.get(key)
            extra = (
                f" 剩余 {format_timer(department.remaining_seconds)}"
                if department.remaining_seconds is not None
                else ""
            )
            print(f"{DEPARTMENT_NAMES[key]}: {department.label}{extra}")
        CraftStateStore(DATA_DIR / "craft_state.json").save(args.account, result.state)
        return 0

    if args.execute and not is_admin():
        print("--execute 需要管理员权限（否则点击会被 UIPI 拦截）", file=sys.stderr)
        return 3

    store = CraftStateStore(DATA_DIR / "craft_state.json")
    state = store.load(args.account)
    try:
        runner = CraftActionRunner.from_desktop(state, dry_run=not args.execute)
    except Exception as exc:
        print(f"初始化动作层失败: {exc}", file=sys.stderr)
        return 1

    if args.open:
        try:
            open_plan = runner.open_department(args.dept)
            print(open_plan.describe())
        except Exception as exc:
            print(f"打开部门失败: {exc}", file=sys.stderr)
            return 1
        if not args.execute:
            print("预演完成：只定位部门入口，没有点击。")
            return 0

    status, timer = runner.detect_status()
    print(f"{DEPARTMENT_NAMES[args.dept]} 当前识别: {status}" + (f" ({timer}s)" if timer else ""))
    if args.collect:
        if status != "completed":
            print("当前部门不是“待领取”，不执行领取", file=sys.stderr)
            return 2
        try:
            plan = runner.collect(args.dept)
            print(plan.describe())
            if args.execute:
                final, _ = runner.wait_for_status("idle", timeout=args.timeout)
                if final != "idle":
                    print(f"领取后状态未变为空闲: {final}", file=sys.stderr)
                    return 2
                state.set_status(args.dept, "idle")
                store.save(args.account, state)
        except Exception as exc:
            print(f"领取失败: {exc}", file=sys.stderr)
            return 1
    else:
        if status != "idle":
            print("当前部门不是“空闲”，不执行开始制造", file=sys.stderr)
            return 2
        try:
            plan = runner.start(args.dept)
            print(plan.describe())
            if args.execute:
                final, seconds = runner.wait_for_status("crafting", timeout=args.timeout)
                if final != "crafting" or seconds is None:
                    print(f"开始制造后未识别到计时器: {final}", file=sys.stderr)
                    return 2
                state.set_status(args.dept, "crafting", remaining_seconds=seconds, confidence=0.9)
                store.save(args.account, state)
        except Exception as exc:
            print(f"开始制造失败: {exc}", file=sys.stderr)
            return 1

    if not args.execute:
        print("预演完成：没有点击。加 --execute（管理员）才会真实点击。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
