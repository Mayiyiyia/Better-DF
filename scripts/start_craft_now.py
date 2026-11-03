#!/usr/bin/env python3
"""P4 当前部门页点击底部“制造”。默认预演；--execute 需管理员。"""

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
    parser = argparse.ArgumentParser(description="P4 点击当前页“制造”（默认预演）")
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
        blocks = runner.ocr.read(frame)
        height = frame.shape[0]
        candidates = []
        for block in blocks:
            if not any(word in block.text for word in ("制造", "生产")):
                continue
            if "升级" in block.text:
                continue
            _x, cy = runner._center(block)
            if cy >= height * 0.62:
                candidates.append((cy, block))
        if not candidates:
            print("未找到底部“生产/制造”按钮", file=sys.stderr)
            return 2
        _cy, button = max(candidates, key=lambda item: item[0])
        center = runner._center(button)
        print(f"定位「{button.text}」@ {center}")
        if not args.execute:
            print("预演完成：没有点击。")
            return 0
        runner.clicker(*center)
        time.sleep(max(0.5, args.wait))
        for item in runner.ocr.read(runner.frame_provider()):
            text = redact_text(item.text)
            if text:
                print(f"[OCR] {text}")
    except Exception as exc:
        print(f"制造失败: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
