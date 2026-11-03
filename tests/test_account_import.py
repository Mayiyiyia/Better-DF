"""批量导入 QQ 文本解析测试。"""

from __future__ import annotations

import unittest

from delta_ops.account_import import parse_bulk_accounts


class AccountImportTests(unittest.TestCase):
    def test_name_and_qq(self) -> None:
        result = parse_bulk_accounts("账号 01,123456789\n账号 02,987654321")
        self.assertEqual([(a.name, a.qq) for a in result.accounts], [("账号 01", "123456789"), ("账号 02", "987654321")])
        self.assertEqual(result.errors, [])

    def test_only_qq_gets_default_name(self) -> None:
        result = parse_bulk_accounts("123456789")
        self.assertEqual(result.accounts[0].name, "账号 6789")
        self.assertEqual(result.accounts[0].qq, "123456789")

    def test_duplicate_and_invalid(self) -> None:
        result = parse_bulk_accounts("A,123456789\nB,123456789\nC,abc")
        self.assertEqual(len(result.accounts), 1)
        self.assertEqual(len(result.errors), 2)

    def test_existing_qq_is_skipped(self) -> None:
        result = parse_bulk_accounts("A,123456789", existing_qqs={"123456789"})
        self.assertEqual(result.accounts, [])
        self.assertTrue(result.errors)


if __name__ == "__main__":
    unittest.main()
