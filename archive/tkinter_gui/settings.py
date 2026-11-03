"""设置页：安全选项、执行节奏、视觉链路自检与配置维护。"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from ..constants import CAPTURE_DIR, DATA_DIR, LOG_DIR, TEMPLATE_DIR
from ..logging_setup import set_log_level
from ..models import AppSettings
from ..utils import open_path
from ..vision import ScreenCapture, TemplateMatcher, dependencies_ok, save_frame
from . import theme
from .dialogs import ConfirmDialog
from .theme import BG, DANGER, MUTED, PANEL, SUCCESS, TEXT, TEXT_SOFT
from .widgets import Card, ScrollableFrame, SectionHeader, ToggleRow, make_button


class SettingsPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self._vars: dict[str, tk.Variable] = {}
        self._build()
        self.reload()

    def _build(self) -> None:
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=(18, 14))
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(1, weight=1)

        header = tk.Frame(outer, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="设置", bg=BG, fg=TEXT, font=theme.font(19, "bold"), anchor="w").pack(anchor="w")
        tk.Label(
            left,
            text="安全边界、执行节奏、视觉自检与本地数据",
            bg=BG,
            fg=MUTED,
            font=theme.font(9),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))
        self.env_label = tk.Label(header, text="", bg=BG, fg=MUTED, font=theme.font(8))
        self.env_label.pack(side="right", pady=(12, 0))

        scroll = ScrollableFrame(outer, bg=BG)
        scroll.grid(row=1, column=0, sticky="nsew")
        grid = tk.Frame(scroll.inner, bg=BG)
        grid.pack(fill="both", expand=True)
        grid.grid_columnconfigure(0, weight=1, uniform="set")
        grid.grid_columnconfigure(1, weight=1, uniform="set")

        self._build_safety(grid)
        self._build_timing(grid)
        self._build_visual(grid)
        self._build_hotkeys(grid)
        self._build_data(grid)

        footer = tk.Frame(outer, bg=BG)
        footer.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self.save_hint = tk.Label(footer, text="设置在下一次启动巡检时生效；日志级别会立即生效。", bg=BG, fg=MUTED, font=theme.font(8))
        self.save_hint.pack(side="left")
        make_button(footer, "环境自检", self.self_check, "secondary", font_size=9, padx=12, pady=7).pack(side="right")
        make_button(footer, "保存设置", self.save, "primary", font_size=9, padx=16, pady=7).pack(side="right", padx=(0, 8))

    # ------------------------------------------------------------------ 分区
    def _card(self, grid, row: int, column: int, title: str, subtitle: str, pady=(0, 14), columnspan=1):
        card = Card(grid, padding=0)
        card.grid(row=row, column=column, sticky="nsew", padx=(0, 7) if column == 0 else (7, 0), pady=pady, columnspan=columnspan)
        inner = tk.Frame(card.body, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=16, pady=14)
        SectionHeader(inner, title, subtitle).pack(fill="x", pady=(0, 10))
        return inner

    def _build_safety(self, grid) -> None:
        inner = self._card(grid, 0, 0, "运行安全", "默认只对前台游戏窗口发送输入")
        self._add_toggle(inner, "window_only", "只在前台窗口执行", "目标窗口失去前台焦点时拦截键鼠输入，避免误操作。")
        self._add_toggle(inner, "dry_run", "演练模式", "只截图与识别，不真正发送键鼠；用于调试模板。")
        self._add_toggle(inner, "minimize_on_run", "开始后最小化操作台", "把屏幕让给游戏，避免遮挡识别区域。")
        self._add_toggle(inner, "auto_launch", "找不到窗口时自动启动", "仅在账号配置了启动命令时执行。")
        self._add_toggle(inner, "startup_check", "启动时做环境检查", "检查依赖、模板、屏幕时记录日志。")

        warn = tk.Frame(inner, bg=theme.DANGER_SOFT)
        warn.pack(fill="x", pady=(10, 0))
        tk.Label(
            warn,
            text="仅在你拥有权限、且游戏规则允许的范围内使用。工具不读取游戏内存、不注入进程、不绕过反作弊。",
            bg=theme.DANGER_SOFT,
            fg=DANGER,
            font=theme.font(8),
            wraplength=470,
            justify="left",
            anchor="w",
        ).pack(padx=10, pady=8, fill="x")

    def _build_timing(self, grid) -> None:
        inner = self._card(grid, 0, 1, "执行节奏", "更慢更稳，避免输入过快导致界面丢失")
        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x", pady=(0, 10))
        self._num_field(row, "动作间隔(s)", "action_interval", 0.0, 30.0, 0.05, 0, 8)
        self._num_field(row, "账号间隔(s)", "account_interval", 0.0, 600.0, 1.0, 1, 8)

        row2 = tk.Frame(inner, bg=PANEL)
        row2.pack(fill="x", pady=(0, 10))
        self._num_field(row2, "鼠标抖动(px)", "random_jitter_px", 0, 20, 1, 0, 7)
        self._num_field(row2, "最大运行(分钟)", "max_runtime_minutes", 0, 1440, 10, 1, 7)
        tk.Label(
            inner,
            text="动作间隔用于点击/按键后的缓冲；最大运行时间为 0 表示不限制。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
            wraplength=470,
            justify="left",
            anchor="w",
        ).pack(fill="x")

    def _build_visual(self, grid) -> None:
        inner = self._card(grid, 1, 0, "视觉与识别", "截图预览不会上传到任何服务器")
        self._add_toggle(inner, "preview_enabled", "实时视觉预览", "把最近一帧与匹配框发送到操作台；关闭可降低占用。")
        info = tk.Frame(inner, bg=theme.BG_SOFT)
        info.pack(fill="x", pady=(10, 0))
        tk.Label(
            info,
            text="截图后端：Windows GDI / mss\n模板目录：assets/templates",
            bg=theme.BG_SOFT,
            fg=TEXT_SOFT,
            font=theme.mono(8),
            justify="left",
            anchor="w",
        ).pack(padx=10, pady=8, fill="x")
        tk.Label(
            inner,
            text="悬浮窗每次截图前会自动隐藏，截图完成后恢复，不依赖屏幕录制排除接口。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
            wraplength=470,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(10, 0))
        make_button(inner, "测试截图与匹配", self.self_check, "info", font_size=8, padx=10, pady=5).pack(anchor="w", pady=(10, 0))

    def _build_hotkeys(self, grid) -> None:
        inner = self._card(grid, 1, 1, "热键、日志与悬浮窗", "全局热键在任务执行期间持续轮询")
        row = tk.Frame(inner, bg=PANEL)
        row.pack(fill="x", pady=(0, 10))
        self._combo_field(row, "暂停热键", "pause_hotkey", ["F8", "F9", "F10", "F11"], 0)
        self._combo_field(row, "停止热键", "stop_hotkey", ["F9", "F10", "F11", "F12"], 1)
        row2 = tk.Frame(inner, bg=PANEL)
        row2.pack(fill="x", pady=(0, 6))
        self._combo_field(row2, "日志级别", "log_level", ["DEBUG", "INFO", "WARNING", "ERROR"], 0)
        row3 = tk.Frame(inner, bg=PANEL)
        row3.pack(fill="x", pady=(0, 6))
        self._combo_field(row3, "界面主题", "theme_mode", ["system", "light", "dark"], 0)
        tk.Label(
            inner,
            text="主题修改后需要重启软件生效；system 跟随 Windows 应用主题。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
            wraplength=470,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(0, 6))
        tk.Label(
            inner,
            text="F12 默认紧急停止；停止会中断当前动作并结束本轮巡检。",
            bg=PANEL,
            fg=MUTED,
            font=theme.font(8),
            wraplength=470,
            justify="left",
            anchor="w",
        ).pack(fill="x")

        divider = tk.Frame(inner, bg=theme.BORDER_SOFT, height=1)
        divider.pack(fill="x", pady=(10, 6))
        tk.Label(inner, text="运行悬浮窗", bg=PANEL, fg=TEXT, font=theme.font(9, "bold"), anchor="w").pack(fill="x", pady=(0, 2))
        self._add_toggle(inner, "overlay_enabled", "运行时显示置顶日志", "在游戏上方显示半透明运行日志、当前账号和输入统计。")
        self._add_toggle(inner, "overlay_clickthrough", "鼠标穿透（推荐）", "悬浮窗不拦截点击，不会挡住自动化操作；关闭穿透后才能拖动。")
        self._add_toggle(inner, "overlay_autohide", "运行结束后自动隐藏", "结束后保留 2 秒最终日志，然后自动收起。")

        overlay_row = tk.Frame(inner, bg=PANEL)
        overlay_row.pack(fill="x", pady=(6, 0))
        tk.Label(overlay_row, text="透明度", bg=PANEL, fg=MUTED, font=theme.font(8)).pack(side="left")
        self._vars["overlay_opacity"] = tk.StringVar(value=str(self.app.data.settings.overlay_opacity))
        ttk.Spinbox(overlay_row, from_=55, to=100, increment=5, width=6, textvariable=self._vars["overlay_opacity"]).pack(side="left", padx=(8, 4))
        tk.Label(overlay_row, text="%", bg=PANEL, fg=MUTED, font=theme.font(8)).pack(side="left")
        make_button(overlay_row, "重置位置", self.reset_overlay_position, "ghost", font_size=8, padx=8, pady=4).pack(side="right")

    def _build_data(self, grid) -> None:
        inner = self._card(grid, 2, 0, "数据与维护", "配置、模板、截图和日志全部保存在本地", columnspan=2)
        paths = [
            ("配置", DATA_DIR / "config.json"),
            ("模板", TEMPLATE_DIR),
            ("截图", CAPTURE_DIR),
            ("日志", LOG_DIR),
        ]
        for label, path in paths:
            row = tk.Frame(inner, bg=PANEL)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=label, bg=PANEL, fg=MUTED, font=theme.font(8), width=5, anchor="w").pack(side="left")
            tk.Label(row, text=str(path), bg=PANEL, fg=TEXT_SOFT, font=theme.mono(8), anchor="w").pack(side="left", fill="x", expand=True)
            make_button(row, "打开", lambda p=path: open_path(p), "ghost", font_size=8, padx=8, pady=3).pack(side="right")
        actions = tk.Frame(inner, bg=PANEL)
        actions.pack(fill="x", pady=(10, 0))
        make_button(actions, "导出配置", self.export_config, "secondary", font_size=8, padx=10, pady=5).pack(side="left")
        make_button(actions, "导入配置", self.import_config, "secondary", font_size=8, padx=10, pady=5).pack(side="left", padx=(8, 0))
        make_button(actions, "恢复默认设置", self.reset_settings, "ghost", font_size=8, padx=10, pady=5).pack(side="left", padx=(8, 0))

    # ------------------------------------------------------------------ 控件
    def _add_toggle(self, parent, key: str, title: str, description: str) -> None:
        var = tk.BooleanVar(value=getattr(self.app.data.settings, key, False))
        self._vars[key] = var
        ToggleRow(parent, title, description, var).pack(fill="x", pady=4)

    def _num_field(self, parent, label: str, key: str, low: float, high: float, increment: float, column: int, width: int) -> None:
        cell = tk.Frame(parent, bg=PANEL)
        cell.pack(side="left", fill="x", expand=True, padx=(0, 10) if column == 0 else (10, 0))
        tk.Label(cell, text=label, bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w").pack(fill="x")
        var = tk.StringVar(value=str(getattr(self.app.data.settings, key, 0)))
        self._vars[key] = var
        ttk.Spinbox(cell, from_=low, to=high, increment=increment, textvariable=var, width=width).pack(fill="x", pady=(3, 0))

    def _combo_field(self, parent, label: str, key: str, values: list[str], column: int) -> None:
        cell = tk.Frame(parent, bg=PANEL)
        cell.pack(side="left", fill="x", expand=True, padx=(0, 10) if column == 0 else (10, 0))
        tk.Label(cell, text=label, bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w").pack(fill="x")
        var = tk.StringVar(value=str(getattr(self.app.data.settings, key, values[0])))
        self._vars[key] = var
        ttk.Combobox(cell, textvariable=var, values=values, state="readonly").pack(fill="x", pady=(3, 0))

    # ------------------------------------------------------------------ 数据
    def reload(self) -> None:
        settings = self.app.data.settings
        for key, var in self._vars.items():
            value = getattr(settings, key, None)
            if isinstance(var, tk.BooleanVar):
                var.set(bool(value))
            else:
                var.set(str(value))
        ok, message = dependencies_ok()
        self.env_label.configure(
            text="● 视觉依赖正常" if ok else f"● {message}",
            fg=SUCCESS if ok else DANGER,
        )

    def save(self) -> None:
        s = self.app.data.settings
        try:
            action_interval = max(0.0, float(self._vars["action_interval"].get()))
            account_interval = max(0.0, float(self._vars["account_interval"].get()))
            jitter = max(0, int(float(self._vars["random_jitter_px"].get())))
            max_runtime = max(0, int(float(self._vars["max_runtime_minutes"].get())))
            overlay_opacity = max(55, min(100, int(float(self._vars["overlay_opacity"].get()))))
        except (ValueError, KeyError):
            self.app.toast("数值设置格式不正确", "warn")
            return
        pause_key = str(self._vars["pause_hotkey"].get()).upper()
        stop_key = str(self._vars["stop_hotkey"].get()).upper()
        if pause_key == stop_key:
            self.app.toast("暂停热键与停止热键不能相同", "warn")
            return
        s.action_interval = action_interval
        s.account_interval = account_interval
        s.random_jitter_px = jitter
        s.max_runtime_minutes = max_runtime
        s.overlay_opacity = overlay_opacity
        for key in (
            "window_only",
            "dry_run",
            "minimize_on_run",
            "auto_launch",
            "startup_check",
            "preview_enabled",
            "overlay_enabled",
            "overlay_clickthrough",
            "overlay_autohide",
        ):
            if key in self._vars:
                setattr(s, key, bool(self._vars[key].get()))
        s.pause_hotkey = pause_key
        s.stop_hotkey = stop_key
        s.log_level = str(self._vars["log_level"].get()).upper()
        s.theme_mode = str(self._vars.get("theme_mode", tk.StringVar(value="system")).get()).lower()
        self.app.data.settings = s
        self.app.save_data()
        set_log_level(s.log_level)
        self.app.apply_overlay_settings()
        self.app.logger.info("运行设置已保存")
        self.app.toast("设置已保存", "success")

    def reset_overlay_position(self) -> None:
        self.app.data.settings.overlay_x = -1
        self.app.data.settings.overlay_y = -1
        self.app.save_data()
        self.app.apply_overlay_settings()
        self.app.toast("悬浮窗位置已重置到右上角", "success")

    def self_check(self) -> None:
        self.app.logger.info("开始环境自检…")
        ok, message = dependencies_ok()
        if not ok:
            self.app.logger.error(message)
            self.app.toast(message, "error")
            return
        templates = self.app.store.list_templates()
        self.app.logger.info("视觉依赖：正常；模板数量：%d；数据目录：%s", len(templates), DATA_DIR)
        capture = ScreenCapture()
        try:
            result = capture.capture(None)
            path = CAPTURE_DIR / f"selfcheck_{datetime.now():%Y%m%d_%H%M%S}.png"
            save_frame(result.frame, path)
            self.app.logger.info("截图成功：%dx%d，已保存 %s", result.width, result.height, path.name)
            if templates:
                matcher = TemplateMatcher(TEMPLATE_DIR)
                match = matcher.match(result.frame, templates[0].name, threshold=0.5)
                if match:
                    self.app.logger.info("模板匹配链路正常：%s 相似度 %.2f", templates[0].name, match.score)
                else:
                    self.app.logger.info("截图与匹配链路正常；当前屏幕未命中模板 %s（属正常）", templates[0].name)
            self.app.toast("自检完成：截图与视觉链路正常，详情见日志", "success")
        except Exception as exc:
            self.app.logger.error("环境自检失败：%s", exc)
            self.app.toast(f"自检失败：{exc}", "error")
        finally:
            capture.close()

    def export_config(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self,
            title="导出配置",
            defaultextension=".json",
            initialfile=f"delta_ops_config_{datetime.now():%Y%m%d}.json",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        try:
            self.app.store.export_copy(self.app.data, Path(path))
            self.app.toast("配置已导出（不含密码）", "success")
        except OSError as exc:
            self.app.toast(f"导出失败：{exc}", "error")

    def import_config(self) -> None:
        if self.app.engine.is_running:
            self.app.toast("请先停止巡检，再导入配置", "warn")
            return
        path = filedialog.askopenfilename(parent=self, title="导入配置", filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            data = self.app.store.import_copy(Path(path))
        except Exception as exc:
            self.app.toast(f"配置读取失败：{exc}", "error")
            return
        if not ConfirmDialog(
            self,
            "导入配置",
            f"将替换当前的 {len(self.app.data.accounts)} 个账号和 {len(self.app.data.tasks)} 个任务方案，继续吗？",
            "导入",
            danger=False,
        ).show():
            return
        self.app.replace_data(data)
        self.reload()
        self.app.toast("配置已导入", "success")

    def reset_settings(self) -> None:
        if not ConfirmDialog(
            self,
            "恢复默认设置",
            "只重置运行设置，不会删除账号、任务方案或模板。继续吗？",
            "恢复",
            danger=False,
        ).show():
            return
        self.app.data.settings = AppSettings()
        self.app.save_data()
        self.reload()
        set_log_level(self.app.data.settings.log_level)
        self.app.apply_overlay_settings()
        self.app.toast("已恢复默认运行设置", "success")

    def on_show(self) -> None:
        self.reload()
