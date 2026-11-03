"""批量导入账号：每行 `账号名,QQ` 或只写 QQ。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class ImportedAccount:
    name: str
    qq: str


@dataclass
class BulkImportResult:
    accounts: list[ImportedAccount] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def parse_bulk_accounts(text: str, existing_qqs: set[str] | None = None) -> BulkImportResult:
    existing = set(existing_qqs or set())
    result = BulkImportResult()
    seen: set[str] = set()
    for number, raw in enumerate((text or "").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if re.search(r"[,，\t]", line):
            parts = [part.strip() for part in re.split(r"[,，\t]+", line, maxsplit=1) if part.strip()]
            name, qq = (parts[0], parts[1]) if len(parts) >= 2 else (f"账号 {parts[0][-4:]}", parts[0])
        else:
            parts = line.split()
            if len(parts) == 1:
                name, qq = f"账号 {parts[0][-4:]}", parts[0]
            else:
                name, qq = " ".join(parts[:-1]), parts[-1]
        if not qq.isdigit() or not (5 <= len(qq) <= 12):
            result.errors.append(f"第 {number} 行 QQ 无效：{qq}")
            continue
        if qq in seen or qq in existing:
            result.errors.append(f"第 {number} 行 QQ 重复：{qq}")
            continue
        seen.add(qq)
        result.accounts.append(ImportedAccount(name=name or f"账号 {qq[-4:]}", qq=qq))
    return result
