"""自动模式设置序列化测试。"""

from __future__ import annotations

import unittest

from delta_ops.models import AppSettings


class AutoSettingsTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        settings = AppSettings(
            auto_mode=False,
            wake_buffer_minutes=2.5,
            merge_window_minutes=6.0,
            retry_minutes=4.0,
            check_period_minutes=0.2,
        )
        restored = AppSettings.from_dict(settings.to_dict())
        self.assertFalse(restored.auto_mode)
        self.assertEqual(restored.wake_buffer_minutes, 2.5)
        self.assertEqual(restored.merge_window_minutes, 6.0)
        self.assertEqual(restored.retry_minutes, 4.0)
        self.assertEqual(restored.check_period_minutes, 0.2)

    def test_defaults(self) -> None:
        settings = AppSettings.from_dict({})
        self.assertTrue(settings.auto_mode)
        self.assertGreater(settings.check_period_minutes, 0)


if __name__ == "__main__":
    unittest.main()
