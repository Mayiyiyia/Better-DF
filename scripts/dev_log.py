#!/usr/bin/env python3
"""开发日志工具。

只使用 Python 标准库。每次调用都会确保当天的 Markdown 文件存在，
并把条目追加到对应栏目。不会记录密码、验证码等敏感信息。

用法：
    python scripts/dev_log.py ensure
    python scripts/dev_log.py add --done "完成 X" --todo "下一步 Y"
    python scripts/dev_log.py add --decision "采用方案 A" --risk "待确认 Z"
    python scripts/dev_log.py summary
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "dev_log"
TEMPLATE_FILE = LOG_DIR / "TEMPLATE.md"

SECTIONS = {
    "done": ("已完成", "- [x]"),
    "doing": ("进行中", "- [ ]"),
    "todo": ("待办", "- [ ]"),
    "decision": ("决策与变更", "-"),
    "risk": ("风险与阻塞", "-"),
    "test": ("验证与测试", "-"),
    "next": ("明日计划", "- [ ]"),
}

DEFAULT_TEMPLATE = """# 开发日志 · {{DATE}}

- 日期：{{DATE}}
- 阶段：当前阶段（见 docs/05-development-plan.md）
- 最后更新：{{TIME}}

## 今日目标

- [ ] 按 docs/05-development-plan.md 推进当前阶段

## 已完成

## 进行中

## 待办

## 决策与变更

## 风险与阻塞

## 验证与测试

## 明日计划
"""


def _configure_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def _date(value: str | None) -> str:
    if value:
        return value
    return _now().strftime("%Y-%m-%d")


def _path(date_value: str | None) -> Path:
    return LOG_DIR / f"{_date(date_value)}.md"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    tmp.replace(path)


def ensure(date_value: str | None = None) -> Path:
    path = _path(date_value)
    if path.exists():
        return path
    template = DEFAULT_TEMPLATE
    if TEMPLATE_FILE.exists():
        template = _read(TEMPLATE_FILE)
    text = template.replace("{{DATE}}", _date(date_value)).replace(
        "{{TIME}}", _now().strftime("%H:%M")
    )
    if not text.endswith("\n"):
        text += "\n"
    _write(path, text)
    return path


def _insert(text: str, section: str, line: str) -> str:
    heading = f"## {section}"
    if line in text.splitlines():
        return text

    if heading not in text:
        return text.rstrip() + f"\n\n{heading}\n\n{line}\n"

    start = text.index(heading) + len(heading)
    next_heading = text.find("\n## ", start)
    end = len(text) if next_heading == -1 else next_heading
    body = text[start:end].rstrip("\n")
    if body.strip():
        body = f"{body}\n{line}\n\n"
    else:
        body = f"\n\n{line}\n\n"
    return text[:start] + body + text[end:]


def _touch_last_updated(text: str) -> str:
    stamp = _now().strftime("%H:%M")
    return re.sub(
        r"(?m)^- 最后更新：.*$",
        f"- 最后更新：{stamp}",
        text,
        count=1,
    )


def add(args: argparse.Namespace) -> Path:
    path = ensure(args.date)
    text = _read(path)
    stamp = _now().strftime("%H:%M")

    fields = [
        ("done", args.done),
        ("doing", args.doing),
        ("todo", args.todo),
        ("decision", args.decision),
        ("risk", args.risk),
        ("test", args.test),
        ("next", args.next),
    ]
    changed = False
    for key, values in fields:
        if not values:
            continue
        section, prefix = SECTIONS[key]
        for value in values:
            value = value.strip()
            if not value:
                continue
            line = f"{prefix} {stamp} {value}"
            before = text
            text = _insert(text, section, line)
            changed = changed or text != before

    if changed:
        text = _touch_last_updated(text)
        _write(path, text)
    return path


def start(date_value: str | None = None) -> Path:
    path = ensure(date_value)
    text = _read(path)
    line = f"- [ ] {_now().strftime('%H:%M')} 开始开发会话"
    text = _touch_last_updated(_insert(text, "进行中", line))
    _write(path, text)
    return path


def finish(date_value: str | None = None) -> Path:
    path = ensure(date_value)
    text = _read(path)
    text = _touch_last_updated(text)
    _write(path, text)
    return path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Delta Ops 开发日志工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ensure = sub.add_parser("ensure", help="创建当天日志文件")
    p_ensure.add_argument("--date", default="")

    p_add = sub.add_parser("add", help="追加日志条目")
    p_add.add_argument("--date", default="")
    p_add.add_argument("--done", action="append", default=[])
    p_add.add_argument("--doing", action="append", default=[])
    p_add.add_argument("--todo", action="append", default=[])
    p_add.add_argument("--decision", action="append", default=[])
    p_add.add_argument("--risk", action="append", default=[])
    p_add.add_argument("--test", action="append", default=[])
    p_add.add_argument("--next", action="append", default=[])
    p_add.add_argument("--quiet", action="store_true")

    p_start = sub.add_parser("start", help="记录开发会话开始")
    p_start.add_argument("--date", default="")

    p_finish = sub.add_parser("finish", help="刷新最后更新时间")
    p_finish.add_argument("--date", default="")

    p_summary = sub.add_parser("summary", help="输出当天日志路径和内容")
    p_summary.add_argument("--date", default="")

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "ensure":
        path = ensure(args.date)
    elif args.command == "add":
        path = add(args)
    elif args.command == "start":
        path = start(args.date)
    elif args.command == "finish":
        path = finish(args.date)
    elif args.command == "summary":
        path = ensure(args.date)
        print(f"# {path}\n")
        print(_read(path))
        return 0
    else:
        parser.error("未知命令")
        return 2

    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
