"""模板识别对象注册表与启动自检。

把全部模板匹配点登记为识别对象（名称/路径/ROI/阈值/用途/缺失回退），
启动与 --self-test 时列出缺失清单并写日志警告，不再静默回退 OCR。
ROI 为相对坐标 (x, y, w, h)，None 表示全帧搜索。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("delta_ops")


@dataclass(frozen=True)
class TemplateSpec:
    key: str
    name: str
    path: str  # 相对 TEMPLATE_DIR
    roi: tuple[float, float, float, float] | None
    threshold: float
    purpose: str
    fallback: str  # 缺失/未命中时的回退策略
    required: bool = False  # True=缺失视为自检失败；False=警告并走回退


TEMPLATE_REGISTRY: tuple[TemplateSpec, ...] = (
    TemplateSpec("login_consent", "登录提示-阅读并同意", "login_consent_button.png",
                 None, 0.78, "启动器登录提示弹窗按钮", "OCR 找“阅读并同意”文字", True),
    TemplateSpec("login_start", "启动器-开始游戏", "login_start_game_button.png",
                 None, 0.78, "启动器首页开始游戏按钮", "OCR 找“开始游戏/进入游戏”文字", True),
    TemplateSpec("login_button", "启动器-登录按钮", "login_button.png",
                 None, 0.78, "密码登录页登录按钮（校验通过后单次点击）",
                 "OCR 找“登录”文字（“登录中”不可点）", True),
    TemplateSpec("observation_ok", "观察期弹窗-确定", "game/observation_ok.png",
                 None, 0.80, "G.T.I. 观察期提示确定按钮",
                 "OCR 同时命中“观察期+确定”才点击", False),
    TemplateSpec("page_stronghold", "页面-制造总览(技术中心)", "stronghold/departments/tech.png",
                 (0.0, 0.15, 0.45, 0.40), 0.90, "制造总览页面判定（跳过 OCR）",
                 "区域 OCR 找四部门名称", True),
    TemplateSpec("page_sub", "页面-副页面(Tab开始游戏)", "stronghold/start_game.png",
                 (0.22, 0.84, 0.56, 0.16), 0.78, "副页面特勤处判定，按 Tab 回主页面",
                 "OCR 找底部“Tab 开始游戏”", False),
    TemplateSpec("page_mode", "页面-模式选择(前往游玩)", "mode/play.png",
                 (0.0, 0.65, 0.45, 0.35), 0.75, "模式选择页判定",
                 "OCR 找“前往游玩/全面战场”等", True),
    TemplateSpec("page_main", "页面-主页面(顶部特勤处)", "stronghold/stronghold_marker.png",
                 (0.0, 0.0, 1.0, 0.10), 0.84, "主页面判定",
                 "OCR 顶部导航文字/相邻锚点推算", True),
    TemplateSpec("craft_supply", "制造-一键补齐按钮", "craft/supply.png",
                 (0.50, 0.66, 0.50, 0.34), 0.78, "右下“一键补齐”按钮",
                 "右下区域 OCR 找“一键补齐”（较慢）", False),
    TemplateSpec("craft_produce", "制造-生产按钮", "craft/produce.png",
                 (0.50, 0.66, 0.50, 0.34), 0.78, "右下“生产”按钮",
                 "右下区域 OCR 找“生产/制造”（较慢）", False),
)


@dataclass
class TemplateCheckItem:
    spec: TemplateSpec
    exists: bool
    size_bytes: int = 0
    detail: str = ""


@dataclass
class TemplateCheckReport:
    items: list[TemplateCheckItem]

    @property
    def missing(self) -> list[TemplateCheckItem]:
        return [item for item in self.items if not item.exists]

    @property
    def missing_required(self) -> list[TemplateCheckItem]:
        return [item for item in self.missing if item.spec.required]

    @property
    def ok(self) -> bool:
        return not self.missing_required

    def summary_lines(self) -> list[str]:
        lines = [
            f"模板自检：共 {len(self.items)} 个识别对象，"
            f"就绪 {len(self.items) - len(self.missing)} 个，缺失 {len(self.missing)} 个"
        ]
        for item in self.items:
            mark = "OK  " if item.exists else "缺失"
            lines.append(
                f"[{mark}] {item.spec.name}（{item.spec.path}，阈值 {item.spec.threshold:.2f}）"
                f"用途：{item.spec.purpose}；回退：{item.spec.fallback}"
                + (f"；{item.detail}" if item.detail else "")
            )
        return lines


def check_templates(template_dir: Path | str) -> TemplateCheckReport:
    root = Path(template_dir)
    items: list[TemplateCheckItem] = []
    for spec in TEMPLATE_REGISTRY:
        path = root / spec.path
        if path.is_file() and path.stat().st_size > 0:
            items.append(TemplateCheckItem(spec, True, path.stat().st_size))
        else:
            items.append(TemplateCheckItem(
                spec, False, 0,
                "缺失后走回退策略，识别变慢" if not spec.required else "必需模板缺失",
            ))
    return TemplateCheckReport(items)


def log_template_check(template_dir: Path | str) -> TemplateCheckReport:
    """启动时调用：缺失清单写日志警告，不再静默回退。"""
    report = check_templates(template_dir)
    for line in report.summary_lines():
        logger.info(line)
    for item in report.missing:
        level = logging.ERROR if item.spec.required else logging.WARNING
        logger.log(
            level,
            "模板缺失：%s（%s）；将回退：%s",
            item.spec.name, item.spec.path, item.spec.fallback,
        )
    return report
