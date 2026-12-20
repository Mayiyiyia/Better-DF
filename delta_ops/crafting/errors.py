"""制造流程错误类型。"""

from __future__ import annotations


class CraftExecutionBlocked(RuntimeError):
    """当前画面/状态不允许执行制造动作。"""


class DepartmentLocked(CraftExecutionBlocked):
    """部门未解锁：跳过本部门，继续其它部门。"""
