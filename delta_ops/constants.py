"""全局常量与路径。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "BetterDF"
APP_NAME_CN = "特勤处制造助手"
VERSION = "1.1.0"


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _app_root()
ASSETS_DIR = ROOT / "assets"
TEMPLATE_DIR = ASSETS_DIR / "templates"


def _shared_data_dir() -> Path:
    """源版和打包 EXE 共用同一份账号/制造数据。

    源码运行时使用项目 data/；dist/BetterDF/BetterDF.exe 运行时回退到
    delta_automation/data/。两者是同一个目录；单独分发 dist 时使用 exe 旁的 data/。
    """
    override = os.environ.get("DELTA_OPS_DATA")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        project_data = Path(sys.executable).resolve().parents[2] / "data"
        if project_data.parent.name == "delta_automation" and project_data.parent.exists():
            return project_data
    return ROOT / "data"


DATA_DIR = _shared_data_dir()
LOG_DIR = ROOT / "logs"
CAPTURE_DIR = ROOT / "captures"
CONFIG_FILE = DATA_DIR / "config.json"
BACKUP_FILE = DATA_DIR / "config.backup.json"
APP_ICON = ASSETS_DIR / "app.ico"

SUPPORTED_TEMPLATE_EXT = {".png", ".jpg", ".jpeg", ".bmp"}

# 动作类型 -> 中文名称（界面与配置共用）
ACTION_LABELS: dict[str, str] = {
    "focus_game": "激活游戏窗口",
    "wait": "等待",
    "key": "按下按键",
    "hotkey": "组合键",
    "click": "点击坐标",
    "move": "移动鼠标",
    "drag": "拖拽",
    "type": "输入文本",
    "template_wait": "等待图像出现",
    "template_click": "识别并点击",
    "template_key": "识别后按键",
    "screenshot": "保存截图",
}

# 各动作的参数定义：key, 标签, 类型, 默认值, 选项
ACTION_FIELDS: dict[str, list[dict]] = {
    "focus_game": [],
    "wait": [
        {"key": "seconds", "label": "等待秒数", "type": "float", "default": 1.0},
    ],
    "key": [
        {"key": "key", "label": "按键（如 f / space / enter）", "type": "str", "default": "f"},
        {"key": "presses", "label": "次数", "type": "int", "default": 1},
        {"key": "interval", "label": "间隔秒", "type": "float", "default": 0.08},
    ],
    "hotkey": [
        {"key": "keys", "label": "组合键（逗号分隔，如 ctrl,1）", "type": "str", "default": "ctrl,1"},
    ],
    "click": [
        {"key": "x", "label": "X（窗口内坐标，-1=居中）", "type": "int", "default": -1},
        {"key": "y", "label": "Y（窗口内坐标，-1=居中）", "type": "int", "default": -1},
        {"key": "button", "label": "鼠标键", "type": "choice", "default": "left", "choices": ["left", "right", "middle"]},
        {"key": "clicks", "label": "点击次数", "type": "int", "default": 1},
        {"key": "interval", "label": "点击间隔秒", "type": "float", "default": 0.1},
    ],
    "move": [
        {"key": "x", "label": "X（窗口内坐标）", "type": "int", "default": -1},
        {"key": "y", "label": "Y（窗口内坐标）", "type": "int", "default": -1},
        {"key": "duration", "label": "移动时长秒", "type": "float", "default": 0.15},
    ],
    "drag": [
        {"key": "x1", "label": "起点 X", "type": "int", "default": -1},
        {"key": "y1", "label": "起点 Y", "type": "int", "default": -1},
        {"key": "x2", "label": "终点 X", "type": "int", "default": -1},
        {"key": "y2", "label": "终点 Y", "type": "int", "default": -1},
        {"key": "duration", "label": "拖拽时长秒", "type": "float", "default": 0.3},
    ],
    "type": [
        {"key": "text", "label": "文本内容", "type": "str", "default": ""},
        {"key": "interval", "label": "字符间隔秒", "type": "float", "default": 0.02},
    ],
    "template_wait": [
        {"key": "template", "label": "模板文件", "type": "template", "default": ""},
        {"key": "threshold", "label": "相似度阈值", "type": "float", "default": 0.86},
        {"key": "timeout", "label": "超时秒", "type": "float", "default": 10.0},
        {"key": "required", "label": "超时视为失败", "type": "bool", "default": True},
    ],
    "template_click": [
        {"key": "template", "label": "模板文件", "type": "template", "default": ""},
        {"key": "threshold", "label": "相似度阈值", "type": "float", "default": 0.86},
        {"key": "timeout", "label": "超时秒", "type": "float", "default": 10.0},
        {"key": "button", "label": "鼠标键", "type": "choice", "default": "left", "choices": ["left", "right", "middle"]},
        {"key": "offset_x", "label": "命中点 X 偏移", "type": "int", "default": 0},
        {"key": "offset_y", "label": "命中点 Y 偏移", "type": "int", "default": 0},
        {"key": "required", "label": "超时视为失败", "type": "bool", "default": True},
    ],
    "template_key": [
        {"key": "template", "label": "模板文件", "type": "template", "default": ""},
        {"key": "threshold", "label": "相似度阈值", "type": "float", "default": 0.86},
        {"key": "timeout", "label": "超时秒", "type": "float", "default": 10.0},
        {"key": "key", "label": "按键", "type": "str", "default": "f"},
        {"key": "required", "label": "超时视为失败", "type": "bool", "default": True},
    ],
    "screenshot": [
        {"key": "prefix", "label": "文件名前缀", "type": "str", "default": "capture"},
    ],
}
