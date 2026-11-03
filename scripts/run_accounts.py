#!/usr/bin/env python3
"""P5 五账号队列：预演或（管理员）执行登录→制造→退出。"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.admin import is_admin  # noqa: E402
from delta_ops.constants import DATA_DIR  # noqa: E402
from delta_ops.crafting import CraftStateStore, earliest_due  # noqa: E402
from delta_ops.flows.desktop import DesktopFlow  # noqa: E402
from delta_ops.pipeline import AccountPipeline  # noqa: E402
from delta_ops.queue_control import clear as clear_queue_control  # noqa: E402
from delta_ops.queue_control import read as read_queue_control  # noqa: E402
from delta_ops.scheduling import AccountScheduler  # noqa: E402
from delta_ops.storage import Store  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P5 五账号队列")
    parser.add_argument("--execute", action="store_true", help="真实执行（需管理员）")
    parser.add_argument("--launcher", default="", help="官方启动器 exe；默认读取设置里的路径")
    parser.add_argument("--daemon", action="store_true", help="后台常驻，等到点自动上号")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.execute and not is_admin():
        print("--execute 需要管理员权限", file=sys.stderr)
        return 3
    data = Store().load()
    launcher = args.launcher or data.settings.launcher_path
    if args.execute and not launcher:
        print("请先在设置里填写三角洲启动路径，或传 --launcher", file=sys.stderr)
        return 2
    craft_store = CraftStateStore(DATA_DIR / "craft_state.json")
    scheduler = AccountScheduler()
    for account in data.accounts:
        if not account.enabled:
            continue
        state = craft_store.load(account.name)
        due = earliest_due(state.departments)
        if due is not None:
            due += timedelta(minutes=max(0.0, data.settings.wake_buffer_minutes))
        else:
            # 新账号还没有制造状态：立即登录并建立四部门状态。
            due = datetime.now()
        scheduler.add(account.name, due_at=due, priority=account.priority)

    flow = DesktopFlow(launcher) if args.execute else None
    accounts = {account.name: account for account in data.accounts}

    def login(slot):
        account = accounts[slot.label]
        qq = (account.identity or "").strip()
        if not qq.isdigit():
            raise RuntimeError(f"{account.name} 的 identity 不是 QQ 号")
        assert flow is not None
        flow.login(qq)
        flow.enter_stronghold()

    def cycle(slot):
        assert flow is not None
        return flow.cycle(slot.label)

    def logout(slot):
        assert flow is not None
        flow.logout()

    pipeline = AccountPipeline(scheduler, login=login, cycle=cycle, logout=logout)
    if not args.execute:
        for step in pipeline.plan():
            print(step.describe())
        return 0

    check_period = max(1, int(data.settings.check_period_minutes * 60))
    retry_period = max(1, int(data.settings.retry_minutes * 60))
    daemon = args.daemon and data.settings.auto_mode
    attempts = 0

    while daemon or attempts < 5:
        attempts += 1
        while True:
            action = read_queue_control()
            if action == "stop":
                print("收到结束信号，停止队列")
                clear_queue_control()
                return 0
            if action != "pause":
                break
            print("队列已暂停，等待继续…")
            time.sleep(1.0)
        pipeline.now = datetime.now()
        try:
            steps = pipeline.run_once(execute=True)
        except Exception as exc:
            print(f"账号执行失败: {exc}", file=sys.stderr)
            if daemon:
                time.sleep(retry_period)
                continue
            return 1
        for step in steps:
            print(step.describe())
        if steps[0].kind in {"wait", "paused"}:
            if not daemon:
                break
            time.sleep(check_period)
    clear_queue_control()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
