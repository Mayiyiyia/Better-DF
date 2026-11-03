"""运行日志页：筛选、搜索、导出。"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from tkinter import filedialog, ttk

from ..constants import LOG_DIR
from ..utils import open_path
from . import theme
from .theme import BG, MUTED, PANEL, TEXT
from .widgets import Card, CheckButton, LogView, make_button


class LogsPage(tk.Frame):
    LEVELS = ["全部", "INFO", "WARNING", "ERROR", "DEBUG"]

    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self._shown = 0
        self._build()

    def _build(self) -> None:
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 18))
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(2, weight=1)

        header = tk.Frame(outer, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="运行日志", bg=BG, fg=TEXT, font=theme.font(19, "bold"), anchor="w").pack(anchor="w")
        tk.Label(
            left,
            text="操作台所有事件会写入 logs/delta_ops.log，并按大小自动轮转",
            bg=BG,
            fg=MUTED,
            font=theme.font(9),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))
        make_button(header, "打开日志文件夹", self.open_logs, "ghost", font_size=9, padx=12, pady=7).pack(side="right", pady=(8, 0))
        make_button(header, "导出当前视图", self.export, "secondary", font_size=9, padx=12, pady=7).pack(side="right", padx=(0, 8), pady=(8, 0))

        toolbar = tk.Frame(outer, bg=PANEL, highlightthickness=1, highlightbackground=theme.BORDER_SOFT)
        toolbar.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        inner = tk.Frame(toolbar, bg=PANEL)
        inner.pack(fill="x", padx=12, pady=9)
        tk.Label(inner, text="级别", bg=PANEL, fg=MUTED, font=theme.font(8)).pack(side="left")
        self.level_var = tk.StringVar(value="全部")
        level = ttk.Combobox(inner, textvariable=self.level_var, values=self.LEVELS, state="readonly", width=10)
        level.pack(side="left", padx=(6, 16))
        level.bind("<<ComboboxSelected>>", lambda _e: self.rerender())
        tk.Label(inner, text="搜索", bg=PANEL, fg=MUTED, font=theme.font(8)).pack(side="left")
        self.search_var = tk.StringVar()
        search = ttk.Entry(inner, textvariable=self.search_var, width=32)
        search.pack(side="left", padx=(6, 14))
        self.search_var.trace_add("write", lambda *_: self.rerender())
        self.autoscroll = tk.BooleanVar(value=True)
        CheckButton(inner, "自动滚动", self.autoscroll).pack(side="left")
        self.count_label = tk.Label(inner, text="", bg=PANEL, fg=MUTED, font=theme.font(8))
        self.count_label.pack(side="right")

        card = Card(outer, padding=0)
        card.grid(row=2, column=0, sticky="nsew")
        body = tk.Frame(card.body, bg=PANEL)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        self.view = LogView(body, height=20, bg=theme.BG_SOFT, show_time=True)
        self.view.pack(fill="both", expand=True)
        footer = tk.Frame(body, bg=PANEL)
        footer.pack(fill="x", pady=(6, 0))
        tk.Label(
            footer,
            text=f"日志文件：{LOG_DIR / 'delta_ops.log'}",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
        ).pack(side="left")
        make_button(footer, "清空显示", self.clear_view, "ghost", font_size=8, padx=9, pady=4).pack(side="right")

        self.rerender()

    # ------------------------------------------------------------------ 过滤
    def _match(self, entry: dict) -> bool:
        level = self.level_var.get()
        if level != "全部" and entry.get("level") != level:
            return False
        query = self.search_var.get().strip().lower()
        if query:
            text = f"{entry.get('message', '')} {entry.get('level', '')}".lower()
            if query not in text:
                return False
        return True

    def rerender(self) -> None:
        self.view.clear()
        shown = 0
        for entry in self.app.log_buffer[-2000:]:
            if self._match(entry):
                self.view.append(entry)
                shown += 1
        self._shown = shown
        self.count_label.configure(text=f"显示 {shown} / 共 {len(self.app.log_buffer)} 条")
        if self.autoscroll.get():
            self.view.text.see("end")

    def append(self, entry: dict) -> None:
        if not self._match(entry):
            return
        self.view.append(entry)
        self._shown += 1
        if self.autoscroll.get():
            self.view.text.see("end")
        self.count_label.configure(text=f"显示 {self._shown} / 共 {len(self.app.log_buffer)} 条")

    def clear_view(self) -> None:
        self.view.clear()
        self._shown = 0
        self.count_label.configure(text=f"显示 0 / 共 {len(self.app.log_buffer)} 条")

    def export(self) -> None:
        default = f"delta_ops_log_{datetime.now():%Y%m%d_%H%M%S}.log"
        path = filedialog.asksaveasfilename(
            parent=self,
            title="导出日志",
            defaultextension=".log",
            initialfile=default,
            filetypes=[("日志文件", "*.log"), ("文本文件", "*.txt"), ("所有文件", "*.*")],
        )
        if not path:
            return
        try:
            from pathlib import Path

            Path(path).write_text(self.view.text.get("1.0", "end-1c"), encoding="utf-8")
            self.app.toast("日志已导出", "success")
        except OSError as exc:
            self.app.toast(f"导出失败：{exc}", "error")

    def open_logs(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        open_path(LOG_DIR)

    def on_show(self) -> None:
        self.rerender()
