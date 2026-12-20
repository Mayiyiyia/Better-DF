"""BetterDF - 基于计算机视觉的桌面自动化操作台。"""

import logging

from .constants import APP_NAME, APP_NAME_CN, VERSION

# 未配置日志时保持安静；setup_logging() 会替换为文件/界面处理器。
logging.getLogger("delta_ops").addHandler(logging.NullHandler())

__all__ = ["APP_NAME", "APP_NAME_CN", "VERSION"]
