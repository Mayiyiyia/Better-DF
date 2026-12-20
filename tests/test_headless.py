"""无界面入口的账号选择测试（不启动游戏、不点击）。"""

from __future__ import annotations

import unittest

from delta_ops.headless import select_accounts
from delta_ops.models import Account, AppData


def _data() -> AppData:
    return AppData(
        accounts=[
            Account(name="账号甲", identity="10001"),
            Account(name="账号乙", identity="10002"),
            Account(name="账号丙", identity="10003", enabled=False),
        ]
    )


class SelectAccountsTests(unittest.TestCase):
    def test_empty_selects_all(self) -> None:
        self.assertEqual(len(select_accounts(_data(), "")), 3)

    def test_select_by_name(self) -> None:
        result = select_accounts(_data(), "账号乙")
        self.assertIsNotNone(result)
        self.assertEqual([item.identity for item in result], ["10002"])

    def test_select_by_qq(self) -> None:
        result = select_accounts(_data(), "10003")
        self.assertIsNotNone(result)
        self.assertEqual([item.name for item in result], ["账号丙"])

    def test_missing_returns_none(self) -> None:
        self.assertIsNone(select_accounts(_data(), "不存在"))


if __name__ == "__main__":
    unittest.main()
