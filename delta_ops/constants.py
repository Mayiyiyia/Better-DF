"""全局常量与路径。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "BetterDF"
APP_NAME_CN = "特勤处制造助手"
VERSION = "1.1.0"  # v1.1 测试版（2026-12-19 打包实测）

# 页面识别/截图轮询间隔（秒）：模板/像素便宜检查快，OCR 慢。
SCAN_INTERVAL = 1.0
POLL_NORMAL = 0.2
OCR_INTERVAL = 0.8


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _app_root()
ASSETS_DIR = ROOT / "assets"
TEMPLATE_DIR = ASSETS_DIR / "templates"
# 物品库（特勤处制造必需）：注意在 assets\data 下，打包排除顶层
# data/ 时绝不能按目录名连带排除它（2026-12-20 漏文件根源）。
ITEM_DB_PATH = ASSETS_DIR / "data" / "delta_items.yaml"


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
APP_ICON = ASSETS_DIR / "app.ico"

SUPPORTED_TEMPLATE_EXT = {".png", ".jpg", ".jpeg", ".bmp"}
