"""任务方案与步骤编排页。"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..constants import ACTION_LABELS
from ..models import TaskProfile, TaskStep, new_task
from . import theme
from .dialogs import ConfirmDialog, StepDialog
from .theme import BG, MUTED, PANEL, TEXT, TEXT_SOFT
from .widgets import Card, CheckButton, SectionHeader, make_button


class TasksPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self._current_id: str | None = None
        self._build()

    def _build(self) -> None:
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 18))
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(1, weight=1)

        header = tk.Frame(outer, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="任务编排", bg=BG, fg=TEXT, font=theme.font(19, "bold"), anchor="w").pack(anchor="w")
        tk.Label(
            left,
            text="把「识别 → 点击/按键 → 等待」组合成可复用的自动化流程",
            bg=BG,
            fg=MUTED,
            font=theme.font(9),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))
        make_button(header, "+  新建方案", self.add_task, "primary", font_size=9, padx=14, pady=8).pack(side="right", pady=(8, 0))

        main = tk.Frame(outer, bg=BG)
        main.grid(row=1, column=0, sticky="nsew")
        main.grid_columnconfigure(0, weight=0, minsize=290)
        main.grid_columnconfigure(1, weight=1)
        main.grid_rowconfigure(0, weight=1)

        # 左侧方案列表
        left_card = Card(main, padding=0)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        left_inner = tk.Frame(left_card.body, bg=PANEL)
        left_inner.pack(fill="both", expand=True, padx=12, pady=12)
        SectionHeader(left_inner, "任务方案", "账号未绑定方案时使用当前选中方案").pack(fill="x", pady=(0, 8))
        self.task_tree = ttk.Treeview(left_inner, columns=("name", "steps"), show="headings", selectmode="browse", height=14)
        self.task_tree.heading("name", text="方案名称")
        self.task_tree.heading("steps", text="步骤")
        self.task_tree.column("name", width=190, anchor="w")
        self.task_tree.column("steps", width=50, anchor="center", stretch=False)
        self.task_tree.pack(fill="both", expand=True)
        self.task_tree.bind("<<TreeviewSelect>>", lambda _e: self._on_task_selected())
        self.task_tree.bind("<Double-1>", lambda _e: self._focus_name())

        left_actions = tk.Frame(left_inner, bg=PANEL)
        left_actions.pack(fill="x", pady=(8, 0))
        make_button(left_actions, "复制", self.duplicate_task, "ghost", font_size=8, padx=8, pady=5).pack(side="left")
        make_button(left_actions, "删除", self.delete_task, "danger", font_size=8, padx=8, pady=5).pack(side="right")

        # 右侧详情
        right = tk.Frame(main, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        info_card = Card(right, padding=0)
        info_card.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        info = tk.Frame(info_card.body, bg=PANEL)
        info.pack(fill="x", padx=16, pady=12)
        top = tk.Frame(info, bg=PANEL)
        top.pack(fill="x")
        tk.Label(top, text="方案信息", bg=PANEL, fg=TEXT, font=theme.font(10, "bold")).pack(side="left")
        self.current_badge = tk.Label(top, text="", bg=PANEL, fg=MUTED, font=theme.font(8))
        self.current_badge.pack(side="right")
        make_button(top, "保存信息", self.save_info, "secondary", font_size=8, padx=10, pady=5).pack(side="right", padx=(0, 8))

        form = tk.Frame(info, bg=PANEL)
        form.pack(fill="x", pady=(8, 0))
        name_cell = tk.Frame(form, bg=PANEL)
        name_cell.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(name_cell, text="方案名称", bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w").pack(fill="x")
        self.name_var = tk.StringVar()
        self.name_entry = ttk.Entry(name_cell, textvariable=self.name_var)
        self.name_entry.pack(fill="x", pady=(3, 0))

        desc_cell = tk.Frame(form, bg=PANEL)
        desc_cell.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(desc_cell, text="说明", bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w").pack(fill="x")
        self.desc_var = tk.StringVar()
        ttk.Entry(desc_cell, textvariable=self.desc_var).pack(fill="x", pady=(3, 0))

        loop_cell = tk.Frame(form, bg=PANEL)
        loop_cell.pack(side="left", padx=(0, 10))
        tk.Label(loop_cell, text="循环次数", bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w").pack(fill="x")
        self.loop_var = tk.StringVar(value="1")
        ttk.Spinbox(loop_cell, from_=1, to=999, textvariable=self.loop_var, width=6).pack(fill="x", pady=(3, 0))

        interval_cell = tk.Frame(form, bg=PANEL)
        interval_cell.pack(side="left", padx=(0, 10))
        tk.Label(interval_cell, text="步骤间隔(s)", bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w").pack(fill="x")
        self.interval_var = tk.StringVar(value="0.4")
        ttk.Spinbox(interval_cell, from_=0, to=60, increment=0.1, textvariable=self.interval_var, width=7).pack(fill="x", pady=(3, 0))

        self.stop_var = tk.BooleanVar(value=True)
        CheckButton(form, "失败即停止", self.stop_var).pack(side="left", pady=(16, 0))

        # 步骤
        step_card = Card(right, padding=0)
        step_card.grid(row=1, column=0, sticky="nsew")
        step_inner = tk.Frame(step_card.body, bg=PANEL)
        step_inner.pack(fill="both", expand=True, padx=16, pady=12)
        step_header = tk.Frame(step_inner, bg=PANEL)
        step_header.pack(fill="x", pady=(0, 8))
        SectionHeader(step_header, "执行步骤", "从上到下执行 · 双击编辑").pack(side="left", fill="x", expand=True)
        make_button(step_header, "+ 添加动作", self.add_step, "primary", font_size=8, padx=10, pady=6).pack(side="right")

        columns = ("order", "enabled", "action", "label", "params")
        self.step_tree = ttk.Treeview(step_inner, columns=columns, show="headings", selectmode="browse")
        self.step_tree.heading("order", text="#")
        self.step_tree.heading("enabled", text="状态")
        self.step_tree.heading("action", text="动作")
        self.step_tree.heading("label", text="名称")
        self.step_tree.heading("params", text="参数")
        self.step_tree.column("order", width=40, anchor="center", stretch=False)
        self.step_tree.column("enabled", width=58, anchor="center", stretch=False)
        self.step_tree.column("action", width=120, anchor="w", stretch=False)
        self.step_tree.column("label", width=230, anchor="w")
        self.step_tree.column("params", width=300, anchor="w")
        self.step_tree.pack(fill="both", expand=True)
        self.step_tree.bind("<Double-1>", lambda _e: self.edit_step())
        self.step_tree.tag_configure("on", foreground=TEXT_SOFT)
        self.step_tree.tag_configure("off", foreground="#9AAABD")

        step_actions = tk.Frame(step_inner, bg=PANEL)
        step_actions.pack(fill="x", pady=(8, 0))
        make_button(step_actions, "编辑", self.edit_step, "secondary", font_size=8, padx=10, pady=5).pack(side="left")
        make_button(step_actions, "删除", self.delete_step, "danger", font_size=8, padx=10, pady=5).pack(side="left", padx=(8, 0))
        make_button(step_actions, "上移", lambda: self.move_step(-1), "ghost", font_size=8, padx=10, pady=5).pack(side="left", padx=(8, 0))
        make_button(step_actions, "下移", lambda: self.move_step(1), "ghost", font_size=8, padx=10, pady=5).pack(side="left", padx=(8, 0))
        self.step_hint = tk.Label(step_actions, text="", bg=PANEL, fg=MUTED, font=theme.font(8))
        self.step_hint.pack(side="right")

        self.refresh()

    # ------------------------------------------------------------------ 列表
    def refresh(self) -> None:
        current = self._current_id or self.app.data.selected_task_id
        for item in self.task_tree.get_children():
            self.task_tree.delete(item)
        for task in self.app.data.tasks:
            self.task_tree.insert(
                "",
                "end",
                iid=task.id,
                values=(task.name, f"{len(task.steps)}"),
            )
        if not self.app.data.tasks:
            self._current_id = None
            self._clear_detail()
            return
        if not current or not self.app.data.task_by_id(current):
            current = self.app.data.tasks[0].id
        self._current_id = current
        if self.task_tree.exists(current):
            self.task_tree.selection_set(current)
            self.task_tree.see(current)
        self._load_task(self.app.data.task_by_id(current))

    def _clear_detail(self) -> None:
        self.name_var.set("")
        self.desc_var.set("")
        for item in self.step_tree.get_children():
            self.step_tree.delete(item)
        self.current_badge.configure(text="无方案")

    def _load_task(self, task: TaskProfile | None) -> None:
        if task is None:
            self._clear_detail()
            return
        self._current_id = task.id
        self.name_var.set(task.name)
        self.desc_var.set(task.description)
        self.loop_var.set(str(task.loop_count))
        self.interval_var.set(f"{task.step_interval:g}")
        self.stop_var.set(task.stop_on_error)
        self.current_badge.configure(text=f"ID {task.id} · {len(task.steps)} 个步骤")
        self._load_steps(task)

    def _load_steps(self, task: TaskProfile) -> None:
        for item in self.step_tree.get_children():
            self.step_tree.delete(item)
        for index, step in enumerate(task.steps, start=1):
            self.step_tree.insert(
                "",
                "end",
                iid=step.id,
                values=(
                    index,
                    "启用" if step.enabled else "停用",
                    ACTION_LABELS.get(step.action, step.action),
                    step.display_label(),
                    step.params_summary(),
                ),
                tags=("on" if step.enabled else "off",),
            )
        self.step_hint.configure(text=f"{len(task.steps)} 个步骤 · {sum(1 for s in task.steps if s.enabled)} 个启用")

    def _on_task_selected(self) -> None:
        selection = self.task_tree.selection()
        if not selection:
            return
        task_id = selection[0]
        if task_id == self._current_id and self.name_var.get():
            return
        self._current_id = task_id
        self.app.data.selected_task_id = task_id
        self.app.save_data()
        self._load_task(self.app.data.task_by_id(task_id))

    def current_task(self) -> TaskProfile | None:
        return self.app.data.task_by_id(self._current_id) if self._current_id else None

    def selected_step(self) -> TaskStep | None:
        selection = self.step_tree.selection()
        task = self.current_task()
        if not selection or task is None:
            return None
        return next((s for s in task.steps if s.id == selection[0]), None)

    def _focus_name(self) -> None:
        self.name_entry.focus_set()
        self.name_entry.select_range(0, "end")

    # ------------------------------------------------------------------ 方案
    def add_task(self) -> None:
        task = new_task(self.app.data.tasks)
        self.app.data.tasks.append(task)
        self.app.data.selected_task_id = task.id
        self.app.save_data()
        self._current_id = task.id
        self.refresh()
        self.app.refresh_all()
        self._focus_name()
        self.app.toast("已新建任务方案，请在右侧补充步骤", "success")

    def duplicate_task(self) -> None:
        task = self.current_task()
        if task is None:
            return
        clone = task.clone()
        self.app.data.tasks.append(clone)
        self.app.data.selected_task_id = clone.id
        self.app.save_data()
        self._current_id = clone.id
        self.refresh()
        self.app.refresh_all()
        self.app.toast("方案已复制", "success")

    def delete_task(self) -> None:
        task = self.current_task()
        if task is None:
            return
        if len(self.app.data.tasks) <= 1:
            self.app.toast("至少保留一个任务方案", "warn")
            return
        if self.app.engine.is_running:
            self.app.toast("请先停止巡检，再删除任务方案", "warn")
            return
        used_by = [a.name for a in self.app.data.accounts if a.task_id == task.id]
        extra = f"\n正在使用此方案的账号：{'、'.join(used_by)}" if used_by else ""
        if not ConfirmDialog(
            self,
            "删除任务方案",
            f"确定删除「{task.name}」吗？{extra}\n删除后相关账号会回退到当前选中方案。",
        ).show():
            return
        self.app.data.tasks = [t for t in self.app.data.tasks if t.id != task.id]
        for account in self.app.data.accounts:
            if account.task_id == task.id:
                account.task_id = ""
        self.app.data.selected_task_id = self.app.data.tasks[0].id
        self._current_id = self.app.data.selected_task_id
        self.app.save_data()
        self.refresh()
        self.app.refresh_all()
        self.app.toast("任务方案已删除", "success")

    def save_info(self) -> None:
        task = self.current_task()
        if task is None:
            return
        name = self.name_var.get().strip()
        if not name:
            self.app.toast("方案名称不能为空", "warn")
            return
        if any(t.id != task.id and t.name == name for t in self.app.data.tasks):
            self.app.toast("已有同名任务方案", "warn")
            return
        try:
            loop_count = max(1, int(float(self.loop_var.get())))
            interval = max(0.0, float(self.interval_var.get()))
        except ValueError:
            self.app.toast("循环次数/步骤间隔格式不正确", "warn")
            return
        task.name = name
        task.description = self.desc_var.get().strip()
        task.loop_count = loop_count
        task.step_interval = interval
        task.stop_on_error = bool(self.stop_var.get())
        self.app.save_data()
        self.refresh()
        self.app.refresh_all()
        self.app.toast("方案信息已保存", "success")

    # ------------------------------------------------------------------ 步骤
    def add_step(self) -> None:
        task = self.current_task()
        if task is None:
            return
        step = StepDialog(self, self.app.store).show()
        if step is None:
            return
        task.steps.append(step)
        self.app.save_data()
        self._load_steps(task)
        self.refresh()
        self.step_tree.selection_set(step.id)
        self.app.toast("动作已添加", "success")

    def edit_step(self) -> None:
        task = self.current_task()
        step = self.selected_step()
        if task is None or step is None:
            self.app.toast("请先选择一个步骤", "warn")
            return
        result = StepDialog(self, self.app.store, step).show()
        if result is None:
            return
        self.app.save_data()
        self._load_steps(task)
        self.refresh()
        if self.step_tree.exists(step.id):
            self.step_tree.selection_set(step.id)

    def delete_step(self) -> None:
        task = self.current_task()
        step = self.selected_step()
        if task is None or step is None:
            self.app.toast("请先选择一个步骤", "warn")
            return
        if not ConfirmDialog(self, "删除动作", f"确定删除步骤「{step.display_label()}」吗？").show():
            return
        task.steps = [s for s in task.steps if s.id != step.id]
        self.app.save_data()
        self._load_steps(task)
        self.refresh()

    def move_step(self, direction: int) -> None:
        task = self.current_task()
        step = self.selected_step()
        if task is None or step is None:
            return
        index = task.steps.index(step)
        target = index + direction
        if target < 0 or target >= len(task.steps):
            return
        task.steps[index], task.steps[target] = task.steps[target], task.steps[index]
        self.app.save_data()
        self._load_steps(task)
        self.refresh()
        self.step_tree.selection_set(step.id)

    def on_show(self) -> None:
        self.refresh()
