"""日志初始化：文件轮转 + GUI 事件。"""

from __future__ import annotations

import logging
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .constants import LOG_DIR
from .events import EventBus
from .utils import now_iso

LOGGER_NAME = "delta_ops"


class EventBusHandler(logging.Handler):
    def __init__(self, bus: EventBus) -> None:
        super().__init__()
        self.bus = bus

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.bus.emit(
                "log",
                {
                    "time": now_iso(),
                    "clock": datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
                    "level": record.levelname,
                    "message": record.getMessage(),
                    "name": record.name,
                },
            )
        except Exception:  # GUI 关闭或队列满时不影响业务
            pass


def setup_logging(bus: EventBus, level: str = "INFO", log_dir: Path | None = None) -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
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
        directory / "delta_ops.log",
        maxBytes=3 * 1024 * 1024,
        backupCount=4,
        encoding="utf-8",
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    logger.addHandler(file_handler)

    bus_handler = EventBusHandler(bus)
    bus_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(bus_handler)
    return logger


def set_log_level(level: str) -> None:
    logging.getLogger(LOGGER_NAME).setLevel(getattr(logging, level.upper(), logging.INFO))
