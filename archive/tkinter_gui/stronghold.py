"""P4 特勤处制造页骨架。

这个页面只展示状态/配方/下一步，不执行游戏输入。
真正接游戏时，由 P4 执行器填充状态。
"""

from __future__ import annotations

import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from ..crafting import (
    DEPARTMENTS,
    DEPARTMENT_NAMES,
    CraftPlan,
    CraftState,
    earliest_due,
    format_timer,
    next_action,
    parse_timer,
)
from ..crafting.actions import CraftActionRunner
from ..crafting.executor import CraftExecutor
from ..crafting.reader import ReadResult, read_stronghold_status
from ..crafting.store import CraftStateStore
from . import theme
from .theme import ACCENT, BG, BORDER, DANGER, INFO, MUTED, PANEL, SUCCESS, TEXT, TEXT_SOFT
from .widgets import Card, make_button

STATUS_COLORS = {
    "idle": MUTED,
    "crafting": INFO,
    "completed": SUCCESS,
    "unknown": "#D97706",
    "error": DANGER,
}
ACTION_LABELS = {
    "collect": "领取",
    "start": "开始制造",
    "wait": "等待倒计时",
    "inspect": "读取状态",
}


class StrongholdPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self._reading = False
        self.state = CraftState.initial()
        # P4 骨架示例状态（来自 2026-11-02 真机截图），不是实时数据。
        self.state.set_status("tech", "crafting", remaining_seconds=parse_timer("03:43:36"), confidence=1.0)
        self.state.set_status("work", "crafting", remaining_seconds=parse_timer("05:43:34"), confidence=1.0)
        self.state.set_status("medical", "idle", confidence=0.95)
        self.state.set_status("armor", "completed", confidence=0.95)
        self._store = CraftStateStore(self.app.store.config_file.with_name("craft_state.json"))
        self._build()
        self._load_account()

    def _build(self) -> None:
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 18))
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(3, weight=1)

        header = tk.Frame(outer, bg=BG)
        header.grid(row=0, column=0, sticky="ew")
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="特勤处制造", bg=BG, fg=TEXT, font=theme.font(19, "bold"), anchor="w").pack(anchor="w")
        tk.Label(
            left,
            text="P4 界面骨架 · 四部门状态/配方/下一步 · 当前只读，不执行游戏输入",
            bg=BG,
            fg=MUTED,
            font=theme.font(9),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))

        right = tk.Frame(header, bg=BG)
        right.pack(side="right", pady=(8, 0))
        self.next_wake_label = tk.Label(right, text="下次唤醒 --", bg=BG, fg=MUTED, font=theme.mono(8))
        self.next_wake_label.pack(side="left", padx=(0, 12))
        self.account_var = tk.StringVar(value=self._account_names()[0] if self._account_names() else "未导入账号")
        self.account_combo = ttk.Combobox(
            right,
            textvariable=self.account_var,
            values=self._account_names(),
            state="readonly",
            width=18,
            font=theme.font(9),
        )
        self.account_combo.pack(side="left", padx=(0, 8))
        self.account_combo.bind("<<ComboboxSelected>>", lambda _e: self._load_account())
        make_button(right, "只读刷新", self.refresh, "secondary", font_size=9, padx=12, pady=6).pack(side="left")
        make_button(right, "打开诊断", self.open_diagnostics, "ghost", font_size=9, padx=12, pady=6).pack(
            side="left", padx=(8, 0)
        )

        banner = tk.Frame(outer, bg=theme.INFO_SOFT, highlightthickness=1, highlightbackground="#C9DEFA")
        banner.grid(row=1, column=0, sticky="ew", pady=(12, 12))
        tk.Label(
            banner,
            text="i",
            bg=theme.INFO_SOFT,
            fg=INFO,
            font=theme.font(10, "bold"),
            width=2,
        ).pack(side="left", padx=(12, 4), pady=9)
        tk.Label(
            banner,
            text=(
                "“只读刷新”会截图/OCR 四部门计时器；不会点击游戏。"
                "开始制造/暂停/结束仍是骨架，领取/续造执行器待接入。"
            ),
            bg=theme.INFO_SOFT,
            fg=TEXT_SOFT,
            font=theme.font(8),
            anchor="w",
        ).pack(side="left", fill="x", expand=True, pady=9)
        tk.Label(
            banner,
            text="P4 SKELETON",
            bg=theme.INFO_SOFT,
            fg=INFO,
            font=theme.mono(8),
        ).pack(side="right", padx=(8, 12))

        cards = tk.Frame(outer, bg=BG)
        cards.grid(row=2, column=0, sticky="ew")
        for index, key in enumerate(DEPARTMENTS):
            cards.grid_columnconfigure(index % 2, weight=1)
            cards.grid_rowconfigure(index // 2, weight=1)
            card = self._department_card(cards, key)
            card.grid(
                row=index // 2,
                column=index % 2,
                sticky="nsew",
                padx=(0 if index % 2 == 0 else 8, 0),
                pady=(0, 8 if index < 2 else 0),
            )

        bottom = tk.Frame(outer, bg=BG)
        bottom.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        bottom.grid_columnconfigure(0, weight=1)
        bottom.grid_rowconfigure(0, weight=1)

        controls = Card(bottom, padding=0)
        controls.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        inner = tk.Frame(controls.body, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=16, pady=14)
        tk.Label(inner, text="运行准备", bg=PANEL, fg=TEXT, font=theme.font(11, "bold")).pack(anchor="w")
        tk.Label(
            inner,
            text="登录/进入特勤处由 P3 负责；本页只承载四部门制造。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
        ).pack(anchor="w", pady=(3, 12))
        buttons = tk.Frame(inner, bg=PANEL)
        buttons.pack(fill="x")
        make_button(buttons, "生成下一步计划", self._stub_start, "primary", font_size=9, padx=14, pady=7).pack(side="left")
        make_button(buttons, "定位按钮（预演）", self._preview_action, "secondary", font_size=9, padx=12, pady=7).pack(
            side="left", padx=(8, 0)
        )
        make_button(buttons, "暂停", self._stub_pause, "secondary", font_size=9, padx=14, pady=7).pack(
            side="left", padx=(8, 0)
        )
        make_button(buttons, "结束", self._stub_stop, "danger", font_size=9, padx=14, pady=7).pack(
            side="left", padx=(8, 0)
        )
        make_button(buttons, "自动运行五账号", self.auto_run, "primary", font_size=9, padx=12, pady=7).pack(
            side="right", padx=(8, 0)
        )
        make_button(buttons, "保存配方", self._stub_save, "ghost", font_size=9, padx=12, pady=7).pack(
            side="right"
        )
        self.hint_label = tk.Label(
            inner,
            text="只读刷新会截图/OCR；开始制造/暂停/结束尚未接入执行器。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
        )
        self.hint_label.pack(anchor="w", pady=(12, 0))

        log_card = Card(bottom, padding=0)
        log_card.grid(row=0, column=1, sticky="nsew")
        log_inner = tk.Frame(log_card.body, bg=PANEL)
        log_inner.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(log_inner, text="P4 事件日志", bg=PANEL, fg=TEXT, font=theme.font(11, "bold")).pack(anchor="w")
        tk.Label(
            log_inner,
            text="接入执行器后，这里显示领取/续造/OCR 结果。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
        ).pack(anchor="w", pady=(3, 8))
        self.log = tk.Text(
            log_inner,
            height=7,
            bg="#0F172A",
            fg="#D7E3F4",
            insertbackground="#D7E3F4",
            font=theme.mono(8),
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
        )
        self.log.pack(fill="both", expand=True)
        self.log.insert("end", "P4 骨架已加载；等待接入真实状态读取与制造执行器。\n")
        self.log.configure(state="disabled")
        self._refresh_cards()

    def _account_names(self) -> list[str]:
        names = [account.name for account in getattr(self.app, "data", None).accounts if account.enabled]
        return names or ["未导入账号"]

    def _department_card(self, parent, key: str) -> Card:
        card = Card(parent, padding=0)
        body = tk.Frame(card.body, bg=PANEL)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        top = tk.Frame(body, bg=PANEL)
        top.pack(fill="x")
        tk.Label(top, text=DEPARTMENT_NAMES[key], bg=PANEL, fg=TEXT, font=theme.font(12, "bold")).pack(side="left")
        tk.Label(top, text="Lv.3", bg=PANEL, fg=MUTED, font=theme.mono(8)).pack(side="left", padx=(8, 0))
        status = tk.Label(top, text="", bg=PANEL, fg=MUTED, font=theme.font(8, "bold"))
        status.pack(side="right")

        item = tk.Label(body, text="", bg=PANEL, fg=TEXT_SOFT, font=theme.font(9), anchor="w")
        item.pack(fill="x", pady=(10, 2))
        timer = tk.Label(body, text="", bg=PANEL, fg=INFO, font=theme.mono(17), anchor="w")
        timer.pack(fill="x")
        action = tk.Label(body, text="", bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w")
        action.pack(fill="x", pady=(2, 8))
        make_button(body, "只读刷新此项", lambda k=key: self.refresh_department(k), "ghost", font_size=8, padx=10, pady=5).pack(
            anchor="w"
        )

        self._department_widgets = getattr(self, "_department_widgets", {})
        self._department_widgets[key] = {"status": status, "item": item, "timer": timer, "action": action}
        return card

    def _refresh_cards(self) -> None:
        due = earliest_due(self.state.departments)
        self.next_wake_label.configure(
            text=f"下次唤醒 {due.strftime('%m-%d %H:%M')}" if due else "下次唤醒 --"
        )
        for key in DEPARTMENTS:
            spec = self.state.plan.specs.get(key)
            widgets = self._department_widgets[key]
            department = self.state.get(key)
            widgets["item"].configure(text=f"目标：{spec.item if spec else '未配置'}")
            widgets["status"].configure(text=department.label, fg=STATUS_COLORS.get(department.status, MUTED))
            widgets["timer"].configure(
                text=format_timer(department.remaining_seconds) if department.status == "crafting" else "--:--:--",
                fg=STATUS_COLORS.get(department.status, MUTED),
            )
            widgets["action"].configure(text=f"下一步：{ACTION_LABELS.get(next_action(department.status), '读取状态')}")

    def refresh_department(self, key: str) -> None:
        self._append_log(f"{DEPARTMENT_NAMES[key]}：只读刷新会扫描四部门")
        self.refresh()

    def refresh(self) -> None:
        if self._reading:
            return
        self._reading = True
        self.hint_label.configure(text="正在截图/OCR 四部门计时器…")
        account = self.account_var.get()
        self._append_log(f"账号 {account}：开始只读扫描")
        threading.Thread(target=self._read_worker, args=(account,), daemon=True).start()

    def _read_worker(self, account: str) -> None:
        try:
            result = read_stronghold_status("三角洲行动", account_label=account)
        except Exception as exc:
            self.after(0, lambda e=str(exc): self._on_read_failed(e))
            return
        self.after(0, lambda r=result: self._on_read_done(r))

    def _load_account(self) -> None:
        label = self.account_var.get()
        if not label or label == "未导入账号":
            return
        self.state = self._store.load(label, fallback=self.state)
        self.state.plan.account_label = label
        self._refresh_cards()

    def _on_read_done(self, result: ReadResult) -> None:
        self._reading = False
        self.state = result.state
        self._store.save(self.account_var.get(), self.state)
        self._refresh_cards()
        for note in result.notes or []:
            self._append_log(note)
        self._append_log(f"读取完成：{result.window_title}（只读，没有点击）")
        self.hint_label.configure(text="只读扫描完成；领取/续造执行器尚未接入。")
        self.app.toast("四部门状态已读取（只读）", "success")

    def _on_read_failed(self, error: str) -> None:
        self._reading = False
        self._append_log(f"读取失败：{error}")
        self.hint_label.configure(text="读取失败；请确认游戏已进入特勤处、窗口未最小化。")
        self.app.toast("读取失败：请确认游戏窗口在前台/未最小化", "error")

    def open_diagnostics(self) -> None:
        self.app.show_page("logs")
        self.app.toast("诊断结果在 diagnostics/ 目录；P4 执行器接入后会显示识别截图", "info")

    def _append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _stub_start(self) -> None:
        executor = CraftExecutor(self.state, self.app.store.template_dir)
        actions = executor.plan()
        for action in actions:
            self._append_log(action.describe())
        blocked = [action for action in actions if action.blocked]
        if blocked:
            self.hint_label.configure(text="计划已生成；有模板缺失，未执行任何点击。")
            self.app.toast("计划已生成；领取/续造模板未齐，未执行点击", "warn")
        else:
            self.hint_label.configure(text="计划已生成；P4 输入执行器尚未接入。")
            self.app.toast("计划已生成；输入执行器尚未接入", "info")

    def _preview_action(self) -> None:
        planned = [item for item in CraftExecutor(self.state, self.app.store.template_dir).plan() if item.action in {"collect", "start"}]
        if not planned:
            self._append_log("动作预演：当前没有可定位的领取/开始制造动作")
            self.app.toast("当前没有可预演的领取/开始制造动作", "info")
            return
        target = planned[0]
        try:
            runner = CraftActionRunner.from_desktop(self.state, dry_run=True)
            plan = runner.collect(target.department) if target.action == "collect" else runner.start(target.department)
        except Exception as exc:
            self._append_log(f"动作预演失败：{exc}")
            self.app.toast("动作预演失败：请确认游戏在对应部门页", "error")
            return
        self._append_log(plan.describe())
        self.hint_label.configure(text="动作预演完成：只定位，没有点击。")
        self.app.toast("动作预演完成：只定位，没有点击", "success")

    def auto_run(self) -> None:
        candidates = [
            Path.home() / "OneDrive" / "Desktop" / "一键运行五账号.bat",
            Path.home() / "Desktop" / "一键运行五账号.bat",
            Path(__file__).resolve().parents[2] / "scripts" / "run_accounts_admin.cmd",
        ]
        target = next((path for path in candidates if path.exists()), None)
        if target is None:
            self._append_log("自动运行：找不到 一键运行五账号.bat")
            self.app.toast("找不到一键运行脚本", "error")
            return
        self._append_log(f"自动运行：启动 {target.name}（会弹 UAC）")
        self.app.toast("正在启动五账号队列，请在 UAC 点“是”", "info")
        try:
            os.startfile(str(target))
        except OSError as exc:
            self._append_log(f"自动运行失败：{exc}")
            self.app.toast("启动失败，请查看日志", "error")

    def _stub_pause(self) -> None:
        self._append_log("暂停：P4 执行器尚未接入")
        self.hint_label.configure(text="骨架状态：暂停按钮只记录事件。")

    def _stub_stop(self) -> None:
        self._append_log("结束：P4 执行器尚未接入")
        self.hint_label.configure(text="骨架状态：结束按钮只记录事件。")

    def _stub_save(self) -> None:
        label = self.account_var.get()
        if not label or label == "未导入账号":
            self.app.toast("没有可保存的账号", "warn")
            return
        self._store.save(label, self.state)
        self._append_log(f"已保存 {label} 的四部门状态/配方")
        self.app.toast("配方与状态已保存到本机", "success")
