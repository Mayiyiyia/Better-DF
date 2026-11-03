"""模板库：导入、屏幕区域采集、预览和引用更新。"""

from __future__ import annotations

import shutil
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from ..constants import TEMPLATE_DIR
from ..utils import safe_filename
from ..vision import Region, ScreenCapture, save_frame
from ..windows import place_window, virtual_screen_rect
from . import theme
from .dialogs import ConfirmDialog, TextPromptDialog
from .theme import ACCENT, BG, DANGER, MUTED, PANEL, TEXT
from .widgets import Card, SectionHeader, make_button

try:
    from PIL import Image, ImageTk
except Exception:  # pragma: no cover
    Image = None
    ImageTk = None


class TemplatesPage(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self._names: list[str] = []
        self._selected: str | None = None
        self._photo = None
        self._preview_path: Path | None = None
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
        tk.Label(left, text="模板库", bg=BG, fg=TEXT, font=theme.font(19, "bold"), anchor="w").pack(anchor="w")
        tk.Label(
            left,
            text="模板匹配是视觉自动化的核心 · 建议只截取按钮/图标本体，避开动态背景",
            bg=BG,
            fg=MUTED,
            font=theme.font(9),
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))
        self.count_label = tk.Label(header, text="", bg=BG, fg=MUTED, font=theme.font(9))
        self.count_label.pack(side="right", pady=(12, 0))

        toolbar = tk.Frame(outer, bg=BG)
        toolbar.grid(row=1, column=0, sticky="ew", pady=(12, 12))
        make_button(toolbar, "⊕  截取屏幕区域", self.capture_template, "primary", font_size=9, padx=13, pady=7).pack(side="left")
        make_button(toolbar, "↑  导入图片", self.import_image, "secondary", font_size=9, padx=13, pady=7).pack(side="left", padx=(8, 0))
        make_button(toolbar, "打开模板文件夹", self.open_folder, "ghost", font_size=9, padx=12, pady=7).pack(side="left", padx=(8, 0))
        make_button(toolbar, "↻ 刷新", self.refresh, "ghost", font_size=9, padx=12, pady=7).pack(side="right")
        tk.Label(
            toolbar,
            text="截图时会自动隐藏操作台并冻结当前屏幕",
            bg=BG,
            fg=MUTED,
            font=theme.font(8),
        ).pack(side="right", padx=(0, 12))

        main = tk.Frame(outer, bg=BG)
        main.grid(row=2, column=0, sticky="nsew")
        main.grid_columnconfigure(0, weight=0, minsize=320)
        main.grid_columnconfigure(1, weight=1)
        main.grid_rowconfigure(0, weight=1)

        list_card = Card(main, padding=0)
        list_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        list_inner = tk.Frame(list_card.body, bg=PANEL)
        list_inner.pack(fill="both", expand=True, padx=12, pady=12)
        SectionHeader(list_inner, "模板文件", "PNG / JPG / BMP").pack(fill="x", pady=(0, 8))

        columns = ("name", "size")
        self.tree = ttk.Treeview(list_inner, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("name", text="文件名")
        self.tree.heading("size", text="尺寸")
        self.tree.column("name", width=205, anchor="w")
        self.tree.column("size", width=82, anchor="center", stretch=False)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._on_select())
        self.tree.bind("<Double-1>", lambda _e: self.rename_template())

        list_actions = tk.Frame(list_inner, bg=PANEL)
        list_actions.pack(fill="x", pady=(8, 0))
        make_button(list_actions, "重命名", self.rename_template, "ghost", font_size=8, padx=9, pady=5).pack(side="left")
        make_button(list_actions, "删除", self.delete_template, "danger", font_size=8, padx=9, pady=5).pack(side="right")

        preview_card = Card(main, padding=0)
        preview_card.grid(row=0, column=1, sticky="nsew")
        right = tk.Frame(preview_card.body, bg=PANEL)
        right.pack(fill="both", expand=True, padx=18, pady=14)
        header2 = tk.Frame(right, bg=PANEL)
        header2.pack(fill="x")
        self.title_label = tk.Label(header2, text="选择一个模板查看预览", bg=PANEL, fg=TEXT, font=theme.font(12, "bold"), anchor="w")
        self.title_label.pack(side="left")
        self.meta_label = tk.Label(header2, text="", bg=PANEL, fg=MUTED, font=theme.font(8))
        self.meta_label.pack(side="right")
        self.canvas = tk.Canvas(
            right,
            bg="#070B10",
            highlightthickness=1,
            highlightbackground=theme.BORDER_SOFT,
            bd=0,
            height=360,
        )
        self.canvas.pack(fill="both", expand=True, pady=(10, 10))
        self.canvas.bind("<Configure>", lambda _e: self._render_preview())

        tips = tk.Frame(right, bg=theme.BG_SOFT)
        tips.pack(fill="x")
        tk.Label(
            tips,
            text="采集建议",
            bg=theme.BG_SOFT,
            fg=ACCENT,
            font=theme.font(8, "bold"),
            anchor="w",
        ).pack(fill="x", padx=12, pady=(8, 2))
        tk.Label(
            tips,
            text="1. 截取界面中稳定、可重复出现的按钮或图标；2. 不要包含血条、计时器、动画等动态内容；3. 游戏分辨率或 UI 缩放改变后请重新截图；4. 模板越干净，匹配越稳定。",
            bg=theme.BG_SOFT,
            fg=MUTED,
            font=theme.font(8),
            wraplength=680,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 10))

        self.refresh()

    # ------------------------------------------------------------------ 数据
    def refresh(self) -> None:
        names = [p.name for p in self.app.store.list_templates()]
        selected = self._selected if self._selected in names else (names[0] if names else None)
        self._names = names
        for item in self.tree.get_children():
            self.tree.delete(item)
        for name in names:
            path = self.app.store.template_path(name)
            size = "—"
            if Image is not None:
                try:
                    with Image.open(path) as image:
                        size = f"{image.width}×{image.height}"
                except Exception:
                    size = "无效"
            self.tree.insert("", "end", iid=name, values=(name, size))
        self.count_label.configure(text=f"共 {len(names)} 个模板")
        self._selected = selected
        if selected and self.tree.exists(selected):
            self.tree.selection_set(selected)
            self.tree.see(selected)
            self._show_preview(selected)
        else:
            self._show_preview(None)

    def _on_select(self) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        self._selected = selection[0]
        self._show_preview(self._selected)

    def _show_preview(self, name: str | None) -> None:
        if not name:
            self._preview_path = None
            self.title_label.configure(text="选择一个模板查看预览")
            self.meta_label.configure(text="")
            self.canvas.delete("all")
            self.canvas.create_text(
                self.canvas.winfo_width() // 2 or 300,
                self.canvas.winfo_height() // 2 or 180,
                text="模板库为空\n点击「截取屏幕区域」或「导入图片」",
                fill="#4C5F70",
                font=theme.font(9),
                justify="center",
            )
            return
        path = self.app.store.template_path(name)
        self._preview_path = path
        self.title_label.configure(text=name)
        try:
            stat = path.stat()
            size = f"{stat.st_size / 1024:.1f} KB · {datetime.fromtimestamp(stat.st_mtime):%Y-%m-%d %H:%M}"
        except OSError:
            size = ""
        self.meta_label.configure(text=size)
        self._render_preview()

    def _render_preview(self) -> None:
        self.canvas.delete("all")
        if self._preview_path is None or Image is None or ImageTk is None:
            return
        try:
            image = Image.open(self._preview_path).convert("RGB")
            w = max(100, self.canvas.winfo_width() - 30)
            h = max(100, self.canvas.winfo_height() - 30)
            image.thumbnail((w, h), Image.Resampling.LANCZOS)
            self._photo = ImageTk.PhotoImage(image)
            self.canvas.create_image(
                self.canvas.winfo_width() // 2,
                self.canvas.winfo_height() // 2,
                image=self._photo,
                anchor="center",
            )
            self.canvas.create_text(
                12,
                self.canvas.winfo_height() - 12,
                text=f"原图 {image.width}×{image.height}",
                fill="#5F7284",
                font=theme.mono(8),
                anchor="sw",
            )
        except Exception as exc:
            self.canvas.create_text(
                self.canvas.winfo_width() // 2 or 300,
                self.canvas.winfo_height() // 2 or 180,
                text=f"无法加载预览\n{exc}",
                fill=DANGER,
                font=theme.font(8),
                justify="center",
            )

    # ------------------------------------------------------------------ 操作
    def capture_template(self) -> None:
        if self.app.engine.is_running:
            self.app.toast("请先停止巡检，再采集模板", "warn")
            return
        self.app.withdraw()
        self.after(260, self._open_overlay)

    def _open_overlay(self) -> None:
        try:
            TemplateCaptureOverlay(self.app, self._on_captured)
        except Exception as exc:
            self.app.deiconify()
            self.app.toast(f"无法打开截图层：{exc}", "error")

    def _on_captured(self, frame, region: Region) -> None:
        self.app.deiconify()
        self.app.lift()
        self.app.focus_force()
        if frame is None:
            return
        default = f"模板_{datetime.now():%m%d_%H%M%S}"
        name = TextPromptDialog(
            self,
            "保存模板",
            "模板文件名（将保存为 PNG）",
            default,
            "已截取画面，请为模板命名；建议使用容易识别的名称",
            480,
            270,
        ).show()
        if not name:
            return
        filename = safe_filename(name) + ".png"
        path = self.app.store.template_path(filename)
        index = 2
        while path.exists():
            path = self.app.store.template_path(f"{safe_filename(name)}_{index}.png")
            index += 1
        try:
            save_frame(frame, path)
        except Exception as exc:
            self.app.toast(f"保存模板失败：{exc}", "error")
            return
        self.app.matcher.clear_cache()
        self._selected = path.name
        self.refresh()
        self.app.toast(f"已保存模板：{path.name}", "success")

    def import_image(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="导入模板图片",
            filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp"), ("所有文件", "*.*")],
        )
        if not paths:
            return
        imported = 0
        for raw in paths:
            source = Path(raw)
            filename = safe_filename(source.stem) + source.suffix.lower()
            target = self.app.store.template_path(filename)
            index = 2
            while target.exists():
                target = self.app.store.template_path(f"{safe_filename(source.stem)}_{index}{source.suffix.lower()}")
                index += 1
            try:
                shutil.copy2(source, target)
                imported += 1
            except OSError as exc:
                self.app.toast(f"导入 {source.name} 失败：{exc}", "error")
        if imported:
            self.app.matcher.clear_cache()
            self.refresh()
            self.app.toast(f"已导入 {imported} 个模板", "success")

    def rename_template(self) -> None:
        if not self._selected:
            self.app.toast("请先选择一个模板", "warn")
            return
        old = self._selected
        new = TextPromptDialog(self, "重命名模板", "新的文件名", Path(old).stem, "引用此模板的任务会自动更新").show()
        if not new:
            return
        new_name = safe_filename(new) + Path(old).suffix
        if new_name == old:
            return
        source = self.app.store.template_path(old)
        target = self.app.store.template_path(new_name)
        if target.exists():
            self.app.toast("同名模板已存在", "warn")
            return
        try:
            source.rename(target)
        except OSError as exc:
            self.app.toast(f"重命名失败：{exc}", "error")
            return
        for task in self.app.data.tasks:
            for step in task.steps:
                if str(step.params.get("template", "")) == old:
                    step.params["template"] = new_name
        self.app.save_data()
        self.app.matcher.clear_cache()
        self._selected = new_name
        self.refresh()
        self.app.refresh_all()
        self.app.toast("模板已重命名", "success")

    def delete_template(self) -> None:
        if not self._selected:
            self.app.toast("请先选择一个模板", "warn")
            return
        name = self._selected
        used = []
        for task in self.app.data.tasks:
            for step in task.steps:
                if str(step.params.get("template", "")) == name:
                    used.append(f"{task.name} / {step.display_label()}")
        message = f"确定删除模板「{name}」吗？"
        if used:
            message += "\n\n以下步骤正在引用它，删除后将无法匹配：\n" + "\n".join(used[:5])
        if not ConfirmDialog(self, "删除模板", message).show():
            return
        try:
            self.app.store.template_path(name).unlink()
        except OSError as exc:
            self.app.toast(f"删除失败：{exc}", "error")
            return
        self.app.matcher.clear_cache()
        self._selected = None
        self.refresh()
        self.app.toast("模板已删除", "success")

    def open_folder(self) -> None:
        from ..utils import open_path

        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
        open_path(TEMPLATE_DIR)

    def on_show(self) -> None:
        self.refresh()


