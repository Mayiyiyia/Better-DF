"""安全演示靶场：一个本地窗口，用来验证「截图 → 模板匹配 → 点击」链路。

启动后，在操作台中启用「演示账号（靶场）」并运行「演示：识别并点击靶场」方案。
点击成功会写入 demo/status.json，并更新窗口中的状态文字。
"""

from __future__ import annotations

import argparse
import json
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from delta_ops.windows import enable_dpi_awareness  # noqa: E402

enable_dpi_awareness()

ASSETS = ROOT / "assets"


class DemoRange:
    def __init__(self, status_file: Path, auto_close: float = 0):
        self.status_file = status_file
        self.clicks = 0
        self.root = tk.Tk()
        self.root.title("DELTA OPS 演示靶场")
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        width = min(980, sw - 100)
        height = min(640, sh - 140)
        x = max(0, (sw - width) // 2)
        y = max(0, (sh - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(900, 580)
        self.root.configure(bg="#0A0E13")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Escape>", lambda _e: self.close())
        self._build()
        if auto_close > 0:
            self.root.after(int(auto_close * 1000), self.close)

    def _build(self) -> None:
        header = tk.Frame(self.root, bg="#0D1219", height=64)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="▲", bg="#0D1219", fg="#F0B43C", font=("Microsoft YaHei UI", 18, "bold")).pack(side="left", padx=(22, 8))
        tk.Label(header, text="DELTA OPS", bg="#0D1219", fg="#E8EEF5", font=("Microsoft YaHei UI", 13, "bold")).pack(side="left")
        tk.Label(header, text="  演示靶场 / DEMO RANGE", bg="#0D1219", fg="#7E8EA0", font=("Consolas", 9)).pack(side="left", pady=(4, 0))
        tk.Label(header, text="本地测试窗口 · 无游戏数据", bg="#0D1219", fg="#43D18B", font=("Microsoft YaHei UI", 9)).pack(side="right", padx=22)

        body = tk.Frame(self.root, bg="#0A0E13")
        body.pack(fill="both", expand=True)
        sidebar = tk.Frame(body, bg="#0D1219", width=210)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Label(sidebar, text="特勤处", bg="#0D1219", fg="#F0B43C", font=("Microsoft YaHei UI", 11, "bold"), anchor="w").pack(fill="x", padx=24, pady=(24, 12))
        for text, active in [("行动准备", True), ("干员管理", False), ("仓库", False), ("任务档案", False)]:
            row = tk.Frame(sidebar, bg="#151F29" if active else "#0D1219")
            row.pack(fill="x", padx=10, pady=2)
            tk.Frame(row, bg="#F0B43C" if active else "#0D1219", width=3).pack(side="left", fill="y")
            tk.Label(row, text=text, bg=row.cget("bg"), fg="#E8EEF5" if active else "#7E8EA0", font=("Microsoft YaHei UI", 10), anchor="w").pack(fill="x", padx=14, pady=10)
        tk.Label(sidebar, text="演示窗口\n用于验证视觉识别\n与键鼠点击", bg="#0D1219", fg="#5A6A7C", font=("Microsoft YaHei UI", 8), justify="left", anchor="w").pack(side="bottom", fill="x", padx=24, pady=22)

        main = tk.Frame(body, bg="#0A0E13")
        main.pack(side="left", fill="both", expand=True, padx=42, pady=32)
        tk.Label(main, text="行动准备", bg="#0A0E13", fg="#E8EEF5", font=("Microsoft YaHei UI", 22, "bold"), anchor="w").pack(fill="x")
        tk.Label(main, text="特勤处 · BLACK SITE", bg="#0A0E13", fg="#7E8EA0", font=("Microsoft YaHei UI", 9), anchor="w").pack(fill="x", pady=(4, 24))

        card = tk.Frame(main, bg="#111820", highlightthickness=1, highlightbackground="#233241")
        card.pack(fill="both", expand=True)
        tk.Label(card, text="行动准备", bg="#111820", fg="#E8EEF5", font=("Microsoft YaHei UI", 14, "bold"), anchor="w").pack(fill="x", padx=26, pady=(22, 4))
        tk.Label(card, text="确认装备与补给后进入特勤处。\n这是本地演示界面，不会启动任何游戏进程。", bg="#111820", fg="#8593A6", font=("Microsoft YaHei UI", 9), justify="left", anchor="w").pack(fill="x", padx=26)

        button_path = ASSETS / "demo_button.png"
        try:
            self.button_image = tk.PhotoImage(file=str(button_path))
        except tk.TclError:
            self.button_image = None
            tk.Label(card, text="缺少 assets/demo_button.png", bg="#111820", fg="#FF6473").pack(pady=40)
        if self.button_image is not None:
            self.button = tk.Label(
                card,
                image=self.button_image,
                bg="#111820",
                bd=0,
                cursor="hand2",
            )
            self.button.pack(anchor="w", padx=26, pady=(28, 16))
            self.button.bind("<Button-1>", self._on_click)

        self.status = tk.Label(
            card,
            text="● 等待操作台识别并点击「进入特勤处」",
            bg="#0B1016",
            fg="#7E8EA0",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            padx=14,
            pady=12,
        )
        self.status.pack(fill="x", padx=26, pady=(0, 22))

        bottom = tk.Frame(main, bg="#0A0E13")
        bottom.pack(fill="x", pady=(12, 0))
        tk.Label(bottom, text="提示：先让此窗口可见，操作台会通过窗口标题激活它。", bg="#0A0E13", fg="#5A6A7C", font=("Microsoft YaHei UI", 8)).pack(side="left")
        tk.Button(bottom, text="重置状态", command=self._reset, bg="#151F29", fg="#B7C3D0", activebackground="#1A2733", activeforeground="#E8EEF5", relief="flat", bd=0, padx=12, pady=5, cursor="hand2").pack(side="right")

    def _on_click(self, event=None) -> None:
        self.clicks += 1
        now = datetime.now()
        self.status.configure(
            text=f"● 已进入特勤处 · 点击成功 {self.clicks} 次 · {now:%H:%M:%S}",
            fg="#43D18B",
        )
        payload = {
            "clicked": True,
            "clicks": self.clicks,
            "time": now.isoformat(timespec="seconds"),
            "x": event.x if event else None,
            "y": event.y if event else None,
        }
        try:
            self.status_file.parent.mkdir(parents=True, exist_ok=True)
            self.status_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
        print(f"[demo] button clicked at {now:%H:%M:%S}, count={self.clicks}")

    def _reset(self) -> None:
        self.status.configure(text="● 等待操作台识别并点击「进入特勤处」", fg="#7E8EA0")
        try:
            self.status_file.unlink(missing_ok=True)
        except OSError:
            pass

    def close(self) -> None:
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        self.root.mainloop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Delta Ops 演示靶场")
    parser.add_argument("--auto-close", type=float, default=0, help="N 秒后自动关闭（测试用）")
    parser.add_argument("--status-file", type=str, default="", help="点击状态输出 JSON")
    args = parser.parse_args()
    status_file = Path(args.status_file) if args.status_file else ROOT / "demo" / "status.json"
    DemoRange(status_file, args.auto_close).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
