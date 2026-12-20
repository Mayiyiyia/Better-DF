"""任务通知测试：假 opener 验四渠道、脱敏截断、时机、失败隔离、配置迁移。

不发真实网络请求；runner 用假 notifier 验结束通知恰好一次。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
import time
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from delta_ops.notifications import (
    AccountReport,
    CycleOutcome,
    DepartmentReport,
    NotificationService,
    NotificationSettings,
    RunReport,
    build_message,
    feishu_sign,
    scrub_secrets,
    truncate_message,
    validate_channel,
)

SECRET = "feishu-secret-value"
TOKEN = "onebot-token-value"
WEBHOOK_URL = "https://example.com/hook?key=webhook-secret-value"
FEISHU_URL = "https://open.feishu.cn/open-apis/bot/v2/hook/abc123token"


class _FakeResponse:
    def __init__(self, payload=None, status=200):
        self.status = status
        self._body = json.dumps(payload or {}).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeOpener:
    """记录请求；可按 URL 关键字注入响应/异常/延迟。"""

    def __init__(self, responses=None, errors=None, delay=0.0):
        self.requests = []
        self.responses = responses or {}
        self.errors = errors or {}
        self.delay = delay

    def __call__(self, request, timeout=None):
        if self.delay:
            time.sleep(self.delay)
        self.requests.append(request)
        for key, error in self.errors.items():
            if key in request.full_url:
                raise error
        for key, payload in self.responses.items():
            if key in request.full_url:
                return _FakeResponse(payload)
        return _FakeResponse({"code": 0, "status": "ok", "retcode": 0})

    def payloads(self):
        return [json.loads(req.data.decode("utf-8")) for req in self.requests]


def _settings(**overrides) -> NotificationSettings:
    settings = NotificationSettings(enabled=True)
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


def _report(**overrides) -> RunReport:
    report = RunReport(
        event="finish",
        result="success",
        total=1,
        ok=1,
        failed=0,
        duration_seconds=95,
        accounts=[
            AccountReport(
                name="账号甲",
                qq_masked="123****89",
                status="success",
                phase="done",
                duration_seconds=90,
                next_due=datetime(2026, 12, 21, 8, 30),
                departments=[
                    DepartmentReport(
                        department="tech",
                        name="技术中心",
                        action="claimed_and_started",
                        item="骨架狙击枪托",
                        status="crafting",
                        due_at=datetime(2026, 12, 21, 8, 30),
                    )
                ],
            )
        ],
    )
    for key, value in overrides.items():
        setattr(report, key, value)
    return report


class WebhookTests(unittest.TestCase):
    def test_webhook_payload_shape_and_masking(self) -> None:
        opener = _FakeOpener()
        settings = _settings()
        settings.webhook.enabled = True
        settings.webhook.url = WEBHOOK_URL
        settings.webhook.send_to = "me"
        service = NotificationService(settings, opener=opener)
        results = service.notify_finish(_report())
        self.assertTrue(results[0].ok)
        payload = opener.payloads()[0]
        self.assertEqual(
            set(payload),
            {"send_to", "event", "result", "timestamp", "title", "message", "data"},
        )
        self.assertEqual(payload["send_to"], "me")
        self.assertEqual(payload["event"], "finish")
        self.assertEqual(payload["result"], "success")
        self.assertIn("账号甲", payload["message"])
        self.assertIn("技术中心", payload["message"])
        self.assertIn("123****89", payload["message"])
        self.assertNotIn("webhook-secret-value", json.dumps(payload, ensure_ascii=False))
        self.assertEqual(payload["data"]["accounts"][0]["qq_masked"], "123****89")


class FeishuTests(unittest.TestCase):
    def _service(self, opener, **kwargs):
        settings = _settings()
        settings.feishu.enabled = True
        settings.feishu.webhook_url = FEISHU_URL
        settings.feishu.secret = SECRET
        for key, value in kwargs.items():
            setattr(settings.feishu, key, value)
        return NotificationService(settings, opener=opener), settings

    def test_feishu_card_sign_and_keyword(self) -> None:
        opener = _FakeOpener()
        service, _ = self._service(opener, keyword="BetterDF通知")
        results = service.notify_finish(_report(result="failed", ok=0, failed=1))
        self.assertTrue(results[0].ok)
        payload = opener.payloads()[0]
        self.assertEqual(payload["msg_type"], "interactive")
        self.assertEqual(payload["card"]["header"]["template"], "red")
        content = payload["card"]["elements"][0]["text"]["content"]
        self.assertIn("BetterDF通知", content)
        # 签名按飞书算法复算校验，且密钥本身不进请求体
        timestamp = int(payload["timestamp"])
        expected = base64.b64encode(
            hmac.new(f"{timestamp}\n{SECRET}".encode(), b"", hashlib.sha256).digest()
        ).decode()
        self.assertEqual(payload["sign"], expected)
        self.assertEqual(payload["sign"], feishu_sign(timestamp, SECRET))
        self.assertNotIn(SECRET, json.dumps(payload, ensure_ascii=False))

    def test_feishu_success_color_green(self) -> None:
        opener = _FakeOpener()
        service, _ = self._service(opener)
        service.notify_finish(_report())
        self.assertEqual(
            opener.payloads()[0]["card"]["header"]["template"], "green"
        )

    def test_feishu_error_code_is_failure_not_exception(self) -> None:
        opener = _FakeOpener(responses={"feishu": {"code": 19021, "msg": "sign match fail"}})
        service, _ = self._service(opener)
        results = service.notify_finish(_report())
        self.assertFalse(results[0].ok)
        self.assertIn("飞书返回错误码", results[0].error)  # 错误码经脱敏打码

    def test_feishu_domain_validation(self) -> None:
        settings = _settings()
        settings.feishu.webhook_url = "https://example.com/hook/abc"
        self.assertIn("open.feishu.cn", validate_channel("feishu", settings))
        settings.feishu.webhook_url = FEISHU_URL
        self.assertIsNone(validate_channel("feishu", settings))


class OneBotTests(unittest.TestCase):
    def _service(self, opener, **kwargs):
        settings = _settings()
        settings.onebot.enabled = True
        settings.onebot.base_url = "http://127.0.0.1:3000"
        settings.onebot.token = TOKEN
        settings.onebot.user_id = "123456789"
        for key, value in kwargs.items():
            setattr(settings.onebot, key, value)
        return NotificationService(settings, opener=opener)

    def test_onebot_private_with_bearer(self) -> None:
        opener = _FakeOpener()
        results = self._service(opener).notify_finish(_report())
        self.assertTrue(results[0].ok)
        request = opener.requests[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:3000/send_msg")
        self.assertEqual(request.headers.get("Authorization"), f"Bearer {TOKEN}")
        payload = opener.payloads()[0]
        self.assertEqual(payload["message_type"], "private")
        self.assertEqual(payload["user_id"], 123456789)
        self.assertIn("BetterDF", payload["message"])
        self.assertNotIn(TOKEN, payload["message"])

    def test_onebot_group_and_full_send_msg_url(self) -> None:
        opener = _FakeOpener()
        service = self._service(
            opener,
            base_url="http://127.0.0.1:3000/send_msg",
            message_type="group",
            group_id="987654321",
        )
        self.assertTrue(service.notify_finish(_report())[0].ok)
        self.assertEqual(opener.requests[0].full_url, "http://127.0.0.1:3000/send_msg")
        payload = opener.payloads()[0]
        self.assertEqual(payload["message_type"], "group")
        self.assertEqual(payload["group_id"], 987654321)

    def test_onebot_numeric_validation(self) -> None:
        settings = _settings()
        settings.onebot.base_url = "http://127.0.0.1:3000"
        settings.onebot.user_id = "abc"
        self.assertIn("纯数字", validate_channel("onebot", settings))
        settings.onebot.message_type = "group"
        settings.onebot.group_id = ""
        self.assertIn("群号", validate_channel("onebot", settings))


class WindowsTests(unittest.TestCase):
    def test_windows_headless_skipped_not_failure(self) -> None:
        settings = _settings()
        settings.windows.enabled = True
        service = NotificationService(settings, windows_notifier=None)
        with self.assertLogs("delta_ops.notifications", level="INFO") as logs:
            results = service.notify_finish(_report())
        self.assertTrue(results[0].ok)
        self.assertIn("无界面模式，跳过", "\n".join(logs.output))

    def test_windows_callback_called(self) -> None:
        calls = []
        settings = _settings()
        settings.windows.enabled = True
        service = NotificationService(
            settings, windows_notifier=lambda t, m: calls.append((t, m))
        )
        self.assertTrue(service.notify_finish(_report())[0].ok)
        self.assertEqual(len(calls), 1)
        self.assertIn("任务完成", calls[0][0])


class SanitizeTests(unittest.TestCase):
    def test_message_truncated_to_3500(self) -> None:
        report = _report()
        report.accounts[0].error = "错" * 6000
        report.accounts[0].status = "failed"
        message = build_message(report, _settings())
        self.assertLessEqual(len(message), 3500)
        self.assertIn("已截断", message)
        self.assertLessEqual(len(truncate_message("x" * 9000)), 3500)

    def test_qq_and_secrets_and_url_scrubbed(self) -> None:
        settings = _settings()
        settings.feishu.secret = SECRET
        settings.onebot.token = TOKEN
        settings.webhook.url = WEBHOOK_URL
        report = _report()
        report.accounts[0].name = "123456789"
        report.accounts[0].error = f"失败 {SECRET} {TOKEN} {WEBHOOK_URL} QQ 987654321"
        report.accounts[0].status = "failed"
        message = build_message(report, settings)
        for leaked in (SECRET, TOKEN, "webhook-secret-value", "123456789", "987654321"):
            self.assertNotIn(leaked, message)
        self.assertIn("123****89", message)

    def test_scrub_secrets_masks_password_values(self) -> None:
        self.assertNotIn("0.87", scrub_secrets("密码框 ink=0.87 已回填"))

    def test_content_switches(self) -> None:
        settings = _settings(include_accounts=False)
        self.assertNotIn("账号甲", build_message(_report(), settings))
        settings = _settings(include_departments=False)
        message = build_message(_report(), settings)
        self.assertIn("账号甲", message)
        self.assertNotIn("技术中心", message)


class TimingAndIsolationTests(unittest.TestCase):
    def _webhook_service(self, opener, **overrides):
        settings = _settings(**overrides)
        settings.webhook.enabled = True
        settings.webhook.url = WEBHOOK_URL
        return NotificationService(settings, opener=opener)

    def test_master_off_and_finish_off_send_nothing(self) -> None:
        opener = _FakeOpener()
        self._webhook_service(opener, enabled=False).notify_finish(_report())
        self._webhook_service(opener, on_finish=False).notify_finish(_report())
        self.assertEqual(opener.requests, [])

    def test_start_async_and_filtered(self) -> None:
        opener = _FakeOpener()
        service = self._webhook_service(opener, on_start=False)
        self.assertIsNone(service.notify_start(_report(event="start", result="running")))
        service = self._webhook_service(opener, on_start=True)
        thread = service.notify_start(_report(event="start", result="running"))
        self.assertIsNotNone(thread)
        thread.join(timeout=5)
        self.assertEqual(len(opener.requests), 1)
        self.assertEqual(opener.payloads()[0]["event"], "start")

    def test_account_failure_timing(self) -> None:
        opener = _FakeOpener()
        account = AccountReport(name="账号甲", status="failed", error="登录失败")
        service = self._webhook_service(opener, on_account_failure=False)
        self.assertIsNone(service.notify_account_failure(account, wait=True))
        service = self._webhook_service(opener, on_account_failure=True)
        results = service.notify_account_failure(account, wait=True)
        self.assertTrue(results[0].ok)
        self.assertEqual(opener.payloads()[0]["event"], "account_failure")

    def test_one_channel_failure_isolated(self) -> None:
        opener = _FakeOpener(errors={"example.com": RuntimeError("boom")})
        settings = _settings()
        settings.webhook.enabled = True
        settings.webhook.url = WEBHOOK_URL
        settings.feishu.enabled = True
        settings.feishu.webhook_url = FEISHU_URL
        service = NotificationService(settings, opener=opener)
        results = {r.channel: r for r in service.notify_finish(_report())}
        self.assertFalse(results["webhook"].ok)
        self.assertTrue(results["feishu"].ok)

    def test_total_wait_cap(self) -> None:
        opener = _FakeOpener(delay=1.0)
        settings = _settings()
        settings.webhook.enabled = True
        settings.webhook.url = WEBHOOK_URL
        service = NotificationService(settings, opener=opener, total_wait=0.2)
        started = time.monotonic()
        results = service.notify_finish(_report())
        self.assertLess(time.monotonic() - started, 0.9)
        self.assertFalse(results[0].ok)
        self.assertIn("等待超过", results[0].error)

    def test_send_test_bypasses_switches(self) -> None:
        opener = _FakeOpener()
        settings = NotificationSettings(enabled=False)  # 总开关关、渠道关
        settings.webhook.url = WEBHOOK_URL
        service = NotificationService(settings, opener=opener)
        result = service.send_test("webhook")
        self.assertTrue(result.ok)
        self.assertEqual(opener.payloads()[0]["event"], "test")

    def test_send_test_invalid_config(self) -> None:
        service = NotificationService(NotificationSettings(), opener=_FakeOpener())
        result = service.send_test("feishu")
        self.assertFalse(result.ok)
        self.assertIn("不能为空", result.error)

    def test_logs_never_contain_secrets(self) -> None:
        opener = _FakeOpener(
            errors={"feishu": RuntimeError(f"bad {SECRET} {FEISHU_URL}")}
        )
        settings = _settings()
        settings.feishu.enabled = True
        settings.feishu.webhook_url = FEISHU_URL
        settings.feishu.secret = SECRET
        service = NotificationService(settings, opener=opener)
        with self.assertLogs("delta_ops.notifications", level="WARNING") as logs:
            service.notify_finish(_report())
        text = "\n".join(logs.output)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("abc123token", text)


class ConfigMigrationTests(unittest.TestCase):
    def test_defaults_when_missing(self) -> None:
        for raw in (None, {}, "junk", []):
            settings = NotificationSettings.from_dict(raw)
            self.assertFalse(settings.enabled)
            self.assertFalse(settings.on_start)
            self.assertTrue(settings.on_finish)
            self.assertFalse(settings.on_account_failure)
            self.assertTrue(settings.include_accounts)
            self.assertTrue(settings.include_departments)
            self.assertFalse(settings.windows.enabled)
            self.assertFalse(settings.webhook.enabled)
            self.assertFalse(settings.feishu.enabled)
            self.assertFalse(settings.onebot.enabled)

    def test_partial_dict_keeps_other_defaults(self) -> None:
        settings = NotificationSettings.from_dict(
            {"enabled": True, "feishu": {"enabled": True, "webhook_url": FEISHU_URL}}
        )
        self.assertTrue(settings.enabled)
        self.assertTrue(settings.feishu.enabled)
        self.assertTrue(settings.on_finish)
        self.assertFalse(settings.webhook.enabled)

    def test_roundtrip(self) -> None:
        settings = _settings(on_start=True)
        settings.feishu.enabled = True
        settings.feishu.webhook_url = FEISHU_URL
        settings.feishu.secret = SECRET
        settings.onebot.message_type = "group"
        settings.onebot.group_id = "12345"
        restored = NotificationSettings.from_dict(settings.to_dict())
        self.assertEqual(restored.to_dict(), settings.to_dict())

    def test_old_app_config_without_notifications_key(self) -> None:
        _, models = _load_runner_and_models()
        data = models.AppData.from_dict(
            {
                "version": 2,
                "accounts": [{"name": "甲", "identity": "123456789"}],
                "settings": {"theme_mode": "dark", "launcher_path": "x.exe"},
            }
        )
        self.assertFalse(data.settings.notifications.enabled)
        self.assertTrue(data.settings.notifications.on_finish)
        payload = data.to_dict()
        self.assertIn("notifications", payload["settings"])
        restored = models.AppData.from_dict(payload)
        self.assertEqual(restored.settings.theme_mode, "dark")


# --------------------------------------------------------------------- runner
class _CaptchaRequired(RuntimeError):
    pass


class _GameUpdateRequired(RuntimeError):
    pass


class _FakeFlow:
    behavior: dict = {}
    instances: list = []
    closed_launchers: int = 0

    def __init__(self, launcher, *, control=None):
        if self.behavior.get("ctor_error"):
            raise RuntimeError("flow init failed")
        self.control = control
        self.last_department_reports = []
        _FakeFlow.instances.append(self)

    def login(self, qq, **kwargs):
        action = self.behavior.get(qq)
        if action == "captcha":
            raise _CaptchaRequired("需要验证码")
        if action == "update":
            raise _GameUpdateRequired("游戏需要更新")
        if action == "fail":
            raise RuntimeError("登录失败 123456789")
        if action == "stop" and self.control is not None:
            self.control.stop()

    def enter_game(self):
        pass

    def enter_stronghold(self):
        pass

    def cycle(self, label, *, item_provider=None, item_consumer=None, control=None):
        due = datetime.now() + timedelta(hours=6)
        return CycleOutcome(
            due_at=due,
            departments=[
                DepartmentReport(
                    department="tech",
                    name="技术中心",
                    action="started",
                    item="骨架狙击枪托",
                    status="crafting",
                    due_at=due,
                )
            ],
        )

    def logout(self):
        pass

    def close_launcher(self):
        _FakeFlow.closed_launchers += 1


def _load_runner_and_models():
    """导入 runner/models；Linux 缺 Windows 依赖时用桩模块隔离重型导入。"""
    try:
        import delta_ops.models as models
        import delta_ops.runner as runner

        return runner, models
    except Exception:
        pass
    snapshot = {k: v for k, v in sys.modules.items() if k.startswith("delta_ops")}
    root = Path(__file__).resolve().parent.parent / "delta_ops"
    crafting_pkg = types.ModuleType("delta_ops.crafting")
    crafting_pkg.__path__ = [str(root / "crafting")]
    crafting_pkg.CraftStateStore = object  # runner 仅作类型标注
    flows_pkg = types.ModuleType("delta_ops.flows")
    flows_pkg.__path__ = [str(root / "flows")]
    desktop_stub = types.ModuleType("delta_ops.flows.desktop")
    desktop_stub.DesktopFlow = _FakeFlow
    state_stub = types.ModuleType("delta_ops.state_machine")
    state_stub.CaptchaRequired = _CaptchaRequired
    state_stub.GameUpdateRequired = _GameUpdateRequired
    for key in list(sys.modules):
        if key.startswith("delta_ops"):
            del sys.modules[key]
    sys.modules["delta_ops.crafting"] = crafting_pkg
    sys.modules["delta_ops.flows"] = flows_pkg
    sys.modules["delta_ops.flows.desktop"] = desktop_stub
    sys.modules["delta_ops.state_machine"] = state_stub
    try:
        import delta_ops.models as models
        import delta_ops.runner as runner
    finally:
        for key in list(sys.modules):
            if key.startswith("delta_ops"):
                del sys.modules[key]
        sys.modules.update(snapshot)
    return runner, models


class _FakeNotifier:
    def __init__(self):
        self.starts = []
        self.finishes = []
        self.account_failures = []

    def notify_start(self, report):
        self.starts.append(report)

    def notify_finish(self, report):
        self.finishes.append(report)
        return []

    def notify_account_failure(self, account):
        self.account_failures.append(account)


class RunnerNotifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runner_mod, cls.models = _load_runner_and_models()

    def setUp(self) -> None:
        _FakeFlow.behavior = {}
        _FakeFlow.instances = []

    def _run(self, accounts, *, launcher="launcher.exe", notifier=None, control=None):
        data = self.models.AppData()
        data.accounts = accounts
        runner = self.runner_mod.AccountRunner(
            data,
            object(),
            launcher=launcher,
            control=control,
            notifier=notifier or _FakeNotifier(),
        )
        with mock.patch.object(
            self.runner_mod, "DesktopFlow", _FakeFlow
        ), mock.patch.object(
            self.runner_mod, "item_db_error", lambda: None
        ), mock.patch.object(
            self.runner_mod, "log_template_check", lambda *a, **k: None
        ), mock.patch.object(
            self.runner_mod, "CaptchaRequired", _CaptchaRequired
        ), mock.patch.object(
            self.runner_mod, "GameUpdateRequired", _GameUpdateRequired
        ):
            return runner.run(), runner.notifier

    def _account(self, name, qq, enabled=True):
        return self.models.Account(name=name, identity=qq, enabled=enabled)

    def test_success_finish_exactly_once_with_details(self) -> None:
        summary, notifier = self._run([self._account("甲", "123456789")])
        self.assertEqual(summary.ok, 1)
        self.assertEqual(len(notifier.starts), 1)
        self.assertEqual(len(notifier.finishes), 1)
        report = notifier.finishes[0]
        self.assertEqual(report.result, "success")
        account = report.accounts[0]
        self.assertEqual(account.status, "success")
        self.assertEqual(account.qq_masked, "123****89")
        self.assertIsNotNone(account.next_due)
        self.assertEqual(account.departments[0].action, "started")
        self.assertEqual(account.departments[0].item, "骨架狙击枪托")

    def test_failure_continues_and_account_failure_notified(self) -> None:
        _FakeFlow.behavior = {"111111111": "fail"}
        summary, notifier = self._run(
            [self._account("甲", "111111111"), self._account("乙", "222222222")]
        )
        self.assertEqual((summary.ok, summary.failed), (1, 1))
        self.assertEqual(len(notifier.finishes), 1)
        self.assertEqual(notifier.finishes[0].result, "partial")
        self.assertEqual(len(notifier.account_failures), 1)
        failed = notifier.finishes[0].accounts[0]
        self.assertEqual(failed.status, "failed")
        self.assertEqual(failed.phase, "login")

    def test_captcha_closes_launcher_and_continues_next(self) -> None:
        # 用户决定：验证码关启动器、该账号失败、继续下一个。
        _FakeFlow.behavior = {"111111111": "captcha"}
        _FakeFlow.closed_launchers = 0
        summary, notifier = self._run(
            [self._account("甲", "111111111"), self._account("乙", "222222222")]
        )
        self.assertFalse(summary.stopped)
        self.assertEqual((summary.ok, summary.failed), (1, 1))
        self.assertEqual(_FakeFlow.closed_launchers, 1)
        report = notifier.finishes[0]
        self.assertEqual(report.accounts[0].status, "failed")
        self.assertEqual(report.accounts[1].status, "success")

    def test_game_update_ends_whole_run(self) -> None:
        _FakeFlow.behavior = {"111111111": "update"}
        summary, notifier = self._run(
            [self._account("甲", "111111111"), self._account("乙", "222222222")]
        )
        self.assertTrue(summary.stopped)
        report = notifier.finishes[0]
        self.assertIn("游戏需要更新", report.message)
        self.assertEqual(report.accounts[1].status, "not_run")

    def test_stop_marks_stopped(self) -> None:
        _FakeFlow.behavior = {"111111111": "stop"}
        summary, notifier = self._run(
            [self._account("甲", "111111111"), self._account("乙", "222222222")],
            control=self.runner_mod.RunControl(),
        )
        self.assertTrue(summary.stopped)
        self.assertEqual(len(notifier.finishes), 1)
        report = notifier.finishes[0]
        self.assertEqual(report.result, "stopped")
        self.assertEqual(report.accounts[0].status, "stopped")
        self.assertEqual(report.accounts[1].status, "not_run")

    def test_no_launcher_and_no_accounts_still_notify_once(self) -> None:
        summary, notifier = self._run(
            [self._account("甲", "111111111")], launcher=""
        )
        self.assertEqual(summary.failed, 1)
        self.assertEqual(len(notifier.starts), 0)
        self.assertEqual(len(notifier.finishes), 1)
        self.assertEqual(notifier.finishes[0].accounts[0].status, "not_run")

        summary, notifier = self._run([])
        self.assertEqual(summary.total, 0)
        self.assertEqual(len(notifier.finishes), 1)
        self.assertEqual(notifier.finishes[0].result, "failed")

    def test_invalid_qq_account_failure(self) -> None:
        summary, notifier = self._run([self._account("甲", "not-a-qq")])
        self.assertEqual(summary.failed, 1)
        self.assertEqual(len(notifier.account_failures), 1)
        self.assertEqual(notifier.finishes[0].accounts[0].error, "QQ 号无效")

    def test_unexpected_exception_notifies_once_and_reraises(self) -> None:
        _FakeFlow.behavior = {"ctor_error": True}
        notifier = _FakeNotifier()
        with self.assertRaises(RuntimeError):
            self._run([self._account("甲", "111111111")], notifier=notifier)
        self.assertEqual(len(notifier.finishes), 1)
        self.assertEqual(notifier.finishes[0].result, "failed")

    def test_notifier_exception_does_not_break_run(self) -> None:
        class _BoomNotifier(_FakeNotifier):
            def notify_finish(self, report):
                raise RuntimeError("notify boom")

            def notify_start(self, report):
                raise RuntimeError("notify boom")

        summary, _ = self._run(
            [self._account("甲", "111111111")], notifier=_BoomNotifier()
        )
        self.assertEqual(summary.ok, 1)


if __name__ == "__main__":
    unittest.main()