class TemplateCaptureOverlay:
    """全屏半透明框选层；截图前操作台已隐藏。"""

    def __init__(self, app, on_done):
        self.app = app
        self.on_done = on_done
        self.start = None
        self.rect_id = None
        self._done = False
        sx, sy, sw, sh = virtual_screen_rect()
        self.sx, self.sy = sx, sy
        self.window = tk.Toplevel(app.root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        try:
            self.window.attributes("-alpha", 0.28)
        except tk.TclError:
            pass
        self.window.geometry(f"{sw}x{sh}+0+0")
        self.window.update_idletasks()
        if sx != 0 or sy != 0:
            place_window(self.window.winfo_id(), sx, sy, sw, sh)
        self.window.configure(bg="#000000")
        self.canvas = tk.Canvas(self.window, bg="#000000", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self._draw_hint(sw, sh)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.window.bind("<Escape>", lambda _e: self._cancel())
        self.window.focus_force()
        self.window.grab_set()

    def _draw_hint(self, width: int, height: int) -> None:
        box_w, box_h = 560, 62
        x1 = width // 2 - box_w // 2
        y1 = 36
        theme.rounded_rect(self.canvas, x1, y1, x1 + box_w, y1 + box_h, 10, fill="#101820", outline=ACCENT)
        self.canvas.create_text(
            width // 2,
            y1 + 20,
            text="框选要识别的界面区域",
            fill=ACCENT,
            font=theme.font(12, "bold"),
        )
        self.canvas.create_text(
            width // 2,
            y1 + 43,
            text="拖动鼠标框选 · Esc 取消 · 松开后自动截图",
            fill="#D8E4F2",
            font=theme.font(9),
        )

    def _press(self, event) -> None:
        self.start = (event.x, event.y)
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(
            event.x, event.y, event.x + 1, event.y + 1, outline=ACCENT, width=2, dash=(5, 3)
        )

    def _drag(self, event) -> None:
        if not self.start or not self.rect_id:
            return
        x1, y1 = self.start
        self.canvas.coords(self.rect_id, x1, y1, event.x, event.y)
        self.canvas.itemconfigure(self.rect_id, outline=ACCENT)

    def _release(self, event) -> None:
        if self._done or not self.start:
            return
        x1, y1 = self.start
        x2, y2 = event.x, event.y
        left, right = sorted((x1, x2))
        top, bottom = sorted((y1, y2))
        if right - left < 8 or bottom - top < 8:
            self._cancel()
            return
        self._done = True
        self.window.grab_release()
        self.window.destroy()
        region = Region(self.sx + left, self.sy + top, right - left, bottom - top)
        # 等桌面恢复一帧后再截图
        self.app.after(180, lambda: self._grab(region))

    def _grab(self, region: Region) -> None:
        capture = ScreenCapture()
        frame = None
        try:
            frame = capture.capture(region).frame
        except Exception as exc:
            self.app.deiconify()
            self.app.toast(f"截图失败：{exc}", "error")
            return
        finally:
            capture.close()
        try:
            self.on_done(frame, region)
        except Exception as exc:
            self.app.deiconify()
            self.app.toast(f"截图处理失败：{exc}", "error")

    def _cancel(self) -> None:
        if self._done:
            return
        self._done = True
        try:
            self.window.grab_release()
            self.window.destroy()
        except tk.TclError:
            pass
        self.app.deiconify()
        self.app.lift()
        self.app.focus_force()
