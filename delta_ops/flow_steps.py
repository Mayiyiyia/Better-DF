"""顶层流程步骤：界面可编辑，运行器真实执行。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FlowStep:
    key: str
    name: str
    description: str


FLOW_STEP_DEFS: tuple[FlowStep, ...] = (
    FlowStep("login", "登录官方启动器", "关闭旧进程 → 启动官方启动器 → 输入 QQ → 登录 → 开始游戏"),
    FlowStep("enter_game", "进入游戏", "等待加载 → 关弹窗 → 模式页前往游玩 / 主页面顶部特勤处（副页面才按 Tab）"),
    FlowStep("enter_stronghold", "进入特勤处", "等待四部门名称出现"),
    FlowStep("craft_cycle", "四部门制造", "扫描总览 → 收奖励 → 找物品 → 买材料 → 生产 → 验证"),
    FlowStep("logout", "退出游戏", "结束游戏进程并验证窗口消失，启动器保留供切号"),
)

STEP_BY_KEY = {step.key: step for step in FLOW_STEP_DEFS}
DEFAULT_FLOW_STEPS = ["login", "enter_game", "enter_stronghold", "craft_cycle", "logout"]


def normalize_flow_steps(raw) -> list[str]:
    """只保留已知步骤，去掉重复；空列表回落到默认流程。"""
    values = raw if isinstance(raw, (list, tuple)) else []
    result: list[str] = []
    for item in values:
        key = str(item or "").strip()
        if key in STEP_BY_KEY and key not in result:
            result.append(key)
    return result or list(DEFAULT_FLOW_STEPS)
