"""任务步骤条件序列化测试。"""

from __future__ import annotations

import unittest

from delta_ops.models import TaskStep


class TaskConditionTests(unittest.TestCase):
    def test_condition_roundtrip(self) -> None:
        step = TaskStep(
            action="template_click",
            params={"template": "login_consent_button.png"},
            condition={
                "type": "template",
                "template": "login_consent_button.png",
                "threshold": 0.8,
                "timeout": 2.0,
                "negate": False,
            },
        )
        restored = TaskStep.from_dict(step.to_dict())
        self.assertEqual(restored.condition["type"], "template")
        self.assertEqual(restored.condition["template"], "login_consent_button.png")
        self.assertEqual(restored.condition["timeout"], 2.0)

    def test_text_condition(self) -> None:
        step = TaskStep(action="wait", condition={"type": "text", "text": "开始游戏", "timeout": 1.5})
        restored = TaskStep.from_dict(step.to_dict())
        self.assertEqual(restored.condition["text"], "开始游戏")


if __name__ == "__main__":
    unittest.main()
