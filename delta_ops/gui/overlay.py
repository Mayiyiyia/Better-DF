"""置顶半透明运行日志悬浮窗。

默认开启鼠标穿透，并从屏幕截图中排除，避免遮挡游戏或干扰模板匹配。
"""

from __future__ import annotations

import threading
import time
import tkinter as tk
from collections import deque

from ..windows import hide_window, set_click_through, show_window_no_activate
from . import theme
from .theme import ACCENT, DANGER, INFO

OVERLAY_BG = "#121A24"
OVERLAY_CARD = "#182330"
OVERLAY_BORDER = "#2B3B4E"
OVERLAY_TEXT = "#EDF4FC"
OVERLAY_MUTED = "#8EA0B5"
OVERLAY_TIME = "#6F8298"

STATE_META = {
    "idle": ("待命", OVERLAY_MUTED),
    "running": ("运行中", ACCENT),
    "paused": ("已暂停", INFO),
    "stopping": ("停止中", DANGER),
}


class RunOverlay:
    def __init__(self, app):
        self.app = app
        self.settings = app.data.settings
        self.window = tk.Toplevel(app.root)
        self.window.overrideredirect(True)
        self.window.configure(bg=OVERLAY_BORDER)
        self.window.withdraw()
        try:
            self.window.attributes("-topmost", True)
            self.window.attributes("-alpha", self.settings.overlay_opacity / 100)
            self.window.attributes("-toolwindow", True)
        except tk.TclError:
            pass
        self._w = 478
        self._h = 348
        self._drag = None
        self.hwnd = 0
        self.shown = False
        self.capture_guard = OverlayCaptureGuard(self)
        self.logs: deque[dict] = deque(maxlen=120)
        self._state = "idle"
        self._clickthrough_applied = None
        self._build()
        self._place()

    # ------------------------------------------------------------------ 布局
    def _build(self) -> None:
        shell = tk.Frame(self.window, bg=OVERLAY_BG, highlightthickness=1, highlightbackground=OVERLAY_BORDER)
        shell.pack(fill="both", expand=True)

        header = tk.Frame(shell, bg=OVERLAY_CARD, height=42, cursor="fleur")
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="✦", bg=OVERLAY_CARD, fg=ACCENT, font=theme.font(11, "bold")).pack(side="left", padx=(14, 6))
        tk.Label(header, text="BetterDF", bg=OVERLAY_CARD, fg=OVERLAY_TEXT, font=theme.font(9, "bold")).pack(side="left")
        tk.Label(header, text="  运行监控", bg=OVERLAY_CARD, fg=OVERLAY_MUTED, font=theme.font(8)).pack(side="left")
        self.status_label = tk.Label(header, text="● 运行中", bg=OVERLAY_CARD, fg=ACCENT, font=theme.font(8, "bold"))
        self.status_label.pack(side="right", padx=(6, 2))
        self.hide_btn = tk.Label(header, text="—", bg=OVERLAY_CARD, fg=OVERLAY_MUTED, font=theme.font(10), cursor="hand2", padx=8)
        self.hide_btn.pack(side="right")
        self.hide_btn.bind("<Button-1>", lambda _e: self.hide())
        for widget in (header,):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._end_drag)
        for child in header.winfo_children():
            if child not in (self.hide_btn, self.status_label):
                child.bind("<ButtonPress-1>", self._start_drag)
                child.bind("<B1-Motion>", self._on_drag)
                child.bind("<ButtonRelease-1>", self._end_drag)

        body = tk.Frame(shell, bg=OVERLAY_BG)
        body.pack(fill="both", expand=True, padx=14, pady=(11, 10))

        top = tk.Frame(body, bg=OVERLAY_BG)
        top.pack(fill="x")
        left = tk.Frame(top, bg=OVERLAY_BG)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="当前账号", bg=OVERLAY_BG, fg=OVERLAY_MUTED, font=theme.font(7), anchor="w").pack(anchor="w")
        self.account_label = tk.Label(left, text="等待开始", bg=OVERLAY_BG, fg=OVERLAY_TEXT, font=theme.font(12, "bold"), anchor="w")
        self.account_label.pack(anchor="w", pady=(1, 0))
        right = tk.Frame(top, bg=OVERLAY_BG)
        right.pack(side="right")
        self.elapsed_label = tk.Label(right, text="00:00", bg=OVERLAY_BG, fg=ACCENT, font=theme.mono(16, "bold"), anchor="e")
        self.elapsed_label.pack(anchor="e")
        tk.Label(right, text="本次运行", bg=OVERLAY_BG, fg=OVERLAY_MUTED, font=theme.font(7), anchor="e").pack(anchor="e")

        self.task_label = tk.Label(
            body,
            text="任务：—",
            bg=OVERLAY_BG,
            fg=OVERLAY_MUTED,
            font=theme.font(8),
            anchor="w",
        )
        self.task_label.pack(fill="x", pady=(6, 0))
        self.meta_label = tk.Label(
            body,
            text="动作 0  ·  命中 0",
            bg=OVERLAY_BG,
            fg=OVERLAY_MUTED,
            font=theme.mono(8),
            anchor="w",
        )
        self.meta_label.pack(fill="x", pady=(3, 7))

        tk.Frame(body, bg=OVERLAY_BORDER, height=1).pack(fill="x")
        log_frame = tk.Frame(body, bg=OVERLAY_BG)
        log_frame.pack(fill="both", expand=True, pady=(7, 0))
        self.log_text = tk.Text(
            log_frame,
            bg=OVERLAY_BG,
            fg="#C7D5E5",
            relief="flat",
            bd=0,
            highlightthickness=0,
            height=7,
            wrap="none",
            font=theme.mono(8),
            padx=0,
            pady=0,
            state="disabled",
            cursor="arrow",
        )
        self.log_text.pack(fill="both", expand=True)
        self.log_text.tag_configure("time", foreground=OVERLAY_TIME)
        self.log_text.tag_configure("INFO", foreground="#B9C9DB")
        self.log_text.tag_configure("WARNING", foreground="#F1BF64")
        self.log_text.tag_configure("ERROR", foreground="#FF8491")
        self.log_text.tag_configure("DEBUG", foreground="#7E91A6")

        footer = tk.Frame(shell, bg=OVERLAY_CARD, height=26)
        footer.pack(fill="x")
        footer.pack_propagate(False)
        self.mode_label = tk.Label(
            footer,
            text="穿透 · 截图隐藏 · 仅模拟键鼠",
            bg=OVERLAY_CARD,
            fg=OVERLAY_MUTED,
            font=theme.font(7),
        )
        self.mode_label.pack(side="left", padx=12)
        tk.Label(
            footer,
            text="F10 暂停   F12 停止",
            bg=OVERLAY_CARD,
            fg=OVERLAY_MUTED,
            font=theme.mono(7),
        ).pack(side="right", padx=12)

    # ------------------------------------------------------------------ 位置
    def _place(self) -> None:
        s = self.app.data.settings
        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        x = s.overlay_x if s.overlay_x >= 0 else screen_w - self._w - 26
        y = s.overlay_y if s.overlay_y >= 0 else 92
        x = max(-self._w + 120, min(x, screen_w - 120))
        y = max(0, min(y, screen_h - 80))
        self.window.geometry(f"{self._w}x{self._h}+{x}+{y}")

    def _start_drag(self, event) -> None:
        if self.app.data.settings.overlay_clickthrough:
            return
        self._drag = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

    def _on_drag(self, event) -> None:
        if not self._drag or self.app.data.settings.overlay_clickthrough:
            return
        x = event.x_root - self._drag[0]
        y = event.y_root - self._drag[1]
        self.window.geometry(f"+{x}+{y}")

    def _end_drag(self, _event=None) -> None:
        if not self._drag:
            return
        self._drag = None
        try:
            self.app.data.settings.overlay_x = self.window.winfo_x()
            self.app.data.settings.overlay_y = self.window.winfo_y()
            self.app.save_data()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ 设置
    def apply_settings(self) -> None:
        s = self.app.data.settings
        try:
            self.window.attributes("-alpha", max(0.55, min(1.0, s.overlay_opacity / 100)))
        except tk.TclError:
            pass
        if not s.overlay_enabled:
            self.hide()
        else:
            self._place()
        if self.window.winfo_viewable():
            self._apply_native()
        self.mode_label.configure(
            text="穿透 · 截图隐藏 · 仅模拟键鼠" if s.overlay_clickthrough else "可拖动 · 截图隐藏 · 仅模拟键鼠"
        )

    def _apply_native(self) -> None:
        try:
            self.hwnd = self.window.winfo_id()
            set_click_through(self.hwnd, bool(self.app.data.settings.overlay_clickthrough))
            self._clickthrough_applied = bool(self.app.data.settings.overlay_clickthrough)
        except Exception:
            pass

    # ------------------------------------------------------------------ 显示
    def show(self, force: bool = False) -> None:
        if not force and not self.app.data.settings.overlay_enabled:
            return
        self._place()
        self.window.deiconify()
        self.window.lift()
        try:
            self.window.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.window.update_idletasks()
        self.shown = True
        self.hwnd = self.window.winfo_id()
        self._apply_native()
        self.window.after(80, self._apply_native)
        self.window.after(180, self._apply_native)

    def hide(self) -> None:
        self.shown = False
        try:
            self.window.withdraw()
        except tk.TclError:
            pass

    def toggle(self) -> None:
        if self.window.winfo_viewable():
            self.hide()
        else:
            self.show(force=True)

    @property
    def visible(self) -> bool:
        try:
            return bool(self.window.winfo_viewable())
        except tk.TclError:
            return False

    # ------------------------------------------------------------------ 数据
    def set_state(self, state: str) -> None:
        self._state = state
        text, color = STATE_META.get(state, STATE_META["idle"])
        try:
            self.status_label.configure(text=f"● {text}", fg=color)
        except tk.TclError:
            return

    def set_context(self, account: str, task: str) -> None:
        try:
            self.account_label.configure(text=account or "等待开始")
            self.task_label.configure(text=f"任务：{task or '—'}")
        except tk.TclError:
            pass

    def update_stats(self, elapsed: float, actions: int, matches: int, done: int, failed: int) -> None:
        seconds = max(0, int(elapsed))
        hours, rem = divmod(seconds, 3600)
        minutes, sec = divmod(rem, 60)
        text = f"{hours:02d}:{minutes:02d}:{sec:02d}" if hours else f"{minutes:02d}:{sec:02d}"
        try:
            self.elapsed_label.configure(text=text)
            self.meta_label.configure(text=f"动作 {actions}  ·  命中 {matches}  ·  完成 {done} / 失败 {failed}")
        except tk.TclError:
            pass

    def append_log(self, entry: dict) -> None:
        self.logs.append(entry)
        try:
            self.log_text.configure(state="normal")
            level = str(entry.get("level", "INFO")).upper()
            self.log_text.insert("end", (entry.get("clock") or "") + " ", ("time",))
            self.log_text.insert("end", str(entry.get("message", ""))[:90] + "\n", (level,))
            lines = int(self.log_text.index("end-1c").split(".")[0])
            if lines > 80:
                self.log_text.delete("1.0", "30.0")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        except tk.TclError:
            pass

    def render_recent(self) -> None:
        try:
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            for entry in list(self.logs)[-7:]:
                level = str(entry.get("level", "INFO")).upper()
                self.log_text.insert("end", (entry.get("clock") or "") + " ", ("time",))
                self.log_text.insert("end", str(entry.get("message", ""))[:90] + "\n", (level,))
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        except tk.TclError:
            pass

    def clear_logs(self) -> None:
        self.logs.clear()
        try:
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.configure(state="disabled")
        except tk.TclError:
            pass

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except tk.TclError:
            pass


class OverlayCaptureGuard:
    """引擎截图前临时从屏幕上移除悬浮窗，避免遮挡模板区域。

    直接在 Win32 层隐藏/显示窗口，不经过 Tk 主线程，适合后台采集线程调用。
    """

    def __init__(self, overlay: RunOverlay):
        self.overlay = overlay
        self._lock = threading.Lock()
        self._hidden = False

    def hide(self) -> None:
        with self._lock:
            if self._hidden or not self.overlay.shown or not self.overlay.hwnd:
                return
            self._hidden = True
            hide_window(self.overlay.hwnd)
            # 给 DWM 一帧时间，确保截图取到游戏而不是悬浮窗
            time.sleep(0.018)

    def show(self) -> None:
        with self._lock:
            if not self._hidden:
                return
            self._hidden = False
            if self.overlay.shown and self.overlay.hwnd:
                show_window_no_activate(self.overlay.hwnd)

