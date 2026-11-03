"""开发用界面截图脚本（不会发送键鼠输入）。

用法：python scripts/ui_snapshot.py overview accounts tasks templates logs settings
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from delta_ops.windows import enable_dpi_awareness  # noqa: E402

enable_dpi_awareness()

from PIL import ImageGrab  # noqa: E402

from delta_ops.gui.app import create_app  # noqa: E402


def _find_scroll(widget):
    for child in widget.winfo_children():
        if child.__class__.__name__ == "ScrollableFrame":
            return child
        found = _find_scroll(child)
        if found is not None:
            return found
    return None


def main() -> int:
    pages = sys.argv[1:] or ["overview"]
    out_dir = ROOT / "docs"
    out_dir.mkdir(exist_ok=True)
    app = create_app()
    app.root.update()
    try:
        app.root.attributes("-topmost", True)
    except Exception:
        pass
    app.root.deiconify()
    app.root.lift()
    app.root.focus_force()
    for _ in range(48):
        app.root.update()
        time.sleep(0.1)
    app.root.update()
    for page in pages:
        app.show_page(page)
        if page == "settings":
            scroll = _find_scroll(app.pages["settings"])
            if scroll is not None:
                scroll.canvas.yview_moveto(0.40)
        app.root.update()
        time.sleep(0.4)
        app.root.update()
        x = app.root.winfo_rootx()
        y = app.root.winfo_rooty()
        w = app.root.winfo_width()
        h = app.root.winfo_height()
        image = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
        path = out_dir / f"ui_{page}.png"
        image.save(path)
        print(f"{page}: {path} ({w}x{h}) at {x},{y}")
    app.root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
