"""日志格式、脱敏与分级测试（纯逻辑，Linux 可跑）。"""

from __future__ import annotations

import logging
import re
import tempfile
import unittest
from pathlib import Path

from delta_ops.logging_setup import (
    SUCCESS_LEVEL,
    mask_qq,
    sanitize_log_text,
    setup_logging,
)


class MaskTests(unittest.TestCase):
    def test_mask_qq(self) -> None:
        self.assertEqual(mask_qq("123456789"), "123****89")
        self.assertEqual(mask_qq("10001"), "100****01")
        self.assertEqual(mask_qq("1234"), "1234")

    def test_sanitize_masks_long_digits(self) -> None:
        text = sanitize_log_text("登录 QQ 123456789 坐标 (960,540)")
        self.assertNotIn("123456789", text)
        self.assertIn("123****89", text)
        self.assertIn("(960,540)", text)

    def test_sanitize_keeps_duration_seconds(self) -> None:
        # 剩余/耗时秒数不是 QQ，不打码；QQ 仍打码。
        text = sanitize_log_text("制药台 已开始制造，剩余 28795 秒，QQ 123456789")
        self.assertIn("剩余 28795 秒", text)
        self.assertIn("123****89", text)
        self.assertIn("（7200s）", sanitize_log_text("状态：crafting（7200s）"))
        self.assertIn("耗时 12345 秒", sanitize_log_text("耗时 12345 秒"))

    def test_sanitize_removes_password_values(self) -> None:
        text = sanitize_log_text("密码框 ink=0.0312 阈值 0.015")
        self.assertNotIn("0.0312", text)
        self.assertIn("ink=***", text)

    def test_sanitize_strips_protocol_marker_in_ordinary_log(self) -> None:
        text = sanitize_log_text("普通日志 [BetterDF] RUN_DONE ok=1 fail=0")
        self.assertNotIn("[BetterDF] RUN_DONE", text)

    def test_protocol_marker_kept_when_explicit(self) -> None:
        text = sanitize_log_text(
            "[BetterDF] RUN_START account=123456789 count=1",
            keep_protocol_marker=True,
        )
        self.assertIn("[BetterDF] RUN_START", text)
        self.assertNotIn("123456789", text)


class FormatTests(unittest.TestCase):
    def test_file_format_and_levels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            received: list[tuple[str, str]] = []
            logger = setup_logging(
                sink=lambda level, msg: received.append((level, msg)),
                log_dir=Path(tmp),
            )
            child = logging.getLogger("delta_ops.state_machine")
            child.debug("模板判定：login_button.png 命中 得分=0.970 阈值=0.78")
            child.info("登录 QQ 123456789")
            child.log(SUCCESS_LEVEL, "账号完成")
            logger.info("[BetterDF] RUN_START account=123****89 count=1")
            for handler in logger.handlers:
                handler.flush()
            lines = (Path(tmp) / "betterdf.log").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 4)
            # AutoMAS：前 19 字符为 %Y-%m-%d %H:%M:%S
            for line in lines:
                self.assertRegex(line[:19], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
                self.assertRegex(line[19:24], r"^,\d{3} ")
            self.assertIn("| DEBUG   | [state_machine] 模板判定", lines[0])
            self.assertIn("| INFO    | [state_machine] 登录 QQ 123****89", lines[1])
            self.assertIn("| SUCCESS |", lines[2])
            self.assertIn("[BetterDF] RUN_START", lines[3])
            # 界面回调只收 INFO 及以上（DEBUG 只进文件）
            levels = [level for level, _ in received]
            self.assertNotIn("DEBUG", levels)
            self.assertIn("SUCCESS", levels)


if __name__ == "__main__":
    unittest.main()
