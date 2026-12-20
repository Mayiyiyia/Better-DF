"""账号拖动排序：纯函数 reorder_accounts。"""

from __future__ import annotations

import unittest

from delta_ops.qtui.pages.overview import reorder_accounts


class ReorderAccountsTests(unittest.TestCase):
    def test_move_down(self) -> None:
        rows = ["A", "B", "C", "D"]
        self.assertEqual(reorder_accounts(rows, 0, 3), 2)
        self.assertEqual(rows, ["B", "C", "A", "D"])

    def test_move_up(self) -> None:
        rows = ["A", "B", "C", "D"]
        self.assertEqual(reorder_accounts(rows, 3, 0), 0)
        self.assertEqual(rows, ["D", "A", "B", "C"])

    def test_move_to_end(self) -> None:
        rows = ["A", "B", "C", "D"]
        self.assertEqual(reorder_accounts(rows, 0, len(rows)), 3)
        self.assertEqual(rows, ["B", "C", "D", "A"])

    def test_noop_and_out_of_range(self) -> None:
        rows = ["A", "B", "C"]
        self.assertEqual(reorder_accounts(rows, 1, 2), -1)
        self.assertEqual(rows, ["A", "B", "C"])
        self.assertEqual(reorder_accounts(rows, 9, 0), -1)
        self.assertEqual(reorder_accounts(rows, 0, 0), -1)


if __name__ == "__main__":
    unittest.main()
