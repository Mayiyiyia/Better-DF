"""P4 状态持久化测试。"""

from __future__ import annotations

import shutil
import unittest
from pathlib import Path

from delta_ops.crafting import CraftPlan, CraftState
from delta_ops.crafting.store import CraftStateStore

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / "tests" / "_tmp" / "craft_store"


class CraftStateStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        shutil.rmtree(TMP, ignore_errors=True)
        TMP.mkdir(parents=True, exist_ok=True)
        self.path = TMP / "craft_state.json"

    def tearDown(self) -> None:
        shutil.rmtree(TMP, ignore_errors=True)

    def test_roundtrip(self) -> None:
        state = CraftState.initial(CraftPlan.default("账号 01"))
        state.set_status("tech", "crafting", remaining_seconds=3600, confidence=0.99)
        state.set_status("medical", "completed")
        store = CraftStateStore(self.path)
        store.save("账号 01", state)

        loaded = store.load("账号 01")
        self.assertEqual(loaded.plan.account_label, "账号 01")
        self.assertEqual(loaded.get("tech").status, "crafting")
        self.assertEqual(loaded.get("tech").remaining_seconds, 3600)
        self.assertEqual(loaded.get("medical").status, "completed")
        self.assertIsNotNone(loaded.get("tech").due_at)

    def test_account_buckets(self) -> None:
        store = CraftStateStore(self.path)
        first = CraftState.initial(CraftPlan.default("账号 01"))
        first.set_status("tech", "idle")
        second = CraftState.initial(CraftPlan.default("账号 02"))
        second.set_status("armor", "completed")
        store.save("账号 01", first)
        store.save("账号 02", second)

        self.assertEqual(store.load("账号 01").get("tech").status, "idle")
        self.assertEqual(store.load("账号 02").get("armor").status, "completed")


if __name__ == "__main__":
    unittest.main()
