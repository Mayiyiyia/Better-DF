"""诊断输出脱敏：QQ/UID 等长数字串打码。"""

from __future__ import annotations

import re

_LONG_NUMBER = re.compile(r"(?<!\d)(\d{8,12})(?!\d)")


def mask_number(value: str) -> str:
    if len(value) <= 6:
        return "***"
    return f"{value[:3]}****{value[-3:]}"


def redact_text(text: str) -> str:
    return _LONG_NUMBER.sub(lambda match: mask_number(match.group(1)), text)
