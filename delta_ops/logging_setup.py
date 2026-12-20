"""日志初始化：结构化格式 + 脱敏 + 文件/界面分级。

三级详细度：
- 文件 ``logs/betterdf.log``：DEBUG 起，含毫秒、级别、模块，识别细节全落盘；
- 日志页（回调 sink）：INFO 起，流程叙事 + 阶段标题；
- 游戏内遮罩：由遮罩自身再过滤，只显示 INFO 及以上的精简行。

AutoMAS 协议兼容：每行前 19 字符仍是 ``%Y-%m-%d %H:%M:%S`` 时间戳，
``[BetterDF] RUN_*`` 标记只由 headless 入口写出，普通日志经脱敏过滤后
不会带出完整 QQ、密码相关数值，也不会误带协议标记。
"""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from .constants import LOG_DIR

LOGGER_NAME = "delta_ops"

# SUCCESS 级别（介于 INFO 与 WARNING 之间）。
SUCCESS_LEVEL = 25
logging.addLevelName(SUCCESS_LEVEL, "SUCCESS")

LogSink = Callable[[str, str], None]

# 5 位以上纯数字视为 QQ/UID 类标识，打码保留首 3 尾 2；
# 但时长语境（剩余/耗时 N 秒、（Ns））是秒数不是标识，不打码。
_LONG_DIGITS_RE = re.compile(r"(?<!\d)(\d{5,})(?!\d)")
_DURATION_DIGITS_RE = re.compile(r"((?:剩余|耗时)\s*)(\d{5,})(\s*秒)|(（)(\d{5,})(s）)")
# 密码框墨迹/长度等数值不进日志（只允许“已有内容/未回填”的结论）。
_PASSWORD_VALUE_RE = re.compile(
    r"(ink\s*=\s*)[0-9]*\.?[0-9]+|(密码框[^，。；\n]*?)(\d+(?:\.\d+)?)"
)
# 普通日志里若混入协议标记字样，去掉方括号前缀，避免 AutoMAS 误判。
_PROTOCOL_MARKER_RE = re.compile(r"\[BetterDF\]\s*(RUN_START|RUN_DONE|RUN_FAIL|ACCOUNT_OK|ACCOUNT_FAIL|ACCOUNT_RESULT)")


def mask_digits(value: str) -> str:
    """长数字打码：123456789 -> 123****89；短数字原样。"""
    text = str(value)
    if len(text) < 5 or not text.isdigit():
        return text
    return f"{text[:3]}****{text[-2:]}"


def mask_qq(qq: str) -> str:
    return mask_digits(str(qq).strip())


def sanitize_log_text(text: str, *, keep_protocol_marker: bool = False) -> str:
    """日志脱敏：QQ/UID 打码、密码相关数值移除、协议标记防误命中。"""
    # 先把时长秒数换成占位符保护起来，打码后再还原，避免误伤。
    protected: list[str] = []

    def _protect(m: re.Match) -> str:
        protected.append(m.group(0))
        return f"\x00{len(protected) - 1}\x00"

    result = _DURATION_DIGITS_RE.sub(_protect, str(text))
    result = _LONG_DIGITS_RE.sub(lambda m: mask_digits(m.group(1)), result)
    for index, original in enumerate(protected):
        result = result.replace(f"\x00{index}\x00", original)
    result = _PASSWORD_VALUE_RE.sub(
        lambda m: (m.group(1) + "***") if m.group(1) else (m.group(2) + "***"),
        result,
    )
    if not keep_protocol_marker:
        result = _PROTOCOL_MARKER_RE.sub(r"\1", result)
    return result


def _is_protocol_record(message: str) -> bool:
    return message.lstrip().startswith("[BetterDF] ")


class SanitizingFilter(logging.Filter):
    """在格式化前脱敏；headless 的协议标记行保留标记本身但仍打码数字。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        cleaned = sanitize_log_text(
            message, keep_protocol_marker=_is_protocol_record(message)
        )
        if cleaned != message:
            record.msg = cleaned
            record.args = ()
        # 模块短名：delta_ops.flows.desktop -> flows.desktop
        name = record.name or LOGGER_NAME
        record.module_short = name[len(LOGGER_NAME) + 1:] if name.startswith(LOGGER_NAME + ".") else name
        return True


class StructuredFormatter(logging.Formatter):
    """``2026-12-19 21:30:05,123 | INFO    | [模块] 消息``。

    前 19 字符是 ``%Y-%m-%d %H:%M:%S``，满足 AutoMAS 的
    LogTimeStart=1 / LogTimeEnd=19 / LogTimeFormat 解析。
    """

    def __init__(self) -> None:
        super().__init__(
            "%(asctime)s | %(levelname)-7s | [%(module_short)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        base = super().formatTime(record, datefmt)
        return f"{base},{int(record.msecs):03d}"

    def format(self, record: logging.LogRecord) -> str:
        # 异常堆栈等续行也脱敏，避免 QQ/协议标记从 traceback 漏出。
        text = super().format(record)
        return sanitize_log_text(
            text, keep_protocol_marker=_is_protocol_record(record.getMessage())
        )


class CallbackHandler(logging.Handler):
    """把日志转发给界面；回调内部应只使用线程安全的方式（如 Qt 信号）。"""

    def __init__(self, sink: LogSink) -> None:
        super().__init__()
        self.sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.sink(record.levelname, record.getMessage())
        except Exception:
            pass


def setup_logging(
    sink: LogSink | None = None,
    level: str = "INFO",
    log_dir: Path | None = None,
) -> logging.Logger:
    """初始化日志：文件 DEBUG 起全量落盘，界面回调按 ``level`` 过滤。"""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    directory = Path(log_dir or LOG_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        directory / "betterdf.log",
        maxBytes=3 * 1024 * 1024,
        backupCount=4,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(StructuredFormatter())
    file_handler.addFilter(SanitizingFilter())
    logger.addHandler(file_handler)

    if sink is not None:
        callback = CallbackHandler(sink)
        callback.setLevel(getattr(logging, level.upper(), logging.INFO))
        callback.setFormatter(logging.Formatter("%(message)s"))
        callback.addFilter(SanitizingFilter())
        logger.addHandler(callback)

    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    return logging.getLogger(name or LOGGER_NAME)


def flush_logs() -> None:
    for handler in list(logging.getLogger(LOGGER_NAME).handlers):
        try:
            handler.flush()
        except Exception:
            pass
