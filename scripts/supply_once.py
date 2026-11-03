#!/usr/bin/env python3
"""P4 材料补齐：点击当前页面的“一键补齐”，默认只预演。

真实执行：--execute（需管理员）。当前只点补齐，不点制造。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.admin import is_admin  # noqa: E402
from delta_ops.crafting import CraftActionRunner, CraftState  # noqa: E402
from delta_ops.diagnostics.redact import redact_text  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P4 一键补齐（默认预演）")
    parser.add_argument("--text", default="一键补齐")
    parser.add_argument("--execute", action="store_true", help="真实点击（需管理员）")
    parser.add_argument("--wait", type=float, default=2.5)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.execute and not is_admin():
        print("--execute 需要管理员权限", file=sys.stderr)
        return 3
    try:
        runner = CraftActionRunner.from_desktop(CraftState.initial(), dry_run=not args.execute)
        block = runner._locate(args.text)
    except Exception as exc:
        print(f"初始化失败: {exc}", file=sys.stderr)
        return 1
    if block is None:
        print(f"未找到「{args.text}」", file=sys.stderr)
        return 2
    center = runner._center(block)
    print(f"定位「{args.text}」@ {center}")
    if not args.execute:
        print("预演完成：没有点击。加 --execute（管理员）才会补齐。")
        return 0
    runner.clicker(*center)
    time.sleep(max(0.5, args.wait))
    try:
        blocks = runner.ocr.read(runner.frame_provider())
        for item in blocks:
            text = redact_text(item.text)
            if text:
                print(f"[OCR] {text}")
    except Exception as exc:
        print(f"[WARN] 补齐后读取画面失败: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
