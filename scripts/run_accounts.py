#!/usr/bin/env python3
"""命令行入口：登录 → 烽火地带 → 特勤处 → 四部门 → 退出。

图形界面是常规入口；这个脚本便于排障或计划任务。
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.admin import is_admin  # noqa: E402
from delta_ops.constants import DATA_DIR  # noqa: E402
from delta_ops.crafting import CraftStateStore  # noqa: E402
from delta_ops.logging_setup import mask_qq  # noqa: E402
from delta_ops.queue_control import clear as clear_queue_control  # noqa: E402
from delta_ops.queue_control import read as read_queue_control  # noqa: E402
from delta_ops.run_control import RunControl  # noqa: E402
from delta_ops.runner import AccountRunner, runnable_accounts  # noqa: E402
from delta_ops.storage import Store  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="BetterDF 账号队列")
    parser.add_argument("--execute", action="store_true", help="真实执行（需管理员）")
    parser.add_argument("--launcher", default="", help="官方启动器 exe；默认读取设置里的路径")
    return parser.parse_args()


def watch_control(control: RunControl) -> None:
    """把 data/queue_control.json 映射到 RunControl（兼容旧脚本）。"""
    while not control.stopped:
        action = read_queue_control()
        if action == "stop":
            control.stop()
            return
        if action == "pause":
            control.pause()
        elif action in {"run", "resume"}:
            control.resume()
        time.sleep(0.5)


def main() -> int:
    args = parse_args()
    data = Store().load()
    launcher = args.launcher or data.settings.launcher_path
    accounts = runnable_accounts(data)
    if not args.execute:
        if not accounts:
            print("没有启用的账号")
            return 0
        for account in accounts:
            print(f"{account.name}\tQQ={mask_qq(account.identity)}\t优先级={account.priority}")
        return 0
    if not is_admin():
        print("--execute 需要管理员权限", file=sys.stderr)
        return 3
    if not launcher:
        print("请先在设置里填写三角洲启动路径，或传 --launcher", file=sys.stderr)
        return 2

    clear_queue_control()
    control = RunControl()
    watcher = threading.Thread(target=watch_control, args=(control,), daemon=True)
    watcher.start()
    try:
        runner = AccountRunner(
            data,
            CraftStateStore(DATA_DIR / "craft_state.json"),
            launcher=launcher,
            control=control,
            on_event=lambda level, message: print(f"{level:<8} {message}", flush=True),
        )
        summary = runner.run()
        return 0 if summary.failed == 0 and not summary.stopped else 1
    finally:
        clear_queue_control()


if __name__ == "__main__":
    raise SystemExit(main())
