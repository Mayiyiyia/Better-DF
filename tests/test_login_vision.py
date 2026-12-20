"""登录共享视觉/预检测试：合成图，不启动游戏、不真实登录。

覆盖 2026-12-20 AutoMAS 实测根源：
- 动态亮背景（面板灰度 ~160、输入框 ~196）冲掉旧阈值 150；
- 失败截图 0 候选时 QQ 明文可见；
- 启动器异常错误码横幅未识别、白等 45 秒；
- assets/data/delta_items.yaml 打包漏文件。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

ROOT = Path(__file__).resolve().parent.parent


def _bright_frame():
    """1400x720 启动器合成图：亮面板 160 + 输入框 196 + 深色文字像素。"""
    frame = np.full((720, 1400, 3), 80, dtype=np.uint8)
    frame[:, 800:] = 160  # 右侧面板（动态亮背景）
    for y in (300, 380):  # QQ 框、密码框
        frame[y:y + 40, 900:1250] = 196
        frame[y + 12:y + 28, 920:1050] = 30  # 输入文字
    return frame


@unittest.skipIf(np is None, "numpy 未安装")
class InputBoxDetectionTests(unittest.TestCase):
    def test_bright_panel_multi_threshold(self) -> None:
        from delta_ops.login_vision import detect_input_boxes

        boxes = detect_input_boxes(_bright_frame())
        self.assertEqual(len(boxes), 2)
        self.assertLess(boxes[0][1], boxes[1][1])  # 上=QQ，下=密码
        for x, y, w, h in boxes:
            self.assertGreaterEqual(x, 1400 * 0.55)
            self.assertGreater(w, 200)

    def test_old_threshold_150_alone_fails_on_bright_panel(self) -> None:
        from delta_ops.login_vision import detect_input_boxes

        # 复现根源：只用 150 时面板与输入框合并成大轮廓被过滤。
        self.assertEqual(detect_input_boxes(_bright_frame(), thresholds=(150,)), [])

    def test_dark_panel_still_detected(self) -> None:
        from delta_ops.login_vision import detect_input_boxes

        frame = np.full((720, 1400, 3), 50, dtype=np.uint8)
        for y in (300, 380):
            frame[y:y + 40, 900:1250] = 210
        self.assertEqual(len(detect_input_boxes(frame)), 2)

    def test_empty_frame(self) -> None:
        from delta_ops.login_vision import detect_input_boxes

        self.assertEqual(detect_input_boxes(None), [])
        self.assertEqual(detect_input_boxes(np.zeros((0, 0, 3), dtype=np.uint8)), [])


@unittest.skipIf(np is None, "numpy 未安装")
class MaskTests(unittest.TestCase):
    def test_mask_unconditional_without_boxes(self) -> None:
        from delta_ops.login_vision import mask_login_credentials

        frame = np.full((720, 1400, 3), 200, dtype=np.uint8)
        masked = mask_login_credentials(frame, [])
        # QQ/密码相对区域涂黑，区域外保留，原帧不改。
        self.assertTrue((masked[300:430, 900:1250] == 0).all())
        self.assertTrue((masked[0:100, 0:400] == 200).all())
        self.assertTrue((frame == 200).all())

    def test_mask_detected_boxes_expanded(self) -> None:
        from delta_ops.login_vision import detect_input_boxes, mask_login_credentials

        frame = _bright_frame()
        masked = mask_login_credentials(frame, detect_input_boxes(frame))
        self.assertTrue((masked[300:340, 900:1250] == 0).all())
        self.assertTrue((masked[380:420, 900:1250] == 0).all())


class LoginErrorTests(unittest.TestCase):
    def test_error_code_banner(self) -> None:
        from delta_ops.login_vision import login_error_reason

        reason = login_error_reason(["异常错误码 7620279", "保存密码失败"])
        self.assertIsNotNone(reason)
        self.assertIn("7620279", reason)

    def test_login_failed_banner(self) -> None:
        from delta_ops.login_vision import login_error_reason

        self.assertIsNotNone(login_error_reason(["登录失败，请稍后重试"]))
        self.assertIsNotNone(login_error_reason(["账号或密码不正确"]))

    def test_normal_login_page_not_error(self) -> None:
        from delta_ops.login_vision import login_error_reason

        self.assertIsNone(
            login_error_reason(["密码登录", "请输入QQ号", "请输入密码", "登录"])
        )
        self.assertIsNone(login_error_reason([]))


class PreflightTests(unittest.TestCase):
    def test_missing_item_db(self) -> None:
        from delta_ops.preflight import item_db_error

        with tempfile.TemporaryDirectory() as temp:
            error = item_db_error(Path(temp) / "delta_items.yaml")
            self.assertIsNotNone(error)
            self.assertIn("delta_items.yaml", error)
            self.assertIn("登录前停止", error)

    def test_valid_item_db(self) -> None:
        from delta_ops.preflight import item_db_error

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "delta_items.yaml"
            path.write_text(
                "departments:\n  技术中心:\n    材料: [示例物品]\n",
                encoding="utf-8",
            )
            self.assertIsNone(item_db_error(path))

    def test_empty_item_db(self) -> None:
        from delta_ops.preflight import item_db_error

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "delta_items.yaml"
            path.write_text("", encoding="utf-8")
            self.assertIsNotNone(item_db_error(path))


class PackagingGuardTests(unittest.TestCase):
    """打包脚本防回归：robocopy 不得再按裸目录名排除 data。"""

    def test_bat_excludes_only_top_level_dirs(self) -> None:
        text = (ROOT / "build_test2.bat.txt").read_text(encoding="utf-8")
        self.assertNotIn("/XD data logs captures diagnostics", text)
        self.assertIn(r'/XD "%CD%\dist\BetterDF\data"', text)
        self.assertIn(r"assets\data\delta_items.yaml", text)

    def test_build_exe_verifies_item_db(self) -> None:
        text = (ROOT / "scripts" / "build_exe.py").read_text(encoding="utf-8")
        self.assertIn("delta_items.yaml", text)
        self.assertIn("打包产物缺失物品库", text)

    def test_run_start_count_not_hardcoded(self) -> None:
        text = (ROOT / "delta_ops" / "headless.py").read_text(encoding="utf-8")
        self.assertNotIn("count=0", text)
        self.assertIn("count=%d", text)


if __name__ == "__main__":
    unittest.main()
