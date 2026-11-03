"""自定义界面组件。"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from . import theme
from .theme import ACCENT, ACCENT_DARK, BG, BORDER, BORDER_SOFT, DANGER, INFO, MUTED, PANEL, PANEL_ALT, PANEL_HOVER, SUCCESS, TEXT, TEXT_SOFT, make_button

__all__ = [
    "ACCENT",
    "ACCENT_DARK",
    "BG",
    "BORDER",
    "BORDER_SOFT",
    "DANGER",
    "INFO",
    "MUTED",
    "PANEL",
    "PANEL_ALT",
    "PANEL_HOVER",
    "SUCCESS",
    "TEXT",
    "TEXT_SOFT",
    "make_button",
    "Card",
    "MetricCard",
    "StatusPill",
    "NavItem",
    "SectionHeader",
    "ScrollableFrame",
    "LogView",
    "Toast",
    "EmptyState",
    "FormRow",
    "CheckButton",
    "ToggleRow",
]


class Card(tk.Frame):
    def __init__(self, parent, bg: str = PANEL, border: str = BORDER_SOFT, padding: int = 0, **kwargs):
        super().__init__(
            parent,
            bg=bg,
            highlightbackground=border,
            highlightcolor=border,
            highlightthickness=1,
            bd=0,
            **kwargs,
        )
        self.body = tk.Frame(self, bg=bg)
        self.body.pack(fill="both", expand=True, padx=padding, pady=padding)
        self._bg = bg


class MetricCard(Card):
    def __init__(self, parent, title: str, value: str = "—", hint: str = "", accent: str = ACCENT, symbol: str = "◆"):
        super().__init__(parent, padding=0)
        self.accent = accent
        inner = tk.Frame(self.body, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=16, pady=12)

        top = tk.Frame(inner, bg=PANEL)
        top.pack(fill="x")
        self.icon = tk.Label(
            top,
            text=symbol,
            bg=theme.ACCENT_SOFT if accent == ACCENT else PANEL_ALT,
            fg=accent,
            font=theme.font(12, "bold"),
            width=2,
            pady=2,
        )
        self.icon.pack(side="left")
        tk.Label(top, text=title, bg=PANEL, fg=MUTED, font=theme.font(9)).pack(side="left", padx=(8, 0))

        self.value_label = tk.Label(inner, text=value, bg=PANEL, fg=TEXT, font=theme.font(20, "bold"), anchor="w")
        self.value_label.pack(fill="x", pady=(4, 0))
        self.hint_label = tk.Label(inner, text=hint, bg=PANEL, fg=MUTED, font=theme.font(8), anchor="w")
        self.hint_label.pack(fill="x")

        bar = tk.Frame(self, bg=accent, height=2)
        bar.pack(side="bottom", fill="x")

    def set(self, value: str, hint: str | None = None, color: str | None = None) -> None:
        size = 20 if len(value) <= 7 else (16 if len(value) <= 10 else 13)
        self.value_label.configure(text=value, fg=color or TEXT, font=theme.font(size, "bold"))
        if hint is not None:
            self.hint_label.configure(text=hint)


class StatusPill(tk.Canvas):
    def __init__(self, parent, text: str = "系统就绪", color: str = SUCCESS, bg: str = BG, width: int = 112, height: int = 28):
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self._text = text
        self._color = color
        self._width = width
        self._height = height
        self.bind("<Configure>", lambda _e: self.redraw())
        self.redraw()

    def set(self, text: str, color: str) -> None:
        self._text = text
        self._color = color
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        w = max(self._width, self.winfo_width())
        h = self._height
        theme.rounded_rect(self, 1, 1, w - 1, h - 2, radius=(h - 4) // 2, fill=PANEL_ALT, outline=BORDER_SOFT)
        self.create_oval(12, h // 2 - 3, 18, h // 2 + 3, fill=self._color, outline="")
        self.create_text(25, h // 2, text=self._text, fill=self._color, anchor="w", font=theme.font(9, "bold"))


class NavItem(tk.Frame):
    def __init__(self, parent, symbol: str, text: str, command: Callable[[], None], badge: str = ""):
        super().__init__(parent, bg=theme.BG_SOFT, cursor="hand2", height=46)
        self.command = command
        self.active = False
        self._hover = False

        self.bar = tk.Frame(self, bg=theme.BG_SOFT, width=3)
        self.bar.pack(side="left", fill="y")
        self.icon = tk.Label(self, text=symbol, bg=theme.BG_SOFT, fg=MUTED, font=theme.font(12), width=3)
        self.icon.pack(side="left", padx=(10, 0), pady=10)
        self.label = tk.Label(self, text=text, bg=theme.BG_SOFT, fg=TEXT_SOFT, font=theme.font(10), anchor="w")
        self.label.pack(side="left", fill="x", expand=True, padx=(2, 4), pady=10)
        self.badge = tk.Label(self, text=badge, bg=theme.BG_SOFT, fg=MUTED, font=theme.font(8))
        self.badge.pack(side="right", padx=12)

        for widget in (self, self.icon, self.label, self.badge):
            widget.bind("<Button-1>", lambda _e: self.command())
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def _on_enter(self, _event=None) -> None:
        self._hover = True
        self._paint()

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._paint()

    def set_active(self, active: bool) -> None:
        self.active = active
        self._paint()

    def set_badge(self, text: str) -> None:
        self.badge.configure(text=text)

    def _paint(self) -> None:
        if self.active:
            bg = PANEL
            fg = TEXT
            bar = ACCENT
        elif self._hover:
            bg = PANEL_ALT
            fg = TEXT
            bar = theme.BG_SOFT
        else:
            bg = theme.BG_SOFT
            fg = TEXT_SOFT
            bar = theme.BG_SOFT
        self.configure(bg=bg)
        self.bar.configure(bg=bar)
        for widget in (self.icon, self.label, self.badge):
            widget.configure(bg=bg)
        self.icon.configure(fg=ACCENT if self.active else MUTED)
        self.label.configure(fg=fg)
        self.badge.configure(fg=ACCENT_DARK if self.active else MUTED)


class SectionHeader(tk.Frame):
    def __init__(self, parent, title: str, subtitle: str = "", bg: str = PANEL, right_widget=None):
        super().__init__(parent, bg=bg)
        left = tk.Frame(self, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=title, bg=bg, fg=TEXT, font=theme.font(11, "bold"), anchor="w").pack(anchor="w")
        if subtitle:
            tk.Label(left, text=subtitle, bg=bg, fg=MUTED, font=theme.font(8), anchor="w").pack(anchor="w", pady=(2, 0))
        if right_widget is not None:
            right_widget.pack(side="right")


class ScrollableFrame(tk.Frame):
    def __init__(self, parent, bg: str = BG):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_inner_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self, _event=None) -> None:
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event=None) -> None:
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")


class LogView(tk.Frame):
    LEVEL_COLORS = {
        "DEBUG": "#94A3B8",
        "INFO": "#52657D",
        "WARNING": "#C57A16",
        "ERROR": "#D94B5C",
        "CRITICAL": "#C0263A",
    }

    def __init__(self, parent, height: int = 8, bg: str = PANEL, show_time: bool = True):
        super().__init__(parent, bg=bg)
        self.show_time = show_time
        self.text = tk.Text(
            self,
            bg=bg,
            fg=TEXT_SOFT,
            insertbackground=ACCENT,
            relief="flat",
            bd=0,
            highlightthickness=0,
            wrap="none",
            height=height,
            font=theme.mono(9),
            padx=10,
            pady=8,
            state="disabled",
            cursor="arrow",
        )
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for level, color in self.LEVEL_COLORS.items():
            self.text.tag_configure(level, foreground=color)
            self.text.tag_configure(level + "_TIME", foreground="#96A5B8")
        self.text.tag_configure("time", foreground="#96A5B8")
        self.text.tag_configure("msg", foreground=theme.TEXT_SOFT)
        self.text.tag_configure("level", foreground=theme.MUTED)

    def append(self, entry: dict) -> None:
        self.text.configure(state="normal")
        if self.show_time:
            self.text.insert("end", (entry.get("clock") or "") + "  ", ("time",))
        level = str(entry.get("level", "INFO")).upper()
        self.text.insert("end", f"{level:<7}", (level,))
        self.text.insert("end", " " + str(entry.get("message", "")) + "\n", ("msg",))
        # 控制内存占用
        if int(self.text.index("end-1c").split(".")[0]) > 1200:
            self.text.delete("1.0", "300.0")
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def export_text(self) -> str:
        return self.text.get("1.0", "end-1c")


class Toast:
    def __init__(self, parent: tk.Misc, text: str, kind: str = "info", duration: int = 3200):
        colors = {
            "info": (INFO, theme.INFO_SOFT),
            "success": (SUCCESS, theme.SUCCESS_SOFT),
            "error": (DANGER, theme.DANGER_SOFT),
            "warn": (ACCENT, theme.ACCENT_SOFT),
        }
        fg, bg = colors.get(kind, colors["info"])
        self.window = tk.Toplevel(parent)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg=fg)
        frame = tk.Frame(self.window, bg=bg)
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(frame, text="●", bg=bg, fg=fg, font=theme.font(9)).pack(side="left", padx=(14, 6), pady=12)
        tk.Label(
            frame,
            text=text,
            bg=bg,
            fg=TEXT,
            font=theme.font(9),
            wraplength=360,
            justify="left",
        ).pack(side="left", padx=(0, 16), pady=12)
        self.window.update_idletasks()
        try:
            root_x = parent.winfo_rootx()
            root_y = parent.winfo_rooty()
            root_w = parent.winfo_width()
            root_h = parent.winfo_height()
            w = self.window.winfo_width()
            h = self.window.winfo_height()
            self.window.geometry(f"+{root_x + root_w - w - 28}+{root_y + root_h - h - 32}")
        except tk.TclError:
            pass
        self.window.after(duration, self._close)

    def _close(self) -> None:
        try:
            self.window.destroy()
        except tk.TclError:
            pass


class EmptyState(tk.Frame):
    def __init__(self, parent, title: str, detail: str = "", symbol: str = "◇", bg: str = PANEL):
        super().__init__(parent, bg=bg)
        tk.Label(self, text=symbol, bg=bg, fg="#C9D6E7", font=theme.font(30)).pack(pady=(30, 6))
        tk.Label(self, text=title, bg=bg, fg=TEXT_SOFT, font=theme.font(10, "bold")).pack()
        if detail:
            tk.Label(self, text=detail, bg=bg, fg=MUTED, font=theme.font(8), wraplength=420, justify="center").pack(pady=(4, 30))


class FormRow(tk.Frame):
    def __init__(self, parent, label: str, hint: str = "", bg: str = PANEL):
        super().__init__(parent, bg=bg)
        top = tk.Frame(self, bg=bg)
        top.pack(fill="x", pady=(0, 4))
        tk.Label(top, text=label, bg=bg, fg=TEXT_SOFT, font=theme.font(9), anchor="w").pack(side="left")
        if hint:
            tk.Label(top, text=hint, bg=bg, fg=MUTED, font=theme.font(8), anchor="w").pack(side="right")


class CheckButton(tk.Frame):
    """自绘复选框，避免 clam 主题的选中符号在不同系统上显示成“×”。"""

    def __init__(self, parent, text: str = "", variable: tk.BooleanVar | None = None, bg: str = PANEL, fg: str = TEXT_SOFT, font_size: int = 9):
        super().__init__(parent, bg=bg, cursor="hand2")
        self.variable = variable or tk.BooleanVar(value=False)
        self._bg = bg
        self._fg = fg
        self._enabled = True
        self.box = tk.Canvas(self, width=18, height=18, bg=bg, highlightthickness=0, cursor="hand2")
        self.box.pack(side="left")
        self.label = tk.Label(self, text=text, bg=bg, fg=fg, font=theme.font(font_size), cursor="hand2")
        if text:
            self.label.pack(side="left", padx=(6, 0))
        for widget in (self, self.box, self.label):
            widget.bind("<Button-1>", self._toggle)
        self.variable.trace_add("write", lambda *_: self._paint())
        self._paint()

    def _toggle(self, _event=None) -> None:
        if self._enabled:
            self.variable.set(not bool(self.variable.get()))

    def _paint(self) -> None:
        try:
            self.box.delete("all")
            checked = bool(self.variable.get())
            fill = theme.ACCENT if checked else theme.BG_SOFT
            outline = theme.ACCENT if checked else theme.BORDER
            if not self._enabled:
                fill, outline = theme.PANEL_ALT, theme.BORDER
            self.box.create_rectangle(2, 2, 16, 16, fill=fill, outline=outline)
            if checked:
                self.box.create_line(5, 9, 8, 12, 14, 5, fill=theme.BG, width=2, capstyle="round")
        except tk.TclError:
            pass

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        cursor = "hand2" if enabled else "arrow"
        self.configure(cursor=cursor)
        self.box.configure(cursor=cursor)
        self.label.configure(cursor=cursor, fg=self._fg if enabled else theme.MUTED_DARK)
        self._paint()


class ToggleRow(tk.Frame):
    def __init__(self, parent, title: str, description: str, variable: tk.BooleanVar, bg: str = PANEL):
        super().__init__(parent, bg=bg)
        left = tk.Frame(self, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=title, bg=bg, fg=TEXT_SOFT, font=theme.font(10), anchor="w").pack(anchor="w")
        tk.Label(left, text=description, bg=bg, fg=MUTED, font=theme.font(8), anchor="w", wraplength=520, justify="left").pack(anchor="w", pady=(2, 0))
        CheckButton(self, variable=variable, bg=bg).pack(side="right", padx=(12, 0), pady=(3, 0))

