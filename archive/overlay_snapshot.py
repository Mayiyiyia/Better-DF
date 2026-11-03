"""开发用：截取悬浮日志窗（临时关闭截图排除）。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from delta_ops.windows import enable_dpi_awareness  # noqa: E402

enable_dpi_awareness()

from PIL import ImageGrab  # noqa: E402

from delta_ops.gui.app import create_app  # noqa: E402


def main() -> int:
    app = create_app()
    app.root.update()
    app.root.attributes("-topmost", True)
    app.root.deiconify()
    app.root.lift()
    for _ in range(20):
        app.root.update()
        time.sleep(0.08)
    overlay = app.overlay
    overlay.set_state("running")
    overlay.set_context("账号 01", "日常巡检（示例）")
    overlay.update_stats(137, 28, 4, 1, 0)
    for index, (level, message) in enumerate(
        [
            ("INFO", "── 账号 1/2：账号 01 ──"),
            ("INFO", "任务方案：日常巡检（示例）"),
            ("INFO", "→ 识别「进入特勤处」"),
            ("INFO", "匹配成功：进入特勤处.png 相似度 0.96"),
            ("INFO", "已点击 (982, 614)"),
            ("INFO", "→ 等待界面反馈"),
            ("WARNING", "目标窗口保持前台，继续执行"),
            ("INFO", "→ 保存点击结果"),
        ]
    ):
        overlay.append_log({"clock": f"18:22:{10 + index:02d}", "level": level, "message": message})
    overlay.show(force=True)
    for _ in range(18):
        app.root.update()
        time.sleep(0.08)
    app.root.iconify()
    for _ in range(10):
        app.root.update()
        time.sleep(0.08)
    app.root.update()
    time.sleep(0.25)
    x = overlay.window.winfo_rootx()
    y = overlay.window.winfo_rooty()
    w = overlay.window.winfo_width()
    h = overlay.window.winfo_height()
    path = ROOT / "docs" / "ui_overlay.png"
    ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(path)
    print(f"overlay: {path} ({w}x{h}) at {x},{y}")
    app.overlay.destroy()
    app.root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
