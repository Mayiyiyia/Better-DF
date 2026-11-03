"""总览页：顶部四制造台、账号队列表、控制条、运行日志。"""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..crafting import DEPARTMENTS, DEPARTMENT_NAMES, CraftState, earliest_due, format_timer
from ..crafting.store import CraftStateStore
from ..models import Account
from . import theme
from .dialogs import BulkAccountDialog
from .theme import ACCENT, BG, DANGER, INFO, MUTED, PANEL, SUCCESS, TEXT, TEXT_SOFT
from .widgets import Card, make_button

STATUS_TEXT = {"crafting": "制造中", "idle": "空闲", "completed": "待领取", "unknown": "未运行", "error": "异常"}
STATUS_COLOR = {"crafting": INFO, "idle": MUTED, "completed": SUCCESS, "unknown": MUTED, "error": DANGER}


class OverviewPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self.store = CraftStateStore(app.store.config_file.with_name("craft_state.json"))
        self._station_labels: dict[str, dict[str, tk.Label]] = {}
        self._build()
        self.refresh()

    def _build(self) -> None:
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=20, pady=(14, 14))
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(2, weight=1)
        outer.grid_rowconfigure(4, weight=1)

        header = tk.Frame(outer, bg=BG)
        header.grid(row=0, column=0, sticky="ew")
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="总览", bg=BG, fg=TEXT, font=theme.font(19, "bold"), anchor="w").pack(anchor="w")
        tk.Label(
            left,
            text="四部门制造 · 账号队列 · 自动模式（P5 队列）",
            bg=BG,
            fg=MUTED,
            font=theme.font(9),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))

        right = tk.Frame(header, bg=BG)
        right.pack(side="right", pady=(6, 0))
        self.next_wake_label = tk.Label(right, text="下次唤醒 --", bg=BG, fg=MUTED, font=theme.mono(8))
        self.next_wake_label.pack(side="left", padx=(0, 10))
        self.account_var = tk.StringVar(value="")
        self.account_combo = ttk.Combobox(right, textvariable=self.account_var, state="readonly", width=16)
        self.account_combo.pack(side="left", padx=(0, 8))
        self.account_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        make_button(right, "刷新", self.refresh, "ghost", font_size=8, padx=10, pady=5).pack(side="left")

        stations = tk.Frame(outer, bg=BG)
        stations.grid(row=1, column=0, sticky="ew", pady=(12, 10))
        for index, key in enumerate(DEPARTMENTS):
            stations.grid_columnconfigure(index, weight=1, uniform="station")
            self._station_card(stations, key).grid(
                row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 6, 0)
            )

        table_card = Card(outer, padding=0)
        table_card.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        table_inner = tk.Frame(table_card.body, bg=PANEL)
        table_inner.pack(fill="both", expand=True, padx=12, pady=10)
        toolbar = tk.Frame(table_inner, bg=PANEL)
        toolbar.pack(fill="x", pady=(0, 8))
        tk.Label(toolbar, text="账号与任务", bg=PANEL, fg=TEXT, font=theme.font(11, "bold")).pack(side="left")
        make_button(toolbar, "批量导入 QQ", self.bulk_import, "primary", font_size=8, padx=10, pady=5).pack(
            side="right"
        )
        make_button(toolbar, "账号管理", lambda: self.app.show_page("accounts"), "ghost", font_size=8, padx=9, pady=5).pack(
            side="right", padx=(0, 6)
        )
        make_button(toolbar, "任务方案", lambda: self.app.show_page("tasks"), "ghost", font_size=8, padx=9, pady=5).pack(
            side="right", padx=(0, 6)
        )
        make_button(toolbar, "模板库", lambda: self.app.show_page("templates"), "ghost", font_size=8, padx=9, pady=5).pack(
            side="right", padx=(0, 6)
        )

        columns = ("account", "qq", "tech", "work", "medical", "armor", "status", "next")
        self.tree = ttk.Treeview(table_inner, columns=columns, show="headings", height=6, selectmode="browse")
        headings = {
            "account": "账号",
            "qq": "QQ",
            "tech": "技术中心",
            "work": "工作台",
            "medical": "制药台",
            "armor": "防具台",
            "status": "状态",
            "next": "下次处理",
        }
        widths = {"account": 120, "qq": 110, "tech": 100, "work": 100, "medical": 100, "armor": 100, "status": 80, "next": 110}
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="w" if col in {"account", "qq"} else "center")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(table_inner, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)

        controls = tk.Frame(outer, bg=BG)
        controls.grid(row=3, column=0, sticky="new")
        controls.grid_columnconfigure(0, weight=1)
        controls.grid_columnconfigure(1, weight=1)
        controls.grid_columnconfigure(2, weight=1)
        make_button(controls, "▶  开始运行脚本", self.start_run, "success", font_size=11, pady=9).grid(
            row=0, column=0, sticky="ew", padx=(0, 6)
        )
        make_button(controls, "Ⅱ  暂停", self.pause_run, "info", font_size=11, pady=9).grid(
            row=0, column=1, sticky="ew", padx=6
        )
        make_button(controls, "■  结束运行脚本", self.stop_run, "danger", font_size=11, pady=9).grid(
            row=0, column=2, sticky="ew", padx=(6, 0)
        )

        log_card = Card(outer, padding=0)
        log_card.grid(row=4, column=0, sticky="nsew", pady=(10, 0))
        log_inner = tk.Frame(log_card.body, bg=PANEL)
        log_inner.pack(fill="both", expand=True, padx=12, pady=10)
        log_head = tk.Frame(log_inner, bg=PANEL)
        log_head.pack(fill="x", pady=(0, 6))
        tk.Label(log_head, text="运行日志", bg=PANEL, fg=TEXT, font=theme.font(11, "bold")).pack(side="left")
        tk.Label(log_head, text="实时 · 仅本机", bg=PANEL, fg=MUTED, font=theme.mono(7)).pack(side="right")
        self.log = tk.Text(
            log_inner,
            height=7,
            bg="#0B1220",
            fg="#D6E2F2",
            insertbackground="#D6E2F2",
            font=theme.mono(8),
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
        )
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("time", foreground="#7C8DA6")
        self.log.tag_configure("info", foreground="#9FD0FF")
        self.log.tag_configure("ok", foreground="#57D6A0")
        self.log.tag_configure("warn", foreground="#F3C969")
        self.log.configure(state="disabled")

    def _station_card(self, parent, key: str) -> Card:
        card = Card(parent, padding=0)
        inner = tk.Frame(card.body, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=12, pady=10)
        tk.Label(inner, text=DEPARTMENT_NAMES[key], bg=PANEL, fg=TEXT, font=theme.font(10, "bold")).pack(anchor="w")
        item = tk.Label(inner, text="—", bg=PANEL, fg=TEXT_SOFT, font=theme.font(8), anchor="w")
        item.pack(fill="x", pady=(4, 0))
        timer = tk.Label(inner, text="--:--:--", bg=PANEL, fg=INFO, font=theme.mono(15), anchor="w")
        timer.pack(fill="x", pady=(2, 0))
        status = tk.Label(inner, text="未运行", bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w")
        status.pack(fill="x")
        self._station_labels[key] = {"item": item, "timer": timer, "status": status}
        return card

    def _account_states(self) -> list[tuple[Account, CraftState]]:
        rows = []
        for account in self.app.data.accounts:
            if not account.enabled:
                continue
            state = self.store.load(account.name)
            rows.append((account, state))
        return rows

    def refresh(self) -> None:
        rows = self._account_states()
        names = [account.name for account, _ in rows]
        self.account_combo.configure(values=names)
        if names and self.account_var.get() not in names:
            self.account_var.set(names[0])
        current = next((state for account, state in rows if account.name == self.account_var.get()), None)
        if current is not None:
            for key in DEPARTMENTS:
                department = current.get(key)
                labels = self._station_labels[key]
                labels["item"].configure(text=current.plan.specs.get(key).item if current.plan.specs.get(key) else "—")
                labels["timer"].configure(
                    text=format_timer(department.remaining_seconds) if department.remaining_seconds is not None else "--:--:--",
                    fg=STATUS_COLOR.get(department.status, MUTED),
                )
                labels["status"].configure(
                    text=STATUS_TEXT.get(department.status, department.status), fg=STATUS_COLOR.get(department.status, MUTED)
                )
            due = earliest_due(current.departments)
            self.next_wake_label.configure(text=f"下次唤醒 {due.strftime('%m-%d %H:%M')}" if due else "下次唤醒 --")
        for item in self.tree.get_children():
            self.tree.delete(item)
        for account, state in rows:
            self.tree.insert(
                "",
                "end",
                iid=account.id,
                values=(
                    account.name,
                    account.identity or "—",
                    self._dept_cell(state, "tech"),
                    self._dept_cell(state, "work"),
                    self._dept_cell(state, "medical"),
                    self._dept_cell(state, "armor"),
                    STATUS_TEXT.get(state.get("tech").status, "未运行"),
                    state.get("tech").due_at.strftime("%m-%d %H:%M") if state.get("tech").due_at else "—",
                ),
            )

    @staticmethod
    def _dept_cell(state: CraftState, key: str) -> str:
        department = state.get(key)
        if department.remaining_seconds is not None:
            return format_timer(department.remaining_seconds)
        return STATUS_TEXT.get(department.status, "未运行")

    def bulk_import(self) -> None:
        existing = {account.identity for account in self.app.data.accounts if account.identity.isdigit()}
        result = BulkAccountDialog(self, existing).show()
        if result is None:
            return
        for item in result.accounts:
            self.app.data.accounts.append(
                Account(name=item.name, identity=item.qq, task_id=self.app.data.selected_task_id)
            )
        self.app.save_data()
        self.app.refresh_all()
        self.refresh()
        self.app.toast(f"已导入 {len(result.accounts)} 个账号", "success")

    def start_run(self) -> None:
        candidates = [
            Path.home() / "OneDrive" / "Desktop" / "一键运行五账号.bat",
            Path.home() / "Desktop" / "一键运行五账号.bat",
        ]
        target = next((path for path in candidates if path.exists()), None)
        if target is None:
            self.app.toast("找不到 一键运行五账号.bat", "error")
            return
        self.append_log("启动五账号队列，等待 UAC 授权", "info")
        os.startfile(str(target))

    def pause_run(self) -> None:
        self.append_log("暂停请求：队列执行器尚未接入实时暂停", "warn")
        self.app.toast("队列执行器尚未接入实时暂停", "warn")

    def stop_run(self) -> None:
        self.append_log("结束请求：请关闭一键运行窗口或按 F12", "warn")
        self.app.toast("请关闭一键运行窗口或按 F12", "warn")

    def append_log(self, message: str, level: str = "info") -> None:
        from datetime import datetime

        if not hasattr(self, "log"):
            return
        self.log.configure(state="normal")
        self.log.insert("end", datetime.now().strftime("%H:%M:%S "), "time")
        self.log.insert("end", str(message) + "\n", level if level in {"info", "ok", "warn"} else "info")
        self.log.see("end")
        self.log.configure(state="disabled")
