"""程序入口。

用法：
    python main.py                启动操作台
    python main.py --self-test    运行离线自检
    python main.py --data-dir D:\\delta_data
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# PyInstaller --windowed 下 stdout/stderr 为 None；部分依赖仍会 print。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="BetterDF - 特勤处视觉自动化助手")
    parser.add_argument("--self-test", action="store_true", help="运行离线自检后退出")
    parser.add_argument("--data-dir", type=str, default="", help="自定义配置数据目录")
    parser.add_argument("--version", action="store_true", help="显示版本号")
    parser.add_argument("--list-windows", action="store_true", help="列出可见窗口后退出")
    parser.add_argument("--diagnose", action="store_true", help="只读诊断（不点击、不登录）")
    parser.add_argument("--window", type=str, default="三角洲行动", help="诊断窗口标题关键字")
    parser.add_argument("--out", type=str, default="", help="诊断输出目录")
    parser.add_argument("--no-ocr", action="store_true", help="诊断时跳过 OCR")
    parser.add_argument("--zip", action="store_true", help="诊断结束后打包 zip")
    parser.add_argument("--theme", choices=["system", "light", "dark"], default="", help="覆盖界面主题")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.version:
        from delta_ops import VERSION

        print(f"BetterDF {VERSION}")
        return 0
    if args.data_dir:
        path = Path(args.data_dir).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        os.environ["DELTA_OPS_DATA"] = str(path)

    if args.list_windows:
        if sys.platform != "win32":
            print("窗口枚举仅支持 Windows。", file=sys.stderr)
            return 1
        from delta_ops.windows import enable_dpi_awareness, list_windows

        enable_dpi_awareness()
        for item in list_windows():
            print(
                f"hwnd={item.hwnd}  {item.width}x{item.height}  "
                f"class={item.class_name}  exe={item.exe}  title={item.title}"
            )
        return 0

    if args.diagnose:
        if sys.platform != "win32":
            print("只读诊断仅支持 Windows。", file=sys.stderr)
            return 1
        from delta_ops.diagnostics import run_diagnostic

        result = run_diagnostic(
            window_query=args.window,
            out_dir=args.out or None,
            use_ocr=not args.no_ocr,
            zip_output=args.zip,
        )
        print(result.summary())
        return 0 if result.ok else 1

    if args.self_test:
        from delta_ops.selftest import run_self_test

        return run_self_test()

    if sys.platform != "win32":
        print("该工具依赖 Windows 窗口 API 与 SendInput，请在 Windows 10/11 上运行。", file=sys.stderr)
        return 1

    from delta_ops.windows import enable_dpi_awareness

    enable_dpi_awareness()
    try:
        from delta_ops.qtui.app import main as run_qt_app

        return run_qt_app()
    except Exception as exc:
        import traceback

        traceback.print_exc()
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("BetterDF 启动失败", f"{exc}\n\n请查看 logs/ 下的日志。")
            root.destroy()
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
