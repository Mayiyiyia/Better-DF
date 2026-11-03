"""开发用：截取对话框，检查布局。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from delta_ops.windows import enable_dpi_awareness  # noqa: E402

enable_dpi_awareness()

from PIL import ImageGrab  # noqa: E402

from delta_ops.gui.app import create_app  # noqa: E402
from delta_ops.gui.dialogs import AccountDialog, StepDialog  # noqa: E402
from delta_ops.models import TaskStep  # noqa: E402


def grab(widget, name: str) -> None:
    widget.update_idletasks()
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    w, h = widget.winfo_width(), widget.winfo_height()
    image = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    path = ROOT / "docs" / f"dialog_{name}.png"
    image.save(path)
    print(f"{name}: {path} ({w}x{h}) at {x},{y}")


def main() -> int:
    (ROOT / "docs").mkdir(exist_ok=True)
    app = create_app()
    app.root.update()
    app.root.attributes("-topmost", True)
    app.root.update()
    page = app.pages["accounts"]

    dialog = AccountDialog(page, app.store, app.data.tasks, app.data.accounts[0])
    dialog.after(1200, lambda: grab(dialog, "account"))
    dialog.after(1700, lambda: dialog.close(None))
    dialog.show()

    step = TaskStep(
        action="template_click",
        label="识别并点击「进入特勤处」",
        params={
            "template": "进入特勤处.png",
            "threshold": 0.86,
            "timeout": 10.0,
            "button": "left",
            "offset_x": 0,
            "offset_y": 0,
            "required": True,
        },
    )
    dialog2 = StepDialog(page, app.store, step)
    dialog2.after(1200, lambda: grab(dialog2, "step"))
    dialog2.after(1700, lambda: dialog2.close(None))
    dialog2.show()
    app.root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
