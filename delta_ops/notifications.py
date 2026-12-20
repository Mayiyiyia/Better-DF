"""任务通知：Windows 通知 / Webhook / 飞书 / OneBot。

设计约定（阶段 2）：
- 纯标准库（urllib），不引入 requests；不带截图。
- 总开关默认关；单渠道失败只记日志，绝不影响任务结果与退出码。
- 报告文本先脱敏（QQ 打码、密钥/URL 抹除）再截断到 3500 字。
- 密钥只存在本机 config.json（明文），永不进日志、永不进通知正文。
- headless（AutoMAS）模式没有 GUI，Windows 通知跳过并记日志；
  AutoMAS 本身已有推送时，本功能可保持关闭，避免重复通知。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait as futures_wait
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from .logging_setup import mask_qq, sanitize_log_text
from .utils import as_bool

logger = logging.getLogger("delta_ops.notifications")

MAX_MESSAGE_CHARS = 3500
TOTAL_WAIT_SECONDS = 12.0
REQUEST_TIMEOUT_SECONDS = 8.0
FEISHU_HOSTS = {"open.feishu.cn", "open.larksuite.com"}
CHANNELS = ("windows", "webhook", "feishu", "onebot")
CHANNEL_LABELS = {
    "windows": "Windows 通知",
    "webhook": "Webhook",
    "feishu": "飞书",
    "onebot": "OneBot",
}

# 账号状态 -> 中文
ACCOUNT_STATUS_LABELS = {
    "success": "成功",
    "failed": "失败",
    "captcha": "验证码停止",
    "stopped": "已停止",
    "not_run": "未运行",
    "running": "运行中",
}
# 部门动作 -> 中文
DEPARTMENT_ACTION_LABELS = {
    "started": "已开始制造",
    "claimed_and_started": "已领取并续造",
    "claimed": "已领取",
    "already_crafting": "已在制造",
    "wait": "制造中等待",
    "skipped": "已跳过",
    "failed": "处理失败",
    "": "",
}
DEPARTMENT_STATUS_LABELS = {
    "crafting": "制造中",
    "completed": "待领取",
    "idle": "空闲",
    "locked": "未解锁",
    "unknown": "未知",
    "error": "异常",
}
PHASE_LABELS = {
    "config": "配置检查",
    "login": "登录",
    "enter_game": "进入游戏",
    "enter_stronghold": "进入特勤处",
    "craft_cycle": "四部门领取/制造",
    "logout": "退出",
    "done": "完成",
    "": "",
}

_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)


# --------------------------------------------------------------------- 配置
@dataclass
class WindowsNotifyConfig:
    enabled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled}

    @classmethod
    def from_dict(cls, raw: Any) -> "WindowsNotifyConfig":
        raw = raw if isinstance(raw, dict) else {}
        return cls(enabled=as_bool(raw.get("enabled"), False))


@dataclass
class WebhookNotifyConfig:
    enabled: bool = False
    url: str = ""
    send_to: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "url": self.url, "send_to": self.send_to}

    @classmethod
    def from_dict(cls, raw: Any) -> "WebhookNotifyConfig":
        raw = raw if isinstance(raw, dict) else {}
        return cls(
            enabled=as_bool(raw.get("enabled"), False),
            url=str(raw.get("url") or "").strip(),
            send_to=str(raw.get("send_to") or "").strip(),
        )


@dataclass
class FeishuNotifyConfig:
    enabled: bool = False
    webhook_url: str = ""
    secret: str = ""
    keyword: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "webhook_url": self.webhook_url,
            "secret": self.secret,
            "keyword": self.keyword,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "FeishuNotifyConfig":
        raw = raw if isinstance(raw, dict) else {}
        return cls(
            enabled=as_bool(raw.get("enabled"), False),
            webhook_url=str(raw.get("webhook_url") or "").strip(),
            secret=str(raw.get("secret") or "").strip(),
            keyword=str(raw.get("keyword") or "").strip(),
        )


@dataclass
class OneBotNotifyConfig:
    enabled: bool = False
    base_url: str = ""
    token: str = ""
    message_type: str = "private"  # private / group
    user_id: str = ""
    group_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "base_url": self.base_url,
            "token": self.token,
            "message_type": self.message_type,
            "user_id": self.user_id,
            "group_id": self.group_id,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "OneBotNotifyConfig":
        raw = raw if isinstance(raw, dict) else {}
        message_type = str(raw.get("message_type") or "private").strip().lower()
        if message_type not in {"private", "group"}:
            message_type = "private"
        return cls(
            enabled=as_bool(raw.get("enabled"), False),
            base_url=str(raw.get("base_url") or "").strip(),
            token=str(raw.get("token") or "").strip(),
            message_type=message_type,
            user_id=str(raw.get("user_id") or "").strip(),
            group_id=str(raw.get("group_id") or "").strip(),
        )


@dataclass
class NotificationSettings:
    """settings.notifications：旧 config 无此键时全部取默认（总开关关）。"""

    enabled: bool = False
    on_start: bool = False
    on_finish: bool = True
    on_account_failure: bool = False
    include_accounts: bool = True
    include_departments: bool = True
    windows: WindowsNotifyConfig = field(default_factory=WindowsNotifyConfig)
    webhook: WebhookNotifyConfig = field(default_factory=WebhookNotifyConfig)
    feishu: FeishuNotifyConfig = field(default_factory=FeishuNotifyConfig)
    onebot: OneBotNotifyConfig = field(default_factory=OneBotNotifyConfig)

    def channel_config(self, channel: str):
        return getattr(self, channel)

    def secrets(self) -> list[str]:
        """需要从日志/正文抹除的敏感值（密钥、Token、带 token 的 URL）。"""
        values = [
            self.feishu.secret,
            self.onebot.token,
            self.webhook.url,
            self.feishu.webhook_url,
            self.onebot.base_url,
        ]
        return [value for value in values if value]

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "on_start": self.on_start,
            "on_finish": self.on_finish,
            "on_account_failure": self.on_account_failure,
            "include_accounts": self.include_accounts,
            "include_departments": self.include_departments,
            "windows": self.windows.to_dict(),
            "webhook": self.webhook.to_dict(),
            "feishu": self.feishu.to_dict(),
            "onebot": self.onebot.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "NotificationSettings":
        raw = raw if isinstance(raw, dict) else {}
        return cls(
            enabled=as_bool(raw.get("enabled"), False),
            on_start=as_bool(raw.get("on_start"), False),
            on_finish=as_bool(raw.get("on_finish"), True),
            on_account_failure=as_bool(raw.get("on_account_failure"), False),
            include_accounts=as_bool(raw.get("include_accounts"), True),
            include_departments=as_bool(raw.get("include_departments"), True),
            windows=WindowsNotifyConfig.from_dict(raw.get("windows")),
            webhook=WebhookNotifyConfig.from_dict(raw.get("webhook")),
            feishu=FeishuNotifyConfig.from_dict(raw.get("feishu")),
            onebot=OneBotNotifyConfig.from_dict(raw.get("onebot")),
        )


# --------------------------------------------------------------------- 校验
def _url_error(url: str, label: str) -> str | None:
    if not url:
        return f"{label}不能为空"
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return f"{label}必须是 http:// 或 https:// 开头的完整地址"
    return None


def validate_channel(channel: str, settings: NotificationSettings) -> str | None:
    """校验单个渠道配置；返回中文错误说明，None 表示可用。"""
    if channel == "windows":
        return None
    if channel == "webhook":
        return _url_error(settings.webhook.url, "Webhook 地址")
    if channel == "feishu":
        error = _url_error(settings.feishu.webhook_url, "飞书 Webhook 地址")
        if error:
            return error
        host = (urllib.parse.urlparse(settings.feishu.webhook_url).hostname or "").lower()
        if host not in FEISHU_HOSTS:
            return "飞书 Webhook 地址域名应为 open.feishu.cn（或 open.larksuite.com）"
        return None
    if channel == "onebot":
        error = _url_error(settings.onebot.base_url, "OneBot 服务地址")
        if error:
            return error
        if settings.onebot.message_type == "group":
            if not settings.onebot.group_id.isdigit():
                return "OneBot 群号必须是纯数字"
        elif not settings.onebot.user_id.isdigit():
            return "OneBot QQ 号必须是纯数字"
        return None
    return f"未知通知渠道：{channel}"


# --------------------------------------------------------------------- 报告
@dataclass
class DepartmentReport:
    department: str = ""
    name: str = ""
    action: str = ""
    item: str = ""
    status: str = ""
    remaining_seconds: int | None = None
    due_at: datetime | None = None
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "department": self.department,
            "name": self.name,
            "action": self.action,
            "item": self.item,
            "status": self.status,
            "remaining_seconds": self.remaining_seconds,
            "due_at": self.due_at.isoformat(timespec="seconds") if self.due_at else "",
            "error": self.error,
        }

    def describe(self) -> str:
        parts = [self.name or self.department]
        action = DEPARTMENT_ACTION_LABELS.get(self.action, self.action)
        if action:
            parts.append(action)
        if self.item:
            parts.append(f"物品：{self.item}")
        status = DEPARTMENT_STATUS_LABELS.get(self.status, self.status)
        if status:
            parts.append(f"状态：{status}")
        if self.due_at is not None:
            parts.append(f"完成：{self.due_at:%m-%d %H:%M}")
        elif self.remaining_seconds:
            parts.append(f"剩余约 {_duration_text(self.remaining_seconds)}")
        if self.error:
            parts.append(f"原因：{self.error}")
        return "，".join(parts)


@dataclass
class AccountReport:
    name: str = ""
    qq_masked: str = ""
    status: str = "not_run"  # success/failed/captcha/stopped/not_run/running
    phase: str = ""
    duration_seconds: float = 0.0
    next_due: datetime | None = None
    departments: list[DepartmentReport] = field(default_factory=list)
    error: str = ""

    def to_dict(self, *, include_departments: bool = True) -> dict[str, Any]:
        return {
            "name": self.name,
            "qq_masked": self.qq_masked,
            "status": self.status,
            "phase": self.phase,
            "duration_seconds": round(self.duration_seconds, 1),
            "next_due": self.next_due.isoformat(timespec="seconds") if self.next_due else "",
            "departments": [d.to_dict() for d in self.departments]
            if include_departments
            else [],
            "error": self.error,
        }


@dataclass
class RunReport:
    event: str = "finish"  # start / finish / account_failure / test
    result: str = "success"  # success/partial/failed/stopped/captcha/running
    total: int = 0
    ok: int = 0
    failed: int = 0
    skipped: int = 0
    stopped: bool = False
    duration_seconds: float = 0.0
    accounts: list[AccountReport] = field(default_factory=list)
    message: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None

    def to_dict(
        self, *, include_accounts: bool = True, include_departments: bool = True
    ) -> dict[str, Any]:
        return {
            "event": self.event,
            "result": self.result,
            "total": self.total,
            "ok": self.ok,
            "failed": self.failed,
            "skipped": self.skipped,
            "stopped": self.stopped,
            "duration_seconds": round(self.duration_seconds, 1),
            "started_at": self.started_at.isoformat(timespec="seconds")
            if self.started_at
            else "",
            "finished_at": self.finished_at.isoformat(timespec="seconds")
            if self.finished_at
            else "",
            "accounts": [
                account.to_dict(include_departments=include_departments)
                for account in self.accounts
            ]
            if include_accounts
            else [],
        }


@dataclass
class CycleOutcome:
    """DesktopFlow.cycle 的返回：下次处理时间 + 四部门明细。"""

    due_at: datetime | None = None
    departments: list[DepartmentReport] = field(default_factory=list)


@dataclass
class ChannelResult:
    channel: str
    ok: bool
    error: str = ""


def _duration_text(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours} 小时 {minutes} 分 {secs} 秒"
    if minutes:
        return f"{minutes} 分 {secs} 秒"
    return f"{secs} 秒"


# --------------------------------------------------------------------- 脱敏组装
def scrub_secrets(text: str, secrets: list[str] | tuple[str, ...] = ()) -> str:
    """抹除密钥原值与一切 URL（Webhook 地址本身含 token），再做日志脱敏。"""
    result = str(text)
    for secret in secrets:
        if secret:
            result = result.replace(secret, "***")
    result = _URL_RE.sub("[链接已隐藏]", result)
    return sanitize_log_text(result)


def truncate_message(text: str, limit: int = MAX_MESSAGE_CHARS) -> str:
    if len(text) <= limit:
        return text
    suffix = "\n…（内容过长，已截断）"
    return text[: max(0, limit - len(suffix))] + suffix


def build_title(report: RunReport) -> str:
    if report.event == "start":
        return f"BetterDF 任务开始（{report.total} 个账号）"
    if report.event == "account_failure":
        name = report.accounts[0].name if report.accounts else ""
        return f"BetterDF 账号失败：{name}" if name else "BetterDF 账号失败"
    if report.event == "test":
        return "BetterDF 通知测试"
    if report.result == "success":
        return f"BetterDF 任务完成（成功 {report.ok}/{report.total}）"
    if report.result == "partial":
        return f"BetterDF 任务结束（成功 {report.ok}，失败 {report.failed}）"
    if report.result == "captcha":
        return "BetterDF 任务停止（检测到验证码）"
    if report.result == "stopped":
        return f"BetterDF 任务已停止（成功 {report.ok}/{report.total}）"
    return f"BetterDF 任务失败（成功 {report.ok}，失败 {report.failed}）"


def build_message(
    report: RunReport,
    settings: NotificationSettings | None = None,
) -> str:
    """组装报告正文：按内容开关决定明细层级，最后脱敏 + 截断。"""
    settings = settings or NotificationSettings()
    lines: list[str] = []
    if report.event == "test":
        lines.append("这是一条 BetterDF 测试通知，收到说明该渠道配置可用。")
    elif report.event == "start":
        lines.append(f"开始运行账号队列，共 {report.total} 个账号。")
        if settings.include_accounts:
            for account in report.accounts:
                qq = f"（{account.qq_masked}）" if account.qq_masked else ""
                lines.append(f"- {account.name}{qq}")
    else:
        summary = (
            f"成功 {report.ok} / 失败 {report.failed} / 共 {report.total}"
            f"，总用时 {_duration_text(report.duration_seconds)}"
        )
        if report.skipped:
            summary += f"，跳过 {report.skipped}"
        lines.append(summary)
        if report.message:
            lines.append(report.message)
        if settings.include_accounts:
            for account in report.accounts:
                qq = f"（{account.qq_masked}）" if account.qq_masked else ""
                status = ACCOUNT_STATUS_LABELS.get(account.status, account.status)
                line = f"- {account.name}{qq}：{status}"
                if account.duration_seconds:
                    line += f"，用时 {_duration_text(account.duration_seconds)}"
                phase = PHASE_LABELS.get(account.phase, account.phase)
                if account.status in {"failed", "captcha", "stopped"} and phase:
                    line += f"，阶段：{phase}"
                if account.next_due is not None:
                    line += f"，下次处理：{account.next_due:%m-%d %H:%M}"
                if account.error:
                    line += f"，原因：{account.error}"
                lines.append(line)
                if settings.include_departments:
                    for department in account.departments:
                        lines.append(f"  · {department.describe()}")
    text = "\n".join(lines)
    return truncate_message(scrub_secrets(text, settings.secrets()))


def feishu_sign(timestamp: int, secret: str) -> str:
    """飞书自定义机器人签名：HMAC-SHA256(key=f"{ts}\\n{secret}", msg="")。"""
    key = f"{timestamp}\n{secret}".encode("utf-8")
    digest = hmac.new(key, b"", hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


# --------------------------------------------------------------------- 发送服务
Opener = Callable[..., Any]
WindowsNotifier = Callable[[str, str], Any]


class NotificationService:
    """按配置扇出通知；所有入口都不抛异常（失败隔离）。"""

    def __init__(
        self,
        settings: NotificationSettings | None = None,
        *,
        opener: Opener | None = None,
        windows_notifier: WindowsNotifier | None = None,
        total_wait: float = TOTAL_WAIT_SECONDS,
        request_timeout: float = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        self.settings = settings or NotificationSettings()
        self.opener = opener or urllib.request.urlopen
        self.windows_notifier = windows_notifier
        self.total_wait = total_wait
        self.request_timeout = request_timeout

    # -- 时机入口 ---------------------------------------------------------
    def notify_start(self, report: RunReport) -> threading.Thread | None:
        """开始通知异步发，不拖慢登录。"""
        if not (self.settings.enabled and self.settings.on_start):
            return None
        thread = threading.Thread(
            target=self._safe_dispatch,
            args=(report,),
            name="betterdf-notify-start",
            daemon=True,
        )
        thread.start()
        return thread

    def notify_finish(self, report: RunReport) -> list[ChannelResult]:
        """结束通知同步发（总等待上限内），保证进程退出前送达。"""
        if not (self.settings.enabled and self.settings.on_finish):
            return []
        return self._safe_dispatch(report)

    def notify_account_failure(
        self, account: AccountReport, *, wait: bool = False
    ) -> threading.Thread | list[ChannelResult] | None:
        """账号失败即时通知（默认异步，不阻塞下一个账号）。"""
        if not (self.settings.enabled and self.settings.on_account_failure):
            return None
        report = RunReport(
            event="account_failure",
            result="failed",
            total=1,
            failed=1,
            duration_seconds=account.duration_seconds,
            accounts=[account],
            finished_at=datetime.now(),
        )
        if wait:
            return self._safe_dispatch(report)
        thread = threading.Thread(
            target=self._safe_dispatch,
            args=(report,),
            name="betterdf-notify-account-failure",
            daemon=True,
        )
        thread.start()
        return thread

    def send_test(self, channel: str) -> ChannelResult:
        """测试发送：不受总开关/时机/渠道开关影响，只校验该渠道字段。"""
        report = RunReport(event="test", result="success", total=0, ok=0)
        title = build_title(report)
        message = build_message(report, self.settings)
        error = validate_channel(channel, self.settings)
        if error:
            return ChannelResult(channel, False, error)
        try:
            self._send_channel(channel, report, title, message)
        except Exception as exc:
            return ChannelResult(channel, False, self._error_text(exc))
        return ChannelResult(channel, True)

    # -- 扇出 -------------------------------------------------------------
    def _safe_dispatch(self, report: RunReport) -> list[ChannelResult]:
        try:
            return self._dispatch(report)
        except Exception as exc:  # 通知层自身异常也不能影响任务
            logger.warning("通知发送异常（已忽略）：%s", self._error_text(exc))
            return []

    def _dispatch(self, report: RunReport) -> list[ChannelResult]:
        enabled = [
            channel
            for channel in CHANNELS
            if getattr(self.settings.channel_config(channel), "enabled", False)
        ]
        if not enabled:
            logger.info("通知：总开关已开但没有启用任何渠道，跳过发送")
            return []
        title = scrub_secrets(build_title(report), self.settings.secrets())
        message = build_message(report, self.settings)
        results: dict[str, ChannelResult] = {}
        executor = ThreadPoolExecutor(
            max_workers=len(enabled), thread_name_prefix="betterdf-notify"
        )
        try:
            futures = {
                executor.submit(self._send_one, channel, report, title, message): channel
                for channel in enabled
            }
            done, pending = futures_wait(futures, timeout=self.total_wait)
            for future in done:
                results[futures[future]] = future.result()
            for future in pending:
                channel = futures[future]
                results[channel] = ChannelResult(
                    channel, False, f"等待超过 {self.total_wait:.0f} 秒，已放弃"
                )
                logger.warning(
                    "通知渠道 %s 发送超时（已放弃，不影响任务）",
                    CHANNEL_LABELS.get(channel, channel),
                )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        return [results[channel] for channel in enabled if channel in results]

    def _send_one(
        self, channel: str, report: RunReport, title: str, message: str
    ) -> ChannelResult:
        label = CHANNEL_LABELS.get(channel, channel)
        error = validate_channel(channel, self.settings)
        if error:
            logger.warning("通知渠道 %s 配置不可用，跳过：%s", label, error)
            return ChannelResult(channel, False, error)
        try:
            self._send_channel(channel, report, title, message)
        except Exception as exc:
            text = self._error_text(exc)
            logger.warning("通知渠道 %s 发送失败（不影响任务）：%s", label, text)
            return ChannelResult(channel, False, text)
        logger.info("通知渠道 %s 发送成功", label)
        return ChannelResult(channel, True)

    def _error_text(self, exc: BaseException) -> str:
        if isinstance(exc, urllib.error.HTTPError):
            text = f"HTTP {exc.code}"
        elif isinstance(exc, urllib.error.URLError):
            text = f"网络错误：{exc.reason}"
        else:
            text = f"{type(exc).__name__}: {exc}"
        return scrub_secrets(text, self.settings.secrets())[:300]

    # -- 各渠道 -----------------------------------------------------------
    def _send_channel(
        self, channel: str, report: RunReport, title: str, message: str
    ) -> None:
        if channel == "windows":
            self._send_windows(title, message)
        elif channel == "webhook":
            self._send_webhook(report, title, message)
        elif channel == "feishu":
            self._send_feishu(report, title, message)
        elif channel == "onebot":
            self._send_onebot(title, message)
        else:
            raise ValueError(f"未知通知渠道：{channel}")

    def _send_windows(self, title: str, message: str) -> None:
        if self.windows_notifier is None:
            # headless/AutoMAS 无 GUI：跳过但留日志，不算失败。
            logger.info("通知渠道 Windows 通知：无界面模式，跳过")
            return
        self.windows_notifier(title[:80], message[:240])

    def _post_json(
        self, url: str, payload: dict[str, Any], headers: dict[str, str] | None = None
    ) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        with self.opener(request, timeout=self.request_timeout) as response:
            status = getattr(response, "status", 200) or 200
            raw = response.read() if hasattr(response, "read") else b""
        if status >= 400:
            raise RuntimeError(f"HTTP {status}")
        if raw:
            try:
                parsed = json.loads(raw.decode("utf-8", errors="ignore"))
            except (ValueError, UnicodeDecodeError):
                return {}
            return parsed if isinstance(parsed, dict) else {}
        return {}

    def _send_webhook(self, report: RunReport, title: str, message: str) -> None:
        config = self.settings.webhook
        payload = {
            "send_to": config.send_to,
            "event": report.event,
            "result": report.result,
            "timestamp": int(time.time()),
            "title": title,
            "message": message,
            "data": self._scrub_data(
                report.to_dict(
                    include_accounts=self.settings.include_accounts,
                    include_departments=self.settings.include_departments,
                )
            ),
        }
        self._post_json(config.url, payload)

    def _scrub_data(self, value: Any) -> Any:
        if isinstance(value, str):
            return scrub_secrets(value, self.settings.secrets())
        if isinstance(value, list):
            return [self._scrub_data(item) for item in value]
        if isinstance(value, dict):
            return {key: self._scrub_data(item) for key, item in value.items()}
        return value

    def _send_feishu(self, report: RunReport, title: str, message: str) -> None:
        config = self.settings.feishu
        keyword = config.keyword
        card_title = title
        card_message = message
        if keyword and keyword not in card_title and keyword not in card_message:
            card_message = f"{keyword}\n{card_message}"
        color = {
            "success": "green",
            "partial": "orange",
            "failed": "red",
            "captcha": "orange",
            "stopped": "grey",
            "running": "blue",
        }.get(report.result, "blue")
        payload: dict[str, Any] = {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {"tag": "plain_text", "content": card_title},
                    "template": color,
                },
                "elements": [
                    {
                        "tag": "div",
                        "text": {"tag": "lark_md", "content": card_message},
                    }
                ],
            },
        }
        if config.secret:
            timestamp = int(time.time())
            payload["timestamp"] = str(timestamp)
            payload["sign"] = feishu_sign(timestamp, config.secret)
        response = self._post_json(config.webhook_url, payload)
        code = response.get("code", response.get("StatusCode", 0))
        if code not in (0, "0", None):
            msg = scrub_secrets(str(response.get("msg") or ""), self.settings.secrets())
            raise RuntimeError(f"飞书返回错误码 {code}：{msg}"[:200])

    def _send_onebot(self, title: str, message: str) -> None:
        config = self.settings.onebot
        base = config.base_url.rstrip("/")
        url = base if base.endswith("/send_msg") else f"{base}/send_msg"
        payload: dict[str, Any] = {
            "message_type": config.message_type,
            "message": f"{title}\n{message}",
        }
        if config.message_type == "group":
            payload["group_id"] = int(config.group_id)
        else:
            payload["user_id"] = int(config.user_id)
        headers = {}
        if config.token:
            headers["Authorization"] = f"Bearer {config.token}"
        response = self._post_json(url, payload, headers)
        status = response.get("status")
        retcode = response.get("retcode")
        if (status is not None and status != "ok") or (
            retcode is not None and retcode != 0
        ):
            raise RuntimeError(f"OneBot 返回异常：status={status} retcode={retcode}")
