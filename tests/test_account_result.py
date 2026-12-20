"""AutoMAS 报告逐账号明细行测试。"""

from __future__ import annotations

import unittest

from delta_ops.headless import account_result_lines
from delta_ops.log_display import humanize


class AccountResultLinesTests(unittest.TestCase):
    def test_success_and_failure_style(self) -> None:
        lines = account_result_lines(
            [("账号123", "success", ""), ("账号23", "failed", "检测到验证码")]
        )
        self.assertEqual(
            lines,
            [
                "[BetterDF] ACCOUNT_RESULT 账号123 成功√",
                "[BetterDF] ACCOUNT_RESULT 账号23 失败×（检测到验证码）",
            ],
        )

    def test_not_run_and_stopped(self) -> None:
        lines = account_result_lines(
            [("账号1", "not_run", "未运行"), ("账号2", "stopped", "收到结束请求")]
        )
        self.assertIn("未运行－", lines[0])
        self.assertIn("已停止×（收到结束请求）", lines[1])

    def test_reason_single_line_truncated(self) -> None:
        lines = account_result_lines([("账号1", "failed", "a\nb" + "x" * 100)])
        self.assertNotIn("\n", lines[0])
        self.assertLess(len(lines[0]), 120)

    def test_humanize_strips_marker(self) -> None:
        self.assertEqual(
            humanize("[BetterDF] ACCOUNT_RESULT 账号123 成功√"), "账号123 成功√"
        )


if __name__ == "__main__":
    unittest.main()
