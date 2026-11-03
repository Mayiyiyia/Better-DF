"""主窗口：导航、事件分发和生命周期。"""

from __future__ import annotations

import math
import tkinter as tk
from datetime import datetime

from .. import VERSION
from ..constants import APP_NAME, APP_NAME_CN
from ..events import EventBus
from ..logging_setup import setup_logging
from ..models import AccountStats, AppData
from ..storage import Store
from ..vision import TemplateMatcher, dependencies_ok
from . import theme
from .accounts import AccountsPage
from .dialogs import ConfirmDialog
from .logs import LogsPage
from .overlay import RunOverlay
from .overview import OverviewPage
from .settings import SettingsPage
from .stronghold import StrongholdPage
from .tasks import TasksPage
from .templates import TemplatesPage
from .theme import ACCENT, ACCENT_DARK, ACCENT_SOFT, BG, BG_SOFT, BORDER, DANGER, INFO, MUTED, PANEL, SUCCESS, TEXT, TEXT_SOFT
from .widgets import NavItem, StatusPill, Toast, make_button

PAGES = [
    ("overview", "◈", "总览"),
    ("logs", "≣", "运行日志"),
    ("settings", "⚙", "设置"),
]

STATE_PILL = {
    "idle": ("系统就绪", SUCCESS),
    "running": ("巡检运行中", ACCENT),
    "paused": ("已暂停", INFO),
    "stopping": ("正在停止", DANGER),
}


class DeltaOpsApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} · {APP_NAME_CN}")
        self.root.configure(bg=BG)
        self.root.minsize(1160, 680)
        # 固定 Tk 字体缩放，避免高 DPI 下组件高度与字号错位
        try:
            self.root.tk.call("tk", "scaling", 1.333333)
        except tk.TclError:
            pass
        self._set_geometry()
        try:
            from ..constants import APP_ICON

            if APP_ICON.exists():
                self.root.iconbitmap(str(APP_ICON))
        except Exception:
            pass

        self.store = Store()
        self.data: AppData = self.store.load()
        self.bus = EventBus()
        self.logger = setup_logging(self.bus, self.data.settings.log_level)
        self.matcher = TemplateMatcher(self.store.template_dir)
        from ..engine import AutomationEngine

        self.engine = AutomationEngine(self.bus, self.matcher)
        self.log_buffer: list[dict] = []
        self._minimized_by_engine = False
        self._page_name = "overview"
        self._closed = False
        self._nav_items: dict[str, NavItem] = {}
        self._current_account_name = ""
        self._current_task_name = ""
        self._overlay_by_run = False

        theme.setup_styles(self.root)
        self._build_header()
        self._build_body()
        self.overlay = RunOverlay(self)
        self.overlay.apply_settings()
        self.engine.capture_guard = self.overlay.capture_guard
        self.show_page("overview")
        self._bind_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.report_callback_exception = self._report_callback_exception

        self._startup_log()
        self._poll_bus()
        self._tick_clock()
        if not dependencies_ok()[0]:
            self.root.after(800, lambda: self.toast(dependencies_ok()[1] + "，请运行 run.bat 安装依赖", "error"))
        else:
            self.root.after(900, lambda: self.toast("操作台已就绪。运行时会自动显示置顶悬浮日志。", "info"))

    # ------------------------------------------------------------------ 窗口
    def _set_geometry(self) -> None:
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        width = min(1460, sw - 60)
        height = min(920, sh - 70)
        x = max(0, (sw - width) // 2)
        y = max(0, (sh - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=PANEL, height=72)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        border = tk.Frame(self.root, bg=BORDER, height=1)
        border.pack(fill="x", side="top")

        brand = tk.Frame(header, bg=PANEL, cursor="hand2")
        brand.pack(side="left", padx=(20, 0), fill="y")
        logo = tk.Canvas(brand, width=42, height=42, bg=PANEL, highlightthickness=0)
        logo.pack(side="left", pady=15)
        theme.rounded_rect(logo, 2, 2, 40, 40, 13, fill=ACCENT, outline="")
        for index in range(6):
            angle = math.radians(index * 60)
            logo.create_line(
                21,
                21,
                21 + 12 * math.cos(angle),
                21 + 12 * math.sin(angle),
                fill="#FFFFFF",
                width=2,
                capstyle="round",
            )
        logo.create_oval(17, 17, 25, 25, fill="#FFFFFF", outline="")
        logo.create_oval(19, 19, 23, 23, fill=ACCENT, outline="")

        logo_text = tk.Frame(brand, bg=PANEL)
        logo_text.pack(side="left", padx=(10, 0), pady=(13, 0))
        first_line = tk.Frame(logo_text, bg=PANEL)
        first_line.pack(anchor="w")
        tk.Label(first_line, text=APP_NAME, bg=PANEL, fg=TEXT, font=theme.font(14, "bold")).pack(side="left")
        tk.Label(first_line, text="  VISION", bg=PANEL, fg=ACCENT, font=theme.mono(8)).pack(side="left", pady=(4, 0))
        tk.Label(logo_text, text="特勤处视觉自动化助手", bg=PANEL, fg=MUTED, font=theme.font(8)).pack(anchor="w")

        brand.bind("<Button-1>", lambda _e: self.show_page("overview"))
        logo.bind("<Button-1>", lambda _e: self.show_page("overview"))

        hint_chip = tk.Frame(header, bg=BG_SOFT)
        hint_chip.pack(side="left", padx=(28, 0), pady=21)
        tk.Label(
            hint_chip,
            text="F10 暂停  ·  F12 紧急停止",
            bg=BG_SOFT,
            fg=MUTED,
            font=theme.mono(8),
            padx=10,
            pady=5,
        ).pack()

        right = tk.Frame(header, bg=PANEL)
        right.pack(side="right", padx=20, fill="y")
        self.clock_label = tk.Label(right, text="", bg=PANEL, fg=TEXT_SOFT, font=theme.mono(9))
        self.clock_label.pack(side="right", padx=(16, 0), pady=26)
        self.status_pill = StatusPill(right, "系统就绪", SUCCESS, PANEL, width=118, height=28)
        self.status_pill.pack(side="right", pady=22, padx=(10, 0))
        self.overlay_button = make_button(
            right, "▣  悬浮日志", self.toggle_overlay, "ghost", font_size=8, padx=10, pady=5
        )
        self.overlay_button.pack(side="right", pady=20, padx=(0, 8))
        tk.Label(
            right,
            text="仅屏幕识别 · 仅模拟键鼠",
            bg=PANEL,
            fg=INFO,
            font=theme.font(8),
        ).pack(side="right", padx=(0, 14), pady=26)

    def _build_body(self) -> None:
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)

        sidebar = tk.Frame(body, bg=BG_SOFT, width=210)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Frame(body, bg=BORDER, width=1).pack(side="left", fill="y")

        tk.Label(
            sidebar,
            text="工 作 区",
            bg=BG_SOFT,
            fg=MUTED,
            font=theme.font(8, "bold"),
            anchor="w",
        ).pack(fill="x", padx=24, pady=(22, 8))
        for name, symbol, label in PAGES:
            item = NavItem(sidebar, symbol, label, lambda n=name: self.show_page(n))
            item.pack(fill="x", padx=(10, 10), pady=2)
            self._nav_items[name] = item

        spacer = tk.Frame(sidebar, bg=BG_SOFT)
        spacer.pack(fill="both", expand=True)

        assistant = tk.Frame(sidebar, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        assistant.pack(fill="x", padx=14, pady=(0, 10))
        avatar = tk.Canvas(assistant, width=44, height=44, bg=PANEL, highlightthickness=0)
        avatar.pack(side="left", padx=(12, 8), pady=12)
        avatar.create_oval(2, 2, 42, 42, fill=ACCENT_SOFT, outline="#FFD7E6")
        avatar.create_text(22, 21, text="✦", fill=ACCENT, font=theme.font(15, "bold"))
        assistant_text = tk.Frame(assistant, bg=PANEL)
        assistant_text.pack(side="left", fill="x", expand=True, pady=10)
        tk.Label(assistant_text, text="视觉巡检助手", bg=PANEL, fg=TEXT, font=theme.font(9, "bold"), anchor="w").pack(fill="x")
        tk.Label(
            assistant_text,
            text="屏幕识别 · 本地执行",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(7),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        safety = tk.Frame(sidebar, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        safety.pack(fill="x", padx=14, pady=(0, 10))
        tk.Label(safety, text="安全边界", bg=PANEL, fg=ACCENT_DARK, font=theme.font(8, "bold"), anchor="w").pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(
            safety,
            text="前台窗口校验\nF12 紧急停止\n不读写游戏内存",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 10))

        bottom = tk.Frame(sidebar, bg=BG_SOFT)
        bottom.pack(fill="x", padx=20, pady=(0, 16))
        tk.Label(bottom, text=f"v{VERSION}", bg=BG_SOFT, fg=MUTED, font=theme.mono(8)).pack(side="left")
        tk.Label(bottom, text="LOCAL", bg=BG_SOFT, fg=SUCCESS, font=theme.mono(8)).pack(side="right")

        self.content = tk.Frame(body, bg=BG)
        self.content.pack(side="left", fill="both", expand=True)
        self.pages: dict[str, tk.Frame] = {
            "overview": OverviewPage(self.content, self),
            "stronghold": StrongholdPage(self.content, self),
            "accounts": AccountsPage(self.content, self),
            "tasks": TasksPage(self.content, self),
            "templates": TemplatesPage(self.content, self),
            "logs": LogsPage(self.content, self),
            "settings": SettingsPage(self.content, self),
        }
        # 只显示当前页；隐藏页不参与 resize 布局，避免窗口缩放卡顿。
        for entry in self.log_buffer[-80:]:
            self.pages["logs"].append(entry)

    def _bind_shortcuts(self) -> None:
        for index, (name, _symbol, _label) in enumerate(PAGES, start=1):
            self.root.bind(f"<Control-Key-{index}>", lambda _e, n=name: self.show_page(n))
        self.root.bind("<Control-Return>", lambda _e: self.start_engine())
        self.root.bind("<Control-Shift-S>", lambda _e: self.stop_engine())
        self.root.bind("<Control-Key-l>", lambda _e: self.toggle_overlay())

    # ------------------------------------------------------------------ 页面
    def show_page(self, name: str) -> None:
        if name not in self.pages:
            return
        self._page_name = name
        for key, item in self._nav_items.items():
            item.set_active(key == name)
        for frame in self.pages.values():
            frame.place_forget()
        page = self.pages[name]
        page.place(relx=0, rely=0, relwidth=1, relheight=1)
        page.tkraise()
        on_show = getattr(page, "on_show", None)
        if callable(on_show):
            try:
                on_show()
            except Exception as exc:
                self.logger.exception("刷新页面失败：%s", exc)
        self._update_badges()

    def _update_badges(self) -> None:
        if "accounts" in self._nav_items:
            self._nav_items["accounts"].set_badge(str(len(self.data.accounts)))
        if "templates" in self._nav_items:
            template_count = len(getattr(self.pages.get("templates"), "_names", []))
            self._nav_items["templates"].set_badge(str(template_count))

    # ------------------------------------------------------------------ 引擎
    def start_engine(self) -> None:
        if self.engine.is_running:
            return
        ok, message = dependencies_ok()
        if not ok:
            self.toast(message + "。请运行 run.bat 安装依赖。", "error")
            self.show_page("settings")
            return
        accounts = self.data.enabled_accounts()
        if not accounts:
            self.toast("没有启用的账号，请先到「账号管理」新增或启用账号", "warn")
            self.show_page("accounts")
            return
        missing = self._missing_templates()
        if missing:
            self.toast("以下步骤引用的模板不存在：" + "、".join(missing[:3]), "error")
            self.show_page("tasks")
            return
        task_names = {t.id: t.name for t in self.data.tasks}
        self.logger.info("═" * 24 + " 新巡检 " + "═" * 24)
        self.logger.info(
            "队列：%s",
            " / ".join(f"{a.name}[{task_names.get(a.task_id, '默认')}]" for a in accounts),
        )
        try:
            self.engine.start(
                accounts,
                self.data.tasks,
                self.data.settings,
                self.data.selected_task_id,
            )
        except Exception as exc:
            self.logger.error("启动失败：%s", exc)
            self.toast(f"启动失败：{exc}", "error")
            return
        self._overlay_by_run = False
        self._current_account_name = ""
        self._current_task_name = ""
        self.overlay.clear_logs()
        self.overlay.render_recent()
        self.toast(f"开始巡检：{len(accounts)} 个账号", "success")
        if self.data.settings.minimize_on_run:
            self.root.after(900, self._minimize_for_run)

    def toggle_overlay(self) -> None:
        if self.overlay.visible:
            self.overlay.hide()
            return
        self.overlay.render_recent()
        self.overlay.show(force=True)

    def _minimize_for_run(self) -> None:
        if self.engine.is_running and self.data.settings.minimize_on_run:
            self._minimized_by_engine = True
            self.root.iconify()

    def stop_engine(self) -> None:
        if self.engine.is_running:
            self.engine.stop("用户点击停止")
        else:
            self.toast("当前没有运行中的巡检", "info")

    def toggle_pause(self) -> None:
        self.engine.toggle_pause()

    def _missing_templates(self) -> list[str]:
        missing: list[str] = []
        run_tasks: list = []
        selected = self.data.selected_task_id
        for account in self.data.enabled_accounts():
            task = self.data.task_by_id(account.task_id) if account.task_id else None
            if task is None:
                task = self.data.task_by_id(selected)
            if task is not None and task not in run_tasks:
                run_tasks.append(task)
        for task in run_tasks:
            for step in task.steps:
                if not step.enabled:
                    continue
                if step.action in {"template_wait", "template_click", "template_key"}:
                    name = str(step.params.get("template", "")).strip()
                    if not name or not self.store.template_path(name).exists():
                        missing.append(f"{task.name} / {name or '未选择'}")
        return missing

    def _handle_state(self, state: str, message: str = "") -> None:
        text, color = STATE_PILL.get(state, STATE_PILL["idle"])
        self.status_pill.set(text, color)
        self.overlay.set_state(state)
        if state in {"running", "paused", "stopping"}:
            if self.data.settings.overlay_enabled:
                if not self.overlay.visible:
                    self.overlay.set_context(self._current_account_name, self._current_task_name)
                    self.overlay.render_recent()
                    self.overlay.show()
                self._overlay_by_run = True
        elif state == "idle" and self._overlay_by_run:
            if self.data.settings.overlay_autohide:
                self.root.after(2200, self._hide_overlay_after_run)
        if state == "idle" and self._minimized_by_engine:
            self._minimized_by_engine = False
            try:
                self.root.deiconify()
                self.root.lift()
            except tk.TclError:
                pass

    def _hide_overlay_after_run(self) -> None:
        if self.engine.state == "idle" and self._overlay_by_run:
            self._overlay_by_run = False
            self.overlay.hide()

    # ------------------------------------------------------------------ 总线
    def _poll_bus(self) -> None:
        if self._closed:
            return
        try:
            events = self.bus.drain(400)
        except Exception:
            events = []
        for kind, payload in events:
            try:
                if kind == "log":
                    self._on_log(payload)
                elif kind == "state":
                    self._handle_state(payload.get("state", "idle"), payload.get("message", ""))
                elif kind == "preview":
                    pass
                elif kind == "task":
                    self._current_task_name = payload.get("name", "")
                    self.overlay.set_context(self._current_account_name, self._current_task_name)
                elif kind == "account":
                    self._current_account_name = payload.get("name", "")
                    self.overlay.set_context(self._current_account_name, self._current_task_name)
                elif kind == "stats":
                    self.overlay.update_stats(
                        float(payload.get("elapsed", 0) or 0),
                        int(payload.get("actions", 0) or 0),
                        int(payload.get("matches", 0) or 0),
                        int(payload.get("done", 0) or 0),
                        int(payload.get("failed", 0) or 0),
                    )
                elif kind == "account_stats":
                    self._merge_account_stats(payload)
                elif kind == "finished":
                    self._on_finished(payload)
            except Exception as exc:
                self.logger.exception("处理界面事件失败：%s", exc)
        self.root.after(45, self._poll_bus)

    def _on_log(self, entry: dict) -> None:
        self.log_buffer.append(entry)
        if len(self.log_buffer) > 4000:
            self.log_buffer = self.log_buffer[-3000:]
        try:
            self.pages["logs"].append(entry)
            overview = self.pages.get("overview")
            if overview is not None:
                message = entry.get("message") or entry.get("msg") or str(entry)
                overview.append_log(message, str(entry.get("level", "info")).lower())
            self.overlay.append_log(entry)
        except (tk.TclError, KeyError):
            pass

    def _merge_account_stats(self, payload: dict) -> None:
        account = self.data.account_by_id(payload.get("id"))
        if account is None:
            return
        account.stats = AccountStats.from_dict(payload.get("stats"))
        self.save_data()
        if self._page_name == "accounts":
            self.pages["accounts"].refresh()

    def _on_finished(self, payload: dict) -> None:
        aborted = bool(payload.get("aborted"))
        self.save_data()
        self.refresh_all()
        if aborted:
            self.toast("巡检已停止，进度已保存", "warn")
        else:
            self.toast("巡检完成，账号统计已更新", "success")
        if self._minimized_by_engine:
            self._minimized_by_engine = False
            try:
                self.root.deiconify()
                self.root.lift()
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ 数据
    def save_data(self) -> None:
        try:
            self.store.save(self.data)
        except OSError as exc:
            self.logger.error("保存配置失败：%s", exc)

    def refresh_all(self) -> None:
        try:
            self.pages["overview"].refresh()
            self.pages["accounts"].refresh()
            self.pages["tasks"].refresh()
            self.pages["templates"].refresh()
            self.pages["settings"].reload()
            self.pages["logs"].rerender()
        except Exception as exc:
            self.logger.exception("刷新界面失败：%s", exc)
        self._update_badges()

    def apply_overlay_settings(self) -> None:
        try:
            self.overlay.apply_settings()
        except Exception as exc:
            self.logger.exception("刷新悬浮窗失败：%s", exc)

    def replace_data(self, data: AppData) -> None:
        self.data = data
        if not self.data.selected_task_id or not self.data.task_by_id(self.data.selected_task_id):
            self.data.selected_task_id = self.data.tasks[0].id if self.data.tasks else ""
        self.save_data()
        self.refresh_all()
        self.apply_overlay_settings()
        self.pages["tasks"].refresh()
        self._update_badges()
        self.logger.info(
            "已载入配置：%d 个账号，%d 个任务方案",
            len(self.data.accounts),
            len(self.data.tasks),
        )

    # ------------------------------------------------------------------ 辅助
    def withdraw(self) -> None:
        self.root.withdraw()

    def deiconify(self) -> None:
        self.root.deiconify()

    def lift(self) -> None:
        self.root.lift()

    def focus_force(self) -> None:
        self.root.focus_force()

    def after(self, delay_ms: int, callback):
        return self.root.after(delay_ms, callback)

    def toast(self, text: str, kind: str = "info") -> None:
        try:
            Toast(self.root, text, kind)
        except tk.TclError:
            pass

    def _tick_clock(self) -> None:
        if self._closed:
            return
        self.clock_label.configure(text=datetime.now().strftime("%Y-%m-%d  %H:%M:%S"))
        self._update_badges()
        self.root.after(1000, self._tick_clock)

    def _startup_log(self) -> None:
        self.logger.info("%s v%s 启动", APP_NAME, VERSION)
        self.logger.info("数据目录：%s", self.store.config_file.parent)
        self.logger.info("模板目录：%s（%d 个模板）", self.store.template_dir, len(self.store.list_templates()))
        self.logger.info("账号 %d 个，任务方案 %d 个", len(self.data.accounts), len(self.data.tasks))
        ok, message = dependencies_ok()
        if not ok:
            self.logger.error(message)
        else:
            self.logger.info("视觉依赖检查通过")
        if self.data.settings.startup_check and self.data.settings.dry_run:
            self.logger.warning("当前为演练模式：不会向游戏发送键鼠输入")
        if not self.data.tasks:
            self.logger.warning("任务方案为空，请在「任务编排」中创建方案")

    def _report_callback_exception(self, exc, val, tb) -> None:
        self.logger.error("界面异常：%s", val, exc_info=(exc, val, tb))
        self.toast(f"界面异常：{val}", "error")

    def _on_close(self) -> None:
        if self.engine.is_running:
            if not ConfirmDialog(
                self.root,
                "退出操作台",
                "巡检正在运行。退出会立即停止巡检并结束所有自动化动作，确定退出吗？",
                "停止并退出",
            ).show():
                return
            self.engine.stop("关闭操作台")
            self.engine.wait(2.0)
        self._closed = True
        self.save_data()
        try:
            self.overlay.destroy()
        except Exception:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        self.root.mainloop()


def create_app() -> DeltaOpsApp:
    return DeltaOpsApp()
