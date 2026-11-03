"""账号管理页。"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from tkinter import ttk

from ..models import Account, new_account
from ..utils import human_duration
from . import theme
from .dialogs import AccountDialog, BulkAccountDialog, ConfirmDialog
from .theme import ACCENT, BG, MUTED, PANEL, TEXT, TEXT_SOFT
from .widgets import Card, make_button


class AccountsPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self._build()

    def _build(self) -> None:
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 18))
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(2, weight=1)

        header = tk.Frame(outer, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="账号管理", bg=BG, fg=TEXT, font=theme.font(19, "bold"), anchor="w").pack(anchor="w")
        tk.Label(
            left,
            text="多账号队列 · 每个账号绑定窗口标题与任务方案 · 不保存密码",
            bg=BG,
            fg=MUTED,
            font=theme.font(9),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))
        self.count_label = tk.Label(header, text="", bg=BG, fg=MUTED, font=theme.font(9))
        self.count_label.pack(side="right", pady=(12, 0))

        banner = tk.Frame(outer, bg=theme.INFO_SOFT, highlightthickness=1, highlightbackground="#C9DEFA")
        banner.grid(row=1, column=0, sticky="ew", pady=(12, 12))
        tk.Label(
            banner,
            text="i",
            bg=theme.INFO_SOFT,
            fg=theme.INFO,
            font=theme.font(10, "bold"),
            width=2,
        ).pack(side="left", padx=(12, 4), pady=9)
        tk.Label(
            banner,
            text="窗口标题支持包含匹配，建议填写游戏窗口真实标题。账号密码请交给游戏启动器/官方客户端管理，本工具不采集、不存储登录凭据。",
            bg=theme.INFO_SOFT,
            fg=TEXT_SOFT,
            font=theme.font(8),
            anchor="w",
        ).pack(side="left", fill="x", expand=True, pady=9)

        card = Card(outer, padding=0)
        card.grid(row=2, column=0, sticky="nsew")
        inner = tk.Frame(card.body, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=16, pady=14)

        toolbar = tk.Frame(inner, bg=PANEL)
        toolbar.pack(fill="x", pady=(0, 10))
        make_button(toolbar, "+  新增账号", self.add_account, "primary", font_size=9, padx=12, pady=6).pack(side="left")
        make_button(toolbar, "批量导入 QQ", self.bulk_import, "secondary", font_size=9, padx=12, pady=6).pack(
            side="left", padx=(8, 0)
        )
        make_button(toolbar, "编辑", self.edit_account, "secondary", font_size=9, padx=12, pady=6).pack(side="left", padx=(8, 0))
        make_button(toolbar, "启用 / 停用", self.toggle_account, "ghost", font_size=9, padx=12, pady=6).pack(side="left", padx=(8, 0))
        make_button(toolbar, "重置统计", self.reset_stats, "ghost", font_size=9, padx=12, pady=6).pack(side="left", padx=(8, 0))
        make_button(toolbar, "删除", self.delete_account, "danger", font_size=9, padx=12, pady=6).pack(side="right")
        make_button(toolbar, "↻ 刷新", self.refresh, "ghost", font_size=9, padx=10, pady=6).pack(side="right", padx=(0, 8))

        columns = ("status", "name", "identity", "window", "task", "today", "total", "rate", "last")
        self.tree = ttk.Treeview(inner, columns=columns, show="headings", selectmode="browse")
        headings = {
            "status": "状态",
            "name": "账号",
            "identity": "登录标识",
            "window": "游戏窗口",
            "task": "任务方案",
            "today": "今日",
            "total": "累计",
            "rate": "成功率",
            "last": "最近运行",
        }
        widths = {
            "status": 86,
            "name": 150,
            "identity": 120,
            "window": 220,
            "task": 170,
            "today": 88,
            "total": 88,
            "rate": 74,
            "last": 120,
        }
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="w" if col in {"name", "identity", "window", "task"} else "center")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self.edit_account())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_footer())
        self.tree.tag_configure("enabled", foreground=TEXT_SOFT)
        self.tree.tag_configure("disabled", foreground="#9AAABD")
        self.tree.tag_configure("limited", foreground=ACCENT)

        footer = tk.Frame(inner, bg=PANEL)
        footer.pack(fill="x", pady=(8, 0))
        self.footer_label = tk.Label(footer, text="", bg=PANEL, fg=MUTED, font=theme.font(8))
        self.footer_label.pack(side="left")
        tk.Label(
            footer,
            text="优先级越高越先执行 · 双击行可编辑",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
        ).pack(side="right")
        self.refresh()

    # ------------------------------------------------------------------ 数据
    def refresh(self) -> None:
        selected = self.selected_id()
        for item in self.tree.get_children():
            self.tree.delete(item)
        accounts = sorted(self.app.data.accounts, key=lambda a: (-a.priority, a.created_at))
        task_names = {t.id: t.name for t in self.app.data.tasks}
        for account in accounts:
            account.stats.roll_day()
            status = "启用" if account.enabled else "停用"
            if account.daily_limit_minutes and account.stats.today_seconds >= account.daily_limit_minutes * 60:
                status = "达上限"
                tag = "limited"
            else:
                tag = "enabled" if account.enabled else "disabled"
            last = _format_last(account.stats.last_run)
            self.tree.insert(
                "",
                "end",
                iid=account.id,
                values=(
                    status,
                    account.display_name,
                    account.identity or "—",
                    account.window_title or "整屏模式",
                    task_names.get(account.task_id, "跟随当前方案"),
                    human_duration(account.stats.today_seconds),
                    human_duration(account.stats.total_seconds),
                    f"{account.stats.success_rate:.0f}%",
                    last,
                ),
                tags=(tag,),
            )
        enabled = sum(1 for a in accounts if a.enabled)
        self.count_label.configure(text=f"已启用 {enabled} / 共 {len(accounts)} 个账号")
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
        elif accounts:
            self.tree.selection_set(accounts[0].id)
        self._update_footer()

    def selected_id(self) -> str | None:
        selection = self.tree.selection()
        return selection[0] if selection else None

    def selected_account(self) -> Account | None:
        selected = self.selected_id()
        return self.app.data.account_by_id(selected) if selected else None

    def _update_footer(self) -> None:
        account = self.selected_account()
        if account is None:
            self.footer_label.configure(text="选择一行查看账号信息")
            return
        stats = account.stats
        self.footer_label.configure(
            text=f"{account.display_name} · 运行 {stats.runs} 次 / 成功 {stats.successes} / 失败 {stats.failures} · 优先级 {account.priority}"
        )

    # ------------------------------------------------------------------ 操作
    def add_account(self) -> None:
        account = new_account(self.app.data.accounts)
        account.task_id = self.app.data.selected_task_id
        result = AccountDialog(self, self.app.store, self.app.data.tasks, account).show()
        if result is None:
            return
        self.app.data.accounts.append(result)
        self.app.save_data()
        self.app.refresh_all()
        self.refresh()
        self.tree.selection_set(result.id)
        self.app.toast(f"已添加账号：{result.name}", "success")

    def bulk_import(self) -> None:
        existing = {account.identity for account in self.app.data.accounts if account.identity.isdigit()}
        result = BulkAccountDialog(self, existing).show()
        if result is None:
            return
        for item in result.accounts:
            account = Account(name=item.name, identity=item.qq, task_id=self.app.data.selected_task_id)
            self.app.data.accounts.append(account)
        self.app.save_data()
        self.app.refresh_all()
        self.refresh()
        self.app.toast(f"已导入 {len(result.accounts)} 个账号", "success")

    def edit_account(self) -> None:
        account = self.selected_account()
        if account is None:
            self.app.toast("请先选择一个账号", "warn")
            return
        result = AccountDialog(self, self.app.store, self.app.data.tasks, account).show()
        if result is None:
            return
        self.app.save_data()
        self.app.refresh_all()
        self.refresh()
        self.tree.selection_set(result.id)

    def toggle_account(self) -> None:
        account = self.selected_account()
        if account is None:
            self.app.toast("请先选择一个账号", "warn")
            return
        account.enabled = not account.enabled
        self.app.save_data()
        self.app.refresh_all()
        self.refresh()
        self.tree.selection_set(account.id)

    def reset_stats(self) -> None:
        account = self.selected_account()
        if account is None:
            self.app.toast("请先选择一个账号", "warn")
            return
        if not ConfirmDialog(
            self,
            "重置统计",
            f"确定清空「{account.display_name}」的运行次数、时长与成功率吗？",
            "重置",
            danger=False,
        ).show():
            return
        from ..models import AccountStats

        account.stats = AccountStats()
        self.app.save_data()
        self.refresh()
        self.app.toast("账号统计已重置", "success")

    def delete_account(self) -> None:
        account = self.selected_account()
        if account is None:
            self.app.toast("请先选择一个账号", "warn")
            return
        if self.app.engine.is_running:
            self.app.toast("请先停止巡检，再删除账号", "warn")
            return
        if not ConfirmDialog(
            self,
            "删除账号",
            f"确定删除「{account.display_name}」吗？任务方案与模板不会被删除。",
        ).show():
            return
        self.app.data.accounts = [a for a in self.app.data.accounts if a.id != account.id]
        self.app.save_data()
        self.app.refresh_all()
        self.refresh()
        self.app.toast("账号已删除", "success")

    def on_show(self) -> None:
        self.refresh()


def _format_last(value: str) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(value)
        return dt.strftime("%m-%d %H:%M")
    except ValueError:
        return value[:16]
