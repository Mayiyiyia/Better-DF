"""五账号队列控制信号测试。"""

from __future__ import annotations

import shutil
import unittest
from pathlib import Path

from delta_ops.queue_control import clear, read, request

TMP = Path(__file__).resolve().parents[1] / "tests" / "_tmp" / "queue_control"


class QueueControlTests(unittest.TestCase):
    def setUp(self) -> None:
        shutil.rmtree(TMP, ignore_errors=True)
        self.path = TMP / "control.json"

    def tearDown(self) -> None:
        shutil.rmtree(TMP, ignore_errors=True)

    def test_actions_roundtrip(self) -> None:
        request("pause", self.path)
        self.assertEqual(read(self.path), "pause")
        request("stop", self.path)
        self.assertEqual(read(self.path), "stop")
        clear(self.path)
        self.assertEqual(read(self.path), "")


if __name__ == "__main__":
    unittest.main()
