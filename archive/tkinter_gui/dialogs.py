"""模态对话框：账号编辑、窗口选择、步骤编辑。"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, ttk
from typing import Any

from ..account_import import parse_bulk_accounts
from ..constants import ACTION_FIELDS, ACTION_LABELS
from ..models import Account, TaskProfile, TaskStep, new_id
from ..storage import Store
from ..windows import list_windows
from . import theme
from .theme import BORDER, MUTED, PANEL, PANEL_ALT, TEXT, TEXT_SOFT
from .widgets import CheckButton, FormRow, ScrollableFrame, make_button

ACTION_HINTS = {
    "focus_game": "把配置中的游戏窗口激活到前台，并校验客户区。",
    "wait": "固定等待，期间可响应 F10 暂停 / F12 停止。",
    "key": "发送单键，使用扫描码；支持 a-z、数字、f1-f12、space、enter 等。",
    "hotkey": "依次按住组合键，例如 ctrl,1 或 alt,f。",
    "click": "坐标相对于游戏客户区左上角；-1 表示窗口中心。",
    "move": "把鼠标平滑移动到窗口内坐标。",
    "drag": "按住左键从起点拖拽到终点，坐标相对于游戏客户区。",
    "type": "以 Unicode 方式输入文本，适合搜索框；游戏内按键建议用「按下按键」。",
    "template_wait": "在客户区截图并做模板匹配，等待图片出现。",
    "template_click": "识别模板并点击中心点，适合按钮、入口、确认框。",
    "template_key": "识别模板出现后按下一个键，适合状态确认。",
    "screenshot": "保存当前客户区截图到 captures 目录，便于排查。",
}


class BaseDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, title: str, subtitle: str = "", width: int = 620, height: int = 600):
        super().__init__(parent)
        self.parent = parent
        self.result: Any = None
        self.overrideredirect(True)
        self.configure(bg=BORDER)
        self._drag_x = 0
        self._drag_y = 0
        self._width = width
        self._height = height

        shell = tk.Frame(self, bg=PANEL)
        shell.pack(fill="both", expand=True, padx=1, pady=1)
        header = tk.Frame(shell, bg=PANEL_ALT, height=64)
        header.pack(fill="x")
        header.pack_propagate(False)
        titles = tk.Frame(header, bg=PANEL_ALT)
        titles.pack(side="left", fill="y", padx=20)
        tk.Label(titles, text=title, bg=PANEL_ALT, fg=TEXT, font=theme.font(12, "bold"), anchor="w").pack(anchor="w", pady=(11, 0))
        if subtitle:
            tk.Label(titles, text=subtitle, bg=PANEL_ALT, fg=MUTED, font=theme.font(8), anchor="w").pack(anchor="w")
        close = tk.Label(header, text="✕", bg=PANEL_ALT, fg=MUTED, font=theme.font(11), cursor="hand2", padx=18)
        close.pack(side="right", fill="y")
        close.bind("<Button-1>", lambda _e: self.close(None))
        close.bind("<Enter>", lambda _e: close.configure(fg=theme.DANGER))
        close.bind("<Leave>", lambda _e: close.configure(fg=MUTED))
        for widget in (header, titles):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag)

        self.body = tk.Frame(shell, bg=PANEL)
        self.body.pack(fill="both", expand=True, padx=22, pady=(16, 8))
        self.footer = tk.Frame(shell, bg=PANEL)
        self.footer.pack(fill="x", padx=22, pady=(4, 18))

        self.bind("<Escape>", lambda _e: self.close(None))
        self._center()
        self.transient(parent)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.lift()
        self.grab_set()
        self.focus_force()

    def _start_drag(self, event) -> None:
        self._drag_x = event.x_root - self.winfo_x()
        self._drag_y = event.y_root - self.winfo_y()

    def _drag(self, event) -> None:
        x = event.x_root - self._drag_x
        y = event.y_root - self._drag_y
        self.geometry(f"+{x}+{y}")

    def _center(self) -> None:
        self.update_idletasks()
        try:
            px = self.parent.winfo_rootx()
            py = self.parent.winfo_rooty()
            pw = self.parent.winfo_width()
            ph = self.parent.winfo_height()
        except tk.TclError:
            px = py = 0
            pw, ph = 1200, 800
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(self._width, screen_w - 24)
        height = min(self._height, screen_h - 48)
        x = px + max(0, (pw - width) // 2)
        y = py + max(0, (ph - height) // 2)
        x = max(0, min(x, screen_w - width - 12))
        y = max(0, min(y, screen_h - height - 12))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def close(self, result: Any = None) -> None:
        self.result = result
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def show(self) -> Any:
        self.wait_window(self)
        return self.result

    def add_footer_buttons(self, confirm_text: str, on_confirm, cancel_text: str = "取消") -> None:
        make_button(self.footer, confirm_text, on_confirm, "primary").pack(side="right")
        make_button(self.footer, cancel_text, lambda: self.close(None), "ghost").pack(side="right", padx=(0, 8))


class BulkAccountDialog(BaseDialog):
    def __init__(self, parent, existing_qqs: set[str] | None = None):
        super().__init__(
            parent,
            "批量导入 QQ",
            "每行一个账号：`账号名,QQ`，也可以只写 QQ",
            width=680,
            height=540,
        )
        self.existing_qqs = existing_qqs or set()
        FormRow(self.body, "账号列表", "不保存密码；只保存 QQ，密码由官方启动器回填").pack(fill="x", pady=(0, 6))
        self.text = tk.Text(
            self.body,
            height=15,
            bg=PANEL_ALT,
            fg=TEXT,
            insertbackground=TEXT,
            font=theme.mono(9),
            relief="flat",
            padx=10,
            pady=8,
        )
        self.text.pack(fill="both", expand=True)
        self.text.insert(
            "1.0",
            "# 示例：\n# 账号 01,123456789\n# 账号 02,987654321\n",
        )
        self.error_label = tk.Label(self.body, text="", bg=PANEL, fg=theme.DANGER, font=theme.font(8), anchor="w")
        self.error_label.pack(fill="x", pady=(6, 0))
        self.add_footer_buttons("导入", self._confirm)

    def _confirm(self) -> None:
        result = parse_bulk_accounts(self.text.get("1.0", "end"), self.existing_qqs)
        if not result.accounts:
            self.error_label.configure(text="；".join(result.errors) or "没有可导入的账号")
            return
        self.close(result)


class AccountDialog(BaseDialog):
    def __init__(self, parent, store: Store, tasks: list[TaskProfile], account: Account | None = None):
        super().__init__(
            parent,
            "编辑账号" if account else "新增账号",
            "多账号队列 · 不保存密码与登录凭据",
            width=680,
            height=790,
        )
        self.store = store
        self.account = account
        self._tasks = tasks
        self._task_names = [t.name for t in tasks]
        self._task_map = {t.name: t.id for t in tasks}
        self._source = account or Account(id=new_id("acc_"), name="新账号")

        form_scroll = ScrollableFrame(self.body, bg=PANEL)
        form_scroll.pack(fill="both", expand=True)
        form = form_scroll.inner

        row = tk.Frame(form, bg=PANEL)
        row.pack(fill="x", pady=(0, 12))
        self.name_var = tk.StringVar(value=self._source.name)
        self.identity_var = tk.StringVar(value=self._source.identity)
        self._entry_row(row, "账号名称", self.name_var, 0, "登录标识（仅备注）", self.identity_var, 1)

        self.window_var = tk.StringVar(value=self._source.window_title)
        FormRow(form, "游戏窗口标题", "支持包含匹配，例如「三角洲行动」").pack(fill="x", pady=(0, 4))
        window_line = tk.Frame(form, bg=PANEL)
        window_line.pack(fill="x", pady=(0, 12))
        ttk.Entry(window_line, textvariable=self.window_var).pack(side="left", fill="x", expand=True)
        make_button(window_line, "检测窗口", self._pick_window, "ghost", font_size=9, padx=10, pady=6).pack(side="left", padx=(8, 0))
        tk.Label(
            form,
            text="留空表示不绑定窗口，直接对当前屏幕执行（建议填写标题以避免误操作）",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
            anchor="w",
        ).pack(fill="x", pady=(0, 12))

        self.task_var = tk.StringVar()
        current_task = next((t for t in tasks if t.id == self._source.task_id), None)
        self.task_var.set(current_task.name if current_task else (tasks[0].name if tasks else ""))
        FormRow(form, "绑定任务方案", "账号执行时优先使用此方案").pack(fill="x", pady=(0, 4))
        task_combo = ttk.Combobox(form, textvariable=self.task_var, values=self._task_names, state="readonly")
        task_combo.pack(fill="x", pady=(0, 12))

        self.launch_var = tk.StringVar(value=self._source.launch_command)
        FormRow(form, "启动命令（可选）", "仅在设置中启用「自动启动」时执行").pack(fill="x", pady=(0, 4))
        launch_line = tk.Frame(form, bg=PANEL)
        launch_line.pack(fill="x", pady=(0, 12))
        ttk.Entry(launch_line, textvariable=self.launch_var).pack(side="left", fill="x", expand=True)
        make_button(launch_line, "浏览", self._browse_launcher, "ghost", font_size=9, padx=10, pady=6).pack(side="left", padx=(8, 0))

        row2 = tk.Frame(form, bg=PANEL)
        row2.pack(fill="x", pady=(0, 12))
        left = tk.Frame(row2, bg=PANEL)
        left.pack(side="left", fill="x", expand=True, padx=(0, 10))
        FormRow(left, "每日时长上限（分钟）", "0 表示不限制").pack(fill="x")
        self.limit_var = tk.StringVar(value=str(self._source.daily_limit_minutes))
        ttk.Spinbox(left, from_=0, to=1440, textvariable=self.limit_var, increment=10).pack(fill="x", pady=(4, 0))
        right = tk.Frame(row2, bg=PANEL)
        right.pack(side="left", fill="x", expand=True)
        FormRow(right, "队列优先级", "数字越大越优先").pack(fill="x")
        self.priority_var = tk.StringVar(value=str(self._source.priority))
        ttk.Spinbox(right, from_=0, to=999, textvariable=self.priority_var, increment=5).pack(fill="x", pady=(4, 0))

        self.enabled_var = tk.BooleanVar(value=self._source.enabled)
        enabled_row = tk.Frame(form, bg=PANEL)
        enabled_row.pack(fill="x", pady=(2, 12))
        CheckButton(enabled_row, "加入自动巡检队列", self.enabled_var).pack(side="left")

        FormRow(form, "备注", "可填写区服、角色、用途等，不会保存密码").pack(fill="x", pady=(0, 4))
        self.note_text = tk.Text(
            form,
            height=3,
            bg=theme.BG_SOFT,
            fg=TEXT,
            insertbackground=theme.ACCENT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=theme.ACCENT,
            font=theme.font(9),
            padx=8,
            pady=6,
        )
        self.note_text.pack(fill="x", pady=(0, 10))
        self.note_text.insert("1.0", self._source.note)

        if account:
            stats = account.stats
            info = tk.Frame(form, bg=theme.BG_SOFT)
            info.pack(fill="x", pady=(2, 0))
            tk.Label(
                info,
                text=f"累计运行 {stats.runs} 次 · 成功 {stats.successes} 次 · 失败 {stats.failures} 次 · 累计 {int(stats.total_seconds // 60)} 分钟",
                bg=theme.BG_SOFT,
                fg=MUTED,
                font=theme.font(8),
            ).pack(padx=12, pady=8, anchor="w")

        self.add_footer_buttons("保存账号", self._save)

    def _entry_row(self, parent, l1: str, v1, c1: int, l2: str, v2, c2: int) -> None:
        for index, (label, var) in enumerate(((l1, v1), (l2, v2))):
            cell = tk.Frame(parent, bg=PANEL)
            cell.pack(side="left", fill="x", expand=True, padx=(0, 10) if index == 0 else (10, 0))
            FormRow(cell, label).pack(fill="x")
            ttk.Entry(cell, textvariable=var).pack(fill="x", pady=(4, 0))

    def _pick_window(self) -> None:
        selected = WindowPickerDialog(self, self.window_var.get()).show()
        if selected:
            self.window_var.set(selected)

    def _browse_launcher(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="选择启动程序",
            filetypes=[("程序", "*.exe"), ("所有文件", "*.*")],
        )
        if path:
            self.launch_var.set(f'"{path}"')

    def _save(self) -> None:
        name = self.name_var.get().strip()
        if not name:
            self.name_var.set("未命名账号")
        account = self._source
        account.name = self.name_var.get().strip() or "未命名账号"
        account.identity = self.identity_var.get().strip()
        account.window_title = self.window_var.get().strip()
        account.task_id = self._task_map.get(self.task_var.get(), account.task_id)
        account.launch_command = self.launch_var.get().strip()
        try:
            account.daily_limit_minutes = max(0, int(float(self.limit_var.get())))
        except ValueError:
            account.daily_limit_minutes = 0
        try:
            account.priority = int(float(self.priority_var.get()))
        except ValueError:
            account.priority = 50
        account.enabled = bool(self.enabled_var.get())
        account.note = self.note_text.get("1.0", "end-1c").strip()
        self.close(account)


class WindowPickerDialog(BaseDialog):
    def __init__(self, parent, current: str = ""):
        super().__init__(parent, "选择游戏窗口", "只列出当前可见的顶层窗口", width=720, height=540)
        self.selected: str | None = None
        self._windows = []

        top = tk.Frame(self.body, bg=PANEL)
        top.pack(fill="x", pady=(0, 10))
        self.filter_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.filter_var)
        entry.pack(side="left", fill="x", expand=True)
        entry.insert(0, current)
        self.filter_var.trace_add("write", lambda *_: self._refresh())
        make_button(top, "刷新", self._load, "ghost", font_size=9, padx=10, pady=6).pack(side="left", padx=(8, 0))

        columns = ("title", "exe", "size")
        self.tree = ttk.Treeview(self.body, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("title", text="窗口标题")
        self.tree.heading("exe", text="进程")
        self.tree.heading("size", text="大小")
        self.tree.column("title", width=440, anchor="w")
        self.tree.column("exe", width=150, anchor="w")
        self.tree.column("size", width=90, anchor="center")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self._choose())
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.hint = tk.Label(
            self.body,
            text="提示：先让游戏窗口处于可见状态，再点击刷新。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
            anchor="w",
        )
        self.hint.pack(fill="x", pady=(8, 0))

        make_button(self.footer, "使用此窗口", self._choose, "primary").pack(side="right")
        make_button(self.footer, "整屏模式（留空）", lambda: self.close(""), "ghost").pack(side="right", padx=(0, 8))
        self._load()

    def _load(self) -> None:
        try:
            self._windows = list_windows()
        except Exception:
            self._windows = []
        self._refresh()

    def _refresh(self) -> None:
        query = self.filter_var.get().strip().lower()
        for item in self.tree.get_children():
            self.tree.delete(item)
        for window in self._windows:
            if query and query not in window.title.lower() and query not in window.exe.lower():
                continue
            self.tree.insert(
                "",
                "end",
                iid=str(window.hwnd),
                values=(window.title, window.exe or "-", f"{window.width}×{window.height}"),
            )

    def _on_select(self, _event=None) -> None:
        selection = self.tree.selection()
        if selection:
            item = self.tree.item(selection[0])
            self.hint.configure(text=f"已选择：{item['values'][0]}", fg=theme.TEXT_SOFT)

    def _choose(self) -> None:
        selection = self.tree.selection()
        if not selection:
            self.hint.configure(text="请先选择一个窗口", fg=theme.ACCENT)
            return
        item = self.tree.item(selection[0])
        self.close(str(item["values"][0]))


class StepDialog(BaseDialog):
    def __init__(self, parent, store: Store, step: TaskStep | None = None):
        super().__init__(
            parent,
            "编辑动作" if step else "新增动作",
            "视觉识别步骤优先使用模板，坐标均相对游戏客户区",
            width=660,
            height=700,
        )
        self.store = store
        self.step = step or TaskStep(action="template_click", enabled=True)
        self._vars: dict[str, tk.Variable] = {}
        self._widgets: list[tk.Widget] = []
        self.action_var = tk.StringVar(value=ACTION_LABELS.get(self.step.action, self.step.action))
        self.label_var = tk.StringVar(value=self.step.label)
        self.enabled_var = tk.BooleanVar(value=self.step.enabled)

        top = tk.Frame(self.body, bg=PANEL)
        top.pack(fill="x")
        left = tk.Frame(top, bg=PANEL)
        left.pack(side="left", fill="x", expand=True, padx=(0, 10))
        FormRow(left, "动作类型").pack(fill="x")
        self.action_combo = ttk.Combobox(
            left,
            textvariable=self.action_var,
            values=[ACTION_LABELS[k] for k in ACTION_LABELS],
            state="readonly",
        )
        self.action_combo.pack(fill="x", pady=(4, 0))
        self.action_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_action_change())
        right = tk.Frame(top, bg=PANEL)
        right.pack(side="left", fill="x", expand=True)
        FormRow(right, "步骤名称（可选）").pack(fill="x")
        ttk.Entry(right, textvariable=self.label_var).pack(fill="x", pady=(4, 0))

        self.hint = tk.Label(
            self.body,
            text=ACTION_HINTS.get(self.step.action, ""),
            bg=theme.BG_SOFT,
            fg=MUTED,
            font=theme.font(8),
            wraplength=580,
            justify="left",
            anchor="w",
            padx=10,
            pady=8,
        )
        self.hint.pack(fill="x", pady=(12, 10))

        self.params_frame = tk.Frame(self.body, bg=PANEL)
        self.params_frame.pack(fill="both", expand=True)
        self._build_params(self.step.params)

        enabled = CheckButton(self.body, "启用此步骤", self.enabled_var)
        enabled.pack(anchor="w", pady=(10, 0))

        self.error = tk.Label(self.body, text="", bg=PANEL, fg=theme.DANGER, font=theme.font(8), anchor="w")
        self.error.pack(fill="x", pady=(4, 0))
        self.add_footer_buttons("保存动作", self._save)

    def _action_key(self) -> str:
        label = self.action_var.get()
        for key, value in ACTION_LABELS.items():
            if value == label:
                return key
        return label

    def _on_action_change(self) -> None:
        key = self._action_key()
        self.hint.configure(text=ACTION_HINTS.get(key, ""))
        for widget in self.params_frame.winfo_children():
            widget.destroy()
        self._vars.clear()
        self._build_params({})

    def _build_params(self, values: dict[str, Any]) -> None:
        action = self._action_key()
        specs = ACTION_FIELDS.get(action, [])
        if not specs:
            tk.Label(
                self.params_frame,
                text="此动作不需要额外参数",
                bg=PANEL,
                fg=MUTED,
                font=theme.font(9),
            ).pack(anchor="w", pady=8)
            return
        for spec in specs:
            key = spec["key"]
            kind = spec.get("type", "str")
            default = spec.get("default", "")
            value = values.get(key, default)
            row = tk.Frame(self.params_frame, bg=PANEL)
            row.pack(fill="x", pady=(0, 9))
            tk.Label(row, text=spec.get("label", key), bg=PANEL, fg=TEXT_SOFT, font=theme.font(9), anchor="w", width=30).pack(side="left")
            widget_holder = tk.Frame(row, bg=PANEL)
            widget_holder.pack(side="left", fill="x", expand=True)
            if kind == "bool":
                var = tk.BooleanVar(value=bool(value))
                CheckButton(widget_holder, "启用", var).pack(anchor="w")
            elif kind == "choice":
                var = tk.StringVar(value=str(value))
                combo = ttk.Combobox(widget_holder, textvariable=var, values=spec.get("choices", []), state="readonly")
                combo.pack(fill="x")
            elif kind == "template":
                var = tk.StringVar(value=str(value))
                names = [p.name for p in self.store.list_templates()]
                combo = ttk.Combobox(widget_holder, textvariable=var, values=names)
                combo.pack(fill="x")
                if not names:
                    tk.Label(
                        widget_holder,
                        text="模板库为空，请先到「模板库」截图或导入",
                        bg=PANEL,
                        fg=theme.ACCENT,
                        font=theme.font(8),
                        anchor="w",
                    ).pack(anchor="w")
            else:
                var = tk.StringVar(value=str(value))
                ttk.Entry(widget_holder, textvariable=var).pack(fill="x")
            self._vars[key] = var

    def _save(self) -> None:
        action = self._action_key()
        params: dict[str, Any] = {}
        for spec in ACTION_FIELDS.get(action, []):
            key = spec["key"]
            var = self._vars.get(key)
            if var is None:
                continue
            kind = spec.get("type")
            raw = var.get()
            if kind == "bool":
                params[key] = bool(raw)
            elif kind == "int":
                try:
                    params[key] = int(float(str(raw)))
                except ValueError:
                    self._fail(f"「{spec['label']}」必须是整数")
                    return
            elif kind == "float":
                try:
                    params[key] = float(str(raw))
                except ValueError:
                    self._fail(f"「{spec['label']}」必须是数字")
                    return
            else:
                params[key] = str(raw).strip()
        if action in {"template_wait", "template_click", "template_key"}:
            template = str(params.get("template", "")).strip()
            if not template:
                self._fail("请选择模板图片")
                return
            if not self.store.template_path(template).exists():
                self._fail(f"模板文件不存在：{template}")
                return
            threshold = float(params.get("threshold", 0.86))
            if not 0 < threshold <= 1:
                self._fail("相似度阈值需在 0 到 1 之间")
                return
        if action == "click" or action == "move":
            if params.get("x", -1) < -1 or params.get("y", -1) < -1:
                self._fail("坐标必须为 -1 或大于等于 0")
                return
        if action in {"key", "template_key"} and not str(params.get("key", "")).strip():
            self._fail("按键不能为空")
            return
        if action == "hotkey" and not str(params.get("keys", "")).strip():
            self._fail("组合键不能为空")
            return

        step = self.step
        step.action = action
        step.label = self.label_var.get().strip()
        step.params = params
        step.enabled = bool(self.enabled_var.get())
        self.close(step)

    def _fail(self, message: str) -> None:
        self.error.configure(text=message)


class TextPromptDialog(BaseDialog):
    def __init__(self, parent, title: str, label: str, value: str = "", subtitle: str = "", width: int = 460, height: int = 250):
        super().__init__(parent, title, subtitle, width=width, height=height)
        self.var = tk.StringVar(value=value)
        tk.Label(self.body, text=label, bg=PANEL, fg=TEXT_SOFT, font=theme.font(9), anchor="w").pack(fill="x", pady=(4, 6))
        entry = ttk.Entry(self.body, textvariable=self.var)
        entry.pack(fill="x")
        entry.focus_set()
        entry.select_range(0, "end")
        entry.bind("<Return>", lambda _e: self._ok())
        self.error = tk.Label(self.body, text="", bg=PANEL, fg=theme.DANGER, font=theme.font(8), anchor="w")
        self.error.pack(fill="x", pady=(6, 0))
        self.add_footer_buttons("确定", self._ok)

    def _ok(self) -> None:
        value = self.var.get().strip()
        if not value:
            self.error.configure(text="不能为空")
            return
        self.close(value)


class ConfirmDialog(BaseDialog):
    def __init__(self, parent, title: str, message: str, confirm_text: str = "删除", danger: bool = True):
        super().__init__(parent, title, "", width=460, height=310)
        tk.Label(
            self.body,
            text=message,
            bg=PANEL,
            fg=TEXT_SOFT,
            font=theme.font(10),
            wraplength=380,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(14, 10))
        make_button(self.footer, confirm_text, lambda: self.close(True), "danger" if danger else "primary").pack(side="right")
        make_button(self.footer, "取消", lambda: self.close(False), "ghost").pack(side="right", padx=(0, 8))
        self.bind("<Return>", lambda _e: self.close(True))
