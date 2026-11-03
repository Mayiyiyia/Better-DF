#!/usr/bin/env python3
"""P4 当前部门页一键流程：补齐 → 确认清单 → 生产。默认预演。"""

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
    parser = argparse.ArgumentParser(description="P4 当前部门补齐并生产（默认预演）")
    parser.add_argument("--execute", action="store_true", help="真实点击（需管理员）")
    return parser.parse_args()


def _locate(runner, text):
    return runner._locate(text)


def main() -> int:
    args = parse_args()
    if args.execute and not is_admin():
        print("--execute 需要管理员权限", file=sys.stderr)
        return 3
    try:
        runner = CraftActionRunner.from_desktop(CraftState.initial(), dry_run=not args.execute)
        frame = runner.frame_provider()
        if _locate(runner, "请放入生产图纸") is not None:
            height, width = frame.shape[:2]
            target = (int(width * 0.172), int(height * 0.208))
            print(f"定位「左侧第一个图纸」@ {target}")
            if args.execute:
                runner.clicker(*target)
                time.sleep(1.0)
        supply = _locate(runner, "一键补齐")
        if supply is not None:
            center = runner._center(supply)
            print(f"定位「一键补齐」@ {center}")
            if args.execute:
                runner.clicker(*center)
                time.sleep(2.0)
        else:
            print("未发现「一键补齐」，假设材料已足够")

        confirm = _locate(runner, "一键补齐清单")
        if confirm is not None:
            height, width = runner.frame_provider().shape[:2]
            target = (int(width * 0.500), int(height * 0.679))
            print(f"定位「确认补齐」@ {target}")
            if args.execute:
                runner.clicker(*target)
                time.sleep(2.0)

        frame = runner.frame_provider()
        height = frame.shape[0]
        blocks = runner.ocr.read(frame)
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
            print("未找到底部「生产/制造」按钮", file=sys.stderr)
            return 2
        _cy, button = max(candidates, key=lambda item: item[0])
        center = runner._center(button)
        print(f"定位「{button.text}」@ {center}")
        if not args.execute:
            print("预演完成：没有点击。")
            return 0
        runner.clicker(*center)
        time.sleep(2.5)
        for item in runner.ocr.read(runner.frame_provider()):
            text = redact_text(item.text)
            if text:
                print(f"[OCR] {text}")
    except Exception as exc:
        print(f"执行失败: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
