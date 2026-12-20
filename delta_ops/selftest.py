"""离线自检：不发送真实键鼠输入，验证配置、视觉匹配和动作参数链路。"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from . import VERSION


class Result:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def ok(self, name: str, detail: str = "") -> None:
        self.passed += 1
        print(f"  [PASS] {name}" + (f"  ({detail})" if detail else ""))

    def fail(self, name: str, detail: str) -> None:
        self.failed += 1
        print(f"  [FAIL] {name}  ({detail})")


def run_self_test() -> int:
    print(f"Better · 三角洲自动特勤处 · v{VERSION} 自检")
    print("=" * 62)
    result = Result()
    _test_storage(result)
    _test_item_db(result)
    if not _test_vision(result):
        print("\n视觉依赖缺失，请先运行：run.bat")
        print("或：pip install -r requirements.txt")
        return 2
    _test_templates(result)
    _test_controller(result)
    _test_windows(result)
    print("=" * 62)
    print(f"通过 {result.passed} 项，失败 {result.failed} 项")
    return 0 if result.failed == 0 else 1


def _test_storage(result: Result) -> None:
    from .models import Account
    from .storage import Store

    try:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / "data" / "config.json", root / "assets" / "templates")
            data = store.load()
            data.accounts.append(Account(name="自检账号"))
            assert data.accounts
            data.accounts[0].name = "自检账号"
            data.accounts[0].stats.runs = 7
            store.save(data)
            loaded = store.load()
            assert loaded.accounts[0].name == "自检账号"
            assert loaded.accounts[0].stats.runs == 7
            exported = root / "export.json"
            store.export_copy(loaded, exported)
            json.loads(exported.read_text(encoding="utf-8"))
        result.ok("配置读写与导出")
    except Exception as exc:
        result.fail("配置读写与导出", str(exc))


def _test_item_db(result: Result) -> None:
    """物品库自检：assets/data/delta_items.yaml 缺失必须显式失败。"""
    from .constants import ITEM_DB_PATH
    from .preflight import item_db_error

    error = item_db_error()
    if error:
        result.fail("物品库文件", error)
    else:
        result.ok("物品库文件", str(ITEM_DB_PATH))


def _test_vision(result: Result) -> bool:
    try:
        import cv2
        import numpy as np
    except Exception as exc:
        result.fail("视觉依赖", f"{exc}（需要 numpy / opencv-python / pillow）")
        return False

    from .vision import Region, TemplateMatcher, save_frame

    try:
        with tempfile.TemporaryDirectory() as temp:
            template_dir = Path(temp) / "templates"
            template_dir.mkdir()
            template = np.zeros((48, 120, 3), dtype=np.uint8)
            cv2.rectangle(template, (2, 2), (117, 45), (20, 180, 220), -1)
            cv2.putText(template, "DELTA", (15, 33), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (10, 20, 30), 2)
            template_path = template_dir / "button.png"
            save_frame(template, template_path)
            assert template_path.exists()

            frame = np.zeros((360, 640, 3), dtype=np.uint8)
            frame[120:168, 260:380] = template
            matcher = TemplateMatcher(template_dir)
            match = matcher.match(frame, "button.png", threshold=0.95)
            assert match is not None, "未命中合成模板"
            assert abs(match.center[0] - 320) <= 2 and abs(match.center[1] - 144) <= 2
            assert match.score > 0.98
        result.ok("屏幕帧模板匹配", f"score={match.score:.3f}, center={match.center}")
    except Exception as exc:
        result.fail("屏幕帧模板匹配", str(exc))
        return False

    try:
        from .vision import ScreenCapture

        capture = ScreenCapture()
        shot = capture.capture(Region(0, 0, 120, 80))
        capture.close()
        assert shot.frame.shape[0] == 80 and shot.frame.shape[1] == 120
        result.ok("屏幕截图后端", capture.backend)
    except Exception as exc:
        result.fail("屏幕截图后端", str(exc))
    return True


def _test_controller(result: Result) -> None:
    try:
        from .controller import Controller

        controller = Controller(dry_run=True, jitter_px=0)
        controller.press("f")
        controller.hotkey("ctrl,1")
        controller.click_at(10, 20)
        controller.move_to(30, 40)
        controller.drag(1, 2, 3, 4)
        controller.type_text("自检")
        assert controller.action_count >= 6
        result.ok("键鼠动作编排（演练模式）", f"{controller.action_count} 个动作")
    except Exception as exc:
        result.fail("键鼠动作编排（演练模式）", str(exc))


def _test_windows(result: Result) -> None:
    try:
        from .windows import list_windows, virtual_screen_rect

        windows = list_windows()
        _x, _y, w, h = virtual_screen_rect()
        assert w > 0 and h > 0
        result.ok("窗口枚举与屏幕尺寸", f"{len(windows)} 个可见窗口, {w}×{h}")
    except Exception as exc:
        result.fail("窗口枚举与屏幕尺寸", str(exc))


def _test_templates(result: Result) -> None:
    """模板注册表自检：缺失清单显式列出；必需模板缺失记失败，可选缺失只警告。"""
    from .constants import TEMPLATE_DIR
    from .template_registry import check_templates

    try:
        report = check_templates(TEMPLATE_DIR)
    except Exception as exc:
        result.fail("模板注册表自检", str(exc))
        return
    for line in report.summary_lines():
        print(f"  {line}")
    if report.missing_required:
        names = "、".join(item.spec.path for item in report.missing_required)
        result.fail("必需模板齐全", f"缺失：{names}")
    else:
        result.ok("必需模板齐全", f"共 {len(report.items)} 个识别对象")
    optional_missing = [item for item in report.missing if not item.spec.required]
    if optional_missing:
        names = "、".join(item.spec.path for item in optional_missing)
        print(f"  [WARN] 可选模板缺失（走 OCR 回退，较慢）：{names}")
