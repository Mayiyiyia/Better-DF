#!/usr/bin/env python3
"""P3 单账号登录骨架：只输入 QQ，等待启动器回填密码，不保存/不输入密码。

用法：
    python scripts/login_once.py --launcher "E:\\...\\delta_force_launcher.exe" --qq 123456789 --auto-consent
    python scripts/login_once.py --check
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.admin import is_admin  # noqa: E402
from delta_ops.scenario import RunContext, load_bundle, validate_bundle  # noqa: E402
from delta_ops.scenario.executor import ScriptExecutionError, ScriptExecutor  # noqa: E402
from delta_ops.diagnostics.ocr import create_ocr_engine  # noqa: E402
from delta_ops.scenario.models import mask_sensitive  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="P3 单账号登录骨架（不保存密码）")
    parser.add_argument("--launcher", default="", help="官方启动器 exe 路径")
    parser.add_argument("--qq", default="", help="要登录的 QQ 号（只在本机内存使用）")
    parser.add_argument("--auto-consent", action="store_true", help="授权代勾选登录协议")
    parser.add_argument("--check", action="store_true", help="只检查窗口/区域/OCR，不输入")
    parser.add_argument("--skip-close", action="store_true", help="跳过关闭游戏/启动器（调试用）")
    parser.add_argument("--profile", default=str(ROOT / "assets" / "regions" / "official_launcher.yaml"))
    parser.add_argument("--templates", default=str(ROOT / "assets" / "templates"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    bundle = load_bundle(ROOT / "scenarios")
    report = validate_bundle(bundle, Path(args.templates))
    if not report.ok:
        print(report.format_text())
        return 1

    executor = ScriptExecutor(
        bundle,
        templates_dir=args.templates,
        profile_path=args.profile,
        dry_run=args.check,
    )

    if args.check:
        try:
            executor._window("三角洲行动", "TWINCONTROL", timeout=5)
            frame = executor._capture()
            engine = create_ocr_engine(True)
            blocks = engine.read(frame)
            print(f"窗口: {executor.window_title} hwnd={executor.window_hwnd}")
            print(f"客户区: {executor.window_area.width}x{executor.window_area.height}")
            print(f"OCR: available={engine.available} blocks={len(blocks)}")
            region_errors = 0
            for name in ("qq_field", "password_field", "agree_checkbox", "login_button"):
                try:
                    region = executor._region(f"official_launcher.{name}")
                    print(f"区域 {name}: {region}")
                except Exception as exc:
                    region_errors += 1
                    print(f"[ERROR] 区域 {name}: {exc}")
            print("CHECK ONLY：没有输入、没有登录")
            return 1 if region_errors else 0
        except Exception as exc:
            print(f"检查失败: {exc}", file=sys.stderr)
            return 1

    if not args.launcher or not Path(args.launcher).exists():
        print("需要 --launcher 指向官方启动器 exe", file=sys.stderr)
        return 2
    if not args.qq.strip():
        print("需要 --qq（只在本机内存使用，不写入配置/日志）", file=sys.stderr)
        return 2
    if not is_admin():
        print(
            "当前不是管理员权限。官方启动器/游戏通常是管理员进程，"
            "普通权限的模拟点击会被 Windows UIPI 拦截。\n"
            "请右键终端/PowerShell 选择“以管理员身份运行”，再执行本命令；"
            "或使用 --check 只做只读检查。",
            file=sys.stderr,
        )
        return 3

    context = RunContext(
        account={"label": "单账号", "qq": args.qq.strip()},
        config={
            "launcher_path": args.launcher,
            "allow_auto_consent": bool(args.auto_consent),
        },
        dry_run=False,
    )
    print(f"账号: {mask_sensitive(args.qq.strip())}；密码由启动器回填")
    skip = {"close_game", "close_launcher"} if args.skip_close else set()
    result = executor.run_script("login_official", context, skip_steps=skip)
    print(result.summary())
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
