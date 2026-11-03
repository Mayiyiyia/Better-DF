#!/usr/bin/env python3
"""校验 scenarios/scripts、scenarios/plans，并可 dry-run 一个计划。

用法：
    python scripts/validate_scenarios.py
    python scripts/validate_scenarios.py --strict
    python scripts/validate_scenarios.py --dry-run-plan five_account_round --accounts 5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from delta_ops.scenario import (  # noqa: E402
    RunContext,
    ScenarioDependencyError,
    dry_run_plan,
    load_bundle,
    validate_bundle,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Delta Ops 场景/计划校验器")
    parser.add_argument("--root", default=str(ROOT / "scenarios"), help="scenarios 目录")
    parser.add_argument(
        "--templates",
        default=str(ROOT / "assets" / "templates"),
        help="模板目录",
    )
    parser.add_argument("--strict", action="store_true", help="警告也视为失败")
    parser.add_argument("--dry-run-plan", default="", help="只遍历指定计划，不执行")
    parser.add_argument("--accounts", type=int, default=1, help="dry-run 的演示账号数")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        bundle = load_bundle(Path(args.root))
    except ScenarioDependencyError as exc:
        print(f"依赖错误: {exc}", file=sys.stderr)
        return 2

    report = validate_bundle(bundle, Path(args.templates))

    dry_result = None
    if args.dry_run_plan:
        count = max(1, min(args.accounts, 20))
        accounts = [
            {"label": f"演示账号 {index + 1:02d}", "qq": f"demo{index + 1:02d}", "enabled": True}
            for index in range(count)
        ]
        context = RunContext(
            account=accounts[0],
            accounts=accounts,
            config={"allow_auto_consent": True, "launcher_path": "<官方启动器路径>"},
            dry_run=True,
        )
        dry_result = dry_run_plan(args.dry_run_plan, bundle, context)

    if args.json:
        payload = {"validation": report.to_dict()}
        if dry_result is not None:
            payload["dry_run"] = dry_result.to_dict()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(report.format_text())
        if dry_result is not None:
            print("\n=== DRY RUN ===")
            print(dry_result.format_text())

    if not report.ok:
        return 1
    if args.strict and report.warnings:
        return 1
    if dry_result is not None and not dry_result.ok:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
