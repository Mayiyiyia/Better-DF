"""浅色/深色主题与 ttk 样式。

主题在进程启动时解析：DELTA_OPS_THEME=light|dark|system。
Tk 控件在导入时读取颜色，所以切换主题后需要重启软件。
"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk


def system_is_dark() -> bool:
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        try:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
        finally:
            key.Close()
    except Exception:
        return False


def resolve_mode() -> str:
    mode = (os.environ.get("DELTA_OPS_THEME") or "system").strip().lower()
    if mode == "system":
        return "dark" if system_is_dark() else "light"
    return "dark" if mode == "dark" else "light"


MODE = resolve_mode()

# 浅色
BG = "#F3F7FC"
BG_SOFT = "#EBF2FB"
PANEL = "#FFFFFF"
PANEL_ALT = "#F6F9FE"
PANEL_HOVER = "#EEF5FF"
ELEVATED = "#E4EFFB"
BORDER = "#D8E4F2"
BORDER_SOFT = "#E8EFF8"
TEXT = "#25344A"
TEXT_SOFT = "#52657D"
MUTED = "#8494A9"
MUTED_DARK = "#A8B5C6"
ACCENT = "#F38CB4"
ACCENT_DARK = "#D96992"
ACCENT_SOFT = "#FFF0F6"
SUCCESS = "#2BB984"
SUCCESS_SOFT = "#E8F8F1"
DANGER = "#E35D6E"
DANGER_SOFT = "#FDEBEE"
INFO = "#5B9CF6"
INFO_SOFT = "#EAF2FF"
PURPLE = "#9587F4"
CYAN = "#5FC5E6"

if MODE == "dark":
    BG = "#0E1625"
    BG_SOFT = "#121D2E"
    PANEL = "#172237"
    PANEL_ALT = "#1C2A42"
    PANEL_HOVER = "#233451"
    ELEVATED = "#20304A"
    BORDER = "#2A3B57"
    BORDER_SOFT = "#22334C"
    TEXT = "#EAF2FC"
    TEXT_SOFT = "#B9C8DB"
    MUTED = "#8799B0"
    MUTED_DARK = "#667A94"
    ACCENT = "#F38CB4"
    ACCENT_DARK = "#FF9EC3"
    ACCENT_SOFT = "#3A2232"
    SUCCESS = "#3CD6A1"
    SUCCESS_SOFT = "#12362B"
    DANGER = "#FF7A8A"
    DANGER_SOFT = "#3A1A22"
    INFO = "#7DB2FF"
    INFO_SOFT = "#142A47"
    PURPLE = "#B0A4FF"
    CYAN = "#6FD3F2"

FONT_FAMILY = "Microsoft YaHei UI"
MONO_FAMILY = "Cascadia Mono"


def font(size: int = 10, weight: str = "normal", family: str | None = None) -> tuple:
    return (family or FONT_FAMILY, size, weight)


def mono(size: int = 9, weight: str = "normal") -> tuple:
    return (MONO_FAMILY, size, weight)


def setup_styles(root: tk.Tk) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.option_add("*Font", font(10))
    root.option_add("*TCombobox*Listbox.background", PANEL_ALT)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
    root.option_add("*TCombobox*Listbox.font", font(10))

    style.configure(".", background=BG, foreground=TEXT, font=font(10), borderwidth=0)
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED)
    style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
    style.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
    style.configure("PanelSoft.TLabel", background=PANEL, foreground=TEXT_SOFT)
    style.configure("Accent.TLabel", background=PANEL, foreground=ACCENT)

    style.configure(
        "TEntry",
        fieldbackground=PANEL,
        foreground=TEXT,
        insertcolor=ACCENT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(8, 6),
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", ACCENT)],
        fieldbackground=[("readonly", PANEL_ALT)],
        foreground=[("disabled", MUTED)],
    )
    style.configure(
        "TCombobox",
        fieldbackground=PANEL,
        background=PANEL,
        foreground=TEXT,
        arrowcolor=TEXT_SOFT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(8, 5),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", PANEL)],
        foreground=[("readonly", TEXT)],
        bordercolor=[("focus", ACCENT)],
        selectbackground=[("readonly", PANEL)],
        selectforeground=[("readonly", TEXT)],
    )
    style.configure(
        "TSpinbox",
        fieldbackground=PANEL,
        foreground=TEXT,
        arrowcolor=TEXT_SOFT,
        bordercolor=BORDER,
        padding=(8, 5),
    )
    style.configure(
        "TCheckbutton",
        background=PANEL,
        foreground=TEXT_SOFT,
        indicatorbackground=BG_SOFT,
        indicatorforeground=ACCENT,
        bordercolor=BORDER,
        focuscolor=PANEL,
        padding=(0, 3),
    )
    style.map(
        "TCheckbutton",
        background=[("active", PANEL)],
        foreground=[("active", TEXT)],
        indicatorbackground=[("selected", ACCENT)],
        indicatorforeground=[("selected", BG)],
    )
    style.configure(
        "TRadiobutton",
        background=PANEL,
        foreground=TEXT_SOFT,
        indicatorbackground=BG_SOFT,
        indicatorforeground=ACCENT,
        focuscolor=PANEL,
    )
    style.map("TRadiobutton", background=[("active", PANEL)], foreground=[("active", TEXT)])

    style.configure(
        "Treeview",
        background=PANEL,
        fieldbackground=PANEL,
        foreground=TEXT_SOFT,
        bordercolor=BORDER_SOFT,
        borderwidth=0,
        rowheight=36,
        font=font(10),
    )
    style.map(
        "Treeview",
        background=[("selected", ELEVATED)],
        foreground=[("selected", TEXT)],
    )
    style.configure(
        "Treeview.Heading",
        background=BG_SOFT,
        foreground=MUTED,
        relief="flat",
        font=font(9, "bold"),
        padding=(8, 8),
        bordercolor=BORDER_SOFT,
    )
    style.map("Treeview.Heading", background=[("active", PANEL_ALT)], foreground=[("active", TEXT)])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.configure("Treeview", selectbackground=ELEVATED, selectforeground=TEXT)

    style.configure(
        "TScrollbar",
        background=PANEL_ALT,
        troughcolor=BG_SOFT,
        bordercolor=BG_SOFT,
        arrowcolor=MUTED,
        gripcount=0,
        width=10,
    )
    style.map("TScrollbar", background=[("active", BORDER)])
    style.configure(
        "Vertical.TScrollbar",
        background=PANEL_ALT,
        troughcolor=BG_SOFT,
        bordercolor=BG_SOFT,
        arrowcolor=MUTED,
        width=10,
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=PANEL_ALT,
        troughcolor=BG_SOFT,
        bordercolor=BG_SOFT,
        arrowcolor=MUTED,
    )
    style.configure(
        "TProgressbar",
        background=ACCENT,
        troughcolor=BG_SOFT,
        bordercolor=BG_SOFT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        thickness=8,
    )
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(16, 8))
    style.map("TNotebook.Tab", background=[("selected", PANEL_ALT)], foreground=[("selected", TEXT)])

    style.configure("TSeparator", background=BORDER_SOFT)
    style.configure(
        "TScale",
        background=PANEL,
        troughcolor=BG_SOFT,
        bordercolor=BORDER,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
    )
    return style


class SoftButton(tk.Canvas):
    """圆角浅色按钮，接近助手类应用的胶囊按钮视觉。"""

    VARIANTS = {
        "primary": (ACCENT, "#FFFFFF", ACCENT_DARK, "#FFFFFF", ACCENT, ACCENT_DARK),
        "secondary": (PANEL_ALT, TEXT, ELEVATED, TEXT, BORDER_SOFT, BORDER),
        "ghost": (PANEL, TEXT_SOFT, PANEL_HOVER, ACCENT_DARK, BORDER_SOFT, "#F3D3DF"),
        "danger": (DANGER_SOFT, DANGER, "#F8DCE0", DANGER, "#F4D2D7", "#F0BFC6"),
        "success": (SUCCESS_SOFT, SUCCESS, "#D9F3E8", SUCCESS, "#CDEFE0", "#BCE7D6"),
        "info": (INFO_SOFT, INFO, "#DCEAFF", INFO, "#D3E6FF", "#C4DCFF"),
    }

    def __init__(
        self,
        parent,
        text: str,
        command,
        kind: str = "secondary",
        font_size: int = 10,
        padx: int = 16,
        pady: int = 8,
        width: int | None = None,
    ):
        self._command = command
        self._text = text
        self._kind = kind if kind in self.VARIANTS else "secondary"
        self._state = "normal"
        self._hover = False
        self._font = tkfont.Font(family=FONT_FAMILY, size=font_size, weight="bold")
        text_width = self._font.measure(text)
        text_height = self._font.metrics("linespace")
        self._bw = max(text_width + padx * 2, (width * 9) if width else 0, 44)
        self._bh = max(text_height + pady * 2, 26)
        try:
            parent_bg = parent.cget("bg")
        except tk.TclError:
            parent_bg = PANEL
        super().__init__(
            parent,
            width=self._bw,
            height=self._bh,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._draw()

    def _on_enter(self, _event=None) -> None:
        if self._state == "normal":
            self._hover = True
            self._draw()

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _on_click(self, _event=None) -> None:
        if self._state == "normal" and self._command is not None:
            self._command()

    def _draw(self) -> None:
        self.delete("all")
        if self._state == "disabled":
            fill, text_color, outline = "#EEF3FA", "#8798AC", "#E1E9F3"
            self.configure(cursor="arrow")
        else:
            base, normal_text, hover, hover_text, outline, hover_outline = self.VARIANTS[self._kind]
            if self._hover:
                fill, text_color, outline = hover, hover_text, hover_outline
            else:
                fill, text_color, outline = base, normal_text, outline
            self.configure(cursor="hand2")
        rounded_rect(self, 1, 1, self._bw - 1, self._bh - 1, (self._bh - 2) // 2, fill=fill, outline=outline)
        self.create_text(
            self._bw // 2,
            self._bh // 2,
            text=self._text,
            fill=text_color,
            font=self._font,
            anchor="center",
        )

    def configure(self, cnf=None, **kw):
        state = kw.pop("state", None)
        text = kw.pop("text", None)
        command = kw.pop("command", None)
        if cnf is not None:
            if isinstance(cnf, dict):
                kw.update(cnf)
            else:
                super().configure(cnf)
        if state is not None:
            self._state = str(state)
        if text is not None:
            self._text = str(text)
        if command is not None:
            self._command = command
        if kw:
            super().configure(**kw)
        if state is not None or text is not None:
            self._draw()
        return self

    config = configure

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        return super().cget(key)

    def invoke(self):
        if self._state == "normal" and self._command is not None:
            self._command()


def make_button(
    parent,
    text: str,
    command,
    kind: str = "secondary",
    width: int | None = None,
    font_size: int = 10,
    padx: int = 16,
    pady: int = 8,
) -> SoftButton:
    return SoftButton(parent, text, command, kind, font_size, padx, pady, width)


def rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, radius: int = 8, **kwargs):
    points = [
        x1 + radius,
        y1,
        x2 - radius,
        y1,
        x2,
        y1,
        x2,
        y1 + radius,
        x2,
        y2 - radius,
        x2,
        y2,
        x2 - radius,
        y2,
        x1 + radius,
        y2,
        x1,
        y2,
        x1,
        y2 - radius,
        x1,
        y1 + radius,
        x1,
        y1,
    ]
    return canvas.create_polygon(points, smooth=True, splinesteps=24, **kwargs)
