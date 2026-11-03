#!/usr/bin/env python3
"""P4 一键补齐第二步：在“一键补齐清单”里点总价按钮确认。

默认预演；--execute 才点击（需管理员）。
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
    parser = argparse.ArgumentParser(description="P4 确认一键补齐（默认预演）")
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
        frame = runner.frame_provider()
        if runner._locate("一键补齐清单") is None:
            print("当前不在“一键补齐清单”弹窗", file=sys.stderr)
            return 2
        height, width = frame.shape[:2]
        target = (int(width * 0.500), int(height * 0.679))
        print(f"确认按钮 @ {target}")
        if not args.execute:
            print("预演完成：没有点击。")
            return 0
        runner.clicker(*target)
        time.sleep(max(0.5, args.wait))
        for item in runner.ocr.read(runner.frame_provider()):
            text = redact_text(item.text)
            if text:
                print(f"[OCR] {text}")
    except Exception as exc:
        print(f"确认补齐失败: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
